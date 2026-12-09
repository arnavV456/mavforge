# MAVForge

**Design, validate, simulate and generate custom MAVLink messages: no hand-written XML.**

![MAVForge studio](docs/studio.png)

Adding a custom MAVLink message usually means editing XML by hand, checking
IDs against every dialect you might meet, running `mavgen`, and then wiring the
result into PX4, MAVSDK and your ground station. MAVForge does all of that
from one project file, with a web studio and a CLI.

## What it does

| Feature | Studio | CLI |
|---|---|---|
| Visual message and enum designer (types, arrays, units, enums, extension fields) | ✓ | `new` |
| Live validation: ID/name conflicts with included **and** other upstream dialects, reserved words in generated languages, payload and field limits, enum overflow, bitmask checks, units, naming conventions | ✓ | `validate` |
| Wire layout view: field reordering, offsets, CRC_EXTRA, payload sizes, MAVLink 1/2 support | ✓ | `info` |
| Packet simulator: encode to a colour-mapped byte view (v1/v2, sysid/compid/seq), decode any hex frame, CRC check | ✓ | `simulate`, `decode` |
| Code generation through `mavgen`: C, C++11, Python, Java, C#, TypeScript, JavaScript, Lua, Swift | ✓ | `generate` |
| Documentation: Markdown and HTML with wire tables, example frames and C / pymavlink / MAVSDK snippets | ✓ | `docs` |
| Compatibility diff between two versions: breaking / source-only / compatible / docs | ✓ | `diff` |
| Dialect manager: merge files, report duplicate IDs, names and enum clashes | ✓ | `merge` |
| PX4 kit: uORB `.msg`, `MavlinkStream` class, receiver handler, step-by-step guide | ✓ | `px4` |
| MAVSDK kit: typed C++ client over `MavlinkDirect` (runtime XML, so no MAVSDK rebuild) | ✓ | `mavsdk` |
| QGroundControl kit: Fly View panel with live values and sparklines, per-message fact groups, `setup_qgc.sh` to build QGC with the dialect | ✓ | `qgc` |
| Project bundle: everything above plus README, pymavlink example and a GitHub Actions check | ✓ | `bundle` |

## Quick start

```bash
pip install -e ".[web]"          # Python 3.10+
mavforge fetch-definitions       # downloads upstream common.xml etc. (~1 s)
mavforge serve                   # http://127.0.0.1:8000
```

CLI examples:

```bash
mavforge new my_payload --message GAS_SENSOR         # scaffold, picks a free id
mavforge validate examples/drone_health.xml -v       # exit 1 on errors (CI-friendly)
mavforge info examples/drone_health.xml              # CRC_EXTRA and wire layout
mavforge simulate examples/drone_health.xml DRONE_HEALTH --sample --set cpu_load=77 -v
mavforge decode examples/drone_health.xml "FD 1F 00 ..."
mavforge generate examples/drone_health.xml --lang C --lang Python -o generated
mavforge diff old.xml new.xml                        # exit 1 if breaking
mavforge merge company.xml camera.xml -o merged.xml
mavforge px4 examples/drone_health.xml -o px4_kit
mavforge mavsdk examples/drone_health.xml -o mavsdk_kit
mavforge qgc examples/drone_health.xml -o qgc_kit   # then: qgc_kit/setup_qgc.sh /path/to/qgroundcontrol
mavforge bundle examples/drone_health.xml --lang C --lang Python
```

Definitions are looked up in `~/.cache/mavforge/message_definitions/v1.0`, or
in `$MAVFORGE_DEFINITIONS` if set.

## QGroundControl

![Generated QGC panel](docs/qgc-panel.png)

`mavforge qgc` writes a QGroundControl custom-build overlay:

- one QGC `FactGroup` per message (JSON metadata gives units, decimals and enum names);
- a `QGCCorePlugin` subclass that feeds them from `mavlinkMessage()` and exposes
  `QGroundControl.corePlugin.mavforgeFactGroup(vehicle)` to QML;
