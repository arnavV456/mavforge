"""Inspect a MAVLink link or log with a dialect, and explain why messages are dropped.

A receiver drops a frame without saying why: the checksum did not match, the
message ID was unknown, the frame was signed or used flags it did not support.
The inspector reads the raw bytes (a telemetry log or a live link), decodes what
your dialect can decode, and for everything else works out the reason:

* **Checksum fails** for a message your dialect defines: it tries all 256
  CRC_EXTRA seeds. If one makes the checksum valid, the frame is intact and the
  sender built it from a *different definition* of the message. The inspector
  reports the sender's CRC_EXTRA next to yours, names the upstream definition
  it matches (if any), and searches the dialect file's git history for the
  version the sender was built from.
* **Unknown message ID**: it names the message from the upstream MAVLink
  dialects, so you know which include is missing.
* **Signed frames**: with the signing key it verifies each signature and
  timestamp the way a receiver does (bad signatures, replays, unsigned frames).
* Unknown incompatibility flags, MAVLink 1 frames whose
  length does not match, payloads longer than your definition, sequence gaps
  (lost frames) and line noise.
"""

from __future__ import annotations

import socket
import struct
import subprocess
import textwrap
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .codec import STX_V1, STX_V2, _unpack_payload, _unpacker
from .crc import X25, crc_extra
from .model import Dialect, Message
from .registry import Registry
from .wire import payload_length
from .xmlio import DialectParseError, parse_dialect_string

SIGNATURE_LEN = 13
INCOMPAT_SIGNED = 0x01
MAV_TYPE_GCS = 6  # HEARTBEAT.type of a ground station
# Timestamps in a tlog are microseconds since 1970; anything outside these years is not a timestamp.
_TS_MIN = 946684800 * 10**6  # 2000-01-01
_TS_MAX = 4102444800 * 10**6  # 2100-01-01


class InspectError(Exception):
    pass


# The last step of the X.25 checksum (feeding CRC_EXTRA) can be inverted: for a
# given state and received checksum there are at most a few seeds that fit.
_STEP = [((t << 8) ^ (t << 3) ^ (t >> 4)) & 0xFFFF for t in range(256)]
_STEP_INV: dict[int, list[int]] = {}
for _t, _v in enumerate(_STEP):
    _STEP_INV.setdefault(_v, []).append(_t)


# Table-driven form of the same checksum, for speed on long logs.
_TABLE = [_STEP[(x ^ (x << 4)) & 0xFF] for x in range(256)]


def _x25(data) -> int:
    crc = 0xFFFF
    tab = _TABLE
    for b in data:
        crc = (crc >> 8) ^ tab[(crc ^ b) & 0xFF]
    return crc


def _crc_step(crc: int, b: int) -> int:
    t = (b ^ crc) & 0xFF
    t = (t ^ (t << 4)) & 0xFF
    return (crc >> 8) ^ _STEP[t]


# --------------------------------------------------------------------------
# Frames

@dataclass
class RawFrame:
    version: int
    length: int
    incompat: int
    compat: int
    seq: int
    sysid: int
    compid: int
    msgid: int
    payload: bytes
    received_crc: int
    data: bytes  # the whole frame, signature included
    crc_state: int  # X.25 over header[1:] + payload, before CRC_EXTRA
    t: float | None = None  # seconds (log timestamp or receive time)

    @property
    def signed(self) -> bool:
        return self.version == 2 and bool(self.incompat & INCOMPAT_SIGNED)

    def crc_with(self, extra: int) -> int:
        return _crc_step(self.crc_state, extra)

    def trimmed_after_crc(self, extras: Iterable[int], full_len: int) -> tuple[int, int] | None:
        """(CRC_EXTRA, zero bytes) when the checksum fits the payload with trailing zeros put back.

        MAVLink 2 senders drop trailing zero bytes from the payload before computing the
        checksum. A frame whose checksum was computed over the full payload and that was
        trimmed afterwards (by whatever re-serialised it) fails the checksum as it stands,
        but its data is intact.
        """
        if self.version != 2 or self.signed or self.length >= full_len:
            return None
        rest = self.data[2:10] + self.payload
        extras = tuple(extras)
        for k in range(1, full_len - self.length + 1):
            state = _x25(bytes([self.length + k]) + rest + bytes(k))
            for cx in extras:
                if _crc_step(state, cx) == self.received_crc:
                    return cx, k
        return None

    def matching_extras(self) -> list[int]:
        """Every CRC_EXTRA that makes this frame's checksum valid (solved, not searched)."""
        want = self.received_crc ^ (self.crc_state >> 8)
        lo = self.crc_state & 0xFF
        return sorted(((t ^ (t << 4)) & 0xFF) ^ lo for t in _STEP_INV.get(want, ()))


def _frame_at(buf: bytes | bytearray, i: int) -> tuple[RawFrame | None, int]:
    """Parse the frame starting at ``buf[i]`` (a start byte).

    Returns (frame, end). frame is None when the buffer ends first (end is then
    the length needed).
    """
    stx = buf[i]
    if stx == STX_V2:
        if len(buf) - i < 10:
            return None, i + 12
        plen, incompat, compat, seq, sysid, compid = buf[i + 1: i + 7]
        msgid = buf[i + 7] | (buf[i + 8] << 8) | (buf[i + 9] << 16)
        hl = 10
        sig = SIGNATURE_LEN if incompat & INCOMPAT_SIGNED else 0
        version = 2
    else:
        if len(buf) - i < 6:
            return None, i + 8
        plen, seq, sysid, compid, msgid = buf[i + 1: i + 6]
        incompat = compat = 0
        hl, sig, version = 6, 0, 1
    end = i + hl + plen + 2 + sig
    if len(buf) < end:
        return None, end
    payload = bytes(buf[i + hl: i + hl + plen])
    received = buf[i + hl + plen] | (buf[i + hl + plen + 1] << 8)
    state = _x25(buf[i + 1: i + hl + plen])
    return RawFrame(version, plen, incompat, compat, seq, sysid, compid, msgid, payload,
                    received, bytes(buf[i:end]), state), end


