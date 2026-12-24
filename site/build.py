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


STUDIO_DESCRIPTION = ('<meta name="description" content="Design and check custom MAVLink messages, '
                      'simulate packets and find out why messages are dropped from a telemetry log, '
                      'all in your browser. Nothing is uploaded.">')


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
    html = html.replace("</title>", "</title>\n" + STUDIO_DESCRIPTION, 1)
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
    <a href="../docs/">Docs</a>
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
    <a href="https://buymeacoffee.com/arnavv456">Support the project</a> &middot;
    Made by <a href="https://arnavv456.github.io/portfolio/">Arnav Verma</a>.</p>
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
        body = markdown.markdown(text, extensions=["fenced_code", "tables", "toc"], output_format="html5")
        (dest / (md.stem + ".html")).write_text(ARTICLE.format(
            title=html.escape(title), description=html.escape(" ".join(first_para.split()).split(". ")[0].rstrip(".") + ".", quote=True),
            body=body, source=md.relative_to(ROOT).as_posix()))


# --------------------------------------------------------------------------
# Documentation (docs/manual/*.md -> <out>/docs/*.html)

DOCS_NAV = [
    ("Start", [("index", "Overview"), ("install", "Install"), ("first-dialect", "Your first dialect"),
               ("studio", "The studio")]),
    ("Troubleshooting", [("fix-no-heartbeat", "No heartbeat"), ("fix-message-not-received", "Custom message not received"),
                         ("fix-no-heartbeat-pi", "Pi gets no heartbeat"), ("fix-crc-errors", "CRC errors, dropped messages"),
                         ("fix-signing", "Signing not working")]),
    ("Guides", [("doctor", "No heartbeat? doctor"), ("validation", "Validation and advice"), ("compatibility", "Compatibility and CI"),
                ("inspect", "Inspect a link or log"), ("signing", "Signing"), ("commands", "Custom commands"),
                ("budget", "Link budget"), ("codegen", "Code, docs and bundles")]),
    ("Integrations", [("ardupilot", "ArduPilot"), ("px4", "PX4"), ("missionplanner", "Mission Planner"),
                      ("qgc", "QGroundControl"), ("mavsdk", "MAVSDK"), ("wireshark", "Wireshark")]),
    ("Tutorials", [("../tutorials/ardupilot-mission-planner", "ArduPilot and Mission Planner"),
                   ("../tutorials/signing-ardupilot", "Signing on ArduPilot")]),
    ("Reference", [("cli", "Command line"), ("checks", "Check codes"), ("testing", "How it is tested")]),
]

DOC = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | MAVForge docs</title>
<meta name="description" content="{description}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M8 1l7 7-7 7-7-7z' fill='%232f6fde'/%3E%3C/svg%3E">
<link rel="stylesheet" href="../style.css">
</head>
<body>
<header class="nav">
  <a class="brand" href="../"><span class="logo" aria-hidden="true">&#9670;</span> MAVForge</a>
  <nav>
    <a href="../#features">Features</a>
    <a href="./" aria-current="page">Docs</a>
    <a href="../services.html">Services</a>
    <a href="https://github.com/arnavV456/mavforge">GitHub</a>
    <a class="btn small" href="../studio/">Open studio</a>
  </nav>
</header>
<div class="docs">
<aside class="docs-side">
  <input id="doc-search" type="search" placeholder="Search the docs" aria-label="Search the docs" autocomplete="off">
  <ol id="doc-results" hidden></ol>
  <details class="docs-toc"><summary>Contents</summary>
{sidebar}
  </details>
</aside>
<main class="article docs-main">
{body}
<nav class="docs-pager">{pager}</nav>
</main>
</div>
<footer>
  <p>MAVForge {version} is open source under the Apache-2.0 license.
    <a href="https://github.com/arnavV456/mavforge">Source</a> &middot;
    <a href="https://github.com/arnavV456/mavforge/edit/main/{source}">Edit this page</a> &middot;
    <a href="https://github.com/arnavV456/mavforge/issues/new/choose">Report a problem</a> &middot;
    Made by <a href="https://arnavv456.github.io/portfolio/">Arnav Verma</a>.</p>
