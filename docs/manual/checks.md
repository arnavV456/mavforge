# Check codes

Every finding MAVForge reports has a stable code. `validate`, `check` and the studio's
Problems tab report the validator's codes; `check` adds the [CI codes](#ci);
`inspect` reports the [inspector codes](#inspector). Severities: **error** (exit 1, and
usually breaks a build or a link), **warning**, **info**.

## Dialect

| Code | Severity | Meaning and fix |
|---|---|---|
| `DIALECT_EMPTY` | error | The dialect has no messages or enums. Add one before generating code. |
| `DIALECT_NAME` | error | The dialect's name becomes a file and module name, so it must be a valid identifier. |
| `DEFINITIONS_MISSING` | warning | Upstream definitions are not installed, so includes and conflicts are not checked. Run `mavforge fetch-definitions` or set `MAVFORGE_DEFINITIONS`. |
| `INCLUDE_MISSING` | error | An `<include>` names a file that is not in the upstream (or private) definitions. |

## Messages and IDs

| Code | Severity | Meaning and fix |
|---|---|---|
| `MSG_NAME_INVALID` | error | Message names must be UPPER_SNAKE_CASE (A-Z, 0-9, _). |
| `MSG_NAME_DUPLICATE` | error | Two messages in this dialect have the same name. |
| `MSG_NAME_CONFLICT` | error | A dialect you include already has a message with this name. Rename yours. |
| `MSG_NAME_UPSTREAM` | warning | A published dialect you do not include uses the name. ArduPilot and QGroundControl compile every dialect, so their builds would fail. |
| `MSG_NAME_PRIVATE` | warning | A private dialect uses the name; code generated for both would define it twice. |
| `MSG_ID_RANGE` | error | The ID is outside 0 to 16777215 (24 bits). |
| `MSG_ID_DUPLICATE` | error | Two messages in this dialect have the same ID. |
| `MSG_ID_CONFLICT` | error | A dialect you include already uses this ID. Pick a free one with `mavforge suggest-id`. |
| `MSG_ID_UPSTREAM` | warning | A published dialect you do not include uses the ID. Not a conflict for your build, but tools that compile every dialect reject it. |
| `MSG_ID_PRIVATE` | warning | A private dialect uses the ID; a system that loads both drops or misreads one of the messages. |
| `MSG_ID_16BIT` | warning | The ID does not fit in 16 bits. Some older APIs take a 16-bit ID; prefer 65535 or less. |
| `MSG_NEEDS_V2` | info | IDs above 255 can only be sent over MAVLink 2. |
| `ID_ALLOCATED` | warning | The ID (or command number) is inside a block upstream's `all.xml` allocates to another dialect. |
| `ID_RESERVED` | warning | The ID is inside a block upstream reserves. |
| `ID_NEXT_BLOCK` | warning | The ID is inside the block upstream will allocate next. |
| `ID_FUTURE_BLOCK` | info | The ID is inside a range upstream keeps for future allocation. |
| `MSG_NO_DESCRIPTION` | warning | The message has no description. Generated docs and code comments will be empty. |
| `MSG_NO_FIELDS` | error | The message has no fields. |
| `MSG_TOO_MANY_FIELDS` | error | More than 64 fields. |
| `PAYLOAD_TOO_LARGE` | error | The payload is over 255 bytes. Split the message or use smaller types. |
| `PAYLOAD_LARGE` | warning | A large payload costs link bandwidth; see [Link budget](budget.html). |
| `FIELDS_REORDERED` | info | The wire order differs from the declaration order (fields are sorted by type size). Function arguments keep the declaration order. |
| `HAS_EXTENSIONS` | info | Extension fields are sent only over MAVLink 2. |

## Fields

| Code | Severity | Meaning and fix |
|---|---|---|
| `FIELD_NAME_INVALID` | error | Not a valid identifier. |
| `FIELD_NAME_RESERVED` | error | The name is a keyword in a generated language (C, Python, Java, ...). Rename it, for example with a suffix. |
| `FIELD_NAME_STYLE` | warning | Field names should be lower_snake_case. |
| `FIELD_DUPLICATE` | error | Two fields have the same name. |
| `FIELD_TYPE_INVALID` | error | The type is not a MAVLink type. The hint lists the valid ones. |
| `ARRAY_TOO_LONG` | error | Array lengths must be 255 or less. |
| `VERSION_FIELD_ARRAY` | error | `uint8_t_mavlink_version` cannot be an array. |
| `VERSION_FIELD_MULTIPLE` | error | Only one `uint8_t_mavlink_version` field is allowed. |
| `UNITS_UNKNOWN` | warning | The units are not in the MAVLink schema's list, which `mavgen --strict-units` and upstream review reject. Common ones: m, m/s, deg, rad, degC, V, A, %, s, ms, us, Hz. Also reported for command parameters. |
| `ENUM_MISSING` | error | The field names an enum that is not defined here or in an include. |
| `ENUM_FIELD_TYPE` | error | Fields with an enum must have an integer type. |
| `ENUM_OVERFLOW` | error / warning | The enum has values that do not fit in the field's type. For a bitmask enum it is a warning (a wider field may carry the high flags); otherwise an error. |
| `DISPLAY_BITMASK` | warning | `display="bitmask"` on a field whose enum is not a bitmask. |

