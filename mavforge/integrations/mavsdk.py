"""Typed C++ client for MAVSDK's MavlinkDirect plugin (no MAVSDK rebuild needed).

MavlinkDirect loads message definitions at runtime with ``load_custom_xml`` and
exchanges fields as JSON, so the generated header embeds the dialect XML and
converts between JSON and plain C++ structs. Custom MAV_CMD entries get typed
helpers built on ``MavlinkDirect::send_command`` (MAVSDK v4.4+), which handles
retransmission and waits for the final COMMAND_ACK.
"""

from __future__ import annotations

import re

from ..model import Dialect, EnumEntry, Field, Message
from .common import code_safe, pascal, safe_ident, sendable_fields, standalone_xml

CPP = {
    "int8_t": "int8_t", "uint8_t": "uint8_t", "int16_t": "int16_t", "uint16_t": "uint16_t",
    "int32_t": "int32_t", "uint32_t": "uint32_t", "int64_t": "int64_t", "uint64_t": "uint64_t",
    "float": "float", "double": "double", "char": "char",
}


def _cpp_type(f: Field) -> str:
    ft = f.ftype
    if ft.base == "char" and ft.array_length:
        return "std::string"
    t = CPP[ft.base]
    return f"std::array<{t}, {ft.array_length}>" if ft.array_length else t


def _struct(m: Message) -> str:
    lines = [f"/// {m.description}" if m.description else "", f"struct {pascal(m.name)} {{"]
    for f in sendable_fields(m):
        ft = f.ftype
        note = f.description + (f" [{f.units}]" if f.units else "")
        if ft.base == "char" and ft.array_length:
            note += f" (max {ft.array_length} chars)"
        lines.append(f"    {_cpp_type(f)} {f.name}{{}};" + (f" ///< {note}" if note.strip() else ""))
    lines.append("};")
    return "\n".join(x for x in lines if x is not None)


MIN_MAVSDK = "4.4"


def commands(d: Dialect) -> list[EnumEntry]:
    """MAV_CMD entries this dialect defines."""
    return [x for e in d.enums if e.name == "MAV_CMD" for x in e.resolved_entries() if x.value is not None]


def _ident(text: str, fallback: str) -> str:
    t = re.sub(r"[^0-9a-zA-Z]+", "_", text).strip("_").lower()
    return safe_ident(t, fallback)


def _enum_members(e) -> list[tuple[str, int]]:
    """(C++ name, value) for each entry: valid identifiers, unique within the enum."""
    out, used = [], set()
    for x in e.resolved_entries():
        if x.value is None:
            continue
        short = x.name[len(e.name) + 1:] if x.name.startswith(e.name + "_") else x.name
        words = [w for w in re.split(r"[^0-9A-Za-z]+", short) if w]
        name = ""
        for w in words:
            if name and name[-1].isdigit() and w[0].isdigit():
                name += "_"  # keep 7_5 from reading as 75
            name += w.capitalize()
        if not name or not name[0].isalpha():
            name = "V" + name  # identifiers cannot start with a digit
        unique, k = name, 2
        while unique in used:
            unique, k = f"{name}{k}", k + 1
        used.add(unique)
        out.append((unique, x.value))
    return out


def _command_params(c: EnumEntry) -> list[tuple[int, str, str, str]]:
    """(index, argument name or "", default expression, doc) for params 1..7."""
    by_index = {}
    for p in c.params:
        try:
            by_index[int(p.get("index", "0"))] = p
        except ValueError:
            continue
    out, used = [], set()
    for i in range(1, 8):
        p = by_index.get(i)
        default = (p or {}).get("default", "")
        if default.lower() == "nan":
            expr = "std::numeric_limits<float>::quiet_NaN()"
        else:
            try:
                expr = f"{float(default)!r}f".replace("inff", "INFINITY") if default else "0.0f"
            except ValueError:
                expr = "0.0f"
        if p is None or p.get("reserved", "").lower() == "true":
            out.append((i, "", expr, ""))
            continue
        name = _ident(p.get("label", ""), f"param{i}")
        if name in used or name in ("target_system", "target_component"):
            name = f"param{i}"
        used.add(name)
        doc = p.get("description", "") + (f" [{p['units']}]" if p.get("units") else "")
        out.append((i, name, expr, doc))
    return out


