# Custom commands

A custom `MAV_CMD` is an enum entry with up to seven parameters. In the studio, open
▸ on an entry of a `MAV_CMD` enum to give each parameter a label, units, an enum, a
range and a default, and to mark the command as having a location or being usable in
missions. The validator checks command numbers (they must fit `COMMAND_LONG`'s
16-bit field), parameter indices, ranges and defaults, units and enums.

```bash
mavforge command tests/fixtures/mf_test.xml --list
mavforge command tests/fixtures/mf_test.xml MF_SET_GAIN -p gain=6.5 -p channel=2 -v
```

```
 43150  MAV_CMD_MF_SET_GAIN
          param1: Gain dB
          param2: Channel
FD 20 00 00 00 FF BE 4C 00 00 00 00 D0 40 00 00 00 40 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 8E A8 01 01 B8 4A
  COMMAND_LONG MAV_CMD_MF_SET_GAIN (43150) to 1/1
  param1 = 6.5 dB  (Gain)
  param2 = 2  (Channel)
  ...
```

Parameters can be given by index (`3`, `param3`) or label; values are checked against
the range, and a parameter with an enum takes the entry's name. `--int` sends
`COMMAND_INT` (params 5 and 6 as integers, e.g. degrees x 10^7), and `--key` signs the
frame. The ArduPilot, Mission Planner and MAVSDK kits already generate handlers and
helpers for the dialect's commands.

## Command checks

The validator's `CMD_*` codes cover the command number (it must fit `COMMAND_LONG`'s
16-bit field, and should not sit in an upstream block), parameter indices 1 to 7 and
duplicates, numeric attributes, `minValue` above `maxValue`, defaults outside the range,
unknown units and enums, and the `hasLocation`/`isDestination` flags. See the
[check codes](checks.html#commands).
