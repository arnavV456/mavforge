"""`mavforge demo`: what `inspect` finds, without hardware.

Builds a short made-up telemetry log in memory and runs the real inspector on it:

* the flight controller (1/1) sends HEARTBEAT and ATTITUDE, with a few frames lost;
* a companion computer (1/191) sends DRONE_HEALTH, but it was built from an older
  definition of the message (one field had another name), so every frame fails the
  checksum of a receiver built from the current one.

The dialect is the packaged example, ``examples/drone_health.xml``.
"""

from __future__ import annotations

import random
import struct
from pathlib import Path

from .codec import encode
from .model import Field, Message
from .xmlio import parse_dialect_string

# Exactly as in common.xml (CRC_EXTRA 50 and 39; checked by the tests).
HEARTBEAT = Message(0, "HEARTBEAT", "", [
    Field("type", "uint8_t"), Field("autopilot", "uint8_t"), Field("base_mode", "uint8_t"),
    Field("custom_mode", "uint32_t"), Field("system_status", "uint8_t"),
    Field("mavlink_version", "uint8_t_mavlink_version"),
])
ATTITUDE = Message(30, "ATTITUDE", "", [
    Field("time_boot_ms", "uint32_t"), Field("roll", "float"), Field("pitch", "float"), Field("yaw", "float"),
    Field("rollspeed", "float"), Field("pitchspeed", "float"), Field("yawspeed", "float"),
])

OLD_NAME, NEW_NAME = "vibe", "vibration"
START_US = 1_767_225_600 * 10**6  # 2026-01-01 00:00 UTC
SECONDS = 20


def example_dialect_text() -> str:
    return (Path(__file__).parent / "data" / "drone_health.xml").read_text(encoding="utf-8")


def build_log(seconds: int = SECONDS, loss: float = 0.02, seed: int = 1) -> bytes:
    """The made-up .tlog: (8-byte big-endian µs timestamp + frame) per frame."""
    current = parse_dialect_string(example_dialect_text())
    health = next(m for m in current.messages if m.name == "DRONE_HEALTH")
    old = Message(health.id, health.name, health.description,
                  [Field(OLD_NAME if f.name == NEW_NAME else f.name, f.type, f.description,
                         extension=f.extension) for f in health.fields])
    rng = random.Random(seed)
    events = []  # (time µs, sender, message, values)
    for i in range(seconds):
        events.append((i * 1_000_000, (1, 1), HEARTBEAT,
                       {"type": 2, "autopilot": 3, "base_mode": 81, "custom_mode": 0, "system_status": 4}))
        events.append((i * 1_000_000 + 7_000, (1, 191), HEARTBEAT,
                       {"type": 18, "autopilot": 8, "base_mode": 0, "custom_mode": 0, "system_status": 4}))
        for k in range(2):
            events.append((i * 1_000_000 + 250_000 + k * 500_000, (1, 191), old, {
                "cpu_load": 30 + rng.randrange(20), "battery_health": 97.5, "motor_temp": 41.0 + rng.random() * 3,
                OLD_NAME: 2.0 + rng.random(), "state": 0, "note": "ok", "flight_count": 112}))
        for k in range(10):
            t = i * 1_000_000 + k * 100_000 + 3_000
            events.append((t, (1, 1), ATTITUDE, {
                "time_boot_ms": 60_000 + t // 1000, "roll": 0.01 * rng.uniform(-1, 1),
                "pitch": 0.01 * rng.uniform(-1, 1), "yaw": 1.57, "rollspeed": 0.0, "pitchspeed": 0.0, "yawspeed": 0.0}))
    events.sort(key=lambda e: e[0])
    seq: dict[tuple[int, int], int] = {}
    out = bytearray()
    for t, (sysid, compid), msg, values in events:
        s = seq.get((sysid, compid), 0)
        seq[(sysid, compid)] = (s + 1) & 0xFF
        if sysid == 1 and compid == 1 and msg is ATTITUDE and rng.random() < loss:
            continue  # lost on the radio link: the sequence number shows the gap
        frame = encode(msg, values, seq=s, sysid=sysid, compid=compid).data
        out += struct.pack(">Q", START_US + t) + frame
    return bytes(out)