class FrameReader:
    """Splits a byte stream into frames, resynchronising after noise.

    A candidate frame is accepted when its checksum is valid for a known
    CRC_EXTRA, or for *any* CRC_EXTRA (an intact frame from a definition we do
    not have), or when the next byte starts another frame. Otherwise its start
    byte is counted as noise and the search moves on by one byte.
    """

    def __init__(self, known_extras: dict[int, int]):
        self.known = known_extras
        self.buf = bytearray()
        self.noise = 0
        self.noise_sample = bytearray()  # the first noise bytes, to show what they are

    def _skip(self, chunk) -> None:
        self.noise += len(chunk)
        if len(self.noise_sample) < 512:
            self.noise_sample += bytes(chunk[: 512 - len(self.noise_sample)])

    def _valid(self, fr: RawFrame) -> bool:
        cx = self.known.get(fr.msgid)
        return cx is not None and fr.crc_with(cx) == fr.received_crc

    def _plausible(self, fr: RawFrame) -> bool:
        return self._valid(fr) or bool(fr.matching_extras())

    def _hides_valid_frame(self, buf, start: int, end: int, final: bool) -> bool | None:
        """Does a valid frame start inside buf[start:end]? None: can't tell until more bytes arrive."""
        undecided = False
        for j in range(start, min(end, len(buf))):
            if buf[j] in (STX_V1, STX_V2):
                inner, _ = _frame_at(buf, j)
                if inner is None:
                    undecided = undecided or not final
                elif self._valid(inner):
                    return True
        return None if undecided else False

    def feed(self, data: bytes, final: bool = False) -> Iterator[RawFrame]:
        self.buf += data
        buf = self.buf
        i = 0
        while i < len(buf):
            if buf[i] not in (STX_V1, STX_V2):
                j = i + 1
                while j < len(buf) and buf[j] not in (STX_V1, STX_V2):
                    j += 1
                self._skip(buf[i:j])
                i = j
                continue
            fr, end = _frame_at(buf, i)
            if fr is None:
                if final:  # a start byte whose frame never completes
                    self._skip(buf[i:i + 1])
                    i += 1
                    continue
                break
            if self._valid(fr):
                yield fr
                i = end
                continue
            hides = self._hides_valid_frame(buf, i + 1, end, final)
            if hides is None:
                break  # wait: a frame that starts inside this one is not complete yet
            if hides:
                self._skip(buf[i:i + 1])  # a stray start byte in front of a real frame
                i += 1
                continue
            if fr.matching_extras():
                yield fr  # intact, from a definition we do not have
                i = end
                continue
            # Damaged, or not a frame at all: decide by what follows.
            if end < len(buf):
                if buf[end] in (STX_V1, STX_V2):
                    yield fr
                    i = end
                else:
                    self._skip(buf[i:i + 1])
                    i += 1
                continue
            if final:  # the buffer ends exactly here, and nothing more is coming
                yield fr
                i = end
                continue
            break  # wait for one more byte to decide
        del buf[:i]

    def flush(self) -> Iterator[RawFrame]:
        yield from self.feed(b"", final=True)


# --------------------------------------------------------------------------
# Sources

def detect_file_kind(head: bytes) -> str:
    if head[:2] == b"\xa3\x95":
        raise InspectError(
            "this is an ArduPilot DataFlash log (.bin), not a MAVLink stream; "
            "use the telemetry log (.tlog) your ground station recorded")
    if len(head) > 8 and head[8] in (STX_V1, STX_V2):
        ts = struct.unpack(">Q", head[:8])[0]
        if _TS_MIN <= ts <= _TS_MAX:
            return "tlog"
    return "raw"


def read_tlog(data: bytes, known: dict[int, int]) -> tuple[list[RawFrame], int]:
    """Frames of a .tlog: each is preceded by an 8-byte big-endian µs timestamp."""
    noise = [0]
    frames = list(_iter_tlog(data, known, noise))
    return frames, noise[0]


def _iter_tlog(data: bytes, known: dict[int, int], noise: list[int]) -> Iterator[RawFrame]:
    """read_tlog one frame at a time (a long log never sits in memory as frames);
    the count of bytes that were not frames is left in noise[0] at the end."""
    reader = FrameReader(known)
    i, n, bad = 0, len(data), 0
    # (a tlog holds only frames; noise here means a damaged file)
    while i + 8 < n:
        ts = struct.unpack_from(">Q", data, i)[0]
        if data[i + 8] in (STX_V1, STX_V2) and _TS_MIN <= ts <= _TS_MAX:
            fr, end = _frame_at(data, i + 8)
            if fr is not None and (reader._plausible(fr) or end == n or end + 8 < n and data[end + 8] in (STX_V1, STX_V2)):
                fr.t = ts / 1e6
                yield fr
                i = end
                continue
        bad += 1
        i += 1
    noise[0] = bad + (n - i if i < n else 0)


