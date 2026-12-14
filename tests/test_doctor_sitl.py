"""`mavforge doctor` against ArduCopter SITL (opt-in; set ARDUPILOT_DIR as for test_ardupilot_sitl)."""

import subprocess
import time

import pytest

from mavforge.doctor import run_doctor

from test_ardupilot_sitl import AP, BIN, _free_port_base

pytestmark = pytest.mark.skipif(not BIN or not BIN.exists(), reason="set ARDUPILOT_DIR to a SITL-built ArduPilot tree")


def test_doctor_finds_ardupilot_both_ways(tmp_path):
    inst = _free_port_base()
    proc = subprocess.Popen([str(BIN), "-w", "--model", "+", "--speedup", "1", "-I", str(inst),
                             "--defaults", f"{AP}/Tools/autotest/default_params/copter.parm"],
                            cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        rep = None
        for _ in range(20):
            rep = run_doctor(f"tcp:127.0.0.1:{5760 + 10 * inst}", seconds=3)
            if not any(c["title"].startswith("Cannot open") for c in rep["checks"]):
                break
            time.sleep(0.5)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    assert rep["healthy"], rep["checks"]
    (hb,) = rep["ports"][0]["heartbeats"]
    assert (hb["sysid"], hb["autopilot"], hb["version"]) == (1, 3, 2)  # ArduPilot, MAVLink 2
