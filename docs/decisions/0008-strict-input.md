# 0008. Every input is type-checked and include names are plain file names

Date: 2026-12-10 · Status: accepted

**Context.** Fuzzing the studio API found crashes on malformed projects, and an include
name went straight into a file path (`../x` could reach outside the definitions
folder). Later, attribute names in a project could inject XML into the written dialect.

**Decision.** `model.from_dict` type-checks every value and raises a clear error.
Include names must match `INCLUDE_RE` (a plain `*.xml` name), checked both when loading
and in the registry. Attribute names are checked before they are written. An empty
dialect is a validation error (`DIALECT_EMPTY`).

**Consequences.** `test_fuzz.py` sends random JSON to every endpoint and mutated XML
(including XXE and entity bombs) to the parser; none may crash or escape.
