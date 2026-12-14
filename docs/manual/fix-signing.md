# MAVLink signing not working

You turned on MAVLink 2 signing and now something does not talk: the ground station shows
the vehicle but commands do nothing, a companion computer stops getting replies, or a
telemetry log full of signed frames will not verify. Here are the causes, from the most
common, with real output from ArduCopter SITL.

## Check the link and the key

```bash
mavforge doctor tcp:127.0.0.1:5762                  # or /dev/serial0, udpin:0.0.0.0:14550 ...
mavforge inspect my_dialect.xml flight.tlog --passphrase YOUR-PASSPHRASE
```

`doctor` notices when the flight controller signs its messages and ignores yours:

```text
OK   Heartbeat on tcp:127.0.0.1:5762
       ArduPilot, quadrotor, system 1 component 1 (MAVLink 2).
FAIL The flight controller signs its messages and ignored ours
       Signing is on, so it drops unsigned messages from this computer (except on its first port,
       USB on most boards).
```

and `inspect --passphrase` (or `--key`) tells you whether the key you think is right
actually is:

```text
  INFO System 1 component 1, link 0: 577 frames are correctly signed with your key (signed 2026-12-14
       03:32:13 UTC).
```

```text
  DROP System 1 component 1, link 0: 577 of 577 signed frames have a signature that does not match your
       key, so a receiver with this key drops them. The sender uses a different key (or the frames were
       changed in transit).
```

## 1. A passphrase with spaces, set up in MAVProxy

MAVProxy turns a passphrase into the key with SHA-256, and `mavforge signing key
--passphrase` does the same, so the same passphrase should give the same key. But
MAVProxy's `signing setup` uses **only the first word** of what you type:
`signing setup correct horse battery staple` stores the key for `correct`. Any other tool
given the whole phrase then has a different key, and every frame fails.

Use a passphrase without spaces, such as `skylark-orchard-42`, or exchange the 64-digit hex
key instead (`mavforge signing key --passphrase ...` prints it).

## 2. Your ground station or companion computer is not signing

Once the flight controller has a key, ArduPilot drops unsigned messages on every port
except its first (USB on most boards), apart from RADIO and RADIO_STATUS. So a ground
station or companion computer without the key still sees telemetry but cannot command
anything. Give it the same key: in MAVProxy, `signing key PASSPHRASE`; in a pymavlink
script, `master.setup_signing(key)` on the connection; in other ground stations, their
signing settings where they have them.

## 3. The setup message never took effect

The key reaches the vehicle in a SETUP_SIGNING message. ArduPilot **ignores it while the
vehicle is armed**, and it must go to the right system ID (`--target-system`). Send it
over USB:

```bash
mavforge signing setup --passphrase skylark-orchard-42 --target-system 1 -o setup.bin
```

then check with `inspect --passphrase` that frames come back signed. The message carries
the key in clear text, so never send it over a telemetry radio.

## 4. Replayed or out-of-order timestamps

Each signed frame carries a timestamp that must increase for its (system, component, link)
stream; a receiver drops anything older as a replay. `inspect` reports these as
`SIGNATURE_REPLAY`. Typical causes are two senders using the same system ID and link ID,
or a log being played back into a live link.

## 5. Turning it off

An all-zero key with timestamp 0 turns signing off on ArduPilot (sent, again, over USB
while disarmed):

```bash
mavforge signing setup --key 0000000000000000000000000000000000000000000000000000000000000000 \
  --timestamp 0 --target-system 1 -o off.bin
```

The whole procedure, step by step on SITL, is in the
[signing tutorial](../tutorials/signing-ardupilot.html); background is on the
[signing](signing.html) page.
