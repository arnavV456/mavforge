"""Wireshark dissector for a dialect.

mavgen's ``WLua`` target writes a Lua dissector covering the dialect and
everything it includes. This module runs it, rebinds the dissector to the
ports a project actually uses, adds a checksum check, and adds install notes.

mavgen's dissector shows the checksum but never verifies it, so a message
whose definition differs between sender and receiver looks fine in Wireshark
while the receiver silently drops it. The check added here recomputes the
X.25 checksum with this dialect's CRC_EXTRA and marks each frame Good or Bad.
A bad frame gets an expert item saying which CRC_EXTRA the sender's
definition must have had (or that the frame is damaged), and an unknown
message ID names the upstream dialect that defines it, as ``mavforge
inspect`` does.
"""

from __future__ import annotations

import contextlib
import io
import re
import tempfile
from pathlib import Path

from ..codegen import CodegenError, stage_xml
from ..crc import crc_extra
from ..model import Dialect
from ..registry import Registry

DEFAULT_UDP_PORTS = (14550, 14580, 18570)
DEFAULT_TCP_PORTS = ("5760-5763",)

_BINDING_RE = re.compile(
    r"-- bind protocol dissector to ports:.*?DissectorTable\.get\(\"tcp\.port\"\):add\([^\n]*\)\n",
    re.S)


def _port_list(ports) -> list[str]:
    out = []
    for p in ports:
        p = str(p).strip()
        if not re.fullmatch(r"\d{1,5}(-\d{1,5})?", p):
            raise ValueError(f"invalid port or port range: {p!r}")
        for part in p.split("-"):
            if not 0 < int(part) <= 65535:
                raise ValueError(f"port out of range: {p!r}")
        out.append(p)
    return out


def _lua_port(p: str) -> str:
    return p if "-" not in p else f'"{p}"'


def bindings(udp_ports, tcp_ports) -> str:
    udp, tcp = _port_list(udp_ports), _port_list(tcp_ports)
    lines = [f"-- bind protocol dissector to ports (set by MAVForge): "
             f"UDP {', '.join(udp) or 'none'}; TCP {', '.join(tcp) or 'none'}", ""]
    if udp:
        lines.append('local udp_dissector_table = DissectorTable.get("udp.port")')
        lines += [f"udp_dissector_table:add({_lua_port(p)}, mavlink_proto)" for p in udp]
        lines.append("")
    if tcp:
        lines.append('local tcp_dissector_table = DissectorTable.get("tcp.port")')
        lines += [f"tcp_dissector_table:add({_lua_port(p)}, mavlink_proto)" for p in tcp]
    return "\n".join(lines) + "\n"


_LUA_SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]")

_CRC_BLOCK = """        local crc = buffer(offset,2)
        subtree:add_le(f.crc, crc)
        offset = offset + 2
"""
_CRC_CHECKED = """        local crc = buffer(offset,2)
        subtree:add_le(f.crc, crc)
        mavforge_check_crc(buffer, pinfo, subtree, frame_start, offset, msgid)
        offset = offset + 2
"""
_FRAME_START = "        -- some Wireshark decoration\n"
_DISSECTOR_START = "-- dissector function\nfunction mavlink_proto.dissector("
_MAVGEN_UNKNOWN = '            subtree:add_expert_info(PI_MALFORMED, PI_ERROR, "Unknown message type")\n'