def _command_method(c: EnumEntry) -> str:
    short = c.name[len("MAV_CMD_"):] if c.name.startswith("MAV_CMD_") else c.name
    fn = "command_" + short.lower()
    params = _command_params(c)
    args = [f"float {n}" for _, n, _, _ in params if n]
    args += ["uint8_t target_system = 1", "uint8_t target_component = 1"]
    docs = [f"    /// {c.description}" if c.description else f"    /// Send {c.name} ({c.value})."]
    docs += [f"    /// @param {n} {doc}".rstrip() for _, n, _, doc in params if n]
    sets = "\n".join(f'        j["param{i}"] = {n or expr};' for i, n, expr, _ in params)
    return f"""{chr(10).join(docs)}
    CommandAck {fn}({", ".join(args)}) const
    {{
        nlohmann::json j;
        j["target_system"] = target_system;
        j["target_component"] = target_component;
        j["command"] = {c.value}; // {c.name}
        j["confirmation"] = 0;
{sets}
        mavsdk::MavlinkDirect::MavlinkMessage msg{{}};
        msg.message_name = "COMMAND_LONG";
        msg.target_system_id = target_system;
        msg.target_component_id = target_component;
        msg.fields_json = j.dump();
        return CommandAck::from(_direct.send_command(msg));
    }}
"""


def raw_delimiter(text: str) -> str:
    """A C++ raw-string delimiter (max 16 chars) whose closing sequence is not in ``text``."""
    for i in range(10000):
        delim = "MAVFORGE_XML" if i == 0 else f"MFXML{i}"
        if f"){delim}\"" not in text:
            return delim
    raise ValueError("no usable raw string delimiter")


