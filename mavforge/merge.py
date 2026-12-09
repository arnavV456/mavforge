"""Dialect manager: merge several dialect files and report conflicts."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .model import Dialect, Enum, EnumEntry
from .registry import Registry


@dataclass
class Conflict:
    severity: str  # error | warning
    kind: str
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


def merge(dialects: list[Dialect], name: str = "merged",
          registry: Registry | None = None, expand_includes: bool = True) -> tuple[Dialect, list[Conflict]]:
    """Merge ``dialects`` (and, optionally, everything they include).

    Messages and enums keep first-definition-wins semantics; every collision is
    reported so nothing is dropped silently.
    """
    conflicts: list[Conflict] = []
    provided = {d.name for d in dialects}
    sources: list[Dialect] = []
    external_includes: list[str] = []

    def add(d: Dialect) -> None:
        if any(x.name == d.name for x in sources):
            return
        sources.append(d)

    for d in dialects:
        add(d)
    if expand_includes:
        for d in dialects:
            for inc in d.includes:
                stem = inc[:-4] if inc.endswith(".xml") else inc
                if stem in provided:
                    continue
                if registry is not None and registry.available:
                    try:
                        for x in registry.closure([inc]):
                            add(x)
                    except FileNotFoundError:
                        conflicts.append(Conflict("error", "include_missing", f"{d.name}.xml includes {inc}, which was not found"))
                else:
                    if inc not in external_includes:
                        external_includes.append(inc)

    out = Dialect(name=name, includes=external_includes)
    msg_ids: dict[int, str] = {}
    msg_names: dict[str, str] = {}
    enums: dict[str, tuple[Enum, str]] = {}
    for d in sources:
        if d.version is not None and out.version is None:
            out.version = d.version
        for e in d.enums:
            if e.name not in enums:
                copy = Enum(e.name, e.description, e.bitmask, [EnumEntry(x.name, x.value, x.description, x.params) for x in e.resolved_entries()])
                enums[e.name] = (copy, d.name)
                out.enums.append(copy)
                continue
            base, origin = enums[e.name]
            names = {x.name: x.value for x in base.entries}
            values = {x.value: x.name for x in base.entries}
            for x in e.resolved_entries():
                if x.name in names:
                    if names[x.name] != x.value:
                        conflicts.append(Conflict("error", "enum_entry_value",
                                                  f"{e.name}.{x.name} is {names[x.name]} in {origin}.xml but {x.value} in {d.name}.xml"))
                    continue
                if x.value in values:
                    conflicts.append(Conflict("error", "enum_value_clash",
                                              f"{e.name}: {x.name} ({d.name}.xml) and {values[x.value]} ({origin}.xml) both use value {x.value}"))
                    continue
                base.entries.append(EnumEntry(x.name, x.value, x.description, x.params))
                names[x.name] = x.value
                values[x.value] = x.name
        for m in d.messages:
            if m.id in msg_ids:
                conflicts.append(Conflict("error", "duplicate_id",
                                          f"id {m.id}: {m.name} ({d.name}.xml) vs {msg_ids[m.id]}"))
                continue
            if m.name in msg_names:
                conflicts.append(Conflict("error", "duplicate_name",
                                          f"{m.name} defined in {d.name}.xml and {msg_names[m.name]}"))
                continue
            msg_ids[m.id] = f"{m.name} ({d.name}.xml)"
            msg_names[m.name] = f"{d.name}.xml"
            out.messages.append(m)

    defined = {e.name for e in out.enums}
    for m in out.messages:
        for f in m.fields:
            if f.enum and f.enum not in defined and not external_includes:
                conflicts.append(Conflict("error", "missing_enum", f"{m.name}.{f.name} uses undefined enum {f.enum}"))
    out.messages.sort(key=lambda m: m.id)
    return out, conflicts


def stats(sources: list[Dialect]) -> list[dict]:
    return [{"name": d.name, "messages": len(d.messages), "enums": len(d.enums),
             "includes": d.includes} for d in sources]
