"""Hostile text in a project must never break, or inject into, generated code.

The project below passes validation, so it is what the studio or API would send:
descriptions, units and labels full of quotes, comment markers, Lua long-string
brackets, shell substitutions, HTML, format specifiers and real newlines. Every
generated output is compiled or syntax-checked, the setup scripts are run, and
nothing in the text may execute or escape its comment or string.
"""

import json
import os
import shutil
import sys
import subprocess
import zipfile
import io
from pathlib import Path

import pytest

from mavforge.bundle import build_bundle
from mavforge.model import Dialect, Enum, EnumEntry, Field, Message
from mavforge.validate import validate

HERE = Path(__file__).parent
CANARY = "/tmp/mavforge_pwned_canary"
EVIL = ('mixed "double" and \'single\' quotes; ]]--]==] [[ )MAVFORGE_XML" )MFXML1" $(touch ' + CANARY + ') `touch '
        + CANARY + '` <script>alert(1)</script> <img src=x onerror=alert(1)> %s %n {} {{x}} #endif\n'
        'second line ); int injected = 1; //\n-- injected lua\n# injected shell\n')


def hostile() -> Dialect:
    cmd = Enum("MAV_CMD", "", entries=[EnumEntry("MAV_CMD_HOSTILE_DO", 43190, EVIL + ".", params=[
        {"index": "1", "label": "Gain; rm -rf /", "units": "dB", "description": EVIL + "."},
        {"index": "2", "label": "float", "units": "m", "description": "C# keyword as label."},
        {"index": "3", "label": "ret]]urn--", "units": "s", "description": "Lua-ish label."},
    ])])
    mode = Enum("HOSTILE_MODE", EVIL + ".", entries=[
        EnumEntry("HOSTILE_MODE_A", 0, EVIL + "."), EnumEntry("HOSTILE_MODE_B", 1, "plain.")])
    msg = Message(43180, "HOSTILE_MSG", EVIL, [
        Field("a", "uint8_t", EVIL, units="%"),
        Field("b", "float", EVIL, units="degC"),
        Field("mode", "uint8_t", EVIL, enum="HOSTILE_MODE"),
        Field("text", "char[12]", EVIL),
        Field("arr", "int16_t[3]", EVIL),
        Field("later", "uint16_t", EVIL, extension=True),
    ])
    inbound = Message(43181, "HOSTILE_SET", EVIL, [
        Field("target_system", "uint8_t", EVIL), Field("target_component", "uint8_t", EVIL),
        Field("value", "double", EVIL, units="m")])
    return Dialect("hostile", includes=["common.xml"], version=2, enums=[mode, cmd], messages=[msg, inbound])


@pytest.fixture(scope="module")
def bundle(registry, tmp_path_factory):
    d = hostile()
    errors = [x for x in validate(d, registry) if x.severity == "error"]
    assert not errors, [x.message for x in errors]
    if os.path.exists(CANARY):
        os.remove(CANARY)
    data = build_bundle(d, registry, ["C", "C++11", "Python", "Lua", "Java", "C#", "TypeScript"])
    out = tmp_path_factory.mktemp("hostile")
    zipfile.ZipFile(io.BytesIO(data)).extractall(out)
    yield out / "hostile"
    assert not os.path.exists(CANARY), "text from the project was executed"


def _have_json():
    if not shutil.which("g++"):
        return False
    r = subprocess.run(["g++", "-std=c++17", "-x", "c++", "-fsyntax-only", "-"],
                       input="#include <nlohmann/json.hpp>\n", text=True, capture_output=True)
    return r.returncode == 0


needs_json = pytest.mark.skipif(not _have_json(), reason="g++ or nlohmann/json not installed")


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600, **kw)
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    return r


@pytest.mark.skipif(not shutil.which("gcc"), reason="gcc not installed")
def test_c(bundle, tmp_path):
    (tmp_path / "t.c").write_text('#include "hostile/mavlink.h"\nint main(void){mavlink_message_t m; '
                                  'mavlink_hostile_msg_t p={0}; mavlink_msg_hostile_msg_encode(1,1,&m,&p); return m.len==0;}\n')
    run(["gcc", "-Wall", "-Werror", "-Wno-address-of-packed-member", "-I", str(bundle / "generated/c"),
         str(tmp_path / "t.c"), "-o", str(tmp_path / "t")])
    run([str(tmp_path / "t")])


@pytest.mark.skipif(not shutil.which("g++"), reason="g++ not installed")
@pytest.mark.skipif(sys.platform != "linux",
                    reason="mavgen's C++11 headers need Linux's <endian.h> (htole16...), absent on macOS and MinGW")
def test_cpp11(bundle, tmp_path):
    (tmp_path / "t.cpp").write_text('#include "hostile/hostile.hpp"\nint main(){mavlink::hostile::msg::HOSTILE_MSG m; (void)m; return 0;}\n')
    run(["g++", "-std=c++11", "-fsyntax-only", "-I", str(bundle / "generated/cpp11"), str(tmp_path / "t.cpp")])


def test_python(bundle):
    run(["python", "-c", f"import runpy; runpy.run_path({str(bundle / 'generated/python/hostile.py')!r})"])


