"""Studio API as plain functions, with no web framework.

The FastAPI server (``server.py``) and the in-browser studio (Pyodide, see
``site/``) both call :func:`dispatch`, so the two backends cannot drift apart.
The browser keeps the project (a Dialect as JSON) and posts it with every call;
nothing here stores user data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from . import __version__, docs
from .codec import DecodeError, EncodeError, decode, encode, sample_values
from .codegen import LANGUAGES, CodegenError
from .model import Dialect
from .registry import Registry
from .types import EDITOR_TYPES
from .validate import allowed_units, message_info, suggest_ids, summary, validate
from .xmlio import DialectParseError, parse_dialect_string, to_xml


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass
class Raw:
    """A non-JSON response (HTML, Markdown, a zip)."""
    content: bytes | str
    media_type: str
    filename: str | None = None


def _need(body: dict, key: str, kind: type | tuple = (str,)) -> Any:
    if key not in body:
        raise ApiError(422, f"missing field '{key}'")
    v = body[key]
    if not isinstance(v, kind):
        raise ApiError(422, f"field '{key}' has the wrong type")
    return v


def _dialect(body: dict, key: str = "dialect") -> Dialect:
    data = _need(body, key, dict)
    try:
        return Dialect.from_dict(data)
    except (TypeError, ValueError, KeyError, AttributeError) as e:
        raise ApiError(400, f"invalid project: {e}")


def _enums(d: Dialect, registry: Registry) -> dict:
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


def _message(d: Dialect, body: dict):
    name = _need(body, "message")
    m = d.message_by_name(name)
    if m is None:
        raise ApiError(404, f"no message {name}")
    return m


# --------------------------------------------------------------------------
# Endpoints

def meta(registry: Registry, query: dict, body: dict) -> dict:
    return {
        "version": __version__,
        "types": EDITOR_TYPES,
        "languages": list(LANGUAGES),
        "units": sorted(allowed_units()),
        "definitions_available": registry.available,
        "definition_files": registry.names(),
        "id_ranges": registry.used_id_ranges() if registry.available else [],
    }


def enums(registry: Registry, query: dict, body: dict) -> list:
    """Enums visible through the given comma-separated includes (for the field editor)."""
    incs = [i for i in str(query.get("includes", "")).split(",") if i]
    if not incs or not registry.available:
        return []
    try:
        return sorted({e.name for x in registry.closure(incs) for e in x.enums})
    except FileNotFoundError:
        return []


def validate_(registry: Registry, query: dict, body: dict) -> dict:
    d = _dialect(body)
    diags = validate(d, registry)
    return {
        "diagnostics": [x.to_dict() for x in diags],
        "summary": summary(diags),
        "messages": {m.name: message_info(m) for m in d.messages},
        "suggested_ids": suggest_ids(d, registry, count=3),
    }


def xml(registry: Registry, query: dict, body: dict) -> dict:
    return {"xml": to_xml(_dialect(body))}


def import_(registry: Registry, query: dict, body: dict) -> dict:
    text = _need(body, "xml")
    try:
        return {"dialect": parse_dialect_string(text, body.get("name") or "custom").to_dict()}
    except DialectParseError as e:
        raise ApiError(400, str(e))


def sample(registry: Registry, query: dict, body: dict) -> dict:
    d = _dialect(body)
    m = _message(d, body)
    try:
        return {"values": sample_values(m, _enums(d, registry))}
    except ValueError as e:
        raise ApiError(400, str(e))


def simulate(registry: Registry, query: dict, body: dict) -> dict:
    d = _dialect(body)
    m = _message(d, body)
    try:
        fr = encode(m, body.get("values") or {}, version=int(body.get("version", 2)),
                    sysid=int(body.get("sysid", 1)), compid=int(body.get("compid", 1)),
                    seq=int(body.get("seq", 0)), mavlink_version=d.version or 3)
    except (EncodeError, ValueError, TypeError) as e:
        raise ApiError(400, str(e))
    return {
        "hex": fr.hex,
        "bytes": list(fr.data),
        "segments": [s.__dict__ for s in fr.segments],
        "crc": fr.crc,
        "crc_extra": fr.crc_extra,
        "payload_full": fr.payload_full,
        "payload_sent": fr.payload_sent,
        "decoded": decode(fr.data, {m.id: m}),
    }


def decode_(registry: Registry, query: dict, body: dict) -> dict:
    d = _dialect(body)
    try:
        data = bytes.fromhex("".join(_need(body, "hex").split()).replace("0x", ""))
        return decode(data, {m.id: m for m in d.messages})
    except (ValueError, DecodeError) as e:
        raise ApiError(400, str(e))


def docs_(registry: Registry, query: dict, body: dict) -> Raw:
    d = _dialect(body)
    try:
        if query.get("format") == "md":
            return Raw(docs.to_markdown(d), "text/markdown")
        return Raw(docs.to_html(d), "text/html")
    except (ValueError, EncodeError) as e:
        raise ApiError(400, f"fix validation errors first: {e}")


def diff_(registry: Registry, query: dict, body: dict) -> dict:
    from .diff import diff, verdict
    try:
        old = parse_dialect_string(_need(body, "old_xml"), "old")
        new = (parse_dialect_string(body["new_xml"], "new") if body.get("new_xml")
               else _dialect(body, "new"))
    except DialectParseError as e:
        raise ApiError(400, str(e))
    changes = diff(old, new)
    return {"changes": [c.to_dict() for c in changes], "verdict": verdict(changes)}


def merge_(registry: Registry, query: dict, body: dict) -> dict:
    from .merge import merge, stats
    files = _need(body, "files", list)
    try:
        ds = [parse_dialect_string(f["xml"], str(f["name"]).removesuffix(".xml")) for f in files]
    except (DialectParseError, KeyError, TypeError) as e:
        raise ApiError(400, str(e))
    merged, conflicts = merge(ds, body.get("name") or "merged", registry,
                              expand_includes=bool(body.get("expand_includes")))
    return {"dialect": merged.to_dict(), "xml": to_xml(merged), "stats": stats(ds),
            "conflicts": [c.to_dict() for c in conflicts]}


def generate(registry: Registry, query: dict, body: dict) -> Raw:
    from .bundle import build_bundle
    d = _dialect(body)
    errors = [x for x in validate(d, registry) if x.severity == "error"]
    if errors:
        raise ApiError(400, "Fix validation errors first: " + "; ".join(x.message for x in errors[:5]))
    flag = lambda k: bool(body.get(k, True))  # noqa: E731
    try:
        data = build_bundle(d, registry, list(body.get("languages", ["C", "Python"])),
                            flag("px4"), flag("mavsdk"), flag("qgc"), flag("wireshark"), flag("ardupilot"),
                            flag("missionplanner"))
    except CodegenError as e:
        raise ApiError(400, f"{e}\n{e.log}")
    return Raw(data, "application/zip", f"{d.name}.zip")


ROUTES: dict[tuple[str, str], Callable[[Registry, dict, dict], Any]] = {
    ("GET", "meta"): meta,
    ("GET", "enums"): enums,
    ("POST", "validate"): validate_,
    ("POST", "xml"): xml,
    ("POST", "import"): import_,
    ("POST", "sample"): sample,
    ("POST", "simulate"): simulate,
    ("POST", "decode"): decode_,
    ("POST", "docs"): docs_,
    ("POST", "diff"): diff_,
    ("POST", "merge"): merge_,
    ("POST", "generate"): generate,
}


def dispatch(registry: Registry, method: str, name: str, query: dict | None = None,
             body: Any = None) -> Any:
    """Run one endpoint. Returns JSON-able data or :class:`Raw`; raises :class:`ApiError`."""
    fn = ROUTES.get((method.upper(), name))
    if fn is None:
        raise ApiError(404, f"no endpoint {method} /api/{name}")
    if method.upper() == "POST" and not isinstance(body, dict):
        raise ApiError(422, "request body must be a JSON object")
    return fn(registry, query or {}, body or {})
