"""Should this be a custom message at all?

A custom message means forking or patching every component that touches it:
firmware, ground station, SDKs. For small payloads the standard "carrier"
messages already work end to end, and sometimes upstream already has the
message. This module spots those cases. Findings are advice (info level):
a custom message is still the right call when you need typed fields, enums,
or tight bandwidth.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .model import Dialect, Message
from .types import parse_type

# Field names that say nothing about what a message is for.
_GENERIC = {"time_boot_ms", "time_usec", "timestamp", "target_system", "target_component",
            "id", "index", "count", "status", "type", "flags", "seq"}
_TIME_RE = re.compile(r"^(time|timestamp)(_|$)|_(ms|us|usec|ns)$")
_INT_TYPES_FIT_FLOAT = {"uint8_t", "int8_t", "uint16_t", "int16_t"}


@dataclass
class Advice:
    code: str
    message: str
    hint: str


def _is_time(f) -> bool:
    return bool(_TIME_RE.search(f.name)) or (f.units or "") in ("ms", "us", "s", "ns")


def _shape(m: Message) -> dict:
    """Count what a message carries, ignoring timestamps and extension fields."""
    values, texts, blobs, enums = [], [], [], []
    for f in m.fields:
        try:
            t = parse_type(f.type)
        except ValueError:
            return {}
        if f.extension or _is_time(f):
            continue
        if t.base == "char":
            texts.append(f)
        elif t.array_length and t.base in ("uint8_t", "int8_t") and t.array_length >= 16:
            blobs.append(f)
        elif f.enum:
            enums.append(f)
        else:
            values.append((f, t))
    n_values = sum(t.array_length or 1 for _, t in values)
    floaty = all(t.base in ("float",) or t.base in _INT_TYPES_FIT_FLOAT for _, t in values)
    ints32 = all(t.base in _INT_TYPES_FIT_FLOAT | {"int32_t", "uint8_t"} and not t.array_length
                 for _, t in values)
    return {"values": values, "n_values": n_values, "texts": texts, "blobs": blobs,
            "enums": enums, "floaty": floaty, "ints32": ints32}


def advise_message(m: Message, upstream: list[tuple[str, Message]] | None = None) -> list[Advice]:
    out: list[Advice] = []
    s = _shape(m)
    if not s:
        return out
    nv, texts, blobs, enums = s["n_values"], s["texts"], s["blobs"], s["enums"]
    no_extras = not enums and not blobs and len(texts) <= 1

    if nv == 1 and no_extras:
        f, t = s["values"][0]
        carrier = "NAMED_VALUE_INT" if s["ints32"] and t.base != "float" else "NAMED_VALUE_FLOAT"
        out.append(Advice(
            "ADVISE_NAMED_VALUE",
            f"{m.name} carries a single value ({f.name}); {carrier} (id {251 if carrier.endswith('FLOAT') else 252}) can carry it with a 10-character name",
            "Works today with no firmware, QGC or SDK changes: Mission Planner and the QGC MAVLink "
            "Inspector display it, ArduPilot Lua sends it with gcs:send_named_float(), and PX4 "
            "publishes the debug_key_value uORB topic as NAMED_VALUE_FLOAT. Keep a custom message "
            "if you send it at a high rate (each value costs a full packet)."))
    elif 2 <= nv <= 3 and no_extras and s["floaty"]:
        out.append(Advice(
            "ADVISE_DEBUG_VECT",
            f"{m.name} carries {nv} numeric values; DEBUG_VECT (id 250: name, time_usec, x, y, z) can carry them",
            "No custom build needed: PX4 publishes the debug_vect uORB topic as DEBUG_VECT and QGC's "
            "MAVLink Inspector plots it. Field names become x/y/z, so document the mapping."))
    elif 4 <= nv <= 58 and no_extras and s["floaty"] and not texts:
        out.append(Advice(
            "ADVISE_DEBUG_FLOAT_ARRAY",
            f"{m.name} carries {nv} numeric values; while prototyping, DEBUG_FLOAT_ARRAY (id 350, up to 58 floats) can carry them",
            "Upstream marks DEBUG_FLOAT_ARRAY as not for production. It avoids a custom build during "
            "early testing; switch to this custom message once the fields settle."))
    if blobs and nv <= 2 and not enums:
        b = blobs[0]
        out.append(Advice(
            "ADVISE_TUNNEL",
            f"{m.name} is mostly opaque bytes ({b.name}); TUNNEL (id 385, 128-byte payload) is the standard carrier for that",
            "Pick a payload_type of 32768 or more for private experiments, or register a block in "
            "MAV_TUNNEL_PAYLOAD_TYPE upstream. Routers forward TUNNEL without knowing your format."))
    if texts and nv == 0 and not enums and not blobs and len(m.fields) <= 2:
        out.append(Advice(
            "ADVISE_STATUSTEXT",
            f"{m.name} only carries text; STATUSTEXT (id 253) is shown by every ground station",
            "STATUSTEXT has a severity, 50 characters per chunk, and chunking (id, chunk_seq) for longer text."))

    if upstream:
        mine = {f.name for f in m.fields} - _GENERIC
        best = []
        for dn, um in upstream:
            if um.name == m.name or um.deprecated:
                continue
            theirs = {f.name for f in um.fields} - _GENERIC
            shared = mine & theirs
            if len(shared) < 2 or not mine:
                continue
            covered = len(shared) / len(mine)          # how much of my message upstream has
            jaccard = len(shared) / len(mine | theirs)  # how alike the two are overall
            if (len(shared) >= 3 and covered >= 0.6) or jaccard >= 0.5:
                best.append((covered, jaccard, dn, um, sorted(shared)))
        best.sort(key=lambda x: (-x[0], -x[1]))
        for _, _, dn, um, shared in best[:2]:
            out.append(Advice(
                "ADVISE_SIMILAR_UPSTREAM",
                f"{m.name} looks like {um.name} (id {um.id}, {dn}.xml): shared fields {', '.join(shared)}",
                "If the standard message fits, use it: autopilots, ground stations and SDKs already "
                "handle it. If it almost fits, consider proposing an extension field upstream."))
    return out


def advise(d: Dialect, upstream: list[tuple[str, Message]] | None = None) -> list[tuple[int, Advice]]:
    """(message index, advice) for every message in ``d``."""
    return [(i, a) for i, m in enumerate(d.messages) for a in advise_message(m, upstream)]
