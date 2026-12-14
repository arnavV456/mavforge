# MAVLink 2 signing on ArduPilot, step by step

In this tutorial you turn on MAVLink 2 message signing on an ArduPilot vehicle and check that
it works: you make a key, give it to the vehicle, see every frame it sends come back signed,
see what a wrong key looks like, and turn signing off again. You will use the ArduPilot
simulator (SITL), so no hardware is needed. Every output below is from a real run against
ArduCopter 4.8.0-dev SITL.

It takes about 10 minutes plus one firmware build. Prefer to watch first? Here is the whole run as a short video: <https://youtu.be/7LBwxxsqx70>

<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/7LBwxxsqx70" title="MAVForge signing demo" loading="lazy" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>

**You need:**

- A Linux, WSL2 or macOS machine with the
  [ArduPilot build environment](https://ardupilot.org/dev/docs/building-setup-linux.html)
  and an ArduPilot checkout at `~/ardupilot` (with submodules).
- Python 3.10 or newer.

## What signing does (and doesn't)

A signed MAVLink 2 frame carries 13 extra bytes: a link ID, a timestamp, and the first
6 bytes of a SHA-256 hash of a secret 32-byte key and the frame. A receiver that has the key
recomputes the hash and drops frames that don't match, and drops old timestamps it has seen
before, so nobody without the key can inject commands or replay recorded ones.

Signing does **not** encrypt anything: anyone can still read your telemetry. And the key is
only as safe as the way you deliver it (see step 4).

## 1. Install MAVForge

```bash
pip install mavforge
mavforge fetch-definitions      # downloads the upstream MAVLink XML (common.xml, ...)
D=~/.cache/mavforge/message_definitions/v1.0/ardupilotmega.xml
```

`$D` is the dialect ArduPilot speaks. The `inspect` commands below decode the link with it.

## 2. Make a key

```console
$ mavforge signing key --passphrase skylark-orchard-42
fe03d22a5a2c39ac6de5aaacc7e9354e922bc48ae8e09ae991cf51340711b6ec
```

The key is the SHA-256 of the passphrase, the same key MAVProxy makes from it, so either tool
can set it up and either can check it. Without `--passphrase` you get a random key.

**Use a passphrase without spaces.** MAVProxy's `signing setup` command uses only the first
word of what you type (`signing setup correct horse battery staple` sets the key for
`correct`). We hit this while writing the tutorial: MAVForge reported every frame as signed
with a different key, and the vehicle had the key for the first word.

## 3. Start the simulator and look at the link

Build ArduCopter for SITL and run it directly, so its first serial port (TCP 5760) is free for
you:

```bash
cd ~/ardupilot
./waf configure --board sitl && ./waf copter
mkdir -p /tmp/sitl && cd /tmp/sitl
~/ardupilot/build/sitl/bin/arducopter -w --model + --defaults ~/ardupilot/Tools/autotest/default_params/copter.parm
```

In a second terminal, inspect the link with your key. `--heartbeat` sends a ground-station
heartbeat so the vehicle talks to you:

```console
$ mavforge inspect $D tcp:127.0.0.1:5760 --passphrase skylark-orchard-42 --heartbeat --duration 5
listening on tcp:127.0.0.1:5760 for 5 s (Ctrl-C to stop)
tcp:127.0.0.1:5760: 576 frames, 5.0 s
Dialect: ardupilotmega (with common.xml, standard.xml, minimal.xml, uAvionix.xml, icarous.xml, loweheiser.xml, cubepilot.xml, csAirLink.xml)

       ID  Message                       Frames      Rate  Status
        0  HEARTBEAT                          6    1.2 Hz  ok
        1  SYS_STATUS                        21    4.2 Hz  ok
        2  SYSTEM_TIME                       21    4.2 Hz  ok
      ... (26 more rows)

Findings
  WARN 576 MAVLink 2 frames are not signed (HEARTBEAT (0), SYS_STATUS (1), SYSTEM_TIME (2), GPS_RAW_INT
       (24), RAW_IMU (27), SCALED_PRESSURE (29) and 23 more). A receiver that requires signing drops
       them. (ArduPilot still accepts unsigned RADIO and RADIO_STATUS, and everything on its first
       port, which is USB on ChibiOS boards.)
```

Nothing is signed yet. (Which messages you see depends on the stream rates SITL has saved; a
fresh `-w` start may send only HEARTBEAT, PARAM_VALUE and STATUSTEXT.)

## 4. Give the vehicle the key

The vehicle learns the key from a SETUP_SIGNING message. MAVForge prints it and saves its
bytes:

```console
$ mavforge signing setup --passphrase skylark-orchard-42 --target-system 1 -o setup.bin
SETUP_SIGNING for system 1 component 0, initial timestamp 37714867326099. It carries the key in clear text: send it over USB, not a radio. ArduPilot ignores it while armed.
FD 2A 00 00 00 FF BE 00 01 00 93 0C 45 2D 4D 22 00 00 01 00 FE 03 D2 2A 5A 2C 39 AC 6D E5 AA AC C7 E9 35 4E 92 2B C4 8A E8 E0 9A E9 91 CF 51 34 07 11 B6 EC AC 66
```

Look at bytes 21 onwards: that is your key, in the clear. This is why the message must go
over a cable you trust and never over a telemetry radio.

Send it to the simulator's first port with a few lines of Python (`send.py`):

```python
import socket, sys, time

s = socket.create_connection(("127.0.0.1", 5760))
s.sendall(open(sys.argv[1], "rb").read())
time.sleep(1)
s.close()
```

```bash
python3 send.py setup.bin
```

ArduPilot stores the key and, from then on, signs every frame it sends.

## 5. Check that everything is signed

Inspect the link again, and record it to a log at the same time:

```console
$ mavforge inspect $D tcp:127.0.0.1:5760 --passphrase skylark-orchard-42 --heartbeat --duration 5 --record signed.tlog
listening on tcp:127.0.0.1:5760 for 5 s (Ctrl-C to stop)
tcp:127.0.0.1:5760: 577 frames, 5.0 s
...

Findings
  INFO System 1 component 1, link 0: 577 frames are correctly signed with your key (signed 2026-12-14
       03:32:13 UTC).
```

All 577 frames are signed and match the key. Now check the same log with the wrong key, which is
what a ground station with an old or mistyped key sees:

```console
$ mavforge inspect $D signed.tlog --passphrase wrong-passphrase
signed.tlog (tlog): 577 frames, 5.0 s
...

Findings
  DROP System 1 component 1, link 0: 577 of 577 signed frames have a signature that does not match your
       key, so a receiver with this key drops them. The sender uses a different key (or the frames were
       changed in transit).
```

In a test script or CI job, add `--strict`: `inspect` then exits 1 when any frame has a bad
signature or a replayed timestamp. On this log it exits 0 with the right key and 1 with the
wrong one. (Unsigned frames are a warning, not a failure, since ArduPilot accepts some of them
by design.)

## 6. Turn signing off

A key of all zeros with timestamp 0 turns signing off on ArduPilot:

```console
$ mavforge signing setup --key 0000000000000000000000000000000000000000000000000000000000000000 --timestamp 0 --target-system 1 -o off.bin
SETUP_SIGNING for system 1 component 0, initial timestamp 0. It carries the key in clear text: send it over USB, not a radio. ArduPilot ignores it while armed.
FD 09 00 00 00 FF BE 00 01 00 00 00 00 00 00 00 00 00 01 49 FB
$ python3 send.py off.bin
```

Run step 3's `inspect` again and the `not signed` warning is back.

## On a real vehicle

- **Deliver the key over USB.** ArduPilot accepts unsigned messages on its first port (USB
  on ChibiOS boards) even when signing is on, so that is where SETUP_SIGNING works, and where
  you can always recover if you lose the key. It ignores SETUP_SIGNING while the vehicle is
  armed.
- The easiest way to send it over USB is MAVProxy: connect with
  `mavproxy.py --master /dev/ttyACM0`, then type `signing setup skylark-orchard-42`. MAVProxy
  sends the same SETUP_SIGNING frame and starts signing its own frames with the key.
- Keep the key out of your repository. `mavforge inspect` also reads it from
  `$MAVFORGE_SIGNING_KEY`, so CI can get it from a secret.
- Radios: ArduPilot still accepts unsigned RADIO and RADIO_STATUS, which SiK radios insert
  into the stream themselves.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Every frame `does not match your key` | Different keys. If you set it up with MAVProxy using a passphrase with spaces, the vehicle has the key for the first word only. |
| Frames still `not signed` after setup | The vehicle was armed, the frame went to a different system ID (`--target-system`), or it was sent over a port and protocol the vehicle didn't parse. |
| Some frames `replayed` | Two senders share a link ID and system ID, or a log was played back into the link. |
| The vehicle ignores your commands over a radio after setup | Your ground station isn't signing. Give it the same key (MAVProxy: `signing key PASSPHRASE`). Over USB it still accepts unsigned commands. |
