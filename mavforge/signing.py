"""MAVLink 2 message signing: keys, signed frames, SETUP_SIGNING, and verification.

A signed MAVLink 2 frame sets bit 0 of the incompatibility flags and carries 13
extra bytes after the checksum:

* ``link_id`` (1 byte): which link of the sender this frame went out on;
* ``timestamp`` (6 bytes, little-endian): units of 10 microseconds since
  1 January 2015 GMT, strictly increasing per (link, system, component);
* ``signature`` (6 bytes): the first 6 bytes of
  SHA-256(secret_key + header + payload + checksum + link_id + timestamp).

The flag is part of the header, so it is covered by the checksum: a frame that is
signed afterwards needs its checksum recomputed. A receiver that requires signing
drops unsigned frames, frames whose signature does not match its key, and frames
whose timestamp does not increase for their stream (a replay).

Keys made from a passphrase use SHA-256 of the passphrase, as MAVProxy's
``signing setup`` does, so the two agree on the key for the same passphrase
(MAVProxy uses only the first word of what is typed, so use one without spaces).
"""

from __future__ import annotations

import hashlib
import os
import struct
import time
from dataclasses import dataclass, field
from typing import Iterable

from .codec import STX_V2
from .crc import X25
from .model import Field, Message

INCOMPAT_SIGNED = 0x01
SIGNATURE_LEN = 13
# 1 January 2015 00:00:00 GMT, the signing epoch.
EPOCH_2015 = 1420070400
SETUP_SIGNING_ID = 256
SETUP_SIGNING_CRC_EXTRA = 71
MAX_TIMESTAMP = (1 << 48) - 1


class SigningError(ValueError):
    pass


def key_from_passphrase(passphrase: str) -> bytes:
    """The 32-byte key for a passphrase (SHA-256, the same as MAVProxy's ``signing setup``)."""
    if not passphrase:
        raise SigningError("the passphrase is empty")
    return hashlib.sha256(passphrase.encode("utf-8")).digest()


def random_key() -> bytes:
    return os.urandom(32)


def parse_key(text: str) -> bytes:
    """A key given as 64 hex digits (spaces and colons allowed)."""
    t = text.strip().replace(" ", "").replace(":", "")
    if t.lower().startswith("0x"):
        t = t[2:]
    try:
        key = bytes.fromhex(t)
    except ValueError:
        raise SigningError("the key must be 64 hexadecimal digits (32 bytes)")
    if len(key) != 32:
        raise SigningError(f"the key must be 32 bytes (64 hex digits); this one is {len(key)} bytes")
    return key


def timestamp_now(now: float | None = None) -> int:
    """The signing timestamp for a Unix time (default: now): 10 µs units since 2015."""
    t = time.time() if now is None else now
    return max(0, int((t - EPOCH_2015) * 100_000))


def timestamp_to_unix(ts: int) -> float:
    return EPOCH_2015 + ts / 100_000


def signature(key: bytes, signed_part: bytes) -> bytes:
    """The 6-byte signature of everything before it (header .. timestamp)."""
    return hashlib.sha256(key + signed_part).digest()[:6]


def sign(frame: bytes, key: bytes, *, link_id: int = 0, timestamp: int | None = None,
         crc_extra: int | None = None) -> bytes:
    """Sign an unsigned MAVLink 2 frame.

    Setting the signed flag changes the header, so the checksum is recomputed;
    that needs the message's CRC_EXTRA. Without it, the CRC_EXTRA is solved from
    the frame's own checksum (there can be more than one candidate; then pass it).
    """
    if len(key) != 32:
        raise SigningError("the key must be 32 bytes")
    if not frame or frame[0] != STX_V2:
        raise SigningError("only MAVLink 2 frames can be signed")
    if len(frame) < 12 or len(frame) != 12 + frame[1]:
        raise SigningError("not a complete, unsigned MAVLink 2 frame")
    if frame[2] & INCOMPAT_SIGNED:
        raise SigningError("the frame is already signed")
    if not 0 <= link_id <= 255:
        raise SigningError("link_id must be 0..255")
    ts = timestamp_now() if timestamp is None else timestamp
    if not 0 <= ts <= MAX_TIMESTAMP:
        raise SigningError("the timestamp must fit in 48 bits")
    body_end = 10 + frame[1]
    if crc_extra is None:
        from .inspector import _frame_at
        raw, _ = _frame_at(frame, 0)
        extras = raw.matching_extras() if raw else []
        if len(extras) != 1:
            raise SigningError("cannot work out the message's CRC_EXTRA from the frame; pass crc_extra")
        crc_extra = extras[0]
    header = bytearray(frame[:10])
    header[2] |= INCOMPAT_SIGNED
    body = bytes(header) + frame[10:body_end]
    crc = X25(body[1:]).accumulate([crc_extra]).crc
    signed_part = body + struct.pack("<H", crc) + bytes([link_id]) + struct.pack("<Q", ts)[:6]
    return signed_part + signature(key, signed_part)


