# 0001. Record architecture decisions

Date: 2026-12-15 · Status: accepted

**Context.** MAVForge is maintained by one person. Reasons that live only in someone's
head are lost, and the next person to touch the code undoes a decision without knowing
why it was made.

**Decision.** Every decision that shapes the code, its outputs, CI or releases gets a
short record in this folder: context, decision, consequences. Records are numbered and
never deleted; a decision that changes gets a new record that says which one it
replaces, and the old one is marked "Replaced by NNNN".

**Consequences.** Before changing something that looks odd, search this folder. When a
change makes a new decision, add a record in the same pull request.
