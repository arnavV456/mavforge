"""Cross-check against pymavlink, the reference implementation."""

import contextlib
import importlib.util
import io

import pytest
from pymavlink.generator import mavparse

from mavforge.codec import encode, sample_values
from mavforge.codegen import generate
from mavforge.crc import crc_extra
from mavforge.model import Dialect, Field, Message
from mavforge.wire import layout
from mavforge.xmlio import load_dialect, parse_dialect_string, to_xml


def test_crc_extra_and_layout_match_every_upstream_message(registry):
    checked = 0
    for name in registry.names():
        path = registry.directory / name
        with contextlib.redirect_stdout(io.StringIO()):
            ref = mavparse.MAVXML(str(path), mavparse.PROTOCOL_2_0)
        ours = {m.name: m for m in load_dialect(path).messages}
        for m in ref.message:
            o = ours[m.name]
            assert crc_extra(o) == m.crc_extra, m.name
            assert [(s.field.name, s.offset) for s in layout(o)] == \
                   [(f.name, f.wire_offset) for f in m.ordered_fields], m.name
            checked += 1
    assert checked > 300


def test_upstream_files_round_trip(registry):
    for name in registry.names():
        d = load_dialect(registry.directory / name)
        assert parse_dialect_string(to_xml(d), d.name).to_dict() == d.to_dict(), name


def _pymavlink_module(d, registry, tmp_path):
    generate(d, registry, ["Python"], tmp_path)
    spec = importlib.util.spec_from_file_location(d.name, tmp_path / "python" / f"{d.name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pm_kwargs(vals):
    return {k: (v.encode() if isinstance(v, str) else v) for k, v in vals.items()}


@pytest.mark.parametrize("seq,sysid,compid", [(0, 1, 1), (200, 255, 190)])
def test_encoding_matches_pymavlink(example, registry, tmp_path, seq, sysid, compid):
    mod = _pymavlink_module(example, registry, tmp_path)
    m = example.message_by_name("DRONE_HEALTH")
    vals = sample_values(m, {e.name: e for e in example.enums})
    mav = mod.MAVLink(None, srcSystem=sysid, srcComponent=compid)
    mav.seq = seq
    ref = mod.MAVLink_drone_health_message(**_pm_kwargs(vals)).pack(mav)
    assert encode(m, vals, seq=seq, sysid=sysid, compid=compid).data == ref


def test_v1_and_arrays_match_pymavlink(registry, tmp_path):
    d = Dialect("arr_test", messages=[Message(200, "ARR_TEST", "arrays", [
        Field("q", "float[4]"), Field("label", "char[10]"), Field("counts", "int16_t[3]"),
        Field("flag", "uint8_t"), Field("big", "uint64_t"), Field("v", "uint8_t_mavlink_version"),
    ])], version=3)
    mod = _pymavlink_module(d, None, tmp_path)
    m = d.messages[0]
    vals = {"q": [1.0, -2.5, 3.25, 0.0], "label": "hello", "counts": [-1, 2, 300], "flag": 7, "big": 2**40 + 5}
    for v1 in (False, True):
        mav = mod.MAVLink(None, srcSystem=3, srcComponent=4, use_native=False)
        if v1:
            mav.WIRE_PROTOCOL_VERSION = "1.0"
            mav.protocol_marker = 254
            mav.mavlink20 = lambda: False  # noqa: E731
        ref = mod.MAVLink_arr_test_message(q=vals["q"], label=b"hello", counts=vals["counts"],
                                           flag=7, big=vals["big"], v=3).pack(mav, force_mavlink1=v1)
        ours = encode(m, vals, version=1 if v1 else 2, sysid=3, compid=4, mavlink_version=3).data
        assert ours == ref, "v1" if v1 else "v2"
