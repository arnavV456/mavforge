from __future__ import annotations

from ..model import Dialect, Message
from ..xmlio import to_xml


# Keywords of C, C++, C#, Lua, Python, Java and JavaScript, which generated code
# cannot use as identifiers (argument names made from labels, for example).
CODE_KEYWORDS = set("""
alignas alignof and and_eq asm auto bitand bitor bool break case catch char class compl concept const
consteval constexpr constinit const_cast continue co_await co_return co_yield decltype default delete do
double dynamic_cast else enum explicit export extern false float for friend goto if inline int long mutable
namespace new noexcept not not_eq nullptr operator or or_eq private protected public register
reinterpret_cast requires return short signed sizeof static static_assert static_cast struct switch
template this thread_local throw true try typedef typeid typename union unsigned using virtual void
volatile wchar_t while xor xor_eq abstract as base byte checked decimal delegate event fixed foreach
implicit in interface internal is lock null object out override params readonly ref sbyte sealed
stackalloc string uint ulong unchecked unsafe ushort elif except finally from global import lambda
nonlocal pass raise with yield def del None True False boolean extends final implements instanceof
native package strictfp super synchronized throws transient function var let typeof local nil then end
repeat until elseif goto
""".split())


def safe_ident(name: str, fallback: str) -> str:
    """``name`` if it can be an identifier in every generated language, else ``fallback``."""
    if not name or name[0].isdigit() or name in CODE_KEYWORDS or name.lower() in CODE_KEYWORDS:
        return fallback
    return name


def pascal(name: str) -> str:
    return "".join(p.capitalize() for p in name.lower().split("_") if p)


def standalone_xml(d: Dialect) -> str:
    """Dialect XML with includes removed (for runtime loaders such as MAVSDK)."""
    from copy import deepcopy
    x = deepcopy(d)
    x.includes = []
    return to_xml(x)


def _one_line(text):
    """Free text as it may appear in a generated comment or string: one line, and
    no '*/' that could end a C-style comment early."""
    if not text:
        return text
    return " ".join(str(text).split()).replace("*/", "* /")


def code_safe(d: Dialect) -> Dialect:
    """A copy of ``d`` whose descriptions, units and labels are safe to place in
    generated source code. Projects from the studio or API can contain newlines,
    which would otherwise let a description escape its comment."""
    from copy import deepcopy
    x = deepcopy(d)
    for e in x.enums:
        e.description = _one_line(e.description)
        for en in e.entries:
            en.description = _one_line(en.description)
            en.params = [{k: _one_line(v) for k, v in p.items()} for p in en.params]
    for m in x.messages:
        m.description = _one_line(m.description)
        for f in m.fields:
            f.description = _one_line(f.description)
            f.units = _one_line(f.units)
    return x


def sendable_fields(m: Message):
    return [f for f in m.fields if f.ftype.base != "uint8_t_mavlink_version"]
