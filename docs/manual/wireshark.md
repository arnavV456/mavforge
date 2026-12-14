# Wireshark

```bash
mavforge wireshark my_dialect.xml --udp-port 14550 -o wireshark
wireshark -X lua_script:wireshark/my_dialect.lua
```

`mavforge wireshark` runs mavgen's Wireshark target for the dialect (and its
includes) and rebinds the dissector to your ports (`--udp-port`, `--tcp-port`,
repeatable). Load it with `wireshark -X lua_script:my_dialect.lua` or copy it
into Wireshark's plugins folder; the generated README has the paths.

Without `--udp-port` and `--tcp-port`, the dissector binds UDP 14550, 14580 and 18570 and
TCP 5760 to 5763. It is tested by loading it into real `tshark`, which must decode
MAVForge-encoded frames field by field (units, enum names, text) on the configured
ports only.
