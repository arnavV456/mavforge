"""One-click project export: dialect + generated code + docs + integration kits."""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path

from . import docs
from .codec import sample_values
from .codegen import generate
from .integrations import ardupilot, mavsdk, missionplanner, px4, qgc, wireshark
from .integrations.common import sendable_fields
from .model import Dialect
from .registry import Registry
from .xmlio import to_xml

WORKFLOW = """name: validate-dialect
on: [push, pull_request]
jobs:
  mavgen:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {{python-version: "3.12"}}
      - run: pip install pymavlink lxml
      - name: Fetch upstream definitions for <include>s
        run: |
          git clone --depth 1 https://github.com/mavlink/mavlink /tmp/mavlink
          cp /tmp/mavlink/message_definitions/v1.0/*.xml definitions/ 2>/dev/null || true
          git checkout -- definitions/{name}.xml
      - name: Generate C and Python with mavgen (fails on invalid XML)
        run: |
          python -m pymavlink.tools.mavgen --lang=C --wire-protocol=2.0 --output=/tmp/out/c definitions/{name}.xml
          python -m pymavlink.tools.mavgen --lang=Python3 --wire-protocol=2.0 --output=/tmp/out/{name}.py definitions/{name}.xml
"""


def python_example(d: Dialect) -> str:
    enums = {e.name: e for e in d.enums}
    lines = [
        f'"""Send and receive {d.name} messages with pymavlink.',
        "",
        f"Put generated/python/{d.name}.py next to this script (or on PYTHONPATH).",
        '"""',
        "import os, sys, time",
        "os.environ.setdefault('MAVLINK20', '1')  # MAVLink 2 (needed for ids > 255)",
        "from pathlib import Path",
        "",
        "sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'generated' / 'python'))",
        f"import {d.name} as dialect  # noqa: E402",
        "from pymavlink import mavutil  # noqa: E402",
        "",
        "conn = mavutil.mavlink_connection(sys.argv[1] if len(sys.argv) > 1 else 'udpout:127.0.0.1:14550',",
        "                                  source_system=1, source_component=191)",
        "conn.mav = dialect.MAVLink(conn, srcSystem=1, srcComponent=191)",
        "conn.first_byte = False  # otherwise mavutil swaps in its default dialect on the first packet",
        "",
        "while True:",
    ]
    for m in d.messages:
        vals = sample_values(m, enums)
        args = ", ".join(
            f"{f.name}={vals[f.name].encode()!r}" if isinstance(vals[f.name], str) else f"{f.name}={vals[f.name]!r}"
            for f in sendable_fields(m))
        lines.append(f"    conn.mav.{m.name.lower()}_send({args})")
    lines += ["    time.sleep(1)", ""]
    return "\n".join(lines)


def readme(d: Dialect, languages: list[str]) -> str:
    rows = "\n".join(f"| {m.id} | `{m.name}` | {m.description} |" for m in d.messages)
    return f"""# {d.name}: custom MAVLink dialect

Generated with MAVForge. Everything here derives from
`definitions/{d.name}.xml`; edit that file (or the MAVForge project) and regenerate.

| ID | Message | Description |
|---:|---|---|
{rows}

## Layout

| Path | What |
|---|---|
| `definitions/{d.name}.xml` | The dialect (source of truth) |
| `generated/` | mavgen output: {", ".join(languages) or "none selected"} |
| `docs/{d.name}.md` / `.html` | Message reference, wire layout, example packets |
| `integrations/ardupilot/` | `setup_ardupilot.sh` to build the dialect into ArduPilot, Lua modules and an example script |
| `integrations/missionplanner/` | Mission Planner plugin (`.cs`): decodes, shows and sends the dialect |
| `integrations/px4/` | uORB messages, MAVLink streams, receiver handlers, step-by-step guide |
| `integrations/mavsdk/` | Typed C++ client over MAVSDK `MavlinkDirect` |
| `integrations/qgc/` | QGroundControl overlay: fact groups, Fly View panel, `setup_qgc.sh` |
| `integrations/wireshark/` | Lua dissector: decode the dialect in Wireshark / tshark |
| `examples/send.py` | pymavlink sender |
| `.github/workflows/validate.yml` | CI: regenerates with mavgen on every push |

## Regenerate

```
mavforge generate definitions/{d.name}.xml --lang C --lang Python -o generated
```
"""


def build_bundle(d: Dialect, registry: Registry | None, languages: list[str],
                 include_px4: bool = True, include_mavsdk: bool = True, include_qgc: bool = True,
                 include_wireshark: bool = True, include_ardupilot: bool = True,
                 include_missionplanner: bool = True) -> bytes:
    buf = io.BytesIO()
    root = d.name
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def put(path: str, text: str, mode: int = 0o644) -> None:
            info = zipfile.ZipInfo(f"{root}/{path}")
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text)

        put(f"definitions/{d.name}.xml", to_xml(d))
        put("mavforge.json", json.dumps(d.to_dict(), indent=2))
        put(f"docs/{d.name}.md", docs.to_markdown(d))
        put(f"docs/{d.name}.html", docs.to_html(d))
        put("examples/send.py", python_example(d))
        put("README.md", readme(d, languages))
        put(".github/workflows/validate.yml", WORKFLOW.format(name=d.name))
        put(".gitignore", "__pycache__/\nbuild/\n")
        if include_px4:
            for p, t in px4.kit(d).items():
                put(f"integrations/px4/{p}", t)
        if include_ardupilot:
            for p, t in ardupilot.kit(d, registry).items():
                put(f"integrations/ardupilot/{p}", t, 0o755 if p.endswith(".sh") else 0o644)
        if include_missionplanner:
            for p, t in missionplanner.kit(d).items():
                put(f"integrations/missionplanner/{p}", t)
        if include_mavsdk:
            for p, t in mavsdk.kit(d).items():
                put(f"integrations/mavsdk/{p}", t)
        if include_qgc:
            for p, t in qgc.kit(d, registry).items():
                put(f"integrations/qgc/{p}", t, 0o755 if p.endswith(".sh") else 0o644)
        if include_wireshark:
            for p, t in wireshark.kit(d, registry).items():
                put(f"integrations/wireshark/{p}", t)
        if languages:
            with tempfile.TemporaryDirectory() as tmp:
                generate(d, registry, languages, Path(tmp))
                for f in sorted(Path(tmp).rglob("*")):
                    if f.is_file():
                        z.write(f, f"{root}/generated/{f.relative_to(tmp)}")
    return buf.getvalue()
