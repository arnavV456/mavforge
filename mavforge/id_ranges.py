"""Message and command ID blocks that upstream MAVLink has handed out.

There is no machine-readable registry: the allocations live as XML comments in
``message_definitions/v1.0/all.xml``, for example::

    <!-- storm32.xml range of IDs:
      messages: 60000 - 60049
      commands: 60000 - 60049
    -->

This module parses those comments so the validator can warn when a custom
dialect lands inside somebody else's block, a reserved block, or the block
upstream will give to the next vendor that asks.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import xml.etree.ElementTree as ET

# Kinds, from most to least specific.
DIALECT = "dialect"    # allocated to a named dialect file
RESERVED = "reserved"  # set aside, e.g. for a closed-source dialect
NEXT = "next"          # the block upstream allocates next
FUTURE = "future"      # where allocation continues after the next block

_RANGE_RE = re.compile(r"(messages|commands)\s*:\s*(\?|\d+)\s*-\s*(\?|\d+)", re.I)
_FUTURE_RE = re.compile(r"then allocate\s+(\d+)\s+to\s+(\d+)", re.I)
_OWNER_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+\.xml)\s+range of IDs", re.I)


@dataclass(frozen=True)
class IdRange:
    owner: str             # "storm32.xml", or a short label for reserved blocks
    kind: str              # DIALECT | RESERVED | NEXT | FUTURE
    what: str              # "messages" | "commands"
    low: int
    high: int
    note: str = ""         # contact line or URL from the comment

    def contains(self, value: int) -> bool:
        return self.low <= value <= self.high

    def label(self) -> str:
        return f"{self.low}-{self.high}"

    def to_dict(self) -> dict:
        return asdict(self)


def _note(text: str) -> str:
    parts = []
    url = re.search(r"https?://\S+", text)
    if url:
        parts.append(url.group(0))
    contact = re.search(r"contact:?\s*([^\n]+)", text, re.I)
    if contact:
        parts.append("contact " + contact.group(1).strip())
    return "; ".join(parts)


def parse_comment(text: str) -> list[IdRange]:
    """Ranges described by one all.xml comment (empty if it is not a range comment)."""
    if "range of IDs" not in text and "range to allocate" not in text.lower():
        return []
    lowered = text.lower()
    if "next range to allocate" in lowered:
        kind, owner = NEXT, "next upstream allocation"
    elif lowered.lstrip().startswith("reserved range"):
        kind = RESERVED
        url = re.search(r"https?://\S+", text)
        owner = ("reserved: " + url.group(0).rstrip("/").rsplit("/", 1)[-1]) if url else "reserved"
    else:
        m = _OWNER_RE.match(text)
        if not m:
            return []
        kind, owner = DIALECT, m.group(1)
    out: list[IdRange] = []
    note = _note(text)
    for what, lo, hi in _RANGE_RE.findall(text):
        if lo == "?" or hi == "?":
            continue
        out.append(IdRange(owner, kind, what.lower(), int(lo), int(hi), note))
    if kind == NEXT:
        seen: set[tuple[str, int, int]] = set()
        for line in text.splitlines():
            rm = _RANGE_RE.search(line)
            fm = _FUTURE_RE.search(line)
            if rm and fm:
                key = (rm.group(1).lower(), int(fm.group(1)), int(fm.group(2)) - 1)
                if key not in seen:
                    seen.add(key)
                    out.append(IdRange("future upstream allocations", FUTURE, *key))
    return out


def parse_all_xml(data: bytes | str) -> list[IdRange]:
    """All ranges declared in the comments of an all.xml document."""
    if isinstance(data, str):
        data = data.encode()
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.fromstring(data, parser)
    out: list[IdRange] = []
    for c in root.iter(ET.Comment):
        out.extend(parse_comment(c.text or ""))
    return out


def find(ranges: list[IdRange], what: str, value: int) -> list[IdRange]:
    """Ranges of type ``what`` that contain ``value``, most specific kind first."""
    order = {DIALECT: 0, RESERVED: 1, NEXT: 2, FUTURE: 3}
    hits = [r for r in ranges if r.what == what and r.contains(value)]
    return sorted(hits, key=lambda r: (order[r.kind], r.high - r.low))