def _read(path: str | Path, known: dict[int, int]) -> tuple[list[RawFrame], int, bytes, str]:
    p = Path(path)
    return _parse(p.read_bytes(), known, str(p))


def _parse(data: bytes, known: dict[int, int], label: str) -> tuple[list[RawFrame], int, bytes, str]:
    if not data:
        raise InspectError(f"{label} is empty")
    kind = detect_file_kind(data[:16])
    if kind == "tlog":
        frames, noise = read_tlog(data, known)
        return frames, noise, b"", kind
    reader = FrameReader(known)
    frames = list(reader.feed(data, final=True))
    return frames, reader.noise, bytes(reader.noise_sample), kind


def read_file(path: str | Path, known: dict[int, int]) -> tuple[list[RawFrame], int, str]:
    """Frames in a .tlog or a raw capture: (frames, noise bytes, "tlog" | "raw")."""
    frames, noise, _, kind = _read(path, known)
    return frames, noise, kind


def inspect_file(inspector: "Inspector", path: str | Path,
                 on_decoded: Callable[[dict], None] | None = None) -> str:
    """Feed a whole file to ``inspector``; returns its kind."""
    p = Path(path)
    return inspect_bytes(inspector, p.read_bytes(), str(p), on_decoded)


def inspect_bytes(inspector: "Inspector", data: bytes, label: str = "the log",
                  on_decoded: Callable[[dict], None] | None = None) -> str:
    """Feed a .tlog or raw capture held in memory (the studio's upload); returns its kind.

    Frames go to the inspector as they are parsed, so memory stays near the file's size."""
    if not data:
        raise InspectError(f"{label} is empty")
    kind = detect_file_kind(data[:16])
    if kind == "tlog":
        noise = [0]
        _feed(inspector, _iter_tlog(data, inspector.known_extras, noise), on_decoded)
        inspector.noise += noise[0]
        inspector.noise_sample = b""
    else:
        reader = FrameReader(inspector.known_extras)
        _feed(inspector, reader.feed(data, final=True), on_decoded)
        inspector.noise += reader.noise
        inspector.noise_sample = bytes(reader.noise_sample)
    return kind


def _feed(inspector: "Inspector", frames: Iterable[RawFrame],
          on_decoded: Callable[[dict], None] | None) -> None:
    for fr in frames:
        dec = inspector.add(fr)
        if dec and on_decoded:
            on_decoded(dec)


def heartbeat_frame(seq: int = 0, sysid: int = 255, compid: int = 190) -> bytes:
    """A GCS HEARTBEAT (MAVLink 2), for links that only talk to a ground station."""
    payload = struct.pack("<IBBBBB", 0, 6, 8, 0, 0, 3)  # MAV_TYPE_GCS, MAV_AUTOPILOT_INVALID
    while len(payload) > 1 and payload[-1] == 0:
        payload = payload[:-1]
    header = bytes([STX_V2, len(payload), 0, 0, seq & 0xFF, sysid, compid, 0, 0, 0])
    crc = X25(header[1:] + payload).accumulate([50]).crc
    return header + payload + struct.pack("<H", crc)


class Link:
    """A live connection, in mavutil's notation:

    ``udpin:0.0.0.0:14550`` (listen; ``udp:`` is the same), ``udpout:HOST:PORT``,
    ``tcp:HOST:PORT`` (connect), ``tcpin:HOST:PORT`` (listen for one client),
    ``serial:/dev/ttyUSB0:57600``, or a bare device path (``/dev/ttyACM0``, ``COM3``).
    """

    def __init__(self, url: str, timeout: float = 10.0):
        self.url = url
        self.peer: tuple | None = None
        self.sock: socket.socket | None = None
        self.serial = None
        kind, _, rest = url.partition(":")
        if url.startswith("/dev/") or url.upper().startswith("COM") and url[3:].isdigit():
            kind, rest = "serial", url
        if kind in ("udp", "udpin", "udpout"):
            host, port = _host_port(rest, url)
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            if kind == "udpout":
                self.peer = (host, port)
            else:
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self.sock.bind((host, port))
            self.sock.settimeout(0.2)
            self.kind = "udp"
        elif kind in ("tcp", "tcpin"):
            host, port = _host_port(rest, url)
            if kind == "tcp":
                self.sock = socket.create_connection((host, port), timeout=timeout)
            else:
                srv = socket.socket()
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv.bind((host, port))
                srv.listen(1)
                srv.settimeout(timeout)
                try:
                    self.sock, _ = srv.accept()
                except socket.timeout:
                    raise InspectError(f"nobody connected to {host}:{port} within {timeout:.0f} s")
                finally:
                    srv.close()
            self.sock.settimeout(0.2)
            self.kind = "tcp"
        elif kind == "serial":
            dev, _, baud = rest.rpartition(":")
            if not dev or not baud.isdigit():
                dev, baud = rest, "57600"
            try:
                import serial  # pyserial
            except ImportError:
                raise InspectError("reading a serial port needs pyserial: pip install pyserial")
            try:
                self.serial = serial.Serial(dev, int(baud), timeout=0.2)
            except (serial.SerialException, OSError) as e:
                why = "it does not exist" if isinstance(e.__context__ or e, FileNotFoundError) or "No such file" in str(e) \
                    else str(e)
                raise InspectError(f"cannot open {dev}: {why}. `mavforge doctor` lists the serial ports and "
                                   "checks permissions and what else holds the port")
            self.kind = "serial"
        else:
            raise InspectError(f"don't know how to open {url!r} (use udpin:, udpout:, tcp:, tcpin: or serial:)")

    def read(self) -> bytes | None:
        """Bytes received (b"" if none yet); None once the other end has closed a TCP link."""
        try:
            if self.serial is not None:
                return self.serial.read(4096)
            if self.kind == "udp":
                data, addr = self.sock.recvfrom(65535)
                if self.peer is None or self.url.startswith(("udp:", "udpin:")):
                    self.peer = addr
                return data
            data = self.sock.recv(65535)
            return data if data else None
        except (socket.timeout, BlockingIOError):
            return b""

    def write(self, data: bytes) -> None:
        try:
            if self.serial is not None:
                self.serial.write(data)
            elif self.kind == "udp":
                if self.peer:
                    self.sock.sendto(data, self.peer)
            else:
                self.sock.sendall(data)
        except OSError:
            pass

    def close(self) -> None:
        if self.serial is not None:
            self.serial.close()
        if self.sock is not None:
            self.sock.close()


