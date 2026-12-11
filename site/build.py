"""Assemble the static site (landing page + in-browser studio) for GitHub Pages.

    python site/build.py --out _site --definitions DIR --pyodide DIR

DIR for --definitions is an upstream ``message_definitions/v1.0`` folder; DIR for
--pyodide is an unpacked ``pyodide`` npm package (its ``package/`` folder).
"""

from __future__ import annotations

import argparse
import re
import shutil
import zipfile
from pathlib import Path

import pymavlink

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PYODIDE_FILES = ["pyodide.js", "pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm",
                 "python_stdlib.zip", "pyodide-lock.json"]


def _add_tree(z: zipfile.ZipFile, src: Path, arc: str, skip=lambda p: False) -> None:
    for p in sorted(src.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and not skip(p):
            z.write(p, f"{arc}/{p.relative_to(src).as_posix()}")


def python_bundle(dest: Path, definitions: Path) -> None:
    """mavforge + pymavlink's generator + upstream XML, unpacked by browser.js into /mf."""
    pm = Path(pymavlink.__file__).parent
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        _add_tree(z, ROOT / "mavforge", "lib/mavforge",
                  skip=lambda p: "web" in p.relative_to(ROOT / "mavforge").parts)
        z.write(pm / "__init__.py", "lib/pymavlink/__init__.py")
        _add_tree(z, pm / "generator", "lib/pymavlink/generator")
        for x in sorted(definitions.glob("*.xml")):
            z.write(x, f"definitions/{x.name}")


def studio(out: Path, definitions: Path, pyodide: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    web = ROOT / "mavforge" / "web"
    for f in ("app.js", "style.css"):
        shutil.copy(web / f, out / f)
    shutil.copy(SITE / "studio" / "browser.js", out / "browser.js")
    html = (web / "index.html").read_text()
    html = html.replace('href="/static/', 'href="./').replace('src="/static/', 'src="./')
    html = html.replace('<script src="./app.js"></script>',
                        '<script src="./pyodide/pyodide.js"></script>\n'
                        '<script src="./browser.js"></script>\n'
                        '<script src="./app.js"></script>')
    html = re.sub(r"<title>(.*?)</title>", r"<title>\1 (in your browser)</title>", html, count=1)
    (out / "index.html").write_text(html)
    python_bundle(out / "mavforge-py.zip", definitions)
    (out / "pyodide").mkdir(exist_ok=True)
    for f in PYODIDE_FILES:
        shutil.copy(pyodide / f, out / "pyodide" / f)


ARTICLE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | MAVForge</title>
<meta name="description" content="{description}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M8 1l7 7-7 7-7-7z' fill='%232f6fde'/%3E%3C/svg%3E">
<link rel="stylesheet" href="../style.css">
</head>
<body>
<header class="nav">
  <a class="brand" href="../"><span class="logo" aria-hidden="true">&#9670;</span> MAVForge</a>
  <nav>
    <a href="../#features">Features</a>
    <a href="ardupilot-mission-planner.html">Tutorial</a>
    <a href="../services.html">Services</a>
    <a href="https://github.com/arnavV456/mavforge">GitHub</a>
    <a class="btn small" href="../studio/">Open studio</a>
  </nav>
</header>
<main class="article">
{body}
</main>
<footer>
  <p>MAVForge is open source under the Apache-2.0 license.
    <a href="https://github.com/arnavV456/mavforge">Source</a> &middot;
    <a href="https://github.com/arnavV456/mavforge/edit/main/{source}">Edit this page</a> &middot;
    <a href="https://buymeacoffee.com/arnavv456">Support the project</a></p>
</footer>
</body>
</html>
"""


def tutorials(out: Path) -> None:
    """Render docs/tutorials/*.md to <out>/tutorials/*.html."""
    import html

    import markdown
    src_dir = ROOT / "docs" / "tutorials"
    dest = out / "tutorials"
    dest.mkdir(parents=True, exist_ok=True)
    for md in sorted(src_dir.glob("*.md")):
        text = md.read_text()
        title = text.splitlines()[0].lstrip("# ").strip()
        first_para = next((p for p in text.split("\n\n")[1:] if p and not p.startswith(("#", "```", "|", ">", "-", "*"))), "")
        body = markdown.markdown(text, extensions=["fenced_code", "tables"], output_format="html5")
        (dest / (md.stem + ".html")).write_text(ARTICLE.format(
            title=html.escape(title), description=html.escape(" ".join(first_para.split()).split(". ")[0].rstrip(".") + ".", quote=True),
            body=body, source=md.relative_to(ROOT).as_posix()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_site")
    ap.add_argument("--definitions", required=True)
    ap.add_argument("--pyodide", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE / "landing", out)
    for img in ("studio.png",):
        shutil.copy(ROOT / "docs" / img, out / img)
    studio(out / "studio", Path(a.definitions), Path(a.pyodide))
    tutorials(out)
    (out / ".nojekyll").write_text("")
    print(f"site written to {out}")


if __name__ == "__main__":
    main()
