"""mavforge command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import __version__
from .codec import DecodeError, EncodeError, decode, encode, sample_values
from .crc import crc_extra
from .model import Dialect, Field, Message
from .registry import (Registry, default_definitions_dir, definitions_source, describe_source,
                       fetch_definitions)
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
    print(f"Downloading MAVLink definitions ({a.ref}) to {dest} ...")
    try:
        fetch_definitions(dest, ref=a.ref)
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"error: could not fetch {a.ref}: {e}")
    print(f"{len(list(dest.glob('*.xml')))} files installed.")
    print(describe_source(definitions_source(dest)))


def cmd_new(a):
    if a.example:
        out = Path(a.output or "examples/drone_health.xml")
        if out.exists() and not a.force:
            sys.exit(f"error: {out} already exists; use --force to overwrite it, or -o to write somewhere else")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((Path(__file__).parent / "data" / "drone_health.xml").read_bytes())
        print(f"Wrote the example dialect to {out} (message DRONE_HEALTH). Try: mavforge info {out}")
        return
    if not a.name:
        sys.exit("error: give the dialect a name (mavforge new my_dialect), or use --example")
    d = Dialect(name=a.name, includes=[] if a.no_include else [a.include], version=3, dialect=0)
    reg = Registry()
    mid = a.id if a.id is not None else (suggest_ids(d, reg, count=1) or [43000])[0]
    d.messages.append(Message(mid, a.message, "Describe what this message carries.",
                              [Field("time_usec", "uint64_t", "Timestamp (time since system boot).", units="us")]))
    out = Path(a.output or f"{a.name}.xml")
    if out.exists() and not a.force:
        sys.exit(f"error: {out} already exists; use --force to overwrite it, or -o to write somewhere else")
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
    if a.fetch_definitions:
        src = definitions_source(registry.directory)
        stale = a.definitions_ref and (src or {}).get("ref") != a.definitions_ref
        if not registry.available or stale:
            fetch_definitions(registry.directory, ref=a.definitions_ref or "master")
            registry = _registry(a)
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
        if registry.available:
            print(describe_source(definitions_source(registry.directory)))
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
    key = _signing_key(a, required=False) if (a.key or a.passphrase) else None
    if key is not None:
        from .signing import SigningError, sign
        if a.v1:
            sys.exit("error: MAVLink 1 frames cannot be signed")
        try:
            fr.data = sign(fr.data, key, link_id=a.link_id, timestamp=a.timestamp, crc_extra=fr.crc_extra)
        except SigningError as e:
            sys.exit(f"error: {e}")
        from .codec import Segment
        n = len(fr.data)
        fr.crc = int.from_bytes(fr.data[n - 15: n - 13], "little")
        fr.segments = [x for x in fr.segments if x.kind != "checksum"] + [
            Segment(n - 15, n - 13, "CHECKSUM", "checksum"), Segment(n - 13, n - 12, "LINK_ID", "signature"),
            Segment(n - 12, n - 6, "TIMESTAMP", "signature"), Segment(n - 6, n, "SIGNATURE", "signature")]
    print(fr.hex)
    if a.verbose:
        for s in fr.segments:
            print(f"  [{s.start:3d}:{s.end:3d}] {s.kind:<9} {s.label:<16} {fr.data[s.start:s.end].hex(' ').upper()}")
        print(f"  crc_extra={fr.crc_extra} checksum=0x{fr.crc:04X} payload {fr.payload_sent}/{fr.payload_full} bytes"
              + (", signed" if key is not None else ""))


def cmd_decode(a):
    d = _load(a.file)
    try:
        raw = bytes.fromhex(a.hex.replace(" ", ""))
        res = decode(raw, {m.id: m for m in d.messages})
    except (ValueError, DecodeError) as e:
        sys.exit(f"error: {e}")
    if res.get("known") and not res.get("crc_ok"):
        from .inspector import _frame_at
        frame, _ = _frame_at(raw, 0)
        extras = frame.matching_extras() if frame else []
        res["sender_crc_extra"] = extras
    print(json.dumps(res, indent=2))
    if res.get("known") and not res.get("crc_ok"):
        theirs = res.get("sender_crc_extra", [])
        head = (f"checksum mismatch: a receiver using this dialect would drop this frame.\n"
                f"  {res['name']}: your CRC_EXTRA is {res['crc_extra']}")
        if theirs:
            msg = (f"{head}; the sender's checksum fits CRC_EXTRA {', '.join(map(str, theirs))}.\n"
                   f"  Either the frame is damaged, or the sender was built from a different definition of "
                   f"{res['name']}\n  (a renamed, retyped, resized or reordered field). "
                   f"`mavforge inspect` on a log checks every frame and your git history.")
        else:
            msg = f"{head}, and no CRC_EXTRA fits the sender's checksum, so the frame is damaged."
        print(_c("warning", msg), file=sys.stderr)
    elif not res.get("known"):
        print(_c("warning", f"message id {res.get('msgid')} is not in this dialect, so the checksum cannot be checked."),
              file=sys.stderr)


def cmd_demo(a):
    from .demo import NEW_NAME, OLD_NAME, SECONDS, build_log, example_dialect_text
    from .inspector import Inspector, format_report, inspect_bytes
    from .xmlio import parse_dialect_string
    d = parse_dialect_string(example_dialect_text(), "drone_health")
    log = build_log()
    print(_c("dim", f"A made-up {SECONDS} s telemetry log, built in memory: a flight controller (1/1) and a "
             f"companion computer (1/191)\nwhose DRONE_HEALTH sender was built from an older definition "
             f"(field '{OLD_NAME}', since renamed '{NEW_NAME}').\n"
             f"Inspected with the example dialect (mavforge new --example writes it):\n"))
    reg = _registry(a)
    if not reg.available:
        print(_c("warning", "note: upstream definitions not found, so HEARTBEAT and ATTITUDE show as unknown; "
                 "run `mavforge fetch-definitions` first for the full picture\n"), file=sys.stderr)
    ins = Inspector(d, reg)
    inspect_bytes(ins, log, "demo.tlog")
    print(format_report(ins.summary(), "demo.tlog", _c))
    if a.save:
        Path(a.save).write_bytes(log)
        print(f"\nSaved the log to {a.save}: open it in the studio's Inspect log tab, or run "
              f"mavforge inspect examples/drone_health.xml {a.save}")
    else:
        print(_c("dim", "\nOn your own log: mavforge inspect my_dialect.xml flight.tlog   "
                 "(--save demo.tlog keeps this one)"))


def cmd_inspect(a):
    from .inspector import (InspectError, Inspector, Link, format_decoded, format_report,
                            inspect_file, run_live)
    d = _load(a.file)
    registry = _registry(a)
    if not registry.available:
        print(_c("warning", "note: upstream definitions not found (run `mavforge fetch-definitions`); "
                 "includes and unknown IDs cannot be named"), file=sys.stderr)
    ins = Inspector(d, registry, dialect_path=a.file, signing_key=_signing_key(a, required=False))
    show = None
    if a.show is not None:
        want = {x.upper() for x in a.show}
        own = {m.name for m in d.messages}
        show = lambda dec: (dec["name"] in want) if want else (dec["name"] in own)  # noqa: E731

    def printer(dec):
        if show and show(dec):
            print(format_decoded(dec), flush=True)

    is_file = Path(a.source).is_file()
    is_device = a.source.startswith("/dev/") or a.source.upper().startswith("COM") and a.source[3:].isdigit()
    is_link = a.source.split(":", 1)[0].lower() in ("udp", "udpin", "udpout", "tcp", "tcpin", "serial")
    if not is_file and not is_device and not is_link:
        sys.exit(f"error: no such file: {a.source}  (for a live link use udpin:, udpout:, tcp:, tcpin: or serial:)")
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


def _signing_key(a, required: bool = True) -> bytes | None:
    from .signing import SigningError, key_from_passphrase, parse_key
    try:
        if getattr(a, "key", None):
            return parse_key(a.key)
        if getattr(a, "passphrase", None):
            return key_from_passphrase(a.passphrase)
        env = os.environ.get("MAVFORGE_SIGNING_KEY")
        if env:
            return parse_key(env)
    except SigningError as e:
        sys.exit(f"error: {e}")
    if required:
        sys.exit("error: give the key with --key HEX or --passphrase TEXT (or $MAVFORGE_SIGNING_KEY)")
    return None


def _key_args(s, what: str) -> None:
    g = s.add_mutually_exclusive_group()
    g.add_argument("--key", metavar="HEX", help=f"32-byte signing key as 64 hex digits {what}")
    g.add_argument("--passphrase", metavar="TEXT",
                   help="make the key from a passphrase (SHA-256, as MAVProxy's `signing setup` does with a one-word passphrase)")


def cmd_signing(a):
    from .signing import (SigningError, key_from_passphrase, random_key, setup_signing_frame,
                          timestamp_now)
    if a.action == "key":
        key = key_from_passphrase(a.passphrase) if a.passphrase else random_key()
        if a.json:
            print(json.dumps({"key": key.hex(), "from": "passphrase" if a.passphrase else "random"}))
            return
        print(key.hex())
        if not a.passphrase:
            print(_c("dim", "random key: store it somewhere safe; it cannot be recovered from the vehicle"),
                  file=sys.stderr)
        return
    key = _signing_key(a)
    if a.action == "setup":
        ts = a.timestamp if a.timestamp is not None else timestamp_now()
        try:
            fr = setup_signing_frame(key, a.target_system, a.target_component, timestamp=ts,
                                     sysid=a.sysid, compid=a.compid)
        except (SigningError, EncodeError) as e:
            sys.exit(f"error: {e}")
        if a.output:
            Path(a.output).write_bytes(fr.data)
        if a.json:
            print(json.dumps({"frame": fr.data.hex(), "target_system": a.target_system,
                              "target_component": a.target_component, "initial_timestamp": ts}))
            return
        print(fr.hex)
        print(_c("dim", f"SETUP_SIGNING for system {a.target_system} component {a.target_component}, "
                 f"initial timestamp {ts}. It carries the key in clear text: send it over USB, not a radio. "
                 "ArduPilot ignores it while armed."), file=sys.stderr)
        return
    if a.action == "sign":
        from .signing import sign
        try:
            data = bytes.fromhex(a.hex.replace(" ", ""))
            out = sign(data, key, link_id=a.link_id,
                       timestamp=a.timestamp if a.timestamp is not None else None, crc_extra=a.crc_extra)
        except (ValueError, SigningError) as e:
            sys.exit(f"error: {e}")
        print(out.hex(" ").upper())
        return
    if a.action == "verify":
        from .signing import split, verify
        try:
            data = bytes.fromhex(a.hex.replace(" ", ""))
            sig = split(data)
        except (ValueError, SigningError) as e:
            sys.exit(f"error: {e}")
        if sig is None:
            sys.exit("error: the frame is not signed")
        ok = verify(data, key)
        import time as _t
        when = _t.strftime("%Y-%m-%d %H:%M:%S UTC", _t.gmtime(sig.unix_time))
        print(f"{'valid' if ok else 'INVALID'} signature, link {sig.link_id}, timestamp {sig.timestamp} ({when})")
        if not ok:
            sys.exit(1)


def cmd_budget(a):
    from .budget import BudgetError, Catalogue, capacity, format_budget, measure, parse_rates, plan
    d = _load(a.file) if a.file else None
    registry = _registry(a)
    try:
        cap = capacity(baud=a.baud, bytes_per_s=a.bytes_per_sec, efficiency=a.efficiency)
        if a.from_log:
            if a.rate:
                sys.exit("error: use --rate or --from-log, not both")
            rep = measure(a.from_log, d, registry, cap, headroom=a.headroom, sysid=a.sysid)
        else:
            rates = parse_rates(a.rate or [])
            if a.plan:
                try:
                    data = json.loads(Path(a.plan).read_text(encoding="utf-8"))
                except (OSError, ValueError) as e:
                    sys.exit(f"error: {a.plan}: {e}")
                if not isinstance(data, dict) or not all(isinstance(v, (int, float)) for v in data.values()):
                    sys.exit(f"error: {a.plan}: expected a JSON object of message name -> rate in Hz")
                rates = parse_rates([f"{k}={v}" for k, v in data.items()]) + rates
            if not rates:
                sys.exit("error: give the planned rates with --rate MESSAGE=HZ (repeatable), --plan FILE.json, "
                         "or measure them with --from-log FILE.tlog")
            cat = Catalogue(d, registry)
            entries = [(*cat.find(n), hz) for n, hz in rates]
            rep = plan(entries, cap, signed=a.signed, v1=a.v1, headroom=a.headroom)
    except (BudgetError, OSError) as e:
        sys.exit(f"error: {e}")
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print(format_budget(rep, _c))
    if a.strict and rep["verdict"] != "ok":
        sys.exit(1)


def cmd_command(a):
    from .command import CommandError, commands, describe, encode_command, fill, find, _enums
    d = _load(a.file)
    registry = _registry(a)
    if a.list or not a.name:
        own = [c for c in commands(d, registry) if a.all or c.source == "dialect"]
        if a.json:
            print(json.dumps([describe(c) for c in own], indent=2))
            return
        if not own:
            print(f"{d.name} defines no MAV_CMD entries" + ("" if a.all else " (--all lists the included ones too)"))
            return
        for c in own:
            info = describe(c)
            flags = f"  [{', '.join(info['flags'])}]" if info["flags"] else ""
            print(f"{c.value:>6}  {c.name}{flags}")
            for p in info["params"]:
                bits = [p.get("label") or "-"]
                if p.get("units"):
                    bits.append(p["units"])
                if p.get("enum"):
                    bits.append(p["enum"])
                rng = [p.get("minValue"), p.get("maxValue")]
                if any(rng):
                    bits.append(f"[{rng[0] or ''}..{rng[1] or ''}]")
                print(f"          param{p['index']}: {' '.join(bits)}")
        return
    given: dict[str, str] = {}
    for kv in a.param or []:
        k, sep, v = kv.partition("=")
        if not sep:
            sys.exit(f"error: {kv!r}: expected PARAM=VALUE (index, paramN or label)")
        if k in given:
            sys.exit(f"error: {k} is given twice")
        given[k] = v
    try:
        tgt = a.target.split("/")
        ts, tc = int(tgt[0]), int(tgt[1]) if len(tgt) > 1 else 0
        c = find(d, registry, a.name)
        vals = fill(c, given, _enums(d, registry))
        fr = encode_command(c, vals, target_system=ts, target_component=tc, use_int=a.int, frame=a.frame,
                            confirmation=a.confirmation, sysid=a.sysid, compid=a.compid, seq=a.seq)
    except (CommandError, EncodeError, ValueError) as e:
        sys.exit(f"error: {e}")
    key = _signing_key(a, required=False) if (a.key or a.passphrase) else None
    data = fr.data
    if key is not None:
        from .signing import sign
        data = sign(data, key, link_id=a.link_id, crc_extra=fr.crc_extra)
    if a.json:
        print(json.dumps({"command": c.name, "value": c.value, "message": "COMMAND_INT" if a.int else "COMMAND_LONG",
                          "params": [None if v != v else v for v in vals], "frame": data.hex()}))
        return
    print(data.hex(" ").upper())
    if a.verbose:
        print(f"  {'COMMAND_INT' if a.int else 'COMMAND_LONG'} {c.name} ({c.value}) to {ts}/{tc}")
        for i, v in enumerate(vals, 1):
            p = c.param(i) or {}
            label = p.get("label", "")
            units = f" {p['units']}" if p.get("units") else ""
            print(f"  param{i} = {v:g}{units}" + (f"  ({label})" if label else ""))


def cmd_doctor(a):
    from .doctor import format_doctor, run_doctor
    bauds = [int(b) for b in a.baud] if a.baud else None
    if a.can:
        from .dronecan import doctor_report
        if not a.json:
            print("Listening to the CAN bus (listen-only; nothing is sent onto the bus)...", file=sys.stderr)
        rep = doctor_report(a.can, bitrates=[a.can_bitrate] if a.can_bitrate else None, seconds=a.seconds or 5.0)
        print(json.dumps(rep, indent=2) if a.json else format_doctor(rep, _c))
        sys.exit(0 if rep["healthy"] else 1)
    if not a.json:
        print("Checking the link to the flight controller (this changes nothing)...", file=sys.stderr)
    rep = run_doctor(a.source, bauds=bauds, seconds=a.seconds or 2.0, probe=not a.no_probe)
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print(format_doctor(rep, _c))
    sys.exit(0 if rep["healthy"] or (a.no_probe and not any(c["status"] == "fail" for c in rep["checks"])) else 1)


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
    (out / f"{d.name}.md").write_text(docs.to_markdown(d), encoding="utf-8")
    (out / f"{d.name}.html").write_text(docs.to_html(d), encoding="utf-8")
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
        dst.write_text(text, encoding="utf-8", newline="\n")  # LF even on Windows: the kits hold bash scripts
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


# Top-level help lists the commands by task, the link problems first.
COMMAND_GROUPS: list[tuple[str, list[str]]] = [
    ("Messages not arriving? Start here", ["doctor", "inspect", "demo"]),
    ("Design and check a dialect", ["new", "validate", "check", "diff", "merge", "advise", "suggest-id",
                                    "info", "command", "budget"]),
    ("Frames and signing", ["simulate", "decode", "signing"]),
    ("Generate code and integration kits", ["generate", "docs", "ardupilot", "px4", "mavsdk", "qgc",
                                            "missionplanner", "wireshark", "bundle"]),
    ("Setup and studio", ["fetch-definitions", "serve"]),
]

_EPILOG = """examples:
  mavforge doctor                                 no heartbeat from the flight controller
  mavforge inspect my_dialect.xml flight.tlog     some messages missing: why each was dropped
  mavforge new my_dialect -o my_dialect.xml       start a dialect of your own

