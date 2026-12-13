"""MAVLink 2 signing, cross-checked against pymavlink and MAVProxy's key derivation."""

import hashlib

import pytest
from pymavlink.dialects.v20 import common as mav2

from mavforge.codec import encode
from mavforge.crc import crc_extra
from mavforge.signing import (SETUP_SIGNING_CRC_EXTRA, SigningChecker, SigningError,
                              key_from_passphrase, parse_key, setup_signing_frame,
                              setup_signing_message, sign, split, timestamp_now,
                              timestamp_to_unix, verify)

KEY = key_from_passphrase("correct horse battery staple")
TS = 123_456_789_012


class _Buf:
    def __init__(self):
        self.data = b""

    def write(self, b):
        self.data += b


def _pymav(key=None, link_id=0, ts=0):
    out = _Buf()
    m = mav2.MAVLink(out, srcSystem=1, srcComponent=1)
    if key is not None:
        m.signing.secret_key = key
        m.signing.link_id = link_id
        m.signing.timestamp = ts
        m.signing.sign_outgoing = True
    return m, out


def test_passphrase_key_matches_mavproxy():
    # MAVProxy's passphrase_to_key: SHA-256 of the passphrase.
    assert KEY == hashlib.sha256(b"correct horse battery staple").digest()
    assert len(KEY) == 32
    with pytest.raises(SigningError):
        key_from_passphrase("")


def test_parse_key_forms():
    h = KEY.hex()
    assert parse_key(h) == KEY
    assert parse_key("0x" + h.upper()) == KEY
    assert parse_key(":".join(h[i:i + 2] for i in range(0, 64, 2))) == KEY
    for bad in ("abc", h[:-2], "zz" * 32):
        with pytest.raises(SigningError):
            parse_key(bad)


def test_signature_matches_pymavlink_byte_for_byte():
    m, out = _pymav(KEY, link_id=3, ts=TS)
    m.heartbeat_send(6, 8, 0, 0, 4)
    ref = out.data
    assert ref[2] & 1 and len(ref) == 12 + ref[1] + 13

    plain, _ = _pymav()
    plain.heartbeat_send(6, 8, 0, 0, 4)
    ours = sign(plain.file.data, KEY, link_id=3, timestamp=TS, crc_extra=mav2.MAVLink_heartbeat_message.crc_extra)
    assert ours == ref
    # Without the CRC_EXTRA it is solved from the frame's own checksum.
    assert sign(plain.file.data, KEY, link_id=3, timestamp=TS) == ref
    assert verify(ref, KEY)
    assert not verify(ref, key_from_passphrase("wrong"))
    s = split(ref)
    assert (s.link_id, s.timestamp) == (3, TS)


def test_pymavlink_accepts_frames_we_sign():
    plain, _ = _pymav()
    plain.attitude_send(1000, 0.1, -0.2, 0.3, 0.0, 0.0, 0.0)
    frame = sign(plain.file.data, KEY, link_id=1, timestamp=TS,
                 crc_extra=mav2.MAVLink_attitude_message.crc_extra)
    rx, _ = _pymav(KEY, ts=TS - 10)
    got = rx.parse_buffer(frame)
    assert got and got[0].get_type() == "ATTITUDE"
    # A receiver with another key rejects it.
    rx2, _ = _pymav(key_from_passphrase("other"), ts=TS - 10)
    with pytest.raises(mav2.MAVError, match="Invalid signature"):
        rx2.parse_buffer(frame)


def test_sign_rejects_bad_input():
    plain, _ = _pymav()
    plain.heartbeat_send(6, 8, 0, 0, 4)
    f = plain.file.data
    with pytest.raises(SigningError):
        sign(f, b"short")
    with pytest.raises(SigningError):
        sign(b"\xfe" + f[1:], KEY)
    signed = sign(f, KEY, timestamp=1)
    with pytest.raises(SigningError):
        sign(signed, KEY)
    with pytest.raises(SigningError):
        sign(f, KEY, link_id=256)
    with pytest.raises(SigningError):
        sign(f, KEY, timestamp=1 << 48)


def test_setup_signing_frame_matches_pymavlink():
    m = setup_signing_message()
    assert crc_extra(m) == SETUP_SIGNING_CRC_EXTRA == mav2.MAVLink_setup_signing_message.crc_extra
    fr = setup_signing_frame(KEY, 1, 0, timestamp=TS, sysid=255, compid=190)
    ref, out = _pymav()
    ref.srcSystem, ref.srcComponent = 255, 190
    ref.setup_signing_send(1, 0, list(KEY), TS)
    assert fr.data == out.data


def test_timestamps():
    assert timestamp_now(1420070400) == 0
    assert timestamp_now(1420070401) == 100_000
    assert timestamp_to_unix(100_000) == 1420070401
    assert timestamp_now(0) == 0  # before 2015 clamps to 0


