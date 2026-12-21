# MAVForge architecture

This file describes how MAVForge is built: what each part does, how data moves through
it, and where to look when something breaks. The reasons behind the design are in
[docs/decisions/](docs/decisions/README.md), one record per decision. How each output is
checked is in [docs/manual/testing.md](docs/manual/testing.md).

## The problem it solves

A MAVLink message is defined once in XML and then compiled separately into every program
that touches it: autopilot firmware, ground station, SDK, logging and analysis tools.
Each side computes a one-byte seed, CRC_EXTRA, from the message's name and its base
fields' types, names and array lengths. The seed is never sent; it goes into the frame
checksum. If two sides were built from different definitions, the checksum fails and
the receiver drops the frame without saying why.

MAVForge has three jobs around that fact:

1. **Design and check** a dialect so it does not clash with anything upstream and does
   not break code generation (`validate`, `check`, the studio).
2. **Generate** the code and integration kits so every program is built from the same
   definition (`generate`, `ardupilot`, `px4`, `missionplanner`, `qgc`, `mavsdk`,
   `wireshark`, `bundle`).
3. **Diagnose** a real link or log when messages still go missing (`inspect`, `doctor`,
   `budget`, `signing`).

## Three ways to run, one code base

| Front end | Entry point | Talks to |
|---|---|---|
| Command line | `mavforge/cli.py` (`mavforge` console script) | the library directly |
| Local web studio | `mavforge serve` → `mavforge/server.py` (FastAPI) | `mavforge/api.py` |
| Studio in the browser | `site/studio/browser.js` + Pyodide | `mavforge/api.py`, run inside the page |

The studio's user interface (`mavforge/web/index.html`, `app.js`, `style.css`) is the same
in both studio modes. `app.js` calls `api(path, body)`. With a server, that is `fetch()`
to `/api/<name>`; in the browser build, `window.mavforgeBackend.fetch` runs
`mavforge.api.dispatch` in Pyodide instead. Both backends go through `dispatch` and the
`ROUTES` table, so they cannot drift apart. The browser holds the project (a dialect as
JSON, saved to `localStorage`) and sends it with every call; neither backend stores
anything.

## Layers

From the bottom up. Each layer imports only from the layers below it.

### 1. Protocol core