def _host_port(rest: str, url: str) -> tuple[str, int]:
    host, _, port = rest.rpartition(":")
    if not port.isdigit():
        raise InspectError(f"{url!r}: expected HOST:PORT")
    return host or "0.0.0.0", int(port)


# --------------------------------------------------------------------------
# Analysis

@dataclass
class MessageStats:
    msgid: int
    name: str | None = None
    source: str | None = None  # "dialect", "include:<file>", "upstream:<file>" or None
    frames: int = 0
    crc_ok: int = 0
    crc_bad: int = 0
    corrupted: int = 0  # bad checksum for every CRC_EXTRA: damaged in transit
    trimmed: int = 0  # checksum computed before the payload's trailing zeros were removed
    trimmed_bytes: Counter = field(default_factory=Counter)  # zero bytes removed -> frames
    v1: int = 0
    v2: int = 0
    signed: int = 0
    max_len: int = 0
    lengths: Counter = field(default_factory=Counter)
    sender_extras: Counter = field(default_factory=Counter)
    upstream_match: Counter = field(default_factory=Counter)  # upstream file -> frames it validates
    first_t: float | None = None
    last_t: float | None = None
    bad_flags: int = 0
    last_fields: dict | None = None
    senders: set = field(default_factory=set)


@dataclass
class Finding:
    severity: str  # "drop" (a receiver using your dialect drops these) | "warn" | "info"
    code: str
    msgid: int | None
    message: str
    msgids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"severity": self.severity, "code": self.code, "msgid": self.msgid,
                "msgids": self.msgids or ([self.msgid] if self.msgid is not None else []),
                "message": self.message}


