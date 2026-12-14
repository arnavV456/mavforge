"""Bridge ArduPilot SITL's simulated CAN bus to an SLCAN pseudo-terminal (tests only).

SITL nodes (ArduPilot, AP_Periph) share a CAN bus over multicast UDP. This prints the path
of a pty that behaves like a USB-CAN adapter in SLCAN mode: every bus frame comes out as
an SLCAN line, and SLCAN commands are acknowledged. Nothing is sent onto the bus.

    python tests/slcan_sitl_bridge.py [instance]
"""

from __future__ import annotations

import os
import select
import socket
import struct
import sys
import tty
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mavforge.dronecan import crc16, slcan_line  # noqa: E402

MCAST_PORT = 57732
MAGIC = 0x2934
FLAG_EFF = 1 << 31


def mcast_socket(instance: int = 0) -> socket.socket:
    group = f"239.65.82.{instance}"
    port = int(os.environ.get("SITL_CAN_MCAST_PORT", MCAST_PORT))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.bind((group, port))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                 struct.pack("4s4s", socket.inet_aton(group), socket.inet_aton("0.0.0.0")))
    return s


def unpack(pkt: bytes) -> tuple[int, bool, bytes] | None:
    """A SITL multicast CAN packet to (29- or 11-bit ID, extended, data)."""
    if len(pkt) < 10:
        return None
    magic, crc, flags, msg_id = struct.unpack("<HHHI", pkt[:10])
    if magic != MAGIC or crc != crc16(pkt[4:]):
        return None
    ext = bool(msg_id & FLAG_EFF)
    return msg_id & (0x1FFFFFFF if ext else 0x7FF), ext, pkt[10:]


def main() -> None:
    instance = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    sock = mcast_socket(instance)
    master, slave = os.openpty()
    tty.setraw(slave)
    print(os.ttyname(slave), flush=True)
    is_open = False
    pending = b""
    while True:
        r, _, _ = select.select([sock, master], [], [])
        if master in r:
            try:
                pending += os.read(master, 1024)
            except OSError:
                return
            while b"\r" in pending:
                cmd, pending = pending.split(b"\r", 1)
                if cmd[:1] in (b"O", b"L"):
                    is_open = True
                elif cmd[:1] == b"C":
                    is_open = False
                os.write(master, b"\r" if cmd[:1] in (b"", b"S", b"O", b"L", b"C") else b"\a")
        if sock in r:
            fr = unpack(sock.recv(128))
            if fr and is_open and len(fr[2]) <= 8:
                os.write(master, slcan_line(fr[0], fr[2], fr[1]))


if __name__ == "__main__":
    main()
