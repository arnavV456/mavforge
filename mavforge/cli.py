"""mavforge command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .codec import DecodeError, EncodeError, decode, encode, sample_values
from .crc import crc_extra
from .model import Dialect, Field, Message
from .registry import Registry, default_definitions_dir, fetch_definitions
from .validate import suggest_ids, summary, validate
from .wire import layout, payload_length
from .xmlio import DialectParseError, load_dialect, save_dialect, to_xml

C = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[36m", "ok": "\033[32m", "end": "\033[0m", "dim": "\033[2m"}


def _c(kind: str, text: str) -> str:
    return f"{C[kind]}{text}{C['end']}" if sys.stdout.isatty() else text


def _load(path: str) -> Dialect:
    try:
        return load_dialect(path)
    except (OSError, DialectParseError) as e:
        sys.exit(f"error: {e}")


def _registry(a) -> Registry:
    """Registry from --definitions / --private-definitions (falling back to the environment)."""
    try:
        return Registry(getattr(a, "definitions", None) or None, getattr(a, "private_definitions", None))
    except FileNotFoundError as e:
        sys.exit(f"error: {e}")


def _private_arg(s) -> None:
    s.add_argument("--private-definitions", action="append", metavar="DIR",
                   help="folder of private dialects (your own forks or vendor files) to check against as well; "
                   "repeatable. Default: $MAVFORGE_PRIVATE_DEFINITIONS")


def _load_valid(path: str) -> Dialect:
    """Load a dialect for code or kit generation; refuse it if it has validation errors."""
    d = _load(path)
    errors = [x for x in validate(d, Registry()) if x.severity == "error"]
    if errors:
        for x in errors:
            print(f"{_c('error', 'ERROR')} {x.code}: {x.message}", file=sys.stderr)
        sys.exit(f"error: fix the {len(errors)} validation error(s) above first (mavforge validate {path})")
    return d


def _parse_value(text: str):
    t = text.strip()
    if t.startswith("["):
        return json.loads(t)
    try:
        return int(t, 0)
    except ValueError:
        try:
            return float(t)
        except ValueError:
            return t


def cmd_fetch(a):
    dest = Path(a.dest) if a.dest else default_definitions_dir()
    print(f"Downloading MAVLink definitions to {dest} ...")
    fetch_definitions(dest)
    print(f"{len(list(dest.glob('*.xml')))} files installed.")


def cmd_new(a):
    d = Dialect(name=a.name, includes=[] if a.no_include else [a.include], version=3, dialect=0)
    reg = Registry()
    mid = a.id if a.id is not None else (suggest_ids(d, reg, count=1) or [43000])[0]
    d.messages.append(Message(mid, a.message, "Describe what this message carries.",
                              [Field("time_usec", "uint64_t", "Timestamp (time since system boot).", units="us")]))
    out = Path(a.output or f"{a.name}.xml")
    save_dialect(d, out)
    print(f"Created {out} with {a.message} (id {mid}).")


def cmd_validate(a):
    d = _load(a.file)
    diags = validate(d, _registry(a))
    if a.json:
        print(json.dumps([x.to_dict() for x in diags], indent=2))
    else:
        for x in diags:
            if x.severity == "info" and not a.verbose:
                continue
            print(f"{_c(x.severity, x.severity.upper()):>8} {x.code}: {x.message}")
            if x.hint:
                print(_c("dim", f"         -> {x.hint}"))
        s = summary(diags)
        print(f"\n{s['error']} error(s), {s['warning']} warning(s), {s['info']} note(s)")
    sys.exit(1 if any(x.severity == "error" for x in diags) else 0)


def cmd_check(a):
    from . import check
    registry = _registry(a)
    if a.fetch_definitions and not registry.available:
        fetch_definitions(registry.directory)
    fmt = a.format
    if fmt == "auto":
        fmt = "github" if os.environ.get("GITHUB_ACTIONS") == "true" else "text"
    text, code, results = check.run(a.paths or ["."], registry, a.against, fmt, a.fail_on,
                                    a.allow_breaking, a.sarif, color=sys.stdout.isatty(), verbose=a.verbose)
    if text:
        print(text)
    if fmt in ("text", "github"):
        checked = [r for r in results if not r.skipped]
        n = {s: sum(f.severity == s for r in checked for f in r.findings) for s in check.SEVERITIES}
        print(f"{len(checked)} dialect file(s): {n['error']} error(s), {n['warning']} warning(s), "
              f"{n['notice']} notice(s)" + ("" if checked else " - no MAVLink XML found"))
    sys.exit(code)


def cmd_advise(a):
    d = _load(a.file)
    items = [x for x in validate(d, Registry()) if x.code.startswith("ADVISE_")]
    if not items:
        print("No suggestions: these messages look like they need to be custom.")
        return
    for x in items:
        print(f"{_c('info', 'advice')} {x.message}")
        print(_c("dim", f"       {x.hint}"))


def cmd_info(a):
    d = _load(a.file)
    for m in d.messages:
        print(f"{m.name}  id={m.id}  crc_extra={crc_extra(m)}  payload={payload_length(m, False)}..{payload_length(m)} bytes")
        for s in layout(m):
            ext = " (ext)" if s.field.extension else ""
            print(f"  {s.offset:4d} +{s.size:<3d} {s.field.type:<12} {s.field.name}{ext}")


def _find(d: Dialect, name: str) -> Message:
    m = d.message_by_name(name.upper())
    if m is None:
        sys.exit(f"error: no message {name} in {d.name}")
    return m


def cmd_simulate(a):
    d = _load(a.file)
    m = _find(d, a.message)
    enums = {e.name: e for e in d.enums}
    values = sample_values(m, enums) if a.sample else {}
    for kv in a.set or []:
        k, _, v = kv.partition("=")
        values[k] = _parse_value(v)
    try:
        fr = encode(m, values, version=1 if a.v1 else 2, sysid=a.sysid, compid=a.compid, seq=a.seq,
                    mavlink_version=d.version or 3)
    except EncodeError as e:
        sys.exit(f"error: {e}")
    print(fr.hex)
    if a.verbose:
        for s in fr.segments:
            print(f"  [{s.start:3d}:{s.end:3d}] {s.kind:<8} {s.label:<16} {fr.data[s.start:s.end].hex(' ').upper()}")
        print(f"  crc_extra={fr.crc_extra} checksum=0x{fr.crc:04X} payload {fr.payload_sent}/{fr.payload_full} bytes")


def cmd_decode(a):
    d = _load(a.file)
    try:
        res = decode(bytes.fromhex(a.hex.replace(" ", "")), {m.id: m for m in d.messages})
    except (ValueError, DecodeError) as e:
        sys.exit(f"error: {e}")
    print(json.dumps(res, indent=2))


def cmd_inspect(a):
    from .inspector import (InspectError, Inspector, Link, format_decoded, format_report,
                            inspect_file, run_live)
    d = _load(a.file)
    registry = _registry(a)
    if not registry.available:
        print(_c("warning", "note: upstream definitions not found (run `mavforge fetch-definitions`); "
                 "includes and unknown IDs cannot be named"), file=sys.stderr)
    ins = Inspector(d, registry, dialect_path=a.file)
    show = None
    if a.show is not None:
        want = {x.upper() for x in a.show}
        own = {m.name for m in d.messages}
        show = lambda dec: (dec["name"] in want) if want else (dec["name"] in own)  # noqa: E731

    def printer(dec):
        if show and show(dec):
            print(format_decoded(dec), flush=True)

    is_file = Path(a.source).is_file()
    try:
        if is_file:
            kind = inspect_file(ins, a.source, printer)
            source = f"{a.source} ({kind})"
        else:
            link = Link(a.source)
            print(_c("dim", f"listening on {a.source}" + (f" for {a.duration:g} s" if a.duration else "")
                     + " (Ctrl-C to stop)"), file=sys.stderr, flush=True)
            rec = open(a.record, "wb") if a.record else None

            def first(fr):
                st = ins.stats[fr.msgid]
                name = st.name or f"ID {fr.msgid}"
                print(_c("dim", f"  first {name} from {fr.sysid}/{fr.compid}"), file=sys.stderr, flush=True)

            try:
                run_live(link, ins, duration=a.duration, heartbeat=a.heartbeat, on_decoded=printer,
                         on_first=first if a.verbose else None, record=rec)
            except KeyboardInterrupt:
                pass
            finally:
                link.close()
                if rec:
                    rec.close()
            source = a.source
            if ins.closed:
                print(_c("dim", "the other end closed the connection"), file=sys.stderr)
    except (InspectError, OSError) as e:
        sys.exit(f"error: {e}")
    rep = ins.summary()
    if a.json:
        print(json.dumps(rep, indent=2, default=str))
    else:
        if show:
            print()
        print(format_report(rep, source, _c))
    missing = []
    for name in a.expect or []:
        row = next((r for r in rep["messages"] if r["name"] == name.upper()), None)
        if row is None or row["crc_ok"] == 0 or row["status"] != "ok":
            missing.append(name.upper())
    if missing:
        print(_c("error", f"expected messages not received intact: {', '.join(missing)}"), file=sys.stderr)
        sys.exit(1)
    if a.strict and any(f["severity"] == "drop" for f in rep["findings"]):
        sys.exit(1)


def cmd_generate(a):
    from .codegen import CodegenError, generate
    d = _load_valid(a.file)
    try:
        res = generate(d, Registry(), a.lang or ["C", "Python"], Path(a.output), a.wire_protocol)
    except CodegenError as e:
        print(e.log, file=sys.stderr)
        sys.exit(f"error: {e}")
    for r in res:
        print(f"{r.language:<11} -> {r.path}")


def cmd_docs(a):
    from . import docs
    d = _load_valid(a.file)
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{d.name}.md").write_text(docs.to_markdown(d))
    (out / f"{d.name}.html").write_text(docs.to_html(d))
    print(f"Wrote {out / (d.name + '.md')} and {out / (d.name + '.html')}")


def cmd_diff(a):
    from .diff import diff, verdict
    changes = diff(_load(a.old), _load(a.new))
    for ch in changes:
        kind = {"breaking": "error", "source": "warning", "compatible": "ok", "docs": "info"}[ch.level]
        print(f"{_c(kind, ch.level.upper()):>11} {ch.subject}: {ch.detail}")
    v = verdict(changes)
    print(f"\nVerdict: {v}")
    sys.exit(1 if v == "breaking" else 0)


def cmd_merge(a):
    from .merge import merge
    merged, conflicts = merge([_load(f) for f in a.files], a.name, _registry(a), expand_includes=a.expand)
    for c in conflicts:
        print(f"{_c(c.severity, c.severity.upper())} {c.kind}: {c.detail}")
    if a.output:
        save_dialect(merged, a.output)
        print(f"Wrote {a.output}: {len(merged.messages)} messages, {len(merged.enums)} enums")
    sys.exit(1 if any(c.severity == "error" for c in conflicts) else 0)


def _write_kit(files: dict[str, str], out: Path):
    for p, text in files.items():
        dst = out / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
        print(f"  {dst}")


def cmd_px4(a):
    from .integrations import px4
    _write_kit(px4.kit(_load_valid(a.file)), Path(a.output))


def cmd_mavsdk(a):
    from .integrations import mavsdk
    _write_kit(mavsdk.kit(_load_valid(a.file)), Path(a.output))


def cmd_qgc(a):
    from .integrations import qgc
    d = _load_valid(a.file)
    out = Path(a.output)
    _write_kit(qgc.kit(d, Registry()), out)
    (out / "setup_qgc.sh").chmod(0o755)
    for c in qgc.upstream_conflicts(d, Registry()):
        print(_c("warning", f"warning: {c} (QGC builds all.xml, so this will not compile)"))


def cmd_ardupilot(a):
    from .integrations import ardupilot, qgc
    d = _load_valid(a.file)
    out = Path(a.output)
    _write_kit(ardupilot.kit(d, Registry()), out)
    (out / "setup_ardupilot.sh").chmod(0o755)
    for c in qgc.upstream_conflicts(d, Registry()):
        print(_c("warning", f"warning: {c} (ArduPilot builds all.xml, so this will not compile)"))


def cmd_missionplanner(a):
    from .integrations import missionplanner
    _write_kit(missionplanner.kit(_load_valid(a.file)), Path(a.output))


def cmd_wireshark(a):
    from .codegen import CodegenError
    from .integrations import wireshark
    d = _load_valid(a.file)
    udp = a.udp_port or list(wireshark.DEFAULT_UDP_PORTS)
    tcp = a.tcp_port or list(wireshark.DEFAULT_TCP_PORTS)
    try:
        files = wireshark.kit(d, Registry(), udp, tcp)
    except ValueError as e:
        sys.exit(f"error: {e}")
    except CodegenError as e:
        print(e.log, file=sys.stderr)
        sys.exit(f"error: {e}")
    _write_kit(files, Path(a.output))


def cmd_bundle(a):
    from .bundle import build_bundle
    d = _load_valid(a.file)
    from .codegen import CodegenError
    try:
        data = build_bundle(d, Registry(), a.lang or ["C", "Python"], include_qgc=not a.no_qgc,
                            include_wireshark=not a.no_wireshark, include_ardupilot=not a.no_ardupilot,
                            include_missionplanner=not a.no_missionplanner)
    except CodegenError as e:
        print(e.log, file=sys.stderr)
        sys.exit(f"error: {e}")
    out = Path(a.output or f"{d.name}.zip")
    out.write_bytes(data)
    print(f"Wrote {out} ({len(data) // 1024} KiB)")


def cmd_suggest(a):
    d = _load(a.file) if a.file else Dialect("x")
    print(" ".join(str(i) for i in suggest_ids(d, _registry(a), start=a.start, count=a.count)))


def cmd_serve(a):
    import uvicorn
    print(f"MAVForge studio on http://{a.host}:{a.port}")
    uvicorn.run("mavforge.server:app", host=a.host, port=a.port, log_level="warning")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="mavforge", description="Design, validate, simulate and generate custom MAVLink messages.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("fetch-definitions", help="download upstream MAVLink XML (common.xml, ...)")
    s.add_argument("--dest")
    s.set_defaults(fn=cmd_fetch)

    s = sub.add_parser("new", help="scaffold a dialect with one message")
    s.add_argument("name"); s.add_argument("--message", default="MY_MESSAGE"); s.add_argument("--id", type=int)
    s.add_argument("--include", default="common.xml"); s.add_argument("--no-include", action="store_true")
    s.add_argument("-o", "--output")
    s.set_defaults(fn=cmd_new)

    s = sub.add_parser("validate", help="check a dialect for errors and conflicts")
    s.add_argument("file"); s.add_argument("--json", action="store_true"); s.add_argument("-v", "--verbose", action="store_true")
    _private_arg(s)
    s.set_defaults(fn=cmd_validate)

    s = sub.add_parser("check", help="CI / pre-commit: validate dialects and check compatibility against a git ref")
    s.add_argument("paths", nargs="*", help="dialect XML files or directories (default: .); non-MAVLink XML is skipped")
    s.add_argument("--against", metavar="REF", help="git ref to compare with, e.g. origin/main or a commit SHA")
    s.add_argument("--format", choices=["auto", "text", "github", "sarif", "json"], default="auto",
                   help="auto = github inside GitHub Actions, else text")
    s.add_argument("--fail-on", choices=["error", "warning"], default="error")
    s.add_argument("--allow-breaking", action="store_true", help="report breaking changes as warnings")
    s.add_argument("--sarif", metavar="FILE", help="also write SARIF to FILE")
    s.add_argument("--definitions", metavar="DIR", help="upstream message_definitions/v1.0 directory")
    s.add_argument("--fetch-definitions", action="store_true", help="download upstream definitions if missing")
    _private_arg(s)
    s.add_argument("-v", "--verbose", action="store_true", help="include informational notes from the validator")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("advise", help="suggest standard messages that could replace custom ones")
    s.add_argument("file"); s.set_defaults(fn=cmd_advise)

    s = sub.add_parser("info", help="show CRC_EXTRA, sizes and wire layout")
    s.add_argument("file"); s.set_defaults(fn=cmd_info)

    s = sub.add_parser("simulate", help="encode a message to a MAVLink frame")
    s.add_argument("file"); s.add_argument("message")
    s.add_argument("--set", action="append", metavar="FIELD=VALUE")
    s.add_argument("--sample", action="store_true", help="start from sample values")
    s.add_argument("--v1", action="store_true"); s.add_argument("--sysid", type=int, default=1)
    s.add_argument("--compid", type=int, default=1); s.add_argument("--seq", type=int, default=0)
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_simulate)

    s = sub.add_parser("decode", help="decode a hex frame using a dialect")
    s.add_argument("file"); s.add_argument("hex"); s.set_defaults(fn=cmd_decode)

    s = sub.add_parser("inspect", help="decode a live link or a .tlog with a dialect and explain dropped messages",
                       description="Read MAVLink from a telemetry log (.tlog), a raw capture, or a live link, decode it "
                       "with your dialect, and explain every message a receiver using your dialect would drop: "
                       "checksum mismatches (with the sender's CRC_EXTRA and the git commit it matches), IDs that "
                       "are missing from your includes, unknown IDs, signing, damaged frames and lost frames.")
    s.add_argument("file", help="dialect XML")
    s.add_argument("source", help="a .tlog or raw capture file, or a link: udpin:0.0.0.0:14550, udpout:HOST:PORT, "
                   "tcp:HOST:PORT, tcpin:HOST:PORT, serial:/dev/ttyUSB0:57600")
    s.add_argument("--duration", type=float, help="stop a live capture after this many seconds")
    s.add_argument("--show", nargs="*", metavar="MESSAGE",
                   help="print decoded messages as they arrive (default: your dialect's own messages)")
    s.add_argument("--heartbeat", action="store_true",
                   help="send a GCS HEARTBEAT once a second (some vehicles only stream to a ground station)")
    s.add_argument("--record", metavar="FILE.tlog", help="save the live capture as a .tlog")
    s.add_argument("--expect", action="append", metavar="MESSAGE",
                   help="exit 1 unless this message arrives and decodes (repeatable; for hardware-in-the-loop CI)")
    s.add_argument("--strict", action="store_true", help="exit 1 if any message would be dropped")
    s.add_argument("--json", action="store_true", help="print the report as JSON")
    s.add_argument("--definitions", help="upstream message_definitions/v1.0 directory")
    _private_arg(s)
    s.add_argument("-v", "--verbose", action="store_true", help="print each message ID when first seen")
    s.set_defaults(fn=cmd_inspect)

    s = sub.add_parser("generate", help="generate code with mavgen")
    s.add_argument("file"); s.add_argument("--lang", action="append", help="C, C++11, Python, Java, C#, TypeScript, JavaScript, Lua, Swift")
    s.add_argument("-o", "--output", default="generated"); s.add_argument("--wire-protocol", default="2.0", choices=["1.0", "2.0"])
    s.set_defaults(fn=cmd_generate)

    s = sub.add_parser("docs", help="write Markdown and HTML documentation")
    s.add_argument("file"); s.add_argument("-o", "--output", default="docs"); s.set_defaults(fn=cmd_docs)

    s = sub.add_parser("diff", help="compatibility check between two versions of a dialect")
    s.add_argument("old"); s.add_argument("new"); s.set_defaults(fn=cmd_diff)

    s = sub.add_parser("merge", help="merge dialects and report conflicts")
    s.add_argument("files", nargs="+"); s.add_argument("-o", "--output"); s.add_argument("--name", default="merged")
    s.add_argument("--expand", action="store_true", help="also merge in everything the files <include>")
    _private_arg(s)
    s.set_defaults(fn=cmd_merge)

    s = sub.add_parser("px4", help="write a PX4 integration kit")
    s.add_argument("file"); s.add_argument("-o", "--output", default="px4_kit"); s.set_defaults(fn=cmd_px4)

    s = sub.add_parser("mavsdk", help="write a typed MAVSDK (MavlinkDirect) client")
    s.add_argument("file"); s.add_argument("-o", "--output", default="mavsdk_kit"); s.set_defaults(fn=cmd_mavsdk)

    s = sub.add_parser("qgc", help="write a QGroundControl kit (fact groups + Fly View panel)")
    s.add_argument("file"); s.add_argument("-o", "--output", default="qgc_kit"); s.set_defaults(fn=cmd_qgc)

    s = sub.add_parser("ardupilot", help="write an ArduPilot kit (firmware setup script + Lua scripting)")
    s.add_argument("file"); s.add_argument("-o", "--output", default="ardupilot_kit"); s.set_defaults(fn=cmd_ardupilot)

    s = sub.add_parser("missionplanner", help="write a Mission Planner plugin (.cs, no rebuild needed)")
    s.add_argument("file"); s.add_argument("-o", "--output", default="missionplanner_plugin"); s.set_defaults(fn=cmd_missionplanner)

    s = sub.add_parser("wireshark", help="write a Wireshark Lua dissector for the dialect")
    s.add_argument("file"); s.add_argument("-o", "--output", default="wireshark")
    s.add_argument("--udp-port", action="append", help="UDP port or range to bind (repeatable; default 14550, 14580, 18570)")
    s.add_argument("--tcp-port", action="append", help="TCP port or range to bind (repeatable; default 5760-5763)")
    s.set_defaults(fn=cmd_wireshark)

    s = sub.add_parser("bundle", help="export dialect + code + docs + kits as a zip")
    s.add_argument("file"); s.add_argument("--lang", action="append"); s.add_argument("-o", "--output")
    s.add_argument("--no-qgc", action="store_true", help="leave out the QGroundControl kit")
    s.add_argument("--no-wireshark", action="store_true", help="leave out the Wireshark dissector")
    s.add_argument("--no-ardupilot", action="store_true", help="leave out the ArduPilot kit")
    s.add_argument("--no-missionplanner", action="store_true", help="leave out the Mission Planner plugin")
    s.set_defaults(fn=cmd_bundle)

    s = sub.add_parser("suggest-id", help="suggest free message ids")
    s.add_argument("file", nargs="?"); s.add_argument("--start", type=int, default=43000); s.add_argument("--count", type=int, default=5)
    _private_arg(s)
    s.set_defaults(fn=cmd_suggest)

    s = sub.add_parser("serve", help="run the web studio")
    s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_serve)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