def header(d: Dialect) -> str:
    ns = d.name.lower()
    xml = standalone_xml(d)
    delim = raw_delimiter(xml)
    cmds = commands(d)
    parts = [f"""// Generated by MAVForge from {d.name}.xml.
// Requires MAVSDK v{MIN_MAVSDK}+ (MavlinkDirect plugin) and nlohmann/json.
#pragma once

#include <mavsdk/mavsdk.hpp>
#include <mavsdk/plugins/mavlink_direct/mavlink_direct.hpp>
#include <nlohmann/json.hpp>

#include <array>
#include <cstdint>
#include <functional>
#include <limits>
#include <memory>
#include <string>
#include <type_traits>
#include <utility>

namespace {ns} {{

namespace detail {{
// MavlinkDirect writes NaN/Inf as JSON null; read those back as NaN, and a
// missing or null non-float field as its default.
template<typename T> T get(const nlohmann::json& j, const char* key)
{{
    const auto it = j.find(key);
    if (it == j.end() || it->is_null()) {{
        if constexpr (std::is_floating_point_v<T>) return std::numeric_limits<T>::quiet_NaN();
        else return T{{}};
    }}
    return it->template get<T>();
}}

template<typename T, std::size_t N> std::array<T, N> get_array(const nlohmann::json& j, const char* key)
{{
    std::array<T, N> out{{}};
    const auto it = j.find(key);
    if (it == j.end() || !it->is_array()) return out;
    for (std::size_t i = 0; i < N && i < it->size(); ++i) {{
        const auto& v = (*it)[i];
        if (v.is_null()) {{
            if constexpr (std::is_floating_point_v<T>) out[i] = std::numeric_limits<T>::quiet_NaN();
        }} else {{
            out[i] = v.template get<T>();
        }}
    }}
    return out;
}}
}} // namespace detail

/// The dialect definition, without includes, for MavlinkDirect::load_custom_xml().
inline const char* dialect_xml()
{{
    return R"{delim}({xml}){delim}";
}}
"""]
    for e in d.enums:
        members = _enum_members(e)
        vals = [v for _, v in members]
        base = ("int64_t" if min(vals) < -2**31 or max(vals) > 2**31 - 1 else "int32_t") if vals and min(vals) < 0 \
            else ("uint64_t" if vals and max(vals) > 0xFFFFFFFF else "uint32_t")
        parts.append(f"enum class {pascal(e.name)} : {base} {{")
        for name, v in members:
            parts.append(f"    {name} = {v}{'ULL' if base == 'uint64_t' else ''},")
        parts.append("};\n")
    for m in d.messages:
        parts.append(_struct(m) + "\n")

    if cmds:
        parts.append("""/// Outcome of a command: transport result plus the autopilot's MAV_RESULT.
struct CommandAck {
    /// Success means a final COMMAND_ACK arrived; check accepted() for the verdict.
    mavsdk::MavlinkDirect::Result result{mavsdk::MavlinkDirect::Result::Unknown};
    int mav_result{-1}; ///< MAV_RESULT from the ack (0 = accepted), -1 if no ack
    int result_param2{0}; ///< Command-specific extra value from the ack

    bool accepted() const
    {
        return result == mavsdk::MavlinkDirect::Result::Success && mav_result == 0;
    }

    static CommandAck from(const std::pair<mavsdk::MavlinkDirect::Result, mavsdk::MavlinkDirect::MavlinkMessage>& r)
    {
        CommandAck out;
        out.result = r.first;
        if (r.first == mavsdk::MavlinkDirect::Result::Success && !r.second.fields_json.empty()) {
            const auto j = nlohmann::json::parse(r.second.fields_json, nullptr, false);
            if (!j.is_discarded()) {
                out.mav_result = detail::get<int>(j, "result");
                out.result_param2 = detail::get<int>(j, "result_param2");
            }
        }
        return out;
    }
};
""")

    parts.append(f"""class Client {{
public:
    explicit Client(std::shared_ptr<mavsdk::System> system) : _direct(std::move(system)) {{}}

    /// Call once before sending or subscribing.
    mavsdk::MavlinkDirect::Result load() const {{ return _direct.load_custom_xml(dialect_xml()); }}

    void unsubscribe(mavsdk::MavlinkDirect::MessageHandle handle) {{ _direct.unsubscribe_message(handle); }}
""")
    for m in d.messages:
        P, low = pascal(m.name), m.name.lower()
        to_json = "\n".join(f'        j["{f.name}"] = value.{f.name};' for f in sendable_fields(m))
        from_json = []
        for f in sendable_fields(m):
            t = _cpp_type(f)
            ft = f.ftype
            if ft.array_length and ft.base != "char":
                from_json.append(f'        out.{f.name} = detail::get_array<{CPP[ft.base]}, {ft.array_length}>(j, "{f.name}");')
            else:
                from_json.append(f'        out.{f.name} = detail::get<{t}>(j, "{f.name}");')
        from_json_s = "\n".join(from_json)
        parts.append(f"""    mavsdk::MavlinkDirect::Result send_{low}(
        const {P}& value, uint8_t target_system = 0, uint8_t target_component = 0) const
    {{
        nlohmann::json j;
{to_json}
        mavsdk::MavlinkDirect::MavlinkMessage msg{{}};
        msg.message_name = "{m.name}";
        msg.target_system_id = target_system;
        msg.target_component_id = target_component;
        msg.fields_json = j.dump();
        return _direct.send_message(msg);
    }}

    using {P}Callback = std::function<void(const {P}&, uint32_t system_id, uint32_t component_id)>;

    mavsdk::MavlinkDirect::MessageHandle subscribe_{low}({P}Callback callback)
    {{
        return _direct.subscribe_message(
            "{m.name}", [callback](mavsdk::MavlinkDirect::MavlinkMessage msg) {{
                callback(parse_{low}(msg.fields_json), msg.system_id, msg.component_id);
            }});
    }}

    static {P} parse_{low}(const std::string& fields_json)
    {{
        const auto j = nlohmann::json::parse(fields_json, nullptr, false);
        {P} out{{}};
        if (!j.is_object()) return out;
{from_json_s}
        return out;
    }}
""")
    for c in cmds:
        parts.append(_command_method(c))
    parts.append("""private:
    mutable mavsdk::MavlinkDirect _direct;
};

} // namespace """ + ns + "\n")
    return "\n".join(parts)


