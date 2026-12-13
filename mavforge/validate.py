"""Validation rules. Each finding is a Diagnostic with a stable code.

Errors break code generation or the protocol; warnings are likely mistakes or
interoperability problems; info items explain consequences (field reordering,
MAVLink 2 requirements) that surprise people new to MAVLink.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from . import id_ranges as idr
from .advisor import advise
from .crc import crc_extra
from .model import MAX_FIELDS, MAX_MESSAGE_ID, MAX_PAYLOAD, Dialect, Enum, Message
from .registry import Registry
from .types import INTEGER_TYPES, PRIMITIVES, parse_type
from .wire import ordered_fields, payload_length, was_reordered

MSG_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
FIELD_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Words that break at least one mavgen target language when used as a field name.
RESERVED = set("""
alignas alignof and and_eq asm auto bitand bitor bool break case catch char class compl
const constexpr const_cast continue decltype default delete do double dynamic_cast else
enum explicit export extern false float for friend goto if inline int long mutable
namespace new noexcept not not_eq nullptr operator or or_eq private protected public
register reinterpret_cast return short signed sizeof static static_assert static_cast
struct switch template this thread_local throw true try typedef typeid typename union
unsigned using virtual void volatile wchar_t while xor xor_eq
as assert async await def del elif except finally from global import in is lambda
nonlocal pass raise with yield
abstract boolean byte extends final implements instanceof interface native package
strictfp super synchronized throws transient
function var let typeof await crate fn impl loop match mod move mut pub ref self
""".split())


@dataclass
class Diagnostic:
    severity: str  # error | warning | info
    code: str
    message: str
    path: str = ""
    hint: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@lru_cache(maxsize=1)
def allowed_units() -> frozenset[str]:
    """Units accepted by mavgen's schema (read from pymavlink's mavschema.xsd)."""
    try:
        import pymavlink.generator as g
        xsd = Path(g.__file__).parent / "mavschema.xsd"
        ns = {"xs": "http://www.w3.org/2001/XMLSchema"}
        root = ET.parse(xsd).getroot()
        for st in root.findall("xs:simpleType", ns):
            if st.get("name") == "SI_Unit":
                return frozenset(e.get("value") for e in st.iter(f"{{{ns['xs']}}}enumeration"))
    except Exception:
        pass
    return frozenset()


class _Ctx:
    def __init__(self) -> None:
        self.items: list[Diagnostic] = []

    def add(self, sev: str, code: str, msg: str, path: str = "", hint: str = "") -> None:
        self.items.append(Diagnostic(sev, code, msg, path, hint))


def _check_enum(ctx: _Ctx, e: Enum, ei: int) -> None:
    p = f"enums[{ei}]"
    if not IDENT_RE.match(e.name):
        ctx.add("error", "ENUM_NAME_INVALID", f"Enum name '{e.name}' is not a valid identifier", p)
    elif not MSG_NAME_RE.match(e.name):
        ctx.add("warning", "ENUM_NAME_STYLE", f"Enum '{e.name}' should be UPPER_SNAKE_CASE", p)
    if not e.entries:
        ctx.add("warning", "ENUM_EMPTY", f"Enum '{e.name}' has no entries", p)
    names, values = set(), {}
    for j, ent in enumerate(e.resolved_entries()):
        ep = f"{p}.entries[{j}]"
        if not IDENT_RE.match(ent.name):
            ctx.add("error", "ENTRY_NAME_INVALID", f"Entry '{ent.name}' is not a valid identifier", ep)
        elif not ent.name.startswith(e.name + "_"):
            ctx.add("warning", "ENTRY_PREFIX",
                    f"Entry '{ent.name}' should start with '{e.name}_'", ep,
                    "MAVLink convention prefixes entries with the enum name; C code generation relies on unique global names.")
        if ent.name in names:
            ctx.add("error", "ENTRY_DUPLICATE_NAME", f"Duplicate entry name '{ent.name}' in {e.name}", ep)
        names.add(ent.name)
        if ent.value is not None and ent.value < 0:
            ctx.add("error", "ENTRY_NEGATIVE", f"{ent.name}: negative values are not allowed by the MAVLink schema", ep)
        if ent.value in values:
            ctx.add("error", "ENTRY_DUPLICATE_VALUE",
                    f"{ent.name} = {ent.value} duplicates {values[ent.value]}", ep)
        values[ent.value] = ent.name
        if e.bitmask and ent.value and ent.value & (ent.value - 1):
            ctx.add("warning", "BITMASK_NOT_POW2",
                    f"{ent.name} = {ent.value} is not a single bit in bitmask enum {e.name}", ep)
        if e.entries[j].value is None:
            ctx.add("info", "ENTRY_AUTOVALUE",
                    f"{ent.name} has no explicit value; it gets {ent.value}", ep,
                    "Give every entry an explicit value so reordering cannot silently change it.")


def _check_message(ctx: _Ctx, m: Message, mi: int, enums: dict[str, Enum]) -> None:
    p = f"messages[{mi}]"
    if not MSG_NAME_RE.match(m.name):
        ctx.add("error", "MSG_NAME_INVALID",
                f"Message name '{m.name}' must be UPPER_SNAKE_CASE (A-Z, 0-9, _)", p)
    if not 0 <= m.id <= MAX_MESSAGE_ID:
        ctx.add("error", "MSG_ID_RANGE", f"{m.name}: id {m.id} is outside 0..{MAX_MESSAGE_ID}", p)
    elif m.id > 255:
        ctx.add("info", "MSG_NEEDS_V2", f"{m.name}: id {m.id} > 255, so it can only be sent over MAVLink 2", p)
    if m.id > 65535:
        ctx.add("warning", "MSG_ID_16BIT",
                f"{m.name}: id {m.id} does not fit in 16 bits", p,
                "Older APIs take a 16-bit id (e.g. the deprecated MAVSDK MavlinkPassthrough::subscribe_message). Prefer an id <= 65535.")
    if not m.description.strip():
        ctx.add("warning", "MSG_NO_DESCRIPTION", f"{m.name} has no description", p)
    if not m.fields:
        ctx.add("error", "MSG_NO_FIELDS", f"{m.name} has no fields", p)
    if len(m.fields) > MAX_FIELDS:
        ctx.add("error", "MSG_TOO_MANY_FIELDS", f"{m.name} has {len(m.fields)} fields (max {MAX_FIELDS})", p)

    seen: set[str] = set()
    version_fields = 0
    units_ok = allowed_units()
    types_ok = True
    for fi, f in enumerate(m.fields):
        fp = f"{p}.fields[{fi}]"
        if not IDENT_RE.match(f.name):
            ctx.add("error", "FIELD_NAME_INVALID", f"{m.name}.{f.name or '?'}: not a valid identifier", fp)
        elif not FIELD_NAME_RE.match(f.name):
            ctx.add("warning", "FIELD_NAME_STYLE", f"{m.name}.{f.name}: field names should be lower_snake_case", fp)
        if f.name.lower() in RESERVED:
            ctx.add("error", "FIELD_NAME_RESERVED",
                    f"{m.name}.{f.name}: '{f.name}' is a keyword in a generated language", fp,
                    "Rename it, e.g. add a suffix like '_value'.")
        if f.name in seen:
            ctx.add("error", "FIELD_DUPLICATE", f"{m.name}: duplicate field '{f.name}'", fp)
        seen.add(f.name)
        try:
            ft = parse_type(f.type)
        except ValueError as ex:
            ctx.add("error", "FIELD_TYPE_INVALID", f"{m.name}.{f.name}: {ex}", fp,
                    "Use one of: " + ", ".join(t for t in PRIMITIVES if t != "uint8_t_mavlink_version"))
            types_ok = False
            continue
        if ft.base == "uint8_t_mavlink_version":
            version_fields += 1
            if ft.array_length:
                ctx.add("error", "VERSION_FIELD_ARRAY", f"{m.name}.{f.name}: uint8_t_mavlink_version cannot be an array", fp)
        if ft.array_length > 255:
            ctx.add("error", "ARRAY_TOO_LONG", f"{m.name}.{f.name}: array length {ft.array_length} > 255", fp)
        if f.units and units_ok and f.units not in units_ok:
            ctx.add("warning", "UNITS_UNKNOWN", f"{m.name}.{f.name}: units '{f.units}' are not in the MAVLink schema's list", fp,
                    "mavgen --strict-units rejects these, and upstream MAVLink review requires listed units. "
                    "Common ones: m, m/s, deg, rad, degC, V, A, %, s, ms, us, Hz.")
        if f.enum:
            if f.enum not in enums:
                ctx.add("error", "ENUM_MISSING", f"{m.name}.{f.name}: enum '{f.enum}' is not defined", fp,
                        "Define it in this dialect or include the dialect that defines it.")
            else:
                if ft.base not in INTEGER_TYPES:
                    ctx.add("error", "ENUM_FIELD_TYPE", f"{m.name}.{f.name}: enum fields must be an integer type, not {ft.base}", fp)
                else:
                    hi = PRIMITIVES[ft.base][3]
                    entries = [e for e in enums[f.enum].resolved_entries() if e.value is not None]
                    big = [e for e in entries if e.value > hi]
                    if big and enums[f.enum].bitmask and any(e.value <= hi for e in entries):
                        # Bitmasks may grow past a field's width on purpose: upstream keeps the low bits
                        # in a narrow field and adds a wider one (GIMBAL_DEVICE_INFORMATION.cap_flags2).
                        ctx.add("warning", "ENUM_OVERFLOW",
                                f"{m.name}.{f.name}: flags of {f.enum} above {ft.base} cannot be set in this field: "
                                + ", ".join(e.name for e in big[:4]) + ("..." if len(big) > 4 else ""), fp,
                                "Fine if a wider field carries them; otherwise widen the field.")
                    elif big:
                        ctx.add("error", "ENUM_OVERFLOW",
                                f"{m.name}.{f.name}: {f.enum} has values up to {max(e.value for e in big)}, "
                                f"which do not fit in {ft.base}", fp)
                if f.display == "bitmask" and not enums[f.enum].bitmask:
                    ctx.add("warning", "DISPLAY_BITMASK", f"{m.name}.{f.name}: display=bitmask but {f.enum} is not a bitmask enum", fp)
    if version_fields > 1:
        ctx.add("error", "VERSION_FIELD_MULTIPLE", f"{m.name}: more than one uint8_t_mavlink_version field", p)
    if not types_ok:
        return

    plen = payload_length(m)
    if plen > MAX_PAYLOAD:
        ctx.add("error", "PAYLOAD_TOO_LARGE", f"{m.name}: payload is {plen} bytes (max {MAX_PAYLOAD})", p,
                "Split the message or shrink arrays/types (e.g. float instead of double).")
    elif plen > 200:
        ctx.add("warning", "PAYLOAD_LARGE", f"{m.name}: payload is {plen} bytes; large messages cost link bandwidth", p)
    if was_reordered(m):
        order = ", ".join(f.name for f in ordered_fields(m))
        ctx.add("info", "FIELDS_REORDERED",
                f"{m.name}: fields go on the wire as: {order}", p,
                "MAVLink sorts non-extension fields by type size (largest first). Declaration order is kept for function arguments.")
    if m.extension_fields:
        ctx.add("info", "HAS_EXTENSIONS",
                f"{m.name}: {len(m.extension_fields)} extension field(s) are sent only over MAVLink 2", p)


_ALLOC_CODES = {
    idr.DIALECT: ("warning", "ID_ALLOCATED"),
    idr.RESERVED: ("warning", "ID_RESERVED"),
    idr.NEXT: ("warning", "ID_NEXT_BLOCK"),
    idr.FUTURE: ("info", "ID_FUTURE_BLOCK"),
}


def _check_allocation(ctx: _Ctx, d: Dialect, what: str, value: int, name: str,
                      path: str, registry: Registry | None) -> None:
    """Warn when an id sits in a block upstream has given (or will give) to someone."""
    if registry is None or not registry.available:
        return
    own = f"{d.name}.xml".lower()
    hits = [r for r in idr.find(registry.id_ranges, what, value) if r.owner.lower() != own]
    if not hits:
        return
    r = hits[0]
    sev, code = _ALLOC_CODES[r.kind]
    unit = "id" if what == "messages" else "command"
    if r.kind == idr.DIALECT:
        msg = f"{name}: {unit} {value} is inside the {what} block {r.label()} allocated to {r.owner}"
        hint = "That vendor may add messages there at any time. Pick an id outside allocated blocks ('mavforge suggest-id')."
    elif r.kind == idr.RESERVED:
        who = r.owner.split(": ", 1)[1] if ": " in r.owner else ""
        msg = f"{name}: {unit} {value} is inside the reserved {what} block {r.label()}" + (f" ({who})" if who else "")
        hint = "Reserved blocks hold dialects that are not published upstream. " + (f"Owner: {r.note}." if r.note else "")
    elif r.kind == idr.NEXT:
        msg = f"{name}: {unit} {value} is in {r.label()}, the next block upstream will allocate"
        hint = "The next vendor to request a block will get these ids. Request your own block upstream or pick another id."
    else:
        msg = f"{name}: {unit} {value} is in {r.label()}, where upstream will allocate future vendor blocks"
        hint = "Fine for private use today; if you plan to publish, request an official block."
    ctx.add(sev, code, msg, path, hint.strip())


def _check_texts(ctx: _Ctx, d: Dialect) -> None:
    """Free text ends up inside code generated by mavgen, which does not escape it.
    Flag the sequences that break at least one mavgen target (none occur upstream)."""
    def check(text, path, what, kind="desc"):
        if not text:
            return
        t = str(text)
        if "${" in t:
            ctx.add("error", "TEXT_TEMPLATE_SYNTAX", f"{what} contains '${{', which breaks mavgen's code templates",
                    path, "Remove the '${' (for example write '$ {').")
        if "*/" in t:
            ctx.add("error", "TEXT_COMMENT_END", f"{what} contains '*/', which ends a comment in generated C, C++, Java and C# code",
                    path, "Write '* /' instead.")
        if "\\" in t:
            ctx.add("error", "TEXT_BACKSLASH", f"{what} contains a backslash, which breaks generated Python and Lua strings",
                    path, "Use '/' or spell it out.")
        if kind == "label" and '"' in t:
            ctx.add("error", "TEXT_QUOTE", f"{what} contains a double quote, which breaks the generated Wireshark dissector",
                    path, "Use single quotes.")
        if kind == "enum" and (t.rstrip().endswith('"') or '"""' in t):
            ctx.add("error", "TEXT_QUOTE", f"{what} ends with a double quote, which breaks mavgen's Python output",
                    path, "End the sentence with a full stop, or use single quotes.")
    for ei, e in enumerate(d.enums):
        check(e.description, f"enums[{ei}]", f"Enum {e.name} description", "enum")
        for j, en in enumerate(e.entries):
            check(en.description, f"enums[{ei}].entries[{j}]", f"{en.name} description", "enum")
            for p in en.params:
                for key in ("label", "units", "description"):
                    check(p.get(key), f"enums[{ei}].entries[{j}]",
                          f"{en.name} param {p.get('index', '?')} {key}", "enum" if key == "description" else "label")
    for mi, m in enumerate(d.messages):
        check(m.description, f"messages[{mi}]", f"{m.name} description")
        for fi, f in enumerate(m.fields):
            check(f.description, f"messages[{mi}].fields[{fi}]", f"{m.name}.{f.name} description")
            check(f.units, f"messages[{mi}].fields[{fi}]", f"{m.name}.{f.name} units", "label")