class Inspector:
    def __init__(self, dialect: Dialect, registry: Registry | None = None,
                 dialect_path: str | Path | None = None, signing_key: bytes | None = None):
        from .signing import SigningChecker
        self.signing = SigningChecker(signing_key) if signing_key is not None else None
        self.dialect = dialect
        self.registry = registry if registry is not None and registry.available else None
        self.dialect_path = Path(dialect_path) if dialect_path else None
        self.own: dict[int, Message] = {m.id: m for m in dialect.messages}
        self.messages: dict[int, tuple[Message, str]] = {}
        self.include_names: list[str] = []
        if self.registry is not None:
            try:
                for inc in self.registry.closure(dialect.includes):
                    self.include_names.append(inc.name + ".xml")
                    for m in inc.messages:
                        self.messages.setdefault(m.id, (m, "include:" + inc.name + ".xml"))
            except FileNotFoundError:
                pass
        for m in dialect.messages:
            self.messages[m.id] = (m, "dialect")
        self.extras = {mid: crc_extra(m) for mid, (m, _) in self.messages.items()}
        self.upstream: dict[int, list[tuple[str, Message, int]]] = {}
        if self.registry is not None:
            for mid, entries in self.registry.messages_by_id().items():
                self.upstream[mid] = [(dn + ".xml", m, crc_extra(m)) for dn, m in entries]
        self.known_extras = dict(self.extras)
        for mid, entries in self.upstream.items():
            self.known_extras.setdefault(mid, entries[0][2])
        self.stats: dict[int, MessageStats] = {}
        self.noise = 0
        self.noise_sample = b""
        self.total = 0
        self.seq: dict[tuple[int, int], int] = {}
        self.lost: Counter = Counter()
        self.backward: Counter = Counter()  # sequence steps backwards, per sender
        self.ground_stations: set = set()  # senders whose HEARTBEAT says MAV_TYPE_GCS
        self.received: Counter = Counter()
        self.first_t: float | None = None
        self.last_t: float | None = None
        self._history: dict[int, tuple[str, str, int] | None] = {}
        self.closed = False  # a live link was closed by the other end

    # ---- per frame
    def add(self, fr: RawFrame) -> dict | None:
        """Account for one frame. Returns the decoded message (dict) when it decodes."""
        self.total += 1
        if fr.t is not None:
            self.first_t = fr.t if self.first_t is None else min(self.first_t, fr.t)
            self.last_t = fr.t if self.last_t is None else max(self.last_t, fr.t)
        st = self.stats.get(fr.msgid)
        if st is None:
            st = self.stats[fr.msgid] = MessageStats(fr.msgid)
            known = self.messages.get(fr.msgid)
            if known:
                st.name, st.source = known[0].name, known[1]
            elif fr.msgid in self.upstream:
                dn, m, _ = self.upstream[fr.msgid][0]
                st.name, st.source = m.name, "upstream:" + dn
        st.frames += 1
        st.senders.add((fr.sysid, fr.compid))
        if fr.t is not None:
            st.first_t = fr.t if st.first_t is None else st.first_t
            st.last_t = fr.t
        if fr.version == 1:
            st.v1 += 1
        else:
            st.v2 += 1
        if fr.signed:
            st.signed += 1
        if self.signing is not None and fr.version == 2:
            self.signing.add(fr.data, fr.sysid, fr.compid, fr.msgid)
        if fr.incompat & ~INCOMPAT_SIGNED:
            st.bad_flags += 1
        st.lengths[fr.length] += 1
        st.max_len = max(st.max_len, fr.length)

        # Sequence numbers are per sender, across all its messages.
        key = (fr.sysid, fr.compid)
        if fr.msgid == 0 and len(fr.payload) > 4 and fr.payload[4] == MAV_TYPE_GCS:
            self.ground_stations.add(key)
        if key in self.seq:
            gap = (fr.seq - self.seq[key] - 1) & 0xFF
            if gap < 128:  # a larger "gap" is a reordering or a restart, not loss
                self.lost[key] += gap
            else:
                self.backward[key] += 1
        self.seq[key] = fr.seq
        self.received[key] += 1

        cx = self.extras.get(fr.msgid)
        if cx is None:
            matched = [dn for dn, _, c in self.upstream.get(fr.msgid, ()) if fr.crc_with(c) == fr.received_crc]
            if matched:
                st.crc_ok += 1
                st.upstream_match.update(matched)
            elif self._trimmed(fr, st, [(dn, m, c) for dn, m, c in self.upstream.get(fr.msgid, ())]):
                pass
            else:
                ex = fr.matching_extras()
                if ex:
                    st.sender_extras.update(ex)
                    st.crc_bad += 1
                else:
                    st.corrupted += 1
            return None
        if fr.crc_with(cx) == fr.received_crc:
            st.crc_ok += 1
            msg = self.messages[fr.msgid][0]
            if fr.version == 1 and fr.length != payload_length(msg, include_extensions=False):
                return None
            vals = _unpack_payload(msg, fr.payload[: _unpacker(msg)[0]])
            st.last_fields = vals
            return {"name": msg.name, "msgid": fr.msgid, "sysid": fr.sysid, "compid": fr.compid,
                    "t": fr.t, "fields": vals}
        msg = self.messages[fr.msgid][0]
        if self._trimmed(fr, st, [("", msg, cx)]):
            vals = _unpack_payload(msg, fr.payload[: _unpacker(msg)[0]])
            return {"name": msg.name, "msgid": fr.msgid, "sysid": fr.sysid, "compid": fr.compid,
                    "t": fr.t, "fields": vals}
        ex = fr.matching_extras()
        if ex:
            st.crc_bad += 1
            st.sender_extras.update(ex)
        else:
            st.corrupted += 1
        return None

    def _trimmed(self, fr: RawFrame, st: MessageStats, defs: list[tuple[str, Message, int]]) -> bool:
        """Count a frame that was zero-trimmed after its checksum was computed."""
        for dn, m, cx in defs:
            hit = fr.trimmed_after_crc([cx], payload_length(m))
            if hit:
                st.trimmed += 1
                st.trimmed_bytes[hit[1]] += 1
                if dn:
                    st.upstream_match[dn] += 1
                return True
        return False

    def add_all(self, frames: Iterable[RawFrame]) -> None:
        for fr in frames:
            self.add(fr)

    # ---- conclusions
    def duration(self) -> float | None:
        if self.first_t is None or self.last_t is None:
            return None
        return self.last_t - self.first_t

    def rate(self, st: MessageStats) -> float | None:
        d = self.duration()
        if not d or d <= 0:
            return None
        return st.frames / d

    @staticmethod
    def sender_extra(st: MessageStats) -> int | None:
        """The CRC_EXTRA that validates every intact frame of this message, if there is one."""
        if not st.sender_extras or not st.crc_bad:
            return None
        x, n = st.sender_extras.most_common(1)[0]
        return x if n == st.crc_bad else None

    def history_match(self, msgid: int, sender_cx: int) -> tuple[str, str, int] | None:
        """(commit, subject, commits ago) of the newest version of the dialect file whose
        definition of ``msgid`` has the sender's CRC_EXTRA."""
        if msgid in self._history:
            return self._history[msgid]
        self._history[msgid] = None
        p = self.dialect_path
        if p is None or not p.exists():
            return None
        cwd = p.resolve().parent

        def git(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)

        try:
            top = git("rev-parse", "--show-toplevel")
        except OSError:
            return None
        if top.returncode != 0:
            return None
        rel = p.resolve().relative_to(Path(top.stdout.strip()).resolve()).as_posix()
        log = git("log", "--follow", "--format=%H%x09%s", "-n", "200", "--", rel)
        for n, line in enumerate(log.stdout.splitlines()):
            sha, _, subject = line.partition("\t")
            show = git("show", f"{sha}:{rel}")
            if show.returncode != 0:
                # --follow: the file may have had another name in this commit
                continue
            try:
                old = parse_dialect_string(show.stdout)
            except DialectParseError:
                continue
            m = next((m for m in old.messages if m.id == msgid), None)
            if m is not None and crc_extra(m) == sender_cx:
                self._history[msgid] = (sha, subject, n)
                return self._history[msgid]
        return None

    def findings(self) -> list[Finding]:
        out: list[Finding] = []
        missing: dict[str, list[MessageStats]] = defaultdict(list)  # include file -> messages it would fix
        for mid in sorted(self.stats):
            st = self.stats[mid]
            label = f"{st.name} ({mid})" if st.name else f"Message ID {mid}"
            known = self.messages.get(mid)
            if known:
                msg, src = known
                yours = self.extras[mid]
                if st.crc_bad:
                    sx = self.sender_extra(st)
                    text = (f"{label}: {st.crc_bad} of {st.frames} frames fail the checksum, so a receiver "
                            f"using your definition drops them. ")
                    if sx is not None:
                        text += (f"The frames are intact: the sender's CRC_EXTRA is {sx}, yours is {yours}. "
                                 f"The sender was built from a different definition of {msg.name} "
                                 "(field types, names, order or array lengths differ).")
                        ups = [dn for dn, m, c in self.upstream.get(mid, []) if c == sx]
                        if ups:
                            text += f" The sender's matches the upstream definition in {', '.join(ups)}."
                        if src == "dialect":
                            h = self.history_match(mid, sx)
                            if h:
                                sha, subj, ago = h
                                if ago == 0:
                                    text += (f' It matches your last commit, {sha[:9]} ("{subj}"): your copy of the '
                                             "dialect has uncommitted changes the sender was not built with.")
                                else:
                                    text += (f' It matches your dialect at commit {sha[:9]} ("{subj}"), '
                                             f"{ago} commit{'s' if ago != 1 else ''} ago.")
                        text += " Rebuild both sides from the same dialect."
                    else:
                        tops = ", ".join(str(x) for x, _ in st.sender_extras.most_common(3))
                        text += (f"No single CRC_EXTRA explains every frame (candidates: {tops}); "
                                 "the sender may be using more than one definition.")
                    out.append(Finding("drop", "CRC_MISMATCH", mid, text))
                if st.v1 and mid > 255:
                    out.append(Finding("drop", "V1_ID_RANGE", mid, f"{label}: MAVLink 1 frames cannot carry IDs above 255."))
                base = payload_length(msg, include_extensions=False)
                full = payload_length(msg)
                v1_bad = [ln for ln in st.lengths if st.v1 and ln != base]
                if st.v1 and v1_bad and not st.v2:
                    out.append(Finding("drop", "V1_LENGTH", mid,
                                       f"{label}: MAVLink 1 payloads are {', '.join(map(str, sorted(v1_bad)))} bytes; "
                                       f"your definition has {base}. Receivers that check lengths drop them."))
                if st.v2 and st.max_len > full and st.crc_ok:
                    out.append(Finding("warn", "LONGER_PAYLOAD", mid,
                                       f"{label}: the sender sends up to {st.max_len} payload bytes, your definition "
                                       f"has {full}. The sender has extension fields you do not; their values are ignored."))
                if st.v1 and msg.extension_fields:
                    out.append(Finding("info", "V1_NO_EXTENSIONS", mid,
                                       f"{label}: arrives as MAVLink 1, which never carries extension fields "
                                       f"({', '.join(f.name for f in msg.extension_fields)} read as zero)."))
            else:
                ups = self.upstream.get(mid, [])
                if st.upstream_match:
                    missing[st.upstream_match.most_common(1)[0][0]].append(st)
                elif ups:
                    sx = self.sender_extra(st)
                    defs = ", ".join(f"{m.name} in {dn} (CRC_EXTRA {c})" for dn, m, c in ups)
                    got = f"the sender's CRC_EXTRA is {sx}" if sx is not None else "no single CRC_EXTRA fits"
                    text = (f"Message ID {mid}: not in your dialect or its includes, and {got}, which matches "
                            f"no upstream definition ({defs}). The sender reuses this ID for its own message; "
                            f"{st.frames} frames dropped.")
                    out.append(Finding("drop", "UNKNOWN_ID", mid, text))
                else:
                    sx = self.sender_extra(st)
                    extra = f" The sender's CRC_EXTRA is {sx}." if sx is not None else ""
                    if self.registry is None:
                        text = (f"Message ID {mid}: not defined in your dialect; {st.frames} frames dropped.{extra} "
                                "Run `mavforge fetch-definitions` so upstream messages can be named.")
                    else:
                        text = (f"Message ID {mid}: not defined in your dialect or in any upstream dialect; "
                                f"{st.frames} frames dropped.{extra} Is the sender using another custom dialect?")
                    out.append(Finding("drop", "UNKNOWN_ID", mid, text))
            if st.trimmed:
                k = st.trimmed_bytes.most_common(1)[0][0]
                zeros = f"{k} trailing zero byte{'s' if k != 1 else ''}"
                out.append(Finding("warn", "TRIMMED_AFTER_CRC", mid,
                                   f"{label}: {st.trimmed} of {st.frames} frames were trimmed after their checksum was "
                                   f"computed. Their checksum is valid for the payload with {zeros} put back, so the "
                                   "data is intact, but a receiver that reads them as they are drops them. This is "
                                   "not the link: whatever re-serialised the frames removed the zeros (MAVLink 2 "
                                   "truncation) and kept the original checksum. In a .tlog that is usually the "
                                   "logger: QGroundControl logs a re-serialised copy of each frame, so frames from "
                                   "senders that do not trim, such as a SiK radio's RADIO_STATUS, are logged this "
                                   "way. On a live link, look at the router or forwarder in between."))
            if st.corrupted:
                out.append(Finding("warn", "CORRUPTED", mid,
                                   f"{label}: {st.corrupted} frames are damaged (no CRC_EXTRA makes their checksum "
                                   "valid). Check the link: baud rate, wiring, radio range."))
            if st.signed and self.signing is None:
                out.append(Finding("info", "SIGNED", mid,
                                   f"{label}: {st.signed} frames are signed. Signatures are not verified here; "
                                   "a receiver without the key drops them if it requires signing."))
            if st.bad_flags:
                out.append(Finding("drop", "INCOMPAT_FLAGS", mid,
                                   f"{label}: {st.bad_flags} frames set incompatibility flags other than signing; "
                                   "receivers drop frames with flags they do not understand."))
        for file, sts in sorted(missing.items(), key=lambda kv: -sum(s.frames for s in kv[1])):
            n = sum(s.frames for s in sts)
            if len(sts) == 1:
                what = f"{sts[0].name} ({sts[0].msgid}) is"
            else:
                what = f"{len(sts)} messages ({', '.join(s.name for s in sts)}) are"
            text = (f"{what} not in your dialect or its includes, so a receiver using your dialect drops "
                    f"them ({n} frames). Defined in {file}: add <include>{file}</include> to decode them.")
            out.append(Finding("drop", "NOT_INCLUDED", sts[0].msgid if len(sts) == 1 else None, text,
                               [s.msgid for s in sts]))
        if self.signing is not None:
            out.extend(self._signing_findings())
        for key, lost in sorted(self.lost.items()):
            got = self.received[key]
            back = self.backward[key]
            if key in self.ground_stations:
                # A ground station's own messages (in a .tlog, what it sent) skip and interleave
                # sequence numbers for reasons that have nothing to do with the link.
                continue
            if back >= 20 and back >= 0.001 * got:
                # One counter only steps back on a restart or a reordering. Frequent backward
                # steps mean several counters are interleaved, so the gaps are not loss.
                out.append(Finding("info", "SEQUENCE_INTERLEAVED", None,
                                   f"System {key[0]} component {key[1]}: the sequence number steps backwards "
                                   f"{back} times in {got} frames, so these frames carry more than one sequence "
                                   "counter and lost frames cannot be counted from them. Either one program "
                                   "numbers its messages with several counters, or more than one device "
                                   "uses this system and component ID."))
                continue
            if lost and got:
                pct = 100 * lost / (lost + got)
                if pct >= 0.5:
                    out.append(Finding("warn", "SEQUENCE_GAPS", None,
                                       f"System {key[0]} component {key[1]}: {lost} frames missing from the sequence "
                                       f"numbers ({pct:.1f}% loss), lost on the link or not captured."))
        if self.noise:
            text = f"{self.noise} bytes between frames were not part of any frame."
            sample = self.noise_sample
            printable = sum(32 <= b < 127 or b in (9, 10, 13) for b in sample)
            if sample and printable >= 0.8 * len(sample):
                lines = [x.strip() for x in sample.decode("ascii", "replace").splitlines() if x.strip()]
                shown = " | ".join(lines)[:160]
                text += (f' They are mostly text ("{shown}"): something else, such as a boot console or '
                         "debug output, shares this port.")
            out.append(Finding("info", "NOISE", None, text))
        return out

    def _name(self, mid: int) -> str:
        st = self.stats.get(mid)
        return f"{st.name} ({mid})" if st and st.name else f"ID {mid}"

    def _signing_findings(self) -> list[Finding]:
        out: list[Finding] = []
        sig = self.signing.summary()
        for s in sig["streams"]:
            who = f"System {s['sysid']} component {s['compid']}, link {s['link_id']}"
            if s["bad_signature"]:
                out.append(Finding("drop", "SIGNATURE_BAD", None,
                                   f"{who}: {s['bad_signature']} of {s['frames']} signed frames have a signature "
                                   "that does not match your key, so a receiver with this key drops them. "
                                   "The sender uses a different key (or the frames were changed in transit).",
                                   s["msgids"]))
            if s["replayed"]:
                out.append(Finding("drop", "SIGNATURE_REPLAY", None,
                                   f"{who}: {s['replayed']} frames carry a signing timestamp that is not later than "
                                   "the previous one on this link, so a receiver rejects them as replays. "
                                   "Check that the sender's clock (or its stored timestamp) only moves forward.",
                                   s["msgids"]))
            if s["valid"]:
                span = ""
                if s["first_time"] is not None:
                    span = time.strftime(" (signed %Y-%m-%d %H:%M:%S UTC)", time.gmtime(s["last_time"]))
                out.append(Finding("info", "SIGNATURE_OK", None,
                                   f"{who}: {s['valid']} frames are correctly signed with your key{span}.",
                                   s["msgids"]))
        if sig["unsigned"]:
            ids = ", ".join(self._name(m) for m in list(sig["unsigned_ids"])[:6])
            more = "" if len(sig["unsigned_ids"]) <= 6 else f" and {len(sig['unsigned_ids']) - 6} more"
            out.append(Finding("warn", "UNSIGNED", None,
                               f"{sig['unsigned']} MAVLink 2 frames are not signed ({ids}{more}). A receiver that "
                               "requires signing drops them. (ArduPilot still accepts unsigned RADIO and RADIO_STATUS, "
                               "and everything on its first port, which is USB on ChibiOS boards.)", list(sig["unsigned_ids"])))
        return out

    def summary(self) -> dict:
        rows = []
        for mid in sorted(self.stats):
            st = self.stats[mid]
            known = self.messages.get(mid)
            if known and st.crc_bad == 0 and st.crc_ok:
                status = "ok"
            elif known and st.crc_bad:
                status = "crc-mismatch"
            elif known and st.trimmed and not st.crc_ok:
                status = "trimmed"
            elif not known and st.source:
                status = "not-included"
            elif not known:
                status = "unknown"
            else:
                status = "corrupted"
            r = self.rate(st)
            rows.append({
                "msgid": mid, "name": st.name, "source": st.source, "frames": st.frames,
                "rate_hz": round(r, 3) if r is not None else None, "status": status,
                "crc_ok": st.crc_ok, "crc_bad": st.crc_bad, "corrupted": st.corrupted, "trimmed": st.trimmed,
                "v1": st.v1, "v2": st.v2, "signed": st.signed,
                "sender_crc_extra": self.sender_extra(st),
                "your_crc_extra": self.extras.get(mid),
                "senders": sorted(f"{s}/{c}" for s, c in st.senders),
                "last": st.last_fields,
            })
        d = self.duration()
        return {
            "dialect": self.dialect.name, "includes": self.include_names,
            "frames": self.total, "noise_bytes": self.noise,
            "duration_s": round(d, 3) if d is not None else None,
            "messages": rows,
            "findings": [f.to_dict() for f in self.findings()],
            **({"signing": self.signing.summary()} if self.signing is not None else {}),
        }


