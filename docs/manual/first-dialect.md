# Your first dialect

This page takes one message from nothing to generated code. Every output below is from a
real run of MAVForge 0.4.0.

## 1. Create it

```console
$ mavforge new my_payload --message GAS_SENSOR
Created my_payload.xml with GAS_SENSOR (id 43000).
```

`new` picks a message ID that no upstream or included dialect uses, and writes a dialect
that includes `common.xml`:

```xml
<?xml version="1.0"?>
<mavlink>
  <include>common.xml</include>
  <version>3</version>
  <dialect>0</dialect>
  <messages>
    <message id="43000" name="GAS_SENSOR">
      <description>Describe what this message carries.</description>
      <field type="uint64_t" name="time_usec" units="us">Timestamp (time since system boot).</field>
    </message>
  </messages>
</mavlink>
```

Edit it by hand, or open it in the [studio](studio.html) with **Import XML**. For more
free IDs, run `mavforge suggest-id my_payload.xml` (it printed `43001 43002 43003 43004
43005` here).

## 2. Check it

```console
$ mavforge validate my_payload.xml -v
    INFO MSG_NEEDS_V2: GAS_SENSOR: id 43000 > 255, so it can only be sent over MAVLink 2

0 error(s), 0 warning(s), 1 note(s)
```

`validate` exits 1 if there are errors, so you can use it in scripts. The
[check codes](checks.html) page explains every code. `mavforge advise` tells you when a
standard message could carry your data instead (see [Validation and advice](validation.html)).

## 3. See the wire layout

The rest of this page uses the example dialect in the repository,
[`examples/drone_health.xml`](https://github.com/arnavV456/mavforge/blob/main/examples/drone_health.xml):
one message, `DRONE_HEALTH`, with floats, a `uint8_t`, an enum, a `char[16]` and one
extension field. Installed with pip rather than cloned? From version 0.6,
`mavforge new --example` writes the same file to `examples/drone_health.xml`; with 0.5,
download it from the link above.

```console
$ mavforge info examples/drone_health.xml
DRONE_HEALTH  id=43100  crc_extra=52  payload=30..32 bytes
     0 +4   float        battery_health
     4 +4   float        motor_temp
     8 +4   float        vibration
    12 +1   uint8_t      cpu_load
    13 +1   uint8_t      state
    14 +16  char[16]     note
    30 +2   uint16_t     flight_count (ext)
```

MAVLink sorts fields by type size on the wire, largest first, so the order differs from
the XML (`cpu_load` is declared first). Extension fields come last and are only sent over
MAVLink 2. `crc_extra` is the number both ends must agree on: it is computed from the
message name and each base field's type, name and array length. Change any of those and
peers built from the old definition drop your frames.

## 4. Encode a frame

```console
$ mavforge simulate examples/drone_health.xml DRONE_HEALTH --sample --set cpu_load=77 -v
FD 1F 00 00 00 01 01 5C A8 00 00 00 40 40 00 00 90 40 00 00 C0 40 4D 01 6E 6F 74 65 00 00 00 00 00 00 00 00 00 00 00 00 46 3A C9
  [  0:  1] header    STX              FD
  [  1:  2] header    LEN              1F
  ...
  [ 22: 23] field     cpu_load         4D
  [ 23: 24] field     state            01
  [ 24: 40] field     note             6E 6F 74 65 00 00 00 00 00 00 00 00 00 00 00 00
  [ 40: 41] field     flight_count     46
  [ 41: 43] checksum  CHECKSUM         3A C9
  crc_extra=52 checksum=0xC93A payload 31/32 bytes
```

The payload is 31 bytes, not 32: MAVLink 2 trims trailing zero bytes, and the high byte
of `flight_count` (70) is zero. `mavforge decode` does the reverse for any hex frame.

## 5. Generate code

```console
$ mavforge generate examples/drone_health.xml --lang C --lang Python -o gen
C           -> gen/c
Python      -> gen/python
```

Generation runs the official `mavgen` from pymavlink, so the output is what the MAVLink
project's own tools produce. From here, the [integration kits](index.html#integration-kits)
put the dialect into ArduPilot, PX4, Mission Planner, QGroundControl, MAVSDK and Wireshark.

## Next

- Before changing a dialect that is already flying, read
  [Compatibility and CI](compatibility.html).
- For the whole path into firmware and a ground station, follow the
  [ArduPilot and Mission Planner tutorial](../tutorials/ardupilot-mission-planner.html).
