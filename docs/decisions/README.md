# Decision records

Why MAVForge is built the way it is. Each record gives the context, the decision and
its consequences. See [0001](0001-record-decisions.md) for how records are kept, and
[ARCHITECTURE.md](../../ARCHITECTURE.md) for how the parts fit together.

| # | Decision | Date |
|---|---|---|
| 0001 | [Record architecture decisions](0001-record-decisions.md) | 2026-12-15 |
| 0002 | [Python, Apache-2.0, permissive generated code](0002-python-and-apache-license.md) | 2026-12-09 |
| 0003 | [Generate code with mavgen; check our own codec against references](0003-mavgen-for-codegen.md) | 2026-12-09 |
| 0004 | [Upstream definitions are fetched, not bundled](0004-upstream-definitions-not-bundled.md) | 2026-12-09 |
| 0005 | [One API, served by FastAPI or run in the browser](0005-one-api-two-backends.md) | 2026-12-09 |
| 0006 | [MAVLink 1 frames drop extension fields, as the C library does](0006-mavlink1-drops-extensions.md) | 2026-12-10 |
| 0007 | [Text that breaks generated code is rejected or made safe](0007-hostile-text-and-mavgen-hazards.md) | 2026-12-10 |
| 0008 | [Every input is type-checked and include names are plain file names](0008-strict-input.md) | 2026-12-10 |
| 0009 | [Each integration kit is checked against the real program](0009-kits-verified-against-real-programs.md) | 2026-12-09 |
| 0010 | [Every upstream dialect validates with zero errors](0010-no-false-errors-upstream.md) | 2026-12-11 |
| 0011 | [ID blocks are parsed from comments in all.xml](0011-id-ranges-from-all-xml.md) | 2026-12-09 |
| 0012 | [CI runners are pinned to ubuntu-24.04](0012-pin-ci-runners.md) | 2026-12-10 |
| 0013 | [Releases go through a GitHub release and trusted publishing](0013-release-process.md) | 2026-12-09 |
| 0014 | [Upstream definitions can be pinned, and the commit is recorded](0014-pin-upstream-definitions.md) | 2026-12-15 |
| 0015 | [`inspect` recovers the sender's CRC_EXTRA](0015-inspect-recovers-crc-extra.md) | 2026-12-11 |
| 0016 | [`inspect` understands how ground stations log](0016-inspect-real-logs.md) | 2026-12-14 |
| 0017 | [`doctor` only reads, and proves the link with a real HEARTBEAT](0017-doctor-read-only.md) | 2026-12-14 |
| 0018 | [End-to-end tests: PX4 SITL in CI, ArduPilot and MAVSDK opt-in](0018-sitl-tests.md) | 2026-12-12 |
| 0019 | [Signing keys and signatures match MAVProxy and pymavlink](0019-signing-matches-mavproxy.md) | 2026-12-14 |
| 0020 | [Every number and example in the docs comes from a real run](0020-numbers-from-real-output.md) | 2026-12-09 |
| 0021 | [pymavlink is held to a tested range](0021-pymavlink-version-range.md) | 2026-12-15 |
| 0022 | [`doctor --can` listens through SLCAN and never transmits](0022-doctor-can-listen-only.md) | 2026-12-15 |
| 0023 | [Tests run on Windows and macOS; files are written UTF-8 with LF](0023-windows-and-macos.md) | 2026-12-17 |
| 0024 | [The Wireshark dissector checks checksums](0024-wireshark-checksum-check.md) | 2026-12-21 |
