"""mavforge inspect against ArduPilot SITL (opt-in; set ARDUPILOT_DIR as for test_ardupilot_sitl).

Boots ArduCopter SITL with the generated Lua kit, captures the live TCP link with
the inspector (recording a .tlog), and checks that:

1. the script's MF_HEALTH decodes with the right values;
2. ArduPilot's own messages are reported as missing from the dialect's includes,
   with ardupilotmega.xml named as the file to include;
3. inspected with a stale definition of MF_HEALTH, the frames are reported as
   dropped and the sender's real CRC_EXTRA is recovered;
4. the recorded .tlog gives the same answers as the live link.
"""

import copy
import subprocess
import time

import pytest

from mavforge.crc import crc_extra
from mavforge.inspector import Inspector, Link, read_file, run_live
from mavforge.integrations import ardupilot

from test_ardupilot import dialect
from test_ardupilot_sitl import BIN, AP, _free_port_base

pytestmark = pytest.mark.skipif(not BIN or not BIN.exists(), reason="set ARDUPILOT_DIR to a SITL-built ArduPilot tree")


def test_inspect_live_sitl(tmp_path, registry):
    d = dialect()
    kit = tmp_path / "kit"
    for p, t in ardupilot.kit(d, registry).items():
        (kit / p).parent.mkdir(parents=True, exist_ok=True)
        (kit / p).write_text(t)
    work = tmp_path / "sitl"
    work.mkdir()
    r = subprocess.run(["bash", str(kit / "setup_ardupilot.sh"), AP, str(work / "scripts")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    # stream ArduPilot's own telemetry without a GCS asking for it (MAV1_* = serial 0)
    (work / "extra.parm").write_text("SCR_ENABLE 1\nSCR_HEAP_SIZE 200000\nMAV1_EXTRA1 4\nMAV1_EXTRA3 2\n")
    defaults = f"{AP}/Tools/autotest/default_params/copter.parm,{work / 'extra.parm'}"
    inst = _free_port_base()
    proc = subprocess.Popen([str(BIN), "-w", "--model", "+", "--speedup", "1", "-I", str(inst),
                             "--defaults", defaults], cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tlog = tmp_path / "sitl.tlog"
    try:
        port = 5760 + 10 * inst
        link = None
        deadline = time.time() + 30
        while link is None and time.time() < deadline:
            try:
                link = Link(f"tcp:127.0.0.1:{port}")
            except OSError:
                time.sleep(0.5)
        assert link is not None, "could not connect to SITL"
        ins = Inspector(d, registry)
        health = []
        started = time.time()

        def done():
            # a few MF_HEALTH frames, and at least 5 s of the vehicle's normal traffic
            return len(health) >= 3 and time.time() - started > 5

        with open(tlog, "wb") as rec:
            run_live(link, ins, duration=120, heartbeat=True,
                     on_decoded=lambda dec: dec["name"] == "MF_HEALTH" and health.append(dec),
                     record=rec, stop=done)
        link.close()
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()

    # 1. the script's message decodes
    assert health, "no MF_HEALTH from the SITL script"
    f = health[0]["fields"]
    assert f["cpu_load"] == 10 and f["vib"] == [30, 30, 30] and f["note"] == "note" and f["flight_count"] == 60
    live = ins.summary()
    rows = {r["name"]: r for r in live["messages"]}
    assert rows["MF_HEALTH"]["status"] == "ok" and rows["HEARTBEAT"]["status"] == "ok"

    # 2. ArduPilot-specific messages: dropped by a common.xml-only receiver, include named
    not_inc = [x for x in live["findings"] if x["code"] == "NOT_INCLUDED"]
    assert not_inc and all("ardupilotmega.xml" in x["message"] for x in not_inc), not_inc
    assert not [x for x in live["findings"] if x["code"] in ("CRC_MISMATCH", "UNKNOWN_ID", "CORRUPTED")]
    # SITL prints its boot console on the same TCP port: shown as text, not as damaged frames
    noise = [x for x in live["findings"] if x["code"] == "NOISE"]
    assert noise and "Init ArduCopter" in noise[0]["message"]

    # 4. the recording says the same
    frames, noise, kind = read_file(tlog, {})
    assert kind == "tlog" and noise == 0 and len(frames) == live["frames"]
    again = Inspector(d, registry)
    again.add_all(frames)
    assert [(r["name"], r["frames"], r["status"]) for r in again.summary()["messages"]] == \
           [(r["name"], r["frames"], r["status"]) for r in live["messages"]]

    # 3. a ground station built from a stale definition drops MF_HEALTH: say why
    old = copy.deepcopy(d)
    next(x for x in old.messages[0].fields if x.name == "vib").type = "int16_t[2]"
    stale = Inspector(old, registry)
    stale.add_all(frames)
    rep = stale.summary()
    r = next(x for x in rep["messages"] if x["name"] == "MF_HEALTH")
    assert r["status"] == "crc-mismatch" and r["crc_ok"] == 0
    assert r["sender_crc_extra"] == crc_extra(d.messages[0])
    assert r["your_crc_extra"] == crc_extra(old.messages[0])

    # including ardupilotmega.xml makes ArduPilot's messages decode
    full = copy.deepcopy(d)
    full.includes = ["ardupilotmega.xml"]
    ok = Inspector(full, registry)
    ok.add_all(frames)
    assert not [x for x in ok.summary()["findings"] if x["code"] == "NOT_INCLUDED"]
