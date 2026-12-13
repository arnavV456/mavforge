"""Read and write MAVLink dialect XML files."""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path

from .model import ENTRY_ATTRS, Dialect, Enum, EnumEntry, Field, Message

_FIELD_KNOWN = {"name", "type", "units", "enum", "display"}


class DialectParseError(ValueError):
    pass


def parse_int(text: str) -> int:
    t = text.strip()
    if "**" in t:  # upstream files use e.g. 2**4 for bitmask values
        a, b = t.split("**", 1)
        return int(a.strip(), 0) ** int(b.strip(), 0)
    return int(t, 0)


def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return " ".join((el.text or "").split())


def parse_dialect_string(xml_text: str, name: str = "custom", source: str | None = None) -> Dialect:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise DialectParseError(f"XML syntax error: {e}") from e
    if root.tag != "mavlink":
        raise DialectParseError(f"root element must be <mavlink>, found <{root.tag}>")

    d = Dialect(name=name, source=source)
    for inc in root.findall("include"):
        if inc.text and inc.text.strip():
            d.includes.append(inc.text.strip())
    for tag in ("version", "dialect"):
        el = root.find(tag)
        if el is not None and el.text and el.text.strip():
            try:
                setattr(d, tag, parse_int(el.text))
            except ValueError as ex:
                raise DialectParseError(f"<{tag}> must be a number, not '{el.text.strip()}'") from ex

    for enum_el in root.iterfind("enums/enum"):
        e = Enum(
            name=enum_el.get("name", ""),
            description=_text(enum_el.find("description")),
            bitmask=enum_el.get("bitmask", "").lower() == "true",
        )
        for ent in enum_el.findall("entry"):
            val = ent.get("value")
            try:
                value = parse_int(val) if val not in (None, "") else None
            except ValueError as ex:
                raise DialectParseError(
                    f"enum {e.name}: bad value '{val}' for {ent.get('name')}") from ex
            params = []
            for p in ent.findall("param"):
                pd = dict(p.attrib)
                pd["description"] = " ".join((p.text or "").split())
                params.append(pd)
            extra = {k: v for k, v in ent.attrib.items() if k in ENTRY_ATTRS}
            e.entries.append(EnumEntry(ent.get("name", ""), value,
                                       _text(ent.find("description")), params, extra))
        d.enums.append(e)

    for msg_el in root.iterfind("messages/message"):
        try:
            mid = parse_int(msg_el.get("id", ""))
        except ValueError as ex:
            raise DialectParseError(
                f"message {msg_el.get('name')}: bad id '{msg_el.get('id')}'") from ex
        m = Message(id=mid, name=msg_el.get("name", ""),
                    description=_text(msg_el.find("description")))
        dep = msg_el.find("deprecated")
        if dep is not None:
            m.deprecated = dict(dep.attrib)
        m.wip = msg_el.find("wip") is not None
        in_ext = False
        for child in msg_el:
            if child.tag == "extensions":
                in_ext = True
            elif child.tag == "field":
                extra = {k: v for k, v in child.attrib.items() if k not in _FIELD_KNOWN}
                m.fields.append(Field(
                    name=child.get("name", ""),
                    type=child.get("type", ""),
                    description=" ".join((child.text or "").split()),
                    units=child.get("units"),
                    enum=child.get("enum"),
                    display=child.get("display"),
                    extension=in_ext,
                    extra=extra,
                ))
        d.messages.append(m)
    return d


def load_dialect(path: str | os.PathLike) -> Dialect:
    p = Path(path)
    return parse_dialect_string(p.read_text(encoding="utf-8"), name=p.stem, source=str(p))


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, tag, {k: v for k, v in attrs.items() if v not in (None, "")})
    if text:
        el.text = text
    return el


def to_xml(d: Dialect) -> str:
    root = ET.Element("mavlink")
    for inc in d.includes:
        _sub(root, "include", inc)
    if d.version is not None:
        _sub(root, "version", str(d.version))
    if d.dialect is not None:
        _sub(root, "dialect", str(d.dialect))

    if d.enums:
        enums = _sub(root, "enums")
        for e in d.enums:
            ee = _sub(enums, "enum", name=e.name, bitmask="true" if e.bitmask else None)
            if e.description:
                _sub(ee, "description", e.description)
            for ent in e.entries:
                attrs = {"name": ent.name}
                if ent.value is not None:
                    attrs["value"] = str(ent.value)
                # ElementTree keeps insertion order; put value first like upstream.
                attrs = dict(sorted(attrs.items(), key=lambda kv: kv[0] != "value"))
                attrs.update({k: v for k, v in ent.extra.items() if k in ENTRY_ATTRS})
                en = ET.SubElement(ee, "entry", attrs)
                if ent.description:
                    _sub(en, "description", ent.description)
                for p in ent.params:
                    pa = {k: v for k, v in p.items() if k != "description"}
                    _sub(en, "param", p.get("description") or None, **pa)

    if d.messages:
        msgs = _sub(root, "messages")
        for m in d.messages:
            me = ET.SubElement(msgs, "message", {"id": str(m.id), "name": m.name})
            if m.deprecated is not None:
                _sub(me, "deprecated", **m.deprecated)
            if m.wip:
                _sub(me, "wip")
            _sub(me, "description", m.description or m.name.replace("_", " ").title())
            ext_written = False
            for f in m.fields:
                if f.extension and not ext_written:
                    _sub(me, "extensions")
                    ext_written = True
                attrs = {"type": f.type, "name": f.name}
                for k in ("enum", "units", "display"):
                    v = getattr(f, k)
                    if v:
                        attrs[k] = v
                attrs.update(f.extra)
                fe = ET.SubElement(me, "field", attrs)
                fe.text = f.description or None

    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode", short_empty_elements=True)
    return '<?xml version="1.0"?>\n' + body + "\n"


def save_dialect(d: Dialect, path: str | os.PathLike) -> None:
    Path(path).write_text(to_xml(d), encoding="utf-8")
