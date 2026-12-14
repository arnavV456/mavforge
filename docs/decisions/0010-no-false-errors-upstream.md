# 0010. Every upstream dialect validates with zero errors

Date: 2026-12-11 · Status: accepted

**Context.** A validator that reports errors on ArduPilot's or common.xml's own messages
teaches people to ignore it.

**Decision.** Rules are tuned until every upstream dialect validates with 0 errors. A
bitmask whose high flags do not fit the field is a warning (upstream keeps them for a
wider field). Commands upstream already defines are not reported as new allocations.

**Consequences.** A new rule must be run over all upstream dialects before it ships.
