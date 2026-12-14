# ArduPilot

```bash
mavforge ardupilot my_dialect.xml -o ardupilot_kit
```

The kit end to end in ArduCopter SITL, with a breaking change caught by `mavforge check`:

<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/Tqf616xQYy0" title="MAVForge ArduPilot demo" loading="lazy" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>

`mavforge ardupilot` writes a kit for ArduPilot. ArduPilot (like QGroundControl)
compiles upstream `all.xml`, and even Lua scripts can only use messages compiled
into the firmware, so the kit has two parts:

- `setup_ardupilot.sh /path/to/ardupilot [scripts_dir]` adds the dialect to
  `modules/mavlink/.../all.xml`; with a scripts directory it also installs the Lua files.
- `scripts/`: one `mavlink_msg_<NAME>.lua` module per message (the format ArduPilot's
  `MAVLink/mavlink_msgs.lua` reads, including `extensions_start`) and an example
  script that sends the vehicle-to-GCS messages, receives the GCS-to-vehicle ones,
  and handles the dialect's custom `MAV_CMD`s with a `COMMAND_ACK`.

The README in the kit has the C++ equivalents (`GCS_MAVLINK::handle_message` and
`gcs().send_to_active_channels`).

## What the kit contains

For `examples/drone_health.xml` (dialect `dh`):

```
ardupilot_kit/
  dh.xml
  README.md
  setup_ardupilot.sh
  scripts/dh_example.lua
  scripts/modules/MAVLink/mavlink_msg_DRONE_HEALTH.lua
```

## Notes

- Lua scripting must be enabled (`SCR_ENABLE 1`) and the script copied to the `scripts/`
  folder next to where the firmware runs (the SD card on a board).
- ArduPilot's stream-rate parameters on current master are `MAV1_*` (formerly `SR0_*`).
- Tested in ArduCopter SITL: the script's message reaches the ground station, a ground
  station message reaches the script, and a custom `MAV_CMD` is acknowledged. See
  [How MAVForge is tested](testing.html).

Step by step, including Mission Planner:
[the ArduPilot tutorial](../tutorials/ardupilot-mission-planner.html).
