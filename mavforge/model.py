"""In-memory model of a MAVLink dialect: enums, messages and fields."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .types import FieldType, parse_type

MAX_MESSAGE_ID = 2**24 - 1
MAX_PAYLOAD = 255
MAX_FIELDS = 64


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
        return cls(
            name=str(d.get("name", "")),
            type=str(d.get("type", "")),
            description=str(d.get("description") or ""),
            units=d.get("units") or None,
            enum=d.get("enum") or None,
            display=d.get("display") or None,
            extension=bool(d.get("extension", False)),
            extra=dict(d.get("extra") or {}),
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
        fields = [Field.from_dict(f) for f in d.get("fields") or []]
        # Normalise: once a field is an extension, all following ones are too.
        seen_ext = False
        for f in fields:
            seen_ext = seen_ext or f.extension
            f.extension = seen_ext
        return cls(
            id=int(d.get("id", 0)),
            name=str(d.get("name", "")),
            description=str(d.get("description") or ""),
            fields=fields,
            deprecated=d.get("deprecated") or None,
            wip=bool(d.get("wip", False)),
        )


@dataclass
class EnumEntry:
    name: str
    value: int | None
    description: str = ""
    # <param> children (used by MAV_CMD entries): attribute dict + "description".
    params: list[dict[str, str]] = field(default_factory=list)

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
            out.append(EnumEntry(e.name, v, e.description, e.params))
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
        entries = []
        for e in d.get("entries") or []:
            v = e.get("value")
            entries.append(EnumEntry(
                str(e.get("name", "")),
                None if v in (None, "") else int(v),
                str(e.get("description") or ""),
                [dict(p) for p in e.get("params") or []],
            ))
        return cls(str(d.get("name", "")), str(d.get("description") or ""),
                   bool(d.get("bitmask", False)), entries)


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
        return cls(
            name=str(d.get("name") or "custom"),
            includes=[str(i) for i in d.get("includes") or []],
            version=d.get("version"),
            dialect=d.get("dialect"),
            enums=[Enum.from_dict(e) for e in d.get("enums") or []],
            messages=[Message.from_dict(m) for m in d.get("messages") or []],
        )
