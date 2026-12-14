# Validation and advice

`mavforge validate` (and the studio's Problems tab) checks a dialect the way the tools
that consume it will: mavgen, the autopilots, the ground stations, and the people who
review upstream MAVLink changes. Each finding has a stable code, listed with fixes on
the [check codes](checks.html) page.

```bash
mavforge validate my_dialect.xml          # errors and warnings; exit 1 on errors
mavforge validate my_dialect.xml -v       # also informational notes
mavforge validate my_dialect.xml --json   # machine-readable
```

## What it checks

- **Conflicts with includes.** A message ID or name that a dialect you include already
  uses is an error (`MSG_ID_CONFLICT`, `MSG_NAME_CONFLICT`), as is an enum entry whose
  value collides with the enum it extends.
- **Conflicts with every other upstream dialect.** An ID or name used by a published
  dialect you do *not* include is a warning (`MSG_ID_UPSTREAM`, `MSG_NAME_UPSTREAM`).
  It is not a conflict for your own build, but ArduPilot and QGroundControl compile
  upstream's `all.xml`, which includes every dialect, so the clash breaks their build
  as soon as your dialect is added.
- **Allocated and reserved ID blocks.** Upstream's `all.xml` records which ID ranges are
  allocated to which dialect and which are reserved. MAVForge parses those comments and
  warns when your ID sits in someone else's block (`ID_ALLOCATED`, `ID_RESERVED`,
  `ID_NEXT_BLOCK`). Custom `MAV_CMD` numbers are checked the same way.
- **Text that breaks generated code.** mavgen copies descriptions into generated source
  without escaping them. `${` breaks its templates, `*/` ends a C comment, a backslash
  breaks Python and Lua strings, and a double quote breaks the Wireshark dissector
  (`TEXT_*`).
- **Names.** Identifiers that are not valid, field names that are keywords in a
  generated language (`FIELD_NAME_RESERVED`), and the MAVLink naming conventions.
- **Limits.** Payload over 255 bytes, more than 64 fields, arrays longer than 255,
  message IDs above 255 (MAVLink 2 only) or above 65535 (some older APIs).
- **Enums.** Values that do not fit the field that carries them (`ENUM_OVERFLOW`),
  bitmask entries that are not single bits, duplicate values, and enum fields that
  are not integers.
- **Units.** Units that are not in the MAVLink schema's list, which `mavgen --strict-units`
  and upstream review reject.
- **Commands.** Command numbers, parameter indices, ranges, defaults, units and enums.
  See [Custom commands](commands.html).

Every dialect published upstream validates with no errors.

## Advice: could a standard message do this?

A custom message needs every part of the system rebuilt. Sometimes a standard message
carries the same data with no changes anywhere. `mavforge advise` (and the Problems tab)
suggests one when it fits:

| Code | When | Suggests |
|---|---|---|
| `ADVISE_NAMED_VALUE` | one numeric value | `NAMED_VALUE_FLOAT` or `NAMED_VALUE_INT` |
| `ADVISE_DEBUG_VECT` | two or three numbers | `DEBUG_VECT` |
| `ADVISE_DEBUG_FLOAT_ARRAY` | 4 to 58 numbers, while prototyping | `DEBUG_FLOAT_ARRAY` |
| `ADVISE_TUNNEL` | mostly opaque bytes | `TUNNEL` |
| `ADVISE_STATUSTEXT` | only text | `STATUSTEXT` |
| `ADVISE_SIMILAR_UPSTREAM` | most of its fields match an upstream message | that message |

Each suggestion says what the standard message costs you (field names become `x`/`y`/`z`,
one packet per value, and so on), so you can decide.

```console
$ mavforge advise examples/drone_health.xml
No suggestions: these messages look like they need to be custom.
```

## Free IDs

```bash
mavforge suggest-id my_dialect.xml               # five free IDs from 43000
mavforge suggest-id --start 50000 --count 10
```

`suggest-id` skips the IDs your dialect uses and the blocks that upstream's `all.xml`
allocates or reserves, and keeps at least 50 away from any ID used by an upstream (or
private) dialect, so those dialects have room to grow.