| Module | Role |
|---|---|
| `types.py` | MAVLink primitive types; parses `char[16]`-style type strings |
| `model.py` | Dataclasses: `Dialect`, `Message`, `Field`, `Enum`, `EnumEntry`. `from_dict` type-checks every value (the studio sends JSON). `INCLUDE_RE` limits include names to plain `*.xml` file names |
| `xmlio.py` | Reads and writes dialect XML with the standard library's ElementTree (external entities are not loaded; `test_fuzz.py` covers XXE and entity bombs). Non-numeric `<version>`/`<dialect>` raise `DialectParseError` |
| `wire.py` | Wire order: base fields sorted by element size, largest first (stable); extension fields after, in declared order. Payload lengths |
| `crc.py` | X.25 (CRC-16/MCRF4XX) and CRC_EXTRA |
| `codec.py` | Encodes and decodes v1 and v2 frames. v2 trims trailing zero bytes from the payload. v1 drops extension fields, as the MAVLink C library does (pymavlink's `force_mavlink1` keeps them) |
| `signing.py` | MAVLink 2 signing: keys (random, or SHA-256 of a passphrase as MAVProxy does), sign, verify, SETUP_SIGNING, and a per-stream checker for timestamps and replays |

### 2. Upstream knowledge

| Module | Role |
|---|---|
| `registry.py` | The upstream `message_definitions/v1.0` folder (downloaded by `fetch-definitions`, or `MAVFORGE_DEFINITIONS`), plus private folders (`--private-definitions`, `MAVFORGE_PRIVATE_DEFINITIONS`). Parses each file only when needed, computes include closures, and indexes messages by ID and name. `fetch_definitions` can pin a branch, tag or commit, and records which commit it used in `.mavforge-source.json` |
| `id_ranges.py` | Upstream has no machine-readable ID registry; the allocated, reserved and next-vendor blocks are XML comments in `all.xml`. This parses them |
| `advisor.py` | Spots custom messages that a standard message could carry (NAMED_VALUE_FLOAT, DEBUG_VECT, DEBUG_FLOAT_ARRAY, TUNNEL, STATUSTEXT) or that duplicate an upstream message |

### 3. Checks and comparisons

| Module | Role |
|---|---|
| `validate.py` | Every validation rule. Each finding is a `Diagnostic` with a stable code (`MSG_ID_*`, `TEXT_*`, `CMD_*`, ...), a severity and a path such as `messages[2].fields[1]`. Codes are listed in `docs/manual/checks.md`, and a test fails if one is missing there |
| `diff.py` | Compares two versions of a dialect: breaking / source / compatible / docs, with rename detection |
| `merge.py` | Merges dialects and reports ID, name and enum clashes |
| `check.py` | `mavforge check` for CI: runs `validate` on each XML file and, with `--against <ref>`, diffs it against the version in git. Re-parses each file with lxml (entities and network off), because ElementTree does not keep source line numbers, to map findings to file and line. Writes text, GitHub annotations plus job summary, SARIF or JSON |
| `command.py` | `MAV_CMD` definitions: finds a command, fills its seven parameters (by index, label or enum name) and encodes COMMAND_LONG or COMMAND_INT |
| `budget.py` | Bytes per second of planned message rates, or rates measured from a log, against a link's capacity |

### 4. Diagnosis on real links

| Module | Role |
|---|---|
| `inspector.py` | `mavforge inspect`; see [How `inspect` works](#how-inspect-works) |
| `doctor.py` | `mavforge doctor`; see [How `doctor` works](#how-doctor-works) |
| `demo.py` | `mavforge demo` and the studio's **Try a demo log**: a deterministic made-up `.tlog` (HEARTBEAT and ATTITUDE from a flight controller, DRONE_HEALTH from a companion computer built from an older definition, a few lost frames) run through the real inspector with the packaged example dialect `data/drone_health.xml` (a copy of `examples/drone_health.xml`; `test_new_example_matches_repo_example` keeps them equal) |
| `dronecan.py` | `doctor --can`: SLCAN lines, DroneCAN transfer reassembly (libcanard's toggle, CRC and bit-packing rules), NodeStatus and BatteryInfo, and the bus checks |

### 5. Output

| Module | Role |
|---|---|
| `codegen.py` | Runs pymavlink's `mavgen` (the reference generator) on a staging folder with the dialect and everything it includes. Catches `SystemExit`, because mavgen exits on schema errors |
| `docs.py` | Markdown and HTML documentation with wire tables, example frames and code snippets |
| `bundle.py` | One zip: dialect, generated code, docs and every integration kit |
| `integrations/common.py` | Shared by all kits: `code_safe` (one-line text with no comment terminators, so a description cannot break generated code), `safe_ident`, keyword lists |
| `integrations/ardupilot.py` | `setup_ardupilot.sh` (adds the dialect to ArduPilot's `all.xml`), one Lua module per message, an example script |
| `integrations/missionplanner.py` | One C# plugin file that Mission Planner compiles at start-up (net472, C# 7.3). It appends the dialect to `MAVLink.MAVLINK_MESSAGE_INFOS` at runtime |
| `integrations/qgc.py` | QGroundControl custom-build overlay: a FactGroup per message, a `QGCCorePlugin` subclass, a QML Fly View panel, and `setup_qgc.sh` |
| `integrations/mavsdk.py` | Typed C++ over MAVSDK's `MavlinkDirect` (runtime XML, no MAVSDK rebuild; needs MAVSDK 4.4 or later) |
| `integrations/px4.py` | uORB `.msg`, a `MavlinkStream` class, a receiver handler and a step-by-step guide |
| `integrations/wireshark.py` | Runs mavgen's WLua target, rebinds the dissector to the project's ports, and inserts a checksum check (CRC_EXTRA table, X.25, expert items) into mavgen's Lua; if mavgen's layout changes, the check is left out and `test_dissector_checks_checksums` fails |

### 6. Front ends

`cli.py` (one `cmd_*` function per subcommand; `build_parser()` also generates the CLI
reference on the website), `api.py` with `server.py`, and `mavforge/web/`. Top-level
`--help` is grouped by `COMMAND_GROUPS` in `cli.py`; a new command must be added to a
group (`tests/test_cli_help.py` checks). The studio's Inspect log tab posts the file as
base64 to `/api/inspect`, which calls `inspector.inspect_bytes` (no git history match,
since there is no dialect path).

## How `inspect` works

Input: a dialect, and a `.tlog`, a raw capture, or a live link (`udpin:`, `udpout:`,
`tcp:`, `tcpin:`, `serial:`).

1. **Framing** (`FrameReader`). Splits the byte stream on the v1 (`0xFE`) and v2 (`0xFD`)
   start bytes. Bytes that do not form a plausible frame are counted as noise. Before it
   accepts a frame with a bad checksum, it checks whether a valid frame is hidden inside
   it, so one corrupt byte does not cost the frames after it. A `.tlog` is a sequence of
   8-byte big-endian microsecond timestamps, each followed by a frame; `detect_file_kind`
   tells a tlog from a raw capture. Frames are handed to the inspector as they are parsed
   (`_iter_tlog`, `FrameReader.feed`), so memory stays near the file's size whatever its
   length; `read_file` still returns a list for callers that want one.
2. **Known messages** (`Inspector.__init__`). The dialect's own messages, then its
   includes' (through the registry), each with its CRC_EXTRA. Separately, every upstream
   dialect's definitions by ID, to name messages the dialect does not include.
3. **Per frame** (`Inspector.add`):
   - per-sender sequence tracking (lost frames; senders whose counter steps backwards;
     senders whose HEARTBEAT says `MAV_TYPE_GCS` are kept out of the loss count);
   - signing, incompatibility flags, MAVLink 1 lengths;
   - checksum with our CRC_EXTRA. If it passes, decode. If it fails:
     - **trimmed after the checksum**: QGroundControl logs a re-serialised copy that
       drops trailing zero bytes but keeps the original checksum, so it puts the zeros
       back and checks again (`TRIMMED_AFTER_CRC`);
     - **a different definition**: the last step of X.25 (feeding CRC_EXTRA) can be
       inverted, so it solves for the seed(s) that make the received checksum valid
       (`RawFrame.matching_extras`). A solution means the frame is intact and the
       sender used another definition (`CRC_MISMATCH`);
     - no solution: the frame is damaged (`CORRUPTED`).
4. **Findings** (`Inspector.findings`). For a `CRC_MISMATCH` it looks for an upstream
   definition with the sender's CRC_EXTRA, then walks the dialect file's git history
   (`git log --follow`, at most 200 commits) for the version the sender was built from.
   For unknown IDs it names the upstream file that defines them, grouped by file, so the
   missing include is obvious.
5. **Output**: `format_report` (text) or `summary()` (`--json`). `--expect` and
   `--strict` make it usable in CI; `--record` saves a live session as a `.tlog`.

Check codes and fixes are listed in `docs/manual/checks.md`.

## How `doctor` works

`doctor` reads the system through a `Host` object (files under a root, services, groups,
the processes holding a port), so tests run it against fake Raspberry Pi 4, Pi 5 and
Jetson file trees.

1. **The computer** (`system_checks`): which board it is, which serial ports exist, the
   UART setting in `config.txt`, a serial console in `cmdline.txt`, getty and `nvgetty`,
   ModemManager, port permissions and group, and other programs holding the port.
2. **The wire** (`probe_serial`): listens at each rate in `BAUDS` for a HEARTBEAT with a
   valid checksum, not just some bytes. It tells apart "nothing arrives" (wiring, port
   off), "bytes but no MAVLink" (wrong baud rate, a console on the port) and MAVLink 1.
3. **Both directions**: sends COMMAND_LONG(MAV_CMD_REQUEST_MESSAGE, AUTOPILOT_VERSION).
   A reply proves the link works both ways. No reply while heartbeats arrive points to a
   one-way TX/RX wire, or a flight controller that requires signing.
4. Network sources (`udpin:`, `tcp:`) skip step 1.
5. **CAN** (`--can`, `dronecan.py`): sends the adapter `C`, `Sn` (bitrate) and `L`
   (listen-only), never a frame. `BusMonitor` reassembles transfers and keeps per-node
   NodeStatus history; an uptime that falls back near 0 is a restart, one that jumps back
   and forth is two nodes with one ID. Anonymous Allocation requests with no Allocation
   from a node with an ID mean nothing hands out IDs. The SITL test uses
   `tests/slcan_sitl_bridge.py`, which turns SITL's multicast CAN bus into an SLCAN pty.

It changes nothing on the system; every problem comes with the command or setting that
fixes it.

## The website

`site/build.py` builds everything under https://arnavv456.github.io/mavforge/:

- **Landing and services pages**: `site/landing/`.
- **Studio**: `mavforge/web/` plus `site/studio/browser.js`. It also builds
  `mavforge-py.zip`, which holds the `mavforge` package (without `web/`), pymavlink's
  `generator` folder and the upstream XML. `browser.js` unpacks it into `/mf` in Pyodide.
  Pyodide's own files are copied from the npm package (version pinned in `pages.yml`).
- **Docs**: `docs/manual/*.md` rendered with a sidebar and search, plus a CLI reference
  generated from `cli.build_parser()`.
- **Tutorials**: `docs/tutorials/*.md`.
- `sitemap.xml`.
- **Link previews and canonical links**: `social_tags()` adds a canonical link, plus Open Graph and Twitter tags, to every page from its
  `<title>` and description, with absolute URLs and `og.png` (the repository's social preview
  image, `site/landing/og.png`). Give each new page a `<meta name="description">`.

`site/smoke_test.mjs` loads the browser backend under Node and runs real API calls
against the built site before it is deployed.

## CI and release

| Workflow | When | What |
|---|---|---|
| `ci.yml` | push to main, pull requests | Tests on Python 3.10 and 3.13 (with tshark, Lua 5.4, nlohmann-json installed so those tests run); the Mission Planner job builds Mission Planner's real MAVLink library and checks the plugin against it; `dialect-check` runs this repository's own Action on `examples/`; `lowest-deps` runs the suite on Python 3.10 with the oldest allowed pymavlink, lxml and pyserial; `other-os` runs it on Windows and macOS (tests that need Linux tools, a pseudo-terminal or bash skip themselves there). Also runs weekly (Monday 04:00 UTC) and by hand. Outside pull requests, `pymavlink-master` runs the suite on pymavlink's development branch |
| `px4-sitl.yml` | PX4 kit changes, weekly (Monday 03:00 UTC) against PX4 main, by hand | Applies the kit to PX4 in PX4's dev container, builds SITL, and checks both directions field by field. A skipped test counts as a failure |
| `pages.yml` | push to main | Builds and smoke-tests the site, then deploys to GitHub Pages |
| `release.yml` | a `v*` tag (including one made by creating a release) | Checks the tag matches `pyproject.toml`, builds and `twine check`s, uploads files to the GitHub release, and publishes to PyPI by trusted publishing when the repository variable `PUBLISH_TO_PYPI` is `true` |

Every runner is pinned to `ubuntu-24.04`; see [decision 0012](docs/decisions/0012-pin-ci-runners.md).

`action.yml` is the reusable GitHub Action ("MAVForge dialect check"), and
`.pre-commit-hooks.yaml` provides two pre-commit hooks.

**To release version X.Y.Z:**

1. Set the version in `pyproject.toml` and `mavforge/__init__.py`, and rename the
   CHANGELOG's "Unreleased" heading to `X.Y.Z (date)`.
2. Run the full suite (and the SITL tests if the kits or `inspect` changed), then
   commit and push.
3. `gh release create vX.Y.Z --target main --title "MAVForge X.Y.Z" --notes-file notes.md`.
4. Check that `release.yml` passed and that PyPI serves the new files.
5. Update the `@vX.Y.Z` references in `README.md` and `docs/` (the Action examples).

## Tests

About 260 tests. A plain checkout runs most of them; the rest need an external tool and
skip without it (see `CONTRIBUTING.md`). The most important groups:

| Suite | What it guards |
|---|---|
| `test_reference.py` | CRC_EXTRA, layout and frames identical to pymavlink, mavparse and C compiled with gcc |
| `test_property.py`, `test_fuzz.py` | Hypothesis: random messages against pymavlink; random, mutated and hostile input to the frame reader, XML parser and every API endpoint (`MAVFORGE_HYPOTHESIS=thorough` for a long run) |
| `test_hostile.py` | Quotes, comment markers, shell and HTML in every text field, through every generator; each output must still compile, and nothing in it may run |
| `test_vendor_dialects` | Every kit built for every upstream vendor dialect |
| `test_limits.py` | Protocol limits exactly at and past the boundary |
| `test_inspect.py`, `test_doctor.py`, `test_dronecan.py` | The diagnosis tools on synthetic frames and fake systems; DroneCAN decoding against frames made by libcanard |
| `*_sitl.py`, `test_mavsdk_e2e.py` | End to end against ArduPilot SITL, PX4 SITL, a real MAVSDK build (opt-in) |

## Where to look when something breaks

| Symptom | Look at |
|---|---|
| Generated code does not compile for some dialect | `integrations/common.py` (`code_safe`, `safe_ident`), then the kit's module; add the dialect to `test_hostile.py` or the vendor sweep |
| mavgen crashes or exits | `validate.py` `TEXT_*` rules; mavgen escapes nothing (decision 0007) |
| A CRC or frame differs from another implementation | `wire.py`, `crc.py`, `codec.py`; prove it with a case in `test_reference.py` |
| False errors on an upstream dialect | `validate.py`; every upstream dialect must validate with 0 errors |
| `inspect` reports problems on a log that is fine | `inspector.py` `add()` and `findings()`; reproduce with a captured log |
| `check` answers differently from one day to the next | upstream changed; pin it with `--definitions-ref` (decision 0014) |
| Code generation fails with an XML schema error on upstream files | the installed pymavlink is older than the upstream XML; raise the floor in `pyproject.toml` (decision 0021) |
| Weekly `pymavlink-master` job fails | a mavgen change is coming; fix it before pymavlink releases, then move the `<2.5` cap |
| CI cannot find tshark or nlohmann-json | the runner image moved on; keep `ubuntu-24.04` |
| PX4 weekly job fails | PX4 main changed an API the kit uses; compare with `PX4_PINNED` in `px4-sitl.yml` |
| The browser studio fails to load | Pyodide version in `pages.yml`, `PYODIDE_FILES` in `site/build.py`, `site/studio/browser.js` |
| Release did not publish to PyPI | the `PUBLISH_TO_PYPI` variable, PyPI's trusted publisher entry, the tag/version check in `release.yml` |
