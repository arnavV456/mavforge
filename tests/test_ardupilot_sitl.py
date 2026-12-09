"""End to end in ArduPilot SITL (opt-in).

Set ARDUPILOT_DIR to an ArduPilot checkout whose ArduCopter SITL build
(build/sitl/bin/arducopter) includes the test dialect, e.g.:

    mavforge ardupilot tests/... ; ./setup_ardupilot.sh $ARDUPILOT_DIR ; ./waf copter

The test installs the generated Lua kit, boots SITL with scripting enabled, and
checks that (1) the script's MF_HEALTH reaches the ground station with the right
values, (2) an MF_PAYLOAD_SET from the ground station reaches the script, and
(3) a custom MAV_CMD is handled by the script and acknowledged.
"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from mavforge.codegen import generate
from mavforge.integrations import ardupilot

from test_ardupilot import dialect

AP = os.environ.get("ARDUPILOT_DIR")
BIN = Path(AP, "build/sitl/bin/arducopter") if AP else None
pytestmark = pytest.mark.skipif(not BIN or not BIN.exists(), reason="set ARDUPILOT_DIR to a SITL-built ArduPilot tree")


def _free_port_base() -> int:
    for inst in range(5, 40):
        port = 5760 + 10 * inst
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return inst
            except OSError:
                continue
    raise RuntimeError("no free SITL instance")


def test_lua_kit_in_sitl(tmp_path, registry):
    d = dialect()
    # 1. kit + install into the SITL working dir with the generated setup script
    kit = tmp_path / "kit"
    for p, t in ardupilot.kit(d, registry).items():
        (kit / p).parent.mkdir(parents=True, exist_ok=True)
        (kit / p).write_text(t)
    work = tmp_path / "sitl"
    work.mkdir()
    r = subprocess.run(["bash", str(kit / "setup_ardupilot.sh"), AP, str(work / "scripts")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr

    # 2. pymavlink module for the dialect (GCS side)
    gen = tmp_path / "gen"
    generate(d, registry, ["Python"], gen)
    sys.path.insert(0, str(gen / "python"))
    os.environ["MAVLINK20"] = "1"
    import mf_test as dialect_mod  # noqa: E402
    from pymavlink import mavutil  # noqa: E402

    (work / "extra.parm").write_text("SCR_ENABLE 1\nSCR_HEAP_SIZE 200000\n")
    defaults = f"{AP}/Tools/autotest/default_params/copter.parm,{work / 'extra.parm'}"
    inst = _free_port_base()
    proc = subprocess.Popen([str(BIN), "-w", "--model", "+", "--speedup", "1", "-I", str(inst),
                             "--defaults", defaults], cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        port = 5760 + 10 * inst
        deadline = time.time() + 30
        conn = None
        while conn is None and time.time() < deadline:
            try:
                conn = mavutil.mavlink_connection(f"tcp:127.0.0.1:{port}", source_system=255, source_component=190)
            except OSError:
                time.sleep(0.5)
        assert conn is not None, "could not connect to SITL"
        conn.mav = dialect_mod.MAVLink(conn, srcSystem=255, srcComponent=190)
        conn.mav.robust_parsing = True
        conn.first_byte = False  # stop mavutil replacing our dialect with its default

        texts, health, acks = [], None, []
        last_hb = 0.0

        def pump(until, timeout):
            end = time.time() + timeout
            nonlocal health, last_hb
            while time.time() < end:
                if time.time() - last_hb > 1:  # be a GCS, so the vehicle treats the link as active
                    conn.mav.heartbeat_send(6, 8, 0, 0, 0)
                    last_hb = time.time()
                m = conn.recv_match(blocking=True, timeout=0.5)
                if m is None:
                    continue
                t = m.get_type()
                if t == "STATUSTEXT":
                    texts.append(m.text)
                elif t == "MF_HEALTH" and health is None:
                    health = m
                elif t == "COMMAND_ACK":
                    acks.append(m)
                if until():
                    return True
            return False

        assert pump(lambda: health is not None, 90), f"no MF_HEALTH; statustext: {texts[-10:]}"
        assert health.cpu_load == 10 and list(health.vib) == [30, 30, 30]
        assert health.note == "note" and health.flight_count == 60

        conn.mav.mf_payload_set_send(1, 1, 7, 2.5, b"hi")
        assert pump(lambda: any(t.startswith("MF_PAYLOAD_SET from 255") for t in texts), 20), texts[-10:]
        line = next(t for t in texts if t.startswith("MF_PAYLOAD_SET from 255"))
        assert "token=7" in line and "value=2.5" in line and "tag=hi" in line

        conn.mav.command_long_send(1, 1, 43150, 0, 6.5, 2, 0, 0, 0, 0, 0)
        assert pump(lambda: any(a.command == 43150 for a in acks), 20), (acks, texts[-10:])
        ack = next(a for a in acks if a.command == 43150)
        assert ack.result == 0  # MAV_RESULT_ACCEPTED, from the script
        # the script's STATUSTEXT is queued, so it can arrive after the ack
        assert pump(lambda: any("MAV_CMD_MF_SET_GAIN param1=6.5" in t for t in texts), 10), texts[-10:]
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
