# Raspberry Pi gets no heartbeat from the flight controller

You have wired a Raspberry Pi to a flight controller's telemetry port (TELEM2 on most
Pixhawk-style boards), started MAVProxy, mavlink-router, MAVSDK or a pymavlink script,
and it waits for a heartbeat that never comes. This page goes through the causes in the
order they are worth checking, for ArduPilot and PX4.

## The one-command check

```bash
pip install mavforge
mavforge doctor
```

[`mavforge doctor`](doctor.html) checks every item below that can be checked from the Pi:
the serial setup, the console, permissions, other programs on the port, every common baud
rate, and whether the link works in both directions. It changes nothing and prints the fix
for each problem it finds. If you would rather check by hand, read on.

## 1. Wiring

Serial links cross over: the flight controller's **TX** goes to the Pi's **RX**, and its
**RX** to the Pi's **TX**. Both sides also need a common **ground**.

| Flight controller (TELEM2) | Raspberry Pi 40-pin header |
|---|---|
| TX | GPIO 15 (RXD), pin 10 |
| RX | GPIO 14 (TXD), pin 8 |
| GND | GND, pin 6 |

The Pi's GPIO pins are 3.3 V. Pixhawk-standard telemetry ports use 3.3 V logic too, but
check your board's documentation before connecting anything else.

Simplest of all: connect the flight controller's **USB** port to the Pi. It appears as
`/dev/ttyACM0`, needs no serial setup and ignores the baud rate. It is a good way to prove
the rest of your software works before you debug the UART.

## 2. Turn the serial port on, and the serial console off

By default Raspberry Pi OS may use the GPIO serial port for a login console, or leave it
off. Either breaks MAVLink: the console writes boot messages and a login prompt to the
flight controller and reads its bytes as keyboard input.

```text
sudo raspi-config  ->  Interface Options  ->  Serial Port
  Would you like a login shell to be accessible over serial?  No
  Would you like the serial port hardware to be enabled?      Yes
```

Then reboot. The settings live in `/boot/firmware/config.txt` (`enable_uart=1` turns
the port on) and `/boot/firmware/cmdline.txt` (`console=serial0,115200` there is the
console that has to go).

**Which device is it?** Use `/dev/serial0`, which Raspberry Pi OS points at the primary
UART:

- **Pi 3 and 4:** `/dev/serial0` is the *mini UART* (`/dev/ttyS0`), because the better UART
  (PL011, `/dev/ttyAMA0`) drives Bluetooth. With `enable_uart=1` the mini UART works at
  57600 or 115200. For higher rates such as 921600, give the PL011 to the GPIO pins: add
  `dtoverlay=disable-bt` to `config.txt`, run `sudo systemctl disable hciuart`, and reboot.
- **Pi 5:** `/dev/serial0` is the separate 3-pin debug connector (`/dev/ttyAMA10`), not the
  GPIO pins. The GPIO 14/15 UART is a different device; Raspberry Pi's documentation
  lists the `uart0-pi5` overlay for it (`dtoverlay -h uart0-pi5` shows its pins). If you are
  unsure which device your wires reach, `mavforge doctor` tries each port and tells you which
  one receives heartbeats.

## 3. Permission to open the port

Serial ports belong to the `dialout` group. If your program says *permission denied*:

```bash
sudo usermod -aG dialout $USER     # then log out and back in
```

## 4. Only one program on the port

Two programs reading the same serial port each get part of the bytes, so both see broken
frames and neither gets a clean heartbeat. Check with `sudo fuser -v /dev/serial0` (or
`mavforge doctor`, which names the process). Run one program on the serial port and let it
forward the stream: MAVProxy (`--out udp:127.0.0.1:14550`) and mavlink-router both do this.

On a Pi with a USB connection, also check **ModemManager**: it probes new USB serial
devices with modem commands and holds the port for several seconds. If you do not use a
mobile-broadband modem, `sudo systemctl disable --now ModemManager`.

## 5. The flight controller's port settings

The port must speak MAVLink at the baud rate you open it with.

**ArduPilot** (TELEM2 is usually `SERIAL2`; ArduPilot's Raspberry Pi guide uses):

| Parameter | Value |
|---|---|
| `SERIAL2_PROTOCOL` | `2` (MAVLink 2) |
| `SERIAL2_BAUD` | `921` (921600 baud) |

**PX4** (TELEM2 is set up for MAVLink by default on most boards):

| Parameter | Value |
|---|---|
| `MAV_1_CONFIG` | `TELEM 2` |
| `MAV_1_MODE` | `Onboard` |
| `SER_TEL2_BAUD` | `921600` |

Reboot the flight controller after changing them, and open the port on the Pi at the same
rate, for example `mavproxy.py --master=/dev/serial0 --baudrate 921600`.

## 6. Heartbeats arrive, but commands do nothing

If you see heartbeats but the flight controller ignores everything you send, the link is
working one way only:

- **The Pi's TX is not reaching the flight controller's RX.** Check that wire and the
  ground. `mavforge doctor` tests this: it asks for a message and reports a one-way link
  when no answer comes.
- **Signing is on.** A flight controller that requires MAVLink 2 signing ignores unsigned
  messages. See [signing not working](fix-signing.html).

## Still stuck?

Run `mavforge doctor --json` and include the output when you ask for help (in the
ArduPilot or PX4 forums, or in a
[MAVForge issue](https://github.com/arnavV456/mavforge/issues/new/choose) if you think
the doctor got it wrong). It shows exactly what was checked.
