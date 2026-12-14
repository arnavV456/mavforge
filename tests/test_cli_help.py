"""Top-level help: every command listed once, grouped, link problems first."""

import argparse

import pytest

from mavforge.cli import COMMAND_GROUPS, build_parser


def _sub(p):
    return next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))


def test_every_command_in_exactly_one_group():
    grouped = [n for _, names in COMMAND_GROUPS for n in names]
    assert sorted(grouped) == sorted(_sub(build_parser()).choices)
    assert len(grouped) == len(set(grouped))


def test_help_leads_with_doctor_and_inspect(capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--help"])
    out = capsys.readouterr().out
    assert out.index("Start here") < out.index("  doctor ") < out.index("  inspect ") < out.index("  new ")
    assert "mavforge inspect my_dialect.xml flight.tlog" in out


def test_subcommand_help_is_plain_argparse(capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["signing", "key", "--help"])
    assert "usage: mavforge signing key" in capsys.readouterr().out
