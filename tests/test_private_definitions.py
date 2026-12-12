"""Private dialects: folders of unpublished dialects that are checked like upstream ones."""

import pytest

from mavforge.cli import main
from mavforge.registry import Registry
from mavforge.validate import suggest_ids, validate
from mavforge.xmlio import parse_dialect_string

FORK = """<?xml version="1.0"?>
<mavlink><include>common.xml</include><version>1</version><dialect>0</dialect>
<messages>
  <message id="45000" name="ACME_STATUS"><description>Private fork message.</description>
    <field type="uint8_t" name="state">State.</field></message>
  <message id="45001" name="ACME_TEMPS"><description>Private temperatures.</description>
    <field type="float" name="t_motor" units="degC">Motor.</field>
    <field type="float" name="t_esc" units="degC">ESC.</field>
    <field type="float" name="t_batt" units="degC">Battery.</field></message>
</messages></mavlink>
"""

MINE = """<?xml version="1.0"?>
<mavlink><include>{inc}</include><version>1</version><dialect>0</dialect>
<messages>
  <message id="45000" name="MY_PAYLOAD"><description>Mine.</description>
    <field type="uint8_t" name="state">State.</field></message>
  <message id="45010" name="ACME_STATUS"><description>Same name as the fork's.</description>
    <field type="float" name="v">V.</field></message>
</messages></mavlink>
"""


@pytest.fixture
def private_dir(tmp_path):
    d = tmp_path / "private"
    d.mkdir()
    (d / "acme.xml").write_text(FORK)
    return d


def _codes(diags):
    return {x.code: x for x in diags}


def test_private_dialects_are_loaded_and_marked(registry, private_dir):
    reg = Registry(registry.directory, [private_dir])
    assert "acme.xml" in reg.names() and "common.xml" in reg.names()
    assert reg.is_private("acme") and not reg.is_private("common")
    assert any(d.name == "acme" for d in reg.all_dialects)
    assert reg.load("acme.xml").messages[0].name == "ACME_STATUS"


def test_upstream_only_does_not_see_private_clashes(registry):
    diags = validate(parse_dialect_string(MINE.format(inc="common.xml")), registry)
    assert not [x for x in diags if x.severity != "info"]


def test_clash_with_private_dialect_is_reported_as_private(registry, private_dir):
    reg = Registry(registry.directory, [private_dir])
    c = _codes(validate(parse_dialect_string(MINE.format(inc="common.xml")), reg))
    assert c["MSG_ID_PRIVATE"].severity == "warning"
    assert "ACME_STATUS (acme.xml), a private dialect" in c["MSG_ID_PRIVATE"].message
    assert c["MSG_NAME_PRIVATE"].severity == "warning"
    assert "acme.xml" in c["MSG_NAME_PRIVATE"].message
    # never described as upstream
    assert "MSG_ID_UPSTREAM" not in c and "MSG_NAME_UPSTREAM" not in c


def test_including_the_private_dialect_makes_clashes_errors(registry, private_dir):
    reg = Registry(registry.directory, [private_dir])
    c = _codes(validate(parse_dialect_string(MINE.format(inc="acme.xml")), reg))
    assert c["MSG_ID_CONFLICT"].severity == "error" and "acme.xml" in c["MSG_ID_CONFLICT"].message
    assert c["MSG_NAME_CONFLICT"].severity == "error"
    assert "MSG_ID_PRIVATE" not in c


def test_private_fork_replaces_upstream_file_of_same_name(registry, tmp_path):
    fork = tmp_path / "fork"
    fork.mkdir()
    (fork / "icarous.xml").write_text(
        FORK.replace("ACME_STATUS", "ICAROUS_FORK_STATUS").replace("ACME_TEMPS", "ICAROUS_FORK_TEMPS"))
    reg = Registry(registry.directory, [fork])
    assert reg.is_private("icarous")
    assert {m.name for m in reg.load("icarous.xml").messages} == {"ICAROUS_FORK_STATUS", "ICAROUS_FORK_TEMPS"}
    assert sum(d.name == "icarous" for d in reg.all_dialects) == 1


def test_suggest_id_avoids_private_ids(registry, private_dir):
    reg = Registry(registry.directory, [private_dir])
    d = parse_dialect_string(MINE.format(inc="common.xml"))
    d.messages.clear()
    ids = suggest_ids(d, reg, start=45000, count=5)
    assert ids and all(abs(i - 45000) > 1 and abs(i - 45001) > 1 for i in ids)


def test_advisor_does_not_offer_private_messages_as_standard(registry, private_dir):
    reg = Registry(registry.directory, [private_dir])
    same_shape = FORK.replace("ACME_", "MINE_").replace('id="45000"', 'id="45100"').replace('id="45001"', 'id="45101"')
    diags = validate(parse_dialect_string(same_shape), reg)
    assert not [x for x in diags if x.code.startswith("ADVISE_") and "acme" in x.message.lower()]


def test_missing_private_folder_is_a_clear_error(registry, tmp_path):
    with pytest.raises(FileNotFoundError, match="private definitions folder not found"):
        Registry(registry.directory, [tmp_path / "nope"])


def test_cli_flag_and_environment(registry, private_dir, tmp_path, capsys, monkeypatch):
    f = tmp_path / "mine.xml"
    f.write_text(MINE.format(inc="common.xml"))
    monkeypatch.setenv("MAVFORGE_DEFINITIONS", str(registry.directory))
    monkeypatch.delenv("MAVFORGE_PRIVATE_DEFINITIONS", raising=False)

    with pytest.raises(SystemExit) as e:
        main(["check", str(f), "--format", "text", "--fail-on", "warning", "--private-definitions", str(private_dir)])
    out = capsys.readouterr().out
    assert e.value.code == 1 and "MSG_ID_PRIVATE" in out and "private dialect" in out

    monkeypatch.setenv("MAVFORGE_PRIVATE_DEFINITIONS", str(private_dir))
    with pytest.raises(SystemExit):
        main(["validate", str(f)])
    assert "MSG_NAME_PRIVATE" in capsys.readouterr().out

    with pytest.raises(SystemExit) as e:
        main(["validate", str(f), "--private-definitions", str(tmp_path / "missing")])
    assert "private definitions folder not found" in str(e.value.code)
