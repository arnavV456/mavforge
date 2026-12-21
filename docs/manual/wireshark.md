# Wireshark

```bash
mavforge wireshark my_dialect.xml --udp-port 14550 -o wireshark
wireshark -X lua_script:wireshark/my_dialect.lua
```

`mavforge wireshark` runs mavgen's Wireshark target for the dialect (and its
includes) and rebinds the dissector to your ports (`--udp-port`, `--tcp-port`,
repeatable). Load it with `wireshark -X lua_script:my_dialect.lua` or copy it
into Wireshark's plugins folder; the generated README has the paths.

## Checksum check

A receiver drops any frame whose checksum, seeded with its own CRC_EXTRA for the message,
does not match. mavgen's dissector shows the checksum but never verifies it, so a frame
from a sender with a different copy of the dialect looks normal in Wireshark. The
dissector MAVForge generates recomputes the checksum with the dialect's CRC_EXTRA for
every message in the dialect and its includes, and marks each frame:

- **Good:** the receiver would accept it.
- **Bad,** with the CRC_EXTRA that does produce the frame's checksum: the sender's
  definition of the message differs (a renamed, retyped or reordered field), and a
  receiver using this dialect drops it. If no CRC_EXTRA produces the checksum, the frame
  was damaged in transit.
- **Not checked:** the message ID is not in the dialect or its includes, so a receiver
  drops it. If an upstream dialect defines the ID, the expert item names it.

This is a frame from a sender one field rename behind `drone_health.xml`, as `tshark -V`
shows it:

```
    Message CRC: 0xd721
    [Checksum status: Bad (2)]
    [CRC_EXTRA in drone_health.xml: 52]
    [CRC_EXTRA that matches this frame: 164]
    [Expert Info (Error/Checksum): DRONE_HEALTH: checksum matches CRC_EXTRA 164, but drone_health.xml gives 52. The sender's definition of DRONE_HEALTH differs from this dialect, so a receiver using it drops the message]
```

Display filters:

| Filter | Shows |
|---|---|
| `mavlink_proto.crc_bad` | frames with a bad checksum |
| `mavlink_proto.unknown_msgid` | message IDs the dialect does not define |
| `mavlink_proto.crc_status == 1` | frames a receiver would accept |
| `_ws.expert.severity == error` | every error, from any protocol |

Analyze > Expert Information lists them all. For a whole log or a live link with a
summary per message, and the git commit of your dialect that matches the sender, use
[`mavforge inspect`](inspect.html).

Without `--udp-port` and `--tcp-port`, the dissector binds UDP 14550, 14580 and 18570 and
TCP 5760 to 5763. It is tested by loading it into real `tshark`, which must decode
MAVForge-encoded frames field by field (units, enum names, text) on the configured
ports only, and flag a frame from a sender one field rename behind, a damaged frame and
an unknown message ID.
