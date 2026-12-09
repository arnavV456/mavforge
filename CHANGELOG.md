# Changelog

## 0.2.0 (2026-12-09)

First public release.

- **Studio** in the browser (https://arnavv456.github.io/mavforge/studio/) and locally
  (`mavforge serve`): message and enum designer, live validation, wire layout,
  packet simulator and decoder, diff, merge, code generation.
- **Validation** against every upstream dialect: ID and name clashes, IDs inside
  blocks allocated to other vendors or reserved (parsed from `all.xml`), payload
  limits, units, reserved words.
- **Advisor** that points out when a standard message would do.
- **Compatibility diff** with rename detection; **`mavforge check`** for CI, a
  reusable GitHub Action with pull-request annotations and SARIF, and pre-commit hooks.
- **Code generation** through mavgen: C, C++11, Python, Java, C#, TypeScript,
  JavaScript, Lua, Swift; Markdown and HTML docs.
- **Integration kits:** ArduPilot (firmware setup, Lua modules and example script),
  Mission Planner plugin, PX4 (uORB, streams, receivers), MAVSDK v4.4 typed client
  with command helpers, QGroundControl Fly View panel, Wireshark dissector.
