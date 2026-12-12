"""Code generation by driving pymavlink's mavgen (the reference generator)."""

from __future__ import annotations

import contextlib
import io
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .model import Dialect
from .registry import Registry
from .xmlio import to_xml

# Display name -> mavgen language id
LANGUAGES: dict[str, str] = {
    "C": "C",
    "C++11": "C++11",
    "Python": "Python3",
    "Java": "Java",
    "C#": "CS",
    "TypeScript": "TypeScript",
    "JavaScript": "JavaScript_NextGen",
    "Lua": "Lua",
    "Swift": "Swift",
}

# Generators that write a single file named after the output path.
_SINGLE_FILE = {"Python3": ".py", "Lua": ".lua", "JavaScript_NextGen": ".js"}


class CodegenError(RuntimeError):
    def __init__(self, message: str, log: str = ""):
        super().__init__(message)
        self.log = log


@dataclass
class GenResult:
    language: str
    path: Path
    log: str


def stage_xml(d: Dialect, registry: Registry | None, workdir: Path) -> Path:
    """Write the dialect plus every file it includes into ``workdir``."""
    workdir.mkdir(parents=True, exist_ok=True)
    if d.includes:
        if registry is None or not registry.available:
            raise CodegenError("This dialect includes other files but upstream definitions "
                               "are not installed. Run: mavforge fetch-definitions")
        for inc in registry.closure(d.includes):
            shutil.copy(registry.directory / f"{inc.name}.xml", workdir / f"{inc.name}.xml")
    path = workdir / f"{d.name}.xml"
    path.write_text(to_xml(d), encoding="utf-8")
    return path


def generate(d: Dialect, registry: Registry | None, languages: list[str], out_dir: Path,
             wire_protocol: str = "2.0") -> list[GenResult]:
    from pymavlink.generator import mavgen

    by_lower = {name.lower(): name for name in LANGUAGES}
    languages = [by_lower.get(lang.lower(), lang) for lang in languages]
    unknown = [lang for lang in languages if lang not in LANGUAGES]
    if unknown:
        raise CodegenError(f"Unsupported language(s): {', '.join(unknown)}. "
                           f"Choose from {', '.join(LANGUAGES)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = stage_xml(d, registry, Path(tmp) / "xml")
        for lang in languages:
            mav_lang = LANGUAGES[lang]
            safe = lang.lower().replace("+", "p").replace("#", "sharp")
            target = out_dir / safe
            target.mkdir(parents=True, exist_ok=True)
            output = target / d.name if mav_lang in _SINGLE_FILE else target
            log = io.StringIO()
            opts = mavgen.Opts(str(output), wire_protocol=wire_protocol, language=mav_lang,
                               validate=True, strict_units=False)
            try:
                with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                    ok = mavgen.mavgen(opts, [str(xml_path)])
            except (Exception, SystemExit) as ex:  # mavparse raises, or exits, on schema/semantic errors
                raise CodegenError(f"mavgen failed for {lang}: {ex}", log.getvalue()) from ex
            if ok is False:
                raise CodegenError(f"mavgen reported errors for {lang}", log.getvalue())
            if mav_lang in _SINGLE_FILE and not output.exists():
                cand = output.with_suffix(_SINGLE_FILE[mav_lang])
                output = cand if cand.exists() else output
            results.append(GenResult(lang, target, log.getvalue()))
    return results
