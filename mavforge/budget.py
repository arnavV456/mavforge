"""Link budget: will the messages you plan to stream fit on the link?

Each message costs (frame size x rate) bytes per second. A MAVLink 2 frame is
10 header bytes + payload + 2 checksum bytes, plus 13 when signed; MAVLink 1 is
6 + payload + 2. MAVLink 2 trims trailing zero bytes from the payload, so real
frames can be shorter than the worst case used here (a full payload); a
measured log (:func:`measure`) uses the real sizes.

A serial link sends 10 bits per byte (8N1: start bit, 8 data bits, stop bit), so
57600 baud carries 5760 bytes per second. Radios add their own framing and
error correction; give that as ``efficiency`` (the fraction of the serial rate
that gets through) if you know it for your radio.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .model import Dialect, Message
from .registry import Registry
from .wire import payload_length

V2_OVERHEAD = 12  # 10 header + 2 checksum
V1_OVERHEAD = 8   # 6 header + 2 checksum
SIGNATURE = 13


class BudgetError(ValueError):
    pass


@dataclass
class Capacity:
    bytes_per_s: float
    label: str


def capacity(*, baud: int | None = None, bytes_per_s: float | None = None,
             efficiency: float = 1.0) -> Capacity:
    if (baud is None) == (bytes_per_s is None):
        raise BudgetError("give the link speed as a baud rate or as bytes per second (one of them)")
    if not 0 < efficiency <= 1:
        raise BudgetError("efficiency must be in (0, 1]")
    if baud is not None:
        if baud <= 0:
            raise BudgetError("the baud rate must be positive")
        raw, label = baud / 10, f"{baud} baud serial (8N1, {baud // 10} B/s)"
    else:
        if bytes_per_s <= 0:
            raise BudgetError("bytes per second must be positive")
        raw, label = float(bytes_per_s), f"{bytes_per_s:g} B/s"
    if efficiency < 1:
        label += f" x {efficiency:g} efficiency"
    return Capacity(raw * efficiency, label)


def frame_size(msg: Message, *, signed: bool = False, v1: bool = False) -> int:
    """Worst-case bytes on the wire for one frame (full payload)."""
    if v1:
        if msg.id > 255:
            raise BudgetError(f"{msg.name} (ID {msg.id}) cannot be sent over MAVLink 1")
        if signed:
            raise BudgetError("MAVLink 1 frames cannot be signed")
        return V1_OVERHEAD + payload_length(msg, include_extensions=False)
    return V2_OVERHEAD + payload_length(msg) + (SIGNATURE if signed else 0)


class Catalogue:
    """Finds messages by name: your dialect first, then its includes, then any upstream dialect."""

    def __init__(self, dialect: Dialect | None, registry: Registry | None):
        self.by_name: dict[str, tuple[Message, str]] = {}
        reg = registry if registry is not None and registry.available else None
        if reg is not None:
            for name, entries in reg.messages_by_name().items():
                dn, m = entries[0]
                self.by_name[name] = (m, f"upstream:{dn}.xml")
            if dialect is not None:
                try:
                    for inc in reg.closure(dialect.includes):
                        for m in inc.messages:
                            self.by_name[m.name] = (m, f"include:{inc.name}.xml")
                except FileNotFoundError:
                    pass
        if dialect is not None:
            for m in dialect.messages:
                self.by_name[m.name] = (m, "dialect")
        self.by_id = {m.id: (m, src) for m, src in self.by_name.values()}

    def find(self, name: str) -> tuple[Message, str]:
        key = name.strip().upper()
        if key.isdigit() and int(key) in self.by_id:
            return self.by_id[int(key)]
        if key not in self.by_name:
            raise BudgetError(f"no message {name!r} in the dialect, its includes or upstream "
                              "(run `mavforge fetch-definitions` for upstream messages)")
        return self.by_name[key]


def parse_rates(items: list[str]) -> list[tuple[str, float]]:
    out = []
    for it in items:
        name, sep, hz = it.partition("=")
        if not sep or not name.strip():
            raise BudgetError(f"{it!r}: expected MESSAGE=RATE_HZ, e.g. ATTITUDE=10")
        try:
            r = float(hz)
        except ValueError:
            raise BudgetError(f"{it!r}: the rate must be a number (Hz)")
        if not r > 0:
            raise BudgetError(f"{it!r}: the rate must be positive")
        out.append((name.strip(), r))
    return out


def _verdict(util: float, headroom: float) -> str:
    if util > 1:
        return "over"
    if util > 1 - headroom:
        return "tight"
    return "ok"


def plan(entries: list[tuple[Message, str, float]], cap: Capacity, *, signed: bool = False,
         v1: bool = False, headroom: float = 0.2) -> dict:
    """Budget for (message, source, rate_hz) entries."""
    if not 0 <= headroom < 1:
        raise BudgetError("headroom must be in [0, 1)")
    seen: set[int] = set()
    rows = []
    for msg, src, hz in entries:
        if msg.id in seen:
            raise BudgetError(f"{msg.name} is listed twice")
        seen.add(msg.id)
        size = frame_size(msg, signed=signed, v1=v1)
        rows.append({"msgid": msg.id, "name": msg.name, "source": src, "rate_hz": hz,
                     "frame_bytes": size, "min_frame_bytes": (V1_OVERHEAD + payload_length(msg, False)) if v1
                     else V2_OVERHEAD + 1 + (SIGNATURE if signed else 0),
                     "bytes_per_s": size * hz})
    return _finish(rows, cap, headroom, {"signed": signed, "mavlink": 1 if v1 else 2, "measured": False})


def _finish(rows: list[dict], cap: Capacity, headroom: float, extra: dict) -> dict:
    total = sum(r["bytes_per_s"] for r in rows)
    usable = cap.bytes_per_s * (1 - headroom)
    for r in rows:
        r["share"] = r["bytes_per_s"] / total if total else 0.0
        # The fastest this message could go with everything else unchanged and the headroom kept.
        room = usable - (total - r["bytes_per_s"])
        r["max_rate_hz"] = room / r["frame_bytes"] if room > 0 and r["frame_bytes"] else 0.0
    rows.sort(key=lambda r: -r["bytes_per_s"])
    util = total / cap.bytes_per_s
    out = {"link": cap.label, "capacity_bytes_per_s": cap.bytes_per_s, "headroom": headroom,
           "total_bytes_per_s": total, "utilisation": util, "verdict": _verdict(util, headroom),
           "messages": rows, **extra}
    if total > usable and total:
        out["scale_to_fit"] = usable / total
    return out


def measure(path: str | Path, dialect: Dialect | None, registry: Registry | None, cap: Capacity,
            *, headroom: float = 0.2, sysid: int | None = None) -> dict:
    """Budget from a recorded log: the real frame sizes and rates it contains."""
    from .inspector import Inspector, inspect_file
    from .model import Dialect as _D
    d = dialect if dialect is not None else _D(name="none", includes=["all.xml"])
    ins = Inspector(d, registry)
    if sysid is not None:
        orig = ins.add

        def add(fr):  # count only the chosen system, but time the whole log
            if fr.sysid == sysid:
                return orig(fr)
            if fr.t is not None:
                ins.first_t = fr.t if ins.first_t is None else min(ins.first_t, fr.t)
                ins.last_t = fr.t if ins.last_t is None else max(ins.last_t, fr.t)
            return None
        ins.add = add  # type: ignore[method-assign]
    inspect_file(ins, path)
    dur = ins.duration()
    if not dur or dur <= 0:
        raise BudgetError("the log has no timestamps (a .tlog is needed to measure rates)")
    rows = []
    for mid, st in ins.stats.items():
        nbytes = sum(n * c for n, c in st.lengths.items()) + st.v1 * V1_OVERHEAD + st.v2 * V2_OVERHEAD \
            + st.signed * SIGNATURE
        rows.append({"msgid": mid, "name": st.name or f"ID {mid}", "source": st.source,
                     "rate_hz": st.frames / dur, "frame_bytes": nbytes / st.frames,
                     "bytes_per_s": nbytes / dur, "frames": st.frames})
    return _finish(rows, cap, headroom, {"measured": True, "duration_s": dur, "frames": ins.total,
                                         "sysid": sysid})


def format_budget(rep: dict, color=None) -> str:
    c = color or (lambda kind, s: s)
    lines = [f"Link: {rep['link']}"]
    if rep.get("measured"):
        who = f", system {rep['sysid']}" if rep.get("sysid") is not None else ""
        lines.append(f"Measured from a log: {rep['frames']} frames over {rep['duration_s']:.1f} s{who}")
    else:
        lines.append(f"MAVLink {rep['mavlink']}{', signed' if rep['signed'] else ''}; "
                     "worst-case frame sizes (full payload)")
    lines.append("")
    lines.append(f"  {'Message':<30} {'Rate':>9} {'Frame':>7} {'B/s':>9} {'Share':>6} {'Max rate':>10}")
    for r in rep["messages"]:
        fb = f"{r['frame_bytes']:.0f}" if rep.get("measured") else str(r["frame_bytes"])
        mx = f"{r['max_rate_hz']:>8.1f}Hz" if r["max_rate_hz"] > 0 else f"{'-':>10}"
        lines.append(f"  {r['name'][:30]:<30} {r['rate_hz']:>7.2f}Hz {fb:>6}B {r['bytes_per_s']:>9.1f} "
                     f"{100 * r['share']:>5.1f}% {mx}")
    lines.append("")
    pct = 100 * rep["utilisation"]
    kind = {"ok": "ok", "tight": "warning", "over": "error"}[rep["verdict"]]
    lines.append(f"Total {rep['total_bytes_per_s']:.1f} B/s of {rep['capacity_bytes_per_s']:.1f} B/s: "
                 + c(kind, f"{pct:.1f}% used"))
    keep = 100 * (1 - rep["headroom"])
    if rep["verdict"] == "over":
        lines.append(c("error", f"Does not fit. Scale every rate by {rep['scale_to_fit']:.2f} "
                       f"(or cut the largest streams) to use {keep:.0f}% of the link."))
    elif rep["verdict"] == "tight":
        lines.append(c("warning", f"Fits, but uses more than {keep:.0f}% of the link: there is little room "
                       "for parameter and mission traffic, retries or a weak signal."))
    else:
        lines.append(c("ok", f"Fits with {100 - pct:.0f}% of the link to spare."))
    lines.append("Max rate: the fastest each message could go with the others unchanged, "
                 f"keeping {100 * rep['headroom']:.0f}% headroom.")
    return "\n".join(lines)
