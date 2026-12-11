"""Mission Planner plugin: decode, show and send a custom dialect without rebuilding.

Mission Planner compiles ``*.cs`` files in its ``plugins`` folder at start-up, and
its MAVLink parser looks messages up in ``MAVLink.MAVLINK_MESSAGE_INFOS``, a public
table that is meant to be replaced (not edited) when messages are added at
runtime. The generated plugin:

- declares one struct per message in Mission Planner's own layout;
- appends the dialect to ``MAVLINK_MESSAGE_INFOS`` so packets pass the CRC check,
  decode, and appear in the MAVLink Inspector;
- copies numeric fields into Mission Planner's custom fields (Quick tab,
  Status tab) and offers a live values window from the map's right-click menu;
- adds typed send helpers and custom ``MAV_CMD`` helpers.

The part that only needs Mission Planner's MAVLink library is outside
``#if !MAVFORGE_CORE_ONLY`` so it can be compiled and tested on its own.
"""

from __future__ import annotations

import re

from ..crc import crc_extra
from ..model import Dialect, EnumEntry, Field, Message
from ..wire import ordered_fields, payload_length
from .common import code_safe, pascal, safe_ident

CS = {
    "uint8_t": "byte", "int8_t": "sbyte", "uint16_t": "ushort", "int16_t": "short",
    "uint32_t": "uint", "int32_t": "int", "uint64_t": "ulong", "int64_t": "long",
    "float": "float", "double": "double", "char": "byte", "uint8_t_mavlink_version": "byte",
}
NUMERIC = {"uint8_t", "int8_t", "uint16_t", "int16_t", "uint32_t", "int32_t", "uint64_t",
           "int64_t", "float", "double"}


def namespace(d: Dialect) -> str:
    return "Mavforge." + pascal(d.name)


def plugin_class(d: Dialect) -> str:
    return f"Mavforge{pascal(d.name)}Plugin"


def file_name(d: Dialect) -> str:
    return f"Mavforge{pascal(d.name)}Plugin.cs"


def struct_name(m: Message) -> str:
    return f"mavlink_{m.name.lower()}_t"


def _str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def _doc(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("<", "&lt;").replace(">", "&gt;")).strip()


def _commands(d: Dialect) -> list[EnumEntry]:
    return [x for e in d.enums if e.name == "MAV_CMD" for x in e.resolved_entries() if x.value is not None]


def _struct(m: Message) -> str:
    size = payload_length(m)
    lines = [f"    /// <summary>{(_doc(m.description) or m.name).rstrip('.')} (id {m.id}).</summary>",
             f"    [StructLayout(LayoutKind.Sequential, Pack = 1, Size = {size})]",
             f"    public struct {struct_name(m)}",
             "    {"]
    for f in ordered_fields(m):
        t = f.ftype
        cs = CS[f.type if f.type == "uint8_t_mavlink_version" else t.base]
        note = _doc(f.description) + (f" [{f.units}]" if f.units else "")
        if note:
            lines.append(f"        /// <summary>{note}</summary>")
        if t.array_length:
            lines.append(f"        [MarshalAs(UnmanagedType.ByValArray, SizeConst = {t.array_length})]")
            lines.append(f"        public {cs}[] {f.name};")
        else:
            lines.append(f"        public {cs} {f.name};")
    lines.append("    }")
    return "\n".join(lines)


def _field_meta(m: Message) -> str:
    """XML-order field names, with units, for display."""
    rows = []
    for f in m.fields:
        rows.append(f"new FieldInfoRow({_str(f.name)}, {_str(f.units or '')}, "
                    f"{'true' if f.ftype.base == 'char' and f.ftype.array_length else 'false'})")
    return ", ".join(rows)


def _custom_fields(m: Message) -> list[Field]:
    """Scalar numeric fields worth a Quick-tab slot (no addressing fields)."""
    return [f for f in m.fields if f.ftype.base in NUMERIC and not f.ftype.array_length
            and f.name not in ("target_system", "target_component")]


