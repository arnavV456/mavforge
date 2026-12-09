import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import pytest

from mavforge.codec import encode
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


def _pcap(path: Path, frames: list[tuple[bytes, int]]) -> None:
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for i, (payload, port) in enumerate(frames):
            udp = struct.pack("!HHHH", 50000, port, 8 + len(payload), 0) + payload
            ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0,
                             bytes([127, 0, 0, 1]), bytes([127, 0, 0, 1]))
            pkt = b"\x00" * 12 + b"\x08\x00" + ip + udp
            f.write(struct.pack("<IIII", i, 0, len(pkt), len(pkt)) + pkt)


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
