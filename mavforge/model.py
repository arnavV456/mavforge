"""In-memory model of a MAVLink dialect: enums, messages and fields."""

from __future__ import annotations

import re

from dataclasses import asdict, dataclass, field
from typing import Any

from .types import FieldType, parse_type

MAX_MESSAGE_ID = 2**24 - 1
MAX_PAYLOAD = 255
MAX_FIELDS = 64


# Projects arrive as JSON from the studio (or anyone calling the API), so every
# value is type-checked here: bad input becomes a ValueError, not a crash later.
INCLUDE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*\.xml$")
# XML attribute names this model writes back out (field, param and entry attributes).
ATTR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
# Attributes the MAVLink schema allows on an enum <entry> besides name and value.
ENTRY_ATTRS = ("hasLocation", "isDestination", "hasAltitudeOnly", "missionOnly", "mission", "fence",
               "rally", "command")


def _str(v: Any, what: str, default: str = "") -> str:
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        raise ValueError(f"{what} must be text")
    return str(v)


def _opt_str(v: Any, what: str) -> str | None:
    if v in (None, ""):
        return None
    if not isinstance(v, str):
        raise ValueError(f"{what} must be text")
    return v


def _int(v: Any, what: str) -> int:
    if isinstance(v, bool):
        raise ValueError(f"{what} must be a whole number")
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        t = v.strip()
        try:
            if "**" in t:  # upstream XML writes some bitmask values as 2**N
                a, b = t.split("**", 1)
                return int(a.strip(), 0) ** int(b.strip(), 0)
            return int(t, 0)
        except ValueError:
            pass
    raise ValueError(f"{what} must be a whole number")


def _opt_int(v: Any, what: str) -> int | None:
    return None if v in (None, "") else _int(v, what)


def _list(v: Any, what: str) -> list:
    if v is None:
        return []
    if not isinstance(v, list):
        raise ValueError(f"{what} must be a list")
    return v


def _dict(v: Any, what: str) -> dict:
    if not isinstance(v, dict):
        raise ValueError(f"{what} must be an object")
    return v


def _flag(v: Any, what: str) -> bool:
    if v in (None, "", 0, 1) or isinstance(v, bool):
        return bool(v)
    raise ValueError(f"{what} must be true or false")


def _str_map(v: Any, what: str) -> dict[str, str]:
    return {str(k): _str(x, what) for k, x in _dict(v or {}, what).items()}


def _attr_map(v: Any, what: str, allowed: tuple[str, ...] | None = None) -> dict[str, str]:
    """A map written back as XML attributes: the keys must be attribute names."""
    out = _str_map(v, what)
    for k in out:
        if not ATTR_NAME_RE.match(k) or (allowed is not None and k not in allowed):
            raise ValueError(f"{what}: '{k}' is not an allowed attribute name")
    return out


@dataclass
class Field:
    name: str
    type: str
    description: str = ""
    units: str | None = None
    enum: str | None = None
    display: str | None = None
    extension: bool = False
    # Less common attributes are carried through untouched.
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def ftype(self) -> FieldType:
        return parse_type(self.type)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Field":
        d = _dict(d, "field")
        return cls(
            name=_str(d.get("name"), "field name"),
            type=_str(d.get("type"), "field type"),
            description=_str(d.get("description"), "field description"),
            units=_opt_str(d.get("units"), "units"),
            enum=_opt_str(d.get("enum"), "enum"),
            display=_opt_str(d.get("display"), "display"),
            extension=_flag(d.get("extension"), "extension"),
            extra=_attr_map(d.get("extra"), "field attribute"),
        )


