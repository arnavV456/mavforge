# 0003. Generate code with mavgen; check our own codec against references

Date: 2026-12-09 · Status: accepted

**Context.** Writing our own code generators for nine languages would produce code that
differs from what every autopilot and ground station is built with. But the studio,
`simulate` and `inspect` need to encode and decode frames without generating code first.

**Decision.** Code generation drives pymavlink's `mavgen`, the reference generator
(`codegen.py`). MAVForge has its own small codec (`types`, `wire`, `crc`, `codec`) for
simulation and inspection, and every part of it is tested against pymavlink, mavparse
and C compiled from mavgen output (`test_reference.py`, `test_property.py`).

**Consequences.** mavgen's bugs are our bugs (see 0007). It calls `sys.exit()` on schema
errors, so `codegen.py` catches `SystemExit`. Any change to CRC, layout or encoding needs
a reference test, not only a test against MAVForge itself.
