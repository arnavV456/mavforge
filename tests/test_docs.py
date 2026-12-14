"""The documentation stays in step with the code: every check code is documented,
every page in the site's docs navigation exists, and the docs build."""

import ast
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual"
sys.path.insert(0, str(ROOT / "site"))


def _codes() -> set[str]:
    codes: set[str] = set()
    for name in ("validate.py", "inspector.py", "check.py", "advisor.py"):
        tree = ast.parse((ROOT / "mavforge" / name).read_text())
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            fn = getattr(n.func, "attr", None) or getattr(n.func, "id", None)
            args = [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if fn in ("add", "Finding"):
                codes.update(a for a in args if re.fullmatch(r"[A-Z][A-Z0-9_]{3,}", a))
            elif fn == "Advice" and args:
                codes.add(args[0])
    src = (ROOT / "mavforge" / "validate.py").read_text()
    codes.update(re.findall(r'"(ID_[A-Z_]+)"', src))
    for level, kind in re.findall(r'Change\("(\w+)", "(\w+)"', (ROOT / "mavforge" / "diff.py").read_text()):
        if level != "docs":
            codes.add("COMPAT_" + kind.upper())
    return codes - {"MAV_CMD"}


def test_every_check_code_is_documented():
    text = (MANUAL / "checks.md").read_text()
    missing = sorted(c for c in _codes() if f"`{c}`" not in text)
    assert not missing, f"add these codes to docs/manual/checks.md: {missing}"


def test_every_docs_page_exists():
    import build
    for _, items in build.DOCS_NAV:
        for slug, _ in items:
            if slug == "cli":
                continue
            path = (MANUAL / f"{slug}.md") if not slug.startswith("../") else (ROOT / "docs" / slug[3:]).with_suffix(".md")
            assert path.exists(), path


def test_docs_build(tmp_path):
    pytest.importorskip("markdown")
    import build
    build.docs(tmp_path)
    cli = (tmp_path / "docs" / "cli.html").read_text()
    assert 'id="inspect"' in cli and 'id="signing-setup"' in cli and "--passphrase" in cli
    assert (tmp_path / "docs" / "search-index.json").stat().st_size > 1000