_BOOL = {"true", "false"}


def _num(v: str | None) -> float | None:
    """A float attribute (NaN allowed), or None if it is not a number."""
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _check_commands(ctx: _Ctx, d: Dialect, enums: dict[str, Enum], units_ok: frozenset[str]) -> None:
    """MAV_CMD entries: IDs that fit COMMAND_LONG, and well-formed <param> definitions."""
    for ei, e in enumerate(d.enums):
        if e.name != "MAV_CMD":
            continue
        for j, ent in enumerate(e.resolved_entries()):
            ep = f"enums[{ei}].entries[{j}]"
            if ent.value is not None and ent.value > 65535:
                ctx.add("error", "CMD_ID_RANGE", f"{ent.name} = {ent.value}: command numbers must fit in "
                        "COMMAND_LONG.command, a uint16_t (0..65535)", ep)
            for k, v in ent.extra.items():
                if v.lower() not in _BOOL:
                    ctx.add("error", "CMD_ATTRIBUTE", f"{ent.name}: {k}=\"{v}\" must be true or false", ep)
            flags = {k for k, v in ent.extra.items() if v.lower() == "true"}
            if "isDestination" in flags and "hasLocation" not in flags:
                ctx.add("warning", "CMD_DESTINATION", f"{ent.name}: isDestination needs hasLocation as well", ep,
                        "The schema defines isDestination as requiring hasLocation (the position in params 5, 6, 7).")
            seen: set[int] = set()
            for p in ent.params:
                raw = p.get("index", "")
                what = f"{ent.name} param {raw or '?'}"
                try:
                    idx = int(raw)
                except ValueError:
                    idx = 0
                if not 1 <= idx <= 7:
                    ctx.add("error", "CMD_PARAM_INDEX", f"{what}: the index must be 1 to 7", ep,
                            "COMMAND_LONG and COMMAND_INT carry seven parameters, param1 to param7.")
                    continue
                if idx in seen:
                    ctx.add("error", "CMD_PARAM_DUPLICATE", f"{ent.name}: param {idx} is defined twice", ep)
                seen.add(idx)
                for key in ("minValue", "maxValue", "increment", "default"):
                    if p.get(key) not in (None, "") and _num(p.get(key)) is None:
                        ctx.add("error", "CMD_PARAM_NUMBER", f"{what}: {key} '{p.get(key)}' is not a number", ep)
                dp = p.get("decimalPlaces")
                if dp not in (None, "") and not (dp.isdigit() and int(dp) <= 255):
                    ctx.add("error", "CMD_PARAM_NUMBER", f"{what}: decimalPlaces '{dp}' must be a whole number", ep)
                if p.get("reserved") not in (None, "") and p.get("reserved", "").lower() not in _BOOL:
                    ctx.add("error", "CMD_ATTRIBUTE", f"{what}: reserved must be true or false", ep)
                lo, hi = _num(p.get("minValue")), _num(p.get("maxValue"))
                if lo is not None and hi is not None and lo > hi:
                    ctx.add("error", "CMD_PARAM_RANGE", f"{what}: minValue {lo:g} is above maxValue {hi:g}", ep)
                df = _num(p.get("default"))
                if df is not None and df == df and ((lo is not None and df < lo) or (hi is not None and df > hi)):
                    ctx.add("warning", "CMD_PARAM_DEFAULT", f"{what}: the default {df:g} is outside "
                            f"[{'' if lo is None else f'{lo:g}'}, {'' if hi is None else f'{hi:g}'}]", ep)
                if p.get("units") and units_ok and p["units"] not in units_ok:
                    ctx.add("warning", "UNITS_UNKNOWN", f"{what}: units '{p['units']}' are not in the MAVLink "
                            "schema's list", ep)
                if p.get("enum") and p["enum"] not in enums:
                    ctx.add("warning", "CMD_PARAM_ENUM", f"{what}: enum '{p['enum']}' is not defined in the "
                            "dialect or its includes", ep)
            if seen and not any(p.get("label") for p in ent.params) and ent.params:
                ctx.add("info", "CMD_PARAM_LABELS", f"{ent.name}: no parameter has a label", ep,
                        "Ground stations show the label next to each value; the kits use it to name arguments.")


