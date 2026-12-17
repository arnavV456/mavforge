import json
import shutil
import subprocess
from pathlib import Path

import pytest

from mavforge import check
from mavforge.check import _esc_prop
from mavforge.cli import main

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "drone_health.xml"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "defs").mkdir()
    shutil.copy(EXAMPLE, tmp_path / "defs" / "drone_health.xml")
    (tmp_path / "defs" / "pom.xml").write_text("<project/>")  # not a dialect: skipped
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_clean_file_passes(repo, registry):
    text, code, results = check.run([str(repo / "defs")], registry, against="HEAD")
    assert code == 0
    assert [r.skipped for r in results] == [None, "not a MAVLink dialect"]
    assert results[0].verdict == "identical"


def test_breaking_change_annotated_on_its_line(repo, registry):
    f = repo / "defs" / "drone_health.xml"
    edit(f, 'name="motor_temp"', 'name="motor_temperature"')
    text, code, results = check.run([str(f)], registry, against="HEAD", fmt="github")
    assert code == 1
    line = next(i for i, l in enumerate(f.read_text().splitlines(), 1) if "motor_temperature" in l)
    assert f"::error file={_esc_prop(f.as_posix())},line={line},title=COMPAT_FIELD_RENAMED::" in text
    assert "VERSION_NOT_BUMPED" in text
    # --allow-breaking downgrades to warnings
    _, code, _ = check.run([str(f)], registry, against="HEAD", allow_breaking=True)
    assert code == 0


def test_version_bump_silences_reminder(repo, registry):
    f = repo / "defs" / "drone_health.xml"
    edit(f, 'name="motor_temp"', 'name="motor_temperature"')
    edit(f, "<version>3</version>", "<version>4</version>")
    _, code, results = check.run([str(f)], registry, against="HEAD")
    codes = {x.code for x in results[0].findings}
    assert code == 1 and "COMPAT_FIELD_RENAMED" in codes and "VERSION_NOT_BUMPED" not in codes


def test_extension_added_is_compatible(repo, registry):
    f = repo / "defs" / "drone_health.xml"
    edit(f, "    </message>", '      <field type="uint32_t" name="uptime" units="s">Uptime.</field>\n    </message>')
    _, code, results = check.run([str(f)], registry, against="HEAD")
    assert code == 0 and results[0].verdict == "compatible"
    assert {x.code for x in results[0].findings} == {"COMPAT_EXTENSION_ADDED"}


def test_new_file_and_validation_error(repo, registry):
    f = repo / "defs" / "fresh.xml"
    f.write_text('<?xml version="1.0"?>\n<mavlink>\n  <include>common.xml</include>\n  <messages>\n'
                 '    <message id="0" name="MINE">\n      <description>x</description>\n'
                 '      <field type="uint8_t" name="a">a</field>\n    </message>\n  </messages>\n</mavlink>\n')
    _, code, results = check.run([str(f)], registry, against="HEAD")
    assert code == 1 and results[0].verdict == "new file"
    conflict = next(x for x in results[0].findings if x.code == "MSG_ID_CONFLICT")
    assert conflict.line == 5


def test_xml_syntax_error_has_line(tmp_path):
    f = tmp_path / "bad.xml"
    f.write_text("<mavlink>\n  <messages>\n    <message id='1'\n</mavlink>\n")
    _, code, results = check.run([str(f)], None)
    assert code == 1 and results[0].findings[0].code == "XML_INVALID" and results[0].findings[0].line >= 3


def test_sarif_and_json(repo, registry, tmp_path):
    f = repo / "defs" / "drone_health.xml"
    edit(f, 'id="43100"', 'id="11500"')
    sarif = tmp_path / "out.sarif"
    text, code, _ = check.run([str(f)], registry, against="HEAD", fmt="json", sarif_path=str(sarif))
    data = json.loads(sarif.read_text())
    res = data["runs"][0]["results"]
    assert data["version"] == "2.1.0" and code == 1
    assert {"COMPAT_MESSAGE_ID_CHANGED", "ID_ALLOCATED"} <= {r["ruleId"] for r in res}
    assert all(r["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1 for r in res)
    assert json.loads(text)[0]["verdict"] == "breaking"


def test_github_escaping():
    r = check.FileResult("a,b:c.xml", [check.Finding("warning", "X", "50% done\nnext", "a,b:c.xml", 3)])
    assert check.format_github([r]) == "::warning file=a%2Cb%3Ac.xml,line=3,title=X::50%25 done%0Anext"


def test_missing_ref_is_an_error(repo, registry):
    _, code, results = check.run([str(repo / "defs")], registry, against="no-such-ref")
    assert code == 1 and results[0].findings[-1].code == "GIT_REF"


def test_cli_exit_code(repo, registry, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    f = repo / "defs" / "drone_health.xml"
    edit(f, 'type="float" name="vibration"', 'type="double" name="vibration"')
    with pytest.raises(SystemExit) as e:
        main(["check", str(f), "--against", "HEAD", "--definitions", str(registry.directory)])
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "COMPAT_FIELD_TYPE_CHANGED" in out and "compatibility vs HEAD: breaking" in out
