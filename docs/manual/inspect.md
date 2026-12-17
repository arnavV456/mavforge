# Inspect a link or log

When a custom message does not arrive, the receiver usually says nothing: a frame
whose checksum does not match, or whose ID it does not know, is dropped silently.
`mavforge inspect` reads the raw bytes, decodes them with your dialect, and explains
everything a receiver using that dialect would drop.

```bash
mavforge inspect my_dialect.xml flight.tlog                         # a log from Mission Planner, QGC or MAVProxy
mavforge inspect my_dialect.xml udpin:0.0.0.0:14550 --show          # live; also tcp:, tcpin:, udpout:, serial:/dev/ttyUSB0:57600
mavforge inspect my_dialect.xml tcp:127.0.0.1:5760 --heartbeat --duration 30 --record sitl.tlog
```

No log at hand? `mavforge demo` (from version 0.6) builds a short made-up log, in which a
companion computer's sender is one field rename behind the dialect, and shows the report
below for it. `mavforge demo --save demo.tlog` keeps the log to try the commands above on.

```
flight.tlog (tlog): 442 frames, 14.9 s
Dialect: mf_test (with common.xml, standard.xml, minimal.xml)

       ID  Message                       Frames      Rate  Status
        0  HEARTBEAT                         17    1.1 Hz  ok
       30  ATTITUDE                          51    3.4 Hz  ok
      163  AHRS                              26    1.7 Hz  DROPPED: not in your includes
      ...
    43100  MF_HEALTH                         13    0.9 Hz  DROPPED: checksum (definition differs)

Findings
  DROP MF_HEALTH (43100): 13 of 13 frames fail the checksum, so a receiver using your definition drops
       them. The frames are intact: the sender's CRC_EXTRA is 159, yours is 52. The sender was built
       from a different definition of MF_HEALTH (field types, names, order or array lengths differ). It
       matches your dialect at commit 679dc09b5 ("Add MF_HEALTH"), 2 commits ago. Rebuild both sides
       from the same dialect.
  DROP 5 messages (AHRS, SIMSTATE, AHRS2, EKF_STATUS_REPORT, ESC_TELEMETRY_1_TO_4) are not in your
       dialect or its includes, so a receiver using your dialect drops them (189 frames). Defined in
       ardupilotmega.xml: add <include>ardupilotmega.xml</include> to decode them.
```

(ArduCopter SITL running the generated Lua script, recorded with `--record`; the
dialect's vibration field was later changed from three axes to two, and the firmware
was not rebuilt.)

What it works out:

- **Checksum mismatch.** For a message your dialect defines, a failing checksum
  usually means the two sides were built from different definitions. The last step
  of MAVLink's checksum can be inverted, so the inspector recovers the CRC_EXTRA the
  sender used and compares it with yours. If it matches an upstream definition, or
  an earlier version of your dialect file in git, it says which one.
- **Missing includes and unknown IDs.** Messages your dialect does not define are
  named from the upstream dialects, grouped by the include that would decode them.
  An upstream ID the sender uses for a different message is reported as a clash.
- **Link problems.** Damaged frames (no CRC_EXTRA fits), lost frames (gaps in each
  sender's sequence numbers), signed frames, unknown incompatibility flags, MAVLink 1
  frames with the wrong length, payloads longer than your definition (the sender has
  extension fields you lack), and anything on the port that is not MAVLink. Text is
  shown as text, which catches a boot console sharing the port.
- **Signing.** With `--key` (or `--passphrase`), every signature and timestamp is
  checked; see [Signing](signing.html).

For hardware-in-the-loop CI, `--expect MESSAGE` exits 1 unless that message arrives
and decodes, and `--strict` exits 1 if anything would be dropped. `--json` prints
the full report. Rates use the log's timestamps, so a `.tlog` reports the rates the
vehicle sent, not how fast the file was read. ArduPilot DataFlash logs (`.bin`) are
not MAVLink, and the inspector says so.

## In the studio

The studio's **Inspect log** tab runs the same inspection on a `.tlog` or raw capture
with the project you are editing, so you can try a fix to the dialect and re-check the
log at once. In the [hosted studio](../studio/) the log is read by Python running in
your browser and never leaves your computer. Live links, signing checks and the match
against your dialect's git history need the command line.

## Sources

| Source | Example |
|---|---|
| Telemetry log from Mission Planner, QGroundControl or MAVProxy | `flight.tlog` |
| Raw capture (bytes as they came off the wire) | `capture.bin` |
| UDP, listening | `udpin:0.0.0.0:14550` |
| UDP, to a host and port (add `--heartbeat` so the other end starts sending) | `udpout:192.168.1.10:14550` |
| TCP, connecting (SITL's first serial port, a telemetry server) | `tcp:127.0.0.1:5760` |
| TCP, listening | `tcpin:0.0.0.0:5760` |
| Serial | `serial:/dev/ttyUSB0:57600`, or a bare `/dev/ttyACM0` or `COM3` |

Every finding's code is explained on the [check codes](checks.html#inspector) page.