</footer>
<script src="search.js" defer></script>
</body>
</html>
"""

SEARCH_JS = r"""(() => {
  // Contents: open beside the page on wide screens, folded above it on phones.
  const toc = document.querySelector(".docs-toc");
  if (toc && matchMedia("(min-width: 801px)").matches) toc.open = true;
  const box = document.getElementById("doc-search"), out = document.getElementById("doc-results");
  let index = null;
  const load = () => index || (index = fetch("search-index.json").then((r) => r.json()));
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  box.addEventListener("focus", load);
  box.addEventListener("input", async () => {
    const terms = box.value.toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) { out.hidden = true; return; }
    const hits = [];
    for (const s of await load()) {
      const hay = (s.page + " " + s.title + " " + s.text).toLowerCase();
      if (!terms.every((t) => hay.includes(t))) continue;
      const score = terms.reduce((n, t) => n + (s.title.toLowerCase().includes(t) ? 3 : 0) + (s.page.toLowerCase().includes(t) ? 1 : 0), 0);
      hits.push([score, s]);
    }
    hits.sort((a, b) => b[0] - a[0]);
    out.replaceChildren();
    out.hidden = false;
    if (!hits.length) { out.innerHTML = "<li class='muted'>No matches.</li>"; return; }
    out.innerHTML = hits.slice(0, 12).map(([, s]) =>
      `<li><a href="${esc(s.url)}">${esc(s.title)}</a><span>${esc(s.page)}</span></li>`).join("");
  });
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { const a = out.querySelector("a"); if (a) location.href = a.href; }
    if (e.key === "Escape") { box.value = ""; out.hidden = true; }
  });
})();
"""


def cli_reference() -> str:
    """Markdown for every `mavforge` command, from the CLI's own argparse definitions."""
    import argparse
    import os

    from mavforge.cli import COMMAND_GROUPS, build_parser
    os.environ["COLUMNS"] = "88"  # stable wrapping, whatever terminal builds the site
    p = build_parser()
    p.prog = "mavforge"
    sub = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    helps = {c.dest: c.help for c in sub._choices_actions}
    L = ["# Command-line reference", "",
         "Every `mavforge` command, generated from the program's own help text when this site was built. "
         "Run `mavforge COMMAND --help` for the same on your machine.", "",
         "| Command | What it does |", "|---|---|"]
    order = [n for _, names in COMMAND_GROUPS for n in names]
    for title, names in COMMAND_GROUPS:
        L.append(f"| **{title}** | |")
        L += [f"| [`{n}`](#{n}) | {helps.get(n, '')} |" for n in names]
    for name in order:
        sp = sub.choices[name]
        L += ["", f'<h2 id="{name}">{name}</h2>', "", helps.get(name, "") + ".", "", "```text",
              sp.format_help().rstrip(), "```"]
        inner = [a for a in sp._actions if isinstance(a, argparse._SubParsersAction)]
        for a in inner:
            for sname, ssp in a.choices.items():
                L += ["", f'<h3 id="{name}-{sname}">{name} {sname}</h3>', "", "```text",
                      ssp.format_help().rstrip(), "```"]
    return "\n".join(L) + "\n"


def _plain(html_text: str) -> str:
    import html
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", html_text)).split())