# --------------------------------------------------------------------------
# Text report

def _fmt_val(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, list):
        return "[" + ", ".join(_fmt_val(x) for x in v) + "]"
    return repr(v) if isinstance(v, str) else str(v)


def format_decoded(dec: dict) -> str:
    fields = " ".join(f"{k}={_fmt_val(v)}" for k, v in dec["fields"].items())
    t = f"{dec['t']:.3f} " if dec.get("t") is not None else ""
    return f"{t}{dec['sysid']}/{dec['compid']} {dec['name']} {fields}"


def format_report(rep: dict, source: str, color: Callable[[str, str], str] | None = None) -> str:
    c = color or (lambda kind, s: s)
    lines = []
    dur = f", {rep['duration_s']:.1f} s" if rep["duration_s"] else ""
    lines.append(f"{source}: {rep['frames']} frames{dur}")
    inc = f" (with {', '.join(rep['includes'])})" if rep["includes"] else ""
    lines.append(f"Dialect: {rep['dialect']}{inc}")
    lines.append("")
    lines.append(f"  {'ID':>7}  {'Message':<28} {'Frames':>7} {'Rate':>9}  Status")
    labels = {"ok": "ok", "crc-mismatch": "DROPPED: checksum (definition differs)",
              "not-included": "DROPPED: not in your includes", "unknown": "DROPPED: unknown ID",
              "corrupted": "damaged", "trimmed": "DROPPED: trimmed after checksum"}
    for r in rep["messages"]:
        rate = f"{r['rate_hz']:.1f} Hz" if r["rate_hz"] is not None else "-"
        status = labels[r["status"]]
        if r["source"] == "dialect" and r["status"] == "ok":
            status = "ok (yours)"
        kind = "ok" if r["status"] == "ok" else "error" if r["status"] != "corrupted" else "warning"
        lines.append(f"  {r['msgid']:>7}  {(r['name'] or '?'):<28} {r['frames']:>7} {rate:>9}  {c(kind, status)}")
    finds = rep["findings"]
    if finds:
        lines.append("")
        lines.append("Findings")
        sev = {"drop": ("error", "DROP"), "warn": ("warning", "WARN"), "info": ("info", "INFO")}
        for f in finds:
            k, tag = sev[f["severity"]]
            body = textwrap.wrap(f["message"], width=96, break_long_words=False, break_on_hyphens=False)
            lines.append(f"  {c(k, tag)} {body[0]}")
            lines.extend("       " + x for x in body[1:])
    else:
        lines.append("")
        lines.append(c("ok", "No problems: every frame decodes with your dialect."))
    return "\n".join(lines)


