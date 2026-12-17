"""Error paths a new user hits first: they must say what is wrong, not something else."""

import json

import pytest

from mavforge import cli
from mavforge.doctor import run_doctor
from test_doctor import FakeHost, make_root


def test_new_does_not_overwrite(tmp_path, capsys):
    out = tmp_path / "d.xml"
    cli.main(["new", "d", "--message", "A_MSG", "--no-include", "-o", str(out)])
    out.write_text(out.read_text() + "<!-- my edits -->")
    with pytest.raises(SystemExit) as e:
        cli.main(["new", "d", "--message", "B_MSG", "--no-include", "-o", str(out)])
    assert "already exists" in str(e.value.code)
    assert "my edits" in out.read_text()
    cli.main(["new", "d", "--message", "B_MSG", "--no-include", "-o", str(out), "--force"])
    assert "B_MSG" in out.read_text() and "my edits" not in out.read_text()


def test_decode_names_the_senders_crc_extra(tmp_path, capsys):
    mine = tmp_path / "mine.xml"
    cli.main(["new", "d", "--message", "GAS_SENSOR", "--no-include", "--id", "43000", "-o", str(mine)])
    theirs = tmp_path / "theirs.xml"
    theirs.write_text(mine.read_text().replace('name="time_usec"', 'name="time_us"'))
    capsys.readouterr()
    cli.main(["simulate", str(theirs), "GAS_SENSOR", "--sample"])
    frame = capsys.readouterr().out.splitlines()[0]
    cli.main(["info", str(theirs)])
    their_cx = int(capsys.readouterr().out.split("crc_extra=")[1].split()[0])
    cli.main(["decode", str(mine), frame])
    cap = capsys.readouterr()
    res = json.loads(cap.out)
    assert res["crc_ok"] is False and res["sender_crc_extra"] == [their_cx]
    assert "would drop this frame" in cap.err and f"fits CRC_EXTRA {their_cx}" in cap.err


def test_decode_damaged_frame(tmp_path, capsys):
    mine = tmp_path / "mine.xml"
    cli.main(["new", "d", "--message", "GAS_SENSOR", "--no-include", "--id", "43000", "-o", str(mine)])
    capsys.readouterr()
    cli.main(["simulate", str(mine), "GAS_SENSOR", "--sample"])
    frame = bytes.fromhex(capsys.readouterr().out.splitlines()[0].replace(" ", ""))
    # flip checksum bits until no CRC_EXTRA can explain it
    from mavforge.inspector import _frame_at
    for flip in range(1, 1 << 16):
        bad = frame[:-2] + ((int.from_bytes(frame[-2:], "little") ^ flip).to_bytes(2, "little"))
        if not _frame_at(bad, 0)[0].matching_extras():
            break
    cli.main(["decode", str(mine), bad.hex()])
    assert "so the frame is damaged" in capsys.readouterr().err


def test_inspect_missing_file(tmp_path):
    d = tmp_path / "d.xml"
    cli.main(["new", "d", "--no-include", "-o", str(d)])
    with pytest.raises(SystemExit) as e:
        cli.main(["inspect", str(d), str(tmp_path / "flight.tlog")])
    assert "no such file" in str(e.value.code)


def test_doctor_port_that_does_not_exist(tmp_path):
    r = make_root(tmp_path, "Raspberry Pi 4 Model B Rev 1.4", config="enable_uart=1\n")
    rep = run_doctor("/dev/ttyACM7", host=FakeHost(r), probe=False)
    titles = [c["title"] for c in rep["checks"]]
    assert "/dev/ttyACM7 does not exist" in titles
    assert not any(t.startswith("No permission") for t in titles)


def test_new_example_matches_repo_example(tmp_path, monkeypatch):
    from pathlib import Path
    monkeypatch.chdir(tmp_path)
    cli.main(["new", "--example"])
    repo = Path(__file__).parent.parent / "examples" / "drone_health.xml"
    assert (tmp_path / "examples" / "drone_health.xml").read_bytes() == repo.read_bytes()
    with pytest.raises(SystemExit):
        cli.main(["new", "--example"])


@pytest.mark.parametrize("dev", ["/dev/ttyNOPE_MF", "COM99"])
def test_inspect_bare_device_is_not_a_missing_file(tmp_path, dev):
    d = tmp_path / "d.xml"
    cli.main(["new", "d", "--no-include", "-o", str(d)])
    with pytest.raises(SystemExit) as e:
        cli.main(["inspect", str(d), dev, "--duration", "0.1"])
    assert "no such file" not in str(e.value.code)


def test_inspect_missing_windows_path(tmp_path):
    d = tmp_path / "d.xml"
    cli.main(["new", "d", "--no-include", "-o", str(d)])
    with pytest.raises(SystemExit) as e:
        cli.main(["inspect", str(d), r"C:\logs\nope\flight.tlog"])
    assert "no such file" in str(e.value.code)


def test_files_written_as_utf8_with_lf(tmp_path):
    """On Windows, text mode would write cp1252 and CRLF: the docs would fail on non-Latin text
    and the kits' bash setup scripts would not run ("/bin/bash^M")."""
    d = tmp_path / "uni.xml"
    d.write_text('<?xml version="1.0"?><mavlink><messages><message id="43000" name="UNI">'
                 '<description>Temperature 温度 in °C</description>'
                 '<field type="uint8_t" name="a">温度</field></message></messages></mavlink>', encoding="utf-8")
    cli.main(["docs", str(d), "-o", str(tmp_path / "docs")])
    assert "温度" in (tmp_path / "docs" / "uni.md").read_text(encoding="utf-8")
    cli.main(["ardupilot", str(d), "-o", str(tmp_path / "ap")])
    assert b"\r\n" not in (tmp_path / "ap" / "setup_ardupilot.sh").read_bytes()