## Enums

| Code | Severity | Meaning and fix |
|---|---|---|
| `ENUM_NAME_INVALID` | error | Not a valid identifier. |
| `ENUM_NAME_STYLE` | warning | Enum names should be UPPER_SNAKE_CASE. |
| `ENUM_EMPTY` | warning | The enum has no entries. |
| `ENUM_DUPLICATE` | error | The enum is defined twice in this dialect. |
| `ENUM_EXTENDS` | info | The enum has the same name as one in an include, so its entries are added to it. |
| `ENUM_EXTEND_NAME` | error | An entry added to an included enum already exists there. |
| `ENUM_EXTEND_VALUE` | error | An entry added to an included enum has a value already used there. |
| `ENTRY_NAME_INVALID` | error | Not a valid identifier. |
| `ENTRY_PREFIX` | warning | Entries should start with the enum's name (`HEALTH_STATE_OK` in `HEALTH_STATE`); generated C relies on unique global names. |
| `ENTRY_DUPLICATE_NAME` | error | Two entries have the same name. |
| `ENTRY_DUPLICATE_VALUE` | error | Two entries have the same value. |
| `ENTRY_NEGATIVE` | error | The MAVLink schema does not allow negative values. |
| `ENTRY_AUTOVALUE` | info | The entry has no explicit value and gets the next one. Give every entry a value so reordering cannot change it. |
| `BITMASK_NOT_POW2` | warning | An entry of a bitmask enum is not a single bit. |

## Commands

These apply to entries of a `MAV_CMD` enum. See [Custom commands](commands.html).

| Code | Severity | Meaning and fix |
|---|---|---|
| `CMD_ID_RANGE` | error | Command numbers must fit `COMMAND_LONG.command`, a uint16 (0 to 65535). |
| `CMD_ATTRIBUTE` | error | A flag (`hasLocation`, `isDestination`, `mission`, `reserved`, ...) must be `true` or `false`. |
| `CMD_DESTINATION` | warning | `isDestination` needs `hasLocation` as well (the position is in params 5, 6 and 7). |
| `CMD_PARAM_INDEX` | error | Parameter indices must be 1 to 7. |
| `CMD_PARAM_DUPLICATE` | error | A parameter index is defined twice. |
| `CMD_PARAM_NUMBER` | error | `minValue`, `maxValue`, `increment`, `default` or `decimalPlaces` is not a number (or not a whole number for `decimalPlaces`). |
| `CMD_PARAM_RANGE` | error | `minValue` is above `maxValue`. |
| `CMD_PARAM_DEFAULT` | warning | The default is outside the parameter's range. |
| `CMD_PARAM_ENUM` | warning | The parameter names an enum that is not defined here or in an include. |
| `CMD_PARAM_LABELS` | info | No parameter has a label. Ground stations show labels next to values, and the kits use them to name arguments. |

## Text in descriptions

mavgen copies descriptions into generated source without escaping them. Each of these
breaks at least one generated language.

| Code | Severity | Meaning and fix |
|---|---|---|
| `TEXT_TEMPLATE_SYNTAX` | error | `${` breaks mavgen's templates. Write `$ {`. |
| `TEXT_COMMENT_END` | error | `*/` ends a comment in generated C, C++, Java and C#. Write `* /`. |
| `TEXT_BACKSLASH` | error | A backslash breaks generated Python and Lua strings. Use `/` or spell it out. |
| `TEXT_QUOTE` | error | A double quote breaks the generated Wireshark dissector, and one at the end of a description breaks mavgen's Python output. Use single quotes. |

## Advice

