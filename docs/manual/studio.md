# The studio

The studio is a visual editor for a dialect, with every check and generator one click
away. Run it locally with `mavforge serve`, or use the [hosted copy](../studio/), which
runs the same Python code in your browser.

![The MAVForge studio](../studio.png)

A 64-second tour:

<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/cAoSy_HqQNY" title="MAVForge studio demo" loading="lazy" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>

## Layout

- **Top bar:** the dialect's name, its includes and its version, plus **Import XML**,
  **Export XML** and **Reset** (back to the example project).
- **Left:** your messages and enums. **+ New** adds one.
- **Centre:** the editor for the selected message or enum: fields with type, array
  length, units, enum and description, an extensions divider, and a **Wire format** card
  that shows the field order on the wire, offsets, payload size and CRC_EXTRA as you type.
  For an entry of a `MAV_CMD` enum, ▸ opens the [command designer](commands.html).
- **Bottom:** the tabs below.

The project is kept in your browser's local storage, so it survives a reload. Export the
XML to keep it anywhere else.

## Tabs

| Tab | What it does |
|---|---|
| Problems | Live validation: every [check code](checks.html) with a hint, and the advisor's suggestions. Click a problem to jump to the field. |
| Inspect log | Open a `.tlog` or raw capture and see every message decoded with the project's dialect, and why each dropped one is dropped. The same report as [`mavforge inspect`](inspect.html), without installing anything; the log is read on your computer, never uploaded. Up to 64 MB. |
| XML | Live preview of the dialect file, with Copy. |
| Simulator | Encode any message as a MAVLink 1 or 2 frame (system, component, sequence) with a colour-mapped byte view, or decode a hex frame. |
| Docs | Markdown and HTML documentation for the dialect, ready to download. |
| Diff | Load an earlier version of the dialect and see each change classified as breaking, source-only, compatible or docs. See [Compatibility and CI](compatibility.html). |
| Merge | Combine several dialect files and find duplicate IDs, names and enum clashes. |
| Budget | Check that planned message rates fit on a link. See [Link budget](budget.html). |
| Generate | Choose mavgen languages and integration kits and download one zip with the dialect, code, docs, kits, a pymavlink example and a GitHub Actions workflow. |

## Browser and local differences

The browser studio downloads about 14 MB the first time (Python compiled to WebAssembly,
pymavlink, MAVForge and the upstream definitions); after that your browser's cache serves
it. It has the same checks and generators as the local server. Upstream definitions are the copy bundled when the site
was last built; the local server uses whatever `mavforge fetch-definitions` or
`MAVFORGE_DEFINITIONS` gives it.
