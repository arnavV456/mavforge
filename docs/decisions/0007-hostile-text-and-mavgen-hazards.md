# 0007. Text that breaks generated code is rejected or made safe

Date: 2026-12-10 · Status: accepted

**Context.** mavgen pastes descriptions, units and labels into generated code without
escaping. Feeding hostile text through every output found these breakages: `${` breaks
mavgen's template engine, `*/` ends a C comment, a backslash breaks Python and Lua,
quotes break Wireshark labels, an enum description ending in `"` breaks Python, a
newline leaves a comment, and a description could close the C++ raw string in the
MAVSDK kit.

**Decision.** Two layers. The validator reports the mavgen hazards as `TEXT_*` errors (no
upstream dialect uses them), and the CLI, studio and kits refuse dialects with errors.
Our own kits build from `integrations/common.code_safe(d)`: one-line text, no comment
terminators, identifiers checked with `safe_ident`, and a raw-string delimiter chosen so
it cannot occur in the content.

**Consequences.** `test_hostile.py` sends quotes, comment markers, Lua brackets, shell
substitutions, HTML and newlines through every generator; each output must still
compile or parse, and a canary file must not appear. Any new kit must be added there.