@dataclass
class Message:
    id: int
    name: str
    description: str = ""
    fields: list[Field] = field(default_factory=list)
    deprecated: dict[str, str] | None = None
    wip: bool = False

    @property
    def base_fields(self) -> list[Field]:
        """Fields before the first extension (these are sorted on the wire)."""
        out = []
        for f in self.fields:
            if f.extension:
                break
            out.append(f)
        return out

    @property
    def extension_fields(self) -> list[Field]:
        return self.fields[len(self.base_fields):]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "fields": [f.to_dict() for f in self.fields],
            "deprecated": self.deprecated,
            "wip": self.wip,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Message":
        d = _dict(d, "message")
        fields = [Field.from_dict(f) for f in _list(d.get("fields"), "fields")]
        # Normalise: once a field is an extension, all following ones are too.
        seen_ext = False
        for f in fields:
            seen_ext = seen_ext or f.extension
            f.extension = seen_ext
        dep = d.get("deprecated")
        return cls(
            id=_int(d.get("id", 0), "message id"),
            name=_str(d.get("name"), "message name"),
            description=_str(d.get("description"), "message description"),
            fields=fields,
            deprecated=_attr_map(dep, "deprecated") if dep else None,
            wip=_flag(d.get("wip"), "wip"),
        )


@dataclass
class EnumEntry:
    name: str
    value: int | None
    description: str = ""
    # <param> children (used by MAV_CMD entries): attribute dict + "description".
    params: list[dict[str, str]] = field(default_factory=list)
    # Other <entry> attributes (hasLocation, isDestination, mission, command, ...).
    extra: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Enum:
    name: str
    description: str = ""
    bitmask: bool = False
    entries: list[EnumEntry] = field(default_factory=list)

    def resolved_entries(self) -> list[EnumEntry]:
        """Entries with auto-assigned values filled in (mavparse semantics)."""
        out, nxt = [], 0
        for e in self.entries:
            v = e.value if e.value is not None else nxt
            out.append(EnumEntry(e.name, v, e.description, e.params, e.extra))
            nxt = v + 1
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "bitmask": self.bitmask,
            "entries": [e.to_dict() for e in self.entries],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Enum":
        d = _dict(d, "enum")
        entries = []
        for e in _list(d.get("entries"), "enum entries"):
            e = _dict(e, "enum entry")
            entries.append(EnumEntry(
                _str(e.get("name"), "entry name"),
                _opt_int(e.get("value"), "entry value"),
                _str(e.get("description"), "entry description"),
                [_attr_map(p, "param") for p in _list(e.get("params"), "params")],
                _attr_map(e.get("extra"), "entry attribute", ENTRY_ATTRS),
            ))
        return cls(_str(d.get("name"), "enum name"), _str(d.get("description"), "enum description"),
                   _flag(d.get("bitmask"), "bitmask"), entries)


@dataclass
class Dialect:
    name: str
    includes: list[str] = field(default_factory=list)
    version: int | None = None
    dialect: int | None = None
    enums: list[Enum] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)
    source: str | None = None  # path it was loaded from, if any

    def message_by_name(self, name: str) -> Message | None:
        return next((m for m in self.messages if m.name == name), None)

    def enum_by_name(self, name: str) -> Enum | None:
        return next((e for e in self.enums if e.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "includes": list(self.includes),
            "version": self.version,
            "dialect": self.dialect,
            "enums": [e.to_dict() for e in self.enums],
            "messages": [m.to_dict() for m in self.messages],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Dialect":
        d = _dict(d, "project")
        includes = []
        for i in _list(d.get("includes"), "includes"):
            if not isinstance(i, str) or not INCLUDE_RE.match(i):
                raise ValueError(f"include {i!r} must be a file name like common.xml")
            includes.append(i)
        return cls(
            name=_str(d.get("name"), "dialect name") or "custom",
            includes=includes,
            version=_opt_int(d.get("version"), "version"),
            dialect=_opt_int(d.get("dialect"), "dialect number"),
            enums=[Enum.from_dict(e) for e in _list(d.get("enums"), "enums")],
            messages=[Message.from_dict(m) for m in _list(d.get("messages"), "messages")],
        )
