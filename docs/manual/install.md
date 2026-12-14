# Install

MAVForge needs Python 3.10 or newer.

```bash
pip install "mavforge[web]"      # the CLI plus the local studio
mavforge fetch-definitions       # downloads the upstream MAVLink XML (common.xml, ...)
```

Use `pip install mavforge` if you only need the command line (in CI, for example). The
`web` extra adds FastAPI and Uvicorn for `mavforge serve`.

To try it without installing anything, open the [studio in your browser](../studio/). It
runs MAVForge's Python code in the page with WebAssembly, so your dialect is never
uploaded.

## Upstream definitions

Most checks need the upstream message definitions: to resolve `<include>`s, to find ID
and name clashes with every published dialect, and to know which IDs upstream has
allocated or reserved. `mavforge fetch-definitions` downloads them from
[mavlink/mavlink](https://github.com/mavlink/mavlink) into
`~/.cache/mavforge/message_definitions/v1.0`.

Upstream changes often, so a check can pass one day and fail the next. To get the same
answer every time, pin a branch, tag or commit of mavlink/mavlink:

```bash
mavforge fetch-definitions --ref 8cd1fd9bf2d1d4cbe2e8a1db6e4f8062faef7212
```

`fetch-definitions` records which commit it downloaded, and `mavforge check` prints it
(`upstream definitions: mavlink/mavlink master @ 8cd1fd9bf2d1`) and adds it to SARIF output.

To use another copy (a checkout, or the one inside your autopilot tree), set
`MAVFORGE_DEFINITIONS`:

```bash
export MAVFORGE_DEFINITIONS=~/ardupilot/modules/mavlink/message_definitions/v1.0
```

Without definitions, `validate` still runs but warns `DEFINITIONS_MISSING`, and include
and conflict checks are skipped.

## Private dialects

If your organisation keeps its own forks or vendor dialects that are not published
upstream, point MAVForge at them and it checks against those too:

```bash
mavforge check message_definitions --private-definitions ../company-dialects
```

An ID or name that clashes with a private dialect is reported as `MSG_ID_PRIVATE` or
`MSG_NAME_PRIVATE`; if your dialect includes the private file, the clash is an error.
`suggest-id` avoids private IDs. A private file with the same name as an upstream one
(your fork of `ardupilotmega.xml`, say) replaces it. The option works on `validate`,
`check`, `suggest-id`, `merge` and `inspect`, can be repeated, and defaults to
`$MAVFORGE_PRIVATE_DEFINITIONS`.

## The local studio

```bash
mavforge serve                   # http://127.0.0.1:8000
mavforge serve --port 8765
```

The server is stateless: the project lives in your browser tab (and its local storage),
and the server only runs checks and generators on request.

## From source

```bash
git clone https://github.com/arnavV456/mavforge && cd mavforge
pip install -e ".[dev,web]"
mavforge fetch-definitions
pytest
```

Some tests run only when the tools they need are present (tshark, Lua 5.4, Qt 6, .NET,
an ArduPilot or PX4 build); see [How MAVForge is tested](testing.html).