def plugin_source(d: Dialect) -> str:
    ns, cls = namespace(d), plugin_class(d)
    msgs, cmds = d.messages, _commands(d)
    infos = ",\n".join(
        f"            new MAVLink.message_info({m.id}, {_str(m.name)}, {crc_extra(m)}, "
        f"{payload_length(m, include_extensions=False)}, {payload_length(m)}, typeof({struct_name(m)}))"
        for m in msgs)
    meta = ",\n".join(f"            {{ {m.id}, new FieldInfoRow[] {{ {_field_meta(m)} }} }}" for m in msgs)
    quick = ",\n".join(f"            {{ {m.id}, new string[] {{ {', '.join(_str(f.name) for f in _custom_fields(m))} }} }}"
                       for m in msgs)
    ids = "\n".join(f"        public const uint {m.name} = {m.id};" for m in msgs)
    structs = "\n\n".join(_struct(m) for m in msgs)

    cmd_consts = "\n".join(f"        public const ushort {c.name} = {c.value};" for c in cmds)
    cmd_helpers = []
    for c in cmds:
        by_index = {}
        for p in c.params:
            try:
                by_index[int(p.get("index", "0"))] = p
            except ValueError:
                pass
        args, call, used = [], [], set()
        for i in range(1, 8):
            p = by_index.get(i)
            if p is None or p.get("reserved", "").lower() == "true":
                default = (p or {}).get("default", "")
                call.append("float.NaN" if default.lower() == "nan" else "0")
                continue
            name = safe_ident(re.sub(r"[^0-9a-zA-Z]+", "_", p.get("label", "")).strip("_").lower(), f"param{i}")
            if name in used or name in ("sysid", "compid"):
                name = f"param{i}"
            used.add(name)
            args.append(f"float {name}")
            call.append(name)
        short = c.name[len("MAV_CMD_"):] if c.name.startswith("MAV_CMD_") else c.name
        doc = _doc(c.description) or c.name
        cmd_helpers.append(f"""        /// <summary>{doc} Sends COMMAND_LONG and waits for COMMAND_ACK.</summary>
        public static bool {pascal(short)}({", ".join(args + ["uint sysid = 0", "byte compid = 0"])})
        {{
            var port = MainV2.comPort;
            if (sysid == 0) {{ sysid = port.MAV.sysid; compid = port.MAV.compid; }}
            return port.doCommand(sysid, compid, (MAVLink.MAV_CMD){c.value}, {", ".join(call)}, true);
        }}""")
    cmd_block = ""
    if cmds:
        cmd_block = f"""
    /// <summary>Custom MAV_CMD values from {d.name}.xml.</summary>
    public static class Commands
    {{
{cmd_consts}
    }}
"""
    cmd_helpers_s = ("\n\n" + "\n\n".join(cmd_helpers)) if cmd_helpers else ""

    menu = f"MAVForge: {d.name} messages"
    return f"""// {file_name(d)}: Mission Planner plugin generated by MAVForge from {d.name}.xml.
//
// Copy this file into Mission Planner's "plugins" folder (next to MissionPlanner.exe)
// and restart Mission Planner; it compiles plugins at start-up. The plugin teaches
// Mission Planner the {d.name} messages: they pass the CRC check, decode, show up in
// the MAVLink Inspector, fill custom fields on the Quick tab, and are listed live in
// a window opened from the Flight Data map's right-click menu ("{menu}").
//
// Everything outside "#if !MAVFORGE_CORE_ONLY" only needs Mission Planner's MAVLink
// library, so it can be reused in other .NET tools built on that library.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
#if !MAVFORGE_CORE_ONLY
using System.Drawing;
using System.Windows.Forms;
using MissionPlanner;
#endif

namespace {ns}
{{
    /// <summary>Message ids of the {d.name} dialect.</summary>
    public static class MessageIds
    {{
{ids}
    }}
{cmd_block}
{structs}

    /// <summary>A field in XML order, for display.</summary>
    public sealed class FieldInfoRow
    {{
        public readonly string Name;
        public readonly string Units;
        public readonly bool IsText;

        public FieldInfoRow(string name, string units, bool isText)
        {{
            Name = name;
            Units = units;
            IsText = isText;
        }}
    }}

    /// <summary>Registers the dialect with Mission Planner's MAVLink library and formats its fields.</summary>
    public static class Dialect
    {{
        public const string Name = {_str(d.name)};

        /// <summary>msgid, name, CRC_EXTRA, min (base) payload length, max payload length, struct type.</summary>
        public static readonly MAVLink.message_info[] Messages = new[]
        {{
{infos}
        }};

        public static readonly Dictionary<uint, FieldInfoRow[]> Fields = new Dictionary<uint, FieldInfoRow[]>
        {{
{meta}
        }};

        /// <summary>Scalar numeric fields copied into Mission Planner's custom fields.</summary>
        public static readonly Dictionary<uint, string[]> QuickFields = new Dictionary<uint, string[]>
        {{
{quick}
        }};

        static readonly object Locker = new object();

        /// <summary>
        /// Append the dialect to MAVLink.MAVLINK_MESSAGE_INFOS. The table is replaced rather
        /// than edited, which is what Mission Planner's lookup cache expects. Messages whose
        /// id is already known are left alone. Safe to call more than once.
        /// </summary>
        public static int Register()
        {{
            lock (Locker)
            {{
                var known = new HashSet<uint>(MAVLink.MAVLINK_MESSAGE_INFOS.Select(m => m.msgid));
                var add = Messages.Where(m => !known.Contains(m.msgid)).ToArray();
                if (add.Length > 0)
                    MAVLink.MAVLINK_MESSAGE_INFOS = MAVLink.MAVLINK_MESSAGE_INFOS.Concat(add).ToArray();
                return add.Length;
            }}
        }}

        public static bool IsDialectMessage(uint msgid)
        {{
            return Fields.ContainsKey(msgid);
        }}

        /// <summary>(field, value as text) in XML order, or null if the message is not ours.</summary>
        public static List<KeyValuePair<string, string>> Describe(MAVLink.MAVLinkMessage message)
        {{
            FieldInfoRow[] rows;
            if (message == null || !Fields.TryGetValue(message.msgid, out rows))
                return null;
            var data = message.data;
            if (data == null)
                return null;
            var type = data.GetType();
            var outp = new List<KeyValuePair<string, string>>();
            foreach (var row in rows)
            {{
                var fi = type.GetField(row.Name);
                if (fi == null)
                    continue;
                var text = Format(fi.GetValue(data), row.IsText);
                if (row.Units.Length > 0)
                    text += " " + row.Units;
                outp.Add(new KeyValuePair<string, string>(row.Name, text));
            }}
            return outp;
        }}

        /// <summary>Numeric value of a scalar field, for the custom fields.</summary>
        public static bool TryGetNumber(object data, string field, out double value)
        {{
            value = 0;
            var fi = data == null ? null : data.GetType().GetField(field);
            if (fi == null)
                return false;
            var v = fi.GetValue(data);
            if (v == null || v is Array)
                return false;
            value = Convert.ToDouble(v, System.Globalization.CultureInfo.InvariantCulture);
            return true;
        }}

        public static string Format(object value, bool isText)
        {{
            if (value == null)
                return "";
            var bytes = value as byte[];
            if (isText && bytes != null)
            {{
                int end = Array.IndexOf(bytes, (byte)0);
                return Encoding.ASCII.GetString(bytes, 0, end < 0 ? bytes.Length : end);
            }}
            var arr = value as Array;
            if (arr != null)
            {{
                var parts = new List<string>();
                foreach (var x in arr)
                    parts.Add(Format(x, false));
                return "[" + string.Join(", ", parts) + "]";
            }}
            if (value is float)
                return ((float)value).ToString("G6", System.Globalization.CultureInfo.InvariantCulture);
            if (value is double)
                return ((double)value).ToString("G9", System.Globalization.CultureInfo.InvariantCulture);
            return Convert.ToString(value, System.Globalization.CultureInfo.InvariantCulture);
        }}
    }}

#if !MAVFORGE_CORE_ONLY
    /// <summary>Send helpers. sysid/compid 0 means the vehicle currently selected in Mission Planner.</summary>
    public static class Send
    {{
        /// <summary>Send any {d.name} struct, e.g. Send.Packet(new {struct_name(msgs[0]) if msgs else "mavlink_x_t"} {{ ... }}).</summary>
        public static void Packet(object packet, uint sysid = 0, byte compid = 0)
        {{
            var port = MainV2.comPort;
            if (sysid == 0) {{ sysid = port.MAV.sysid; compid = port.MAV.compid; }}
            port.sendPacket(packet, sysid, compid);
        }}{cmd_helpers_s}
    }}

    public class {cls} : MissionPlanner.Plugin.Plugin
    {{
        public override string Name {{ get {{ return "MAVForge " + Dialect.Name; }} }}
        public override string Version {{ get {{ return "1.0"; }} }}
        public override string Author {{ get {{ return "Generated by MAVForge"; }} }}

        readonly object locker = new object();
        // msgid -> (sysid, compid, time, fields)
        readonly Dictionary<string, Latest> latest = new Dictionary<string, Latest>();
        EventHandler<MAVLink.MAVLinkMessage> handler;
        ToolStripMenuItem menuItem;

        public class Latest
        {{
            public string Message;
            public uint SysId;
            public byte CompId;
            public DateTime Time;
            public int Count;
            public List<KeyValuePair<string, string>> Fields;
        }}

        public override bool Init()
        {{
            // Register as early as possible so the first packets already decode.
            Dialect.Register();
            return true;
        }}

        public override bool Loaded()
        {{
            Dialect.Register();
            handler = OnPacket;
            Host.comPort.OnPacketReceived += handler;
            menuItem = new ToolStripMenuItem({_str(menu)}, null, (s, e) => ShowWindow());
            if (Host.FDMenuMap != null)
                Host.FDMenuMap.Items.Add(menuItem);
            return true;
        }}

        public override bool Exit()
        {{
            if (handler != null)
                Host.comPort.OnPacketReceived -= handler;
            if (menuItem != null && Host.FDMenuMap != null)
                Host.FDMenuMap.Items.Remove(menuItem);
            return true;
        }}

        void OnPacket(object sender, MAVLink.MAVLinkMessage message)
        {{
            if (message == null || !Dialect.IsDialectMessage(message.msgid))
                return;
            var fields = Dialect.Describe(message);
            if (fields == null)
                return;
            var key = message.msgtypename + "/" + message.sysid + "/" + message.compid;
            lock (locker)
            {{
                Latest l;
                if (!latest.TryGetValue(key, out l))
                    latest[key] = l = new Latest {{ Message = message.msgtypename, SysId = message.sysid, CompId = message.compid }};
                l.Time = DateTime.Now;
                l.Count++;
                l.Fields = fields;
            }}
            UpdateCustomFields(message);
        }}

        /// <summary>Copy scalar fields into free customfieldN slots of the selected vehicle (shared with NAMED_VALUE_FLOAT).</summary>
        void UpdateCustomFields(MAVLink.MAVLinkMessage message)
        {{
            string[] names;
            var mav = Host.comPort.MAV;
            if (mav == null || message.sysid != mav.sysid || !Dialect.QuickFields.TryGetValue(message.msgid, out names))
                return;
            var data = message.data;
            foreach (var f in names)
            {{
                double value;
                if (!Dialect.TryGetNumber(data, f, out value))
                    continue;
                var label = message.msgtypename + "." + f;
                string slot;
                lock (CurrentState.custom_field_names)
                {{
                    slot = CurrentState.custom_field_names.FirstOrDefault(x => x.Value == label).Key;
                    if (slot == null)
                    {{
                        for (int i = 0; i < 20; i++)
                        {{
                            if (!CurrentState.custom_field_names.ContainsKey("customfield" + i))
                            {{
                                slot = "customfield" + i;
                                CurrentState.custom_field_names[slot] = label;
                                break;
                            }}
                        }}
                    }}
                }}
                if (slot == null)
                    return; // all 20 slots in use; the window and the MAVLink Inspector still show it
                var prop = typeof(CurrentState).GetProperty(slot);
                if (prop != null)
                    prop.SetValue(mav.cs, (float)value, null);
            }}
        }}

        List<Latest> Snapshot()
        {{
            lock (locker)
            {{
                return latest.Values.OrderBy(l => l.Message).ThenBy(l => l.SysId).ToList();
            }}
        }}

        void ShowWindow()
        {{
            var form = new Form {{ Text = "MAVForge: " + Dialect.Name, Width = 560, Height = 420 }};
            var list = new ListView {{ Dock = DockStyle.Fill, View = View.Details, FullRowSelect = true, GridLines = true }};
            list.Columns.Add("Message", 170);
            list.Columns.Add("Field", 140);
            list.Columns.Add("Value", 200);
            form.Controls.Add(list);
            var timer = new Timer {{ Interval = 500 }};
            timer.Tick += (s, e) =>
            {{
                list.BeginUpdate();
                list.Items.Clear();
                foreach (var l in Snapshot())
                {{
                    var age = (DateTime.Now - l.Time).TotalSeconds;
                    var head = new ListViewItem(new[] {{ l.Message + " (" + l.SysId + "/" + l.CompId + ")",
                        "#" + l.Count, age < 2 ? "live" : age.ToString("0") + " s ago" }});
                    head.Font = new Font(list.Font, FontStyle.Bold);
                    list.Items.Add(head);
                    foreach (var kv in l.Fields)
                        list.Items.Add(new ListViewItem(new[] {{ "", kv.Key, kv.Value }}));
                }}
                list.EndUpdate();
            }};
            form.FormClosed += (s, e) => timer.Dispose();
            timer.Start();
            form.Show();
        }}
    }}
#endif
}}
"""


