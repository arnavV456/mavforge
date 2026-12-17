"""Encode and decode MAVLink v1/v2 frames for any message definition."""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from typing import Any

from .crc import X25, crc_extra
from .model import Message
from .types import FLOAT_TYPES, PRIMITIVES
from .wire import layout

STX_V1 = 0xFE
STX_V2 = 0xFD


class EncodeError(ValueError):
    pass


@dataclass
class Segment:
    start: int
    end: int  # exclusive
    label: str
    kind: str  # header | field | checksum | padding


@dataclass
class Frame:
    data: bytes
    segments: list[Segment] = field(default_factory=list)
    crc: int = 0
    crc_extra: int = 0
    payload_full: int = 0
    payload_sent: int = 0

    @property
    def hex(self) -> str:
        return self.data.hex(" ").upper()


def _coerce_scalar(ftype: str, v: Any, name: str) -> Any:
    _, _, lo, hi = PRIMITIVES[ftype]
    if ftype in FLOAT_TYPES:
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise EncodeError(f"{name}: expected a number, got {v!r}")
        if ftype == "float" and math.isfinite(x) and abs(x) > 3.4028235e38:
            raise EncodeError(f"{name}: {x} does not fit in a float")
        return x
    try:
        if isinstance(v, str):
            x = int(v.strip(), 0)
        elif isinstance(v, float):
            if not v.is_integer():
                raise EncodeError(f"{name}: {v} is not an integer")
            x = int(v)
        else:
            x = int(v)
    except (TypeError, ValueError):
        raise EncodeError(f"{name}: expected an integer, got {v!r}")
    if not lo <= x <= hi:
        raise EncodeError(f"{name}: {x} is outside {ftype} range [{int(lo)}, {int(hi)}]")
    return x


def pack_payload(msg: Message, values: dict[str, Any], mavlink_version: int = 3) -> bytes:
    """Pack a full (untruncated) payload in wire order, little-endian."""
    out = bytearray()
    for slot in layout(msg):
        f, ft = slot.field, slot.field.ftype
        v = values.get(f.name)
        if ft.base == "uint8_t_mavlink_version":
            out += struct.pack("<B", mavlink_version & 0xFF)
            continue
        if ft.base == "char":
            if v is None:
                v = ""
            raw = v.encode("utf-8") if isinstance(v, str) else bytes(v)
            n = max(1, ft.array_length)
            if len(raw) > n:
                raise EncodeError(f"{f.name}: {len(raw)} bytes do not fit in char[{n}]")
            out += raw.ljust(n, b"\0")
            continue
        if ft.array_length:
            seq = list(v) if v is not None else []
            if len(seq) > ft.array_length:
                raise EncodeError(f"{f.name}: {len(seq)} values for {ft}")
            seq += [0] * (ft.array_length - len(seq))
            for i, item in enumerate(seq):
                out += struct.pack("<" + ft.struct_char,
                                   _coerce_scalar(ft.base, item, f"{f.name}[{i}]"))
        else:
            out += struct.pack("<" + ft.struct_char,
                               _coerce_scalar(ft.base, 0 if v is None else v, f.name))
    return bytes(out)


def encode(msg: Message, values: dict[str, Any], *, version: int = 2, seq: int = 0,
           sysid: int = 1, compid: int = 1, mavlink_version: int = 3) -> Frame:
    """Build a complete frame with a byte-level map of what each byte means."""
    for n, lo, hi in (("seq", 0, 255), ("sysid", 0, 255), ("compid", 0, 255)):
        val = {"seq": seq, "sysid": sysid, "compid": compid}[n]
        if not lo <= val <= hi:
            raise EncodeError(f"{n} must be 0..255")
    payload = pack_payload(msg, values, mavlink_version)
    full_len = len(payload)
    segs: list[Segment] = []
    cx = crc_extra(msg)

    if version == 1:
        if msg.id > 255:
            raise EncodeError(f"message id {msg.id} needs MAVLink 2 (v1 ids are 0..255)")
        base_len = sum(f.ftype.wire_size for f in msg.base_fields)
        payload = payload[:base_len]  # extensions are never sent over v1
        header = bytes([STX_V1, len(payload), seq, sysid, compid, msg.id])
        names = ["STX", "LEN", "SEQ", "SYSID", "COMPID", "MSGID"]
        for i, nm in enumerate(names):
            segs.append(Segment(i, i + 1, nm, "header"))
    elif version == 2:
        plen = len(payload)
        while plen > 1 and payload[plen - 1] == 0:
            plen -= 1
        payload = payload[:plen]
        header = bytes([STX_V2, len(payload), 0, 0, seq, sysid, compid,
                        msg.id & 0xFF, (msg.id >> 8) & 0xFF, (msg.id >> 16) & 0xFF])
        for i, nm in enumerate(["STX", "LEN", "INCOMPAT_FLAGS", "COMPAT_FLAGS", "SEQ",
                                "SYSID", "COMPID"]):
            segs.append(Segment(i, i + 1, nm, "header"))
        segs.append(Segment(7, 10, "MSGID", "header"))
    else:
        raise EncodeError("version must be 1 or 2")

    hl = len(header)
    for slot in layout(msg):
        s, e = slot.offset, slot.offset + slot.size
        if s >= len(payload):
            continue
        segs.append(Segment(hl + s, hl + min(e, len(payload)), slot.field.name, "field"))

    crc = X25(header[1:] + payload).accumulate([cx]).crc
    data = header + payload + struct.pack("<H", crc)
    segs.append(Segment(len(data) - 2, len(data), "CHECKSUM", "checksum"))
    return Frame(data, segs, crc, cx, full_len, len(payload))


