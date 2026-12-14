"""DroneCAN over SLCAN (`mavforge doctor --can`): decoding, bus diagnosis, the adapter dialogue."""

import json

import pytest

from mavforge import cli, dronecan
from mavforge.dronecan import (SIGNATURES, BusMonitor, SlcanReader, battery_info, crc16, node_status,
                               parse_slcan, run_can, slcan_line, split_id, transfer_crc)

# Frames made by libcanard (ArduPilot's modules/DroneCAN/libcanard, generated DSDL code) for a
# BatteryInfo and a NodeStatus from node 125; see test values in each test.
LIBCANARD_FRAMES = """T1004447D8B07BA95C4D524087
T1004447D8CAEC60405AF05E27
T1004447D80000013856830207
T1004447D815CD5B074D462D27
T1004447D7504D2031345347
T1801557D8100E000055EFBEDE""".split()


def feed_lines(monitor, lines, t0=0.0, dt=0.1):
    out = []
    for i, line in enumerate(lines):
        tr = monitor.feed(*parse_slcan(line.encode() if isinstance(line, str) else line), t0 + i * dt)
        if tr:
            out.append(tr)
    return out


def frames(type_id, source, payload, tid=0, priority=16, service=False):
    """CAN frames of one DroneCAN message transfer, as libcanard builds them."""
    can_id = priority << 24 | type_id << 8 | source
    if len(payload) <= 7:
        return [slcan_line(can_id, payload + bytes([0xC0 | tid]))]
    data = transfer_crc(SIGNATURES.get(type_id, 0), payload).to_bytes(2, "little") + payload
    out, toggle = [], 0
    for i in range(0, len(data), 7):
        chunk = data[i:i + 7]
        tail = (0x80 if i == 0 else 0) | (0x40 if i + 7 >= len(data) else 0) | (toggle << 5) | tid
        out.append(slcan_line(can_id, chunk + bytes([tail])))
        toggle ^= 1
    return out


LIBCANARD_PAYLOAD = feed_lines(BusMonitor(), LIBCANARD_FRAMES)[0].payload


def status(uptime, health=0, mode=0):
    return (uptime.to_bytes(4, "little") + bytes([health << 6 | mode << 3]) + b"\x00\x00")


def test_decodes_libcanard_batteryinfo_and_nodestatus():
    m = BusMonitor()
    bat, ns = feed_lines(m, LIBCANARD_FRAMES)
    assert bat.name == "power.BatteryInfo" and bat.source == 125 and bat.transfer_id == 7 and bat.crc_ok is True
    b = battery_info(bat.payload)
    assert b["voltage"] == pytest.approx(50.4, abs=0.02) and b["current"] == -12.5
    assert b["temperature_k"] == pytest.approx(298.15, abs=0.2) and b["average_power_10sec"] == 630
    assert (b["remaining_capacity_wh"], b["full_charge_capacity_wh"]) == (200, 444)
    assert (b["status_flags"], b["state_of_health_pct"], b["state_of_charge_pct"], b["state_of_charge_pct_stdev"]) \
        == (257, 97, 45, 3)
    assert (b["battery_id"], b["model_instance_id"], b["model_name"]) == (2, 123456789, "MF-PM 14S")
    assert ns.name == "NodeStatus" and ns.transfer_id == 30
    assert node_status(ns.payload) == {"uptime_s": 3600, "health": 1, "mode": 2, "sub_mode": 5, "vendor_status": 0xBEEF}
    assert m.summary()["batteries"][0]["battery_id"] == 2


def test_our_frames_round_trip_and_match_libcanard():
    lib = BusMonitor()
    (bat, _) = feed_lines(lib, LIBCANARD_FRAMES)
    ours = [x.decode().strip() for x in frames(1092, 125, bat.payload, tid=7)]
    assert ours == LIBCANARD_FRAMES[:5]


def test_crc_and_id_fields():
    assert crc16(b"123456789") == 0x29B1  # CRC-16/CCITT-FALSE check value
    assert split_id(0x1004447D) == {"priority": 16, "source": 125, "service": False, "type_id": 1092}
    anon = split_id(0x1E5A3100)
    assert anon["source"] == 0 and anon["type_id"] == 1
    srv = split_id(0x1E01FF0A | 1 << 7)
    assert srv["service"] and srv["source"] == 10


