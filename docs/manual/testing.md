# How MAVForge is tested

The protocol code is tested against the reference implementations, not just
against itself:

- CRC_EXTRA and wire offsets match `pymavlink`'s parser for **every message in
  every upstream dialect** (about 400 messages).
- Every upstream XML file round-trips through MAVForge's reader and writer unchanged.
- Encoded frames are byte-identical to `pymavlink` (MAVLink 1 and 2, arrays,
  `char[]`, extensions, zero-truncation, `uint8_t_mavlink_version`).
- The C snippet from the generated docs is compiled with gcc against mavgen's
  C headers, and its output bytes are compared with the simulator's.
- The generated MAVSDK client compiles with `-Werror` against stub headers that
  mirror MAVSDK v4.4's `MavlinkDirect` API, and its JSON parsing is run on the
  shapes MAVSDK emits (NaN as `null`, arrays, strings).
- With `MAVSDK_PREFIX` pointing at a real MAVSDK v4.4 install, an end-to-end test
  links the generated client against it: a Python fake autopilot sends HEARTBEAT
  and a custom message (with NaN floats), the client decodes it, and a custom
  `MAV_CMD` goes out through `send_command` and comes back acknowledged. This runs
  locally, not in CI (building MAVSDK takes about 10 minutes).
- ArduPilot: the Lua message modules equal mavgen's Lua output for every message in
  `all.xml`, and pack the same bytes as MAVForge's encoder. The example script runs
  against a stand-in for ArduPilot's `send_chan` with 5, 8 and 16 channels, and keeps
  sending on every channel that has a port. With `ARDUPILOT_DIR`
  pointing at a SITL build that includes `tests/fixtures/mf_test.xml`, an end-to-end
  test boots ArduCopter SITL with the generated script and checks that its message
  reaches the ground station, a GCS message reaches the script, and a custom
  `MAV_CMD` is acknowledged by the script. The README's C++ snippets were compiled
  inside ArduPilot (with its `-Werror` flags).
- PX4 (in CI): with `PX4_DIR` pointing at a PX4 tree that has the kit for
  `tests/fixtures/mf_test.xml` applied (`tests/px4_apply_kit.py` follows the kit's
  guide step by step) and built, an end-to-end test boots PX4 SITL with its built-in
  simulator. The ground station sends both custom messages, the kit's receiver
  handlers publish them to uORB, `MAV_CMD_SET_MESSAGE_INTERVAL` turns on the kit's
  streams, and every field comes back unchanged. CI runs this whenever the PX4 kit
  changes, against a pinned PX4 commit, and weekly against PX4 `main`.
- Mission Planner (in CI): Mission Planner's MAVLink library is built from its
  source. Without the plugin it drops the dialect's frames; after `Register()` it
  decodes every field, and its own encoder re-creates MAVForge's frames byte for
  byte. The whole plugin, UI included, compiles for .NET Framework 4.7.2 with C# 7.3
  against that library and stand-ins for Mission Planner's host API whose signatures
  are copied from its source.
- The Wireshark dissector is loaded into real `tshark`, which must decode
  MAVForge-encoded frames field by field (units, enum names, text) on the
  configured port only, and must mark a frame from a sender one field rename
  behind, a damaged frame and an unknown message ID.
- Every integration is built for every dialect published upstream (ASLUAV, cubepilot,
  storm32, uAvionix, ardupilotmega, ... 13 in all): the QGC and MAVSDK C++ compile with
  `-Werror`, the ArduPilot and Wireshark Lua parse, and the Mission Planner plugin compiles.
  Real dialects have shapes hand-written tests miss; this sweep found and fixed four bugs.
- `mavforge inspect` is run against ArduPilot SITL (with `ARDUPILOT_DIR`): it captures
  the live TCP link, decodes the Lua script's message, names `ardupilotmega.xml` for
  ArduPilot's own messages, and, given a stale definition, recovers the CRC_EXTRA the
  firmware was built with. The recovery is checked against every upstream message, and
  the frame reader is fuzzed: random bytes, noise and fake start bytes, split into
  random chunks, must give the same frames as reading them whole.
