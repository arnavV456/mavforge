# Mission Planner

```bash
mavforge missionplanner my_dialect.xml -o missionplanner_plugin
```

`mavforge missionplanner` writes one C# file. Copy it into Mission Planner's
`plugins` folder and restart: Mission Planner compiles plugins at start-up, so
there is nothing to build. The plugin adds the dialect to Mission Planner's
message table (`MAVLink.MAVLINK_MESSAGE_INFOS`), after which the messages:

- pass the CRC check instead of being dropped, and appear by name with every field
  in the MAVLink Inspector;
- fill Mission Planner's custom fields (Quick tab) with their numeric values;
- are listed live in a window from the Flight Data map's right-click menu;
- can be sent with `Send.Packet(...)`, and custom `MAV_CMD`s with typed helpers.

The plugin targets .NET Framework 4.7.2 and C# 7.3, the versions Mission Planner compiles
plugins with. In CI it is compiled against Mission Planner's own MAVLink library, built
from source, and its frames are checked byte for byte against MAVForge's.

Step by step: [the ArduPilot and Mission Planner tutorial](../tutorials/ardupilot-mission-planner.html).