def test_parse_slcan_rejects_junk():
    assert parse_slcan(b"T1004447D3AABBCC") == (0x1004447D, True, b"\xaa\xbb\xcc")
    assert parse_slcan(b"t1232AABB") == (0x123, False, b"\xaa\xbb")
    for bad in (b"T1004447D9" + b"00" * 9, b"TZZZZZZZZ1AA", b"T1004447D3AA", b"V1010", b"", b"T3FFFFFFF0"):
        assert parse_slcan(bad) is None
    r = SlcanReader()
    assert r.feed(b"\r\aT1004447D1C0\rt12") == [b"T1004447D1C0"] and (r.acks, r.nacks) == (1, 1)
    assert r.feed(b"31C0\r") == [b"t1231C0"]


def test_damaged_transfer_is_counted_not_decoded():
    lines = frames(1092, 125, bytes(range(30)), tid=3)
    broken = bytearray(lines[2])
    broken[12] = ord("0") if broken[12] != ord("0") else ord("1")
    m = BusMonitor()
    assert feed_lines(m, lines[:2] + [bytes(broken)] + lines[3:]) == []
    assert m.asm.crc_errors[1092] == 1
    assert any("failed their checksum" in c.title for c in m.checks("can0", 1_000_000))


def test_toggle_error_and_lost_frame():
    lines = frames(1092, 125, bytes(range(30)), tid=4)
    m = BusMonitor()
    assert feed_lines(m, lines[:1] + lines[2:]) == []  # second frame lost
    assert m.asm.bad_frames >= 1


def checks_of(m):
    return {c.title: c for c in m.checks("can0", 1_000_000)}


def test_healthy_node_and_battery():
    m = BusMonitor()
    lines = []
    for s in range(5):
        lines += frames(341, 125, status(100 + s), tid=s)
        lines += frames(1092, 125, bytes(LIBCANARD_PAYLOAD), tid=s)
    feed_lines(m, lines, dt=0.25)
    c = checks_of(m)
    node = next(v for k, v in c.items() if k.startswith("Node 125"))
    assert node.status == "ok" and "operational" in node.title
    assert c["Battery 2 from node 125"].status == "warn"  # BMS error flag set in the reference values
    assert "BMS error" in c["Battery 2 from node 125"].detail


def test_node_health_and_mode():
    m = BusMonitor()
    feed_lines(m, frames(341, 20, status(5, health=2)) + frames(341, 21, status(5, mode=1)))
    c = checks_of(m)
    assert c["Node 20: health error"].status == "fail"
    assert c["Node 21: OK, initialising"].status == "warn"


def test_restart_and_duplicate_ids():
    m = BusMonitor()
    feed_lines(m, [*frames(341, 30, status(40)), *frames(341, 30, status(41)), *frames(341, 30, status(0)),
                   *frames(341, 30, status(1))])
    assert checks_of(m)["Node 30 restarted while listening"].status == "warn"
    m = BusMonitor()
    seq = []
    for k in range(4):  # two nodes with ID 31, uptimes 500.. and 10..
        seq += frames(341, 31, status(500 + k)) + frames(341, 31, status(10 + k))
    feed_lines(m, seq)
    assert checks_of(m)["Two nodes may share node ID 31"].status == "fail"


def anonymous_request(disc=0x1234):
    # uavcan.protocol.dynamic_node_id.Allocation from an anonymous node: type ID 1 in 2 bits
    can_id = 30 << 24 | (disc & 0x3FFF) << 10 | 1 << 8 | 0
    return slcan_line(can_id, bytes([0x00, 1, 2, 3, 4, 5, 6, 0xC0]))


def test_node_waiting_for_an_id():
    m = BusMonitor()
    feed_lines(m, [anonymous_request(), anonymous_request(0x99)])
    c = checks_of(m)
    assert c["A node is asking for a node ID and nothing answers"].status == "fail"
    feed_lines(m, frames(1, 10, bytes(range(9))))  # the allocator answers
    assert "A node is asking for a node ID and nothing answers" not in checks_of(m)


