import copy
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import pytest

from mavforge.codec import encode
from mavforge.crc import X25, crc_extra
from mavforge.integrations import wireshark


def test_bindings_text():
    text = wireshark.bindings([14600, "14700-14710"], [])
    assert "udp_dissector_table:add(14600, mavlink_proto)" in text
    assert 'udp_dissector_table:add("14700-14710", mavlink_proto)' in text
    assert "tcp_dissector_table" not in text


@pytest.mark.parametrize("bad", ["0", "70000", "abc", "1-", "14550;os.exit()"])
def test_bad_ports_rejected(bad):
    with pytest.raises(ValueError):
        wireshark.bindings([bad], [])


def test_dissector_rebinds_ports(example, registry):
    lua = wireshark.dissector(example, registry, udp_ports=[14600], tcp_ports=[])
    assert lua.startswith("-- drone_health.lua")
    assert "[43100] = 'DRONE_HEALTH'" in lua
    assert "udp_dissector_table:add(14600, mavlink_proto)" in lua
    assert "add(14550," not in lua and "5760-5763" not in lua


def test_dissector_checks_checksums(example, registry):
    lua = wireshark.dissector(example, registry, udp_ports=[14600], tcp_ports=[])
    assert lua.count("mavforge_check_crc(") == 2  # defined once, called once
    assert "local frame_start = offset" in lua
    assert f"[43100] = {crc_extra(example.messages[0])}," in lua
    assert "\"Unknown message type\")" not in lua  # mavgen's own unknown-ID item is replaced
    assert '[180] = "CAMERA_FEEDBACK in ardupilotmega.xml' in lua


def _pcap(path: Path, frames: list[tuple[bytes, int]]) -> None:
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for i, (payload, port) in enumerate(frames):
            udp = struct.pack("!HHHH", 50000, port, 8 + len(payload), 0) + payload
            ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0,
                             bytes([127, 0, 0, 1]), bytes([127, 0, 0, 1]))
            pkt = b"\x00" * 12 + b"\x08\x00" + ip + udp
            f.write(struct.pack("<IIII", i, 0, len(pkt), len(pkt)) + pkt)


def _tshark(lua: str, frames: list[tuple[bytes, int]]) -> str:
    """tshark's verbose output for ``frames`` (one UDP datagram each) with ``lua`` loaded."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "d.lua").write_text(lua)
        _pcap(tmp / "t.pcap", frames)
        cmd = ["tshark", "-r", str(tmp / "t.pcap"), "-X", f"lua_script:{tmp / 'd.lua'}", "-V", "-O", "mavlink_proto"]
        env = dict(os.environ, HOME=str(tmp))
        if os.geteuid() == 0:  # Wireshark refuses to run Lua plugins as root
            if shutil.which("setpriv") is None:
                pytest.skip("running as root without setpriv")
            os.chmod(tmp, 0o755)
            for p in tmp.iterdir():
                os.chmod(p, 0o644)
            cmd = ["setpriv", "--reuid=nobody", "--regid=nogroup", "--clear-groups"] + cmd
        res = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120)
    assert "Lua: Error" not in res.stdout + res.stderr, res.stderr
    return res.stdout


VALUES = {"cpu_load": 42, "battery_health": 97.5, "motor_temp": 61.25, "vibration": 3.5,
          "state": 1, "note": "props ok", "flight_count": 123}


@pytest.mark.skipif(shutil.which("tshark") is None, reason="tshark not installed")
def test_tshark_flags_checksum_mismatch(example, registry):
    """A sender one field rename behind, a damaged frame and an unknown ID are each flagged."""
    m = example.messages[0]
    good = encode(m, VALUES, version=2, seq=1, sysid=1, compid=191).data
    old = copy.deepcopy(m)
    old.fields[0].name = "cpu_percent"  # the sender's copy of the dialect is one rename behind
    old_vals = dict(VALUES, cpu_percent=VALUES["cpu_load"])
    del old_vals["cpu_load"]
    stale = encode(old, old_vals, version=2, seq=2, sysid=1, compid=191).data
    damaged = bytearray(good)
    damaged[12] ^= 0x01  # one payload bit flipped in transit
    hb = next(x for d in registry.closure(["common.xml"]) for x in d.messages if x.name == "HEARTBEAT")
    v1 = encode(hb, {"type": 6, "autopilot": 8, "system_status": 4}, version=1, seq=4).data
    hdr = bytes([0xFD, 1, 0, 0, 5, 1, 1, 180, 0, 0, 0])  # msgid 180, 1-byte payload
    unknown = hdr + bytes([X25(hdr[1:] + b"\0").crc & 0xFF, 0])
    lua = wireshark.dissector(example, registry, udp_ports=[14600], tcp_ports=[])
    out = _tshark(lua, [(good, 14600), (stale, 14600), (bytes(damaged), 14600), (v1, 14600), (unknown, 14600)])
    frames = out.split("Frame ")[1:]
    assert len(frames) == 5
    ok, bad, broken, ok_v1, unk = frames
    assert "Checksum status: Good (1)" in ok and "Bad checksum" not in ok
    assert "Checksum status: Good (1)" in ok_v1
    assert "Checksum status: Bad (2)" in bad
    assert f"CRC_EXTRA that matches this frame: {crc_extra(old)}" in bad
    assert (f"DRONE_HEALTH: checksum matches CRC_EXTRA {crc_extra(old)}, but drone_health.xml gives "
            f"{crc_extra(m)}") in bad
    assert "Checksum status: Bad (2)" in broken and "frame was damaged in transit" in broken
    assert "Message ID 180 is not in drone_health.xml or its includes" in unk
    assert "CAMERA_FEEDBACK in ardupilotmega.xml" in unk


@pytest.mark.skipif(shutil.which("tshark") is None, reason="tshark not installed")
def test_tshark_decodes_custom_message(example, registry):
    """End to end: the generated dissector decodes our encoder's bytes in real tshark."""
    m = example.messages[0]
    vals = {"cpu_load": 42, "battery_health": 97.5, "motor_temp": 61.25, "vibration": 3.5,
            "state": 1, "note": "props ok", "flight_count": 123}
    frame = encode(m, vals, version=2, seq=7, sysid=1, compid=191).data
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "d.lua").write_text(wireshark.dissector(example, registry, udp_ports=[14600], tcp_ports=[]))
        _pcap(tmp / "t.pcap", [(frame, 14600), (frame, 14550)])
        cmd = ["tshark", "-r", str(tmp / "t.pcap"), "-X", f"lua_script:{tmp / 'd.lua'}", "-V", "-O", "mavlink_proto"]
        env = dict(os.environ, HOME=str(tmp))
        if os.geteuid() == 0:  # Wireshark refuses to run Lua plugins as root
            if shutil.which("setpriv") is None:
                pytest.skip("running as root without setpriv")
            os.chmod(tmp, 0o755)
            for p in tmp.iterdir():
                os.chmod(p, 0o644)
            cmd = ["setpriv", "--reuid=nobody", "--regid=nogroup", "--clear-groups"] + cmd
        out = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120).stdout
    first, _, second = out.partition("Frame 2:")
    assert "Message id: DRONE_HEALTH (43100)" in first
    for line in ("cpu_load (uint8_t) [%]: 42", "motor_temp (float) [degC]: 61.25",
                 "state (HEALTH_STATE): HEALTH_STATE_DEGRADED (1)", "note (char): props ok",
                 "flight_count (uint16_t): 123"):
        assert line in first
    assert "DRONE_HEALTH" not in second  # 14550 was unbound