class DecodeError(ValueError):
    pass


def _unpacker(msg: Message) -> tuple[int, list[tuple[str, int, int, str, str | None]], list[str]]:
    """(full payload length, [(name, offset, end, kind, struct format)], declaration order) for msg.

    Cached on the fields' names, types and extension flags, so an edited message gets a new one."""
    key = (msg.name, tuple((f.name, f.type, f.extension) for f in msg.fields))
    hit = _UNPACKERS.get(key)
    if hit is None:
        slots = []
        for slot in layout(msg):
            ft = slot.field.ftype
            if ft.base == "char":
                slots.append((slot.field.name, slot.offset, slot.offset + slot.size, "char", None))
            elif ft.array_length:
                slots.append((slot.field.name, slot.offset, slot.offset + slot.size, "array",
                              "<%d%s" % (ft.array_length, ft.struct_char)))
            else:
                slots.append((slot.field.name, slot.offset, slot.offset + slot.size, "scalar", "<" + ft.struct_char))
        hit = (sum(f.ftype.wire_size for f in msg.fields), slots, [f.name for f in msg.fields])
        if len(_UNPACKERS) > 4096:
            _UNPACKERS.clear()
        _UNPACKERS[key] = hit
    return hit


_UNPACKERS: dict = {}


def _unpack_payload(msg: Message, payload: bytes) -> dict[str, Any]:
    full, slots, order = _unpacker(msg)
    payload = payload.ljust(full, b"\0")  # undo v2 zero truncation
    out: dict[str, Any] = {}
    for name, s, e, kind, fmt in slots:
        if kind == "char":
            out[name] = payload[s:e].split(b"\0", 1)[0].decode("utf-8", "replace")
        elif kind == "array":
            out[name] = list(struct.unpack_from(fmt, payload, s))
        else:
            out[name] = struct.unpack_from(fmt, payload, s)[0]
    # Report in declaration order, which is what users think in.
    return {n: out[n] for n in order}


def decode(data: bytes, messages: dict[int, Message]) -> dict[str, Any]:
    """Decode one frame. Returns header fields, field values and CRC status."""
    if not data:
        raise DecodeError("empty buffer")
    if data[0] == STX_V2:
        if len(data) < 12:
            raise DecodeError("frame shorter than a MAVLink 2 header")
        plen, incompat, compat, seq, sysid, compid = data[1:7]
        msgid = data[7] | (data[8] << 8) | (data[9] << 16)
        hl, version = 10, 2
    elif data[0] == STX_V1:
        if len(data) < 8:
            raise DecodeError("frame shorter than a MAVLink 1 header")
        plen, seq, sysid, compid, msgid = data[1:6]
        incompat = compat = 0
        hl, version = 6, 1
    else:
        raise DecodeError(f"bad start byte 0x{data[0]:02X} (expected 0xFD or 0xFE)")
    end = hl + plen + 2
    if len(data) < end:
        raise DecodeError(f"frame truncated: need {end} bytes, have {len(data)}")
    signed = bool(incompat & 0x01)
    payload = data[hl: hl + plen]
    received_crc = struct.unpack("<H", data[hl + plen: end])[0]
    result: dict[str, Any] = {
        "version": version, "length": plen, "incompat_flags": incompat,
        "compat_flags": compat, "seq": seq, "sysid": sysid, "compid": compid,
        "msgid": msgid, "signed": signed, "received_crc": received_crc,
    }
    msg = messages.get(msgid)
    if msg is None:
        result.update(known=False, crc_ok=None)
        return result
    cx = crc_extra(msg)
    calc = X25(data[1: hl + plen]).accumulate([cx]).crc
    result.update(known=True, name=msg.name, crc_extra=cx, calculated_crc=calc,
                  crc_ok=calc == received_crc, fields=_unpack_payload(msg, payload))
    return result


def sample_values(msg: Message, enums: dict | None = None) -> dict[str, Any]:
    """Plausible non-zero values, so the simulator shows something useful."""
    vals: dict[str, Any] = {}
    for i, f in enumerate(msg.fields):
        ft = f.ftype
        if f.enum and enums and f.enum in enums and not ft.array_length:
            entries = enums[f.enum].resolved_entries()
            if entries:
                vals[f.name] = entries[min(1, len(entries) - 1)].value
                continue
        if ft.base == "char":
            vals[f.name] = f.name[: max(1, ft.array_length)]
            continue
        if ft.base in FLOAT_TYPES:
            base = round(1.5 * (i + 1), 2)
        else:
            hi = PRIMITIVES[ft.base][3]
            base = min(int(hi), 10 * (i + 1))
        vals[f.name] = [base] * ft.array_length if ft.array_length else base
    return vals
