# No heartbeat from the flight controller

Mission Planner says "no heartbeat packets received", QGroundControl stays at
"Disconnected", or your MAVProxy, MAVSDK or pymavlink script waits forever in
`wait_heartbeat()`. A flight controller sends a HEARTBEAT once a second on every MAVLink
port, so if none arrives, the link itself is broken, not the messages on it. This page
goes through the causes for USB, telemetry radios, serial ports and network links. For a
Raspberry Pi or Jetson wired to TELEM2, see also
[Raspberry Pi gets no heartbeat](fix-no-heartbeat-pi.html).

## The one-command check

```bash
pip install mavforge
mavforge doctor                         # serial ports on this computer
mavforge doctor udpin:0.0.0.0:14550     # a network link
```

[`mavforge doctor`](doctor.html) tries each serial port at each common baud rate and
counts a rate as right only when a HEARTBEAT with a valid checksum arrives. It then asks
the flight controller for a message to check that the link works in both directions. It
changes nothing. On a working link (ArduCopter SITL):

```console
$ mavforge doctor tcp:127.0.0.1:5790
Checking the link to the flight controller (this changes nothing)...
     Checking tcp:127.0.0.1:5790
OK   Heartbeat on tcp:127.0.0.1:5790
       ArduPilot, quadrotor, system 1 component 1 (MAVLink 2).
OK   Two-way link
       The flight controller answered a request (accepted), so this computer's transmit line
       reaches it.

The link works in both directions.
```

## 1. Over USB

- **Wait for the bootloader.** A Pixhawk-style board starts in its bootloader for a few
  seconds after power-up, under a different USB device, before the flight firmware
  starts. Connect once it has finished booting.
- **Use the right port.** On Windows, check Device Manager for the board's COM port. On
  Linux it is usually `/dev/ttyACM0`, and `/dev/serial/by-id/` gives it a stable name.
- **The baud rate does not matter on USB**, but the protocol does: on ArduPilot, the USB
  port is `SERIAL0` and must be MAVLink (`SERIAL0_PROTOCOL = 2`).
- **Use a data cable.** Some USB cables carry power only: the board lights up but no
  device appears on the computer.
- **Close other programs.** Only one program can open a serial port. Mission Planner,
  QGroundControl and a script can't all hold the same USB port; let one of them forward
  the link (MAVProxy `--out`, mavlink-router, or Mission Planner's MAVLink mirror).

## 2. Over a telemetry radio or a serial port

- **Baud rate.** The computer must open the port at the rate the flight controller's
  port uses (ArduPilot `SERIALn_BAUD`, PX4 `SER_TELn_BAUD`). SiK telemetry radios default to
  57600 on their serial side. `doctor` tries every common rate.
- **Protocol.** The port must speak MAVLink: ArduPilot `SERIALn_PROTOCOL = 2`; on PX4, a
  `MAV_n_CONFIG` must point at the port.
- **Wiring.** TX goes to RX and RX to TX, with a common ground. If heartbeats arrive but the
  flight controller ignores what you send, the return wire is the problem; `doctor` reports
  this as a one-way link.
- **Radios.** Both radios of a SiK pair must have the same net ID, air speed and frequency
  settings, or they never link (their LEDs show it: solid green when linked).

## 3. Over a network (UDP or TCP)

- **The right port and direction.** A ground station listens on UDP 14550 by default. The
  sender (a simulator, MAVProxy, mavlink-router, a companion computer) must send to that
  computer's IP and port. `udpin:` listens and `udpout:` sends. Mixing them up is a common
  cause.
- **Nothing arrives at all.** `doctor` says so plainly:

```console
$ mavforge doctor udpin:0.0.0.0:14550
Checking the link to the flight controller (this changes nothing)...
     Checking udpin:0.0.0.0:14550
FAIL Nothing arrived on udpin:0.0.0.0:14550 in 3 s
       No bytes at all: the sender is not running, sends to another address or port, or a firewall
       drops it.
       fix: Check where the flight controller, router or simulator sends (for UDP, the IP and port it outputs to), and that this computer is listening there.

No heartbeat from a flight controller yet. Fix the FAIL items above, from the top.
```

- **One listener per port.** Two programs listening on the same UDP port split or steal
  the packets. Give each one its own port and forward to both.
- **Firewall.** Windows Defender Firewall often blocks inbound UDP for a new program. Allow
  the ground station or Python when Windows asks, or add a rule for the port.

## 4. Heartbeats arrive, but the ground station still won't connect

- **MAVLink 1 vs 2.** Heartbeats get through on MAVLink 1, but custom messages and signing
  don't. `doctor` warns when the flight controller sends MAVLink 1. See
  [Custom MAVLink message not received](fix-message-not-received.html).
- **Signing.** A flight controller that requires signing ignores unsigned commands, so
  parameter download and arming fail even though heartbeats arrive. See
  [signing not working](fix-signing.html).
- **Several vehicles or IDs.** Two devices with the same system and component ID on one network
  confuse ground stations. `mavforge inspect` reports it as `SEQUENCE_INTERLEAVED`.

## Still stuck?

Run `mavforge doctor --json` and include the output when you ask for help in the
ArduPilot or PX4 forums. Open a
[MAVForge issue](https://github.com/arnavV456/mavforge/issues/new/choose) if you think
`doctor` got it wrong.
