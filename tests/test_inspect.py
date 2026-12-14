"""mavforge inspect: frame reader, diagnosis, sources and CLI."""

import copy
import json
import os
import random
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from mavforge import cli
from mavforge.codec import encode, sample_values
from mavforge.crc import X25, crc_extra
from mavforge.inspector import (FrameReader, InspectError, Inspector, Link, RawFrame, _crc_step, _frame_at, _x25,
                                detect_file_kind, format_report, heartbeat_frame, inspect_file, read_file,
                                run_live)
from mavforge.xmlio import load_dialect

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "mf_test.xml"
T0 = 1_700_000_000_000_000


def dialect():
    return load_dialect(FIXTURE)


def stale(msg, axes=2):
    """The same message as an older build had it (one fewer vibration axis)."""
    old = copy.deepcopy(msg)
    next(f for f in old.fields if f.name == "vib").type = f"int16_t[{axes}]"
    return old


class Log:
    def __init__(self):
        self.data = bytearray()
        self.t = T0
        self.seq = {}

    def add(self, msg, values=None, sysid=1, compid=1, **kw):
        s = self.seq.get((sysid, compid), 0)
        self.seq[(sysid, compid)] = s + 1
        fr = encode(msg, values if values is not None else sample_values(msg), seq=s & 0xFF,
                    sysid=sysid, compid=compid, **kw).data
        self.raw(fr)
        return fr

    def raw(self, fr):
        self.data += struct.pack(">Q", self.t) + fr
        self.t += 100_000

    def write(self, path):
        Path(path).write_bytes(bytes(self.data))
        return path


def upstream(registry, name, file="common.xml"):
    for d in registry.closure([file]):
        for m in d.messages:
            if m.name == name:
                return m
    raise KeyError(name)


def finding(rep, code, msgid=None):
    return [f for f in rep["findings"] if f["code"] == code and (msgid is None or f["msgid"] == msgid)]


def row(rep, name):
    return next(r for r in rep["messages"] if r["name"] == name)


# ---------------------------------------------------------------- checksum inversion

def test_crc_extra_is_solved_not_guessed():
    rnd = random.Random(1)
    for _ in range(5000):
        state, x = rnd.randrange(65536), rnd.randrange(256)
        c = X25()
        c.crc = state
        received = c.accumulate([x]).crc
        assert _crc_step(state, x) == received
        fr = RawFrame(2, 0, 0, 0, 0, 0, 0, 0, b"", received, b"", state)
        assert fr.matching_extras() == [y for y in range(256) if _crc_step(state, y) == received]
        assert x in fr.matching_extras()


def test_recovers_crc_extra_of_every_upstream_message(registry):
    """For real frames of ~every upstream message, the recovered seed includes the true one."""
    checked = 0
    for d in registry.all_dialects:
        for m in d.messages:
            fr = encode(m, sample_values(m)).data
            raw, _ = _frame_at(fr, 0)
            assert crc_extra(m) in raw.matching_extras(), m.name
            checked += 1
    assert checked > 300


# ---------------------------------------------------------------- reader

def _frames(d):
    h = d.messages[0]
    return [encode(h, sample_values(h), seq=i).data for i in range(5)] + \
           [encode(d.messages[1], sample_values(d.messages[1]), seq=9, version=2).data]


def test_reader_resyncs_through_noise_and_fake_start_bytes():
    d = dialect()
    frames = _frames(d)
    known = {m.id: crc_extra(m) for m in d.messages}
    rnd = random.Random(7)
    stream = bytearray()
    for fr in frames:
        junk = bytes(rnd.choice([0xFD, 0xFE, 0x00, 0x55, 0xFF]) for _ in range(rnd.randrange(0, 9)))
        stream += junk + fr
    got = list(FrameReader(known).feed(bytes(stream), final=True))
    assert [g.data for g in got] == frames


@pytest.mark.parametrize("chunk", [1, 2, 3, 7, 64])
def test_reader_handles_any_chunking(chunk):
    d = dialect()
    frames = _frames(d)
    stream = b"\x01\x02" + b"".join(frames)
    r = FrameReader({m.id: crc_extra(m) for m in d.messages})
    got = []
    for i in range(0, len(stream), chunk):
        got += list(r.feed(stream[i:i + chunk]))
    got += list(r.flush())
    assert [g.data for g in got] == frames
    assert r.noise == 2