def readme(d: Dialect) -> str:
    fn = file_name(d)
    first = d.messages[0] if d.messages else None
    cmds = _commands(d)
    send_ex = ""
    if first:
        send_ex = f"""
```csharp
// from your own plugin or script
{namespace(d)}.Send.Packet(new {namespace(d)}.{struct_name(first)} {{ /* fields */ }});
```"""
    cmd_s = ""
    if cmds:
        c = cmds[0]
        short = c.name[len("MAV_CMD_"):] if c.name.startswith("MAV_CMD_") else c.name
        cmd_s = f"""
Custom commands have helpers that send `COMMAND_LONG` and wait for the ack, e.g.
`{namespace(d)}.Send.{pascal(short)}(...)`."""
    return f"""# Mission Planner plugin for `{d.name}`

Generated by MAVForge. No Mission Planner rebuild is needed.

## Install

1. Copy `{fn}` into the `plugins` folder next to `MissionPlanner.exe`
   (for example `C:\\Program Files (x86)\\Mission Planner\\plugins`).
2. Restart Mission Planner. It compiles `.cs` plugins at start-up and records any
   compile errors (see its plugin list and its log).

## What you get

- **Decoding.** The plugin adds the dialect to Mission Planner's message table, so
  the messages pass the CRC check instead of being dropped, and appear by name in
  the MAVLink Inspector (Ctrl+F > MAVLink Inspector) with every field.
- **Quick tab.** Numeric fields of the selected vehicle are copied into Mission
  Planner's custom fields, named `MESSAGE.field`; double-click a Quick tab value to
  pick them. There are 20 slots, shared with `NAMED_VALUE_FLOAT`.
- **Live window.** Right-click the Flight Data map > "MAVForge: {d.name} messages"
  lists the latest values of every message, per vehicle.
- **Sending.** `Send.Packet(struct)` sends any dialect message.{cmd_s}
{send_ex}

## Notes

- The vehicle must send the messages: build the dialect into the firmware (see the
  ArduPilot kit, `mavforge ardupilot`) or send them from a companion computer.
- If Mission Planner already knows a message id (for example a future build that
  includes the dialect), the plugin leaves Mission Planner's definition in place.
- The `Dialect` class (outside `#if !MAVFORGE_CORE_ONLY`) only depends on Mission
  Planner's MAVLink library, so other .NET tools that use that library can reuse it.
"""


def kit(d: Dialect) -> dict[str, str]:
    d = code_safe(d)
    return {file_name(d): plugin_source(d), "README.md": readme(d)}
