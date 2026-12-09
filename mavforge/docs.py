"""Human-readable documentation for a dialect (Markdown and standalone HTML)."""

from __future__ import annotations

import html
import json

from .codec import encode, sample_values
from .crc import crc_extra
from .model import Dialect, Message
from .wire import layout, payload_length


def _c_decl(f, value) -> str | None:
    """Arrays must be passed as full-size buffers: pack() copies array_length elements."""
    ft = f.ftype
    if not ft.array_length:
        return None
    if ft.base == "char":
        text = str(value)[: ft.array_length].replace('"', "")
        return f'char {f.name}[{ft.array_length}] = "{text}";'
    vals = ", ".join(str(v) for v in (value or []))
    return f"{ft.base} {f.name}[{ft.array_length}] = {{{vals}}};"


def snippets(d: Dialect, m: Message, enums: dict | None = None) -> dict[str, str]:
    low = m.name.lower()
    args = [f for f in m.fields if f.ftype.base != "uint8_t_mavlink_version"]
    vals = sample_values(m, enums)
    decls = [x for x in (_c_decl(f, vals.get(f.name)) for f in args) if x]
    c = (f"#include \"{d.name}/mavlink.h\"\n\n"
         + "".join(x + "\n" for x in decls)
         + f"mavlink_message_t msg;\n"
         f"uint8_t buf[MAVLINK_MAX_PACKET_LEN];\n"
         f"mavlink_msg_{low}_pack(system_id, component_id, &msg,\n    "
         + ", ".join(f.name for f in args) + ");\n"
         f"uint16_t len = mavlink_msg_to_send_buffer(buf, &msg);\n\n"
         f"// Receiving\nif (msg.msgid == MAVLINK_MSG_ID_{m.name}) {{\n"
         f"    mavlink_{low}_t data;\n    mavlink_msg_{low}_decode(&msg, &data);\n}}\n")
    def pyval(f):
        v = vals[f.name]
        return repr(v.encode()) if isinstance(v, str) else repr(v)
    py = (f"import os\nos.environ['MAVLINK20'] = '1'\nos.environ['MAVLINK_DIALECT'] = '{d.name}'\n"
          f"from pymavlink import mavutil\n\n"
          f"master = mavutil.mavlink_connection('udpout:127.0.0.1:14550', dialect='{d.name}')\n"
          f"master.mav.{low}_send(\n    "
          + ",\n    ".join(f"{f.name}={pyval(f)}" for f in args) + ")\n\n"
          f"msg = master.recv_match(type='{m.name}', blocking=True, timeout=5)\n")
    js = json.dumps({f.name: vals[f.name] for f in args}, indent=4)
    mavsdk = (f"#include <mavsdk/plugins/mavlink_direct/mavlink_direct.hpp>\n\n"
              f"auto direct = mavsdk::MavlinkDirect{{system}};\n"
              f"direct.load_custom_xml(DIALECT_XML);  // this dialect's XML, without includes\n\n"
              f"mavsdk::MavlinkDirect::MavlinkMessage out{{}};\n"
              f"out.message_name = \"{m.name}\";\n"
              f"out.fields_json = R\"({js})\";\n"
              f"direct.send_message(out);\n\n"
              f"direct.subscribe_message(\"{m.name}\", [](mavsdk::MavlinkDirect::MavlinkMessage msg) {{\n"
              f"    std::cout << msg.fields_json << '\\n';\n}});\n")
    return {"C": c, "Python (pymavlink)": py, "C++ (MAVSDK MavlinkDirect)": mavsdk}


def message_facts(d: Dialect, m: Message, enums: dict | None = None) -> dict:
    frame = encode(m, sample_values(m, enums), version=2, mavlink_version=d.version or 3)
    return {
        "crc_extra": crc_extra(m),
        "len_min": payload_length(m, include_extensions=False),
        "len_max": payload_length(m),
        "v2_only": m.id > 255,
        "layout": layout(m),
        "example_hex": frame.hex,
        "example_values": sample_values(m, enums),
    }


def to_markdown(d: Dialect) -> str:
    enums = {e.name: e for e in d.enums}
    L = [f"# `{d.name}` MAVLink dialect", ""]
    if d.includes:
        L.append("Includes: " + ", ".join(f"`{i}`" for i in d.includes) + "  ")
    L += [f"Messages: {len(d.messages)} · Enums: {len(d.enums)}", ""]
    if d.messages:
        L += ["## Messages", "", "| ID | Name | CRC_EXTRA | Payload (bytes) |", "|---:|---|---:|---|"]
        for m in d.messages:
            fx = message_facts(d, m, enums)
            L.append(f"| {m.id} | [{m.name}](#{m.name.lower()}) | {fx['crc_extra']} | {fx['len_min']}–{fx['len_max']} |")
        L.append("")
    for m in d.messages:
        fx = message_facts(d, m, enums)
        L += [f"### {m.name}", "", m.description or "_No description._", "",
              f"- **ID:** {m.id}" + (" (MAVLink 2 only)" if fx["v2_only"] else ""),
              f"- **CRC_EXTRA:** {fx['crc_extra']}",
              f"- **Payload:** {fx['len_min']} bytes base, {fx['len_max']} with extensions", "",
              "| Field | Type | Units | Enum | Description |", "|---|---|---|---|---|"]
        for f in m.fields:
            name = f"{f.name} ++" if f.extension else f.name
            L.append(f"| `{name}` | `{f.type}` | {f.units or ''} | {f.enum or ''} | {f.description} |")
        if m.extension_fields:
            L += ["", "`++` marks extension fields (sent only over MAVLink 2, not part of CRC_EXTRA)."]
        L += ["", "**Wire layout** (fields are sorted by type size, largest first):", "",
              "| Offset | Size | Field |", "|---:|---:|---|"]
        for s in fx["layout"]:
            L.append(f"| {s.offset} | {s.size} | `{s.field.name}` |")
        L += ["", "**Example MAVLink 2 frame** (sysid 1, compid 1, seq 0):", "", "```",
              fx["example_hex"], "```", "", "values: `" + json.dumps(fx["example_values"]) + "`", ""]
        for title, code in snippets(d, m, enums).items():
            lang = "python" if title.startswith("Python") else "cpp" if "C++" in title else "c"
            L += [f"<details><summary>{title}</summary>", "", f"```{lang}", code.rstrip(), "```", "", "</details>", ""]
    if d.enums:
        L += ["## Enums", ""]
        for e in d.enums:
            L += [f"### {e.name}" + (" (bitmask)" if e.bitmask else ""), "", e.description, "",
                  "| Value | Name | Description |", "|---:|---|---|"]
            for x in e.resolved_entries():
                L.append(f"| {x.value} | `{x.name}` | {x.description} |")
            L.append("")
    return "\n".join(L) + "\n"


