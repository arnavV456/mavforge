# MAVForge

[![PyPI](https://img.shields.io/pypi/v/mavforge)](https://pypi.org/project/mavforge/)
[![Python](https://img.shields.io/pypi/pyversions/mavforge)](https://pypi.org/project/mavforge/)
[![CI](https://github.com/arnavV456/mavforge/actions/workflows/ci.yml/badge.svg)](https://github.com/arnavV456/mavforge/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Try it in your browser](https://img.shields.io/badge/try%20it-in%20your%20browser-2ea44f)](https://arnavv456.github.io/mavforge/studio/)

**Design, validate, simulate and generate custom MAVLink messages: no hand-written XML.**

![MAVForge studio](https://raw.githubusercontent.com/arnavV456/mavforge/main/docs/studio.png)

| [![Studio demo](https://raw.githubusercontent.com/arnavV456/mavforge/main/docs/video-studio.png)](https://youtu.be/cAoSy_HqQNY) | [![ArduPilot demo](https://raw.githubusercontent.com/arnavV456/mavforge/main/docs/video-ardupilot.png)](https://youtu.be/Tqf616xQYy0) |
|---|---|
| [Browser studio, 64 s](https://youtu.be/cAoSy_HqQNY) | [ArduPilot end to end, 77 s](https://youtu.be/Tqf616xQYy0) |

Adding a custom MAVLink message usually means editing XML by hand, checking
IDs against every dialect you might meet, running `mavgen`, and then wiring the
result into PX4, MAVSDK and your ground station. MAVForge does all of that
from one project file, with a web studio and a CLI.

## What it does

| Feature | Studio | CLI |
|---|---|---|
| Visual message and enum designer (types, arrays, units, enums, extension fields) | ✓ | `new` |
| Live validation: ID/name conflicts with included **and** other upstream dialects, IDs inside blocks upstream has allocated or reserved (parsed from `all.xml`), reserved words in generated languages, payload and field limits, enum overflow, bitmask checks, units, naming conventions | ✓ | `validate` |
| Advisor: flags messages a standard one could carry (`NAMED_VALUE_FLOAT`, `DEBUG_VECT`, `TUNNEL`, `STATUSTEXT`, ...) or that duplicate an upstream message | ✓ | `advise` |
| Wire layout view: field reordering, offsets, CRC_EXTRA, payload sizes, MAVLink 1/2 support | ✓ | `info` |
| Packet simulator: encode to a colour-mapped byte view (v1/v2, sysid/compid/seq), decode any hex frame, CRC check | ✓ | `simulate`, `decode` |
| Code generation through `mavgen`: C, C++11, Python, Java, C#, TypeScript, JavaScript, Lua, Swift | ✓ | `generate` |
| Documentation: Markdown and HTML with wire tables, example frames and C / pymavlink / MAVSDK snippets | ✓ | `docs` |
| Compatibility diff between two versions: breaking / source-only / compatible / docs, with rename detection | ✓ | `diff` |
| CI check: validation plus compatibility against a git ref, with PR annotations, SARIF, a reusable GitHub Action and pre-commit hooks | | `check` |
| Dialect manager: merge files, report duplicate IDs, names and enum clashes | ✓ | `merge` |
| ArduPilot kit: script that builds the dialect into the firmware, Lua message modules and an example script (send, receive, custom `MAV_CMD`s), C++ hooks | ✓ | `ardupilot` |
| Mission Planner plugin: one `.cs` file that makes Mission Planner decode, show (Quick tab, live window, MAVLink Inspector) and send the dialect, no rebuild | ✓ | `missionplanner` |
| PX4 kit: uORB `.msg`, `MavlinkStream` class, receiver handler, step-by-step guide | ✓ | `px4` |
| MAVSDK kit: typed C++ client over `MavlinkDirect` (runtime XML, so no MAVSDK rebuild), with typed helpers for custom `MAV_CMD`s | ✓ | `mavsdk` |
| QGroundControl kit: Fly View panel with live values and sparklines, per-message fact groups, `setup_qgc.sh` to build QGC with the dialect | ✓ | `qgc` |
| Wireshark dissector: Lua plugin for the dialect, bound to your UDP/TCP ports | ✓ | `wireshark` |
| Packet inspector: decode a live link (UDP, TCP, serial) or a `.tlog` with your dialect and explain every dropped message: the sender's CRC_EXTRA and the git commit it matches, missing includes, unknown IDs, signing, damage, loss | | `inspect` |
| Project bundle: everything above plus README, pymavlink example and a GitHub Actions check | ✓ | `bundle` |

**Try it in your browser: https://arnavv456.github.io/mavforge/studio/** (nothing to install;
the studio runs Python in the page via WebAssembly, so your dialect is never uploaded).

## Quick start

```bash
pip install "mavforge[web]"      # Python 3.10+  (from source: pip install -e ".[web]")
mavforge fetch-definitions       # downloads upstream common.xml etc. (~1 s)
mavforge serve                   # http://127.0.0.1:8000
```

New to custom messages? Follow the tutorial:
[a custom MAVLink message in ArduPilot and Mission Planner](https://arnavv456.github.io/mavforge/tutorials/ardupilot-mission-planner.html).

CLI examples:

```bash
mavforge new my_payload --message GAS_SENSOR         # scaffold, picks a free id
mavforge validate examples/drone_health.xml -v       # exit 1 on errors (CI-friendly)
mavforge info examples/drone_health.xml              # CRC_EXTRA and wire layout
mavforge simulate examples/drone_health.xml DRONE_HEALTH --sample --set cpu_load=77 -v
mavforge decode examples/drone_health.xml "FD 1F 00 ..."
mavforge generate examples/drone_health.xml --lang C --lang Python -o generated
mavforge diff old.xml new.xml                        # exit 1 if breaking
mavforge check definitions/ --against origin/main    # CI: validate + compatibility, file:line output
mavforge advise examples/drone_health.xml            # could a standard message do this?
mavforge merge company.xml camera.xml -o merged.xml
mavforge ardupilot examples/drone_health.xml -o ap_kit # then: ap_kit/setup_ardupilot.sh /path/to/ardupilot
mavforge missionplanner examples/drone_health.xml -o mp_plugin   # copy the .cs into Mission Planner's plugins folder
mavforge px4 examples/drone_health.xml -o px4_kit
mavforge mavsdk examples/drone_health.xml -o mavsdk_kit
mavforge qgc examples/drone_health.xml -o qgc_kit   # then: qgc_kit/setup_qgc.sh /path/to/qgroundcontrol
mavforge wireshark examples/drone_health.xml --udp-port 14550 -o wireshark
mavforge bundle examples/drone_health.xml --lang C --lang Python
```

Definitions are looked up in `~/.cache/mavforge/message_definitions/v1.0`, or
in `$MAVFORGE_DEFINITIONS` if set.

**Private dialects.** If your organisation keeps its own forks or vendor dialects
that aren't published upstream, point MAVForge at them and it checks against those
too:

```bash
mavforge check message_definitions --private-definitions ../company-dialects
```

An ID or message name that clashes with a private dialect is reported
(`MSG_ID_PRIVATE`, `MSG_NAME_PRIVATE`); if your dialect `<include>`s it, the clash is
an error. `suggest-id` avoids private IDs too. A private file with the same name as an
upstream one (your fork of `ardupilotmega.xml`, say) replaces it. The option works on
`validate`, `check`, `suggest-id`, `merge` and `inspect`, can be repeated, and
defaults to `$MAVFORGE_PRIVATE_DEFINITIONS`.

## CI: catch breaking changes in pull requests

`mavforge check` validates every dialect under the given paths and, with
`--against <ref>`, diffs each file against its version at that git ref. A renamed
base field, a type change, reordered same-size fields or a changed id is
**breaking** (old and new peers drop each other's packets); new extension fields
are compatible. Findings carry `file:line`, so in GitHub Actions they appear as
inline annotations on the pull request, plus a job summary.

```yaml
# .github/workflows/dialect.yml
on: pull_request
jobs:
  dialect:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: {fetch-depth: 0}
      - uses: arnavV456/mavforge@v0.2.1
        with:
          paths: message_definitions
          # private-definitions: company-dialects   # also check against your private dialects
          # allow-breaking: true     # report breaking changes as warnings
          # sarif-file: mavforge.sarif
```

Without `against`, the action compares with the pull request's base commit (or
the previous commit on push). It also reminds you to bump `<version>` when a
change is breaking or source-incompatible.

pre-commit:

```yaml
repos:
  - repo: https://github.com/arnavV456/mavforge
    rev: v0.2.1
    hooks:
      - id: mavforge-check      # validate
      - id: mavforge-compat     # validate + compare with HEAD
```

## QGroundControl

![Generated QGC panel](https://raw.githubusercontent.com/arnavV456/mavforge/main/docs/qgc-panel.png)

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

## ArduPilot

`mavforge ardupilot` writes a kit for ArduPilot. ArduPilot (like QGroundControl)
compiles upstream `all.xml`, and even Lua scripts can only use messages compiled
into the firmware, so the kit has two parts:

- `setup_ardupilot.sh /path/to/ardupilot [scripts_dir]` adds the dialect to
  `modules/mavlink/.../all.xml`; with a scripts directory it also installs the Lua files.
- `scripts/`: one `mavlink_msg_<NAME>.lua` module per message (the format ArduPilot's
  `MAVLink/mavlink_msgs.lua` reads, including `extensions_start`) and an example
  script that sends the vehicle-to-GCS messages, receives the GCS-to-vehicle ones,
  and handles the dialect's custom `MAV_CMD`s with a `COMMAND_ACK`.

The README in the kit has the C++ equivalents (`GCS_MAVLINK::handle_message` and
`gcs().send_to_active_channels`).

## Mission Planner

`mavforge missionplanner` writes one C# file. Copy it into Mission Planner's
`plugins` folder and restart: Mission Planner compiles plugins at start-up, so
there is nothing to build. The plugin adds the dialect to Mission Planner's
message table (`MAVLink.MAVLINK_MESSAGE_INFOS`), after which the messages:

- pass the CRC check instead of being dropped, and appear by name with every field
  in the MAVLink Inspector;
- fill Mission Planner's custom fields (Quick tab) with their numeric values;
- are listed live in a window from the Flight Data map's right-click menu;
- can be sent with `Send.Packet(...)`, and custom `MAV_CMD`s with typed helpers.

## Wireshark

`mavforge wireshark` runs mavgen's Wireshark target for the dialect (and its
includes) and rebinds the dissector to your ports (`--udp-port`, `--tcp-port`,
repeatable). Load it with `wireshark -X lua_script:my_dialect.lua` or copy it
into Wireshark's plugins folder; the generated README has the paths.

## Inspect a link or a log: why is my message dropped?

When a custom message does not arrive, the receiver usually says nothing: a frame
whose checksum does not match, or whose ID it does not know, is dropped silently.
`mavforge inspect` reads the raw bytes, decodes them with your dialect, and explains
everything a receiver using that dialect would drop.

```bash
mavforge inspect my_dialect.xml flight.tlog                         # a log from Mission Planner, QGC or MAVProxy
mavforge inspect my_dialect.xml udpin:0.0.0.0:14550 --show          # live; also tcp:, tcpin:, udpout:, serial:/dev/ttyUSB0:57600
mavforge inspect my_dialect.xml tcp:127.0.0.1:5760 --heartbeat --duration 30 --record sitl.tlog
```

```
flight.tlog (tlog): 442 frames, 14.9 s
Dialect: mf_test (with common.xml, standard.xml, minimal.xml)

       ID  Message                       Frames      Rate  Status
        0  HEARTBEAT                         17    1.1 Hz  ok
       30  ATTITUDE                          51    3.4 Hz  ok
      163  AHRS                              26    1.7 Hz  DROPPED: not in your includes
      ...
    43100  MF_HEALTH                         13    0.9 Hz  DROPPED: checksum (definition differs)

Findings
  DROP MF_HEALTH (43100): 13 of 13 frames fail the checksum, so a receiver using your definition drops
       them. The frames are intact: the sender's CRC_EXTRA is 159, yours is 52. The sender was built
       from a different definition of MF_HEALTH (field types, names, order or array lengths differ). It
       matches your dialect at commit 679dc09b5 ("Add MF_HEALTH"), 2 commits ago. Rebuild both sides
       from the same dialect.
  DROP 5 messages (AHRS, SIMSTATE, AHRS2, EKF_STATUS_REPORT, ESC_TELEMETRY_1_TO_4) are not in your
       dialect or its includes, so a receiver using your dialect drops them (189 frames). Defined in
       ardupilotmega.xml: add <include>ardupilotmega.xml</include> to decode them.
```

(ArduCopter SITL running the generated Lua script, recorded with `--record`; the
dialect's vibration field was later changed from three axes to two, and the firmware
was not rebuilt.)

What it works out:

- **Checksum mismatch.** For a message your dialect defines, a failing checksum
  usually means the two sides were built from different definitions. The last step
  of MAVLink's checksum can be inverted, so the inspector recovers the CRC_EXTRA the
  sender used and compares it with yours. If it matches an upstream definition, or
  an earlier version of your dialect file in git, it says which one.
- **Missing includes and unknown IDs.** Messages your dialect does not define are
  named from the upstream dialects, grouped by the include that would decode them.
  An upstream ID the sender uses for a different message is reported as a clash.
- **Link problems.** Damaged frames (no CRC_EXTRA fits), lost frames (gaps in each
  sender's sequence numbers), signed frames, unknown incompatibility flags, MAVLink 1
  frames with the wrong length, payloads longer than your definition (the sender has
  extension fields you lack), and anything on the port that is not MAVLink. Text is
  shown as text, which catches a boot console sharing the port.

For hardware-in-the-loop CI, `--expect MESSAGE` exits 1 unless that message arrives
and decodes, and `--strict` exits 1 if anything would be dropped. `--json` prints
the full report. Rates use the log's timestamps, so a `.tlog` reports the rates the
vehicle sent, not how fast the file was read. ArduPilot DataFlash logs (`.bin`) are
not MAVLink, and the inspector says so.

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
- The generated MAVSDK client compiles with `-Werror` against stub headers that
  mirror MAVSDK v4.4's `MavlinkDirect` API, and its JSON parsing is run on the
  shapes MAVSDK emits (NaN as `null`, arrays, strings).
- With `MAVSDK_PREFIX` pointing at a real MAVSDK v4.4 install, an end-to-end test
  links the generated client against it: a Python fake autopilot sends HEARTBEAT
  and a custom message (with NaN floats), the client decodes it, and a custom
  `MAV_CMD` goes out through `send_command` and comes back acknowledged. This runs
  locally, not in CI (building MAVSDK takes about 10 minutes).
- ArduPilot: the Lua message modules equal mavgen's Lua output for every message in
  `all.xml`, and pack the same bytes as MAVForge's encoder. With `ARDUPILOT_DIR`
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
  configured port only.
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

## Architecture

```
mavforge/
  model.py       Dialect / Message / Field / Enum dataclasses (+ JSON)
  types.py       MAVLink primitive types, "float[4]" parsing
  xmlio.py       dialect XML reader / writer
  crc.py         X.25 (CRC-16/MCRF4XX) and CRC_EXTRA
  wire.py        field ordering and payload layout
  codec.py       v1/v2 frame encode/decode with a byte map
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

## Notes and limits

- The PX4 and MAVSDK outputs are **starter code**. Read them before merging; the
  PX4 stream copies fields 1:1 from a uORB topic that something must publish.
- The PX4 guide assumes a recent PX4 (board `CONFIG_MAVLINK_DIALECT`, PascalCase
  `msg/` files); it was checked against PX4 v1.17 (main). Your dialect replaces the
  board's dialect, so it must include what the board used: `common.xml` for most
  boards, `development.xml` for the `mavlink-dev` configurations.
- Rust is not a `mavgen` target; rust-mavlink consumes the dialect XML directly.

## Roadmap

- MAVLink 2 signing assistant and link-budget planner
- MAV_CMD designer
- Self-hosted dialect registry and ID ledger

## Support

MAVForge is free and open source, and it will stay that way. If it saves you
time, you can support its development on [Buy Me a Coffee](https://buymeacoffee.com/arnavv456).
For paid help with custom messages or integration work, see
[services](https://arnavv456.github.io/mavforge/services.html).

## License

MAVForge is licensed under the [Apache License 2.0](https://github.com/arnavV456/mavforge/blob/main/LICENSE).

Code that MAVForge generates for you (headers, kits, docs, bundles) belongs to you
and can be used under any license. The MAVLink headers produced through `mavgen`
are MIT-licensed by the MAVLink project; `pymavlink` itself is LGPL-3.0 and is
used as an unmodified dependency. Kits you build into PX4 (BSD-3-Clause) or
QGroundControl (Apache-2.0 / GPL-3.0) become part of those programs, whose own
licenses govern the combined build.

