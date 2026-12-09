"""End to end against a real MAVSDK install (set MAVSDK_PREFIX to its install prefix).

A Python fake autopilot sends HEARTBEAT and a custom message over UDP and acks a
custom command. The generated client, linked against real MAVSDK, must decode
the message (including a NaN float) and report the command as accepted.
"""

import math
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from mavforge.codec import encode
from mavforge.integrations import mavsdk

from test_mavsdk import rich_dialect

PREFIX = os.environ.get("MAVSDK_PREFIX")
pytestmark = pytest.mark.skipif(not PREFIX or not shutil.which("cmake"), reason="set MAVSDK_PREFIX to a MAVSDK v4.4+ install")

MAIN = r"""
#include "payload_client.hpp"
#include <chrono>
#include <cmath>
#include <future>
#include <iostream>
#include <thread>
using namespace mavsdk;

int main(int, char** argv)
{
    Mavsdk m{Mavsdk::Configuration{ComponentType::CompanionComputer}};
    if (m.add_any_connection(argv[1]) != ConnectionResult::Success) { std::cerr << "conn\n"; return 2; }
    auto system = m.first_autopilot(10.0);
    if (!system) { std::cerr << "no autopilot\n"; return 3; }
    payload::Client client{system.value()};
    if (client.load() != MavlinkDirect::Result::Success) { std::cerr << "load\n"; return 4; }

    std::promise<payload::PayloadState> got;
    auto fut = got.get_future();
    bool done = false;
    auto sub = client.subscribe_payload_state([&](const payload::PayloadState& v, uint32_t, uint32_t) {
        if (!done) { done = true; got.set_value(v); }
    });
    if (fut.wait_for(std::chrono::seconds(10)) != std::future_status::ready) { std::cerr << "no message\n"; return 5; }
    auto v = fut.get();
    std::cout << "MSG " << v.time_usec << ' ' << v.temps[0] << ' ' << std::isnan(v.temps[1]) << ' '
              << std::isnan(v.gain) << ' ' << v.counts[2] << ' ' << v.label << ' ' << int(v.mode) << std::endl;
    client.unsubscribe(sub);

    auto ack = client.command_payload_set_gain(6.5f, 2.0f);
    std::cout << "ACK " << ack.accepted() << ' ' << ack.mav_result << ' ' << ack.result_param2 << std::endl;
    return 0;
}
"""

CMAKE = """cmake_minimum_required(VERSION 3.13)
project(e2e CXX)
set(CMAKE_CXX_STANDARD 17)
find_package(MAVSDK 4.4 REQUIRED)
find_package(nlohmann_json REQUIRED)
add_executable(e2e main.cpp)
target_link_libraries(e2e PRIVATE MAVSDK::mavsdk nlohmann_json::nlohmann_json)
"""


def fake_autopilot(port: int, frame: bytes, stop: threading.Event, seen: dict):
    from pymavlink.dialects.v20 import common as mav
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.1)
    link = mav.MAVLink(None, srcSystem=1, srcComponent=1)
    dest = ("127.0.0.1", port)
    last = 0.0
    while not stop.is_set():
        now = time.time()
        if now - last > 0.2:
            hb = link.heartbeat_encode(mav.MAV_TYPE_QUADROTOR, mav.MAV_AUTOPILOT_PX4, 0, 0, mav.MAV_STATE_ACTIVE)
            sock.sendto(hb.pack(link), dest)
            sock.sendto(frame, dest)
            last = now
        try:
            data, _ = sock.recvfrom(2048)
        except socket.timeout:
            continue
        for msg in link.parse_buffer(data) or []:
            if msg.get_type() == "COMMAND_LONG" and msg.command == 43200:
                seen["params"] = (msg.param1, msg.param2, msg.param3)
                ack = link.command_ack_encode(msg.command, mav.MAV_RESULT_ACCEPTED, 0, 7,
                                              msg.get_srcSystem(), msg.get_srcComponent())
                sock.sendto(ack.pack(link), dest)
    sock.close()


def test_generated_client_with_real_mavsdk(tmp_path):
    d = rich_dialect()
    (tmp_path / "payload_client.hpp").write_text(mavsdk.header(d))
    (tmp_path / "main.cpp").write_text(MAIN)
    (tmp_path / "CMakeLists.txt").write_text(CMAKE)
    b = tmp_path / "build"
    r = subprocess.run(["cmake", "-S", str(tmp_path), "-B", str(b), f"-DCMAKE_PREFIX_PATH={PREFIX}"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run(["cmake", "--build", str(b)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

    m = d.messages[0]
    vals = {"time_usec": 123456789012, "temps": [21.5, math.nan, 30.25, 40.0], "gain": math.nan,
            "counts": [1, 2, 3], "label": "cam-A", "mode": 2}
    frame = encode(m, vals, version=2, sysid=1, compid=1).data

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()

    stop, seen = threading.Event(), {}
    t = threading.Thread(target=fake_autopilot, args=(port, frame, stop, seen), daemon=True)
    env = dict(os.environ, LD_LIBRARY_PATH=f"{PREFIX}/lib:" + os.environ.get("LD_LIBRARY_PATH", ""))
    proc = subprocess.Popen([str(b / "e2e"), f"udpin://127.0.0.1:{port}"], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env)
    time.sleep(0.5)
    t.start()
    try:
        out, err = proc.communicate(timeout=60)
    finally:
        stop.set()
        t.join(5)
    assert proc.returncode == 0, out + err
    lines = {l.split(" ", 1)[0]: l for l in out.splitlines() if l[:3] in ("MSG", "ACK")}
    assert lines["MSG"] == "MSG 123456789012 21.5 1 1 3 cam-A 2"
    assert lines["ACK"] == "ACK 1 0 7"
    assert seen["params"][:2] == (6.5, 2.0) and math.isnan(seen["params"][2])