@dataclass
class Signature:
    link_id: int
    timestamp: int
    signature: bytes

    @property
    def unix_time(self) -> float:
        return timestamp_to_unix(self.timestamp)


def split(frame: bytes) -> Signature | None:
    """The signature block of a signed MAVLink 2 frame, or None if it is not signed."""
    if len(frame) < 12 or frame[0] != STX_V2 or not frame[2] & INCOMPAT_SIGNED:
        return None
    if len(frame) != 12 + frame[1] + SIGNATURE_LEN:
        raise SigningError("signed frame has the wrong length")
    tail = frame[-SIGNATURE_LEN:]
    return Signature(tail[0], int.from_bytes(tail[1:7], "little"), bytes(tail[7:]))


def verify(frame: bytes, key: bytes) -> bool:
    """True if a signed frame's signature matches the key (the timestamp is not judged here)."""
    sig = split(frame)
    if sig is None:
        return False
    return signature(key, frame[:-6]) == sig.signature


def setup_signing_message() -> Message:
    """SETUP_SIGNING (ID 256) as common.xml defines it."""
    return Message(SETUP_SIGNING_ID, "SETUP_SIGNING", "Setup a MAVLink2 signing key.", [
        Field("target_system", "uint8_t", "system id of the target"),
        Field("target_component", "uint8_t", "component ID of the target"),
        Field("secret_key", "uint8_t[32]", "signing key"),
        Field("initial_timestamp", "uint64_t", "initial timestamp"),
    ])


def setup_signing_frame(key: bytes, target_system: int, target_component: int = 0, *,
                        timestamp: int | None = None, sysid: int = 255, compid: int = 190,
                        seq: int = 0):
    """An unsigned SETUP_SIGNING frame that gives a vehicle the key.

    It carries the key in clear text: send it only over a link you trust (USB).
    """
    from .codec import encode
    if len(key) != 32:
        raise SigningError("the key must be 32 bytes")
    return encode(setup_signing_message(), {
        "target_system": target_system, "target_component": target_component,
        "secret_key": list(key), "initial_timestamp": timestamp_now() if timestamp is None else timestamp,
    }, sysid=sysid, compid=compid, seq=seq)


# --------------------------------------------------------------------------
# Checking a stream of signed frames, the way a receiver does

@dataclass
class StreamStats:
    """One signing stream: (link_id, sysid, compid)."""
    link_id: int
    sysid: int
    compid: int
    frames: int = 0
    valid: int = 0
    bad_signature: int = 0
    replayed: int = 0  # timestamp not after the previous one on this stream
    first_ts: int | None = None
    last_ts: int | None = None
    msgids: set = field(default_factory=set)


class SigningChecker:
    """Verifies signatures and timestamps per stream, as a receiver with the key would."""

    def __init__(self, key: bytes):
        if len(key) != 32:
            raise SigningError("the key must be 32 bytes")
        self.key = key
        self.streams: dict[tuple[int, int, int], StreamStats] = {}
        self.unsigned = 0
        self.unsigned_ids: dict[int, int] = {}

    def add(self, frame: bytes, sysid: int, compid: int, msgid: int) -> str:
        """Returns "ok", "unsigned", "bad_signature" or "replayed"."""
        sig = split(frame)
        if sig is None:
            self.unsigned += 1
            self.unsigned_ids[msgid] = self.unsigned_ids.get(msgid, 0) + 1
            return "unsigned"
        k = (sig.link_id, sysid, compid)
        st = self.streams.get(k)
        if st is None:
            st = self.streams[k] = StreamStats(*k)
        st.frames += 1
        st.msgids.add(msgid)
        if signature(self.key, frame[:-6]) != sig.signature:
            st.bad_signature += 1
            return "bad_signature"
        if st.last_ts is not None and sig.timestamp <= st.last_ts:
            st.replayed += 1
            return "replayed"
        st.first_ts = sig.timestamp if st.first_ts is None else st.first_ts
        st.last_ts = sig.timestamp
        st.valid += 1
        return "ok"

    def summary(self) -> dict:
        return {
            "unsigned": self.unsigned,
            "unsigned_ids": dict(sorted(self.unsigned_ids.items())),
            "streams": [{
                "link_id": s.link_id, "sysid": s.sysid, "compid": s.compid, "frames": s.frames,
                "valid": s.valid, "bad_signature": s.bad_signature, "replayed": s.replayed,
                "first_time": timestamp_to_unix(s.first_ts) if s.first_ts is not None else None,
                "last_time": timestamp_to_unix(s.last_ts) if s.last_ts is not None else None,
                "msgids": sorted(s.msgids),
            } for s in sorted(self.streams.values(), key=lambda s: (s.sysid, s.compid, s.link_id))],
        }


def check_frames(frames: Iterable[tuple[bytes, int, int, int]], key: bytes) -> dict:
    """Check (frame, sysid, compid, msgid) tuples; see :class:`SigningChecker`."""
    c = SigningChecker(key)
    for fr, s, cid, mid in frames:
        c.add(fr, s, cid, mid)
    return c.summary()
