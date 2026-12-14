# 0009. Each integration kit is checked against the real program

Date: 2026-12-09 · Status: accepted

**Context.** Generated starter code that does not build is worse than none. Each target
loads messages differently: ArduPilot compiles them from `all.xml`, Mission Planner has a
runtime table, MAVSDK loads XML at runtime, QGroundControl and PX4 compile them in.

**Decision.** Each kit uses the least invasive route its target allows:

- ArduPilot: `setup_ardupilot.sh` adds the dialect to `all.xml` (required: even Lua gets
  CRC_EXTRA and lengths from the firmware), plus Lua modules and an example script.
- Mission Planner: one C# file compiled at start-up that replaces `MAVLINK_MESSAGE_INFOS`
  at runtime; no rebuild. Targets net472 and C# 7.3, which Mission Planner's Roslyn uses.
- MAVSDK: typed C++ over `MavlinkDirect` (runtime XML); MAVSDK 4.4 or later.
- QGroundControl: a custom-build overlay, and a mavlink checkout at QGC's pinned commit.
- PX4: uORB message, stream, receiver and a written guide (PX4 needs source changes).

Every kit is compiled or run against the real program or a faithful stub: ArduPilot
and PX4 SITL, Mission Planner's own MAVLink library built from source, a real MAVSDK
build, Qt 6 for QGC's C++ and QML, tshark for Wireshark.

**Consequences.** Kits are described as starter code. The PX4 kit is tested in SITL in CI
but is still starter code, and public material says so. `test_vendor_dialects.py`
builds every kit for every upstream vendor dialect; it found three generator bugs when
added.