def test_reader_keeps_frames_from_unknown_definitions():
    """A frame no known definition validates is still a frame (we just can't decode it)."""
    d = dialect()
    old = stale(d.messages[0])
    frames = [encode(old, sample_values(old), seq=i).data for i in range(3)]
    got = list(FrameReader({m.id: crc_extra(m) for m in d.messages}).feed(b"".join(frames), final=True))
    assert len(got) == 3


def test_detect_kinds(tmp_path):
    assert detect_file_kind(struct.pack(">Q", T0) + b"\xfd") == "tlog"
    assert detect_file_kind(b"\xfd\x09\x00") == "raw"
    with pytest.raises(InspectError, match="DataFlash"):
        detect_file_kind(b"\xa3\x95\x80\x80")
    p = tmp_path / "e.tlog"
    p.write_bytes(b"")
    with pytest.raises(InspectError, match="empty"):
        read_file(p, {})


# ---------------------------------------------------------------- diagnosis

def test_decodes_your_messages_and_includes(tmp_path, registry):
    d = dialect()
    log = Log()
    hb = upstream(registry, "HEARTBEAT")
    for _ in range(20):
        log.add(hb)
        log.add(d.messages[0])
    frames, noise, kind = read_file(log.write(tmp_path / "a.tlog"), {})
    assert kind == "tlog" and noise == 0
    ins = Inspector(d, registry)
    decoded = [x for x in (ins.add(f) for f in frames) if x]
    assert len(decoded) == 40
    health = next(x for x in decoded if x["name"] == "MF_HEALTH")
    assert health["fields"] == {k: (v if not isinstance(v, float) else health["fields"][k])
                                for k, v in sample_values(d.messages[0]).items()}
    rep = ins.summary()
    assert rep["findings"] == []
    assert row(rep, "MF_HEALTH")["status"] == "ok"
    assert row(rep, "HEARTBEAT")["source"] == "include:minimal.xml"
    assert abs(row(rep, "MF_HEALTH")["rate_hz"] - 20 / 3.9) < 0.01
    assert "No problems" in format_report(rep, "a.tlog")