def docs(out: Path) -> None:
    """Render docs/manual/*.md (plus the generated CLI reference) to <out>/docs/."""
    import html
    import json

    import markdown

    from mavforge import __version__
    src_dir = ROOT / "docs" / "manual"
    dest = out / "docs"
    dest.mkdir(parents=True, exist_ok=True)
    pages = [(slug, title) for _, items in DOCS_NAV for slug, title in items]
    own = [(s, t) for s, t in pages if not s.startswith("../")]
    index = []
    for i, (slug, title) in enumerate(own):
        if slug == "cli":
            text, source = cli_reference(), "mavforge/cli.py"
        else:
            md = src_dir / f"{slug}.md"
            text, source = md.read_text(), md.relative_to(ROOT).as_posix()
        page_title = text.splitlines()[0].lstrip("# ").strip()
        first_para = next((p for p in text.split("\n\n")[1:]
                           if p and not p.startswith(("#", "```", "|", ">", "-", "*", "<", "!"))), "")
        body = markdown.markdown(text, extensions=["fenced_code", "tables", "toc"], output_format="html5")
        side = []
        for group, items in DOCS_NAV:
            side.append(f"    <h4>{html.escape(group)}</h4>\n    <ul>")
            for s, t in items:
                cur = ' aria-current="page"' if s == slug else ""
                side.append(f'      <li><a href="{s}.html"{cur}>{html.escape(t)}</a></li>')
            side.append("    </ul>")
        prev_ = own[i - 1] if i > 0 else None
        next_ = own[i + 1] if i + 1 < len(own) else None
        pager = "".join([
            f'<a class="prev" href="{prev_[0]}.html">&larr; {html.escape(prev_[1])}</a>' if prev_ else "<span></span>",
            f'<a class="next" href="{next_[0]}.html">{html.escape(next_[1])} &rarr;</a>' if next_ else "<span></span>",
        ])
        desc = " ".join(_plain(markdown.markdown(first_para)).split(". ")[0].split()).rstrip(".") + "."
        (dest / f"{slug}.html").write_text(DOC.format(
            title=html.escape(page_title), description=html.escape(desc, quote=True), sidebar="\n".join(side),
            body=body, pager=pager, source=source, version=__version__))
        # Search index: one entry per section (h1/h2), so results land on the right heading.
        parts = re.split(r'(<h[12][^>]*>.*?</h[12]>)', body)
        head, anchor = page_title, ""
        for part in parts:
            m = re.match(r'<h[12](?: id="([^"]*)")?[^>]*>(.*?)</h[12]>', part)
            if m:
                head, anchor = _plain(m.group(2)), m.group(1) or ""
                continue
            plain = _plain(part)
            if plain:
                index.append({"page": page_title, "title": head, "url": f"{slug}.html" + (f"#{anchor}" if anchor else ""),
                              "text": plain[:4000]})
    (dest / "search-index.json").write_text(json.dumps(index, separators=(",", ":")))
    (dest / "search.js").write_text(SEARCH_JS)


SITE_URL = "https://arnavv456.github.io/mavforge/"


def page_url(rel: str) -> str:
    """Public URL of a page, given its path in the built site ("docs/index.html" -> ".../docs/")."""
    return SITE_URL + ("" if rel == "index.html" else rel[:-len("index.html")] if rel.endswith("/index.html") else rel)


def sitemap(out: Path) -> None:
    """sitemap.xml listing every page, so search engines find the docs and tutorials."""
    pages = sorted(p.relative_to(out).as_posix() for p in out.rglob("*.html")
                   if not p.name.startswith("google") and "pyodide" not in p.parts)
    urls = [page_url(p) for p in pages]
    body = "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls)
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     f"{body}</urlset>\n")


OG_IMAGE = "og.png"  # 1280x640, the same picture as the repository's social preview


def social_tags(out: Path) -> None:
    """Link-preview tags (Open Graph, Twitter) and a canonical link on every page, built from
    its <title> and description, with absolute URLs: LinkedIn, Slack and others ignore
    relative ones, and the canonical link tells search engines the page's one address."""
    for page in sorted(out.rglob("*.html")):
        rel = page.relative_to(out).as_posix()
        if page.name.startswith("google") or "/pyodide/" in f"/{rel}":
            continue
        html = page.read_text()
        title = re.search(r"<title>(.*?)</title>", html, re.S)
        desc = re.search(r'<meta name="description" content="([^"]*)">', html)
        if not title or "</head>" not in html:
            continue
        html = re.sub(r'\n?<meta (?:property="og:|name="twitter:)[^>]*>', "", html)
        tags = [("property", "og:type", "website"),
                ("property", "og:site_name", "MAVForge"),
                ("property", "og:title", title.group(1).strip()),
                ("property", "og:url", page_url(rel)),
                ("property", "og:image", SITE_URL + OG_IMAGE),
                ("property", "og:image:width", "1280"),
                ("property", "og:image:height", "640"),
                ("name", "twitter:card", "summary_large_image")]
        if desc:
            tags.insert(3, ("property", "og:description", desc.group(1)))
        block = "".join(f'<meta {k}="{n}" content="{v}">\n' for k, n, v in tags)
        if 'rel="canonical"' not in html:
            block = f'<link rel="canonical" href="{page_url(rel)}">\n' + block
        page.write_text(html.replace("</head>", block + "</head>", 1))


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
    docs(out)
    sitemap(out)
    social_tags(out)
    for img in ("qgc-panel.png",):
        shutil.copy(ROOT / "docs" / img, out / img)
    (out / ".nojekyll").write_text("")
    print(f"site written to {out}")


if __name__ == "__main__":
    main()