- `mavforge check` is run against real git repositories (renames, type changes,
  new files, version bumps, missing refs) and its GitHub annotation, SARIF and JSON
  output is checked.
- The generated QGC C++ (and its `moc` output) compiles with `-Werror` against stub
  headers mirroring QGC master's `FactGroup`/`QGCCorePlugin` API, and the QML panel is
  loaded in a real Qt Quick runtime against mock `QGroundControl` modules, failing on
  any QML warning. `setup_qgc.sh` is run end to end against a fake QGC checkout.

```bash
pip install -e ".[dev]" && pytest
```

Integrations whose tools are not installed are skipped, so a plain `pytest` runs the
core suite. The opt-in variables are `ARDUPILOT_DIR`, `PX4_DIR`, `MAVSDK_PREFIX` and
`MISSIONPLANNER_DIR`; tshark, Lua 5.4, Qt 6 and .NET are picked up when present.
`MAVFORGE_HYPOTHESIS=thorough` runs the property tests with more examples.

## Limits

- The PX4 and MAVSDK outputs are **starter code**. Read them before merging; the
  PX4 stream copies fields 1:1 from a uORB topic that something must publish.
- The PX4 guide assumes a recent PX4 (board `CONFIG_MAVLINK_DIALECT`, PascalCase
  `msg/` files); it was checked against PX4 v1.17 (main). Your dialect replaces the
  board's dialect, so it must include what the board used: `common.xml` for most
  boards, `development.xml` for the `mavlink-dev` configurations.
- Rust is not a `mavgen` target; rust-mavlink consumes the dialect XML directly.

## Code layout

```
mavforge/
  model.py       Dialect / Message / Field / Enum dataclasses (+ JSON)
  types.py       MAVLink primitive types, "float[4]" parsing
  xmlio.py       dialect XML reader / writer
  crc.py         X.25 (CRC-16/MCRF4XX) and CRC_EXTRA
  wire.py        field ordering and payload layout
  codec.py       v1/v2 frame encode/decode with a byte map
  inspector.py   `inspect`: frame reader, CRC_EXTRA recovery, drop diagnosis, live links
  doctor.py      `doctor`: companion-computer serial setup, baud scan, two-way link check
  signing.py     MAVLink 2 signing: keys, SETUP_SIGNING, sign / verify, per-stream checks
  command.py     MAV_CMD lookup, parameter filling, COMMAND_LONG / COMMAND_INT encoding
  budget.py      link budget: planned or measured bytes per second against link capacity
  registry.py    upstream and private definitions: download, include closure, ID index
  validate.py    rule engine (stable diagnostic codes)
  id_ranges.py   upstream ID allocations parsed from all.xml comments
  advisor.py     "could a standard message do this?"
  check.py       CI runner: file:line findings, GitHub / SARIF / JSON output
  diff.py        compatibility classification between versions
  merge.py       dialect manager
  docs.py        Markdown / HTML docs
  codegen.py     drives pymavlink's mavgen
  integrations/  ardupilot.py, missionplanner.py, px4.py, mavsdk.py, qgc.py, wireshark.py
  bundle.py      zip export
  cli.py         `mavforge` command
  api.py         studio API as plain functions (shared by server.py and the browser build)
  server.py      FastAPI backend (stateless; the browser holds the project)
  web/           studio UI (vanilla JS, no build step)
site/
  landing/       project website
  studio/        browser.js: runs mavforge.api under Pyodide in the page
  build.py       assembles the static site (landing + studio + Python bundle)
  smoke_test.mjs runs the in-browser backend under Node in CI
```

The website and hosted studio are built by `.github/workflows/pages.yml` and
served by GitHub Pages. To build it locally:

```bash
npm pack pyodide@314.0.8 && tar xzf pyodide-314.0.8.tgz
python site/build.py --out _site --definitions ~/.cache/mavforge/message_definitions/v1.0 --pyodide package
python -m http.server -d _site 8080
```