def validate(d: Dialect, registry: Registry | None = None) -> list[Diagnostic]:
    ctx = _Ctx()

    _check_texts(ctx, d)
    if not d.messages and not d.enums:
        ctx.add("error", "DIALECT_EMPTY", "The dialect has no messages or enums", "name",
                "Add a message (or an enum) before generating code.")
    if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", d.name or ""):
        ctx.add("error", "DIALECT_NAME", f"Dialect name '{d.name}' must be a valid identifier (it becomes a file and module name)", "name")

    included: list[Dialect] = []
    if d.includes:
        if registry is None or not registry.available:
            ctx.add("warning", "DEFINITIONS_MISSING",
                    "Upstream definitions are not installed, so includes and ID conflicts cannot be checked",
                    "includes", "Run: mavforge fetch-definitions")
        else:
            for inc in d.includes:
                try:
                    included.extend(x for x in registry.closure([inc]) if x not in included)
                except FileNotFoundError:
                    ctx.add("error", "INCLUDE_MISSING", f"Included file '{inc}' was not found", "includes")

    enums: dict[str, Enum] = {}
    for x in included:
        for e in x.enums:
            enums.setdefault(e.name, e)
    local_enum_names: set[str] = set()
    for ei, e in enumerate(d.enums):
        if e.name in local_enum_names:
            ctx.add("error", "ENUM_DUPLICATE", f"Enum '{e.name}' is defined twice", f"enums[{ei}]")
        local_enum_names.add(e.name)
        if e.name in enums:
            # Allowed by mavgen (entries are merged) but values must not collide.
            base_vals = {en.value: en.name for en in enums[e.name].resolved_entries()}
            base_names = {en.name for en in enums[e.name].resolved_entries()}
            for en in e.resolved_entries():
                if en.name in base_names:
                    ctx.add("error", "ENUM_EXTEND_NAME", f"{e.name}: entry {en.name} already exists in an included dialect", f"enums[{ei}]")
                elif en.value in base_vals:
                    ctx.add("error", "ENUM_EXTEND_VALUE",
                            f"{e.name}: {en.name} = {en.value} collides with {base_vals[en.value]} in an included dialect", f"enums[{ei}]")
            ctx.add("info", "ENUM_EXTENDS", f"Enum '{e.name}' extends the included definition", f"enums[{ei}]")
            merged = Enum(e.name, enums[e.name].description, enums[e.name].bitmask,
                          enums[e.name].resolved_entries() + e.resolved_entries())
            enums[e.name] = merged
        else:
            enums[e.name] = e
        _check_enum(ctx, e, ei)

    _check_commands(ctx, d, enums, allowed_units())

    inc_by_id = registry.messages_by_id(included) if included else {}
    inc_by_name = registry.messages_by_name(included) if included else {}
    all_by_id = registry.messages_by_id() if registry and registry.available else {}
    all_by_name = registry.messages_by_name() if registry and registry.available else {}
    included_names = {x.name for x in included}
    is_private = getattr(registry, "is_private", None)

    def private(dialect_name: str) -> bool:
        return bool(is_private and is_private(dialect_name))

    ids: dict[int, str] = {}
    names: dict[str, int] = {}
    for mi, m in enumerate(d.messages):
        p = f"messages[{mi}]"
        if m.id in ids:
            ctx.add("error", "MSG_ID_DUPLICATE", f"{m.name}: id {m.id} is already used by {ids[m.id]} in this dialect", p)
        ids.setdefault(m.id, m.name)
        if m.name in names:
            ctx.add("error", "MSG_NAME_DUPLICATE", f"Message name {m.name} is used twice", p)
        names[m.name] = m.id
        if m.id in inc_by_id:
            who = ", ".join(f"{n} ({dn}.xml)" for dn, n in ((dn, mm.name) for dn, mm in inc_by_id[m.id]))
            ctx.add("error", "MSG_ID_CONFLICT", f"{m.name}: id {m.id} is already used by {who}", p,
                    "Pick an unused id. Use 'mavforge suggest-id' to find a free one.")
        elif m.id in all_by_id:
            others = [(dn, mm.name) for dn, mm in all_by_id[m.id] if dn not in included_names and dn != d.name]
            pub = [(dn, n) for dn, n in others if not private(dn)]
            priv = [(dn, n) for dn, n in others if private(dn)]
            if pub:
                who = ", ".join(f"{n} ({dn}.xml)" for dn, n in pub)
                ctx.add("warning", "MSG_ID_UPSTREAM", f"{m.name}: id {m.id} is used upstream by {who}", p,
                        "Not a conflict for your includes, but tools that compile every dialect "
                        "(QGroundControl builds all.xml) will reject it. Pick another id.")
            if priv:
                who = ", ".join(f"{n} ({dn}.xml)" for dn, n in priv)
                ctx.add("warning", "MSG_ID_PRIVATE", f"{m.name}: id {m.id} is used by {who}, a private dialect", p,
                        "Not in your includes, but any system that loads both dialects will drop or misread "
                        "one of the two messages. Pick another id.")
        if m.name in all_by_name and m.name not in inc_by_name:
            others = [dn for dn, _ in all_by_name[m.name] if dn not in included_names and dn != d.name]
            pub = [dn for dn in others if not private(dn)]
            priv = [dn for dn in others if private(dn)]
            if pub:
                ctx.add("warning", "MSG_NAME_UPSTREAM", f"{m.name}: the name is used upstream by "
                        + ", ".join(f"{dn}.xml" for dn in pub), p,
                        "Tools that compile every dialect (QGroundControl builds all.xml) will reject it.")
            if priv:
                ctx.add("warning", "MSG_NAME_PRIVATE", f"{m.name}: the name is used by the private dialect "
                        + ", ".join(f"{dn}.xml" for dn in priv), p,
                        "Code generated for both dialects would define the same message twice.")
        if m.id not in inc_by_id and m.id not in all_by_id:
            _check_allocation(ctx, d, "messages", m.id, m.name, p, registry)
        if m.name in inc_by_name:
            ctx.add("error", "MSG_NAME_CONFLICT", f"Message name {m.name} already exists in "
                    + ", ".join(f"{dn}.xml" for dn, _ in inc_by_name[m.name]), p)
        _check_message(ctx, m, mi, enums)

    upstream_cmds: set[tuple[str, int]] = set()
    if registry is not None and registry.available:
        for ud in registry.all_dialects:
            for ue in ud.enums:
                if ue.name == "MAV_CMD":
                    upstream_cmds.update((x.name, x.value) for x in ue.entries if x.value is not None)
    for ei, e in enumerate(d.enums):
        if e.name == "MAV_CMD":
            for j, ent in enumerate(e.resolved_entries()):
                # A command upstream already defines (same name and number) is not a new allocation.
                if ent.value is not None and (ent.name, ent.value) not in upstream_cmds:
                    _check_allocation(ctx, d, "commands", ent.value, ent.name,
                                      f"enums[{ei}].entries[{j}]", registry)

    # Only published dialects count as "standard" messages for the advisor.
    upstream = ([pair for pairs in all_by_name.values() for pair in pairs if not private(pair[0])]
                if all_by_name else None)
    for mi, a in advise(d, upstream):
        ctx.add("info", a.code, a.message, f"messages[{mi}]", a.hint)

    # CRC_EXTRA collisions are legal but worth knowing about when ids are close.
    order = {"error": 0, "warning": 1, "info": 2}
    ctx.items.sort(key=lambda x: order[x.severity])
    return ctx.items


