# A custom MAVLink message in ArduPilot and Mission Planner

In this tutorial you define a new MAVLink message, build it into ArduPilot,
send it from a Lua script on the vehicle, and see it live in Mission Planner.
You will use the ArduPilot simulator (SITL), so no hardware is needed.

It takes about 15 minutes of work plus one firmware build. Prefer to watch first?
Here is the ArduPilot part as a 77-second video: <https://youtu.be/Tqf616xQYy0>

<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/Tqf616xQYy0" title="MAVForge ArduPilot demo" loading="lazy" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>

**You need:**

- A Linux, WSL2 or macOS machine with the
  [ArduPilot build environment](https://ardupilot.org/dev/docs/building-setup-linux.html)
  and an ArduPilot checkout at `~/ardupilot` (with submodules).
- Python 3.10 or newer.
- Mission Planner on Windows, for step 6. You can do everything else without it.

## 1. Install MAVForge

```bash
pip install mavforge            # or: pip install "git+https://github.com/arnavV456/mavforge@v0.2.0"
mavforge fetch-definitions      # downloads the upstream MAVLink XML (common.xml, ...)
```

## 2. Define the message

Save this as `drone_health.xml`. It is one message, `DRONE_HEALTH`, with a few
numbers, an enum and a short text field. `flight_count` comes after
`<extensions/>`, so it can be added without breaking older receivers.

```xml
<?xml version="1.0"?>
<mavlink>
  <include>common.xml</include>
  <version>3</version>
  <dialect>0</dialect>
  <enums>
    <enum name="HEALTH_STATE">
      <description>Overall health classification.</description>
      <entry value="0" name="HEALTH_STATE_OK"><description>All subsystems nominal.</description></entry>
      <entry value="1" name="HEALTH_STATE_DEGRADED"><description>One or more subsystems degraded.</description></entry>
      <entry value="2" name="HEALTH_STATE_CRITICAL"><description>Land as soon as possible.</description></entry>
    </enum>
  </enums>
  <messages>
    <message id="43100" name="DRONE_HEALTH">
      <description>Onboard health summary from the companion computer.</description>
      <field type="uint8_t" name="cpu_load" units="%">Companion CPU load.</field>
      <field type="float" name="battery_health" units="%">Estimated battery state of health.</field>
      <field type="float" name="motor_temp" units="degC">Hottest motor temperature.</field>
      <field type="float" name="vibration" units="m/s/s">Vibration level (RMS acceleration).</field>
      <field type="uint8_t" name="state" enum="HEALTH_STATE">Overall health state.</field>
      <field type="char[16]" name="note">Free-text status note.</field>
      <extensions/>
      <field type="uint16_t" name="flight_count">Number of flights on this airframe.</field>
    </message>
  </messages>
</mavlink>
```

Prefer clicking to typing XML? Design it in the
[browser studio](https://arnavv456.github.io/mavforge/studio/) and use
**Export XML**. Nothing is uploaded; the studio runs in your browser.

## 3. Check it

```bash
mavforge validate drone_health.xml -v
mavforge advise drone_health.xml
```

`validate` checks the message against every upstream dialect. A clash with an
existing message id or name fails, and an id inside a block that upstream has
allocated to another vendor is a warning. 43100 is clear of both. `advise` tells
you when a standard message such as `NAMED_VALUE_FLOAT` would do instead. Here
it has no suggestions: five typed fields and an enum justify a custom message.

`mavforge info drone_health.xml` shows the wire layout: MAVLink sends the
fields largest type first, so the `float`s go before `cpu_load`.

## 4. Generate the kits

```bash
mavforge ardupilot drone_health.xml -o ap_kit
mavforge missionplanner drone_health.xml -o mp_plugin
```

`ap_kit/` has a setup script, Lua message modules and an example script.
`mp_plugin/` has a single C# file for Mission Planner.

## 5. Build ArduPilot with the message and run it

ArduPilot only sends and receives messages compiled into the firmware, even
from Lua, so the dialect goes into the build first:

```bash
./ap_kit/setup_ardupilot.sh ~/ardupilot ~/ardupilot/ArduCopter/scripts
cd ~/ardupilot
./waf configure --board sitl
./waf copter
```

The first argument is your ArduPilot checkout: the script adds
`drone_health.xml` to the MAVLink definitions ArduPilot compiles. The second is
where SITL looks for scripts (`scripts/` in the directory you start it from);
the script copies the Lua example and modules there, including ArduPilot's own
`mavlink_msgs.lua`.

Scripting is off by default. Start the simulator with it enabled:

```bash
cd ~/ardupilot/ArduCopter
echo "SCR_ENABLE 1" > scripting.parm
../Tools/autotest/sim_vehicle.py -v ArduCopter -w --add-param-file=scripting.parm
```

MAVProxy's console shows `drone_health script running`. From now on the vehicle
sends `DRONE_HEALTH` once a second, and MAVProxy forwards it to ground stations
on UDP port 14550.

> `modules/mavlink` is a git submodule, so `git submodule update` undoes the
> setup script's change. Run the script again after updating ArduPilot, or keep
> the dialect in your own fork of the mavlink repository.

## 6. See it in Mission Planner

1. Copy `mp_plugin/MavforgeDroneHealthPlugin.cs` into the `plugins` folder next
   to `MissionPlanner.exe` (for example
   `C:\Program Files (x86)\Mission Planner\plugins`), then restart Mission
   Planner. It compiles `.cs` plugins when it starts, so there is nothing to build.
2. Connect with **UDP**, port **14550**. On WSL2, `sim_vehicle.py` already
   forwards to the Windows host.
3. Look at the message three ways:
    - **MAVLink Inspector** (Ctrl+F, then *MAVLink Inspector*): `DRONE_HEALTH` is
      listed by name with every field. Without the plugin, Mission Planner would
      drop these packets because it does not know their checksum.
    - **Quick tab**: double-click a value and pick `DRONE_HEALTH.cpu_load`,
      `DRONE_HEALTH.motor_temp`, and so on.
    - **Live window**: right-click the Flight Data map and choose
      *MAVForge: drone_health messages*.

## 7. Send real values

The example script sends placeholder values. Open
`~/ardupilot/ArduCopter/scripts/drone_health_example.lua` and change
`make_drone_health()`. For example, to report the battery's remaining charge:

```lua
local function make_drone_health()
    return {
        cpu_load = 0,
        battery_health = battery:capacity_remaining_pct(0) or 0,
        motor_temp = 0.0,
        vibration = 0.0,
        state = 0,
        note = "ok",
        flight_count = 0,
    }
end
```

Restart the simulator (or set `SCR_ENABLE` to 1 and reboot) to reload the script.
On a real vehicle, the same files go in `APM/scripts/` on the SD card, with
the firmware built for your board instead of `sitl`.

## 8. Keep it working: check every change in CI

Commit `drone_health.xml` to your repository and add this workflow. Every pull
request is then checked: a renamed field, a changed type or id, or a reordered
field is flagged on the exact line as a breaking change, before it reaches a
vehicle.

```yaml
# .github/workflows/dialect.yml
on: pull_request
jobs:
  dialect:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: {fetch-depth: 0}
      - uses: arnavV456/mavforge@v0.2.0
        with:
          paths: drone_health.xml
```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| No `drone_health script running` message | `SCR_ENABLE` is 0, or the script is not in `scripts/` of the directory SITL runs in. |
| Script error mentioning `mavlink_msgs` | `scripts/modules/MAVLink/mavlink_msgs.lua` is missing or from a different ArduPilot version. Run the setup script again with the scripts directory. |
| Script error `Unknown MAVLink message ID` | The firmware was built without the dialect. Run the setup script, then rebuild. |
| Mission Planner shows nothing | Check the plugin compiled (Mission Planner logs plugin compile errors), and that you are connected to the same vehicle. |
| ArduPilot's build fails in mavgen | Another dialect uses the same id or name. `mavforge validate` lists clashes with all upstream dialects. |
