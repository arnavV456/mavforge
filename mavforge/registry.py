"""Access to upstream MAVLink definitions (common.xml, ardupilotmega.xml, ...).

Definitions are not bundled. Run ``mavforge fetch-definitions`` once, or point
``MAVFORGE_DEFINITIONS`` at a ``message_definitions/v1.0`` directory.

Private dialects (a company's own forks or vendor files that are not published
upstream) can be added from extra folders: ``--private-definitions DIR`` on the
command line, or ``MAVFORGE_PRIVATE_DEFINITIONS`` (folders separated by the OS path
separator). They are checked like upstream dialects, and a private file with the
same name as an upstream one (a fork of ``ardupilotmega.xml``, say) replaces it.
"""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path

from .id_ranges import IdRange, parse_all_xml
from .model import INCLUDE_RE, Dialect, Enum, Message
from .xmlio import load_dialect

UPSTREAM_REPO = "mavlink/mavlink"
UPSTREAM_GIT = "https://github.com/mavlink/mavlink.git"
DEFAULT_REF = "master"
# Written next to the downloaded XML: which upstream commit the files came from.
SOURCE_FILE = ".mavforge-source.json"

# Files that exist for testing or only aggregate other files.
NON_DIALECTS = {"all.xml", "test.xml", "python_array_test.xml"}

_SHA_RE = re.compile(r"[0-9a-f]{40}")
_REF_RE = re.compile(r"[A-Za-z0-9._/-]{1,200}")


def default_definitions_dir() -> Path:
    env = os.environ.get("MAVFORGE_DEFINITIONS")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "mavforge" / "message_definitions" / "v1.0"


def default_private_dirs() -> list[Path]:
    env = os.environ.get("MAVFORGE_PRIVATE_DEFINITIONS", "")
    return [Path(x) for x in env.split(os.pathsep) if x.strip()]


