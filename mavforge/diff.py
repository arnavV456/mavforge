"""Compare two versions of a dialect and classify each change by impact.

Levels:
  breaking   - peers built from the old definition will reject or misread data
  source     - wire-compatible, but generated APIs change (code must be updated)
  compatible - old and new peers interoperate
  docs       - documentation only
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .crc import crc_extra
from .model import Dialect, Message
from .wire import ordered_fields

LEVELS = ["breaking", "source", "compatible", "docs"]


@dataclass
class Change:
    level: str
    kind: str
    subject: str
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


def _diff_message(old: Message, new: Message, out: list[Change]) -> None:
    s = new.name
    if old.name != new.name:
        out.append(Change("breaking", "message_renamed", s,
                          f"renamed from {old.name}; the name is part of CRC_EXTRA"))
    if old.id != new.id:
        out.append(Change("breaking", "message_id_changed", s, f"id {old.id} -> {new.id}"))

    of = {f.name: f for f in old.fields}
    nf = {f.name: f for f in new.fields}
    for name in of.keys() - nf.keys():
        f = of[name]
        out.append(Change("breaking", "field_removed", f"{s}.{name}",
                          "extension field removed" if f.extension else "base field removed"))
    for name in nf.keys() - of.keys():
        f = nf[name]
        if f.extension:
            out.append(Change("compatible", "extension_added", f"{s}.{name}",
                              "new extension field; old receivers ignore it, new receivers read 0 from old senders"))
        else:
            out.append(Change("breaking", "field_added", f"{s}.{name}",
                              "new base field changes the wire layout; add it after <extensions/> to stay compatible"))
    for name in of.keys() & nf.keys():
        a, b = of[name], nf[name]
        if a.type != b.type:
            out.append(Change("breaking", "field_type_changed", f"{s}.{name}", f"{a.type} -> {b.type}"))
        if a.extension != b.extension:
            out.append(Change("breaking", "field_extension_changed", f"{s}.{name}",
                              "moved " + ("into" if b.extension else "out of") + " the extensions block"))
        if (a.enum or "") != (b.enum or ""):
            out.append(Change("source", "field_enum_changed", f"{s}.{name}", f"enum {a.enum} -> {b.enum}"))
        if (a.units or "") != (b.units or ""):
            out.append(Change("source", "field_units_changed", f"{s}.{name}",
                              f"units {a.units} -> {b.units}; values are now interpreted differently"))
        if a.description != b.description:
            out.append(Change("docs", "field_description", f"{s}.{name}", "description changed"))

    try:
        wire_old = [(f.name, f.type) for f in ordered_fields(old) if f.name in nf]
        wire_new = [(f.name, f.type) for f in ordered_fields(new) if f.name in of]
        if wire_old != wire_new and not any(c.subject.startswith(s) and c.level == "breaking" for c in out):
            out.append(Change("breaking", "wire_order_changed", s,
                              "declaration order of same-sized fields changed, which reorders them on the wire"))
        decl_old = [f.name for f in old.fields if f.name in nf]
        decl_new = [f.name for f in new.fields if f.name in of]
        if decl_old != decl_new and wire_old == wire_new:
            out.append(Change("source", "argument_order_changed", s,
                              "same wire layout, but generated pack()/send() argument order changed"))
        co, cn = crc_extra(old), crc_extra(new)
        if co != cn:
            out.append(Change("breaking", "crc_extra_changed", s,
                              f"CRC_EXTRA {co} -> {cn}: old and new peers drop each other's packets"))
    except ValueError:
        pass
    if old.description != new.description:
        out.append(Change("docs", "message_description", s, "description changed"))


def diff(old: Dialect, new: Dialect) -> list[Change]:
    out: list[Change] = []
    old_by_name = {m.name: m for m in old.messages}
    old_by_id = {m.id: m for m in old.messages}
    matched: set[str] = set()
    for m in new.messages:
        prev = old_by_name.get(m.name) or old_by_id.get(m.id)
        if prev is None:
            out.append(Change("compatible", "message_added", m.name, f"new message id {m.id}"))
            continue
        matched.add(prev.name)
        _diff_message(prev, m, out)
    for m in old.messages:
        if m.name not in matched:
            out.append(Change("breaking", "message_removed", m.name, f"id {m.id} removed"))

    old_enums = {e.name: e for e in old.enums}
    new_enums = {e.name: e for e in new.enums}
    for name in old_enums.keys() - new_enums.keys():
        out.append(Change("source", "enum_removed", name, "enum removed"))
    for name in new_enums.keys() - old_enums.keys():
        out.append(Change("compatible", "enum_added", name, "enum added"))
    for name in old_enums.keys() & new_enums.keys():
        a = {e.name: e.value for e in old_enums[name].resolved_entries()}
        b = {e.name: e.value for e in new_enums[name].resolved_entries()}
        for en in a.keys() - b.keys():
            out.append(Change("source", "enum_entry_removed", f"{name}.{en}",
                              f"value {a[en]} removed; old senders may still send it"))
        for en in b.keys() - a.keys():
            out.append(Change("compatible", "enum_entry_added", f"{name}.{en}", f"value {b[en]} added"))
        for en in a.keys() & b.keys():
            if a[en] != b[en]:
                out.append(Change("breaking", "enum_value_changed", f"{name}.{en}",
                                  f"{a[en]} -> {b[en]}: same bytes now mean something else"))
    out.sort(key=lambda c: (LEVELS.index(c.level), c.subject))
    return out


def verdict(changes: list[Change]) -> str:
    levels = {c.level for c in changes}
    for lvl in LEVELS:
        if lvl in levels:
            return lvl
    return "identical"
