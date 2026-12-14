# 0021. pymavlink is held to a tested range

Date: 2026-12-15 · Status: accepted

**Context.** Code generation runs pymavlink's mavgen, which checks dialects against its own
XML schema. The floor was pymavlink 2.4.40, but upstream `common.xml` now uses the
`maxValue` field attribute, which every release before 2.4.50 rejects. With an older
pymavlink already installed, pip kept it and generation failed. Nothing tested the floor.

**Decision.** Require `pymavlink>=2.4.50,<2.5`. CI runs the full suite on Python 3.10 with
the oldest allowed pymavlink, lxml and pyserial (`lowest-deps`). CI also runs weekly, so
upstream changes surface without a push. Every run except a pull request adds a job on pymavlink's
`master` branch ignoring the cap.

**Consequences.** When upstream XML adopts something new, the weekly run fails first;
raise the floor to the release that supports it. The cap moves only after the
`pymavlink-master` job passes on the new version.
