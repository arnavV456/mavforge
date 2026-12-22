# Changelog

## 0.7.1 (2026-12-22)

**Fixed**
- ArduPilot kit: the example Lua script no longer stops with an error on a board where every
  MAVLink channel has a port. ArduPilot raises an error for a channel number the board
  doesn't have (boards have 5 or 8, SITL 16), and the script tried up to 16. If you generated
  a kit earlier, generate it again or replace `send_all()`.

## 0.7.0 (2026-12-21)

**New**
- The Wireshark dissector checks every frame's checksum against the dialect's CRC_EXTRA
  (mavgen's dissector only shows it). Frames are marked Good or Bad; a bad frame names the
  CRC_EXTRA the sender's definition has, or says the frame was damaged, and an unknown
  message ID names the upstream dialect that defines it. Filter with
  `mavlink_proto.crc_bad` and `mavlink_proto.unknown_msgid`.

## 0.6.0 (2026-12-17)

**New**
- `mavforge demo`: see what `inspect` finds without hardware. It builds a short made-up
  log (a companion computer whose DRONE_HEALTH sender is one field rename behind, and a
  few lost frames) and runs the real inspector on it; `--save` writes the log, which the
  studio's Inspect log tab also opens. The tab has a **Try a demo log** button that shows
  the same report in the browser. The studio's starting project is now the same as
  `examples/drone_health.xml`.
- Studio: an **Inspect log** tab. Open a `.tlog` or raw capture and see every message
  decoded with the project's dialect and why each dropped one is dropped: the same report
  as `mavforge inspect`. In the hosted studio the log is read in the browser and never
  uploaded.
- `mavforge --help` lists the commands by task, with `doctor` and `inspect` first under
  "Messages not arriving? Start here", followed by examples. The website's CLI reference
  uses the same groups.
- `mavforge doctor --can DEVICE` (prototype): listens to a DroneCAN bus through an SLCAN
  adapter or an ArduPilot flight controller in SLCAN mode, in listen-only mode. It lists
  each node's health, mode, uptime and messages, and battery readings, and reports nodes
  waiting for a node ID with no allocator, restarts, duplicate node IDs, damaged transfers,
  a silent bus (with the usual causes) and a port that speaks MAVLink instead. Checked
  against libcanard's own frames and against ArduCopter and AP_Periph in SITL.
- `mavforge decode` explains a frame with a bad checksum: a receiver using your dialect
  would drop it, and the CRC_EXTRA the sender's checksum fits (from that one frame), or
  that no CRC_EXTRA fits, so the frame is damaged. The JSON gains `sender_crc_extra`.

- `mavforge new --example` writes the example dialect the README uses
  (`examples/drone_health.xml`), so its commands work after `pip install`.

**Fixed**
- Windows: `mavforge docs` and the kit commands wrote files in the ANSI code page, so a
  dialect with non-Latin text failed, and wrote CRLF line endings, so the kits' bash setup
  scripts failed on Linux (`/bin/bash^M`). They now write UTF-8 with LF. A report redirected
  to a file prints characters the code page lacks as `?` instead of failing. A missing log
  given as `C:\...` is reported as a missing file. CI now runs the tests on Windows and macOS.
- The studio's starting example used message id 42000, which icarous.xml uses, so a new
  visitor's first screen showed a warning. It now uses 43100, like `examples/drone_health.xml`.
- `mavforge inspect` on a long log used about ten times the file's size in memory (580 MB
  for a 54 MB, 1.1 million-frame .tlog); frames now go to the report as they are read
  (84 MB for the same log), and decoding is about three times faster (14.4 s to 4.9 s on it).
  The report is unchanged. The studio's Inspect log tab gains the same.
- `mavforge new` no longer overwrites an existing file; `--force` does.
- `mavforge doctor /dev/ttyACM1` on a port that does not exist said "No permission to open";
  it now says the device does not exist and how to list the ports.
- `mavforge inspect` on a log file that does not exist said it didn't know how to open it;
  it now says there is no such file. A serial port that cannot be opened now says why and
  points to `mavforge doctor`.

## 0.5.1 (2026-12-15)

