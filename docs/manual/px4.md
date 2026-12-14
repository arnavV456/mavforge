# PX4

```bash
mavforge px4 my_dialect.xml -o px4_kit
```

writes starter files for adding the dialect to PX4, with a step-by-step guide:

```
px4_kit/
  dh.xml                              the dialect
  README.md                           the guide
  msg/DroneHealth.msg                 a uORB topic per message
  streams/DRONE_HEALTH.hpp            a MavlinkStream per message (vehicle to ground)
  receiver/drone_health.snippet.cpp   a receiver handler (ground to vehicle)
```

The guide covers:

1. Copying the dialect into `src/modules/mavlink/mavlink/message_definitions/v1.0/` and
   selecting it for your board with `CONFIG_MAVLINK_DIALECT="dh"` in its `.px4board` file.
2. Adding the uORB `.msg` files to `msg/` and `msg/CMakeLists.txt`.
3. Registering the streams in `mavlink_messages.cpp`, and turning one on with
   `mavlink stream -d /dev/ttyACM0 -s DRONE_HEALTH -r 10`.
4. Adding the receiver handler to `mavlink_receiver.h/.cpp`.
5. Building with `make px4_sitl`.

## This is starter code

Read the files before merging them. The stream copies fields one to one from a uORB
topic, and something has to publish that topic: a module of yours, or the receiver
handler. Decide where each field's data really comes from.

`CONFIG_MAVLINK_DIALECT` replaces the dialect your board was built with, so your dialect
must include what the board used: `common.xml` for most boards, `development.xml` for the
`mavlink-dev` configurations.

## Tested against

In CI, the kit for `tests/fixtures/mf_test.xml` is applied to a pinned PX4 v1.17 tree by
following the guide step by step, PX4 SITL is built and booted with its built-in
simulator, and a ground station sends both custom messages: the receiver handlers publish
them to uORB, `MAV_CMD_SET_MESSAGE_INTERVAL` turns on the kit's streams, and every field
comes back unchanged. The same test runs weekly against PX4 `main`.
