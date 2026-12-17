# 0023. Tests run on Windows and macOS; files are written UTF-8 with LF

Date: 2026-12-17 · Status: accepted

**Context.** Most Mission Planner users are on Windows, but CI ran only on Linux. The
first Windows run found real faults: a missing log given as `C:\\...` was taken for a
link URL (the drive letter's colon), `docs` and the kit commands wrote files in the ANSI
code page (a dialect with non-Latin text failed) and with CRLF line endings (the kits'
bash setup scripts then fail on Linux with `/bin/bash^M`), and mavgen's C++11 headers do
not compile there (or on macOS) because they need Linux's `<endian.h>`.

**Decision.** CI's `other-os` job runs the suite on `windows-2025` and `macos-15`.
Everything MAVForge writes as text is UTF-8 with LF line endings on every platform. The
CLI prints characters the console's code page lacks as `?` rather than failing. Tests
that need a pseudo-terminal, bash or Linux-only headers skip themselves elsewhere, with
the reason in the skip message. The C++11 limitation is upstream's and is documented in
the code generation guide rather than patched in generated code.

**Consequences.** Windows and macOS regressions show up on every push. `doctor`'s
Linux system checks (Raspberry Pi and Jetson setup, permissions, getty) are still tested
on Linux only, where they run.
