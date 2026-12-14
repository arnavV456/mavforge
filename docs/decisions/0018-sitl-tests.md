# 0018. End-to-end tests: PX4 SITL in CI, ArduPilot and MAVSDK opt-in

Date: 2026-12-12 · Status: accepted

**Context.** Unit tests cannot prove a kit works in a real autopilot. Building ArduPilot,
PX4 or MAVSDK takes a long time.

**Decision.** PX4 SITL runs in CI in its own workflow, inside PX4's dev container,
against a pinned PX4 commit when the kit changes and against PX4 main every week (to
catch upstream API changes). A skipped test there counts as a failure. ArduPilot SITL and
MAVSDK end-to-end tests are opt-in (`ARDUPILOT_DIR`, `MAVSDK_PREFIX`) and are run locally
before releases that touch them.

**Consequences.** MAVForge's own venv is kept apart from the container's Python, whose
older pymavlink cannot parse current definitions.
