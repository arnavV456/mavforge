# 0002. Python, Apache-2.0, permissive generated code

Date: 2026-12-09 · Status: accepted

**Context.** The reference MAVLink tools (pymavlink, mavgen, MAVProxy) are Python, and
the people who write custom messages already have them installed. Companies that adopt
a tool for their firmware need to know they can ship what it generates.

**Decision.** MAVForge is Python 3.10 or later, licensed Apache-2.0 (SPDX expression in
`pyproject.toml`, since setuptools drops table-form licences in 2027). Code and kits it
generates belong to the user, with no licence conditions added by MAVForge.

**Consequences.** Dependencies stay small (`pymavlink`, `lxml`, `pyserial`; FastAPI only
for `serve`). Anything that must run in the browser must also run under Pyodide (no
compiled extensions beyond what Pyodide ships; `ssl` imported only where needed).
