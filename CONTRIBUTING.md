# Contributing to MAVForge

Thanks for helping. Bug reports with a reproducing dialect are the most valuable
contribution, followed by fixes for them.

## Reporting a bug

Open a [bug report](https://github.com/arnavV456/mavforge/issues/new?template=bug.yml).
Include:

- `mavforge --version`;
- the smallest dialect (JSON or XML) that shows the problem;
- the exact command and its output.

For wire-format bugs, include the bytes you saw and the bytes you expected. If the
other side is a real autopilot or ground station, say which one and which version.

Issues are public, so remove anything confidential from a dialect before you attach it.

## Setting up

```bash
git clone https://github.com/arnavV456/mavforge && cd mavforge
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
mavforge fetch-definitions   # upstream MAVLink XML, used by the tests
pytest
```

A plain checkout runs most of the suite. Some tests need a tool installed, and skip
without it:

| Tests | Needs |
| --- | --- |
| Wireshark dissector | `tshark` |
| Lua output, ArduPilot modules | `lua5.4` / `luac5.4` |
| MAVSDK client compile | `nlohmann-json3-dev` and a C++17 compiler |
| QGC kit | Qt 6 (`qmake6`, `moc`, `qml`) |
| Mission Planner plugin | .NET 8 SDK and `MISSIONPLANNER_DIR` (a checkout of Mission Planner's `ExtLibs/Mavlink`) |
| MAVSDK end to end | `MAVSDK_PREFIX`, a MAVSDK v4.4 install |
| ArduPilot SITL end to end | `ARDUPILOT_DIR`, a SITL build that includes `tests/fixtures/mf_test.xml` |
| PX4 SITL end to end | `PX4_DIR`, a PX4 tree with the `mf_test` kit applied (`tests/px4_apply_kit.py`) and `make px4_sitl_default` built |

CI runs everything except the MAVSDK and ArduPilot SITL end-to-end tests, which take
too long to build there. The PX4 SITL test has its own workflow (`px4-sitl.yml`): it
runs when the PX4 kit changes, weekly against PX4 `main`, and by hand.

The property-based and fuzz tests use Hypothesis. For a longer run before a release:

```bash
MAVFORGE_HYPOTHESIS=thorough pytest tests/test_property.py tests/test_fuzz.py
```

## Making a change

Read [ARCHITECTURE.md](ARCHITECTURE.md) for how the parts fit together, and
[docs/decisions/](docs/decisions/README.md) for why they are built that way. If a change
makes a new decision, or reverses one, add a record there in the same pull request.


- **Protocol code is checked against the reference implementations.** If you touch
  CRC, layout, encoding or XML, add a test that compares against pymavlink, mavgen or
  the C library (see `tests/test_reference.py`), not only against MAVForge itself.
- **Generated code must build.** A change to an integration needs a test that
  compiles or loads its output, in the style of the existing ones.
- **Hostile input.** Text in a dialect (descriptions, units, labels) ends up inside C,
  C++, C#, Lua, Python, QML, shell and HTML. `tests/test_hostile.py` builds every
  output from a dialect full of quotes, comment terminators and shell
  metacharacters. Keep it passing, and extend it if you add an output format.
- Keep the browser studio working: it runs the same Python under Pyodide, so avoid
  imports that are not in Pyodide's standard library at module level.
- Add a line to `CHANGELOG.md` under "Unreleased".

## Pull requests

Keep a pull request to one change, explain the problem it solves, and say how you
tested it. CI must pass. By contributing you agree that your contribution is
licensed under the [Apache License 2.0](LICENSE).
