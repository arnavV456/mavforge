"""Property-based tests: random messages checked against pymavlink, the reference.

For each generated message:
- CRC_EXTRA and wire offsets equal pymavlink's parser (mavparse);
- encoded frames are byte-identical to pymavlink's generated Python (MAVLink 2,
  and MAVLink 1 when the id fits);
- decode(encode(values)) gives the values back;
- the XML writer and reader round-trip the message exactly.

Runs a modest number of examples by default; set MAVFORGE_HYPOTHESIS=thorough for
hundreds more.
"""

import contextlib
import importlib.util
import io
import math
import os
import struct
import tempfile
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pymavlink.generator import mavparse

from mavforge.codec import decode, encode
from mavforge.codegen import generate
from mavforge.crc import crc_extra
from mavforge.model import Dialect, Field, Message
from mavforge.types import parse_type
from mavforge.validate import RESERVED
from mavforge.wire import layout, payload_length
from mavforge.xmlio import parse_dialect_string, to_xml

THOROUGH = os.environ.get("MAVFORGE_HYPOTHESIS") == "thorough"
SETTINGS = settings(max_examples=400 if THOROUGH else 25, deadline=None,
                    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])

SCALARS = ["uint8_t", "int8_t", "uint16_t", "int16_t", "uint32_t", "int32_t",
           "uint64_t", "int64_t", "float", "double"]
RANGES = {"uint8_t": (0, 255), "int8_t": (-128, 127), "uint16_t": (0, 65535), "int16_t": (-32768, 32767),
          "uint32_t": (0, 2**32 - 1), "int32_t": (-2**31, 2**31 - 1),
          "uint64_t": (0, 2**64 - 1), "int64_t": (-2**63, 2**63 - 1)}

names = st.from_regex(r"[a-z][a-z0-9_]{0,11}", fullmatch=True).filter(lambda n: n not in RESERVED)
field_types = st.one_of(
    st.sampled_from(SCALARS),
    st.builds(lambda t, n: f"{t}[{n}]", st.sampled_from(SCALARS), st.integers(1, 12)),
    st.builds(lambda n: f"char[{n}]", st.integers(1, 24)),
)


@st.composite
def messages(draw, allow_v1=True):
    n_base = draw(st.integers(1, 10))
    n_ext = draw(st.integers(0, 3))
    fnames = draw(st.lists(names, min_size=n_base + n_ext, max_size=n_base + n_ext, unique=True))
    fields = [Field(fnames[i], draw(field_types)) for i in range(n_base)]
    fields += [Field(fnames[n_base + i], draw(field_types), extension=True) for i in range(n_ext)]
    mid = draw(st.integers(1, 255) if (allow_v1 and draw(st.booleans())) else st.integers(256, 2**24 - 1))
    name = "MSG_" + draw(st.from_regex(r"[A-Z][A-Z0-9_]{0,10}", fullmatch=True))
    m = Message(mid, name, "Generated.", fields)
    # MAVLink caps the payload at 255 bytes
    while payload_length(m) > 255:
        m.fields.pop()
    return m


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def value_for(draw, ftype):
    t = parse_type(ftype)
    def scalar(base):
        if base == "float":
            return draw(st.floats(allow_nan=False, allow_infinity=False, width=32))
        if base == "double":
            return draw(st.floats(allow_nan=False, allow_infinity=False))
        lo, hi = RANGES[base]
        return draw(st.integers(lo, hi))
    if t.base == "char":
        return draw(st.text(st.characters(min_codepoint=32, max_codepoint=126), max_size=t.array_length))
    if t.array_length:
        return [scalar(t.base) for _ in range(t.array_length)]
    return scalar(t.base)


@st.composite
def message_and_values(draw, allow_v1=True):
    m = draw(messages(allow_v1))
    return m, {f.name: value_for(draw, f.type) for f in m.fields}


def _mavparse(d: Dialect):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / f"{d.name}.xml"
        p.write_text(to_xml(d))
        with contextlib.redirect_stdout(io.StringIO()):
            return mavparse.MAVXML(str(p), mavparse.PROTOCOL_2_0)


def _pymavlink(d: Dialect):
    with tempfile.TemporaryDirectory() as tmp:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            generate(d, None, ["Python"], Path(tmp))
        spec = importlib.util.spec_from_file_location(d.name, Path(tmp) / "python" / f"{d.name}.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


@SETTINGS
@given(messages())
def test_crc_extra_and_layout_match_mavparse(m):
    ref = _mavparse(Dialect("prop", messages=[m])).message[0]
    assert crc_extra(m) == ref.crc_extra
    assert [(s.field.name, s.offset) for s in layout(m)] == [(f.name, f.wire_offset) for f in ref.ordered_fields]
    assert payload_length(m) == ref.wire_length
    assert payload_length(m, include_extensions=False) == ref.wire_min_length


@SETTINGS
@given(message_and_values(), st.integers(0, 255), st.integers(1, 255), st.integers(0, 255))
def test_frames_match_pymavlink(mv, seq, sysid, compid):
    m, vals = mv
    mod = _pymavlink(Dialect("prop", messages=[m]))
    cls = getattr(mod, f"MAVLink_{m.name.lower()}_message")
    kwargs = {k: (v.encode() if isinstance(v, str) else v) for k, v in vals.items()}
    # MAVLink 1 frames are compared only for messages without extension fields:
    # pymavlink's force_mavlink1 keeps extensions in the payload, while the C library
    # (what ArduPilot and PX4 run) drops them, as MAVForge does. That case is checked
    # against the C library in test_reference.py.
    versions = [2] + ([1] if m.id < 256 and not m.extension_fields else [])
    for v in versions:
        mav = mod.MAVLink(None, srcSystem=sysid, srcComponent=compid, use_native=False)
        mav.seq = seq
        ref = cls(**kwargs).pack(mav, force_mavlink1=(v == 1))
        ours = encode(m, vals, version=v, seq=seq, sysid=sysid, compid=compid).data
        assert ours == ref, f"MAVLink {v}"
    if m.id < 256 and m.extension_fields:
        v1 = encode(m, vals, version=1, seq=seq, sysid=sysid, compid=compid).data
        assert v1[1] == payload_length(m, include_extensions=False)


@SETTINGS
@given(message_and_values())
def test_decode_inverts_encode(mv):
    m, vals = mv
    for v in [2] + ([1] if m.id < 256 else []):
        frame = encode(m, vals, version=v).data
        out = decode(frame, {m.id: m})
        assert out["crc_ok"] is True and out["known"] is True
        got = out["fields"]
        for f in m.fields:
            if v == 1 and f.extension:
                continue  # not sent over MAVLink 1
            want, have = vals[f.name], got[f.name]
            if isinstance(want, float):
                assert have == want or (math.isnan(want) and math.isnan(have))
            else:
                assert have == want, f.name


@SETTINGS
@given(st.lists(messages(), min_size=1, max_size=4))
def test_xml_round_trip(msgs):
    seen, uniq = set(), []
    for i, m in enumerate(msgs):
        if m.id in seen or m.name in {x.name for x in uniq}:
            continue
        seen.add(m.id)
        uniq.append(m)
    d = Dialect("prop", messages=uniq, version=3)
    assert parse_dialect_string(to_xml(d), "prop").to_dict() == d.to_dict()