def example_cpp(d: Dialect) -> str:
    ns = d.name.lower()
    cmds = commands(d)
    cmd_demo = ""
    if cmds:
        c = cmds[0]
        short = c.name[len("MAV_CMD_"):] if c.name.startswith("MAV_CMD_") else c.name
        nargs = sum(1 for _, n, _, _ in _command_params(c) if n)
        args = ", ".join(["0.0f"] * nargs)
        cmd_demo = f"""
    const auto ack = client.command_{short.lower()}({args});
    std::cout << "{c.name}: " << (ack.accepted() ? "accepted" : "not accepted")
              << " (transport " << ack.result << ", MAV_RESULT " << ack.mav_result << ")\\n";
"""
    m = d.messages[0] if d.messages else None
    body = ""
    if m:
        P, low = pascal(m.name), m.name.lower()
        shown = next((f for f in sendable_fields(m) if not f.ftype.array_length or f.ftype.base == "char"), None)
        show = (f' << " {shown.name}=" << ' + (f"+v.{shown.name}" if shown.ftype.base in ("uint8_t", "int8_t") else f"v.{shown.name}")
                if shown else "")
        body = f"""
    auto sub = client.subscribe_{low}([](const {ns}::{P}& v, uint32_t sysid, uint32_t) {{
        std::cout << "{m.name} from system " << sysid{show} << '\\n';{"" if shown else chr(10) + "        (void)v;"}
    }});

    {ns}::{P} out{{}};
    auto result = client.send_{low}(out);
    std::cout << "send: " << result << '\\n';

{cmd_demo}
    std::this_thread::sleep_for(std::chrono::seconds(10));
    client.unsubscribe(sub);
"""
    return f"""#include "{ns}_client.hpp"

#include <chrono>
#include <iostream>
#include <thread>

using namespace mavsdk;

int main(int argc, char** argv)
{{
    const std::string url = argc > 1 ? argv[1] : "udpin://0.0.0.0:14540";
    Mavsdk mavsdk{{Mavsdk::Configuration{{ComponentType::CompanionComputer}}}};
    if (mavsdk.add_any_connection(url) != ConnectionResult::Success) {{
        std::cerr << "connection failed\\n";
        return 1;
    }}
    auto system = mavsdk.first_autopilot(10.0);
    if (!system) {{
        std::cerr << "no autopilot found\\n";
        return 1;
    }}

    {ns}::Client client{{system.value()}};
    if (client.load() != MavlinkDirect::Result::Success) {{
        std::cerr << "could not load dialect XML\\n";
        return 1;
    }}
{body}    return 0;
}}
"""


def cmake(d: Dialect) -> str:
    return f"""cmake_minimum_required(VERSION 3.13)
project({d.name}_mavsdk_example CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(MAVSDK {MIN_MAVSDK} REQUIRED)
find_package(nlohmann_json REQUIRED)

add_executable({d.name}_example example.cpp)
target_link_libraries({d.name}_example PRIVATE MAVSDK::mavsdk nlohmann_json::nlohmann_json)
"""


def kit(d: Dialect) -> dict[str, str]:
    d = code_safe(d)
    ns = d.name.lower()
    cmds = commands(d)
    cmd_note = ("- `command_<name>(...)` per custom MAV_CMD: sends COMMAND_LONG with "
                "`MavlinkDirect::send_command`, which retransmits and waits for the final "
                "COMMAND_ACK. `CommandAck::accepted()` tells you whether the autopilot accepted it.\n"
                if cmds else "")
    return {
        f"{ns}_client.hpp": header(d),
        "example.cpp": example_cpp(d),
        "CMakeLists.txt": cmake(d),
        "README.md": f"""# MAVSDK client for `{d.name}`

`{ns}_client.hpp` wraps MAVSDK's `MavlinkDirect` plugin (MAVSDK v{MIN_MAVSDK} and later).
MavlinkDirect loads message definitions at runtime, so you do **not** need to
rebuild MAVSDK with a custom dialect. The header embeds this dialect's XML and
converts the JSON field values MavlinkDirect uses to plain C++ structs.

- `send_<message>(value)` / `subscribe_<message>(callback)` per message.
- NaN and infinite floats arrive from MAVSDK as JSON `null`; the parser turns
  them back into NaN instead of throwing.
{cmd_note}

```
cmake -B build && cmake --build build
./build/{d.name}_example udpin://0.0.0.0:14540
```

Requires: MAVSDK v{MIN_MAVSDK}+ and nlohmann/json (`apt install nlohmann-json3-dev`).
""",
    }