def test_checker_reports_bad_signatures_replays_and_unsigned(example):
    plain, _ = _pymav()
    frames = []
    for i in range(5):
        plain.file.data = b""
        plain.heartbeat_send(6, 8, 0, 0, 4)
        frames.append(plain.file.data)
    hb = mav2.MAVLink_heartbeat_message.crc_extra
    good = [sign(f, KEY, link_id=0, timestamp=TS + i, crc_extra=hb) for i, f in enumerate(frames)]
    other = sign(frames[0], key_from_passphrase("other"), timestamp=TS + 99, crc_extra=hb)
    c = SigningChecker(KEY)
    results = [c.add(f, 1, 1, 0) for f in good]
    results.append(c.add(good[2], 1, 1, 0))  # replayed
    results.append(c.add(other, 1, 1, 0))
    results.append(c.add(frames[0], 1, 1, 0))
    assert results == ["ok"] * 5 + ["replayed", "bad_signature", "unsigned"]
    s = c.summary()
    assert s["unsigned"] == 1
    (st,) = s["streams"]
    assert (st["valid"], st["replayed"], st["bad_signature"]) == (5, 1, 1)


def test_signed_custom_message_round_trip(example):
    m = example.messages[0]
    fr = encode(m, {}, sysid=7, compid=1)
    signed = sign(fr.data, KEY, link_id=2, timestamp=TS, crc_extra=crc_extra(m))
    assert verify(signed, KEY)
    assert split(signed).link_id == 2


def test_inspect_verifies_signatures(tmp_path, capsys):
    import json
    import struct
    from pathlib import Path

    from mavforge import cli
    from mavforge.inspector import Inspector, inspect_file
    from mavforge.xmlio import load_dialect

    fixture = Path(__file__).resolve().parent / "fixtures" / "mf_test.xml"
    d = load_dialect(fixture)
    m = d.messages[0]
    cx = crc_extra(m)
    other = key_from_passphrase("someone else")
    data = bytearray()
    t = 1_700_000_000_000_000
    frames = []
    for i in range(6):
        fr = encode(m, {}, seq=i, sysid=1, compid=1).data
        frames.append(sign(fr, KEY, link_id=0, timestamp=TS + i, crc_extra=cx))
    frames.append(frames[3])  # a replay
    frames.append(sign(encode(m, {}, seq=7).data, other, timestamp=TS + 50, crc_extra=cx))
    frames.append(encode(m, {}, seq=8).data)  # unsigned
    for f in frames:
        data += struct.pack(">Q", t) + f
        t += 100_000
    log = tmp_path / "signed.tlog"
    log.write_bytes(bytes(data))

    ins = Inspector(d, signing_key=KEY)
    inspect_file(ins, log, None)
    rep = ins.summary()
    codes = {f["code"] for f in rep["findings"]}
    assert {"SIGNATURE_OK", "SIGNATURE_REPLAY", "SIGNATURE_BAD", "UNSIGNED"} <= codes
    (st,) = rep["signing"]["streams"]
    assert (st["valid"], st["replayed"], st["bad_signature"]) == (6, 1, 1)

    # Without a key, signed frames are only noted.
    ins = Inspector(d)
    inspect_file(ins, log, None)
    assert "SIGNED" in {f["code"] for f in ins.summary()["findings"]}

    cli.main(["inspect", str(fixture), str(log), "--key", KEY.hex(), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert out["signing"]["unsigned"] == 1
    with pytest.raises(SystemExit):
        cli.main(["inspect", str(fixture), str(log), "--passphrase", "correct horse battery staple", "--strict"])


def test_signing_cli(capsys):
    from mavforge import cli
    cli.main(["signing", "key", "--passphrase", "correct horse battery staple"])
    assert capsys.readouterr().out.strip() == KEY.hex()
    cli.main(["signing", "key", "--json"])
    import json
    assert len(bytes.fromhex(json.loads(capsys.readouterr().out)["key"])) == 32
    cli.main(["signing", "setup", "--key", KEY.hex(), "--timestamp", str(TS), "--json"])
    got = json.loads(capsys.readouterr().out)
    assert bytes.fromhex(got["frame"]) == setup_signing_frame(KEY, 1, 0, timestamp=TS).data
    plain, _ = _pymav()
    plain.heartbeat_send(6, 8, 0, 0, 4)
    cli.main(["signing", "sign", plain.file.data.hex(), "--key", KEY.hex(), "--timestamp", "7"])
    signed = capsys.readouterr().out.strip()
    cli.main(["signing", "verify", signed, "--key", KEY.hex()])
    assert capsys.readouterr().out.startswith("valid")
    with pytest.raises(SystemExit):
        cli.main(["signing", "verify", signed, "--passphrase", "nope"])
    with pytest.raises(SystemExit):
        cli.main(["signing", "setup"])  # no key