_CHECK_LUA = """
-- CHECKSUM CHECK (added by MAVForge) ---------------------------------------
-- mavgen's dissector shows the checksum but does not verify it. A receiver
-- drops any frame whose checksum, seeded with the receiver's CRC_EXTRA for the
-- message, does not match, so a dialect that differs between sender and
-- receiver loses messages silently. This marks each frame Good or Bad.
-- Display filters: mavlink_proto.crc_status == 2 (bad), mavlink_proto.crc_bad,
-- mavlink_proto.unknown_msgid.

local mavforge_dialect = "%(dialect)s"
local mavforge_crc_extra = {
%(extras)s
}
-- message IDs defined upstream but not in this dialect or its includes
local mavforge_upstream = {
%(upstream)s
}

f.crc_status = ProtoField.uint8("mavlink_proto.crc_status", "Checksum status", base.DEC,
    { [0] = "Not checked", [1] = "Good", [2] = "Bad" })
f.crc_extra_expected = ProtoField.uint8("mavlink_proto.crc_extra", "CRC_EXTRA in " .. mavforge_dialect, base.DEC)
f.crc_extra_sender = ProtoField.uint8("mavlink_proto.crc_extra_sender", "CRC_EXTRA that matches this frame", base.DEC)

local mavforge_ex_bad = ProtoExpert.new("mavlink_proto.crc_bad", "Bad checksum",
    expert.group.CHECKSUM, expert.severity.ERROR)
local mavforge_ex_unknown = ProtoExpert.new("mavlink_proto.unknown_msgid", "Unknown message ID",
    expert.group.UNDECODED, expert.severity.WARN)
mavlink_proto.experts = { mavforge_ex_bad, mavforge_ex_unknown }

local function mavforge_x25(crc, b)
    local tmp = bit.band(bit.bxor(b, bit.band(crc, 0xff)), 0xff)
    tmp = bit.band(bit.bxor(tmp, bit.lshift(tmp, 4)), 0xff)
    return bit.band(bit.bxor(bit.rshift(crc, 8), bit.lshift(tmp, 8), bit.lshift(tmp, 3), bit.rshift(tmp, 4)), 0xffff)
end

function mavforge_check_crc(buffer, pinfo, tree, start, crc_off, msgid)
    if msgid == nil or crc_off + 2 > buffer:len() then
        return
    end
    local extra = mavforge_crc_extra[msgid]
    if extra == nil then
        local text = "Message ID " .. msgid .. " is not in " .. mavforge_dialect
            .. " or its includes: a receiver using this dialect drops it"
        local where = mavforge_upstream[msgid]
        if where ~= nil then
            text = text .. " (upstream it is " .. where .. ")"
        end
        tree:add(f.crc_status, buffer(crc_off, 2), 0):set_generated()
        tree:add_proto_expert_info(mavforge_ex_unknown, text)
        return
    end
    local bytes = buffer:bytes(start + 1, crc_off - start - 1)
    local crc = 0xffff
    for i = 0, bytes:len() - 1 do
        crc = mavforge_x25(crc, bytes:get_index(i))
    end
    local got = buffer(crc_off, 2):le_uint()
    if mavforge_x25(crc, extra) == got then
        tree:add(f.crc_status, buffer(crc_off, 2), 1):set_generated()
        return
    end
    tree:add(f.crc_status, buffer(crc_off, 2), 2):set_generated()
    tree:add(f.crc_extra_expected, buffer(crc_off, 2), extra):set_generated()
    local sender = nil
    for x = 0, 255 do
        if mavforge_x25(crc, x) == got then
            sender = x
            break
        end
    end
    local name = messageName[msgid] or tostring(msgid)
    local text
    if sender ~= nil then
        tree:add(f.crc_extra_sender, buffer(crc_off, 2), sender):set_generated()
        text = name .. ": checksum matches CRC_EXTRA " .. sender .. ", but " .. mavforge_dialect
            .. " gives " .. extra .. ". The sender's definition of " .. name
            .. " differs from this dialect, so a receiver using it drops the message"
    else
        text = name .. ": checksum does not match any CRC_EXTRA, so the frame was damaged in transit"
    end
    tree:add_proto_expert_info(mavforge_ex_bad, text)
    pinfo.cols.info:append(" [bad checksum]")
end

"""


def _lua_name(text: str) -> str:
    return _LUA_SAFE_RE.sub("_", text)


def checksum_check(d: Dialect, registry: Registry | None) -> str:
    """Lua that defines ``mavforge_check_crc`` for ``d`` and its includes."""
    messages = {}
    if registry is not None and registry.available:
        try:
            for inc in registry.closure(d.includes):
                for m in inc.messages:
                    messages.setdefault(m.id, m)
        except FileNotFoundError:
            pass
    for m in d.messages:
        messages[m.id] = m
    upstream = {}
    if registry is not None and registry.available:
        for mid, entries in registry.messages_by_id().items():
            if mid not in messages:
                upstream[mid] = " or ".join(f"{_lua_name(m.name)} in {_lua_name(dn)}.xml" for dn, m in entries[:3])
    return _CHECK_LUA % {
        "dialect": _lua_name(d.name) + ".xml",
        "extras": "\n".join(f"    [{mid}] = {crc_extra(m)}," for mid, m in sorted(messages.items())),
        "upstream": "\n".join(f'    [{mid}] = "{t}",' for mid, t in sorted(upstream.items())),
    }


