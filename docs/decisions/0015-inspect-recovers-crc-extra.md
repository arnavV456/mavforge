# 0015. `inspect` recovers the sender's CRC_EXTRA

Date: 2026-12-11 · Status: accepted

**Context.** A receiver drops a frame whose checksum fails and says nothing. The usual
cause for custom messages is that the sender was built from another definition, but a
failed checksum looks the same as line noise.

**Decision.** The last step of the X.25 checksum (feeding CRC_EXTRA) can be inverted.
For a failing frame, `inspect` solves for the seed(s) that make it valid. A solution means
the frame is intact and the definition differs (`CRC_MISMATCH`); no solution means
damage (`CORRUPTED`). It then names an upstream definition with that seed, or searches
the dialect file's git history (up to 200 commits) for the version the sender used.

**Consequences.** One received frame is enough to identify a definition mismatch. The
git search needs the dialect file to be inside a git repository.
