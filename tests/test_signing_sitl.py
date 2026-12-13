"""MAVLink 2 signing against ArduPilot SITL (opt-in; set ARDUPILOT_DIR as for test_ardupilot_sitl).

Boots ArduCopter SITL, checks its telemetry is unsigned, gives it a key with the
SETUP_SIGNING frame MAVForge builds, and checks that from then on every frame it
sends is signed, verifies with the key, and fails with any other key.
"""

import subprocess
import time

import pytest

from mavforge.inspector import Inspector, Link, read_file, run_live
from mavforge.signing import key_from_passphrase, setup_signing_frame

from test_ardupilot import dialect
from test_ardupilot_sitl import BIN, AP, _free_port_base

pytestmark = pytest.mark.skipif(not BIN or not BIN.exists(), reason="set ARDUPILOT_DIR to a SITL-built ArduPilot tree")

KEY = key_from_passphrase("mavforge sitl signing test")


def test_sitl_signs_with_our_key(tmp_path, registry):
    d = dialect()
    work = tmp_path / "sitl"
    work.mkdir()
    inst = _free_port_base()
    proc = subprocess.Popen([str(BIN), "-w", "--model", "+", "--speedup", "1", "-I", str(inst),
                             "--defaults", f"{AP}/Tools/autotest/default_params/copter.parm"],
                            cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tlog = tmp_path / "signed.tlog"
    try:
        link = None
        deadline = time.time() + 30
        while link is None and time.time() < deadline:
            try:
                link = Link(f"tcp:127.0.0.1:{5760 + 10 * inst}")
            except OSError:
                time.sleep(0.5)
        assert link is not None, "could not connect to SITL"
        before = Inspector(d, registry, signing_key=KEY)
        run_live(link, before, duration=4, heartbeat=True)
        # Serial 0 is the link ArduPilot trusts (USB on boards), so it accepts the unsigned setup frame.
        link.write(setup_signing_frame(KEY, 1, 0).data)
        time.sleep(1.0)
        after = Inspector(d, registry, signing_key=KEY)
        with open(tlog, "wb") as rec:
            run_live(link, after, duration=8, heartbeat=True, record=rec)
        link.close()
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()

    b = before.summary()["signing"]
    assert b["unsigned"] > 0 and not b["streams"]
    a = after.summary()["signing"]
    assert a["unsigned"] == 0
    (s,) = a["streams"]
    assert (s["sysid"], s["link_id"]) == (1, 0)
    assert s["frames"] > 5 and s["valid"] == s["frames"]

    # The recording verifies with the key and fails with another.
    for key, ok in ((KEY, True), (key_from_passphrase("not the key"), False)):
        ins = Inspector(d, registry, signing_key=key)
        for fr in read_file(tlog, ins.known_extras)[0]:
            ins.add(fr)
        codes = {f["code"] for f in ins.summary()["findings"]}
        assert ("SIGNATURE_OK" in codes) == ok and ("SIGNATURE_BAD" in codes) == (not ok)
