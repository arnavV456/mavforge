# 0024. The Wireshark dissector checks checksums

Date: 2026-12-21 · Status: accepted

**Context.** The commonest way a custom message goes missing is a sender and receiver with
different copies of the dialect: the CRC_EXTRA differs, and the receiver drops the frame
without a word. mavgen's Wireshark dissector shows the checksum but never verifies it, so
the frame looks normal in a capture. A UAV engineer asked on LinkedIn for a way
to see these mismatches on the wire before a flight. `mavforge inspect` already does this
for logs and live links; Wireshark is where many engineers already look.

**Decision.** MAVForge post-processes mavgen's Lua rather than replacing it: it records
where each frame starts, calls a check after the checksum is shown, and inserts a table
of CRC_EXTRA for every message in the dialect and its includes (computed with
`crc.crc_extra`, the same as the encoder and inspector), an X.25 function, three fields
(`crc_status`, the dialect's CRC_EXTRA, the CRC_EXTRA that matches the frame) and two
expert items (`mavlink_proto.crc_bad`, `mavlink_proto.unknown_msgid`, which replaces
mavgen's own unknown-type item). A bad frame is explained by trying all 256 CRC_EXTRA
values on the last X.25 step: one that fits means a different definition; none means the
frame was damaged. Unknown IDs name the upstream dialects that define them.

**Consequences.** One frame can be misread: a damaged frame has a 1 in 256 chance of
matching some CRC_EXTRA. `inspect`, which sees every frame of a message, is the tool for a
firm answer, and the docs say so. The insertion depends on three exact lines of mavgen's
output; if mavgen changes them, the dissector is generated without the check and
`test_dissector_checks_checksums` fails. Like mavgen's code, the check uses Wireshark's
`bit` library. Tested in real tshark 4.2 (Lua 5.2), as in CI.
