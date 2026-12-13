"""mavforge budget: link capacity, frame sizes and measured logs."""

import json
import struct
from pathlib import Path

import pytest

from mavforge import cli
from mavforge.budget import (BudgetError, Catalogue, capacity, format_budget, frame_size, measure,
                             parse_rates, plan)
from mavforge.codec import encode, sample_values
from mavforge.model import Dialect, Field, Message
from mavforge.signing import key_from_passphrase, sign
from mavforge.crc import crc_extra
from mavforge.xmlio import load_dialect

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "drone_health.xml"
FIXTURE = ROOT / "tests" / "fixtures" / "mf_test.xml"


def _msg(mid=50000, payload=20):
    return Message(mid, "M", fields=[Field("a", f"uint8_t[{payload}]")])


def test_capacity():
    assert capacity(baud=57600).bytes_per_s == 5760
    assert capacity(bytes_per_s=1000, efficiency=0.5).bytes_per_s == 500
    for kw in ({}, {"baud": 1, "bytes_per_s": 1}, {"baud": 0}, {"bytes_per_s": -1},
               {"baud": 9600, "efficiency": 0}, {"baud": 9600, "efficiency": 1.5}):
        with pytest.raises(BudgetError):
            capacity(**kw)


def test_frame_sizes():
    m = _msg(payload=20)
    assert frame_size(m) == 12 + 20
    assert frame_size(m, signed=True) == 12 + 20 + 13
    small = _msg(mid=200, payload=20)
    assert frame_size(small, v1=True) == 8 + 20
    with pytest.raises(BudgetError):
        frame_size(m, v1=True)  # ID above 255
    with pytest.raises(BudgetError):
        frame_size(small, v1=True, signed=True)


def test_frame_size_matches_the_encoder_for_a_full_payload(example):
    for m in example.messages:
        vals = sample_values(m)
        fr = encode(m, vals)
        if fr.payload_sent == fr.payload_full:
            assert len(fr.data) == frame_size(m)
        assert len(fr.data) <= frame_size(m)


def test_plan_totals_and_verdicts():
    m1, m2 = _msg(1, 28), _msg(2, 8)
    cap = capacity(bytes_per_s=1000)
    rep = plan([(m1, "dialect", 10), (m2, "dialect", 5)], cap)
    assert rep["total_bytes_per_s"] == 40 * 10 + 20 * 5
    assert rep["utilisation"] == 0.5 and rep["verdict"] == "ok"
    assert [r["msgid"] for r in rep["messages"]] == [1, 2]  # largest first
    # max rate keeps 20% headroom: 800 - 100 = 700 B/s for m1 -> 17.5 Hz
    assert rep["messages"][0]["max_rate_hz"] == pytest.approx(700 / 40)
    assert plan([(m1, "d", 22)], cap)["verdict"] == "tight"
    over = plan([(m1, "d", 30)], cap)
    assert over["verdict"] == "over" and over["scale_to_fit"] == pytest.approx(800 / 1200)
    with pytest.raises(BudgetError):
        plan([(m1, "d", 1), (m1, "d", 2)], cap)
    with pytest.raises(BudgetError):
        plan([(m1, "d", 1)], cap, headroom=1)
    text = format_budget(over)
    assert "Does not fit" in text and "0.67" in text


def test_parse_rates():
    assert parse_rates(["ATTITUDE=10", " gps_raw_int = 2.5 "]) == [("ATTITUDE", 10.0), ("gps_raw_int", 2.5)]
    for bad in ("ATTITUDE", "=5", "ATTITUDE=x", "ATTITUDE=0", "ATTITUDE=-1"):
        with pytest.raises(BudgetError):
            parse_rates([bad])


def test_catalogue_prefers_the_dialect(registry, example):
    cat = Catalogue(example, registry)
    m, src = cat.find("drone_health")
    assert src == "dialect" and m.name == "DRONE_HEALTH"
    assert cat.find("ATTITUDE")[1] == "include:common.xml"
    assert cat.find("30")[0].name == "ATTITUDE"
    with pytest.raises(BudgetError):
        cat.find("NO_SUCH_MESSAGE")
    # Upstream messages outside the includes are still found.
    assert Catalogue(Dialect("x"), registry).find("ATTITUDE")[1].startswith("upstream:")


def _log(tmp_path, signed=False):
    d = load_dialect(FIXTURE)
    m = d.messages[0]
    key = key_from_passphrase("k")
    data, t = bytearray(), 1_700_000_000_000_000
    sizes = []
    for i in range(11):  # 11 frames over 1 s -> 10 intervals
        fr = encode(m, sample_values(m), seq=i).data
        if signed:
            fr = sign(fr, key, timestamp=i + 1, crc_extra=crc_extra(m))
        sizes.append(len(fr))
        data += struct.pack(">Q", t) + fr
        t += 100_000
    p = tmp_path / "x.tlog"
    p.write_bytes(bytes(data))
    return d, p, sizes


@pytest.mark.parametrize("signed", [False, True])
def test_measure_uses_real_frame_sizes(tmp_path, signed):
    d, p, sizes = _log(tmp_path, signed)
    rep = measure(p, d, None, capacity(bytes_per_s=1000))
    (row,) = rep["messages"]
    assert rep["duration_s"] == pytest.approx(1.0)
    assert row["frames"] == 11 and row["rate_hz"] == pytest.approx(11.0)
    assert row["bytes_per_s"] == pytest.approx(sum(sizes))
    assert row["frame_bytes"] == pytest.approx(sum(sizes) / 11)
    assert measure(p, d, None, capacity(bytes_per_s=1000), sysid=9)["messages"] == []


def test_measure_needs_timestamps(tmp_path):
    d = load_dialect(FIXTURE)
    p = tmp_path / "raw.bin"
    p.write_bytes(encode(d.messages[0], {}).data * 3)
    with pytest.raises(BudgetError):
        measure(p, d, None, capacity(baud=57600))


def test_cli(tmp_path, capsys):
    cli.main(["budget", str(EXAMPLE), "--baud", "57600", "--rate", "DRONE_HEALTH=5", "--json"])
    rep = json.loads(capsys.readouterr().out)
    assert rep["verdict"] == "ok" and rep["messages"][0]["name"] == "DRONE_HEALTH"
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps({"DRONE_HEALTH": 2000}))
    with pytest.raises(SystemExit):
        cli.main(["budget", str(EXAMPLE), "--baud", "9600", "--plan", str(plan_file), "--strict"])
    assert "Does not fit" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["budget", str(EXAMPLE), "--baud", "9600"])  # no rates
    plan_file.write_text("[1, 2]")
    with pytest.raises(SystemExit):
        cli.main(["budget", str(EXAMPLE), "--baud", "9600", "--plan", str(plan_file)])
    d, log, _ = _log(tmp_path)
    cli.main(["budget", str(FIXTURE), "--from-log", str(log), "--bytes-per-sec", "500"])
    assert "Measured from a log: 11 frames" in capsys.readouterr().out