def definitions_source(directory: Path | str) -> dict | None:
    """The upstream repository, ref and commit a definitions directory was fetched from.

    None when the directory was not filled by ``fetch_definitions`` (for example a
    checkout pointed to with ``MAVFORGE_DEFINITIONS``)."""
    try:
        data = json.loads((Path(directory) / SOURCE_FILE).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def describe_source(src: dict | None) -> str:
    """One line for reports, e.g. ``mavlink/mavlink master @ 1a2b3c4d5e6f``."""
    if not src:
        return "upstream definitions: source not recorded"
    commit = src.get("commit")
    commit = commit[:12] if isinstance(commit, str) and commit else "unknown commit"
    return f"upstream definitions: {src.get('repository', UPSTREAM_REPO)} {src.get('ref', '?')} @ {commit}"


def _download_tarball(ref: str) -> tuple[dict[str, bytes], str | None]:
    import ssl  # not in Pyodide's default stdlib; only needed here
    ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
    url = f"https://codeload.github.com/{UPSTREAM_REPO}/tar.gz/{ref}"
    with urllib.request.urlopen(url, timeout=60, context=ctx) as r:
        data = r.read()
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        # GitHub archives carry the commit id in the pax global header.
        commit = tar.pax_headers.get("comment")
        for member in tar.getmembers():
            parts = Path(member.name).parts
            if (len(parts) == 4 and parts[1:3] == ("message_definitions", "v1.0")
                    and parts[3].endswith(".xml") and member.isfile()):
                f = tar.extractfile(member)
                if f is not None:
                    files[parts[3]] = f.read()
    if commit and not _SHA_RE.fullmatch(commit):
        commit = None
    return files, commit


def _download_git(ref: str) -> tuple[dict[str, bytes], str | None]:
    # Honours git's own proxy and CA configuration.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "mavlink"
        run = lambda *args: subprocess.run(["git", *args], check=True, capture_output=True, text=True)
        if _SHA_RE.fullmatch(ref):
            run("init", "-q", str(repo))
            run("-C", str(repo), "fetch", "-q", "--depth", "1", UPSTREAM_GIT, ref)
            run("-C", str(repo), "checkout", "-q", "FETCH_HEAD")
        else:
            run("clone", "-q", "--depth", "1", "--branch", ref, UPSTREAM_GIT, str(repo))
        commit = run("-C", str(repo), "rev-parse", "HEAD").stdout.strip()
        src = repo / "message_definitions" / "v1.0"
        return {x.name: x.read_bytes() for x in src.glob("*.xml")}, commit


def fetch_definitions(dest: Path | None = None, ref: str = DEFAULT_REF) -> Path:
    """Download upstream message_definitions/v1.0/*.xml into ``dest``.

    ``ref`` is a branch, tag or full commit id of mavlink/mavlink. The commit the files
    came from is recorded in ``SOURCE_FILE`` so reports can name it."""
    if not _REF_RE.fullmatch(ref) or ".." in ref or ref.startswith(("/", "-")):
        raise ValueError(f"not a valid git ref: {ref!r}")
    dest = dest or default_definitions_dir()
    dest.mkdir(parents=True, exist_ok=True)
    try:
        files, commit = _download_tarball(ref)
        if not files:
            raise OSError("no message definitions in the archive")
    except Exception:
        files, commit = _download_git(ref)
    if not files:
        raise OSError(f"no message definitions found at {UPSTREAM_REPO}@{ref}")
    # A directory we filled before: drop files the new ref no longer has.
    if definitions_source(dest) is not None:
        for old in dest.glob("*.xml"):
            if old.name not in files:
                old.unlink()
    for name, data in files.items():
        (dest / name).write_bytes(data)
    (dest / SOURCE_FILE).write_text(json.dumps({
        "repository": UPSTREAM_REPO,
        "ref": ref,
        "commit": commit,
        "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }, indent=2) + "\n")
    return dest


class Registry:
    """Lazily parses dialect files from one or more directories."""

    def __init__(self, directory: Path | str | None = None,
                 private_dirs: list[Path | str] | None = None):
        self.directory = Path(directory) if directory else default_definitions_dir()
        dirs = default_private_dirs() if private_dirs is None else [Path(x) for x in private_dirs]
        for x in dirs:
            if not x.is_dir():
                raise FileNotFoundError(f"private definitions folder not found: {x}")
        self.private_dirs = dirs
        self._cache: dict[str, Dialect] = {}

    @property
    def available(self) -> bool:
        return (self.directory / "common.xml").exists()

    def _files(self) -> dict[str, Path]:
        """File name -> path. Private folders come last so they replace upstream files."""
        out: dict[str, Path] = {}
        for folder in [self.directory] + list(reversed(self.private_dirs)):
            if folder.exists():
                for p in folder.glob("*.xml"):
                    out[p.name] = p
        return out

    @cached_property
    def _private_files(self) -> set[str]:
        files = self._files()
        return {n for n, p in files.items() if p.parent != self.directory}

    def is_private(self, dialect_name: str) -> bool:
        """True for a dialect that comes from a private definitions folder."""
        return f"{dialect_name}.xml" in self._private_files

    def names(self) -> list[str]:
        return sorted(self._files())

    def load(self, filename: str) -> Dialect:
        # Only plain file names inside the definitions folders (no paths, no "..").
        if not isinstance(filename, str) or not INCLUDE_RE.match(filename):
            raise FileNotFoundError(f"{filename!r} is not a dialect file name")
        if filename not in self._cache:
            path = self._files().get(filename)
            if path is None:
                where = ", ".join(str(x) for x in [self.directory] + self.private_dirs)
                raise FileNotFoundError(f"{filename} not found in {where}")
            self._cache[filename] = load_dialect(path)
        return self._cache[filename]

    def closure(self, includes: list[str]) -> list[Dialect]:
        """Every dialect reachable through ``includes`` (depth-first, no repeats)."""
        seen: dict[str, Dialect] = {}

        def visit(name: str) -> None:
            if name in seen:
                return
            d = self.load(name)
            seen[name] = d
            for inc in d.includes:
                visit(inc)

        for inc in includes:
            visit(inc)
        return list(seen.values())

    @cached_property
    def all_dialects(self) -> list[Dialect]:
        out = []
        for n in self.names():
            if n in NON_DIALECTS:
                continue
            try:
                out.append(self.load(n))
            except Exception:
                continue
        return out

    def messages_by_id(self, dialects: list[Dialect] | None = None) -> dict[int, list[tuple[str, Message]]]:
        idx: dict[int, list[tuple[str, Message]]] = {}
        for d in dialects if dialects is not None else self.all_dialects:
            for m in d.messages:
                idx.setdefault(m.id, []).append((d.name, m))
        return idx

    def messages_by_name(self, dialects: list[Dialect] | None = None) -> dict[str, list[tuple[str, Message]]]:
        idx: dict[str, list[tuple[str, Message]]] = {}
        for d in dialects if dialects is not None else self.all_dialects:
            for m in d.messages:
                idx.setdefault(m.name, []).append((d.name, m))
        return idx

    def enums_by_name(self, dialects: list[Dialect]) -> dict[str, Enum]:
        out: dict[str, Enum] = {}
        for d in dialects:
            for e in d.enums:
                out.setdefault(e.name, e)
        return out

    @cached_property
    def id_ranges(self) -> list[IdRange]:
        """ID blocks allocated upstream, parsed from the comments in upstream's all.xml."""
        path = self.directory / "all.xml"
        if not path.exists():
            return []
        try:
            return parse_all_xml(path.read_bytes())
        except Exception:
            return []

    def used_id_ranges(self) -> list[dict]:
        """Contiguous ID blocks used by each upstream dialect (for the UI map)."""
        blocks = []
        for d in self.all_dialects:
            ids = sorted(m.id for m in d.messages)
            if not ids:
                continue
            start = prev = ids[0]
            for i in ids[1:] + [None]:
                if i is not None and i - prev <= 10:
                    prev = i
                    continue
                blocks.append({"dialect": d.name, "start": start, "end": prev})
                if i is not None:
                    start = prev = i
        return sorted(blocks, key=lambda b: b["start"])
