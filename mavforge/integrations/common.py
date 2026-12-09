from __future__ import annotations

from ..model import Dialect, Message
from ..xmlio import to_xml


def pascal(name: str) -> str:
    return "".join(p.capitalize() for p in name.lower().split("_") if p)


def standalone_xml(d: Dialect) -> str:
    """Dialect XML with includes removed (for runtime loaders such as MAVSDK)."""
    from copy import deepcopy
    x = deepcopy(d)
    x.includes = []
    return to_xml(x)


def sendable_fields(m: Message):
    return [f for f in m.fields if f.ftype.base != "uint8_t_mavlink_version"]
