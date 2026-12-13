"""MAV_CMD designer: command validation, entry attributes, and COMMAND_LONG/INT encoding."""

import json
import math
from pathlib import Path

import pytest
from pymavlink.dialects.v20 import common as mav2

from mavforge import cli
from mavforge.command import (COMMAND_INT, COMMAND_LONG, CommandError, commands, describe,
                              encode_command, fill, find, _enums)
from mavforge.crc import crc_extra
from mavforge.model import Dialect, Enum, EnumEntry
from mavforge.validate import validate
from mavforge.xmlio import load_dialect, parse_dialect_string, to_xml

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "mf_test.xml"


def _dialect(params, extra=None, value=43150, includes=None):
    return Dialect("cmds", includes=includes or [], enums=[Enum("MAV_CMD", entries=[
        EnumEntry("MAV_CMD_TEST", value, "A test command.", params, extra or {})])])


def _codes(d, registry=None):
    return {x.code: x.severity for x in validate(d, registry)}


def test_reference_crc_extras():
    assert crc_extra(COMMAND_LONG) == mav2.MAVLink_command_long_message.crc_extra
    assert crc_extra(COMMAND_INT) == mav2.MAVLink_command_int_message.crc_extra


def test_command_long_decodes_in_pymavlink():
    d = load_dialect(FIXTURE)
    c = find(d, None, "mf_set_gain")
    fr = encode_command(c, fill(c, {"gain": "6.5", "param2": 2}), target_system=3, target_component=4)
    msg = mav2.MAVLink(None).decode(bytearray(fr.data))
    assert msg.get_type() == "COMMAND_LONG"
    assert (msg.target_system, msg.target_component, msg.command) == (3, 4, 43150)
    assert (msg.param1, msg.param2, msg.param3) == (6.5, 2.0, 0.0)


def test_command_int_decodes_in_pymavlink(registry):
    d = load_dialect(FIXTURE)
    c = find(d, registry, "NAV_WAYPOINT")
    assert c.source == "include:common.xml" and c.flag("hasLocation") and c.flag("isDestination")
    vals = fill(c, {"5": 473977418, "6": "85455939", "7": 50})
    fr = encode_command(c, vals, use_int=True, frame=6)
    msg = mav2.MAVLink(None).decode(bytearray(fr.data))
    assert msg.get_type() == "COMMAND_INT"
    assert (msg.x, msg.y, msg.z, msg.frame, msg.command) == (473977418, 85455939, 50.0, 6, 16)
    with pytest.raises(CommandError):
        encode_command(c, fill(c, {"5": 47.5}), use_int=True)


def test_fill_by_label_index_enum_range_and_default(registry):
    d = _dialect([
        {"index": "1", "label": "Gain", "minValue": "0", "maxValue": "20", "description": ""},
        {"index": "2", "label": "Mode", "enum": "MAV_FRAME", "description": ""},
        {"index": "3", "label": "Spare", "default": "NaN", "description": ""},
        {"index": "4", "default": "7", "description": ""},
    ], includes=["common.xml"])
    c = find(d, registry, "TEST")
    enums = _enums(d, registry)
    v = fill(c, {"gain": 3, "Mode": "GLOBAL_RELATIVE_ALT"}, enums)
    assert v[0] == 3 and v[1] == 3.0  # MAV_FRAME_GLOBAL_RELATIVE_ALT = 3
    assert math.isnan(v[2]) and v[3] == 7 and v[4:] == [0.0, 0.0, 0.0]
    assert fill(c, {"param2": "MAV_FRAME_LOCAL_NED"}, enums)[1] == 1.0
    for bad in ({"gain": 21}, {"gain": -1}, {"mode": "NOPE"}, {"8": 1}, {"nosuch": 1}, {"gain": "x"}):
        with pytest.raises(CommandError):
            fill(c, bad, enums)
    with pytest.raises(CommandError):
        fill(c, {"1": 1, "gain": 2})  # the same param twice
    with pytest.raises(CommandError):
        find(d, registry, "MAV_CMD_NOT_THERE")


def test_commands_lists_own_first(registry):
    d = load_dialect(FIXTURE)
    cs = commands(d, registry)
    assert cs[0].name == "MAV_CMD_MF_SET_GAIN" and cs[0].source == "dialect"
    assert any(c.name == "MAV_CMD_NAV_WAYPOINT" for c in cs)
    info = describe(cs[0])
    assert [p["label"] for p in info["params"]] == ["Gain", "Channel"]


def test_entry_attributes_round_trip(registry):
    d = load_dialect(registry.directory / "common.xml")
    wp = next(x for e in d.enums if e.name == "MAV_CMD" for x in e.entries if x.name == "MAV_CMD_NAV_WAYPOINT")
    assert wp.extra.get("hasLocation") == "true" and wp.extra.get("isDestination") == "true"
    again = parse_dialect_string(to_xml(d), "common")
    assert again.to_dict() == d.to_dict()
    # Through the studio's JSON as well.
    assert Dialect.from_dict(d.to_dict()).to_dict() == d.to_dict()