def suggest_ids(d: Dialect, registry: Registry | None, start: int = 43000,
                count: int = 5, limit: int = 65535, margin: int = 50) -> list[int]:
    """Free ids, keeping ``margin`` away from ids used by upstream dialects.

    Ids inside blocks that all.xml allocates or reserves (including the next
    and future allocation blocks) are skipped. The margin leaves room for
    dialects without a declared block to grow.
    """
    local = {m.id for m in d.messages}
    have = registry is not None and registry.available
    upstream = set(registry.messages_by_id().keys()) if have else set()
    blocks = [r for r in registry.id_ranges if r.what == "messages"] if have else []
    out, i = [], start
    while len(out) < count and i <= limit:
        near = any(abs(i - u) <= margin for u in upstream)
        allocated = next((r for r in blocks if r.contains(i)), None)
        if allocated is not None and i >= start:
            i = allocated.high + 1
            continue
        if i not in local and not near:
            out.append(i)
        i += 1
    return out


def summary(diags: list[Diagnostic]) -> dict[str, int]:
    out = {"error": 0, "warning": 0, "info": 0}
    for x in diags:
        out[x.severity] += 1
    return out


def message_info(m: Message) -> dict:
    """Derived facts shown next to a message in the UI and docs."""
    from .wire import layout
    try:
        return {
            "crc_extra": crc_extra(m),
            "payload_length": payload_length(m),
            "base_payload_length": payload_length(m, include_extensions=False),
            "layout": [{"name": s.field.name, "type": s.field.type, "offset": s.offset,
                        "size": s.size, "extension": s.field.extension} for s in layout(m)],
            "reordered": was_reordered(m),
        }
    except ValueError:
        return {}
