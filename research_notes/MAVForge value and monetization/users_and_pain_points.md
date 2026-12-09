# Who uses custom MAVLink messages/dialects, and what hurts (as of Dec 2026)

> Research method note (read first): this session's network blocked discuss.px4.io, discuss.ardupilot.org, discuss.bluerobotics.com, mavlink.io, docs.px4.io, ardupilot.org and the Stack Exchange API (DNS/proxy refusals). Forum and docs evidence below therefore comes from **search-engine result titles and snippets**, not full page reads. Forum thread dates were mostly not visible, and many of the threads are clearly old (low topic IDs; see the dating heuristic below). GitHub was reachable: issue pages were read in full via the web, and issue counts come from the GitHub search API, run 2026-12-09. Reddit and Stack Overflow counts could not be retrieved (see Gaps).
>
> Dating heuristic for discuss.px4.io topic IDs (rough, not verified per thread): IDs under about 20000 are roughly 2017–2021, and IDs around 35000–48000 are roughly 2023–2026.

## 1. Which segments create or consume custom MAVLink messages? (with example orgs)

### Takeaway
GitHub shows a clear mix of users. Vendors (gimbal, avionics, comms and FC hardware makers), universities and research labs all ship dialect XML. Integrators and app developers write their own private dialects and get stuck in the SDK, GCS and router layers. The upstream repo currently holds about 13 third-party or organization dialect files. Thousands of XML files on GitHub also look like dialect definitions, which suggests a long tail of private and in-house dialects far larger than the upstream set.

