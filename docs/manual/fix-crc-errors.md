# MAVLink CRC errors: "invalid MAVLink CRC" and dropped messages

A receiver checks every MAVLink frame's checksum and silently drops the ones that fail.
pymavlink-based tools show them as `BAD_DATA`; most ground stations and autopilots show
nothing at all, and the message simply never appears. This page explains the causes and
how to tell them apart.

## What it looks like

A pymavlink receiver whose `DRONE_HEALTH` definition differs from the sender's:

```text
BAD_DATA invalid MAVLink CRC in msgID 43100 0xa36c should be 0x6678
BAD_DATA invalid MAVLink CRC in msgID 43100 0x09a4 should be 0xccb0
BAD_DATA invalid MAVLink CRC in msgID 43100 0xfeed should be 0x3bf9
```

## Why the checksum fails

The checksum covers the frame's bytes **plus one extra byte, CRC_EXTRA**, that both sides
compute from the message definition: its name, and each base field's type, name and array
length. The extra byte is never sent. So the same bytes pass on one side and fail on the
other whenever:

1. **The two sides were built from different definitions.** A renamed field, a changed
   type, a field added before `<extensions/>`: any of these changes CRC_EXTRA. This is the
   usual cause for custom messages, after someone edits the XML and rebuilds only the
   ground station or only the firmware.
2. **The receiver does not include the dialect that defines the message.** Its ID is
   unknown, so the frame is dropped (often reported as an unknown message rather than a
   CRC error). ArduPilot's own messages, for example, are in `ardupilotmega.xml`, not
   `common.xml`.
3. **The bytes were damaged on the way:** a wrong baud rate, electrical noise, or two
   programs reading the same serial port. Then no definition makes the checksum valid.

## Find out which one with `mavforge inspect`

Record the link (a `.tlog` from your ground station, a raw capture, or live with
`udpin:`, `tcp:` or `serial:`) and inspect it with **your** dialect:

```console
$ mavforge inspect drone_health.xml capture.bin
capture.bin (raw): 10 frames
Dialect: drone_health (with common.xml, standard.xml, minimal.xml)

       ID  Message                       Frames      Rate  Status
    43100  DRONE_HEALTH                      10         -  DROPPED: checksum (definition differs)

Findings
  DROP DRONE_HEALTH (43100): 10 of 10 frames fail the checksum, so a receiver using your definition
       drops them. The frames are intact: the sender's CRC_EXTRA is 52, yours is 199. The sender was
       built from a different definition of DRONE_HEALTH (field types, names, order or array lengths
       differ). It matches your dialect at commit a1341c79e ("Add DRONE_HEALTH"), 1 commit ago. Rebuild
       both sides from the same dialect.
```

The last step of MAVLink's checksum can be inverted, so from one intact frame the
inspector recovers the CRC_EXTRA the **sender** used, and then looks for it in the
upstream definitions and in your dialect's git history. Here the sender was still running
code generated before `vibration` was renamed to `vibration_rms`.

For cause 2 it names the file to include:

```text
  DROP 5 messages (AHRS, SIMSTATE, AHRS2, EKF_STATUS_REPORT, ESC_TELEMETRY_1_TO_4) are not in your
       dialect or its includes, so a receiver using your dialect drops them (189 frames). Defined in
       ardupilotmega.xml: add <include>ardupilotmega.xml</include> to decode them.
```

and for cause 3 it reports `CORRUPTED` frames (no CRC_EXTRA fits) and gaps in the
sequence numbers. Frames that only fail because something trimmed their payload after the
checksum was computed (QGroundControl's .tlog writer does this to a SiK radio's
RADIO_STATUS) are reported separately as `TRIMMED_AFTER_CRC`, not as damage. Every code is explained on the [check codes](checks.html#inspector) page.

## Fix it, and keep it fixed

- **Different definitions:** rebuild every side (firmware, ground station plugin, SDK
  client, scripts) from the same dialect file. Add new fields after `<extensions/>` so
  older peers keep working.
- **Missing include:** add the `<include>` the inspector names, regenerate, rebuild.
- **Damaged frames:** check the baud rate on both ends, the wiring and ground, and that
  only one program reads the port; [`mavforge doctor`](doctor.html) checks all three.

To stop it happening again, run `mavforge check --against origin/main` (or the
[GitHub Action](compatibility.html#github-action)) on every change to the dialect: it
fails the pull request when a change would alter CRC_EXTRA.