@pytest.mark.skipif(not (shutil.which("luac5.4") or shutil.which("luac")), reason="luac not installed")
def test_lua_everywhere(bundle):
    luac = shutil.which("luac5.4") or shutil.which("luac")
    files = (list((bundle / "generated/lua").rglob("*.lua")) + list((bundle / "integrations/ardupilot").rglob("*.lua"))
             + list((bundle / "integrations/wireshark").rglob("*.lua")))
    assert len(files) >= 4
    for f in files:
        run([luac, "-p", str(f)])
    script = (bundle / "integrations/ardupilot/scripts/hostile_example.lua").read_text()
    assert "\n-- injected lua" not in script and "\nsecond line" not in script


@needs_json
def test_mavsdk_client(bundle):
    run(["g++", "-std=c++17", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", "-I", str(HERE / "stubs"),
         "-I", str(bundle / "integrations/mavsdk"), str(bundle / "integrations/mavsdk/example.cpp")])


@needs_json
def test_mavsdk_embedded_xml_is_intact(bundle, tmp_path):
    """The raw string must hold the dialect XML exactly (nothing cut off by a delimiter)."""
    (tmp_path / "t.cpp").write_text('#include <cstdio>\n#include "hostile_client.hpp"\n'
                                    'int main(){ std::fputs(hostile::dialect_xml(), stdout); }\n')
    run(["g++", "-std=c++17", "-I", str(HERE / "stubs"), "-I", str(bundle / "integrations/mavsdk"),
         str(tmp_path / "t.cpp"), "-o", str(tmp_path / "t")])
    out = run([str(tmp_path / "t")]).stdout
    from mavforge.xmlio import parse_dialect_string
    d = parse_dialect_string(out, "hostile")
    assert [m.name for m in d.messages] == ["HOSTILE_MSG", "HOSTILE_SET"]
    assert ")MAVFORGE_XML\"" in d.messages[0].description


def test_docs_escape_html(bundle):
    html = (bundle / "docs/hostile.html").read_text()
    assert "<script>alert(1)</script>" not in html and "<img src=x" not in html
    assert "&lt;script&gt;" in html


@pytest.mark.skipif(sys.platform == "win32", reason="bash scripts for Linux; bash on Windows runners is WSL")
def test_json_and_shell(bundle, tmp_path):
    for f in (bundle / "integrations/qgc").rglob("*.json"):
        json.loads(f.read_text())
    for sh in list(bundle.rglob("*.sh")):
        run(["bash", "-n", str(sh)])
    ap = tmp_path / "ap"
    (ap / "modules/mavlink/message_definitions/v1.0").mkdir(parents=True)
    (ap / "modules/mavlink/message_definitions/v1.0/all.xml").write_text("<mavlink>\n  <include>common.xml</include>\n</mavlink>\n")
    (ap / "libraries/AP_Scripting/modules/MAVLink").mkdir(parents=True)
    run(["bash", str(bundle / "integrations/ardupilot/setup_ardupilot.sh"), str(ap), str(tmp_path / "scripts")])
    assert not os.path.exists(CANARY)


def test_px4_comments_stay_comments(bundle):
    for f in (bundle / "integrations/px4").rglob("*.msg"):
        for line in f.read_text().splitlines():
            s = line.strip()
            assert not s.startswith(("second line", "-- injected", "# injected shell")) or s.startswith("#"), line


@pytest.mark.skipif(not shutil.which("dotnet") or not os.environ.get("MISSIONPLANNER_DIR"),
                    reason="needs dotnet and MISSIONPLANNER_DIR")
def test_mission_planner_plugin_compiles(bundle, tmp_path):
    work = tmp_path / "plugin"
    shutil.copytree(HERE / "missionplanner/plugin", work)
    plugin = next((bundle / "integrations/missionplanner").glob("*.cs"))
    out = run(["dotnet", "build", "-nologo", "-p:MissionPlannerDir=" + os.environ["MISSIONPLANNER_DIR"],
               "-p:PluginFile=" + str(plugin)], cwd=work).stdout
    assert not [l for l in out.splitlines() if "warning" in l and plugin.name in l]


def test_qgc_overlay_compiles(bundle, tmp_path):
    from test_qgc import STUBS, _qt_available, _qt_flags
    if not _qt_available() or not shutil.which("g++"):
        pytest.skip("Qt 6 not installed")
    src = bundle / "integrations/qgc/custom/src"
    inc = [f"-I{STUBS}", f"-I{src}", f"-I{bundle / 'generated/c/hostile'}", f"-I{bundle / 'generated/c'}"] + _qt_flags()
    for cc in src.glob("*.cc"):
        run(["g++", "-std=c++20", "-fPIC", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", *inc, str(cc)])


def test_qgc_panel_loads(tmp_path):
    from test_qgc import _qt_available, render_panel
    if not _qt_available() or not shutil.which("g++"):
        pytest.skip("Qt 6 not installed")
    from mavforge.integrations.common import code_safe
    render_panel(code_safe(hostile()), tmp_path / "panel.png", tmp_path)  # fails on any QML warning or error