def test_stale_definition_reports_the_senders_crc_extra(tmp_path, registry):
    d = dialect()
    old = stale(d.messages[0])
    log = Log()
    for _ in range(10):
        log.add(old)
    frames, _, _ = read_file(log.write(tmp_path / "s.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    rep = ins.summary()
    r = row(rep, "MF_HEALTH")
    assert r["status"] == "crc-mismatch" and r["crc_bad"] == 10
    assert r["sender_crc_extra"] == crc_extra(old) and r["your_crc_extra"] == crc_extra(d.messages[0])
    (f,) = finding(rep, "CRC_MISMATCH", 43100)
    assert f"sender's CRC_EXTRA is {crc_extra(old)}, yours is {crc_extra(d.messages[0])}" in f["message"]
    assert f["severity"] == "drop"


def test_stale_definition_is_found_in_git_history(tmp_path, registry):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=repo,
                       check=True, capture_output=True)

    git("init", "-q")
    text = FIXTURE.read_text()
    f = repo / "d.xml"
    f.write_text(text.replace('int16_t[3]" name="vib"', 'int16_t[2]" name="vib"'))
    git("add", "d.xml")
    git("commit", "-qm", "Two vibration axes")
    f.write_text(text)
    git("commit", "-qam", "Three vibration axes")
    f.write_text(text.replace("Hottest motor.", "Hottest motor, degC."))
    git("commit", "-qam", "Docs only")

    d = load_dialect(f)
    log = Log()
    log.add(stale(d.messages[0]))
    frames, _, _ = read_file(log.write(tmp_path / "s.tlog"), {})
    ins = Inspector(d, registry, dialect_path=f)
    ins.add_all(frames)
    (fd,) = finding(ins.summary(), "CRC_MISMATCH")
    assert '("Two vibration axes"), 2 commits ago' in fd["message"]


def test_sender_using_the_upstream_definition_is_named(tmp_path, registry):
    """A custom message that reuses an upstream ID: say which upstream definition the sender has."""
    d = dialect()
    hb = upstream(registry, "SYS_STATUS")
    mine = copy.deepcopy(d.messages[1])
    mine.id = hb.id  # our dialect redefines ID 1
    d.messages = [mine]
    log = Log()
    log.add(hb)
    frames, _, _ = read_file(log.write(tmp_path / "u.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    (f,) = finding(ins.summary(), "CRC_MISMATCH")
    assert "matches the upstream definition in common.xml" in f["message"]


def logger_trimmed(msg, values, seq=0, sysid=51, compid=68):
    """A frame as QGroundControl logs one from a sender that does not trim: checksum over
    the full payload, then the payload's trailing zeros removed and the checksum kept."""
    from mavforge.codec import pack_payload
    payload = pack_payload(msg, values, 3)
    head = bytes([0, 0, seq, sysid, compid]) + msg.id.to_bytes(3, "little")
    crc = _crc_step(_x25(bytes([len(payload)]) + head + payload), crc_extra(msg))
    cut = payload.rstrip(b"\0") or payload[:1]
    return bytes([0xFD, len(cut)]) + head + cut + crc.to_bytes(2, "little")


def test_frames_trimmed_after_the_checksum_are_not_called_damaged(tmp_path, registry):
    d = dialect()
    rs = upstream(registry, "RADIO_STATUS")
    log = Log()
    vals = {"rssi": 180, "remrssi": 170, "txbuf": 100, "noise": 40, "remnoise": 0, "rxerrors": 0, "fixed": 3}
    for i in range(20):
        if i % 4:
            log.raw(logger_trimmed(rs, vals, seq=i))  # trailing remnoise == 0 trimmed after the CRC
        else:
            log.add(rs, dict(vals, remnoise=35), sysid=51, compid=68)  # nothing to trim: a valid frame
    frames, _, _ = read_file(log.write(tmp_path / "r.tlog"), {})
    assert sorted(len(f.payload) for f in frames) == [8] * 15 + [9] * 5
    ins = Inspector(d, registry)
    decoded = [ins.add(f) for f in frames]
    rep = ins.summary()
    r = row(rep, "RADIO_STATUS")
    assert (r["crc_ok"], r["trimmed"], r["crc_bad"], r["corrupted"]) == (5, 15, 0, 0)
    assert r["status"] == "ok"
    assert not finding(rep, "CORRUPTED") and not finding(rep, "CRC_MISMATCH")
    (f,) = finding(rep, "TRIMMED_AFTER_CRC", rs.id)
    assert "15 of 20 frames" in f["message"] and "1 trailing zero byte put back" in f["message"]
    # the data is intact, so the frames still decode
    assert decoded[1]["fields"]["rssi"] == 180 and decoded[1]["fields"]["remnoise"] == 0


def test_only_trimmed_frames_are_reported_as_dropped(tmp_path, registry):
    d = dialect()
    rs = upstream(registry, "RADIO_STATUS")
    log = Log()
    for i in range(3):
        log.raw(logger_trimmed(rs, {"rssi": 1, "remrssi": 0, "txbuf": 0, "noise": 0, "remnoise": 0,
                                    "rxerrors": 0, "fixed": 0}, seq=i))
    frames, _, _ = read_file(log.write(tmp_path / "t.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    rep = ins.summary()
    assert row(rep, "RADIO_STATUS")["status"] == "trimmed"
    assert "4 trailing zero bytes" in finding(rep, "TRIMMED_AFTER_CRC")[0]["message"]
    assert "DROPPED: trimmed after checksum" in format_report(rep, "t.tlog")


def test_trimmed_frames_of_a_message_outside_your_includes(tmp_path, registry):
    meminfo = upstream(registry, "MEMINFO", "ardupilotmega.xml")
    log = Log()
    log.raw(logger_trimmed(meminfo, {"brkval": 7, "freemem": 0, "freemem32": 0}))
    frames, _, _ = read_file(log.write(tmp_path / "u.tlog"), {})
    ins = Inspector(dialect(), registry)
    ins.add_all(frames)
    rep = ins.summary()
    assert finding(rep, "NOT_INCLUDED", meminfo.id) and finding(rep, "TRIMMED_AFTER_CRC", meminfo.id)
    assert not finding(rep, "CORRUPTED") and not finding(rep, "UNKNOWN_ID")


def interleaved(log, registry, d, sysid, compid, gcs):
    hb = upstream(registry, "HEARTBEAT", "minimal.xml")
    h = d.messages[0]
    hv = dict(sample_values(hb), type=6 if gcs else 2)
    for i in range(100):  # two counters, 160 apart
        log.raw(encode(hb, hv, seq=(200 + i) & 0xFF, sysid=sysid, compid=compid).data)
        log.raw(encode(h, sample_values(h), seq=(40 + i) & 0xFF, sysid=sysid, compid=compid).data)
        log.add(h)  # the vehicle: one counter, nothing lost


def test_interleaved_sequence_counters_are_not_loss(tmp_path, registry):
    d = dialect()
    log = Log()
    interleaved(log, registry, d, 7, 1, gcs=False)
    frames, _, _ = read_file(log.write(tmp_path / "q.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    rep = ins.summary()
    assert not finding(rep, "SEQUENCE_GAPS")
    (f,) = finding(rep, "SEQUENCE_INTERLEAVED")
    assert f["severity"] == "info" and "System 7 component 1" in f["message"]


def test_a_ground_stations_own_sequence_is_not_loss(tmp_path, registry):
    # QGroundControl's own messages in its .tlogs skip and interleave sequence numbers;
    # they say nothing about the link, so no finding at all.
    d = dialect()
    log = Log()
    interleaved(log, registry, d, 255, 190, gcs=True)
    frames, _, _ = read_file(log.write(tmp_path / "g.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    rep = ins.summary()
    assert not finding(rep, "SEQUENCE_GAPS") and not finding(rep, "SEQUENCE_INTERLEAVED")


def test_missing_include_is_named(tmp_path, registry):
    d = dialect()
    meminfo = upstream(registry, "MEMINFO", "ardupilotmega.xml")
    log = Log()
    for _ in range(4):
        log.add(meminfo)
    frames, _, _ = read_file(log.write(tmp_path / "m.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    rep = ins.summary()
    assert row(rep, "MEMINFO")["status"] == "not-included"
    (f,) = finding(rep, "NOT_INCLUDED", meminfo.id)
    assert "<include>ardupilotmega.xml</include>" in f["message"] and "4 frames" in f["message"]


def test_missing_includes_are_grouped_by_file(tmp_path, registry):
    d = dialect()
    log = Log()
    for name in ("MEMINFO", "AHRS", "AHRS2"):
        log.add(upstream(registry, name, "ardupilotmega.xml"))
    frames, _, _ = read_file(log.write(tmp_path / "g.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    (f,) = finding(ins.summary(), "NOT_INCLUDED")
    assert "3 messages (" in f["message"] and len(f["msgids"]) == 3


def test_unknown_id(tmp_path, registry):
    d = dialect()
    other = copy.deepcopy(d.messages[1])
    other.id, other.name = 60123, "THEIR_MSG"
    log = Log()
    log.add(other)
    frames, _, _ = read_file(log.write(tmp_path / "x.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    (f,) = finding(ins.summary(), "UNKNOWN_ID", 60123)
    assert f"sender's CRC_EXTRA is {crc_extra(other)}" in f["message"]


def test_without_upstream_definitions(tmp_path, registry):
    d = dialect()
    log = Log()
    log.add(upstream(registry, "HEARTBEAT"))
    log.add(d.messages[0])
    frames, _, _ = read_file(log.write(tmp_path / "n.tlog"), {})
    ins = Inspector(d, None)
    ins.add_all(frames)
    rep = ins.summary()
    assert row(rep, "MF_HEALTH")["status"] == "ok"
    (f,) = finding(rep, "UNKNOWN_ID", 0)
    assert "fetch-definitions" in f["message"]


def test_id_reused_with_another_definition(tmp_path, registry):
    """An upstream ID the sender uses for its own message is not reported as 'include X'."""
    d = dialect()
    meminfo = upstream(registry, "MEMINFO", "ardupilotmega.xml")
    fake = copy.deepcopy(d.messages[1])
    fake.id, fake.name = meminfo.id, "NOT_MEMINFO"
    log = Log()
    log.add(fake)
    frames, _, _ = read_file(log.write(tmp_path / "r.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    rep = ins.summary()
    assert not finding(rep, "NOT_INCLUDED")
    (f,) = finding(rep, "UNKNOWN_ID", meminfo.id)
    assert "MEMINFO in ardupilotmega.xml" in f["message"]


def test_damaged_frames_and_sequence_gaps(tmp_path, registry):
    d = dialect()
    h = d.messages[0]
    log = Log()
    for i in range(30):
        if i == 10:
            log.seq[(1, 1)] += 2  # two frames lost on the link
        fr = bytearray(encode(h, sample_values(h), seq=log.seq.get((1, 1), 0) & 0xFF).data)
        log.seq[(1, 1)] = log.seq.get((1, 1), 0) + 1
        if i == 20:
            # damage one payload byte so that no CRC_EXTRA can explain the checksum
            for b in range(256):
                fr[12] = b
                raw, _ = _frame_at(bytes(fr), 0)
                if not raw.matching_extras():
                    break
        log.raw(bytes(fr))
    frames, _, _ = read_file(log.write(tmp_path / "d.tlog"), {m.id: crc_extra(m) for m in d.messages})
    assert len(frames) == 30
    ins = Inspector(d, registry)
    ins.add_all(frames)
    rep = ins.summary()
    r = row(rep, "MF_HEALTH")
    assert r["corrupted"] == 1 and r["crc_ok"] == 29 and r["status"] == "ok"
    assert finding(rep, "CORRUPTED", h.id)
    (g,) = finding(rep, "SEQUENCE_GAPS")
    assert "2 frames missing" in g["message"]


def test_signed_frames_decode_and_are_noted(tmp_path, registry):
    d = dialect()
    h = d.messages[0]
    plain = encode(h, sample_values(h)).data
    header = bytearray(plain[:10])
    header[2] = 0x01  # MAVLINK_IFLAG_SIGNED
    payload = plain[10:-2]
    crc = X25(bytes(header[1:]) + payload).accumulate([crc_extra(h)]).crc
    signed = bytes(header) + payload + struct.pack("<H", crc) + bytes([7]) + bytes(range(12))
    log = Log()
    log.raw(signed)
    log.raw(plain)
    frames, noise, _ = read_file(log.write(tmp_path / "sig.tlog"), {})
    assert len(frames) == 2 and noise == 0
    ins = Inspector(d, registry)
    assert all(ins.add(f) for f in frames)
    assert finding(ins.summary(), "SIGNED")


def test_unknown_incompat_flags(tmp_path, registry):
    d = dialect()
    h = d.messages[0]
    plain = encode(h, sample_values(h)).data
    header = bytearray(plain[:10])
    header[2] = 0x02
    crc = X25(bytes(header[1:]) + plain[10:-2]).accumulate([crc_extra(h)]).crc
    log = Log()
    log.raw(bytes(header) + plain[10:-2] + struct.pack("<H", crc))
    frames, _, _ = read_file(log.write(tmp_path / "f.tlog"), {})
    ins = Inspector(d, registry)
    ins.add_all(frames)
    assert finding(ins.summary(), "INCOMPAT_FLAGS")[0]["severity"] == "drop"


def test_mavlink1_and_longer_payloads(tmp_path, registry):
    d = dialect()
    h = d.messages[0]
    newer = copy.deepcopy(h)
    newer.fields.append(copy.deepcopy(newer.fields[-1]))
    newer.fields[-1].name = "extra_ext"
    vals = sample_values(newer)
    vals["extra_ext"] = 999
    # a MAVLink 1 sender (ID must fit in a byte)
    d1 = copy.deepcopy(d)
    d1.messages[1].id = 200
    log = Log()
    log.add(d1.messages[1], version=1)
    log.add(newer, vals)
    frames, _, _ = read_file(log.write(tmp_path / "v.tlog"), {})
    ins = Inspector(d1, registry)
    out = [ins.add(f) for f in frames]
    assert all(out)
    assert out[1]["fields"]["flight_count"] == vals["flight_count"]
    rep = ins.summary()
    (lp,) = finding(rep, "LONGER_PAYLOAD", h.id)
    assert lp["severity"] == "warn"
    assert row(rep, "MF_PAYLOAD_SET")["v1"] == 1


def test_mavlink1_extensions_note(tmp_path, registry):
    d = dialect()
    h = copy.deepcopy(d.messages[0])
    h.id = 201
    d.messages = [h]
    log = Log()
    log.add(h, version=1)
    frames, _, _ = read_file(log.write(tmp_path / "e.tlog"), {})
    ins = Inspector(d, registry)
    assert ins.add(frames[0])["fields"]["flight_count"] == 0
    assert finding(ins.summary(), "V1_NO_EXTENSIONS")


def test_raw_capture_and_noise(tmp_path, registry):
    d = dialect()
    h = d.messages[0]
    data = b"\x00" * 5 + b"".join(encode(h, sample_values(h), seq=i).data for i in range(3)) + b"\xfd\x30"
    p = tmp_path / "cap.bin"
    p.write_bytes(data)
    frames, noise, kind = read_file(p, {h.id: crc_extra(h)})
    assert kind == "raw" and len(frames) == 3 and noise == 7


def test_console_text_on_the_port_is_named(tmp_path, registry):
    d = dialect()
    h = d.messages[0]
    data = b"\n\nInit ArduCopter V4.8.0\nFree RAM: 524288\n" + encode(h, sample_values(h)).data
    p = tmp_path / "console.bin"
    p.write_bytes(data)
    ins = Inspector(d, registry)
    assert inspect_file(ins, p) == "raw"
    (f,) = finding(ins.summary(), "NOISE")
    assert "Init ArduCopter V4.8.0 | Free RAM: 524288" in f["message"] and "boot console" in f["message"]


def test_heartbeat_frame_is_valid(registry):
    hb = upstream(registry, "HEARTBEAT")
    from mavforge.codec import decode
    res = decode(heartbeat_frame(5), {hb.id: hb})
    assert res["crc_ok"] and res["sysid"] == 255 and res["fields"]["type"] == 6


def test_pymavlink_reads_our_tlog(tmp_path, registry):
    """The .tlog format is the one MAVProxy and Mission Planner write: pymavlink reads ours."""
    log = Log()
    hb = upstream(registry, "HEARTBEAT")
    for _ in range(5):
        log.add(hb)
    p = log.write(tmp_path / "hb.tlog")
    code = ("import os,sys;os.environ['MAVLINK20']='1';from pymavlink import mavutil;"
            "m=mavutil.mavlink_connection(sys.argv[1],dialect='common');n=0\n"
            "while True:\n x=m.recv_match(type='HEARTBEAT')\n if x is None: break\n n+=1\n"
            "print(n, int(m.timestamp))")
    out = subprocess.run([sys.executable, "-c", code, str(p)], capture_output=True, text=True, check=True)
    n, ts = out.stdout.split()
    assert n == "5" and int(ts) == (T0 + 4 * 100_000) // 10**6


# ---------------------------------------------------------------- live sources

def _free_port(kind=socket.SOCK_DGRAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _frames_for_live(d):
    h = d.messages[0]
    return [encode(h, sample_values(h), seq=i).data for i in range(10)]


def test_live_udp_and_record(tmp_path, registry):
    d = dialect()
    port = _free_port()
    link = Link(f"udpin:127.0.0.1:{port}")
    ins = Inspector(d, registry)
    decoded = []
    rec_path = tmp_path / "rec.tlog"
    hb_seen = []

    def send():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            s.settimeout(1.0)
            for fr in _frames_for_live(d):
                s.sendto(fr, ("127.0.0.1", port))
                time.sleep(0.02)
            try:
                hb_seen.append(s.recv(512))  # our heartbeat goes back to the sender
            except socket.timeout:
                pass

    th = threading.Thread(target=send)
    th.start()
    with open(rec_path, "wb") as rec:
        run_live(link, ins, duration=2.0, heartbeat=True, on_decoded=decoded.append, record=rec)
    th.join()
    link.close()
    assert len(decoded) == 10 and decoded[0]["name"] == "MF_HEALTH"
    assert any(x.startswith(b"\xfd") for x in hb_seen)
    frames, noise, kind = read_file(rec_path, {})
    assert kind == "tlog" and len(frames) == 10 and noise == 0


def test_live_tcp_split_stream(registry):
    d = dialect()
    port = _free_port(socket.SOCK_STREAM)
    frames = _frames_for_live(d)
    stream = b"\x00\xfd" + b"".join(frames)
    result = {}

    def serve():
        link = Link(f"tcpin:127.0.0.1:{port}", timeout=5)
        ins = Inspector(d, registry)
        out = []
        run_live(link, ins, duration=10, heartbeat=False, on_decoded=out.append)
        link.close()
        result["decoded"], result["noise"], result["closed"] = out, ins.noise, ins.closed

    th = threading.Thread(target=serve)
    th.start()
    for _ in range(50):
        try:
            c = socket.create_connection(("127.0.0.1", port))
            break
        except OSError:
            time.sleep(0.05)
    with c:
        for i in range(0, len(stream), 3):  # dribble 3 bytes at a time
            c.sendall(stream[i:i + 3])
            time.sleep(0.002)
        time.sleep(0.3)
    th.join()
    assert len(result["decoded"]) == 10
    assert result["noise"] == 2
    assert result["closed"]  # ended when the client hung up, well before the 10 s duration


def test_live_serial_over_a_pty(registry):
    pytest.importorskip("serial")
    if not hasattr(os, "openpty"):
        pytest.skip("no pty")
    d = dialect()
    master, slave = os.openpty()
    name = os.ttyname(slave)
    link = Link(f"serial:{name}:115200")
    ins = Inspector(d, registry)
    out = []

    def write():
        time.sleep(0.2)
        for fr in _frames_for_live(d):
            os.write(master, fr)

    th = threading.Thread(target=write)
    th.start()
    run_live(link, ins, duration=1.2, heartbeat=False, on_decoded=out.append)
    th.join()
    link.close()
    os.close(master)
    os.close(slave)
    assert len(out) == 10


def test_bad_link_urls():
    for url in ["bogus:1", "udpin:nohost", "tcp:127.0.0.1:notaport"]:
        with pytest.raises(InspectError):
            Link(url)


# ---------------------------------------------------------------- CLI

def _write_log(tmp_path, registry, stale_health=False):
    d = dialect()
    log = Log()
    hb = upstream(registry, "HEARTBEAT")
    h = stale(d.messages[0]) if stale_health else d.messages[0]
    for _ in range(5):
        log.add(hb)
        log.add(h)
    return log.write(tmp_path / "cli.tlog")


def test_cli_report_and_show(tmp_path, registry, capsys):
    p = _write_log(tmp_path, registry)
    cli.main(["inspect", str(FIXTURE), str(p), "--show"])
    out = capsys.readouterr().out
    assert out.count(" MF_HEALTH cpu_load=") == 5
    assert "HEARTBEAT" in out and "No problems" in out


def test_cli_json_and_expect(tmp_path, registry, capsys):
    p = _write_log(tmp_path, registry, stale_health=True)
    with pytest.raises(SystemExit) as e:
        cli.main(["inspect", str(FIXTURE), str(p), "--json", "--expect", "mf_health"])
    assert e.value.code == 1
    cap = capsys.readouterr()
    rep = json.loads(cap.out)
    assert finding(rep, "CRC_MISMATCH", 43100)
    assert "MF_HEALTH" in cap.err

    good = _write_log(tmp_path, registry)
    cli.main(["inspect", str(FIXTURE), str(good), "--expect", "MF_HEALTH", "--strict"])


def test_cli_strict(tmp_path, registry, capsys):
    p = _write_log(tmp_path, registry, stale_health=True)
    cli.main(["inspect", str(FIXTURE), str(p)])  # reports, exit 0
    assert "DROP" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["inspect", str(FIXTURE), str(p), "--strict"])
    assert e.value.code == 1


def test_cli_dataflash_error(tmp_path):
    p = tmp_path / "00000001.BIN"
    p.write_bytes(b"\xa3\x95\x80" + b"\0" * 100)
    with pytest.raises(SystemExit) as e:
        cli.main(["inspect", str(FIXTURE), str(p)])
    assert "DataFlash" in str(e.value.code)


# ---------------------------------------------------------------- fuzz

from hypothesis import HealthCheck, given, settings, strategies as st  # noqa: E402

_EXAMPLES = 1500 if os.environ.get("MAVFORGE_HYPOTHESIS") == "thorough" else 150


def _stream_strategy():
    d = dialect()
    good = _frames(d)
    piece = st.one_of(st.sampled_from(good), st.binary(max_size=40),
                      st.sampled_from([b"\xfd", b"\xfe", b"\xfd\xff", b"\xfe\x00"]))
    return st.lists(piece, max_size=25).map(b"".join)


@settings(max_examples=_EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=_stream_strategy(), cut=st.lists(st.integers(1, 50), min_size=1, max_size=20))
def test_fuzz_reader_never_crashes_and_ignores_chunking(registry, data, cut):
    d = dialect()
    known = {m.id: crc_extra(m) for m in d.messages}
    whole = FrameReader(known)
    a = list(whole.feed(data, final=True))
    r = FrameReader(known)
    b, i, k = [], 0, 0
    while i < len(data):
        n = cut[k % len(cut)]
        b += list(r.feed(data[i:i + n]))
        i, k = i + n, k + 1
    b += list(r.flush())
    # The same frames are found whichever way the bytes arrive, and every byte is accounted for.
    assert [x.data for x in a] == [x.data for x in b]
    assert whole.noise == r.noise
    assert sum(len(x.data) for x in a) + whole.noise == len(data)
    ins = Inspector(d, registry)
    for fr in a:
        ins.add(fr)
    ins.summary()
    format_report(ins.summary(), "fuzz")


@settings(max_examples=_EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.binary(max_size=600))
def test_fuzz_files(tmp_path_factory, registry, data):
    p = tmp_path_factory.mktemp("fz") / "x.tlog"
    p.write_bytes(struct.pack(">Q", T0) + data)
    ins = Inspector(dialect(), registry)
    try:
        inspect_file(ins, p)
    except InspectError:
        return
    ins.summary()


# ---------------------------------------------------------------- studio upload (/api/inspect)

def _api_inspect(registry, d, data, **extra):
    import base64

    from mavforge.api import dispatch
    body = {"dialect": d.to_dict(), "log": base64.b64encode(data).decode(), "filename": "flight.tlog", **extra}
    return dispatch(registry, "POST", "inspect", {}, body)


def test_api_inspect_matches_the_cli_report(tmp_path, registry):
    d = dialect()
    log = Log()
    for _ in range(10):
        log.add(stale(d.messages[0]))
        log.add(upstream(registry, "HEARTBEAT"))
    rep = _api_inspect(registry, d, bytes(log.data))
    json.dumps(rep)  # plain JSON, no default= needed
    assert rep["kind"] == "tlog" and rep["frames"] == 20
    assert row(rep, "MF_HEALTH")["status"] == "crc-mismatch"
    assert finding(rep, "CRC_MISMATCH", 43100)
    path = tmp_path / "f.tlog"
    log.write(path)
    ins = Inspector(d, registry)
    inspect_file(ins, path)
    assert rep["report"] == format_report(ins.summary(), "flight.tlog (tlog)")


def test_api_inspect_rejects_bad_input(registry, monkeypatch):
    from mavforge import api
    d = dialect()
    with pytest.raises(api.ApiError) as e:
        api.dispatch(registry, "POST", "inspect", {}, {"dialect": d.to_dict(), "log": "not base64!"})
    assert e.value.status == 422
    with pytest.raises(api.ApiError) as e:
        _api_inspect(registry, d, b"\xa3\x95" + bytes(64))
    assert e.value.status == 400 and "DataFlash" in e.value.detail
    with pytest.raises(api.ApiError) as e:
        _api_inspect(registry, d, b"")
    assert e.value.status == 400 and "empty" in e.value.detail
    monkeypatch.setattr(api, "MAX_LOG_BYTES", 30)
    with pytest.raises(api.ApiError) as e:
        _api_inspect(registry, d, bytes(100))
    assert e.value.status == 413