def run_live(link: Link, inspector: Inspector, *, duration: float | None, heartbeat: bool,
             on_decoded: Callable[[dict], None] | None = None,
             on_first: Callable[[RawFrame], None] | None = None,
             record: Any = None, stop: Callable[[], bool] | None = None) -> None:
    reader = FrameReader(inspector.known_extras)
    start = time.time()
    last_hb = 0.0
    hb_seq = 0
    seen: set[int] = set()
    try:
        while duration is None or time.time() - start < duration:
            if stop and stop():
                break
            now = time.time()
            if heartbeat and now - last_hb >= 1.0:
                link.write(heartbeat_frame(hb_seq))
                hb_seq += 1
                last_hb = now
            data = link.read()
            if data is None:
                inspector.closed = True
                break
            if not data:
                continue
            t = time.time()
            final = link.kind == "udp"  # a datagram holds whole frames
            for fr in reader.feed(data, final=final):
                fr.t = t
                if record is not None:
                    record.write(struct.pack(">Q", int(t * 1e6)) + fr.data)
                dec = inspector.add(fr)
                if on_first and fr.msgid not in seen:
                    seen.add(fr.msgid)
                    on_first(fr)
                if dec and on_decoded:
                    on_decoded(dec)
    finally:
        list(reader.flush())
        inspector.noise += reader.noise
        inspector.noise_sample = bytes(reader.noise_sample)
