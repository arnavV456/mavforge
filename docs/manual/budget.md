# Link budget

Will the messages you plan to stream fit on the link? `budget` adds up the bytes per
second each one needs (worst case: a full payload, 13 more bytes when signed) and
compares the total with the link:

```bash
mavforge budget examples/drone_health.xml --baud 57600 --signed \
  --rate DRONE_HEALTH=5 --rate ATTITUDE=10 --rate GLOBAL_POSITION_INT=5 \
  --rate GPS_RAW_INT=2 --rate SYS_STATUS=1 --rate HEARTBEAT=1
```

```
Link: 57600 baud serial (8N1, 5760 B/s)
MAVLink 2, signed; worst-case frame sizes (full payload)

  Message                             Rate   Frame       B/s  Share   Max rate
  ATTITUDE                         10.00Hz     53B     530.0  39.7%     71.7Hz
  DRONE_HEALTH                      5.00Hz     57B     285.0  21.3%     62.4Hz
  GLOBAL_POSITION_INT               5.00Hz     53B     265.0  19.8%     66.7Hz
  GPS_RAW_INT                       2.00Hz     77B     154.0  11.5%     44.5Hz
  SYS_STATUS                        1.00Hz     68B      68.0   5.1%     49.1Hz
  HEARTBEAT                         1.00Hz     34B      34.0   2.5%     97.2Hz

Total 1336.0 B/s of 5760.0 B/s: 23.2% used
Fits with 77% of the link to spare.
```

`--from-log flight.tlog` measures the real rates and frame sizes instead (MAVLink 2
trims trailing zeros, so real frames are often shorter). A serial link carries 10
bits per byte; radios add their own framing and error correction, which you can give
as `--efficiency` if you know it for your radio. `--strict` exits 1 unless the plan
fits with the headroom kept (20% by default), for use in CI. The studio's Budget tab
does the same for the open project.

## Plans in a file

`--plan FILE.json` reads the rates from a JSON object of message name to rate in Hz,
so the plan can live next to the dialect and be checked in CI with `--strict`:

```json
{"ATTITUDE": 10, "GPS_RAW_INT": 5, "DRONE_HEALTH": 5}
```

```bash
mavforge budget my_dialect.xml --baud 57600 --plan streams.json --strict
```
