"""FastAPI backend for the MAVForge web studio.

The browser keeps the project (a Dialect as JSON) and posts it to stateless
endpoints, so the server never stores user data.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field as PField

from . import __version__, docs
from .codec import DecodeError, EncodeError, decode, encode, sample_values
from .codegen import LANGUAGES, CodegenError
from .model import Dialect
from .registry import Registry
from .types import EDITOR_TYPES
from .validate import allowed_units, message_info, suggest_ids, summary, validate
from .xmlio import DialectParseError, parse_dialect_string, to_xml

WEB = Path(__file__).parent / "web"
app = FastAPI(title="MAVForge", version=__version__)
registry = Registry()


class DialectBody(BaseModel):
    dialect: dict[str, Any]


class SimulateBody(DialectBody):
    message: str
    values: dict[str, Any] = PField(default_factory=dict)
    version: int = 2
    sysid: int = 1
    compid: int = 1
    seq: int = 0


class DecodeBody(DialectBody):
    hex: str


class ImportBody(BaseModel):
    xml: str
    name: str = "custom"


class DiffBody(BaseModel):
    old_xml: str
    new: dict[str, Any] | None = None
    new_xml: str | None = None


class MergeFile(BaseModel):
    name: str
    xml: str


class MergeBody(BaseModel):
    files: list[MergeFile]
    name: str = "merged"
    expand_includes: bool = False


class GenerateBody(DialectBody):
    languages: list[str] = PField(default_factory=lambda: ["C", "Python"])
    px4: bool = True
    mavsdk: bool = True
    qgc: bool = True
    wireshark: bool = True


def _dialect(d: dict[str, Any]) -> Dialect:
    try:
        return Dialect.from_dict(d)
    except (TypeError, ValueError) as e:
        raise HTTPException(400, f"invalid project: {e}")


def _enums(d: Dialect) -> dict:
    out = {}
    if d.includes and registry.available:
        try:
            for x in registry.closure(d.includes):
                for e in x.enums:
                    out.setdefault(e.name, e)
        except FileNotFoundError:
            pass
    out.update({e.name: e for e in d.enums})
    return out


@app.get("/api/meta")
def meta():
    names = registry.names()
    return {
        "version": __version__,
        "types": EDITOR_TYPES,
        "languages": list(LANGUAGES),
        "units": sorted(allowed_units()),
        "definitions_available": registry.available,
        "definition_files": names,
        "id_ranges": registry.used_id_ranges() if registry.available else [],
    }


@app.get("/api/enums")
def enums_for(includes: str = ""):
    """Enums visible through the given comma-separated includes (for the field editor)."""
    incs = [i for i in includes.split(",") if i]
    if not incs or not registry.available:
        return []
    try:
        return sorted({e.name for x in registry.closure(incs) for e in x.enums})
    except FileNotFoundError:
        return []


@app.post("/api/validate")
def api_validate(body: DialectBody):
    d = _dialect(body.dialect)
    diags = validate(d, registry)
    return {
        "diagnostics": [x.to_dict() for x in diags],
        "summary": summary(diags),
        "messages": {m.name: message_info(m) for m in d.messages},
        "suggested_ids": suggest_ids(d, registry, count=3),
    }


@app.post("/api/xml")
def api_xml(body: DialectBody):
    return {"xml": to_xml(_dialect(body.dialect))}


@app.post("/api/import")
def api_import(body: ImportBody):
    try:
        return {"dialect": parse_dialect_string(body.xml, body.name).to_dict()}
    except DialectParseError as e:
        raise HTTPException(400, str(e))


@app.post("/api/sample")
def api_sample(body: SimulateBody):
    d = _dialect(body.dialect)
    m = d.message_by_name(body.message)
    if m is None:
        raise HTTPException(404, f"no message {body.message}")
    try:
        return {"values": sample_values(m, _enums(d))}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/simulate")
def api_simulate(body: SimulateBody):
    d = _dialect(body.dialect)
    m = d.message_by_name(body.message)
    if m is None:
        raise HTTPException(404, f"no message {body.message}")
    try:
        fr = encode(m, body.values, version=body.version, sysid=body.sysid, compid=body.compid,
                    seq=body.seq, mavlink_version=d.version or 3)
    except (EncodeError, ValueError) as e:
        raise HTTPException(400, str(e))
    decoded = decode(fr.data, {m.id: m})
    return {
        "hex": fr.hex,
        "bytes": list(fr.data),
        "segments": [s.__dict__ for s in fr.segments],
        "crc": fr.crc,
        "crc_extra": fr.crc_extra,
        "payload_full": fr.payload_full,
        "payload_sent": fr.payload_sent,
        "decoded": decoded,
    }


@app.post("/api/decode")
def api_decode(body: DecodeBody):
    d = _dialect(body.dialect)
    try:
        data = bytes.fromhex("".join(body.hex.split()).replace("0x", ""))
        return decode(data, {m.id: m for m in d.messages})
    except (ValueError, DecodeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/docs")
def api_docs(body: DialectBody, format: str = "html"):
    d = _dialect(body.dialect)
    try:
        if format == "md":
            return Response(docs.to_markdown(d), media_type="text/markdown")
        return Response(docs.to_html(d), media_type="text/html")
    except (ValueError, EncodeError) as e:
        raise HTTPException(400, f"fix validation errors first: {e}")


@app.post("/api/diff")
def api_diff(body: DiffBody):
    from .diff import diff, verdict
    try:
        old = parse_dialect_string(body.old_xml, "old")
        new = parse_dialect_string(body.new_xml, "new") if body.new_xml else _dialect(body.new or {})
    except DialectParseError as e:
        raise HTTPException(400, str(e))
    changes = diff(old, new)
    return {"changes": [c.to_dict() for c in changes], "verdict": verdict(changes)}


@app.post("/api/merge")
def api_merge(body: MergeBody):
    from .merge import merge, stats
    try:
        ds = [parse_dialect_string(f.xml, f.name.removesuffix(".xml")) for f in body.files]
    except DialectParseError as e:
        raise HTTPException(400, str(e))
    merged, conflicts = merge(ds, body.name, registry, expand_includes=body.expand_includes)
    return {"dialect": merged.to_dict(), "xml": to_xml(merged), "stats": stats(ds),
            "conflicts": [c.to_dict() for c in conflicts]}


@app.post("/api/generate")
def api_generate(body: GenerateBody):
    from .bundle import build_bundle
    d = _dialect(body.dialect)
    errors = [x for x in validate(d, registry) if x.severity == "error"]
    if errors:
        raise HTTPException(400, "Fix validation errors first: " + "; ".join(x.message for x in errors[:5]))
    try:
        data = build_bundle(d, registry, body.languages, body.px4, body.mavsdk, body.qgc, body.wireshark)
    except CodegenError as e:
        raise HTTPException(400, f"{e}\n{e.log}")
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{d.name}.zip"'})


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")
