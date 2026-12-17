"""MAVLink primitive field types and helpers for parsing ``type[N]`` strings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

# type name -> (struct format char, size in bytes, min, max)
PRIMITIVES: dict[str, tuple[str, int, float, float]] = {
    "int8_t": ("b", 1, -(2**7), 2**7 - 1),
    "uint8_t": ("B", 1, 0, 2**8 - 1),
    "int16_t": ("h", 2, -(2**15), 2**15 - 1),
    "uint16_t": ("H", 2, 0, 2**16 - 1),
    "int32_t": ("i", 4, -(2**31), 2**31 - 1),
    "uint32_t": ("I", 4, 0, 2**32 - 1),
    "int64_t": ("q", 8, -(2**63), 2**63 - 1),
    "uint64_t": ("Q", 8, 0, 2**64 - 1),
    "float": ("f", 4, float("-inf"), float("inf")),
    "double": ("d", 8, float("-inf"), float("inf")),
    "char": ("c", 1, 0, 255),
    # Special: a uint8_t whose value is fixed to the dialect <version>.
    "uint8_t_mavlink_version": ("B", 1, 0, 255),
}

INTEGER_TYPES = {t for t in PRIMITIVES if t not in ("float", "double", "char")}
FLOAT_TYPES = {"float", "double"}

# Types offered in editors (the special version type is excluded on purpose).
EDITOR_TYPES = [
    "uint8_t", "int8_t", "uint16_t", "int16_t", "uint32_t", "int32_t",
    "uint64_t", "int64_t", "float", "double", "char",
]

_TYPE_RE = re.compile(r"^\s*([A-Za-z0-9_]+)\s*(?:\[\s*(\d+)\s*\])?\s*$")


@dataclass(frozen=True)
class FieldType:
    base: str
    array_length: int = 0  # 0 means scalar

    @property
    def is_array(self) -> bool:
        return self.array_length > 0

    @property
    def element_size(self) -> int:
        return PRIMITIVES[self.base][1]

    @property
    def wire_size(self) -> int:
        return self.element_size * max(1, self.array_length)

    @property
    def crc_type(self) -> str:
        """The type name used in the CRC_EXTRA computation."""
        return "uint8_t" if self.base == "uint8_t_mavlink_version" else self.base

    @property
    def struct_char(self) -> str:
        return PRIMITIVES[self.base][0]

    def __str__(self) -> str:
        return f"{self.base}[{self.array_length}]" if self.array_length else self.base


class TypeError_(ValueError):
    pass


@lru_cache(maxsize=4096)
def parse_type(text: str) -> FieldType:
    """Parse ``"float"`` or ``"char[16]"`` into a :class:`FieldType`.

    Raises ValueError for unknown types or malformed array syntax.
    """
    m = _TYPE_RE.match(text or "")
    if not m:
        raise ValueError(f"malformed type '{text}'")
    base, length = m.group(1), m.group(2)
    if base == "array":  # legacy alias used by mavparse
        base = "int8_t"
    if base not in PRIMITIVES:
        raise ValueError(f"unknown type '{base}'")
    n = int(length) if length is not None else 0
    if length is not None and n < 1:
        raise ValueError(f"array length must be >= 1 in '{text}'")
    return FieldType(base, n)
