# 0020. Every number and example in the docs comes from a real run

Date: 2026-12-09 · Status: accepted

**Context.** Documentation that shows made-up output loses trust as soon as someone tries
it.

**Decision.** Example output in docs, tutorials, the README and release notes is copied
from a real run (SITL, a real log, pymavlink). Limits of the tools are stated plainly.

**Consequences.** When behaviour changes, the examples are re-run, not edited by hand.
