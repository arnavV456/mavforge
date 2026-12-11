"""Every generated integration, built for every upstream vendor dialect.

The other tests use dialects written for them. Real dialects have shapes those
miss (a message with only text fields broke the Mission Planner plugin), so here
each kit is generated for each dialect upstream publishes and compiled or parsed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from mavforge.codegen import generate
from mavforge.integrations import ardupilot, mavsdk, qgc, wireshark
from mavforge.validate import validate

from test_mavsdk import needs_cxx
from test_qgc import STUBS as QGC_STUBS, _qt_available, _qt_flags

HERE = Path(__file__).parent
VENDORS = ["ASLUAV", "AVSSUAS", "csAirLink", "cubepilot", "loweheiser", "marsh", "stemstudios",
           "storm32", "uAvionix", "icarous", "paparazzi", "ardupilotmega", "development"]
LUAC = shutil.which("luac5.4") or shutil.which("luac")


@pytest.fixture(params=VENDORS)
def vendor(request, registry):
    name = request.param + ".xml"
    if name not in registry.names():
        pytest.skip(f"{name} not in this copy of the upstream definitions")
    return registry.load(name)


def _write(files: dict, root: Path) -> None:
    for p, t in files.items():
        if t is None:
            continue
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_text(t)


def test_vendor_dialect_validates(vendor, registry):
    assert not [x for x in validate(vendor, registry) if x.severity == "error"]


@pytest.mark.skipif(LUAC is None, reason="luac not installed")
def test_ardupilot_and_wireshark_lua_parse(vendor, registry, tmp_path):
    _write(ardupilot.kit(vendor, registry), tmp_path / "ap")
    _write(wireshark.kit(vendor, registry), tmp_path / "ws")
    files = list(tmp_path.rglob("*.lua"))
    assert files
    for f in files:
        r = subprocess.run([LUAC, "-p", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, (f.name, r.stderr)


@needs_cxx
def test_mavsdk_client_compiles(vendor, tmp_path):
    _write(mavsdk.kit(vendor), tmp_path)
    r = subprocess.run(["g++", "-std=c++17", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", "-I", str(HERE / "stubs"),
                        "-I", str(tmp_path), str(tmp_path / "example.cpp")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]


@pytest.mark.skipif(not _qt_available(), reason="Qt 6 development headers not installed")
def test_qgc_cpp_compiles(vendor, registry, tmp_path):
    generate(vendor, registry, ["C"], tmp_path / "gen")
    _write(qgc.kit(vendor, registry), tmp_path)
    inc = [f"-I{QGC_STUBS}", f"-I{tmp_path / 'custom' / 'src'}",
           f"-I{tmp_path / 'gen' / 'c' / vendor.name}"] + _qt_flags()
    for cc in (tmp_path / "custom" / "src").glob("*.cc"):
        r = subprocess.run(["g++", "-std=c++20", "-fPIC", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", *inc, str(cc)],
                           capture_output=True, text=True)
        assert r.returncode == 0, (cc.name, r.stderr[-3000:])
