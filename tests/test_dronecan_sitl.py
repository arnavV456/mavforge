"""`doctor --can` against real ArduPilot firmware in SITL (opt-in).

Set ARDUPILOT_DIR to an ArduPilot tree with ArduCopter SITL and the AP_Periph battery
monitor built:

    ./waf configure --board sitl_periph_battmon && ./waf AP_Periph
    ./waf configure --board sitl && ./waf copter

ArduCopter and AP_Periph share a simulated CAN bus (multicast UDP). The bridge in
slcan_sitl_bridge.py turns it into an SLCAN pseudo-terminal, which doctor reads exactly
as it would read a USB-CAN adapter.
"""

import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from mavforge.dronecan import run_can

AP = os.environ.get("ARDUPILOT_DIR")
COPTER = Path(AP, "build/sitl/bin/arducopter") if AP else None
PERIPH = Path(AP, "build/sitl_periph_battmon/bin/AP_Periph") if AP else None
pytestmark = pytest.mark.skipif(not COPTER or not COPTER.exists() or not PERIPH.exists(),
                                reason="set ARDUPILOT_DIR to a tree with ArduCopter SITL and sitl_periph_battmon built")
HERE = Path(__file__).resolve().parent


def _free_instance() -> int:
    for inst in range(5, 40):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", 5760 + 10 * inst))
                return inst
            except OSError:
                continue
    raise RuntimeError("no free SITL instance")


class Bus:
    """ArduCopter + AP_Periph + the SLCAN bridge, on a multicast port of their own."""

    def __init__(self, tmp: Path, fc_params: str):
        self.procs: list[subprocess.Popen] = []
        env = dict(os.environ, SITL_CAN_MCAST_PORT=str(random.randint(40000, 49000)))
        inst = _free_instance()
        fc, periph = tmp / "fc", tmp / "periph"
        fc.mkdir()
        periph.mkdir()
        (fc / "can.parm").write_text(fc_params)
        self._start([str(COPTER), "-w", "--model", "+", "--speedup", "1", "-I", str(inst), "--defaults",
                     f"{AP}/Tools/autotest/default_params/copter.parm,{fc / 'can.parm'}"], fc, env)
        deadline = time.time() + 30
        while True:  # SITL starts once a client is on its first serial port
            try:
                self.gcs = socket.create_connection(("127.0.0.1", 5760 + 10 * inst), timeout=1)
                break
            except OSError:
                assert time.time() < deadline, "ArduCopter SITL did not start"
                time.sleep(0.5)
        self.gcs.setblocking(False)
        self._start([str(PERIPH), "-I", str(inst + 1), "--defaults",
                     f"{AP}/Tools/autotest/default_params/periph-battmon.parm,"
                     f"{AP}/Tools/autotest/default_params/quad-periph.parm"], periph, env)
        bridge = self._start([sys.executable, str(HERE / "slcan_sitl_bridge.py")], tmp, env)
        self.pty = bridge.stdout.readline().decode().strip()
        assert self.pty.startswith("/dev/")

    def _start(self, cmd, cwd, env):
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.procs.append(p)
        return p

    def drain(self):
        try:
            while self.gcs.recv(65536):
                pass
        except (BlockingIOError, OSError):
            pass

    def close(self):
        self.gcs.close()
        for p in self.procs:
            p.kill()
            p.wait()


@pytest.fixture
def bus(tmp_path, request):
    b = Bus(tmp_path, request.param)
    yield b
    b.close()


def listen(bus, seconds):
    end = time.time() + seconds
    while time.time() < end:
        bus.drain()
        time.sleep(0.5)
    return run_can(bus.pty, bitrates=[1_000_000], seconds=6)


@pytest.mark.parametrize("bus", ["CAN_P1_DRIVER 1\nBATT_MONITOR 8\n"], indirect=True)
def test_battery_monitor_node(bus):
    checks, res = listen(bus, 15)
    ids = {n["id"]: n for n in res["nodes"]}
    assert 10 in ids and 125 in ids, res  # the flight controller and the allocated peripheral
    assert ids[125]["status"]["health"] == 0 and ids[125]["status"]["mode"] == 0
    (bat,) = res["batteries"]
    assert bat["node"] == 125 and bat["voltage"] == pytest.approx(12.6, abs=0.05)
    assert not any(c.status == "fail" for c in checks)


@pytest.mark.parametrize("bus", ["CAN_P1_DRIVER 1\nCAN_D1_PROTOCOL 0\n"], indirect=True)
def test_node_without_an_allocator(bus):
    checks, res = listen(bus, 12)
    assert res["anonymous_allocation_requests"] > 0 and not res["nodes"]
    assert any(c.title == "A node is asking for a node ID and nothing answers" for c in checks)
