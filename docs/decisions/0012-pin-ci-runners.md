# 0012. CI runners are pinned to ubuntu-24.04

Date: 2026-12-10 · Status: accepted

**Context.** When `ubuntu-latest` moved to 26.04, `tshark` and `nlohmann-json3-dev` were
no longer found, and the Wireshark and MAVSDK compile tests failed.

**Decision.** Every workflow uses `runs-on: ubuntu-24.04`.

**Consequences.** Moving to a newer image is a deliberate change: check that those
packages install and that no test is newly skipped.