### Cited Findings
- **Dialect files upstream:** The upstream `message_definitions/v1.0` directory lists these dialect XMLs: ASLUAV, AVSSUAS, all, ardupilotmega, common, csAirLink, cubepilot, development, icarous, loweheiser, marsh, minimal, paparazzi, python_array_test, standard, stemstudios, storm32, test, uAvionix. That is about 13 organization/vendor/project dialects beyond the core common, standard, minimal, development and test files. — [mavlink/mavlink message_definitions](https://github.com/mavlink/mavlink/tree/master/message_definitions/v1.0)
- **Who those dialects belong to:**
  - From the dialect names (my identification, not verified on pages this session):
    - ASLUAV: ETH Zurich Autonomous Systems Lab (research)
    - AVSSUAS: AVSS (parachute/safety hardware)
    - csAirLink: Sky-Drones AirLink (cellular/companion)
    - cubepilot: CubePilot (FC hardware)
    - uAvionix: ADS-B/avionics
    - storm32: OlliW STorM32 open gimbal controller
    - loweheiser: generator/EFI maker
  - From the issue thread:
    - icarous: NASA, with an archived repo
    - ualberta: University of Alberta, with no maintainer listed
    - matrixpilot and paparazzi: open autopilot projects
  - Sources: [mavlink#2506](https://github.com/mavlink/mavlink/issues/2506); for STorM32 also [olliw.eu STorM32 MAVLink wiki](https://www.olliw.eu/storm32bgc-v2-wiki/MAVLink_Communication) and [mavlink.io storm32 dialect](https://mavlink.io/en/messages/storm32.html)
- **Gimbal/payload makers:**
  - Gremsy's SDK exposes gimbal status and control over MAVLink. Other components "configure the gimbal to transmit data at the desired rate via MAVLink commands." — [Gremsy SDK docs](https://docs.gremsy.com/gremsysdk), [Gremsy Payload SDK](https://docs.gremsy.com/gremsysdk/payloadsdk)
  - SIYI gimbals (MT11, A8 mini, ZR10, ZT30) can run ArduPilot's AP Camera/Gimbal software over MAVLink. — [ArduPilot AP Camera Gimbal](https://ardupilot.org/copter/docs/common-ap-camera-gimbal.html) (snippet only)
  - ArduPilot has a dev page "Adding Support for a new MAVLink Gimbal". — [ArduPilot dev](https://ardupilot.org/dev/docs/code-overview-adding-support-for-a-new-mavlink-gimbal.html) (snippet only)
- **Drone OEM (Skydio):** Skydio publishes a support document on a "MAVLink control link interoperability profile" that includes a dialect and an example gimbal-with-camera payload. Only the table of contents was visible. — [Skydio support attachment](https://support.skydio.com/hc/article_attachments/28759364986907)
- **Integrators/app developers using private dialects with MAVSDK (2025–2026):**
  - MAVSDK#2691 (Oct 2025): user Ryanf55 wanted custom messages in a private dialect "without committing to upstream". He wanted compile-time XML-driven types "so that other tools in their ecosystem stay aligned". — [MAVSDK#2691](https://github.com/mavlink/MAVSDK/issues/2691)
  - MAVSDK#2783 (Feb 2026): user reedev builds MAVSDK with a non-default dialect, and in MAVSDK#2691 says they use `MAVLink_DIR` plus `MAVLINK_XML_PATH` successfully. — [MAVSDK#2783](https://github.com/mavlink/MAVSDK/issues/2783), [MAVSDK#2691](https://github.com/mavlink/MAVSDK/issues/2691)
- **Third parties extending the ArduPilot dialect:** In Sep 2026, user mr3screen wanted to "extend ArduPilotMega with their own dialect" and was confused by the dialect-number field. — [mavlink#2620](https://github.com/mavlink/mavlink/issues/2620)
- **Students/hobbyists/researchers:** Signals include a custom `SECURE_PAYLOAD` message (msgID 42000) in Python sender/receiver scripts with Italian-language debug output (Jul 2025). — [mavlink#2320](https://github.com/mavlink/mavlink/issues/2320)
- **Security researchers/proposers (2026):**
  - RFC for post-quantum authentication in MAVLink v2 (Jun 2026). — [mavlink#2527](https://github.com/mavlink/mavlink/issues/2527)
  - Question asking whether MAVLink has a PQC roadmap. — [mavlink#2525](https://github.com/mavlink/mavlink/issues/2525)
  - Proposal for a MAV_TUNNEL_PAYLOAD_TYPE value for command-authorization credentials (Aug 2026). — [mavlink#2571](https://github.com/mavlink/mavlink/issues/2571)
  - Source for all three: titles from the GitHub search API listing.
- **Marine (BlueRobotics/ArduSub):**
  - A BlueRobotics forum thread covers Lua and named-float MAVLink messages on ArduSub. — [BlueRobotics forum](https://discuss.bluerobotics.com/t/lua-read-named-float-mavlink-msg-failed/19121) (snippet)
  - ArduSub docs list named-float entries such as CamPan and RollPitch, showing vehicle-specific data riding NAMED_VALUE_FLOAT. — [ArduSub MAVLink Messages](https://ardupilot.org/sub/docs/ArduSub_MAVLink_Messages.html) (snippet)
- **Companion-computer ↔ GCS developers:** An ArduPilot forum thread asks about a "new dialect strictly between companion computer and GCS" routed through an FC that does not know the dialect. The snippet showed no confirmed answer. — [discuss.ardupilot.org/t/86378](https://discuss.ardupilot.org/t/new-dialect-strictly-between-companion-computer-and-gcs/86378)

### Inferences
- The upstream dialect list is a visible "tip" of vendors willing to publish, mostly hardware and component makers: gimbals, ADS-B, parachutes, comms, generators, FCs. Most private OEM, defense and integrator dialects will never appear upstream. A GitHub code search for `.xml` files containing both `<mavlink>` and `<dialect>` returned 2,352 hits (run 2026-12-09; [GitHub code search](https://github.com/search?q=filename%3A.xml+%22%3Cmavlink%3E%22+%22%3Cdialect%3E%22&type=code)). That count includes copies of upstream dialects in forks and vendored trees, so it is an upper bound on file count, not on unique dialects.
- The MAVSDK issue authors (Ryanf55, reedev) look like professional integrators. Their asks are about build systems and type safety (CMake, find_package, enums), not about MAVLink basics. That points to a "professional integrator" segment distinct from the student/hobbyist segment that dominates forum threads.

### Gaps
- I could not name specific defense/UAS integrators that use private dialects. No public evidence was found in reachable sources, which is expected because such dialects are private.
- I found nothing on ModalAI or Auterion custom dialects. One search returned no results for them.
- I could not identify the "marsh" and "stemstudios" dialect owners from pages read this session.

## 2. Recurring pain points

### Takeaway
The dominant pain is the **N-place regeneration/fork problem**: a custom message must be defined once in XML, then regenerated and rebuilt consistently in firmware, GCS (QGC/Mission Planner), SDK (MAVSDK/pymavlink), router and tools. Any mismatch fails silently, as dropped messages or CRC errors. Secondary pains:
- confusing ID/dialect-number allocation
- SDK build-system friction with non-default dialects
- GCS display requiring a custom QGC build
- stale generated code in build trees
- poor maintainer bandwidth for answering

### Cited Findings
**Must rebuild every component or messages are silently dropped**
- PX4 docs warn that with a custom definition "you will fork and maintain PX4, your ground station, and any other SDKs that communicate with it". They recommend extending standard definitions instead. — [PX4 docs: Custom MAVLink Messages](https://docs.px4.io/main/en/mavlink/custom_messages.html) (search snippet)
- QGC thread: a custom message arrives at pymavlink but not in QGC. The reply says QGC must be rebuilt with the custom message "otherwise the MAVLink parser will ignore it." — [discuss.px4.io/t/17199](https://discuss.px4.io/t/cannot-receive-custom-mavlink-message-in-qgroundcontrol/17199) (snippet; older thread, about 2020 by ID)
- Missing CRC data: a user found "no CRC data for the custom message in the QGC build", so it was dropped. The reply points to a pymavlink bug where things don't work "if you have more than one level of include." — [discuss.px4.io/t/13085](https://discuss.px4.io/t/issue-with-custom-message/13085) (snippet; older)
- Message missing from MAVLink Inspector and Analyze, and the handler in Vehicle.cc never hit. — same PX4 forum results via [search](https://discuss.px4.io/t/receiving-custom-mavlink-message/19625) (snippet)
- ArduPilot docs: "MavProxy uses pymavlink to define the MAVLink messages, so you will need to rebuild pymavlink to include your custom message." — [ArduPilot dev: adding a new MAVLink message](https://ardupilot.org/dev/docs/code-overview-adding-a-new-mavlink-message.html) (snippet)

**PX4 and ArduPilot forum thread volume (old and new)**
- PX4 forum titles found:
  - "Cannot Receive Custom Mavlink Message in Qgroundcontrol" — [link](https://discuss.px4.io/t/cannot-receive-custom-mavlink-message-in-qgroundcontrol/17199)
  - "Issue with custom message" — [link](https://discuss.px4.io/t/issue-with-custom-message/13085)
  - "Display DEBUG message payload on a custom FlyView" — [link](https://discuss.px4.io/t/display-debug-message-payload-on-a-custom-flyview/35006)
  - "Receiving custom Mavlink message" — [link](https://discuss.px4.io/t/receiving-custom-mavlink-message/19625)
  - "PX4 Custom MAVLINK Help" — [link](https://discuss.px4.io/t/px4-custom-mavlink-help/16045)
  - "Receiving custom mavlink message in QGC" — [link](https://discuss.px4.io/t/receiving-custom-mavlink-message-in-qgc/2372)
  - "Custom mavlink message from mavros to GCS" — [link](https://discuss.px4.io/t/custom-mavlink-message-from-mavros-to-gcs/4893)
  - "Problem with add custom mavlink messages" — [link](https://discuss.px4.io/t/problem-with-add-custom-mavlink-messages/10525)
  - "MAVLink custom message: where is mavlink dialect" — [link](https://discuss.px4.io/t/mavlink-custom-message-where-is-mavlink-dialect/32004)
- ArduPilot forum titles found:
  - "Send and receive custom message over MAVLink" — [116148](https://discuss.ardupilot.org/t/send-and-receive-custom-message-over-mavlink/116148)
  - "Received custom mavlink message on GCS" — [120241](https://discuss.ardupilot.org/t/received-custom-mavlink-message-on-gcs/120241)
  - "Custom or modified mavlink message not working in ArduCopter" — [7713](https://discuss.ardupilot.org/t/custom-or-modified-mavlink-message-not-working-in-arducopter/7713)
  - "Custom mavlink message" — [57452](https://discuss.ardupilot.org/t/custom-mavlink-message/57452)
  - "New mavlink Message (sensor)" — [95304](https://discuss.ardupilot.org/t/new-mavlink-message-sensor/95304)
  - "Custom data stream from RPi to Pixhawk" — [87556](https://discuss.ardupilot.org/t/custom-data-stream-from-rpi-to-pixhawk/87556)
  - "How to create your own custom messages in MAVLink" — [26818](https://discuss.ardupilot.org/t/how-to-create-your-own-custom-messages-in-mavlink/26818)
  - "Sending data96 on telem 1 port using lua script" — [141320](https://discuss.ardupilot.org/t/sending-data96-on-telem-1-port-using-lua-script/141320)

**CRC_EXTRA mismatch / dialect not loaded on receiver**
- mavlink#2320 (Jul 2025), titled `BAD_DATA {invalid MAVLink CRC in msgID 42000 0xc139 should be 0x8d4d ...}` in a personal implementation. The sender computed CRC_EXTRA 177 and the receiver 0, meaning the receiver didn't have the definition. The issue got no answer and was closed by hamishwillee on 2025-08-25: "Closing as very out of date. Sorry we didn't get to this." — [mavlink#2320](https://github.com/mavlink/mavlink/issues/2320)
- Older related issue: "MAVLINK_MESSAGE_CRCS is incorrect in common/common.h" (Dec 2021, 10 comments). — [mavlink#1765](https://github.com/mavlink/mavlink/issues/1765)

**Message ID collisions and dialect hygiene (upstream, 2026)**
- mavlink#2506 (May 2026) reports two collisions:
  - matrixpilot.xml ID 150 (`FLEXIFUNCTION_SET`) conflicts with `SENSOR_OFFSETS` in ardupilotmega.xml.
  - paparazzi.xml ID 180 (`SCRIPT_ITEM`) conflicts with `CAMERA_FEEDBACK` in ardupilotmega.xml.
  - Both dialects are excluded from all.xml. The ID 180 conflict was still present as of Jul 2026.
  - hamishwillee: "The problems are in dialects that are not managed by this project… I am not chasing this with any great concern."
  - Source: [mavlink#2506](https://github.com/mavlink/mavlink/issues/2506)
- Inconsistent shared enum usage across dialects: "`storm32` and `common` has inconsistent usage for `GIMBAL_DEVICE_CAP_FLAGS`" (Apr 2023, 15 comments). — [mavlink#1969](https://github.com/mavlink/mavlink/issues/1969)
- Bitfield fields whose enums are not marked bitmask: RALLY_FLAGS, TUNE_FORMAT, UAVIONIX_ADSB_OUT_STATUS_NIC_NACP (Nov 2026). — [mavlink#2686](https://github.com/mavlink/mavlink/issues/2686)
- Schema validation friction: "The attribute 'multiplier' is not allowed error" (Jun 2024). — [mavlink#2124](https://github.com/mavlink/mavlink/issues/2124)
- Generation friction: "can't create libraries for dialect all.xml" (Nov 2024). — [mavlink#2182](https://github.com/mavlink/mavlink/issues/2182)
- Generation friction: "MAVLink Generator for Arduino - how to generate a working library?" (Nov 2021). — [mavlink#1743](https://github.com/mavlink/mavlink/issues/1743)

**Dialect number / ID allocation confusion**
- mavlink#2620 (Sep 2026): the devguide said "dialect: This number is unique for your dialect. You should use: TBD".
- hamishwillee: "I don't believe this is used for anything… We don't manage it. Hence the TBD… If we were to manage it I'd probably allocate the next unused dialect number…" He resolved it with "Actually, just omit" (devguide PR #782).
- Source: [mavlink#2620](https://github.com/mavlink/mavlink/issues/2620)

**MAVSDK custom dialect support**
- MAVSDK#2691 (Oct–Dec 2025, 18 comments): MAVSDK unconditionally fetched upstream MAVLink via ExternalProject. The user asked, "If you want to allow using find_package, then why do you unconditionally fetch and build mavlink?"
  - Building without the superbuild "does not 'just work'" due to "undocumented dependencies".
  - On MavlinkDirect: "The lack of enum support is annoying."
  - Maintainer julianoes: because MavlinkDirect is runtime, "there won't be native enums."
  - Maintainer JonasVautherin rejected a hybrid superbuild: "Most definitely not, it is out of the question for me."
  - Closed Dec 2025 via PR #2729.
  - Source: [MAVSDK#2691](https://github.com/mavlink/MAVSDK/issues/2691)
- MAVSDK#2783 (Feb 2026): building with `-DMAVLINK_DIALECT=development` broke because MAVSDK "now depend[s] on ardupilotmega.xml messages for ArduPilot log streaming support." Fixed via `#ifdef` (PR #2822, Mar 2026). This is a cross-dialect dependency trap. — [MAVSDK#2783](https://github.com/mavlink/MAVSDK/issues/2783)
- MavlinkDirect documentation:
  - It "allows… load custom MAVLink message definitions from XML" at runtime without recompiling.
  - Messages are handled as strings and JSON rather than C types.
  - The API "is quite new and is not necessarily stabilized yet".
  - "In MAVSDK v4, MavlinkPassthrough will only be available as a compile-time option."
  - Source: [MAVSDK MavlinkDirect guide](https://mavsdk.mavlink.io/v3/en/cpp/guide/mavlink_direct.html) (snippet)
- Other recent MAVSDK custom-message issues:
  - "MavlinkDirect does not receive some messages via serial" (Apr 2026, 7 comments) — [MAVSDK#2862](https://github.com/mavlink/MAVSDK/issues/2862)
  - "sender/receiver based on MavlinkDirect working too slow" (Oct 2025) — [MAVSDK#2685](https://github.com/mavlink/MAVSDK/issues/2685)
  - "MavlinkPassthrough unable to receive DATA32 messages" (Sep 2025) — [MAVSDK#2653](https://github.com/mavlink/MAVSDK/issues/2653)
  - "MavlinkPassthrough support in language wrappers" (Oct 2023) — [MAVSDK#2161](https://github.com/mavlink/MAVSDK/issues/2161)
  - Titles come from the GitHub search API.

**QGC: generated code and build-system staleness**
- QGC#15326 (Oct 2026, milestone V5.2): generated `MAVLinkEnums.h`/`MAVLinkEnumsQml.{h,cc}` are not regenerated when `QGC_MAVLINK_GIT_TAG` changes in an existing build folder, causing errors such as "use of undeclared identifier 'FAILURE_UNIT_DATALINK_LTE'".
  - Workaround: `cmake -U QGC_MAVLINK_GIT_TAG`, delete the generated files, then rebuild.
  - Custom builds use `CustomOverrides.cmake`. A CMake policy change (CMP0126) could make existing `CACHE … FORCE` overrides "silently ignored".
  - Source: [QGC#15326](https://github.com/mavlink/qgroundcontrol/issues/15326)
- Showing custom data in QGC FlyView usually means a custom QGC build or plugin. One PX4 user built a FlyView plugin around DEBUG messages. — [discuss.px4.io/t/35006](https://discuss.px4.io/t/display-debug-message-payload-on-a-custom-flyview/35006) (snippet)

**Signing (2026)**
- "MAVLink signing: GCS fails to connect when SITL is already running" (May 2026). — [QGC#14375](https://github.com/mavlink/qgroundcontrol/issues/14375)
- "fix(signing): SETUP_SIGNING rejection causes communication loss" (Mar 2026). — [QGC#14250](https://github.com/mavlink/qgroundcontrol/issues/14250)
- Both titles come from the GitHub search API.

**mavlink-router**
- No issue was found that is explicitly about dropping unknown or custom message IDs. The "unknown" issues concern *unknown endpoints* (for example #496, Aug 2026: "messages to unknown endpoints"). — [mavlink-router issues](https://github.com/mavlink-router/mavlink-router/issues?q=is%3Aissue+unknown+message)
- GitHub search counts: 29 issues match "unknown message" and 7 match "dialect" in mavlink-router.

**ArduPilot Lua route pains**
- Users hit `mavlink.` vs `mavlink:` call-syntax errors and nil-global errors when using the scripting MAVLink bindings. — [discuss.ardupilot.org/t/104723](https://discuss.ardupilot.org/t/lua-script-to-look-for-a-mavlink-message/104723) (snippet)
- To send a custom message from Lua, "the message definition must be added in a Lua file and encoded with `mavlink_msgs.encode`", and there is "only one function… mavlink:send_chan". — [discuss.ardupilot.org/t/141320](https://discuss.ardupilot.org/t/sending-data96-on-telem-1-port-using-lua-script/141320) (snippet; high topic ID suggests 2025–2026)
- Thread title: "Written documentation or tutorial on receiving MAVLink with Lua?" — [link](https://discuss.ardupilot.org/t/written-documentation-or-tutorial-on-receiving-mavlink-with-lua/77784)

### Inferences
- The validator, diff/compatibility checker and "generate for every target from one XML" features map directly onto the most-cited failures: silent drop or CRC mismatch from inconsistent definitions, ID collisions (even upstream), cross-dialect include dependencies (MAVSDK#2783) and stale generated code (QGC#15326).
- A "packet decoder that explains *why* a frame failed" would also directly address mavlink#2320-style issues (wrong CRC_EXTRA, missing dialect). For example: "msgid 42000 unknown in loaded dialect; CRC_EXTRA expected 177".
- Upstream maintainers have limited bandwidth for custom-dialect users: closed-as-stale answers, "not chasing this with any great concern", and the "TBD" dialect number. A third-party tool would fill a support gap rather than compete with an official one.
- mavlink-router dropping unknown messages could not be confirmed as a common complaint. Treat it as an unverified hypothesis.

### Gaps
- MAVLink 2 signing setup pain for custom systems is only weakly evidenced (two QGC issues).
- I could not verify mavlink-router behavior with unknown message IDs.
- Forum thread dates and reply counts could not be read because the forums were blocked.

## 3. How often do these questions appear? (sizing signals)

### Takeaway
On GitHub alone, custom-MAVLink questions run at roughly **50–70 issues per year** across PX4, MAVSDK and QGC. Issues mentioning "mavlink custom dialect" across all of GitHub roughly doubled in 2026 (48, against 13–23 a year in 2020–2025). Forum volume is very likely larger but could not be counted this session.

### Cited Findings
GitHub search API totals (run 2026-12-09; all-time, issues only; keyword match, so counts include some false positives):

| Repo | Query | Issues |
|---|---|---|
| PX4-Autopilot | "custom mavlink" | 279 |
| ArduPilot | "custom mavlink" | 118 |
| qgroundcontrol | "custom message" | 167 |
| qgroundcontrol | "dialect" | 54 |
| MAVSDK | "custom message" | 60 |
| MAVSDK | "MavlinkPassthrough" | 43 |
| MAVSDK | "MavlinkDirect" | 20 |
| mavlink/mavlink | "dialect" | 71 |
| mavlink/mavlink | "custom message" | 49 |
| mavlink/mavlink | "message id" | 156 |
| mavlink/mavlink | "crc" | 61 |
| mavlink/mavlink | "signing" | 18 |
| mavlink/mavlink | "dialect" (PRs, not issues) | 206 |

Source for the table: [GitHub search](https://github.com/search?q=repo%3Amavlink%2Fmavlink+is%3Aissue+dialect&type=issues)

Per-year issue counts from the same API, run 2026-12-09:

| Year | PX4 "mavlink custom" | MAVSDK "custom message" | QGC "custom message" | all mavlink/mavlink issues | GitHub-wide "mavlink custom dialect" |
|---|---|---|---|---|---|
| 2020 | 22 | 7 | 9 | 60 | 15 |
| 2021 | 30 | 3 | 9 | 59 | 20 |
| 2022 | 14 | 7 | 10 | 27 | 18 |
| 2023 | 27 | 13 | 10 | 34 | 18 |
| 2024 | 12 | 5 | 21 | 32 | 13 |
| 2025 | 23 | 9 | 23 | 29 | 23 |
| 2026 (to Dec 9) | 23 | 4 | 17 | 31 | 48 |

Other signals:
- GitHub repositories matching "mavlink dialect": 26 (API, 2026-12-09).
- `.xml` files on GitHub containing `<mavlink>` and `<dialect>`: 2,352. This includes forks and vendored copies.
- The search engine returned at least 9 distinct PX4 forum threads and at least 10 ArduPilot forum threads on custom MAVLink messages, spanning very old (topic IDs 2372, 7713) to recent (141320). See section 2 for links.

### Inferences
- The QGC "custom message" issue rate doubled from about 10 a year (2020–2023) to about 20 a year (2024–2026). This is consistent with more people needing GCS-side display of custom data. The keyword match is noisy, though: many 2026 hits are general QGC issues, not custom-dialect issues.
- The upstream mavlink/mavlink repo gets only about 30 issues a year in total. Most custom-dialect users never reach upstream and instead ask on forums or downstream repos.
- A rough order-of-magnitude estimate: **low hundreds of public questions per year** across GitHub and forums, implying a few thousand active developers touching custom MAVLink each year. This is an inference, not measured.

### Gaps
- Forum counts for discuss.px4.io, discuss.ardupilot.org and BlueRobotics could not be retrieved because the hosts were blocked.
- Stack Overflow "mavlink" tag size could not be retrieved because the Stack Exchange API was blocked.
- Reddit (r/diydrones, r/ardupilot, r/px4): no Reddit threads appeared in search results.
- pymavlink and npm download stats were blocked (pypistats.org, api.npmjs.org).

## 4. Workarounds used today

### Takeaway
People avoid true custom dialects whenever they can:
- generic carrier messages: NAMED_VALUE_FLOAT, DEBUG/DEBUG_VECT, DATA32/DATA96, STATUSTEXT, tunnel
- ArduPilot Lua scripting with hand-written encoders
- MAVSDK runtime XML (MavlinkDirect)
- custom QGC builds or plugins
- forking firmware, GCS and SDK and pinning MAVLink versions

### Cited Findings
- STATUSTEXT is recommended over custom messages for simple alerts, and DEBUG messages are used to drive a custom QGC FlyView. — [discuss.px4.io/t/28016](https://discuss.px4.io/t/mavlink-qgroundcontrol-text-warning/28016), [discuss.px4.io/t/35006](https://discuss.px4.io/t/display-debug-message-payload-on-a-custom-flyview/35006) (snippets)
- Lua `gcs:send_named_float` is the ArduPilot route to the GCS. Mission Planner shows NAMED_VALUE_FLOAT in Quick/status view but does not handle NAMED_VALUE_INT. Users report values stuck at 0 and receive-side Lua not working, with no resolution shown. — [discuss.ardupilot.org/t/107720](https://discuss.ardupilot.org/t/lua-and-mavilnk-with-orange-cube/107720), [discuss.ardupilot.org/t/129176](https://discuss.ardupilot.org/t/lua-read-named-float-mavlink-msg-failed/129176), [BlueRobotics forum](https://discuss.bluerobotics.com/t/lua-read-named-float-mavlink-msg-failed/19121) (snippets)
- Thread title: "'free' items for custom use?" in Mission Planner. — [discuss.ardupilot.org/t/107988](https://discuss.ardupilot.org/t/free-items-for-custom-use/107988)
- Thread title: "How to create a custom telemetry item to display in HUD" (MAVProxy). — [discuss.ardupilot.org/t/108476](https://discuss.ardupilot.org/t/how-to-create-a-custom-telemetry-item-to-display-in-hub/108476)
- ArduPilot Lua bindings `mavlink:register_rx_msgid`, `mavlink:receive_chan` and `mavlink:send_chan`, plus `mavlink_msgs.encode` with a Lua-side message definition. — [discuss.ardupilot.org/t/141320](https://discuss.ardupilot.org/t/sending-data96-on-telem-1-port-using-lua-script/141320) (snippet)
- MAVSDK MavlinkDirect: runtime `load_custom_xml`, JSON-typed fields and no native enums. — [MAVSDK docs](https://mavsdk.mavlink.io/v3/en/cpp/guide/mavlink_direct.html), [MAVSDK#2691](https://github.com/mavlink/MAVSDK/issues/2691)
- Including ardupilotmega.xml in a custom dialect to satisfy MAVSDK dependencies. — [MAVSDK#2783](https://github.com/mavlink/MAVSDK/issues/2783)
- `MAVLink_DIR`/`MAVLINK_XML_PATH` with `-DSUPERBUILD=OFF` for MAVSDK. — [MAVSDK#2691](https://github.com/mavlink/MAVSDK/issues/2691)
- QGC custom builds via `custom-example/` and `CustomOverrides.cmake`. — [QGC#15326](https://github.com/mavlink/qgroundcontrol/issues/15326)

### Inferences
- MAVForge's "typed client generator" competes with MavlinkDirect's untyped JSON approach, so the "lack of enum support" quote is a direct value-prop hook.
- The NAMED_VALUE_FLOAT/DEBUG hacks show that many users would accept a GCS widget generator that renders custom fields without a full QGC fork.

### Gaps
- I found no quantitative data on how many users prefer the hack route over true custom dialects.

## 5. Trend: toward or away from custom MAVLink? Who still needs it in 2026–2030?

### Takeaway
PX4 is moving onboard and companion high-rate data to uXRCE-DDS and Zenoh (ROS 2), but MAVLink remains the ground-station/telemetry and payload-interop link. Custom-dialect demand is not falling on GitHub: the GitHub-wide count rose in 2026. Users who will still need MAVLink through 2030 are GCS-facing systems, payload/gimbal/camera vendors, ArduPilot users, and anyone on low-bandwidth radio links.

### Cited Findings
- PX4 ships both uXRCE-DDS (the default) and Zenoh, with only one running at a time.
- The v1.17 release notes say Zenoh matured toward rmw_zenoh compatibility.
- Zenoh lacks multi-instance support and ROS 2 time sync.
- The uXRCE-DDS bridge "isn't going away".
- Sources: [PX4 uXRCE-DDS docs](https://docs.px4.io/main/en/middleware/uxrce_dds), [PX4 v1.17 release notes](https://docs.px4.io/main/en/releases/1.17), [discuss.px4.io/t/48743](https://discuss.px4.io/t/px4-uxrce-zenoh-bridge-ros2dds/48743/2) (snippets)
- MAVLink remains the GCS telemetry channel, and uXRCE-DDS is the recommended high-rate path. — [third-party wiki, lower reliability](https://hivebook.wiki/wiki/px4-ros-2-uxrce-dds-bridge-for-px4-and-ros-2)
- PX4 v1.18 docs still carry "Adding Standard MAVLink Definitions" and "Custom MAVLink Messages" pages. — [PX4 v1.18 adding messages](https://docs.px4.io/v1.18/en/mavlink/adding_messages), [PX4 v1.18 custom messages](https://docs.px4.io/v1.18/en/mavlink/custom_messages)
- PX4 ROS 2 external flight modes are surfaced to QGC via MAVLink `AVAILABLE_MODES`. QGC#14886 (Aug 2026): an "externally-registered (PX4 ROS 2) flight mode not shown in flight-mode selector". So ROS 2 apps still depend on MAVLink for GCS integration. — [QGC#14886](https://github.com/mavlink/qgroundcontrol/issues/14886)
- New 2026 MAVLink proposals (PQC authentication, tunnel payload type for command authorization) show active protocol evolution. — [mavlink#2527](https://github.com/mavlink/mavlink/issues/2527), [mavlink#2571](https://github.com/mavlink/mavlink/issues/2571)

### Inferences
- DDS and Zenoh reduce the need for custom MAVLink on the *FMU↔companion* hop for PX4 users. They do not address *vehicle↔GCS over radio* or *third-party payload↔autopilot* interop, where MAVLink remains standard. MAVForge should therefore position itself around GCS-facing and payload-facing messages, and ideally bridge uORB/ROS 2 message definitions to MAVLink.
- ArduPilot also has DDS, but its heavy Lua plus MAVLink scripting usage keeps MAVLink central for that community. This is not verified with ArduPilot DDS docs this session.

### Gaps
- I found no official PX4 or Dronecode roadmap statement on MAVLink deprecation, and no figures on what share of PX4 users run DDS or Zenoh.
- I could not access ArduPilot DDS docs.

## 6. Statements from MAVLink maintainers on custom dialects, a registry, or ID allocation

### Takeaway
Maintainers (Hamish Willee, Peter Barker, Julian Oes, Jonas Vautherin) have explicitly declined to manage dialect numbers. They treat non-project dialects as out of scope, and they push custom-message users toward standard messages or MAVSDK runtime XML. No public dialect or ID registry exists beyond the upstream repo itself.

### Cited Findings
- hamishwillee (2026-09-24), on dialect numbers: "We don't manage it. Hence the TBD." … "If we were to manage it I'd probably allocate the next unused dialect number" … "Actually, just omit." — [mavlink#2620](https://github.com/mavlink/mavlink/issues/2620)
- hamishwillee (2026-06/07), on unmaintained dialects:
  - "as a first step we need a contact for them to add to the top of the file"
  - "The problems are in dialects that are not managed by this project"
  - "I am not chasing this with any great concern"
  - Source: [mavlink#2506](https://github.com/mavlink/mavlink/issues/2506)
- peterbarker (2026-06), on the same thread: "paparazzi is alive and well" … "I have no contact there." — [mavlink#2506](https://github.com/mavlink/mavlink/issues/2506)
- hamishwillee (2025-08-25), closing a custom-message CRC issue: "Closing as very out of date. Sorry we didn't get to this." — [mavlink#2320](https://github.com/mavlink/mavlink/issues/2320)
- julianoes (2025-10), on MavlinkDirect: there "won't be native enums" because it is runtime. Integrating libmav XML enum parsing is "a matter of" work. — [MAVSDK#2691](https://github.com/mavlink/MAVSDK/issues/2691)
- JonasVautherin (2025-11): "Most definitely not, it is out of the question for me" (hybrid superbuild). He pointed users to `-DSUPERBUILD=OFF`. — [MAVSDK#2691](https://github.com/mavlink/MAVSDK/issues/2691)
- PX4 docs' official stance: use or extend standard definitions "if at all possible", because custom definitions require forking and maintaining PX4, GCS and SDKs. — [PX4 docs](https://docs.px4.io/main/en/mavlink/custom_messages.html) (snippet)

### Inferences
- A community "dialect and ID registry" (claim ranges, detect collisions against upstream and other public dialects) is an unfilled gap that maintainers have said they won't run. MAVForge could host one, ideally with maintainer blessing.
- Maintainer tone (bandwidth-limited, at times friction with users in MAVSDK#2691) suggests MAVForge should be careful to complement rather than criticize upstream tooling (mavgen, libmav, MavlinkDirect).

### Gaps
- I could not read the mavlink.io guide text on reserved message-ID ranges (for example, ranges for ArduPilot and other dialects) because mavlink.io was blocked. Exact range policy needs verification.
- I found no Dronecode or PX4 Developer Summit talk on custom dialect workflow in reachable sources.