_CSS = """
body{font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif;max-width:980px;margin:2rem auto;padding:0 1rem;color:#1d232b}
h1{font-size:1.7rem}h2{margin-top:2.5rem;border-bottom:1px solid #dde2e8;padding-bottom:.3rem}
h3{margin-top:2rem}code,pre{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.88em}
pre{background:#f4f6f8;padding:.8rem;border-radius:6px;overflow:auto}
table{border-collapse:collapse;margin:.6rem 0;width:100%}th,td{border:1px solid #dde2e8;padding:.35rem .55rem;text-align:left;vertical-align:top}
th{background:#f4f6f8}.facts{display:flex;gap:1.5rem;flex-wrap:wrap;color:#4a5562}.ext{color:#8a5a00}
.badge{background:#e8eefc;color:#234;border-radius:4px;padding:0 .35rem;font-size:.8em}
"""


def to_html(d: Dialect) -> str:
    e_ = html.escape
    enums = {e.name: e for e in d.enums}
    H = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e_(d.name)} dialect</title><style>{_CSS}</style></head><body>",
         f"<h1><code>{e_(d.name)}</code> MAVLink dialect</h1>"]
    if d.includes:
        H.append("<p>Includes: " + ", ".join(f"<code>{e_(i)}</code>" for i in d.includes) + "</p>")
    H.append(f"<p>{len(d.messages)} messages · {len(d.enums)} enums</p>")
    if d.messages:
        H.append("<h2>Messages</h2><table><tr><th>ID</th><th>Name</th><th>CRC_EXTRA</th><th>Payload</th></tr>")
        for m in d.messages:
            fx = message_facts(d, m, enums)
            H.append(f"<tr><td>{m.id}</td><td><a href='#{e_(m.name)}'>{e_(m.name)}</a></td><td>{fx['crc_extra']}</td><td>{fx['len_min']}–{fx['len_max']} B</td></tr>")
        H.append("</table>")
    for m in d.messages:
        fx = message_facts(d, m, enums)
        H.append(f"<h3 id='{e_(m.name)}'>{e_(m.name)}</h3><p>{e_(m.description)}</p>")
        H.append(f"<div class='facts'><span>ID <b>{m.id}</b>{' <span class=badge>MAVLink 2 only</span>' if fx['v2_only'] else ''}</span>"
                 f"<span>CRC_EXTRA <b>{fx['crc_extra']}</b></span><span>Payload <b>{fx['len_min']}–{fx['len_max']}</b> bytes</span></div>")
        H.append("<table><tr><th>Field</th><th>Type</th><th>Units</th><th>Enum</th><th>Description</th></tr>")
        for f in m.fields:
            cls = " class='ext'" if f.extension else ""
            H.append(f"<tr{cls}><td><code>{e_(f.name)}</code>{' (extension)' if f.extension else ''}</td><td><code>{e_(f.type)}</code></td>"
                     f"<td>{e_(f.units or '')}</td><td>{e_(f.enum or '')}</td><td>{e_(f.description)}</td></tr>")
        H.append("</table><p><b>Wire layout</b> (sorted by type size):</p><table><tr><th>Offset</th><th>Size</th><th>Field</th></tr>")
        for s in fx["layout"]:
            H.append(f"<tr><td>{s.offset}</td><td>{s.size}</td><td><code>{e_(s.field.name)}</code></td></tr>")
        H.append(f"</table><p><b>Example MAVLink 2 frame</b></p><pre>{e_(fx['example_hex'])}</pre>")
        for title, code in snippets(d, m, enums).items():
            H.append(f"<details><summary>{e_(title)}</summary><pre>{e_(code)}</pre></details>")
    if d.enums:
        H.append("<h2>Enums</h2>")
        for en in d.enums:
            H.append(f"<h3 id='{e_(en.name)}'>{e_(en.name)}{' <span class=badge>bitmask</span>' if en.bitmask else ''}</h3><p>{e_(en.description)}</p>")
            H.append("<table><tr><th>Value</th><th>Name</th><th>Description</th></tr>")
            for x in en.resolved_entries():
                H.append(f"<tr><td>{x.value}</td><td><code>{e_(x.name)}</code></td><td>{e_(x.description)}</td></tr>")
            H.append("</table>")
    H.append("</body></html>")
    return "\n".join(H)
