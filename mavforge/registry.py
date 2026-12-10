"""Access to upstream MAVLink definitions (common.xml, ardupilotmega.xml, ...).

Definitions are not bundled. Run ``mavforge fetch-definitions`` once, or point
``MAVFORGE_DEFINITIONS`` at a ``message_definitions/v1.0`` directory.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from functools import cached_property
from pathlib import Path

from .id_ranges import IdRange, parse_all_xml
from .model import INCLUDE_RE, Dialect, Enum, Message
from .xmlio import load_dialect

UPSTREAM_TARBALL = "https://codeload.github.com/mavlink/mavlink/tar.gz/refs/heads/master"
UPSTREAM_GIT = "https://github.com/mavlink/mavlink.git"

# Files that exist for testing or only aggregate other files.
NON_DIALECTS = {"all.xml", "test.xml", "python_array_test.xml"}


def default_definitions_dir() -> Path:
    env = os.environ.get("MAVFORGE_DEFINITIONS")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "mavforge" / "message_definitions" / "v1.0"


def fetch_definitions(dest: Path | None = None) -> Path:
    """Download upstream message_definitions/v1.0/*.xml into ``dest``."""
    dest = dest or default_definitions_dir()
    dest.mkdir(parents=True, exist_ok=True)
    try:
        import ssl  # not in Pyodide's default stdlib; only needed here
        ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
        with urllib.request.urlopen(UPSTREAM_TARBALL, timeout=60, context=ctx) as r:
            data = r.read()
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for member in tar.getmembers():
                parts = Path(member.name).parts
                if (len(parts) == 4 and parts[1:3] == ("message_definitions", "v1.0")
                        and parts[3].endswith(".xml") and member.isfile()):
                    f = tar.extractfile(member)
                    if f is not None:
                        (dest / parts[3]).write_bytes(f.read())
    except Exception:
        # Fall back to git (which honours git's own proxy/CA configuration).
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "clone", "--depth", "1", UPSTREAM_GIT, tmp + "/mavlink"],
                           check=True, capture_output=True)
            src = Path(tmp) / "mavlink" / "message_definitions" / "v1.0"
            for x in src.glob("*.xml"):
                shutil.copy(x, dest / x.name)
    return dest


class Registry:
    """Lazily parses dialect files from one or more directories."""

    def __init__(self, directory: Path | str | None = None):
        self.directory = Path(directory) if directory else default_definitions_dir()
        self._cache: dict[str, Dialect] = {}

    @property
    def available(self) -> bool:
        return (self.directory / "common.xml").exists()

    def names(self) -> list[str]:
        if not self.directory.exists():
            return []
        return sorted(p.name for p in self.directory.glob("*.xml"))

    def load(self, filename: str) -> Dialect:
        # Only plain file names inside the definitions folder (no paths, no "..").
        if not isinstance(filename, str) or not INCLUDE_RE.match(filename):
            raise FileNotFoundError(f"{filename!r} is not a dialect file name")
        if filename not in self._cache:
            path = self.directory / filename
            if not path.exists():
                raise FileNotFoundError(f"{filename} not found in {self.directory}")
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
        """ID blocks allocated upstream, parsed from the comments in all.xml."""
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