@pytest.mark.parametrize("bad", [
    {"extra": {'q="1" z': "2"}},
])
def test_attribute_names_cannot_inject_xml(bad):
    with pytest.raises(ValueError):
        Dialect.from_dict({"name": "x", "messages": [
            {"id": 50000, "name": "M", "fields": [{"name": "a", "type": "uint8_t", **bad}]}]})
    with pytest.raises(ValueError):
        Dialect.from_dict({"name": "x", "enums": [{"name": "MAV_CMD", "entries": [
            {"name": "MAV_CMD_X", "value": 1, "params": [{"index": "1", 'label="a" onload': "b"}]}]}]})
    with pytest.raises(ValueError):
        Dialect.from_dict({"name": "x", "enums": [{"name": "MAV_CMD", "entries": [
            {"name": "MAV_CMD_X", "value": 1, "extra": {"onload": "x"}}]}]})
    with pytest.raises(ValueError):
        Dialect.from_dict({"name": "x", "messages": [
            {"id": 50000, "name": "M", "deprecated": {"a b": "c"}, "fields": []}]})


def test_validator_command_checks():
    ok = _dialect([{"index": "1", "label": "Gain", "units": "m", "minValue": "0", "maxValue": "5",
                    "default": "1", "description": ""}])
    assert not [c for c in _codes(ok) if c.startswith("CMD_")]
    cases = [
        (_dialect([], value=70000), "CMD_ID_RANGE", "error"),
        (_dialect([{"index": "0"}]), "CMD_PARAM_INDEX", "error"),
        (_dialect([{"index": "8"}]), "CMD_PARAM_INDEX", "error"),
        (_dialect([{"index": "x"}]), "CMD_PARAM_INDEX", "error"),
        (_dialect([{"index": "1", "label": "a"}, {"index": "1", "label": "b"}]), "CMD_PARAM_DUPLICATE", "error"),
        (_dialect([{"index": "1", "minValue": "low"}]), "CMD_PARAM_NUMBER", "error"),
        (_dialect([{"index": "1", "decimalPlaces": "-1"}]), "CMD_PARAM_NUMBER", "error"),
        (_dialect([{"index": "1", "minValue": "5", "maxValue": "1"}]), "CMD_PARAM_RANGE", "error"),
        (_dialect([{"index": "1", "maxValue": "1", "default": "3"}]), "CMD_PARAM_DEFAULT", "warning"),
        (_dialect([{"index": "1", "units": "furlongs"}]), "UNITS_UNKNOWN", "warning"),
        (_dialect([{"index": "1", "enum": "NO_SUCH_ENUM"}]), "CMD_PARAM_ENUM", "warning"),
        (_dialect([{"index": "1", "reserved": "maybe"}]), "CMD_ATTRIBUTE", "error"),
        (_dialect([], extra={"hasLocation": "yes"}), "CMD_ATTRIBUTE", "error"),
        (_dialect([], extra={"isDestination": "true"}), "CMD_DESTINATION", "warning"),
        (_dialect([{"index": "1"}]), "CMD_PARAM_LABELS", "info"),
    ]
    for d, code, sev in cases:
        got = _codes(d)
        assert got.get(code) == sev, (code, got)


def test_upstream_commands_have_no_errors(registry):
    for d in registry.all_dialects:
        errs = [x for x in validate(d, registry) if x.code.startswith("CMD_") and x.severity != "info"]
        assert not errs, (d.name, errs[:3])


def test_cli(capsys, tmp_path):
    cli.main(["command", str(FIXTURE), "--list"])
    out = capsys.readouterr().out
    assert "MAV_CMD_MF_SET_GAIN" in out and "param1: Gain dB" in out
    cli.main(["command", str(FIXTURE), "MF_SET_GAIN", "-p", "gain=2", "--json"])
    got = json.loads(capsys.readouterr().out)
    assert got["message"] == "COMMAND_LONG" and got["params"][0] == 2
    assert mav2.MAVLink(None).decode(bytearray(bytes.fromhex(got["frame"]))).param1 == 2
    cli.main(["command", str(FIXTURE), "MF_SET_GAIN", "-p", "gain=2", "--passphrase", "k", "--json"])
    signed = bytes.fromhex(json.loads(capsys.readouterr().out)["frame"])
    from mavforge.signing import key_from_passphrase, verify
    assert verify(signed, key_from_passphrase("k"))
    for bad in (["-p", "gain"], ["-p", "nosuch=1"], ["--target", "x"]):
        with pytest.raises(SystemExit):
            cli.main(["command", str(FIXTURE), "MF_SET_GAIN", *bad])