Run `mavforge COMMAND --help` for a command's options.
Docs: https://arnavv456.github.io/mavforge/docs/"""


class _TopParser(argparse.ArgumentParser):
    """Prints the commands grouped by COMMAND_GROUPS instead of one long list."""

    def format_help(self) -> str:
        sub = next(a for a in self._actions if isinstance(a, argparse._SubParsersAction))
        helps = {c.dest: c.help for c in sub._choices_actions}
        width = max(len(n) for n in helps) + 4
        out = [self.format_usage().rstrip(), "", self.description or "", ""]
        for title, names in COMMAND_GROUPS:
            out.append(f"{title}:")
            out += [f"  {n:<{width}}{helps[n]}" for n in names]
            out.append("")
        out += ["options:", "  -h, --help            show this help message and exit",
                "  --version             show the version and exit", "", self.epilog or ""]
        return "\n".join(out).rstrip() + "\n"


def build_parser() -> argparse.ArgumentParser:
    """The `mavforge` argument parser (also used to generate the CLI reference)."""
    from .dronecan import SLCAN_BITRATES
    p = _TopParser(prog="mavforge",
                   description="Find out why MAVLink messages are dropped, and design, check and ship\n"
                               "custom MAVLink messages.",
                   epilog=_EPILOG)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND", parser_class=argparse.ArgumentParser)

    s = sub.add_parser("fetch-definitions", help="download upstream MAVLink XML (common.xml, ...)")
    s.add_argument("--dest")
    s.add_argument("--ref", default="master",
                   help="branch, tag or full commit id of mavlink/mavlink to fetch (default: master); "
                        "pin a commit so checks give the same answer every day")
    s.set_defaults(fn=cmd_fetch)

    s = sub.add_parser("new", help="scaffold a dialect with one message")
    s.add_argument("name", nargs="?"); s.add_argument("--message", default="MY_MESSAGE"); s.add_argument("--id", type=int)
    s.add_argument("--example", action="store_true",
                   help="write the example dialect used in the README to examples/drone_health.xml")
    s.add_argument("--include", default="common.xml"); s.add_argument("--no-include", action="store_true")
    s.add_argument("-o", "--output"); s.add_argument("--force", action="store_true", help="overwrite an existing file")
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
    s.add_argument("--definitions-ref", default="",
                   help="with --fetch-definitions: the mavlink/mavlink branch, tag or commit to use "
                        "(re-downloads if the cached copy came from another ref)")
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
    _key_args(s, "to sign the frame")
    s.add_argument("--link-id", type=int, default=0, help="link ID for a signed frame")
    s.add_argument("--timestamp", type=int, help="signing timestamp, 10 us units since 2015 (default: now)")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_simulate)

    s = sub.add_parser("decode", help="decode a hex frame using a dialect")
    s.add_argument("file"); s.add_argument("hex"); s.set_defaults(fn=cmd_decode)

    s = sub.add_parser("demo", help="see what inspect finds, on a made-up log (no hardware needed)")
    s.add_argument("--save", metavar="FILE.tlog", help="also write the made-up log to a file")
    s.add_argument("--definitions", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_demo)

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
    _key_args(s, "to verify signed frames (default: $MAVFORGE_SIGNING_KEY)")
    s.add_argument("-v", "--verbose", action="store_true", help="print each message ID when first seen")
    s.set_defaults(fn=cmd_inspect)

    s = sub.add_parser("doctor", help="no heartbeat? check a companion computer's or radio's link to the flight controller",
                       description="Find out why a Raspberry Pi, Jetson, laptop or telemetry radio gets no heartbeat "
                                   "from a flight controller: serial port setup, permissions, the wiring and baud rate, "
                                   "and whether the link works in both directions. It changes nothing; each problem "
                                   "comes with the fix.")
    s.add_argument("source", nargs="?", help="a serial port (/dev/ttyAMA0, serial:/dev/ttyUSB0:57600, COM3) or a link "
                                             "(udpin:0.0.0.0:14550, tcp:127.0.0.1:5760). Default: every serial port found")
    s.add_argument("--baud", action="append", metavar="N", help="baud rate to try (repeatable; default: the common ones)")
    s.add_argument("--seconds", type=float, help="how long to listen at each baud rate or CAN bitrate "
                                                 "(default 2; with --can, 5)")
    s.add_argument("--no-probe", action="store_true", help="only check this computer's setup; do not open any port")
    s.add_argument("--can", metavar="DEVICE", help="instead, listen to a DroneCAN bus through an SLCAN device: a USB-CAN "
                                                   "adapter or a flight controller in SLCAN mode (/dev/ttyACM0, COM5). "
                                                   "Lists the nodes, their health and battery readings; prototype")
    s.add_argument("--can-bitrate", type=int, choices=sorted(SLCAN_BITRATES),
                   metavar="BPS", help="CAN bitrate (default: try 1000000, 500000, 250000, 125000)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("signing", help="MAVLink 2 signing: make a key, a SETUP_SIGNING frame, sign or verify a frame",
                       description="MAVLink 2 signing helpers. To check the signing on a link or a log, use "
                       "`mavforge inspect DIALECT SOURCE --key HEX`.")
    ss = s.add_subparsers(dest="action", required=True)
    k = ss.add_parser("key", help="print a new key (random, or from a passphrase)")
    k.add_argument("--passphrase", metavar="TEXT", help="derive the key from a passphrase, as MAVProxy does (MAVProxy uses only the first word)")
    k.add_argument("--json", action="store_true")
    k.set_defaults(fn=cmd_signing)
    k = ss.add_parser("setup", help="print the SETUP_SIGNING frame that gives a vehicle the key",
                      description="Print an unsigned SETUP_SIGNING frame (hex) that stores the key on the target. "
                      "It carries the key in clear text, so send it over USB. A key of all zeros with timestamp 0 "
                      "turns signing off on ArduPilot.")
    _key_args(k, "(default: $MAVFORGE_SIGNING_KEY)")
    k.add_argument("--target-system", type=int, default=1)
    k.add_argument("--target-component", type=int, default=0)
    k.add_argument("--timestamp", type=int, help="initial timestamp in 10 us units since 2015 (default: now)")
    k.add_argument("--sysid", type=int, default=255, help="sender system ID (default 255, a GCS)")
    k.add_argument("--compid", type=int, default=190, help="sender component ID (default 190, MAV_COMP_ID_MISSIONPLANNER)")
    k.add_argument("-o", "--output", metavar="FILE", help="also write the frame's bytes to FILE")
    k.add_argument("--json", action="store_true")
    k.set_defaults(fn=cmd_signing)
    k = ss.add_parser("sign", help="sign an unsigned MAVLink 2 frame (hex)")
    k.add_argument("hex")
    _key_args(k, "(default: $MAVFORGE_SIGNING_KEY)")
    k.add_argument("--link-id", type=int, default=0)
    k.add_argument("--timestamp", type=int, help="10 us units since 2015 (default: now)")
    k.add_argument("--crc-extra", type=int, help="the message's CRC_EXTRA (default: solved from the frame)")
    k.set_defaults(fn=cmd_signing)
    k = ss.add_parser("verify", help="check one signed frame (hex) against a key")
    k.add_argument("hex")
    _key_args(k, "(default: $MAVFORGE_SIGNING_KEY)")
    k.set_defaults(fn=cmd_signing)

    s = sub.add_parser("budget", help="link budget: will your message rates fit on the link?",
                       description="Add up the bytes per second your messages need at the rates you plan (or the "
                       "rates measured in a .tlog) and compare them with the link. Message names can come from your "
                       "dialect, its includes or any upstream dialect.")
    s.add_argument("file", nargs="?", help="dialect XML (optional when every message is upstream)")
    s.add_argument("--rate", action="append", metavar="MESSAGE=HZ", help="a planned stream, e.g. ATTITUDE=10 (repeatable)")
    s.add_argument("--plan", metavar="FILE.json", help='planned rates as JSON: {"ATTITUDE": 10, "GPS_RAW_INT": 5}')
    s.add_argument("--from-log", metavar="FILE.tlog", help="measure the rates and frame sizes in a telemetry log instead")
    s.add_argument("--sysid", type=int, help="with --from-log: count only this system's frames")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--baud", type=int, help="serial link baud rate (8N1: 10 bits per byte), e.g. 57600")
    g.add_argument("--bytes-per-sec", type=float, help="link capacity in bytes per second")
    s.add_argument("--efficiency", type=float, default=1.0,
                   help="fraction of the link rate left after the radio's own framing and error correction (default 1)")
    s.add_argument("--headroom", type=float, default=0.2,
                   help="fraction of the link to keep free for parameters, missions and retries (default 0.2)")
    s.add_argument("--signed", action="store_true", help="frames are signed (13 more bytes each)")
    s.add_argument("--v1", action="store_true", help="MAVLink 1 frames")
    s.add_argument("--strict", action="store_true", help="exit 1 unless the plan fits with the headroom kept")
    s.add_argument("--json", action="store_true")
    s.add_argument("--definitions", help="upstream message_definitions/v1.0 directory")
    _private_arg(s)
    s.set_defaults(fn=cmd_budget)

    s = sub.add_parser("command", help="list a dialect's MAV_CMD commands, or encode one as COMMAND_LONG/COMMAND_INT",
                       description="With a command name, print the COMMAND_LONG (or COMMAND_INT) frame that sends it. "
                       "Parameters are given by index (3, param3) or label, are checked against minValue/maxValue, "
                       "and accept enum entry names. Unset parameters take their default, else 0.")
    s.add_argument("file", help="dialect XML")
    s.add_argument("name", nargs="?", help="command name (with or without MAV_CMD_) or number")
    s.add_argument("--param", "-p", action="append", metavar="PARAM=VALUE")
    s.add_argument("--target", default="1/1", metavar="SYS/COMP", help="target system/component (default 1/1)")
    s.add_argument("--int", action="store_true", help="send as COMMAND_INT (params 5 and 6 as integers)")
    s.add_argument("--frame", type=int, default=0, help="MAV_FRAME for COMMAND_INT (default 0, MAV_FRAME_GLOBAL)")
    s.add_argument("--confirmation", type=int, default=0)
    s.add_argument("--sysid", type=int, default=255); s.add_argument("--compid", type=int, default=190)
    s.add_argument("--seq", type=int, default=0)
    _key_args(s, "to sign the frame")
    s.add_argument("--link-id", type=int, default=0)
    s.add_argument("--list", action="store_true", help="list the dialect's commands and their parameters")
    s.add_argument("--all", action="store_true", help="with --list: include commands from the includes")
    s.add_argument("--json", action="store_true"); s.add_argument("-v", "--verbose", action="store_true")
    s.add_argument("--definitions", help="upstream message_definitions/v1.0 directory")
    _private_arg(s)
    s.set_defaults(fn=cmd_command)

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
    return p


def main(argv: list[str] | None = None) -> None:
    # Output redirected to a file on Windows uses the ANSI code page; a dialect's text can hold
    # characters it lacks. Print those as "?" rather than fail half way through a report.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass
    a = build_parser().parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
