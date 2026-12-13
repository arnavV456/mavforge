"""Custom MAV_CMD commands: find a definition, fill its parameters, encode the frame.

A command travels in COMMAND_LONG (seven float parameters) or COMMAND_INT
(params 5 and 6 as int32, for positions as degrees x 10^7, plus a coordinate
frame). Parameters can be given by index (``3``, ``param3``) or by label, and a
parameter with an enum accepts the entry's name.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .codec import Frame, encode
from .model import Dialect, Enum, EnumEntry, Field, Message
from .registry import Registry

COMMAND_LONG = Message(76, "COMMAND_LONG", "Send a command with up to seven parameters to the MAV.", [
    Field("target_system", "uint8_t"), Field("target_component", "uint8_t"),
    Field("command", "uint16_t", enum="MAV_CMD"), Field("confirmation", "uint8_t"),
    *[Field(f"param{i}", "float") for i in range(1, 8)],
])
COMMAND_INT = Message(75, "COMMAND_INT", "Send a command with up to seven parameters to the MAV, "
                      "where params 5 and 6 are integers.", [
    Field("target_system", "uint8_t"), Field("target_component", "uint8_t"),
    Field("frame", "uint8_t", enum="MAV_FRAME"), Field("command", "uint16_t", enum="MAV_CMD"),
    Field("current", "uint8_t"), Field("autocontinue", "uint8_t"),
    *[Field(f"param{i}", "float") for i in range(1, 5)],
    Field("x", "int32_t"), Field("y", "int32_t"), Field("z", "float"),
])


class CommandError(ValueError):
    pass


@dataclass
class Command:
    entry: EnumEntry
    source: str  # "dialect" or "include:<file>"

    @property
    def name(self) -> str:
        return self.entry.name

    @property
    def value(self) -> int:
        return int(self.entry.value or 0)

    def param(self, idx: int) -> dict[str, str] | None:
        return next((p for p in self.entry.params if p.get("index") == str(idx)), None)

    def flag(self, name: str) -> bool:
        return self.entry.extra.get(name, "").lower() == "true"


def commands(d: Dialect, registry: Registry | None = None) -> list[Command]:
    """Every MAV_CMD the dialect can send: its own, then its includes'."""
    out: dict[str, Command] = {}
    for e in d.enums:
        if e.name == "MAV_CMD":
            for x in e.resolved_entries():
                out.setdefault(x.name, Command(x, "dialect"))
    if registry is not None and registry.available and d.includes:
        try:
            for inc in registry.closure(d.includes):
                for e in inc.enums:
                    if e.name == "MAV_CMD":
                        for x in e.resolved_entries():
                            out.setdefault(x.name, Command(x, f"include:{inc.name}.xml"))
        except FileNotFoundError:
            pass
    return list(out.values())


def find(d: Dialect, registry: Registry | None, name: str) -> Command:
    cmds = commands(d, registry)
    key = name.strip().upper()
    for c in cmds:
        if c.name == key or c.name == "MAV_CMD_" + key or (key.isdigit() and c.value == int(key)):
            return c
    raise CommandError(f"no command {name!r} in the dialect or its includes")


def _enums(d: Dialect, registry: Registry | None) -> dict[str, Enum]:
    out = {e.name: e for e in d.enums}
    if registry is not None and registry.available and d.includes:
        try:
            for inc in registry.closure(d.includes):
                for e in inc.enums:
                    out.setdefault(e.name, e)
        except FileNotFoundError:
            pass
    return out


def _index(cmd: Command, key: str) -> int:
    k = key.strip()
    low = k.lower()
    if low.startswith("param") and low[5:].isdigit():
        low = low[5:]
    if low.isdigit():
        i = int(low)
        if 1 <= i <= 7:
            return i
        raise CommandError(f"{key}: commands have params 1 to 7")
    for p in cmd.entry.params:
        if p.get("label", "").lower() == low:
            return int(p["index"])
    labels = [f"{p['index']}={p['label']}" for p in cmd.entry.params if p.get("label")]
    raise CommandError(f"{cmd.name} has no parameter {key!r}" + (f" (labels: {', '.join(labels)})" if labels else ""))


def _float(v: str | None) -> float | None:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def fill(cmd: Command, given: dict[str, Any], enums: dict[str, Enum] | None = None) -> list[float]:
    """The seven parameter values: given ones (checked), else each param's default, else 0."""
    vals: list[float] = []
    for i in range(1, 8):
        p = cmd.param(i) or {}
        d = _float(p.get("default"))
        vals.append(d if d is not None else 0.0)
    done: set[int] = set()
    for key, raw in given.items():
        i = _index(cmd, str(key))
        if i in done:
            raise CommandError(f"param {i} is given twice")
        done.add(i)
        p = cmd.param(i) or {}
        what = f"param {i}" + (f" ({p['label']})" if p.get("label") else "")
        v: float | None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            v = float(raw)
        else:
            text = str(raw).strip()
            v = _float(text)
            if v is None and p.get("enum") and enums and p["enum"] in enums:
                ent = next((x for x in enums[p["enum"]].resolved_entries()
                            if x.name in (text.upper(), f"{p['enum']}_{text.upper()}")), None)
                if ent is not None:
                    v = float(ent.value or 0)
            if v is None:
                raise CommandError(f"{what}: {raw!r} is not a number"
                                   + (f" or a {p['enum']} entry" if p.get("enum") else ""))
        if not math.isnan(v):
            lo, hi = _float(p.get("minValue")), _float(p.get("maxValue"))
            if lo is not None and v < lo or hi is not None and v > hi:
                raise CommandError(f"{what}: {v:g} is outside [{'' if lo is None else f'{lo:g}'}, "
                                   f"{'' if hi is None else f'{hi:g}'}]")
        vals[i - 1] = v
    return vals


def encode_command(cmd: Command, params: list[float], *, target_system: int = 1, target_component: int = 1,
                   use_int: bool = False, frame: int = 0, current: int = 0, autocontinue: int = 0,
                   confirmation: int = 0, sysid: int = 255, compid: int = 190, seq: int = 0) -> Frame:
    if cmd.value > 65535:
        raise CommandError(f"{cmd.name} = {cmd.value} does not fit in a uint16_t command number")
    base = {"target_system": target_system, "target_component": target_component, "command": cmd.value}
    if not use_int:
        values = {**base, "confirmation": confirmation, **{f"param{i + 1}": v for i, v in enumerate(params)}}
        return encode(COMMAND_LONG, values, sysid=sysid, compid=compid, seq=seq)
    xy = []
    for i in (4, 5):
        v = params[i]
        if math.isnan(v) or not float(v).is_integer():
            raise CommandError(f"param {i + 1} must be a whole number in COMMAND_INT "
                               "(for a global position: degrees x 10^7)")
        xy.append(int(v))
    values = {**base, "frame": frame, "current": current, "autocontinue": autocontinue,
              **{f"param{i + 1}": params[i] for i in range(4)}, "x": xy[0], "y": xy[1], "z": params[6]}
    return encode(COMMAND_INT, values, sysid=sysid, compid=compid, seq=seq)


def describe(cmd: Command) -> dict:
    return {
        "name": cmd.name, "value": cmd.value, "source": cmd.source, "description": cmd.entry.description,
        "flags": sorted(k for k, v in cmd.entry.extra.items() if v.lower() == "true"),
        "params": [{**p} for p in sorted(cmd.entry.params, key=lambda p: int(p["index"])
                                         if str(p.get("index", "")).isdigit() else 99)],
    }
