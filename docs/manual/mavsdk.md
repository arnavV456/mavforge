# MAVSDK

```bash
mavforge mavsdk my_dialect.xml -o mavsdk_kit
cd mavsdk_kit && cmake -B build && cmake --build build
./build/dh_example udpin://0.0.0.0:14540
```

writes a typed C++ client over MAVSDK's `MavlinkDirect` plugin (MAVSDK 4.4 and later).
MavlinkDirect loads message definitions at runtime, so you do not rebuild MAVSDK with
your dialect: the generated header embeds the dialect's XML and converts the JSON field
values MavlinkDirect uses into plain C++ structs.

```
mavsdk_kit/
  dh_client.hpp     the client
  example.cpp       sends and subscribes to each message
  CMakeLists.txt
  README.md
```

- `send_<message>(value)` and `subscribe_<message>(callback)` for each message.
- Typed helpers for the dialect's custom `MAV_CMD`s, built on `MavlinkDirect::send_command`.
- NaN and infinite floats arrive from MAVSDK as JSON `null`; the client turns them back
  into NaN instead of throwing.

Requires MAVSDK 4.4+ and nlohmann/json (`apt install nlohmann-json3-dev`).

## This is starter code

Read the header before depending on it. It compiles with `-Werror` against headers that
mirror MAVSDK 4.4's `MavlinkDirect` API, and an opt-in end-to-end test links it against
a real MAVSDK 4.4 build: a fake autopilot sends HEARTBEAT and a custom message (with NaN
floats), the client decodes it, and a custom command goes out and comes back
acknowledged. That test runs locally, not in CI (building MAVSDK takes about 10 minutes).
