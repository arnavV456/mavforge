# MAVForge documentation

MAVForge is a toolkit for custom MAVLink messages. You design a dialect once, check it
against everything published upstream, and generate the code and integration kits that
make each part of a drone system (firmware, ground station, SDK, tools) agree on it byte
for byte. When something still goes wrong on a real link, it tells you why messages are
being dropped.

It runs as a command-line tool (`mavforge`), as a local web studio (`mavforge serve`),
and as the same studio [in your browser](../studio/), with nothing to install.

## Start here

- [Install](install.html): `pip install`, upstream definitions, private dialects.
- [Your first dialect](first-dialect.html): create, check, simulate and generate a
  message in five commands.
- [The studio](studio.html): the visual editor and what each tab does.

## Something not working?

- [No heartbeat from the flight controller](fix-no-heartbeat.html)
- [Custom MAVLink message not received](fix-message-not-received.html)
- [Raspberry Pi gets no heartbeat from the flight controller](fix-no-heartbeat-pi.html)
- [MAVLink CRC errors: "invalid MAVLink CRC" and dropped messages](fix-crc-errors.html)
- [MAVLink signing not working](fix-signing.html)

## Guides

| Task | Page |
|---|---|
| Find out why a Pi, Jetson or radio gets no heartbeat from the flight controller | [No heartbeat? `mavforge doctor`](doctor.html) |
| Check a dialect for conflicts and mistakes | [Validation and advice](validation.html) |
| Catch breaking changes in pull requests | [Compatibility and CI](compatibility.html) |
| Find out why messages are dropped on a link or in a log | [Inspect a link or log](inspect.html) |
| Turn on and check MAVLink 2 signing | [Signing](signing.html) |
| Define and send custom `MAV_CMD`s | [Custom commands](commands.html) |
| Check that planned message rates fit on a radio | [Link budget](budget.html) |
| Generate code, documentation and bundles | [Code, docs and bundles](codegen.html) |

## Integration kits

[ArduPilot](ardupilot.html) · [PX4](px4.html) · [Mission Planner](missionplanner.html) ·
[QGroundControl](qgc.html) · [MAVSDK](mavsdk.html) · [Wireshark](wireshark.html)

## Tutorials

- [A custom MAVLink message in ArduPilot and Mission Planner](../tutorials/ardupilot-mission-planner.html)
- [MAVLink 2 signing on ArduPilot, step by step](../tutorials/signing-ardupilot.html)

## Videos

| Video | Length |
|---|---|
| [The studio in your browser](https://youtu.be/cAoSy_HqQNY): design, check, simulate and generate | 64 s |
| [A custom message in ArduPilot, end to end](https://youtu.be/Tqf616xQYy0): kit, firmware, SITL, CI | 77 s |
| [MAVLink 2 signing on ArduPilot](https://youtu.be/7LBwxxsqx70): key, SETUP_SIGNING, verify every frame | 83 s |

## Reference

- [Command-line reference](cli.html): every command and option.
- [Check codes](checks.html): what each validator, CI and inspector code means and how to fix it.
- [How MAVForge is tested](testing.html): what each output has been checked against.
- [Architecture](https://github.com/arnavV456/mavforge/blob/main/ARCHITECTURE.md) and
  [decision records](https://github.com/arnavV456/mavforge/tree/main/docs/decisions):
  how the code is organised and why.

Something missing or wrong? [Open an issue](https://github.com/arnavV456/mavforge/issues/new/choose)
or use "Edit this page" at the bottom.
