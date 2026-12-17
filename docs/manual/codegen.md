# Code, docs and bundles

## Generate code

```bash
mavforge generate my_dialect.xml --lang C --lang Python -o generated
mavforge generate my_dialect.xml --lang C --wire-protocol 1.0 -o generated_v1
```

Languages: C, C++11, Python, Java, C#, TypeScript, JavaScript, Lua and Swift. MAVForge
runs pymavlink's `mavgen`, the generator the MAVLink project itself uses, after copying
your dialect and its includes into a temporary folder. If mavgen rejects the dialect it
calls `sys.exit()`; MAVForge catches that and reports the error instead of exiting.
Validate first: the `TEXT_*` checks catch descriptions that would make mavgen write
broken source.

The C++11 headers mavgen writes compile on Linux only: `msgmap.hpp` includes Linux's
`<endian.h>` and calls `htole16`, `htole32` and `htole64`, which macOS (Apple clang) and
Windows (MinGW g++) do not have; seen on GitHub's macos-15 and windows-2025 runners. The
C headers are not affected.

Rust is not a mavgen target; [rust-mavlink](https://github.com/mavlink/rust-mavlink)
reads the dialect XML directly.

## Documentation

```bash
mavforge docs my_dialect.xml -o docs
```

writes Markdown and HTML documentation: each message with its fields, units and enums,
the wire table (offsets and sizes in wire order), CRC_EXTRA, an example frame, and
snippets for sending it with the C library, pymavlink and MAVSDK. The studio's Docs tab
shows the same and downloads either format.

## Encode and decode

```bash
mavforge simulate my_dialect.xml MY_MESSAGE --sample --set field=1.5 -v   # MAVLink 2 frame with a byte map
mavforge simulate my_dialect.xml MY_MESSAGE --sample --v1                  # MAVLink 1
mavforge decode my_dialect.xml "FD 1F 00 ..."
```

When a frame's checksum does not match your dialect, `decode` says so and gives the
CRC_EXTRA the sender used, solved from that one frame: a different number means the
sender was built from a different definition of the message. `mavforge inspect` does the
same for a whole log and finds the commit the sender matches.

MAVLink 2 frames have trailing zero bytes trimmed from the payload, as the C library
does. MAVLink 1 frames leave out extension fields, which matches the C library; pymavlink
differs here.

## Bundles

```bash
mavforge bundle my_dialect.xml --lang C --lang Python -o my_dialect.zip
```

One zip with the dialect XML, the generated code, Markdown and HTML docs, every
[integration kit](index.html#integration-kits), a pymavlink example, a README, and a
GitHub Actions workflow that checks the dialect with mavgen. `--no-qgc`,
`--no-wireshark`, `--no-ardupilot` and `--no-missionplanner` leave kits out. The studio's
Generate tab builds the same zip.
