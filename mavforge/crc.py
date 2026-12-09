"""CRC-16/MCRF4XX (the "X.25" checksum used by MAVLink) and CRC_EXTRA."""

from __future__ import annotations

from .model import Message


class X25:
    def __init__(self, data: bytes | None = None):
        self.crc = 0xFFFF
        if data:
            self.accumulate(data)

    def accumulate(self, data: bytes | bytearray | list[int]) -> "X25":
        crc = self.crc
        for b in data:
            tmp = (b ^ (crc & 0xFF)) & 0xFF
            tmp = (tmp ^ (tmp << 4)) & 0xFF
            crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF
        self.crc = crc
        return self

    def accumulate_str(self, s: str) -> "X25":
        return self.accumulate(s.encode("ascii"))


def crc_extra(msg: Message) -> int:
    """Seed byte that changes whenever the message's wire layout changes.

    Hashes the message name and every non-extension field (in wire order):
    type, name and array length. Descriptions, units and extension fields are
    not included, so editing them keeps compatibility.
    """
    from .wire import ordered_fields

    c = X25().accumulate_str(msg.name + " ")
    for f in ordered_fields(msg):
        if f.extension:
            break
        ft = f.ftype
        c.accumulate_str(ft.crc_type + " ")
        c.accumulate_str(f.name + " ")
        if ft.array_length:
            c.accumulate([ft.array_length])
    return (c.crc & 0xFF) ^ (c.crc >> 8)