def _add_checksum_check(text: str, d: Dialect, registry: Registry | None) -> str:
    """Insert the checksum check into mavgen's dissector; unchanged if its layout is unfamiliar."""
    if not all(text.count(k) == 1 for k in (_CRC_BLOCK, _FRAME_START, _DISSECTOR_START)):
        return text
    text = text.replace(_FRAME_START, "        local frame_start = offset\n\n" + _FRAME_START)
    text = text.replace(_CRC_BLOCK, _CRC_CHECKED)
    text = text.replace(_MAVGEN_UNKNOWN, "")  # replaced by mavlink_proto.unknown_msgid
    return text.replace(_DISSECTOR_START, checksum_check(d, registry) + _DISSECTOR_START)


def dissector(d: Dialect, registry: Registry | None, udp_ports=DEFAULT_UDP_PORTS,
              tcp_ports=DEFAULT_TCP_PORTS) -> str:
    """The Lua dissector source for ``d`` (including its <include>s)."""
    from pymavlink.generator import mavgen

    binds = bindings(udp_ports, tcp_ports)  # validate ports before the slow part
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = stage_xml(d, registry, Path(tmp) / "xml")
        out = Path(tmp) / "out" / d.name
        out.parent.mkdir()
        log = io.StringIO()
        opts = mavgen.Opts(str(out), wire_protocol="2.0", language="WLua",
                           validate=True, strict_units=False)
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                ok = mavgen.mavgen(opts, [str(xml_path)])
        except (Exception, SystemExit) as ex:  # mavgen exits on schema errors
            raise CodegenError(f"mavgen failed for Wireshark: {ex}", log.getvalue()) from ex
        lua_path = out.with_suffix(".lua")
        if ok is False or not lua_path.exists():
            raise CodegenError("mavgen did not produce a Wireshark dissector", log.getvalue())
        text = lua_path.read_text(encoding="utf-8")
    header = (f"-- {d.name}.lua: Wireshark dissector generated by MAVForge (via mavgen WLua).\n"
              f"-- Covers {d.name}.xml" + (f" and {', '.join(d.includes)}" if d.includes else "") + ".\n\n")
    text = _add_checksum_check(text, d, registry)
    if _BINDING_RE.search(text):
        text = _BINDING_RE.sub(lambda _m: binds, text, count=1)
    else:  # mavgen changed its epilogue: append ours and leave theirs alone
        text += "\n" + binds
    return header + text


def readme(d: Dialect, udp_ports, tcp_ports) -> str:
    udp = ", ".join(_port_list(udp_ports)) or "none"
    tcp = ", ".join(_port_list(tcp_ports)) or "none"
    return f"""# Wireshark dissector for {d.name}

`{d.name}.lua` decodes every message in `{d.name}.xml`{" and its includes" if d.includes else ""},
field by field, with units and enum names. It is bound to UDP {udp} and TCP {tcp}.

## Install

Copy `{d.name}.lua` into your personal Lua plugins folder and restart Wireshark
(Help > About Wireshark > Folders shows the exact path):

| OS | Folder |
|---|---|
| Linux / macOS | `~/.local/lib/wireshark/plugins/` |
| Windows | `%APPDATA%\\Wireshark\\plugins\\` |

Or load it for one session:

```
wireshark -X lua_script:{d.name}.lua capture.pcapng
tshark -X lua_script:{d.name}.lua -i lo -f "udp port 14550" -V
```

## Use

- Checksums: every frame is marked Good or Bad against this dialect's CRC_EXTRA.
  A bad frame says which CRC_EXTRA the sender's definition has (or that the frame
  was damaged). Filters: `mavlink_proto.crc_bad`, `mavlink_proto.unknown_msgid`.
- Display filter: `mavlink_proto`, or a field such as
  `mavlink_proto.msgid == {d.messages[0].id if d.messages else 0}`.
- Other ports: right-click a packet > Decode As... > MAVLink protocol, or
  regenerate with `mavforge wireshark {d.name}.xml --udp-port <port>`.
- Serial links: capture the byte stream (for example with a UDP bridge such as
  mavlink-router or MAVProxy `--out udp:127.0.0.1:14550`) and dissect that.

Only one MAVLink Lua dissector can be loaded at a time; remove any older
`mavlink*.lua` from the plugins folder first.
"""


def kit(d: Dialect, registry: Registry | None, udp_ports=DEFAULT_UDP_PORTS,
        tcp_ports=DEFAULT_TCP_PORTS) -> dict[str, str]:
    return {
        f"{d.name}.lua": dissector(d, registry, udp_ports, tcp_ports),
        "README.md": readme(d, udp_ports, tcp_ports),
    }
