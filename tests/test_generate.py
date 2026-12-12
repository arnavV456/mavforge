import json
import re
import shutil
import subprocess
import zipfile
import io

import pytest

from mavforge.bundle import build_bundle
from mavforge.codec import encode, sample_values
from mavforge.codegen import LANGUAGES, CodegenError, generate
from mavforge.integrations import mavsdk, px4
from mavforge.model import Dialect, Field, Message
from pathlib import Path

STUBS = Path(__file__).parent / "stubs"


def test_all_languages_generate(example, registry, tmp_path):
    res = generate(example, registry, list(LANGUAGES), tmp_path)
    assert {r.language for r in res} == set(LANGUAGES)
    for r in res:
        assert any(r.path.rglob("*")), r.language


def test_language_names_are_case_insensitive(example, registry, tmp_path):
    res = generate(example, registry, ["python", "c++11"], tmp_path)
    assert [r.language for r in res] == ["Python", "C++11"]
    with pytest.raises(CodegenError, match="Unsupported"):
        generate(example, registry, ["cobol"], tmp_path)


def test_mavgen_errors_surface_as_codegen_error(tmp_path):
    d = Dialect("bad", messages=[Message(43001, "M", "d", [Field("a", "uint8_t"), Field("a", "uint8_t")])])
    with pytest.raises(CodegenError):
        generate(d, None, ["C"], tmp_path)


@pytest.mark.skipif(not shutil.which("gcc"), reason="gcc not installed")
def test_generated_c_matches_simulator(example, registry, tmp_path):
    """Compile mavgen's C output and check it produces the bytes our encoder produces."""
    generate(example, registry, ["C"], tmp_path)
    m = example.message_by_name("DRONE_HEALTH")
    vals = sample_values(m, {e.name: e for e in example.enums})
    # Use the snippet the docs generator produces, so the docs are tested too.
    from mavforge.docs import snippets
    snippet = snippets(example, m, {e.name: e for e in example.enums})["C"]
    decls = "\n".join(line for line in snippet.splitlines() if re.match(r"^\w+ \w+\[\d+\] = ", line))
    args = ", ".join(f'"{vals[f.name]}"' if isinstance(vals[f.name], str) else str(vals[f.name]) for f in m.fields)
    args = ", ".join(f.name if f.ftype.array_length else str(vals[f.name]) for f in m.fields)
    src = tmp_path / "t.c"
    src.write_text(f"""
#include <stdio.h>
#include "drone_health/mavlink.h"
int main(void) {{
    {decls}
    mavlink_message_t msg; uint8_t buf[MAVLINK_MAX_PACKET_LEN];
    mavlink_msg_drone_health_pack(1, 1, &msg, {args});
    uint16_t n = mavlink_msg_to_send_buffer(buf, &msg);
    for (int i = 0; i < n; i++) printf("%02x", buf[i]);
    return 0;
}}""")
    exe = tmp_path / "t"
    subprocess.run(["gcc", "-I", str(tmp_path / "c"), str(src), "-o", str(exe)], check=True, capture_output=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
    assert out == encode(m, vals, sysid=1, compid=1, seq=0).data.hex()


def test_px4_kit(example):
    files = px4.kit(example)
    assert "msg/DroneHealth.msg" in files and "streams/DRONE_HEALTH.hpp" in files
    assert "uint64 timestamp" in files["msg/DroneHealth.msg"]
    assert "char[16] note" in files["msg/DroneHealth.msg"]
    assert "memcpy(msg.note" in files["streams/DRONE_HEALTH.hpp"]
    assert 'CONFIG_MAVLINK_DIALECT="drone_health"' in files["README.md"]


@pytest.mark.skipif(not shutil.which("g++"), reason="g++ not installed")
def test_mavsdk_client_compiles(example, tmp_path):
    try:
        subprocess.run(["g++", "-std=c++17", "-x", "c++", "-fsyntax-only", "-"], input="#include <nlohmann/json.hpp>\n",
                       text=True, check=True, capture_output=True)
    except subprocess.CalledProcessError:
        pytest.skip("nlohmann/json not installed")
    for p, t in mavsdk.kit(example).items():
        (tmp_path / p).write_text(t)
    r = subprocess.run(["g++", "-std=c++17", "-fsyntax-only", "-Wall", "-Wextra", "-I", str(STUBS), "-I", str(tmp_path),
                        str(tmp_path / "example.cpp")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_bundle(example, registry):
    data = build_bundle(example, registry, ["Python"])
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    for p in ["definitions/drone_health.xml", "docs/drone_health.md", "docs/drone_health.html",
              "integrations/px4/README.md", "integrations/mavsdk/drone_health_client.hpp",
              ".github/workflows/validate.yml", "generated/python/drone_health.py", "examples/send.py",
              "integrations/qgc/setup_qgc.sh", "integrations/qgc/custom/qml/FlyViewCustomLayer.qml",
              "integrations/wireshark/drone_health.lua", "integrations/wireshark/README.md",
              "integrations/ardupilot/setup_ardupilot.sh", "integrations/ardupilot/scripts/drone_health_example.lua",
              "integrations/ardupilot/scripts/modules/MAVLink/mavlink_msg_DRONE_HEALTH.lua",
              "integrations/missionplanner/MavforgeDroneHealthPlugin.cs"]:
        assert f"drone_health/{p}" in names, p
    assert json.loads(z.read("drone_health/mavforge.json"))["name"] == "drone_health"
    assert (z.getinfo("drone_health/integrations/qgc/setup_qgc.sh").external_attr >> 16) & 0o111  # executable
    assert (z.getinfo("drone_health/integrations/ardupilot/setup_ardupilot.sh").external_attr >> 16) & 0o111
    assert "conn.first_byte = False" in z.read("drone_health/examples/send.py").decode()
    compile(z.read("drone_health/examples/send.py").decode(), "send.py", "exec")
