"""`mavforge demo`: the made-up log really shows what it says it shows."""

import json

from mavforge import cli
from mavforge.crc import crc_extra
from mavforge.demo import ATTITUDE, HEARTBEAT, build_log
from mavforge.inspector import Inspector, inspect_bytes, read_tlog
from mavforge.registry import Registry
from mavforge.xmlio import parse_dialect_string
from mavforge.demo import example_dialect_text


def test_inline_definitions_match_common():
    assert crc_extra(HEARTBEAT) == 50 and crc_extra(ATTITUDE) == 39
    reg = Registry()
    if reg.available:
        by_id = reg.messages_by_id(reg.closure(["common.xml"]))
        for m in (HEARTBEAT, ATTITUDE):
            assert crc_extra(by_id[m.id][0][1]) == crc_extra(m)


def test_log_is_deterministic_and_a_valid_tlog():
    log = build_log()
    assert log == build_log()
    frames, noise = read_tlog(log, {})
    assert noise == 0 and len(frames) > 200


def test_demo_finding():
    ins = Inspector(parse_dialect_string(example_dialect_text(), "drone_health"), Registry())
    inspect_bytes(ins, build_log(), "demo.tlog")
    rep = ins.summary()
    row = next(r for r in rep["messages"] if r["name"] == "DRONE_HEALTH")
    assert row["frames"] == 40
    text = json.dumps(rep)
    assert "128" in text  # the old definition's CRC_EXTRA


def test_cli_demo_and_save(tmp_path, capsys):
    out = tmp_path / "demo.tlog"
    cli.main(["demo", "--save", str(out)])
    text = capsys.readouterr().out
    assert "DROPPED: checksum (definition differs)" in text and "the sender's CRC_EXTRA is 128" in text
    assert out.read_bytes() == build_log()
