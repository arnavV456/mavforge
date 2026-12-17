import pytest

from mavforge.codec import DecodeError, EncodeError, decode, encode, sample_values
from mavforge.model import Field, Message


def msg(*fields, mid=43100):
    return Message(mid, "T", "t", list(fields))


def test_round_trip(example):
    m = example.message_by_name("DRONE_HEALTH")
    vals = sample_values(m)
    out = decode(encode(m, vals).data, {m.id: m})
    assert out["crc_ok"] and out["name"] == "DRONE_HEALTH"
    for k, v in vals.items():
        assert out["fields"][k] == pytest.approx(v)


def test_v2_truncates_trailing_zeros_but_keeps_one_byte():
    m = msg(Field("a", "uint32_t"), Field("b", "uint8_t"))
    fr = encode(m, {})
    assert fr.payload_full == 5 and fr.payload_sent == 1
    assert decode(fr.data, {m.id: m})["fields"] == {"a": 0, "b": 0}


def test_extensions_not_sent_over_v1():
    m = msg(Field("a", "uint8_t"), Field("ext", "uint32_t", extension=True), mid=10)
    fr = encode(m, {"a": 1, "ext": 99}, version=1)
    assert fr.data[1] == 1  # payload length: base field only


def test_v1_rejects_large_ids():
    with pytest.raises(EncodeError, match="MAVLink 2"):
        encode(msg(Field("a", "uint8_t")), {}, version=1)


@pytest.mark.parametrize("field,value", [("uint8_t", 256), ("int8_t", -129), ("uint16_t", -1), ("char[3]", "toolong")])
def test_range_errors(field, value):
    with pytest.raises(EncodeError):
        encode(msg(Field("x", field)), {"x": value})


def test_corrupted_frame_fails_crc():
    m = msg(Field("a", "float"))
    data = bytearray(encode(m, {"a": 1.5}).data)
    data[-3] ^= 0xFF
    assert decode(bytes(data), {m.id: m})["crc_ok"] is False


def test_decode_errors():
    with pytest.raises(DecodeError):
        decode(b"\x00\x01", {})
    with pytest.raises(DecodeError):
        decode(b"\xfd\x05\x00\x00\x00\x01\x01\x00\x00\x00", {})


def test_segments_cover_frame(example):
    m = example.message_by_name("DRONE_HEALTH")
    fr = encode(m, sample_values(m))
    covered = sorted(i for s in fr.segments for i in range(s.start, s.end))
    assert covered == list(range(len(fr.data)))


def test_decode_follows_an_edited_message():
    """The unpack layout is cached; editing a message (as the studio does) must not reuse it."""
    from mavforge.codec import decode, encode
    from mavforge.model import Field, Message
    m = Message(43000, "EDIT_ME", "", [Field("a", "uint8_t"), Field("b", "uint16_t")])
    f = encode(m, {"a": 1, "b": 2})
    assert decode(f.data, {m.id: m})["fields"] == {"a": 1, "b": 2}
    m.fields[1].type = "uint32_t"
    f = encode(m, {"a": 1, "b": 70000})
    assert decode(f.data, {m.id: m})["fields"] == {"a": 1, "b": 70000}
