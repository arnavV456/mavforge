# 0006. MAVLink 1 frames drop extension fields, as the C library does

Date: 2026-12-10 · Status: accepted

**Context.** MAVLink 1 has no extension fields. The C library leaves them out of v1
frames; pymavlink's `force_mavlink1` keeps them. The two disagree.

**Decision.** MAVForge follows the C library, because that is what autopilot firmware
runs. Tested against compiled C.

**Consequences.** A v1 frame from pymavlink with extensions has a different length from
ours; `inspect` reports v1 length mismatches rather than treating them as damage.