Suggestions from the advisor (info). See [Validation and advice](validation.html#advice-could-a-standard-message-do-this).

| Code | Meaning |
|---|---|
| `ADVISE_NAMED_VALUE` | A single value: `NAMED_VALUE_FLOAT` or `NAMED_VALUE_INT` can carry it. |
| `ADVISE_DEBUG_VECT` | Two or three numbers: `DEBUG_VECT` can carry them. |
| `ADVISE_DEBUG_FLOAT_ARRAY` | 4 to 58 numbers: `DEBUG_FLOAT_ARRAY` can carry them while prototyping. |
| `ADVISE_TUNNEL` | Mostly opaque bytes: `TUNNEL` is the standard carrier. |
| `ADVISE_STATUSTEXT` | Only text: `STATUSTEXT` is shown by every ground station. |
| `ADVISE_SIMILAR_UPSTREAM` | Most fields match an upstream message; use it if it fits. |

## CI

`mavforge check` reports the validator's codes plus these. See
[Compatibility and CI](compatibility.html).

| Code | Severity | Meaning and fix |
|---|---|---|
| `XML_INVALID` | error | The file is not well-formed XML, or not a dialect MAVForge can read. |
| `GIT_REF` | error | The `--against` ref could not be read (missing ref, shallow clone: use `fetch-depth: 0`). |
| `VERSION_NOT_BUMPED` | warning | Breaking or source-incompatible changes, but `<version>` is unchanged. Increment it. |
| `COMPAT_*` | error / warning / info | One per change against the ref, named after the change: breaking changes are errors (warnings with `--allow-breaking`), source-only changes warnings, compatible changes notices. |

The `COMPAT_*` codes:

| Level | Codes |
|---|---|
| Breaking | `COMPAT_CRC_EXTRA_CHANGED`, `COMPAT_MESSAGE_ID_CHANGED`, `COMPAT_MESSAGE_RENAMED`, `COMPAT_MESSAGE_REMOVED`, `COMPAT_FIELD_ADDED`, `COMPAT_FIELD_REMOVED`, `COMPAT_FIELD_RENAMED`, `COMPAT_FIELD_TYPE_CHANGED`, `COMPAT_FIELD_EXTENSION_CHANGED`, `COMPAT_WIRE_ORDER_CHANGED`, `COMPAT_ENUM_VALUE_CHANGED` |
| Source-only | `COMPAT_FIELD_RENAMED` (extension fields), `COMPAT_FIELD_ENUM_CHANGED`, `COMPAT_FIELD_UNITS_CHANGED`, `COMPAT_ARGUMENT_ORDER_CHANGED`, `COMPAT_ENUM_REMOVED`, `COMPAT_ENUM_ENTRY_REMOVED`, `COMPAT_ENUM_ENTRY_RENAMED` |
| Compatible | `COMPAT_MESSAGE_ADDED`, `COMPAT_EXTENSION_ADDED`, `COMPAT_ENUM_ADDED`, `COMPAT_ENUM_ENTRY_ADDED` |

## Inspector

`mavforge inspect` labels each finding **DROP** (a receiver using your dialect drops these
frames), **WARN** or **INFO**. See [Inspect a link or log](inspect.html).

| Code | Level | Meaning and fix |
|---|---|---|
| `CRC_MISMATCH` | drop | Your dialect defines the message but its frames fail the checksum: the sender was built from a different definition. The finding gives the sender's CRC_EXTRA and, when it can, the upstream definition or git commit of your dialect it matches. Rebuild both sides from the same file. |
| `NOT_INCLUDED` | drop | Messages from an upstream dialect your dialect does not include. Add the `<include>` it names. |
| `UNKNOWN_ID` | drop | An ID that is not in your dialect, or one the sender uses for a different message than upstream does. |
| `INCOMPAT_FLAGS` | drop | Frames set incompatibility flags other than signing, which receivers drop. |
| `V1_ID_RANGE` | drop | MAVLink 1 frames cannot carry IDs above 255. |
| `V1_LENGTH` | drop | MAVLink 1 payloads whose length differs from your definition. |
| `SIGNATURE_BAD` | drop | Signed with a different key, or changed in transit. Needs `--key`. |
| `SIGNATURE_REPLAY` | drop | A signing timestamp that does not increase on its stream. Needs `--key`. |
| `TRIMMED_AFTER_CRC` | warn | Frames whose checksum is valid only with the payload's trailing zero bytes put back: something re-serialised them after the checksum was computed. The data is intact and decodes. In a .tlog this is usually QGroundControl's logger (frames from senders that do not trim, such as a SiK radio's RADIO_STATUS); on a live link, a router or forwarder. Not a link fault. |
| `CORRUPTED` | warn | Damaged frames: no CRC_EXTRA makes the checksum valid. Check baud rate, wiring and radio range. |
| `SEQUENCE_GAPS` | warn | Sequence numbers show frames lost on the link (or not captured). Not counted for ground stations (a HEARTBEAT with MAV_TYPE_GCS): their own messages, such as QGroundControl's in its .tlogs, skip sequence numbers for reasons unrelated to the link. |
| `SEQUENCE_INTERLEAVED` | info | A sender's sequence number keeps stepping backwards, so its frames carry more than one counter and loss cannot be counted from them. Either one program uses several counters, or two devices share a system and component ID. |
| `LONGER_PAYLOAD` | warn | The sender has extension fields your definition lacks; their values are ignored. |
| `UNSIGNED` | warn | MAVLink 2 frames without a signature, when you gave a key. |
| `V1_NO_EXTENSIONS` | info | The message arrives as MAVLink 1, so its extension fields read as zero. |
| `SIGNED` | info | Signed frames, when you gave no key, so signatures were not checked. |
| `SIGNATURE_OK` | info | Frames correctly signed with your key. |
| `NOISE` | info | Bytes that are not MAVLink, shown as text when they are text (often a boot console sharing the port). |