- `FlyViewCustomLayer.qml`: a collapsible Fly View panel with values and sparklines
  (arrays as one row, timestamps and bitmasks without charts, scrolls when long);
- `setup_qgc.sh`: clones mavlink at the commit QGC pins, adds the dialect to `all.xml`
  (QGC compiles `all`), copies the overlay into QGC and prints the CMake flags.

Once QGC is built with the dialect, its MAVLink Inspector also lists and charts the
messages. QGC compiles every upstream dialect, so an id or name that is only an
upstream *warning* in `mavforge validate` will break the QGC build; the kit README
lists any such clash.

## How it is checked

The protocol code is tested against the reference implementations, not just
against itself:

- CRC_EXTRA and wire offsets match `pymavlink`'s parser for **every message in
  every upstream dialect** (about 400 messages).
- Every upstream XML file round-trips through MAVForge's reader and writer unchanged.
- Encoded frames are byte-identical to `pymavlink` (MAVLink 1 and 2, arrays,
  `char[]`, extensions, zero-truncation, `uint8_t_mavlink_version`).
- The C snippet from the generated docs is compiled with gcc against mavgen's
  C headers, and its output bytes are compared with the simulator's.
- The generated MAVSDK client compiles with `-Wall -Wextra` against stub
  headers that mirror MAVSDK v3's `MavlinkDirect` API.
- The generated QGC C++ (and its `moc` output) compiles with `-Werror` against stub
  headers mirroring QGC master's `FactGroup`/`QGCCorePlugin` API, and the QML panel is
  loaded in a real Qt Quick runtime against mock `QGroundControl` modules, failing on
  any QML warning. `setup_qgc.sh` is run end to end against a fake QGC checkout.

```bash
pip install -e ".[dev]" && pytest
```

## Architecture

```
mavforge/
  model.py       Dialect / Message / Field / Enum dataclasses (+ JSON)
  types.py       MAVLink primitive types, "float[4]" parsing
  xmlio.py       dialect XML reader / writer
  crc.py         X.25 (CRC-16/MCRF4XX) and CRC_EXTRA
  wire.py        field ordering and payload layout
  codec.py       v1/v2 frame encode/decode with a byte map
  registry.py    upstream definitions: download, include closure, ID index
  validate.py    rule engine (stable diagnostic codes)
  diff.py        compatibility classification between versions
  merge.py       dialect manager
  docs.py        Markdown / HTML docs
  codegen.py     drives pymavlink's mavgen
  integrations/  px4.py, mavsdk.py, qgc.py
  bundle.py      zip export
  cli.py         `mavforge` command
  server.py      FastAPI backend (stateless; the browser holds the project)
  web/           studio UI (vanilla JS, no build step)
```

## Notes and limits

- The PX4 and MAVSDK outputs are **starter code**. Read them before merging; the
  PX4 stream copies fields 1:1 from a uORB topic that something must publish.
- The PX4 guide assumes a recent PX4 (board `CONFIG_MAVLINK_DIALECT`, PascalCase
  `msg/` files). PX4 builds against `development.xml` by default; include that
  instead of `common.xml` if your PX4 code uses development messages.
- Rust is not a `mavgen` target; rust-mavlink consumes the dialect XML directly.

## Roadmap

- ArduPilot integration kit
- Visual protocol-flow designer
- Live packet viewer (UDP/serial) using the dialect
- Field rename detection in `diff`

## License

MAVForge is licensed under the [Apache License 2.0](LICENSE).

Code that MAVForge generates for you (headers, kits, docs, bundles) belongs to you
and can be used under any license. The MAVLink headers produced through `mavgen`
are MIT-licensed by the MAVLink project; `pymavlink` itself is LGPL-3.0 and is
used as an unmodified dependency. Kits you build into PX4 (BSD-3-Clause) or
QGroundControl (Apache-2.0 / GPL-3.0) become part of those programs, whose own
licenses govern the combined build.

