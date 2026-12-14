# Signing

MAVLink 2 signing stops anyone without your key from injecting commands into a link or
replaying recorded ones. MAVForge makes keys, gives them to vehicles, and checks every
signature on a link or in a log. For a full walk-through on ArduPilot SITL, follow the
[signing tutorial](../tutorials/signing-ardupilot.html).

<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/7LBwxxsqx70" title="MAVLink 2 signing on ArduPilot with MAVForge" loading="lazy" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>

## How it works

A signed frame sets bit 0x01 of the incompatibility flags and carries 13 extra bytes:

| Bytes | Content |
|---|---|
| 1 | Link ID: which of the sender's links the frame went out on |
| 6 | Timestamp in units of 10 µs since 1 January 2015, which must increase on each stream |
| 6 | The first 6 bytes of SHA-256(key + header + payload + checksum + link ID + timestamp) |

A receiver that requires signing drops frames that are unsigned, signed with another key,
or whose timestamp does not move forward for their (system, component, link) stream. It
does not say why. Signing does not encrypt anything: the payload is still readable.

## Keys

```bash
mavforge signing key                                   # a random 32-byte key, as 64 hex digits
mavforge signing key --passphrase skylark-orchard-42   # SHA-256 of the passphrase
```

A key from a passphrase is the one MAVProxy makes from the same passphrase. MAVProxy's
`signing setup` command uses only the first word of what you type, so use a passphrase
without spaces if you share keys with MAVProxy.

Commands that need a key take `--key HEX`, `--passphrase TEXT`, or read
`$MAVFORGE_SIGNING_KEY`, so CI can get the key from a secret.

## Give a vehicle the key

```bash
mavforge signing setup --passphrase skylark-orchard-42 --target-system 1 -o setup.bin
```

prints the SETUP_SIGNING frame (hex) and writes its bytes to `setup.bin`. The frame
carries the key in clear text, so send it over USB, never over a radio. On ArduPilot:

- SETUP_SIGNING is ignored while the vehicle is armed.
- The first port (USB on ChibiOS boards) accepts unsigned frames even with signing on, so
  that is where setup works, and where you can recover a lost key.
- Unsigned RADIO and RADIO_STATUS are still accepted (SiK radios insert them).
- A key of all zeros with timestamp 0 turns signing off:
  `mavforge signing setup --key 000...000 --timestamp 0 --target-system 1`.

## Check a link or a log

```bash
mavforge inspect my_dialect.xml tcp:127.0.0.1:5760 --passphrase skylark-orchard-42 --heartbeat --duration 5
mavforge inspect my_dialect.xml flight.tlog --key "$MAVFORGE_SIGNING_KEY" --strict
```

With a key, `inspect` verifies every frame per stream and reports:

| Code | Meaning |
|---|---|
| `SIGNATURE_OK` | Frames on a stream that are correctly signed with your key |
| `SIGNATURE_BAD` | Signed with a different key, or changed in transit (dropped by a receiver with your key) |
| `SIGNATURE_REPLAY` | A timestamp that does not increase on its stream (dropped as a replay) |
| `UNSIGNED` | MAVLink 2 frames with no signature (dropped by a receiver that requires signing) |

`--strict` exits 1 on `SIGNATURE_BAD` and `SIGNATURE_REPLAY`. Unsigned frames are a
warning, because ArduPilot accepts some of them by design.

## Single frames

```bash
mavforge simulate my_dialect.xml MY_MESSAGE --sample --key 9f86d0...    # a signed frame
mavforge signing sign "FD 09 00 ..." --key 9f86d0... --link-id 1
mavforge signing verify "FD 09 01 ..." --key 9f86d0...
mavforge command my_dialect.xml MY_CMD -p 1=2 --key 9f86d0...           # a signed command
```

## Tested against

Signatures equal pymavlink's byte for byte, pymavlink accepts frames MAVForge signs, and
SETUP_SIGNING frames equal pymavlink's. An opt-in test gives ArduCopter SITL a key with
MAVForge's SETUP_SIGNING frame and verifies everything it sends after that
(`tests/test_signing_sitl.py`).
