"""Every `mavforge ...` command shown in the README and the docs still parses.

Catches docs that name an option or command that was renamed or removed."""

import re
import shlex
from pathlib import Path

import pytest

from mavforge.cli import build_parser

ROOT = Path(__file__).parent.parent
FILES = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md")), *sorted((ROOT / "docs").rglob("*.html"))]


def _commands():
    out = []
    for f in FILES:
        in_code = False
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_code = not in_code
                continue
            if not in_code:
                continue
            m = re.match(r"\s*(?:\$\s+)?(mavforge\s.*)", line)
            if not m:
                continue
            cmd = m.group(1)
            cmd = re.split(r"\s+#\s", cmd)[0]        # trailing comment
            cmd = re.split(r"\s*(?:&&|\||;|>)\s*", cmd)[0]  # pipes and chains
            if cmd.rstrip().endswith("\\") or "..." in cmd or "<" in cmd:
                continue  # continued lines and placeholders
            out.append(pytest.param(cmd, id=f"{f.relative_to(ROOT)}:{n}"))
    return out


@pytest.mark.parametrize("cmd", _commands())
def test_documented_command_parses(cmd):
    argv = shlex.split(cmd)[1:]
    try:
        build_parser().parse_args(argv)
    except SystemExit as e:
        pytest.fail(f"`{cmd}` does not parse (exit {e.code})")
