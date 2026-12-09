"""Wire layout: MAVLink sorts base fields by element size (largest first)."""

from __future__ import annotations

from dataclasses import dataclass

from .model import Field, Message


def ordered_fields(msg: Message) -> list[Field]:
    base = msg.base_fields
    # Python's sort is stable, so equal-size fields keep declaration order,
    # matching mavparse's sorted(..., reverse=True).
    ordered = sorted(base, key=lambda f: f.ftype.element_size, reverse=True)
    return ordered + msg.extension_fields


@dataclass
class SlotInfo:
    field: Field
    offset: int
    size: int


def layout(msg: Message) -> list[SlotInfo]:
    out, off = [], 0
    for f in ordered_fields(msg):
        size = f.ftype.wire_size
        out.append(SlotInfo(f, off, size))
        off += size
    return out


def payload_length(msg: Message, include_extensions: bool = True) -> int:
    fields = msg.fields if include_extensions else msg.base_fields
    return sum(f.ftype.wire_size for f in fields)


def was_reordered(msg: Message) -> bool:
    return [f.name for f in ordered_fields(msg)] != [f.name for f in msg.fields]
