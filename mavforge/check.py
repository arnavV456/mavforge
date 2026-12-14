"""`mavforge check`: validation plus compatibility checks for CI and pre-commit.

For each dialect file it runs the validator and, when ``--against <git-ref>`` is
given, diffs the file against its version at that ref. Every finding carries a
file and line so CI can annotate the pull request. Output formats:

  text    human readable (default)
  github  GitHub Actions workflow commands (inline PR annotations) and a
          job summary written to $GITHUB_STEP_SUMMARY
  sarif   SARIF 2.1.0, for GitHub code scanning and other tools
  json    machine readable list of findings
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from lxml import etree

from .diff import diff, verdict
from .registry import Registry, definitions_source
from .validate import validate
from .xmlio import DialectParseError, parse_dialect_string

SEVERITIES = ("error", "warning", "notice")
_DIFF_SEVERITY = {"breaking": "error", "source": "warning", "compatible": "notice"}


@dataclass
class Finding:
    severity: str          # error | warning | notice
    code: str
    message: str
    file: str
    line: int = 1
    hint: str = ""
    kind: str = "validate"  # validate | compat

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FileResult:
    file: str
    findings: list[Finding] = field(default_factory=list)
    verdict: str | None = None      # compatibility verdict when compared
    compared_to: str | None = None  # git ref, or None
    skipped: str | None = None      # reason the file was not checked


# --------------------------------------------------------------------------
# Source locations

def _tree(xml: str):
    return etree.fromstring(xml.encode("utf-8"),
                            etree.XMLParser(remove_comments=False, resolve_entities=False, no_network=True))


def _fields(msg_el) -> list:
    return [c for c in msg_el if c.tag == "field"]


def locate_path(root, path: str) -> int:
    """Line of a validator path such as ``messages[2].fields[1]``."""
    line = 1
    parts = re.findall(r"(\w+)(?:\[(\d+)\])?", path or "")
    node = root
    for name, idx in parts:
        i = int(idx) if idx else None
        if node is root and name == "messages":
            items = list(root.iterfind("messages/message"))
        elif node is root and name == "enums":
            items = list(root.iterfind("enums/enum"))
        elif name == "fields":
            items = _fields(node)
        elif name == "entries":
            items = node.findall("entry")
        elif node is root and name in ("includes", "name", "version", "dialect"):
            el = root.find("include" if name == "includes" else name)
            return el.sourceline if el is not None else line
        else:
            break
        if i is None or i >= len(items):
            break
        node = items[i]
        line = node.sourceline or line
    return line


def locate_subject(root, subject: str) -> int:
    """Line of a diff subject: ``MSG``, ``MSG.field``, ``ENUM`` or ``ENUM.ENTRY``."""
    head, _, tail = subject.partition(".")
    for m in root.iterfind("messages/message"):
        if m.get("name") == head:
            if tail:
                for f in _fields(m):
                    if f.get("name") == tail:
                        return f.sourceline
            return m.sourceline
    for e in root.iterfind("enums/enum"):
        if e.get("name") == head:
            if tail:
                for ent in e.findall("entry"):
                    if ent.get("name") == tail:
                        return ent.sourceline
            return e.sourceline
    return 1


# --------------------------------------------------------------------------
# Git

def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def old_version(path: Path, ref: str) -> str | None:
    """Contents of ``path`` at ``ref``; None if the file did not exist there."""
    cwd = path.resolve().parent
    top = _git(["rev-parse", "--show-toplevel"], cwd)
    if top.returncode != 0:
        raise RuntimeError(f"{path} is not inside a git repository")
    rel = path.resolve().relative_to(Path(top.stdout.strip()).resolve()).as_posix()
    if _git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd).returncode != 0:
        raise RuntimeError(f"git ref '{ref}' not found (in CI, fetch it or use fetch-depth: 0)")
    show = _git(["show", f"{ref}:{rel}"], cwd)
    return show.stdout if show.returncode == 0 else None


# --------------------------------------------------------------------------
# Checking

def _short(ref: str) -> str:
    return ref[:12] if re.fullmatch(r"[0-9a-f]{40}", ref) else ref


def is_dialect_file(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    return b"<mavlink" in head


def expand(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        q = Path(p)
        if q.is_dir():
            out.extend(sorted(x for x in q.rglob("*.xml") if ".git" not in x.parts))
        else:
            out.append(q)
    seen, uniq = set(), []
    for q in out:
        if q.resolve() not in seen:
            seen.add(q.resolve())
            uniq.append(q)
    return uniq


def check_file(path: Path, registry: Registry | None, against: str | None = None,
               allow_breaking: bool = False, display: str | None = None,
               verbose: bool = False) -> FileResult:
    name = display or path.as_posix()
    res = FileResult(name)
    if not is_dialect_file(path):
        res.skipped = "not a MAVLink dialect"
        return res
    xml = path.read_text(encoding="utf-8")
    try:
        root = _tree(xml)
    except etree.XMLSyntaxError as e:
        res.findings.append(Finding("error", "XML_INVALID", f"XML syntax error: {e.msg}", name, e.lineno or 1))
        return res
    try:
        d = parse_dialect_string(xml, name=path.stem, source=str(path))
    except DialectParseError as e:
        res.findings.append(Finding("error", "XML_INVALID", str(e), name, 1))
        return res

    for x in validate(d, registry):
        if x.severity == "info" and not verbose:
            continue  # explanations (field reordering, MAVLink 2 only, ...) are noise in CI
        sev = "notice" if x.severity == "info" else x.severity
        res.findings.append(Finding(sev, x.code, x.message, name, locate_path(root, x.path), x.hint))

    if against:
        res.compared_to = against
        try:
            old_xml = old_version(path, against)
        except RuntimeError as e:
            res.findings.append(Finding("error", "GIT_REF", str(e), name, 1))
            return res
        if old_xml is None:
            res.verdict = "new file"
            return res
        try:
            old = parse_dialect_string(old_xml, name=path.stem)
        except DialectParseError:
            res.verdict = "previous version unreadable"
            return res
        changes = diff(old, d)
        res.verdict = verdict(changes)
        for c in changes:
            if c.level == "docs":
                continue
            sev = _DIFF_SEVERITY[c.level]
            if sev == "error" and allow_breaking:
                sev = "warning"
            hint = {"breaking": "Peers built from the old definition will drop or misread this data.",
                    "source": "Wire-compatible, but code generated from the old definition must be updated.",
                    "compatible": ""}[c.level]
            res.findings.append(Finding(sev, f"COMPAT_{c.kind.upper()}", f"{c.subject}: {c.detail}",
                                        name, locate_subject(root, c.subject), hint, "compat"))
        if res.verdict in ("breaking", "source") and old.version == d.version:
            v = root.find("version")
            res.findings.append(Finding(
                "warning", "VERSION_NOT_BUMPED",
                f"{res.verdict} changes since {_short(against)}, but <version> is still {d.version}",
                name, v.sourceline if v is not None else 1,
                "Increment <version> so receivers can tell the definitions apart.", "compat"))
    order = {s: i for i, s in enumerate(SEVERITIES)}
    res.findings.sort(key=lambda f: (order[f.severity], f.line))
    return res


# --------------------------------------------------------------------------
# Output

def _esc_data(s: str) -> str:
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _esc_prop(s: str) -> str:
    return _esc_data(s).replace(":", "%3A").replace(",", "%2C")


def format_github(results: list[FileResult]) -> str:
    lines = []
    for r in results:
        for f in r.findings:
            msg = f.message + (f"\n{f.hint}" if f.hint else "")
            lines.append(f"::{f.severity} file={_esc_prop(f.file)},line={f.line},"
                         f"title={_esc_prop(f.code)}::{_esc_data(msg)}")
    return "\n".join(lines)


def format_text(results: list[FileResult], color: bool = False) -> str:
    paint = {"error": "31", "warning": "33", "notice": "36"}
    out = []
    for r in results:
        if r.skipped:
            continue
        for f in r.findings:
            sev = f"\033[{paint[f.severity]}m{f.severity}\033[0m" if color else f.severity
            out.append(f"{f.file}:{f.line}: {sev} [{f.code}] {f.message}")
            if f.hint:
                out.append(f"    hint: {f.hint}")
        if r.compared_to:
            out.append(f"{r.file}: compatibility vs {_short(r.compared_to)}: {r.verdict}")
    return "\n".join(out)


def summary_markdown(results: list[FileResult]) -> str:
    rows = []
    for r in results:
        if r.skipped:
            continue
        n = {s: sum(f.severity == s for f in r.findings) for s in SEVERITIES}
        rows.append(f"| `{r.file}` | {n['error']} | {n['warning']} | {n['notice']} | "
                    f"{r.verdict or '—'} |")
    text = ["### MAVForge dialect check", "",
            "| File | Errors | Warnings | Notices | Compatibility |", "|---|---:|---:|---:|---|", *rows]
    details = [f"- `{f.file}:{f.line}` **{f.severity}** `{f.code}`: {f.message}"
               for r in results for f in r.findings if f.severity != "notice"]
    if details:
        text += ["", *details]
    return "\n".join(text) + "\n"


def to_sarif(results: list[FileResult], definitions: dict | None = None) -> dict:
    from . import __version__
    level = {"error": "error", "warning": "warning", "notice": "note"}
    rules: dict[str, dict] = {}
    out = []
    for r in results:
        for f in r.findings:
            rules.setdefault(f.code, {
                "id": f.code,
                "shortDescription": {"text": f.code.replace("_", " ").capitalize()},
                "properties": {"category": f.kind},
            })
            out.append({
                "ruleId": f.code,
                "level": level[f.severity],
                "message": {"text": f.message + (f" {f.hint}" if f.hint else "")},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": f.file},
                    "region": {"startLine": f.line},
                }}],
            })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            **({"properties": {"upstreamDefinitions": definitions}} if definitions else {}),
            "tool": {"driver": {"name": "MAVForge", "version": __version__,
                                "informationUri": "https://github.com/arnavV456/mavforge",
                                "rules": list(rules.values())}},
            "results": out,
        }],
    }


def exit_code(results: list[FileResult], fail_on: str = "error") -> int:
    worst = {"error": 0, "warning": 1}[fail_on]
    bad = {s for s in SEVERITIES[: worst + 1]}
    return 1 if any(f.severity in bad for r in results for f in r.findings) else 0


def run(paths: list[str], registry: Registry | None, against: str | None = None,
        fmt: str = "text", fail_on: str = "error", allow_breaking: bool = False,
        sarif_path: str | None = None, color: bool = False,
        verbose: bool = False) -> tuple[str, int, list[FileResult]]:
    files = expand(paths)
    results = [check_file(p, registry, against, allow_breaking, verbose=verbose) for p in files]
    source = definitions_source(registry.directory) if registry is not None else None
    if fmt == "github":
        text = format_github(results)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(summary_markdown(results))
    elif fmt == "sarif":
        text = json.dumps(to_sarif(results, source), indent=2)
    elif fmt == "json":
        text = json.dumps([{**asdict(r), "findings": [f.to_dict() for f in r.findings]} for r in results], indent=2)
    else:
        text = format_text(results, color)
    if sarif_path:
        Path(sarif_path).write_text(json.dumps(to_sarif(results, source), indent=2))
    return text, exit_code(results, fail_on), results
