# No heartbeat? `mavforge doctor`

You have wired a Raspberry Pi, a Jetson or a telemetry radio to a flight controller, and
nothing arrives. `mavforge doctor` walks the link the way you would by hand and tells you
what is wrong, with the fix for each problem. It changes nothing on the computer or the
flight controller.

```bash
pip install mavforge
mavforge doctor                          # every serial port it finds
mavforge doctor /dev/ttyAMA0             # one port, every common baud rate
mavforge doctor serial:/dev/ttyUSB0:57600
mavforge doctor udpin:0.0.0.0:14550      # a network link (mavlink-router, a WiFi bridge, SITL)
mavforge doctor --no-probe               # only check this computer's setup
```

It exits 0 when a flight controller answers in both directions, so it also works as a
start-up check in scripts.

## What it checks

**This computer** (Linux):

| Check | Why it matters |
|---|---|
| Which board it is (Raspberry Pi, Jetson) | The serial setup differs between them |
| The Pi's GPIO serial port is turned on (`enable_uart=1` or a UART overlay in `config.txt`) | Otherwise nothing is on pins 8 and 10 |
| Pi 3 and 4: Bluetooth still has the better UART | The mini UART is fine at 57600 or 115200 but not for 921600 |
| The Linux console is on the serial port (`console=serial0` in the kernel command line) | Boot messages go to the flight controller, and its bytes are read as keyboard input |
| A login prompt (`serial-getty`) or, on Jetson, `nvgetty` runs on the port | It answers the flight controller as if someone were logging in |
| ModemManager is running | It probes new USB serial devices with AT commands and holds the port for several seconds |
| You may open the port | Serial ports usually belong to the `dialout` group |
| Another program already has the port open | Two readers each get part of the bytes, so both see broken frames |

**The wire:** at each common baud rate (57600, 115200, 921600, 1500000, ...) it listens for
a real HEARTBEAT, checksum and all, sending a ground-station heartbeat once a second. It
tells apart three cases:

- **Nothing arrives at any baud rate.** The problem is before the baud rate: TX and RX not
  crossed over, no shared ground, the wrong port, or the flight controller's port is not
  sending.
- **Bytes arrive but never form a MAVLink frame.** The baud rate differs, or the port
  carries something else: text (a console, such as PX4's NSH on the debug port) is shown as
  text; anything else is reported as another protocol (GPS, RC, ESC telemetry).
- **Heartbeats arrive.** It names the autopilot, vehicle type, system ID, MAVLink version
  and baud rate, and how to connect at that rate.

**Both directions:** once it hears a heartbeat it asks the flight controller for
`AUTOPILOT_VERSION` (`MAV_CMD_REQUEST_MESSAGE`) and waits for the answer:

- an answer means this computer's transmit line reaches the flight controller;
- no answer, with unsigned heartbeats, means a one-way link: usually this computer's TX is
  not wired to the flight controller's RX;
- no answer, with signed heartbeats, means the flight controller requires
  [signing](signing.html) and ignores unsigned messages.

Each failure comes with the setting to change on the flight controller: on ArduPilot
`SERIALn_PROTOCOL = 2` and `SERIALn_BAUD` (for example `921` for 921600) on the port you
wired; on PX4 `MAV_1_CONFIG`, `MAV_1_MODE = Onboard` and `SER_TEL2_BAUD`.

## Example: ArduCopter SITL

Real output against ArduCopter SITL, first on its first serial port:

```console
$ mavforge doctor tcp:127.0.0.1:5760
     Checking tcp:127.0.0.1:5760
OK   Heartbeat on tcp:127.0.0.1:5760
       ArduPilot, quadrotor, system 1 component 1 (MAVLink 2).
OK   Two-way link
       The flight controller answered a request (accepted), so this computer's transmit line
       reaches it.

The link works in both directions.
```

and after giving it a signing key, on its second port, where it no longer accepts unsigned
messages:

```console
$ mavforge doctor tcp:127.0.0.1:5762
     Checking tcp:127.0.0.1:5762
OK   Heartbeat on tcp:127.0.0.1:5762
       ArduPilot, quadrotor, system 1 component 1 (MAVLink 2).
FAIL The flight controller signs its messages and ignored ours
       Signing is on, so it drops unsigned messages from this computer (except on its first port,
       USB on most boards).
       fix: Give your software the same signing key (MAVProxy: 'signing key PASSPHRASE'), or turn signing off over USB. 'mavforge inspect SOURCE --key ...' verifies the key.

Heartbeats arrive, but the link does not work both ways yet.
```

## How it is tested

The computer checks run against simulated Raspberry Pi 4, Raspberry Pi 5 and Jetson
systems (their files and services), and the probe against a simulated flight controller
on a pseudo-terminal: two-way, one-way, signed, MAVLink 1, a console, and silence. An
opt-in test runs it against ArduCopter SITL (`tests/test_doctor_sitl.py`). It has not yet
been run in CI on a physical Pi or Jetson; reports from real hardware are welcome as
[issues](https://github.com/arnavV456/mavforge/issues/new/choose).

## Next steps

Once the link works, `mavforge inspect` shows everything on it and why any message is
dropped: see [Inspect a link or log](inspect.html).
