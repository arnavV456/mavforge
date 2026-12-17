"""QGroundControl kit: content, C++ compile check, QML render check, setup script."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from mavforge.codegen import generate
from mavforge.integrations import qgc
from mavforge.model import Dialect, Enum, EnumEntry, Field, Message

HERE = Path(__file__).parent
STUBS = HERE / "stubs" / "qgc"
MOCK = HERE / "qgc_mock"
QT_INC = Path("/usr/include/x86_64-linux-gnu/qt6")


def rich_dialect() -> Dialect:
    """Two messages exercising every field kind the kit maps."""
    return Dialect("payload_kit", version=3, enums=[
        Enum("PK_MODE", "Mode", False, [EnumEntry("PK_MODE_IDLE", 0), EnumEntry("PK_MODE_SCAN", 1), EnumEntry("PK_MODE_FAULT", 2)]),
        Enum("PK_FLAGS", "Flags", True, [EnumEntry("PK_FLAGS_A", 1), EnumEntry("PK_FLAGS_B", 2)]),
    ], messages=[
        Message(43200, "PAYLOAD_STATUS", "Payload status", [
            Field("time_usec", "uint64_t", "Timestamp", units="us"),
            Field("mode", "uint8_t", "Mode", enum="PK_MODE"),
            Field("flags", "uint16_t", "Flags", enum="PK_FLAGS", display="bitmask"),
            Field("temp", "int16_t", "Temperature", units="cdegC"),
            Field("offset", "int64_t", "Offset"),
            Field("q", "float[4]", "Quaternion"),
            Field("name", "char[12]", "Name"),
            Field("big", "uint8_t[40]", "Raw bytes"),
            Field("rate", "double", "Rate", units="Hz", extension=True),
        ]),
        Message(43201, "PAYLOAD_EVENT", "Event", [Field("code", "uint32_t", "Code"), Field("level", "int8_t", "Level")]),
    ])


@pytest.fixture
def kit():
    return qgc.kit(rich_dialect())


def test_kit_files(kit):
    for p in ["README.md", "setup_qgc.sh", "payload_kit.xml", "custom/CMakeLists.txt", "custom/cmake/CustomOverrides.cmake",
              "custom/src/MavforgePayloadKitPlugin.h", "custom/src/MavforgePayloadKitPlugin.cc",
              "custom/src/MavforgePayloadKitFactGroups.h", "custom/src/MavforgePayloadKitFactGroups.cc",
              "custom/qml/FlyViewCustomLayer.qml",
              "custom/res/MavforgePayloadKitPayloadStatus.FactMetaData.json"]:
        assert p in kit, p
    cm = kit["custom/CMakeLists.txt"]
    assert 'CUSTOMHEADER="MavforgePayloadKitPlugin.h"' in cm and "CUSTOMCLASS=MavforgePayloadKitPlugin" in cm
    assert 'QT_RESOURCE_ALIAS "QGroundControl/FlyView/FlyViewCustomLayer.qml"' in cm
    # PX4 and ArduPilot support must stay on (unlike QGC's custom-example).
    assert "DISABLE" not in kit["custom/cmake/CustomOverrides.cmake"]


def test_metadata_mapping(kit):
    facts = {f["name"]: f for f in json.loads(kit["custom/res/MavforgePayloadKitPayloadStatus.FactMetaData.json"])["QGC.MetaData.Facts"]}
    assert facts["mode"]["enumStrings"] == "IDLE,SCAN,FAULT" and facts["mode"]["enumValues"] == "0,1,2"
    assert "enumStrings" not in facts["flags"]          # bitmasks are shown as numbers
    assert facts["name"]["type"] == "string"
    assert [n for n in facts if n.startswith("q_")] == ["q_0", "q_1", "q_2", "q_3"]
    assert len([n for n in facts if n.startswith("big_")]) == qgc.MAX_ARRAY_FACTS
    assert facts["temp"]["units"] == "cdegC" and facts["rate"]["decimalPlaces"] == 2
    cc = kit["custom/src/MavforgePayloadKitFactGroups.cc"]
    assert "static_cast<qulonglong>(m.time_usec)" in cc and "static_cast<qlonglong>(m.offset)" in cc


def test_upstream_conflicts_reported(registry):
    d = Dialect("x", messages=[Message(42000, "HEARTBEAT", "d", [Field("a", "uint8_t")])])
    found = qgc.upstream_conflicts(d, registry)
    assert any("icarous" in c for c in found) and any("HEARTBEAT name" in c for c in found)
    assert "Fix these first" in qgc.kit(d, registry)["README.md"]


def _qt_available() -> bool:
    return shutil.which("g++") is not None and (QT_INC / "QtCore" / "QObject").exists()


def _qt_flags() -> list[str]:
    flags = [f"-I{QT_INC}"] + [f"-I{QT_INC / m}" for m in ("QtCore", "QtGui", "QtQml", "QtQuick")]
    if not (QT_INC / "QtCore" / "QApplicationStatic").exists():
        flags.insert(0, f"-I{STUBS / 'qt_compat'}")
    return flags


@pytest.mark.skipif(not _qt_available(), reason="Qt 6 development headers not installed")
def test_generated_cpp_compiles(tmp_path, kit):
    d = rich_dialect()
    generate(d, None, ["C"], tmp_path / "gen")
    for p, t in kit.items():
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text(t)
    inc = [f"-I{STUBS}", f"-I{tmp_path / 'custom' / 'src'}", f"-I{tmp_path / 'gen' / 'c' / 'payload_kit'}"] + _qt_flags()
    moc = shutil.which("moc") or "/usr/lib/qt6/libexec/moc"
    for cc in (tmp_path / "custom" / "src").glob("*.cc"):
        r = subprocess.run(["g++", "-std=c++20", "-fPIC", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", *inc, str(cc)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    if Path(moc).exists():
        for h in (tmp_path / "custom" / "src").glob("*.h"):
            out = tmp_path / f"moc_{h.stem}.cpp"
            subprocess.run([moc, *inc, str(h), "-o", str(out)], check=True, capture_output=True)
            r = subprocess.run(["g++", "-std=c++20", "-fPIC", "-fsyntax-only", "-include", str(h), *inc, str(out)],
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stderr


def render_panel(d: Dialect, out_png: Path, work: Path, live: dict[str, bool] | None = None, msecs: int = 3000) -> str:
    """Build the harness, load the generated QML against mock QGC modules, save a screenshot."""
    files = qgc.kit(d)
    run = work / "qml"
    shutil.copytree(MOCK, run, ignore=shutil.ignore_patterns("harness.cpp"))
    (run / "layer").mkdir()
    (run / "layer" / "FlyViewCustomLayer.qml").write_text(files["custom/qml/FlyViewCustomLayer.qml"])
    msgs = []
    for m in d.messages:
        meta = json.loads(files[f"custom/res/{qgc._json_name(d, m)}"])["QGC.MetaData.Facts"]
        msgs.append({"group": m.name.lower(), "live": (live or {}).get(m.name, True), "facts": meta})
    (run / "spec.json").write_text(json.dumps({"messages": msgs}))
    exe = work / "harness"
    subprocess.run(["g++", "-std=c++17", "-fPIC", str(MOCK / "harness.cpp"), "-o", str(exe), *_qt_flags(),
                    "-lQt6Quick", "-lQt6Qml", "-lQt6Gui", "-lQt6Core"], check=True, capture_output=True)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    r = subprocess.run([str(exe), str(run), str(run / "spec.json"), str(out_png), str(msecs)],
                       capture_output=True, text=True, env=env, timeout=60)
    problems = [ln for ln in r.stderr.splitlines() if ln.startswith(("QML-WARNING", "QML-ERROR"))]
    assert r.returncode == 0 and not problems, r.stderr
    return r.stderr


@pytest.mark.skipif(not _qt_available() or not shutil.which("g++"), reason="Qt 6 not installed")
def test_qml_panel_renders_without_warnings(tmp_path):
    png = tmp_path / "panel.png"
    render_panel(rich_dialect(), png, tmp_path, live={"PAYLOAD_EVENT": False}, msecs=1500)
    assert png.stat().st_size > 1000


@pytest.mark.skipif(not _qt_available() or not shutil.which("g++"), reason="Qt 6 not installed")
def test_tall_panel_scrolls_without_warnings(tmp_path):
    """More messages than fit on screen: the panel must clamp its height and scroll."""
    d = rich_dialect()
    for i in range(4):
        d.messages.append(Message(43300 + i, f"EXTRA_{i}", "x", [Field(f"v{j}", "float") for j in range(8)]))
    render_panel(d, tmp_path / "tall.png", tmp_path, msecs=800)


@pytest.mark.skipif(sys.platform == "win32", reason="bash scripts for Linux; bash on Windows runners is WSL")
def test_setup_script_is_valid_bash(kit, tmp_path):
    script = tmp_path / "setup_qgc.sh"
    script.write_text(kit["setup_qgc.sh"])
    subprocess.run(["bash", "-n", str(script)], check=True)


@pytest.mark.skipif(sys.platform == "win32", reason="bash scripts for Linux; bash on Windows runners is WSL")
def test_setup_script_end_to_end(tmp_path):
    """Run setup_qgc.sh against a fake QGC checkout and a local stand-in mavlink repo."""
    d = rich_dialect()
    mav = tmp_path / "mavlink-upstream"
    defs = mav / "message_definitions" / "v1.0"
    defs.mkdir(parents=True)
    (defs / "all.xml").write_text("<?xml version='1.0'?>\n<mavlink>\n  <include>common.xml</include>\n  <messages/>\n</mavlink>\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(mav)], check=True)
    subprocess.run([*git, "-C", str(mav), "add", "-A"], check=True)
    subprocess.run([*git, "-C", str(mav), "commit", "-qm", "init"], check=True)
    sha = subprocess.run(["git", "-C", str(mav), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

    qgc_dir = tmp_path / "qgroundcontrol"
    (qgc_dir / "cmake").mkdir(parents=True)
    (qgc_dir / "cmake" / "CustomOptions.cmake").write_text(
        f'set(QGC_MAVLINK_GIT_REPO\n    "file://{mav}"\n    CACHE STRING "x"\n)\n'
        f'set(QGC_MAVLINK_GIT_TAG\n    "{sha}"\n    CACHE STRING "x"\n)\n')

    kit_dir = tmp_path / "kit"
    for p, t in qgc.kit(d).items():
        (kit_dir / p).parent.mkdir(parents=True, exist_ok=True)
        (kit_dir / p).write_text(t)
    (kit_dir / "setup_qgc.sh").chmod(0o755)
    for _ in range(2):  # second run must be idempotent
        r = subprocess.run([str(kit_dir / "setup_qgc.sh"), str(qgc_dir)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    all_xml = (kit_dir / "mavlink-payload_kit" / "message_definitions" / "v1.0" / "all.xml").read_text()
    assert all_xml.count("<include>payload_kit.xml</include>") == 1
    assert all_xml.index("payload_kit.xml") > all_xml.index("common.xml")
    assert (qgc_dir / "custom" / "src" / "MavforgePayloadKitPlugin.cc").exists()
    assert "-DQGC_MAVLINK_GIT_TAG=" in r.stdout and "already exists" in r.stdout
