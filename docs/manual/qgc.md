# QGroundControl

```bash
mavforge qgc my_dialect.xml -o qgc_kit
qgc_kit/setup_qgc.sh /path/to/qgroundcontrol
```

![Generated QGC panel](../qgc-panel.png)

`mavforge qgc` writes a QGroundControl custom-build overlay:

- one QGC `FactGroup` per message (JSON metadata gives units, decimals and enum names);
- a `QGCCorePlugin` subclass that feeds them from `mavlinkMessage()` and exposes
  `QGroundControl.corePlugin.mavforgeFactGroup(vehicle)` to QML;
- `FlyViewCustomLayer.qml`: a collapsible Fly View panel with values and sparklines
  (arrays as one row, timestamps and bitmasks without charts, scrolls when long);
- `setup_qgc.sh`: clones mavlink at the commit QGC pins, adds the dialect to `all.xml`
  (QGC compiles `all`), copies the overlay into QGC and prints the CMake flags.

Once QGC is built with the dialect, its MAVLink Inspector also lists and charts the
messages. QGC compiles every upstream dialect, so an id or name that is only an
upstream *warning* in `mavforge validate` will break the QGC build; the kit README
lists any such clash.

## What the kit contains

```
qgc_kit/
  dh.xml
  README.md
  setup_qgc.sh
  custom/CMakeLists.txt
  custom/cmake/CustomOverrides.cmake
  custom/qml/FlyViewCustomLayer.qml
  custom/res/MavforgeDhDroneHealth.FactMetaData.json
  custom/src/MavforgeDhFactGroups.cc, .h
  custom/src/MavforgeDhPlugin.cc, .h
```

The C++ is compiled in tests against headers that mirror QGroundControl master's
`FactGroup` and `QGCCorePlugin` API, and the QML panel is loaded in a real Qt Quick
runtime. It has not been built inside a full QGroundControl tree in CI; check it against
your QGC version.