def test_eleven_bit_frames_are_not_dronecan():
    m = BusMonitor()
    feed_lines(m, [slcan_line(0x123, b"\x01\x02", extended=False)] * 5)
    assert any("11-bit" in t for t in checks_of(m))


# ---------------------------------------------------------------- the adapter dialogue

class FakeAdapter:
    """An SLCAN device: acks commands; sends `traffic` only once opened at `bitrate`."""

    def __init__(self, traffic=(), bitrate="S8", answers=True, raw=b""):
        self.traffic, self.bitrate, self.answers, self.raw = list(traffic), bitrate, answers, raw
        self.sent = bytearray()
        self.rate = None
        self.open = False
        self.out = bytearray(raw)

    def write(self, data):
        self.sent += data
        for cmd in data.split(b"\r")[:-1]:
            if cmd.startswith(b"S"):
                self.rate = cmd.decode()
            self.open = cmd in (b"L", b"O") or (self.open and cmd != b"C")
            if self.answers:
                self.out += b"\r"
        if self.open and self.rate == self.bitrate:
            for line in self.traffic:
                self.out += line

    def read(self):
        data, self.out = bytes(self.out), bytearray()
        return data

    def close(self):
        pass


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.05
        return self.t


def test_run_can_listens_only_and_reports():
    traffic = frames(341, 125, status(77)) + frames(1092, 125, LIBCANARD_PAYLOAD)
    dev = FakeAdapter(traffic)
    checks, res = run_can("/dev/ttyACM0", seconds=1, open_port=lambda url: dev, clock=Clock())
    assert b"L\r" in dev.sent and b"O\r" not in dev.sent  # listen-only: never sends onto the bus
    assert not any(c in dev.sent for c in (b"T", b"t"))
    assert res["bitrate"] == 1_000_000 and res["slcan"] and res["nodes"][0]["id"] == 125
    assert any(c.title.startswith("Node 125: OK") for c in checks)


def test_run_can_finds_the_bitrate():
    dev = FakeAdapter(frames(341, 7, status(3)), bitrate="S6")
    _, res = run_can("slcan:/dev/ttyUSB0", seconds=0.5, open_port=lambda url: dev, clock=Clock())
    assert res["bitrate"] == 500_000 and b"S8\r" in dev.sent and b"S6\r" in dev.sent


def test_run_can_silent_bus_and_not_slcan():
    _, res = run_can("/dev/ttyACM0", seconds=0.3, open_port=lambda url: FakeAdapter(), clock=Clock())
    checks, _ = run_can("/dev/ttyACM0", seconds=0.3, open_port=lambda url: FakeAdapter(answers=False), clock=Clock())
    fail = next(c for c in checks if c.status == "fail")
    assert fail.title == "No CAN frames from /dev/ttyACM0" and "not be an SLCAN adapter" in fail.detail
    assert "Termination" in fail.fix and res["bitrate"] is None


def test_run_can_on_a_mavlink_port():
    hb = bytes.fromhex("FD0900000001010000000000000203510304D8C1") * 4
    checks, _ = run_can("/dev/ttyACM0", seconds=0.3, open_port=lambda url: FakeAdapter(answers=False, raw=hb),
                        clock=Clock())
    c = checks[-1]
    assert c.status == "fail" and "speaks MAVLink" in c.title and "CAN_SLCAN_CPORT" in c.fix


def test_cli_doctor_can(monkeypatch, capsys):
    dev = FakeAdapter(frames(341, 125, status(9)))
    monkeypatch.setattr(dronecan, "default_open", lambda url: dev)
    with pytest.raises(SystemExit) as e:
        cli.main(["doctor", "--can", "/dev/ttyACM0", "--seconds", "0.3", "--json"])
    assert e.value.code == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["healthy"] and rep["can"]["nodes"][0]["status"]["uptime_s"] == 9
    monkeypatch.setattr(dronecan, "default_open", lambda url: FakeAdapter())
    with pytest.raises(SystemExit) as e:
        cli.main(["doctor", "--can", "/dev/ttyACM0", "--seconds", "0.2", "--can-bitrate", "250000"])
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "No CAN frames" in out and "250k" in out and "The CAN bus needs attention" in out
