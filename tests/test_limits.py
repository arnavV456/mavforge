"""Exact protocol limits, and behaviour at scale."""

import time

import pytest

from mavforge.codec import decode, encode
from mavforge.diff import diff, verdict
from mavforge.model import Dialect, Enum, EnumEntry, Field, Message
from mavforge.validate import validate
from mavforge.wire import payload_length


def codes(d, registry=None):
    return {x.code for x in validate(d, registry) if x.severity == "error"}


def one(fields, mid=43300):
    return Dialect("lim", messages=[Message(mid, "LIM", "Limits.", fields)])


def test_payload_255_ok_256_rejected():
    ok = one([Field("a", "uint8_t[255]")])
    assert payload_length(ok.messages[0]) == 255 and "MSG_PAYLOAD_TOO_LONG" not in codes(ok)
    over = one([Field("a", "uint8_t[255]"), Field("b", "uint8_t")])
    assert codes(over), "a 256-byte payload must be an error"


def test_64_fields_ok_65_rejected():
    assert "MSG_TOO_MANY_FIELDS" not in codes(one([Field(f"f{i}", "uint8_t") for i in range(64)]))
    assert "MSG_TOO_MANY_FIELDS" in codes(one([Field(f"f{i}", "uint8_t") for i in range(65)]))


def test_message_id_range():
    assert "MSG_ID_RANGE" not in codes(one([Field("a", "uint8_t")], mid=2**24 - 1))
    assert "MSG_ID_RANGE" in codes(one([Field("a", "uint8_t")], mid=2**24))
    assert "MSG_ID_RANGE" in codes(one([Field("a", "uint8_t")], mid=-1))


def test_max_payload_and_max_id_round_trip():
    m = Message(2**24 - 1, "BIG", "Big.", [Field("a", "uint8_t[200]"), Field("b", "double[6]"), Field("c", "char[7]")])
    assert payload_length(m) == 255
    vals = {"a": list(range(200)), "b": [1.5, -2.25, 3e300, -4e-300, 0.0, 7.0], "c": "abcdefg"}
    frame = encode(m, vals).data
    assert len(frame) == 10 + 255 + 2
    out = decode(frame, {m.id: m})
    assert out["crc_ok"] and out["msgid"] == 2**24 - 1 and out["fields"] == vals


def test_char_array_exactly_full_and_overflow():
    m = Message(43301, "TXT", "t", [Field("s", "char[5]")])
    assert decode(encode(m, {"s": "abcde"}).data, {m.id: m})["fields"]["s"] == "abcde"
    from mavforge.codec import EncodeError
    with pytest.raises((EncodeError, ValueError)):
        encode(m, {"s": "abcdef"})


def test_array_length_limits():
    assert codes(one([Field("a", "uint8_t[0]")]))
    assert codes(one([Field("a", "uint8_t[256]")]))


def test_large_dialect_is_fast(registry):
    """400 messages and 30 enums of 100 entries: validation and diff stay interactive."""
    msgs = [Message(43000 + i, f"M{i:03d}", "Generated.", [Field(f"f{j}", ("uint8_t", "float", "int16_t[2]")[j % 3])
                                                         for j in range(20)]) for i in range(400)]
    enums = [Enum(f"E{k}", "e", entries=[EnumEntry(f"E{k}_V{v}", v, "v") for v in range(100)]) for k in range(30)]
    d = Dialect("big", includes=["common.xml"], messages=msgs, enums=enums)
    t = time.perf_counter()
    diags = validate(d, registry)
    t_validate = time.perf_counter() - t
    assert not [x for x in diags if x.severity == "error"], [x.message for x in diags if x.severity == "error"][:3]
    import copy
    d2 = copy.deepcopy(d)
    d2.messages[7].fields[3].name = "renamed"
    t = time.perf_counter()
    ch = diff(d, d2)
    t_diff = time.perf_counter() - t
    assert verdict(ch) == "breaking"
    assert t_validate < 5 and t_diff < 2, (t_validate, t_diff)
