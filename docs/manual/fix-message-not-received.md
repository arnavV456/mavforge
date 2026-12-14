# Custom MAVLink message not received

You added a message to your dialect and the sender sends it, but the ground station,
companion computer or autopilot never shows it. MAVLink receivers drop messages they
cannot use without any error, so every cause below looks the same from the outside. This
page lists the causes from most to least common and shows how to tell which one you have.

## The quick check

Record the link (a `.tlog` from Mission Planner or QGroundControl, or live) and read it
with your dialect:

```bash
pip install mavforge
mavforge fetch-definitions
mavforge inspect my_dialect.xml flight.tlog                  # a log
mavforge inspect my_dialect.xml udpin:0.0.0.0:14550 --show   # live
```

[`mavforge inspect`](inspect.html) shows every message on the link. For each one a receiver
using your dialect would drop, it says why: causes 1, 2 and 3 below. If the message is not
in its list at all, it was never sent: see causes 4 to 6.

Nothing to install: import your dialect into the [studio](../studio/) and open the log
in its **Inspect log** tab. The log is read in your browser and is not uploaded.

## 1. The receiver does not know the message

A receiver can only decode messages compiled into it, or loaded at run time. The frame
arrives, but the receiver does not know the ID and drops the frame.

| Receiver | What it needs |
|---|---|
| ArduPilot (including Lua scripts) | The dialect added to `modules/mavlink/message_definitions/v1.0/all.xml` and the firmware rebuilt. Lua scripts get each message's CRC and length from the firmware, so they cannot handle messages the firmware does not know. See [ArduPilot](ardupilot.html) |
| PX4 | The dialect compiled in and a receiver handler added. See [PX4](px4.html) |
| Mission Planner | The message registered at run time, for example by a plugin. See [Mission Planner](missionplanner.html) |
| QGroundControl | A custom build with the dialect. See [QGroundControl](qgc.html) |
| pymavlink, MAVProxy | The dialect selected: `mavutil.mavlink_connection(url, dialect="my_dialect")`, or `MAVLINK_DIALECT=my_dialect` in the environment, with the generated module installed |
| MAVSDK | The XML loaded with `MavlinkDirect`. See [MAVSDK](mavsdk.html) |

The same thing happens with messages from standard dialects. Here is `inspect` reading
ArduCopter SITL with a dialect that includes only `common.xml`:

```console
$ mavforge inspect common_only.xml tcp:127.0.0.1:5790 --heartbeat --duration 20
tcp:127.0.0.1:5790: 1017 frames, 20.1 s
Dialect: common_only (with common.xml, standard.xml, minimal.xml)

       ID  Message                       Frames      Rate  Status
        0  HEARTBEAT                         22    1.1 Hz  ok
       ...
      152  MEMINFO                           36    1.8 Hz  DROPPED: not in your includes
      163  AHRS                              36    1.8 Hz  DROPPED: not in your includes
      ...
    11030  ESC_TELEMETRY_1_TO_4              57    2.8 Hz  DROPPED: not in your includes

Findings
  DROP 6 messages (MEMINFO, AHRS, SIMSTATE, AHRS2, EKF_STATUS_REPORT, ESC_TELEMETRY_1_TO_4) are not in
       your dialect or its includes, so a receiver using your dialect drops them (305 frames). Defined
       in ardupilotmega.xml: add <include>ardupilotmega.xml</include> to decode them.
```

For a message that no upstream file defines, `inspect` reports it as an unknown ID. That
means the sender's dialect has it and yours does not.

## 2. Sender and receiver were built from different definitions

Each side computes a checksum seed, CRC_EXTRA, from the message's name and its fields'
types, names and order. If someone renamed a field, changed a type, or added a field
before `<extensions/>`, and then rebuilt only one side, every frame fails the checksum and
is dropped. `inspect` reports `DROPPED: checksum (definition differs)` and names the
definition (or the git commit of your dialect) the sender was built from. See
[MAVLink CRC errors](fix-crc-errors.html) for the details.

To stop it happening again, build every side from one copy of the dialect, and run
[`mavforge check`](compatibility.html) in CI, which flags changes that break the wire format.

## 3. The link is MAVLink 1

MAVLink 1 frames have an 8-bit message ID. A custom message almost always has an ID
above 255, so it cannot be sent over MAVLink 1 at all; extension fields and signing are
also MAVLink 2 only. An ArduPilot port set to MAVLink 1 still sends heartbeats, so the
link looks healthy. `mavforge doctor` on ArduCopter SITL with `SERIAL0_PROTOCOL = 1`:

```console
$ mavforge doctor tcp:127.0.0.1:5790
Checking the link to the flight controller (this changes nothing)...
     Checking tcp:127.0.0.1:5790
OK   Heartbeat on tcp:127.0.0.1:5790
       ArduPilot, quadrotor, system 1 component 1 (MAVLink 1).
WARN The flight controller sends MAVLink 1
       MAVLink 1 cannot carry message IDs above 255, extension fields or signing.
       fix: ArduPilot: SERIALn_PROTOCOL = 2 (MAVLink 2) instead of 1. PX4 switches to MAVLink 2 when the other side does.
OK   Two-way link
       The flight controller answered a request (accepted), so this computer's transmit line
       reaches it.

The link works in both directions.
```

Set `SERIALn_PROTOCOL = 2` on the port. On the computer side, make sure your library
sends MAVLink 2 too (pymavlink: `MAVLINK20=1` in the environment).

## 4. It is never sent

If `inspect` does not list the message at all, the sender is not sending it:

- **ArduPilot Lua:** scripting is off (`SCR_ENABLE = 1`, then reboot), the script is not in
  the `scripts` folder, or it stopped with an error. The error is shown in the ground
  station's Messages tab.
- **PX4:** a stream exists but is not started on that link. Start it with
  `mavlink stream -d <device> -s <NAME> -r <rate>`, or add it to the stream list for that
  link mode in the PX4 source.
- **Your own code:** the send call fails silently because the message is unknown to the
  library you send with (cause 1, on the sending side).

## 5. It is sent, but not to this receiver

MAVLink systems forward messages between links, but a message with `target_system` and
`target_component` fields is meant for one component, and others may ignore it. Check that
the target IDs match the receiver's system and component IDs (`inspect --show` prints the
sender's system and component ID and the fields of each of your messages as they arrive). On a companion computer, check that
mavlink-router or MAVProxy forwards the link the message arrives on.

## 6. There is no room on the link

A serial link at 57600 baud carries at most 5,760 bytes per second (10 bits per byte), and a
telemetry radio adds its own framing on top. If the
streams you ask for need more than that, the radio or the sender drops frames, and the
messages sent least often suffer first. Add up what you send with
[`mavforge budget`](budget.html), or measure it from a log with `--from-log`.

## Still stuck?

Run `mavforge inspect my_dialect.xml flight.tlog --json` and include the output when you ask
for help in the ArduPilot or PX4 forums. Open a
[MAVForge issue](https://github.com/arnavV456/mavforge/issues/new/choose) if you think
`inspect` got it wrong.
