"""End to end in PX4 SITL (opt-in).

Set PX4_DIR to a PX4 checkout with the kit for tests/fixtures/mf_test.xml applied and
built (see tests/px4_apply_kit.py):

    mavforge px4 tests/fixtures/mf_test.xml -o /tmp/px4_kit
    python tests/px4_apply_kit.py /tmp/px4_kit $PX4_DIR
    make -C $PX4_DIR px4_sitl_default

The test boots PX4 SITL with its built-in simulator (SIH, no Gazebo) and acts as the
ground station on the onboard link. It sends MF_HEALTH and MF_PAYLOAD_SET, which the
kit's receiver handlers publish to uORB; it asks for both streams with
MAV_CMD_SET_MESSAGE_INTERVAL; and it checks that the kit's streams send every field
back unchanged. Both directions of the kit run inside PX4.
"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from mavforge.codegen import generate

from test_ardupilot import dialect

PX4 = os.environ.get("PX4_DIR")
BUILD = Path(PX4, "build/px4_sitl_default") if PX4 else None
pytestmark = pytest.mark.skipif(
    not BUILD or not (BUILD / "mavlink/mf_test/mf_test.h").exists(),
    reason="set PX4_DIR to a PX4 tree built with the mf_test kit (tests/px4_apply_kit.py)")

HEALTH = dict(cpu_load=73, motor_temp=41.5, vib=[-120, 7, 32000], state=1,
              note=b"loopback-ok", flight_count=1234)
PAYLOAD = dict(target_system=1, target_component=1, token=0xDEADBEEF, value=3.141592653589793, tag=b"mf-tag")


def _free_instance() -> int:
    # instance i: PX4 listens on 14580+i and sends to 14540+i (onboard link)
    for inst in range(3, 30):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.bind(("127.0.0.1", 14540 + inst))
                return inst
            except OSError:
                continue
    raise RuntimeError("no free PX4 SITL instance")


def test_px4_kit_in_sitl(tmp_path, registry):
    d = dialect()
    gen = tmp_path / "gen"
    generate(d, registry, ["Python"], gen)
    sys.path.insert(0, str(gen / "python"))
    os.environ["MAVLINK20"] = "1"
    import mf_test as dm  # noqa: E402

    inst = _free_instance()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 14540 + inst))
    sock.settimeout(0.2)
    peer = []

    class Out:
        def write(self, b):
            if peer:
                sock.sendto(b, peer[0])

    mav = dm.MAVLink(Out(), srcSystem=255, srcComponent=190)
    mav.robust_parsing = True

    work = tmp_path / "rootfs"
    work.mkdir()
    env = dict(os.environ, PX4_SIM_MODEL="sihsim_quadx", HEADLESS="1")
    log = open(tmp_path / "px4.log", "wb")
    proc = subprocess.Popen([str(BUILD / "bin/px4"), "-d", "-i", str(inst), "-w", str(work), str(BUILD / "etc")],
                            cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        got, acks, sysid = {}, [], None
        end = time.time() + 60
        last = 0.0
        while time.time() < end and len(got) < 2:
            if peer and time.time() - last > 0.2:
                last = time.time()
                mav.heartbeat_send(6, 8, 0, 0, 0)
                mav.mf_health_send(**HEALTH)
                mav.mf_payload_set_send(**PAYLOAD)
                if not acks or acks[-1] != 0:
                    for mid in (43100, 43101):
                        mav.command_long_send(sysid, 1, 511, 0, mid, 200000, 0, 0, 0, 0, 0)
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            for m in mav.parse_buffer(data) or []:
                t = m.get_type()
                if t == "HEARTBEAT" and not peer:
                    peer.append(addr)
                    sysid = m.get_srcSystem()
                elif t == "COMMAND_ACK" and m.command == 511:
                    acks.append(m.result)
                elif t in ("MF_HEALTH", "MF_PAYLOAD_SET") and m.get_srcSystem() == sysid:
                    got.setdefault(t, m)

        assert peer, "no HEARTBEAT from PX4 SITL: " + (tmp_path / "px4.log").read_text(errors="replace")[-2000:]
        assert 0 in acks, f"SET_MESSAGE_INTERVAL not accepted: {acks}"
        for name, want in (("MF_HEALTH", HEALTH), ("MF_PAYLOAD_SET", PAYLOAD)):
            assert name in got, f"PX4 never streamed {name} back"
            m = got[name]
            for k, v in want.items():
                g = getattr(m, k)
                if isinstance(v, bytes):
                    g = g.encode() if isinstance(g, str) else g
                assert (list(g) if isinstance(g, list) else g) == v, (name, k, g, v)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        sock.close()
