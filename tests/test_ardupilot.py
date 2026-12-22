"""ArduPilot kit: Lua modules match mavgen, encode like MAVForge, setup script works."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from mavforge.codec import pack_payload
from mavforge.integrations import ardupilot
from mavforge.model import Dialect
from mavforge.xmlio import to_xml

LUA = shutil.which("lua5.4") or shutil.which("lua")


FIXTURE = Path(__file__).parent / "fixtures" / "mf_test.xml"


def dialect() -> Dialect:
    """Two messages (one with arrays, char[] and an extension; one GCS -> vehicle) and a MAV_CMD.
    The SITL test needs firmware built from this same file."""
    from mavforge.xmlio import load_dialect
    return load_dialect(FIXTURE)


def test_modules_match_mavgen_for_every_upstream_message(registry, tmp_path):
    """Our Lua modules equal mavgen's Lua output for ~400 messages. pymavlink 2.4.50 leaves
    out extensions_start, which we add; pymavlink master (Dec 2026) writes the same line."""
    from pymavlink.generator import mavgen
    out = tmp_path / "modules" / "MAVLink"
    mavgen.mavgen(mavgen.Opts(str(out), wire_protocol="2.0", language="Lua", validate=False),
                  [str(registry.directory / "all.xml")])
    checked = 0
    for d in registry.all_dialects:
        for m in d.messages:
            path = out / f"mavlink_msg_{m.name}.lua"
            if not path.exists():  # dialects all.xml leaves out (e.g. paparazzi)
                continue
            ref = path.read_text()
            ours = ardupilot.message_module(m)
            if ".extensions_start" in ref:
                assert ours.strip() == ref.strip(), m.name
            else:
                ours_wo = "\n".join(l for l in ours.splitlines() if ".extensions_start" not in l)
                assert ours_wo.strip() == ref.strip(), m.name
            assert (".extensions_start" in ours) == bool(m.extension_fields)
            checked += 1
    assert checked > 300


def test_kit_files_and_example():
    files = ardupilot.kit(dialect())
    assert set(files) == {"mf_test.xml", "setup_ardupilot.sh", "README.md", "scripts/mf_test_example.lua",
                          "scripts/modules/MAVLink/mavlink_msg_MF_HEALTH.lua",
                          "scripts/modules/MAVLink/mavlink_msg_MF_PAYLOAD_SET.lua"}
    lua = files["scripts/mf_test_example.lua"]
    assert "mavlink:block_command(id)" in lua and "MAV_CMD_MF_SET_GAIN = 43150" in lua
    assert 'send_all("MF_HEALTH"' in lua and 'send_all("MF_PAYLOAD_SET"' not in lua  # has target_system: inbound
    assert "MF_HEALTH.extensions_start = 5" in files["scripts/modules/MAVLink/mavlink_msg_MF_HEALTH.lua"]
    assert "GCS_MAVLINK::handle_message" in files["README.md"]


@pytest.mark.skipif(LUA is None, reason="lua not installed")
def test_lua_compiles_and_encodes_like_mavforge(tmp_path):
    """Run the module through a minimal copy of ArduPilot's encoder: bytes must equal pack_payload."""
    d = dialect()
    m = d.messages[0]
    mod = tmp_path / "MAVLink"
    mod.mkdir()
    (mod / "mavlink_msg_MF_HEALTH.lua").write_text(ardupilot.message_module(m))
    # The encode() loop below is the field-packing logic of ArduPilot's mavlink_msgs.encode.
    (tmp_path / "t.lua").write_text(r'''
package.path = arg[1] .. "/?.lua;" .. package.path
local map = require("MAVLink/mavlink_msg_MF_HEALTH")
local msg = { cpu_load = 7, motor_temp = 61.25, vib = { -1, 2, 300 }, state = 1, note = "hello" }
local fmt, vals = "<", {}
for i, v in ipairs(map.fields) do
  local value = msg[v[1]]
  if value == nil and not (map.extensions_start and i > map.extensions_start) then error("missing " .. v[1]) end
  if v[3] then
    fmt = fmt .. string.rep(string.sub(v[2], 2), v[3])
    for j = 1, v[3] do vals[#vals + 1] = (value or {})[j] or 0 end
  else
    fmt = fmt .. string.sub(v[2], 2)
    if value == nil then value = (string.sub(v[2], 2, 2) == "c") and "" or 0 end
    vals[#vals + 1] = value
  end
end
io.write((string.gsub(string.pack(fmt, table.unpack(vals)), ".", function(c) return string.format("%02x", c:byte()) end)))
''')
    out = subprocess.run([LUA, str(tmp_path / "t.lua"), str(tmp_path)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    expected = pack_payload(m, {"cpu_load": 7, "motor_temp": 61.25, "vib": [-1, 2, 300], "state": 1,
                                "note": "hello", "flight_count": 0})
    assert out.stdout == expected.hex()


def _lua_has_integers() -> bool:
    """ArduPilot runs Lua 5.3; the example uses math.type, which 5.1 and 5.2 lack."""
    return LUA is not None and subprocess.run([LUA, "-e", "assert(math.type)"], capture_output=True).returncode == 0


# A stand-in for ArduPilot's bindings. send_chan follows lua_mavlink_send_chan in
# AP_Scripting/lua_bindings.cpp: range check, then nil without a port, then the message ID.
RUN_EXAMPLE = r'''
local script, buffers, ports, known = arg[1], tonumber(arg[2]), tonumber(arg[3]), arg[4] == "known"
package.preload["MAVLink/mavlink_msgs"] = function()
    return { get_msgid = function() return 76 end, encode = function() return 1, "payload" end }
end
local sent, now = {}, 0
mavlink = {
    init = function() end, register_rx_msgid = function() end, block_command = function() end,
    receive_chan = function() end,
    send_chan = function(self, chan, msgid, payload)
        assert(self == mavlink and payload == "payload")
        if chan < 0 or chan > buffers - 1 then error("bad argument #2 to 'send_chan' (out of range)") end
        if chan >= ports then return end
        if not known then error("Unknown MAVLink message ID (" .. msgid .. ")") end
        sent[#sent + 1] = chan
        return chan ~= 1  -- false: no room on that channel just now; the others must still be tried
    end,
}
gcs = { send_text = function() end }
millis = function() return { toint = function() now = now + 1000; return now end } end
local update = dofile(script)
update()
print(table.concat(sent, " "))
'''


def _run_example(tmp_path, buffers: int, ports: int, known: bool = True):
    (tmp_path / "example.lua").write_text(ardupilot.example_script(dialect()))
    (tmp_path / "run.lua").write_text(RUN_EXAMPLE)
    return subprocess.run([LUA, str(tmp_path / "run.lua"), str(tmp_path / "example.lua"), str(buffers), str(ports),
                           "known" if known else "unknown"], capture_output=True, text=True)


@pytest.mark.skipif(not _lua_has_integers(), reason="Lua 5.3 or later not installed")
@pytest.mark.parametrize("buffers, ports", [(5, 5), (8, 8), (16, 16), (5, 3), (16, 3), (5, 1), (5, 0)])
def test_example_sends_on_every_channel_and_keeps_running(tmp_path, buffers, ports):
    """MAVLINK_COMM_NUM_BUFFERS is 5, 8 or 16; send_chan raises above it, even with every channel in use."""
    r = _run_example(tmp_path, buffers, ports)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == [str(c) for c in range(ports)] * 2  # two update() calls


@pytest.mark.skipif(not _lua_has_integers(), reason="Lua 5.3 or later not installed")
def test_example_still_reports_a_message_the_firmware_lacks(tmp_path):
    r = _run_example(tmp_path, 5, 5, known=False)
    assert r.returncode != 0 and "Unknown MAVLink message ID" in r.stderr


@pytest.mark.skipif(not shutil.which("luac5.4") and not shutil.which("luac"), reason="luac not installed")
def test_example_script_is_valid_lua(tmp_path):
    f = tmp_path / "x.lua"
    f.write_text(ardupilot.example_script(dialect()))
    r = subprocess.run([shutil.which("luac5.4") or shutil.which("luac"), "-p", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="bash scripts for Linux; bash on Windows runners is WSL")
def test_setup_script(tmp_path):
    d = dialect()
    kit = tmp_path / "kit"
    for p, t in ardupilot.kit(d).items():
        (kit / p).parent.mkdir(parents=True, exist_ok=True)
        (kit / p).write_text(t)
    os.chmod(kit / "setup_ardupilot.sh", 0o755)
    ap = tmp_path / "ardupilot"
    defs = ap / "modules/mavlink/message_definitions/v1.0"
    defs.mkdir(parents=True)
    (defs / "all.xml").write_text("<mavlink>\n  <include>ardupilotmega.xml</include>\n  <include>common.xml</include>\n  <messages/>\n</mavlink>\n")
    apmod = ap / "libraries/AP_Scripting/modules/MAVLink"
    apmod.mkdir(parents=True)
    for f in ("mavlink_msgs.lua", "mavlink_msg_COMMAND_LONG.lua", "mavlink_msg_COMMAND_ACK.lua"):
        (apmod / f).write_text("-- " + f)
    scripts = tmp_path / "sitl" / "scripts"
    for _ in range(2):  # idempotent
        r = subprocess.run(["bash", str(kit / "setup_ardupilot.sh"), str(ap), str(scripts)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    allxml = (defs / "all.xml").read_text()
    assert allxml.count("<include>mf_test.xml</include>") == 1
    assert allxml.index("common.xml") < allxml.index("mf_test.xml") < allxml.index("<messages/>")
    assert (defs / "mf_test.xml").read_text() == to_xml(d)
    names = {p.name for p in (scripts / "modules/MAVLink").iterdir()}
    assert {"mavlink_msgs.lua", "mavlink_msg_COMMAND_LONG.lua", "mavlink_msg_MF_HEALTH.lua"} <= names
    assert (scripts / "mf_test_example.lua").exists()
    r = subprocess.run(["bash", str(kit / "setup_ardupilot.sh"), str(tmp_path / "nope")], capture_output=True, text=True)
    assert r.returncode != 0 and "not found" in r.stderr