**New**
- Pin the upstream definitions. `mavforge fetch-definitions --ref` takes a branch, tag or
  commit of mavlink/mavlink, and `check --fetch-definitions --definitions-ref` (the
  Action's `definitions-ref` input) does the same in CI, so a check gives the same answer
  every day. The commit the files came from is recorded next to them; `mavforge check`
  prints it and SARIF output carries it. Fetching into a folder filled before removes files
  the new ref no longer has.

**Fixed**
- pymavlink 2.4.50 or newer is now required (and below 2.5). Older versions reject the
  `maxValue` attribute that current upstream `common.xml` uses, so code generation failed
  when an older pymavlink was already installed. CI also runs on the oldest allowed
  versions, weekly against upstream, and against pymavlink's development branch, where
  the ArduPilot Lua modules already match the new mavgen output for all 381 messages.

## 0.5.0 (2026-12-15)

**New**
- `mavforge doctor`: no heartbeat from the flight controller? It checks a companion
  computer's or radio's link step by step and gives the fix for each problem: the
  Raspberry Pi or Jetson serial setup (UART on, serial console, getty, `nvgetty`),
  ModemManager, port permissions, other programs holding the port, the baud rate (it
  listens for a real HEARTBEAT at each common rate), MAVLink 1, and whether the link works
  in both directions (a one-way TX/RX link, or a flight controller that requires signing).
  It also checks network links (`udpin:`, `tcp:`). It changes nothing; `--json` for scripts.
- A documentation section on the website: guides for every command and integration kit, a
  reference of every check code, and a CLI reference generated from the program's help.
- `pyserial` is now a dependency, so serial ports work after a plain `pip install mavforge`.

**Fixed**
- `mavforge inspect` no longer calls frames damaged when they were trimmed after their
  checksum was computed. QGroundControl logs a re-serialised copy of each frame, which drops
  the payload's trailing zero bytes but keeps the original checksum, so frames from senders
  that do not trim (a SiK radio's RADIO_STATUS) fail the checksum in the .tlog. These were
  reported as `CORRUPTED` ("check baud rate, wiring, radio range"), or now and then as a
  `CRC_MISMATCH` with a made-up CRC_EXTRA. They are now `TRIMMED_AFTER_CRC`: the data is
  intact and decodes, and the finding names the logger instead of the link. On one real
  30-minute flight log this accounts for all 1,390 rejected RADIO_STATUS frames.
- `mavforge inspect` no longer reports sequence "loss" for a ground station's own messages
  (86% on a real flight log, from QGroundControl's messages in its .tlog): they skip and
  interleave sequence numbers for reasons unrelated to the link, so senders whose HEARTBEAT
  says MAV_TYPE_GCS are left out of the loss count. For other senders whose sequence keeps
  stepping backwards it reports `SEQUENCE_INTERLEAVED` (info) instead of loss: several
  counters, or two devices sharing a system and component ID.

## 0.4.0 (2026-12-14)

**New**
- MAVLink 2 signing. `mavforge signing key` makes a key (random, or from a passphrase the
  way MAVProxy's `signing setup` does), `signing setup` prints the SETUP_SIGNING frame that
  stores it on a vehicle, and `signing sign` / `signing verify` work on single frames.
  `inspect --key` (or `--passphrase`, or `$MAVFORGE_SIGNING_KEY`) verifies every signed frame
  per stream and reports bad signatures (`SIGNATURE_BAD`), replayed timestamps
  (`SIGNATURE_REPLAY`) and unsigned frames (`UNSIGNED`). `simulate` and `command` can sign
  the frames they print. Signatures match pymavlink byte for byte, and an opt-in test gives
  ArduCopter SITL a key with the SETUP_SIGNING frame and verifies what it sends.
- Command designer. In the studio, each entry of a `MAV_CMD` enum opens a parameter table
  (label, units, enum, range, default, description for param1 to param7) and flags
  (`hasLocation`, `isDestination`, `mission`, `command`). `mavforge command` lists a dialect's
  commands and encodes any of them as `COMMAND_LONG` or `COMMAND_INT`, with parameters given
  by index or label, range-checked, and enum entries accepted by name. New validator checks:
  `CMD_ID_RANGE`, `CMD_PARAM_INDEX`, `CMD_PARAM_DUPLICATE`, `CMD_PARAM_NUMBER`,
  `CMD_PARAM_RANGE`, `CMD_PARAM_DEFAULT`, `CMD_PARAM_ENUM`, `CMD_ATTRIBUTE`,
  `CMD_DESTINATION`, `CMD_PARAM_LABELS`, and unknown parameter units.
- Link budget. `mavforge budget` adds up the bytes per second of the message rates you plan
  (`--rate NAME=HZ`, `--plan FILE.json`) or measures them from a `.tlog` (`--from-log`), and
  compares them with the link (`--baud` or `--bytes-per-sec`, `--efficiency`, `--headroom`,
  `--signed`). `--strict` exits 1 when the plan does not fit. The studio has a Budget tab.
- Studio API: `budget`, `commands` and `command` endpoints.

**Fixes**
- Enum entry attributes (`hasLocation`, `isDestination`, `mission`, `command`, ...) are now
  kept when a dialect is read and written; before, they were dropped.
- Attribute names in a project (field attributes, command parameters, `deprecated`) are
  checked. Before, a crafted project sent to the studio API could inject XML into the
  generated dialect file.

## 0.3.0 (2026-12-14)

**New**
- `mavforge inspect`: decode a live link (UDP, TCP, serial) or a telemetry log
  (`.tlog`) with your dialect, and explain every message a receiver using it would
  drop. For a checksum mismatch it recovers the sender's CRC_EXTRA and names the
  upstream definition or the git commit of your dialect it matches. It also names
  missing includes, unknown IDs, damaged and lost frames, signing, and non-MAVLink
  data on the port. `--expect` and `--strict` make it usable in hardware-in-the-loop
  CI; `--record` saves a live capture as a `.tlog`.
- Private dialects: `--private-definitions DIR` (or `$MAVFORGE_PRIVATE_DEFINITIONS`, and the
  GitHub Action's `private-definitions` input) checks your dialects against your
  organisation's own forks and vendor dialects as well as upstream. Clashes are reported as
  `MSG_ID_PRIVATE` / `MSG_NAME_PRIVATE`, or as errors when you include the private dialect;
  `suggest-id` avoids private IDs; a private file replaces an upstream file of the same name.
- The PX4 kit is now tested inside PX4: an end-to-end test (`PX4_DIR`) applies
  the kit to PX4 v1.17, builds SITL and checks both directions field by field (ground
  station to uORB through the receiver handler, and uORB back out through the stream).
  A CI workflow runs it when the kit changes and weekly against PX4 `main`.
- README badges, issue forms for bugs and feature requests, and a contributing guide.
- Package metadata uses an SPDX licence expression (`Apache-2.0`), as current setuptools requires.

**Fixes**
- Validating an upstream dialect no longer reports false problems. A bitmask enum
  with flags wider than a field (upstream's `GIMBAL_DEVICE_INFORMATION.cap_flags`, whose
  high flags live in `cap_flags2`) is now a warning, not an error. Commands that upstream
  already defines are no longer reported as sitting in another dialect's ID block. Every
  upstream dialect now validates without errors.
- Generated code now builds for every dialect published upstream (a new test builds
  each integration for each one). Fixed: the Mission Planner plugin did not compile when
  a message had no numeric fields; the ArduPilot example script was invalid Lua for a
  message with only target fields; the MAVSDK client did not compile when an enum entry
  name started with a digit after its prefix, when two entries mapped to the same name,
  or when a bitmask had flags above 32 bits.
- A non-numeric `<version>` or `<dialect>` is reported as a parse error instead of a crash.
- `mavforge generate --lang` accepts language names in any case (`python`, `c++11`).
- PX4 kit guide: corrected the note on which dialect PX4 builds against. Most boards
  use `common`, not `development`; only the `mavlink-dev` configurations use `development`.

## 0.2.1 (2026-12-11)

Hardening release, from a round of property-based, fuzz and hostile-input testing.
Upgrading is recommended for everyone, especially if you run `mavforge serve`.

**Fixes**
- The studio API no longer crashes on malformed projects (for example a list where
  text is expected); every value is type-checked and a clear error is returned.
- Include names must be plain file names such as `common.xml`. Before, a crafted
  include could point the local server at files outside the definitions folder.
- An empty project no longer makes mavgen exit the server process; it is now a
  validation error (`DIALECT_EMPTY`).
- MAVSDK kit: the embedded dialect XML can no longer be cut short by text in a
  description.
- Newlines in descriptions (possible through the studio or API) can no longer escape
  generated comments in the MAVSDK, ArduPilot, PX4, QGroundControl and Mission
  Planner kits.
- Command parameter labels that are language keywords (such as `float`) no longer
  break the generated C++ and C#.
- The studio is usable on phones: one scrolling column instead of a squeezed
  three-pane layout.

**New checks**
- The validator reports text that breaks mavgen's generated code: `${`, `*/`,
  backslashes, double quotes in labels and units, and enum descriptions ending in
  a double quote (`TEXT_*` codes). No upstream dialect uses any of these.
- `mavforge generate`, `docs`, `bundle` and the kit commands refuse dialects with
  validation errors, as the studio already did, and report code-generation errors
  without a Python traceback.

**Testing**
- Property-based tests check random messages against pymavlink (checksums, layout,
  byte-identical frames, round trips); MAVLink 1 framing with extension fields is
  checked against the C library.
- Fuzz tests for the decoder, the XML reader (including XXE and entity bombs) and
  every studio API endpoint; hostile-text tests compile every generated output.
- CI runs on Ubuntu 24.04 and now compiles the MAVSDK client too.

## 0.2.0 (2026-12-09)

First public release.

- **Studio** in the browser (https://arnavv456.github.io/mavforge/studio/) and locally
  (`mavforge serve`): message and enum designer, live validation, wire layout,
  packet simulator and decoder, diff, merge, code generation.
- **Validation** against every upstream dialect: ID and name clashes, IDs inside
  blocks allocated to other vendors or reserved (parsed from `all.xml`), payload
  limits, units, reserved words.
- **Advisor** that points out when a standard message would do.
- **Compatibility diff** with rename detection; **`mavforge check`** for CI, a
  reusable GitHub Action with pull-request annotations and SARIF, and pre-commit hooks.
- **Code generation** through mavgen: C, C++11, Python, Java, C#, TypeScript,
  JavaScript, Lua, Swift; Markdown and HTML docs.
- **Integration kits:** ArduPilot (firmware setup, Lua modules and example script),
  Mission Planner plugin, PX4 (uORB, streams, receivers), MAVSDK v4.4 typed client
  with command helpers, QGroundControl Fly View panel, Wireshark dissector.
