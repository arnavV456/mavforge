"""Mission Planner plugin: generated C#, and checks against Mission Planner's real MAVLink library.

The .NET tests need `dotnet` and MISSIONPLANNER_DIR pointing at a Mission Planner
checkout (only ExtLibs/Mavlink is used); CI provides both.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from mavforge.codec import encode
from mavforge.crc import crc_extra
from mavforge.integrations import missionplanner as mp
from mavforge.wire import ordered_fields, payload_length

from test_ardupilot import dialect

HERE = Path(__file__).parent / "missionplanner"
MP_DIR = os.environ.get("MISSIONPLANNER_DIR")
needs_dotnet = pytest.mark.skipif(
    not shutil.which("dotnet") or not MP_DIR or not Path(MP_DIR, "ExtLibs/Mavlink/MAVLink.csproj").exists(),
    reason="set MISSIONPLANNER_DIR to a Mission Planner checkout and install dotnet")


def test_structs_follow_wire_order_and_lengths():
    d = dialect()
    src = mp.plugin_source(d)
    for m in d.messages:
        body = src.split(f"public struct {mp.struct_name(m)}")[1].split("\n    }")[0]
        names = re.findall(r"public \w+(?:\[\])? (\w+);", body)
        assert names == [f.name for f in ordered_fields(m)]
        assert (f"new MAVLink.message_info({m.id}, \"{m.name}\", {crc_extra(m)}, "
                f"{payload_length(m, include_extensions=False)}, {payload_length(m)}, typeof({mp.struct_name(m)}))") in src
        assert f"Size = {payload_length(m)})]" in src
    assert "[MarshalAs(UnmanagedType.ByValArray, SizeConst = 3)]\n        public short[] vib;" in src
    assert "public byte[] note;" in src


def test_commands_and_plugin_shell():
    d = dialect()
    src = mp.plugin_source(d)
    assert "public const ushort MAV_CMD_MF_SET_GAIN = 43150;" in src
    assert "public static bool MfSetGain(float gain, float channel, uint sysid = 0, byte compid = 0)" in src
    assert "(MAVLink.MAV_CMD)43150, gain, channel, 0, 0, 0, 0, 0, true)" in src
    assert f"public class {mp.plugin_class(d)} : MissionPlanner.Plugin.Plugin" in src
    assert len(re.findall(r"^#if !MAVFORGE_CORE_ONLY$", src, re.M)) == 2
    assert set(mp.kit(d)) == {"MavforgeMfTestPlugin.cs", "README.md"}


def test_no_commands_section_without_mav_cmd(example):
    src = mp.plugin_source(example)
    assert "class Commands" not in src and "doCommand" not in src


def _run(args, cwd):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return r.stdout


@needs_dotnet
def test_real_mission_planner_parser_decodes_and_reencodes(tmp_path):
    """Before Register() MP drops the frames; after, it decodes them and re-encodes byte for byte."""
    d = dialect()
    plugin = tmp_path / mp.file_name(d)
    plugin.write_text(mp.plugin_source(d))
    h, p = d.messages
    f1 = encode(h, {"cpu_load": 7, "motor_temp": 61.25, "vib": [-1, 2, 300], "state": 1, "note": "hello",
                    "flight_count": 60}, version=2, seq=5, sysid=1, compid=1).data
    f2 = encode(p, {"target_system": 1, "target_component": 1, "token": 123456, "value": 2.5, "tag": "hi"},
                version=2, seq=6, sysid=255, compid=190).data
    frames = tmp_path / "frames.txt"
    frames.write_text(f1.hex() + "\n" + f2.hex() + "\n")
    work = tmp_path / "core"
    shutil.copytree(HERE / "core", work)
    out = _run(["dotnet", "run", "-p:MissionPlannerDir=" + MP_DIR, "-p:PluginFile=" + str(plugin), "--",
                str(frames)], work)
    lines = [l for l in out.splitlines() if l.split(" ")[0] in ("before", "register", "register-again", "decoded", "reencoded")]
    assert lines == [
        "before dropped", "before dropped",
        "register 2", "register-again 0",
        "decoded MF_HEALTH cpu_load=7 %;motor_temp=61.25 degC;vib=[-1, 2, 300];state=1;note=hello;flight_count=60",
        "decoded MF_PAYLOAD_SET target_system=1;target_component=1;token=123456;value=2.5;tag=hi",
        "reencoded " + f1.hex(), "reencoded " + f2.hex(),
    ]


@needs_dotnet
@pytest.mark.parametrize("which", ["with_commands", "messages_only"])
def test_full_plugin_compiles_for_net472(tmp_path, which, example):
    d = dialect() if which == "with_commands" else example
    plugin = tmp_path / mp.file_name(d)
    plugin.write_text(mp.plugin_source(d))
    work = tmp_path / "plugin"
    shutil.copytree(HERE / "plugin", work)
    out = _run(["dotnet", "build", "-nologo", "-p:MissionPlannerDir=" + MP_DIR, "-p:PluginFile=" + str(plugin)], work)
    plugin_warnings = [l for l in out.splitlines() if "warning" in l and mp.file_name(d) in l]
    assert not plugin_warnings, plugin_warnings


@needs_dotnet
@pytest.mark.parametrize("name", ["csAirLink", "uAvionix", "storm32"])
def test_plugin_compiles_for_vendor_dialects(tmp_path, name, registry):
    """Upstream vendor dialects: messages with only text or array fields (no quick-tab
    values) must still compile."""
    from mavforge.integrations.common import code_safe
    d = code_safe(registry.load(name + ".xml"))
    plugin = tmp_path / mp.file_name(d)
    plugin.write_text(mp.plugin_source(d))
    work = tmp_path / "plugin"
    shutil.copytree(HERE / "plugin", work)
    _run(["dotnet", "build", "-nologo", "-p:MissionPlannerDir=" + MP_DIR, "-p:PluginFile=" + str(plugin)], work)
