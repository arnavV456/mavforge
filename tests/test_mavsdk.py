"""MAVSDK kit: generated client compiles, parses MAVSDK's JSON, builds commands."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from mavforge.integrations import mavsdk
from mavforge.model import Dialect, Enum, EnumEntry, Field, Message

STUBS = Path(__file__).parent / "stubs"


def rich_dialect() -> Dialect:
    cmd = Enum("MAV_CMD", "", entries=[
        EnumEntry("MAV_CMD_PAYLOAD_SET_GAIN", 43200, "Set the sensor gain.", params=[
            {"index": "1", "label": "Gain", "units": "dB", "description": "Gain to apply"},
            {"index": "2", "label": "Channel", "description": "Channel, 0 for all"},
            {"index": "3", "reserved": "true", "default": "NaN", "description": ""},
        ]),
        EnumEntry("MAV_CMD_PAYLOAD_RESET", 43201, "Reset the payload."),
    ])
    msg = Message(43210, "PAYLOAD_STATE", "Payload readings.", [
        Field("time_usec", "uint64_t", "Timestamp", units="us"),
        Field("temps", "float[4]", "Temperatures", units="degC"),
        Field("gain", "float", "Current gain", units="dB"),
        Field("counts", "uint16_t[3]", "Counters"),
        Field("label", "char[12]", "Label"),
        Field("mode", "uint8_t", "Mode"),
    ])
    return Dialect("payload", includes=["common.xml"], enums=[cmd], messages=[msg])


def _have_json():
    if not shutil.which("g++"):
        return False
    r = subprocess.run(["g++", "-std=c++17", "-x", "c++", "-fsyntax-only", "-"],
                       input="#include <nlohmann/json.hpp>\n", text=True, capture_output=True)
    return r.returncode == 0


needs_cxx = pytest.mark.skipif(not _have_json(), reason="g++ or nlohmann/json not installed")


def test_command_helpers_generated():
    h = mavsdk.header(rich_dialect())
    assert "CommandAck command_payload_set_gain(float gain, float channel, uint8_t target_system = 1" in h
    assert 'j["command"] = 43200; // MAV_CMD_PAYLOAD_SET_GAIN' in h
    assert 'j["param3"] = std::numeric_limits<float>::quiet_NaN();' in h  # reserved, default NaN
    assert 'j["param4"] = 0.0f;' in h
    assert "CommandAck command_payload_reset(uint8_t target_system = 1, uint8_t target_component = 1)" in h
    assert "_direct.send_command(msg)" in h
    assert "find_package(MAVSDK 4.4 REQUIRED)" in mavsdk.cmake(rich_dialect())


def test_no_command_block_without_mav_cmd(example):
    assert "CommandAck" not in mavsdk.header(example)


@needs_cxx
def test_client_compiles_against_stub(tmp_path):
    for p, t in mavsdk.kit(rich_dialect()).items():
        (tmp_path / p).write_text(t)
    r = subprocess.run(["g++", "-std=c++17", "-fsyntax-only", "-Wall", "-Wextra", "-Werror", "-I", str(STUBS),
                        "-I", str(tmp_path), str(tmp_path / "example.cpp")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


@needs_cxx
def test_parse_handles_mavsdk_json(tmp_path):
    """MAVSDK emits NaN/Inf as null and arrays as JSON arrays; parse must not throw."""
    (tmp_path / "payload_client.hpp").write_text(mavsdk.header(rich_dialect()))
    fields = {"message_id": 43210, "message_name": "PAYLOAD_STATE", "time_usec": 123456789012,
              "temps": [21.5, None, 30.25, 40.0], "gain": None, "counts": [1, 2, 3],
              "label": "cam-A", "mode": 2}
    (tmp_path / "main.cpp").write_text("""
#include "payload_client.hpp"
#include <cmath>
#include <iostream>
int main(int, char** argv) {
    auto v = payload::Client::parse_payload_state(argv[1]);
    std::cout << v.time_usec << ' ' << v.temps[0] << ' ' << std::isnan(v.temps[1]) << ' ' << v.temps[2]
              << ' ' << std::isnan(v.gain) << ' ' << v.counts[2] << ' ' << v.label << ' ' << int(v.mode) << '\\n';
    auto bad = payload::Client::parse_payload_state("not json");
    std::cout << bad.counts[0] << '\\n';
    payload::CommandAck ack = payload::CommandAck::from({mavsdk::MavlinkDirect::Result::Success,
        {"COMMAND_ACK", 1, 1, 0, 0, R"({"command":43200,"result":0,"progress":0,"result_param2":7})"}});
    std::cout << ack.accepted() << ' ' << ack.result_param2 << '\\n';
    payload::CommandAck denied = payload::CommandAck::from({mavsdk::MavlinkDirect::Result::Success,
        {"COMMAND_ACK", 1, 1, 0, 0, R"({"command":43200,"result":2})"}});
    std::cout << denied.accepted() << ' ' << denied.mav_result << '\\n';
}
""")
    exe = tmp_path / "t"
    r = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(STUBS), "-I", str(tmp_path),
                        str(tmp_path / "main.cpp"), "-o", str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = subprocess.run([str(exe), json.dumps(fields)], capture_output=True, text=True, check=True).stdout.split("\n")
    assert out[0] == "123456789012 21.5 1 30.25 1 3 cam-A 2"
    assert out[1] == "0"
    assert out[2] == "1 7"
    assert out[3] == "0 2"
