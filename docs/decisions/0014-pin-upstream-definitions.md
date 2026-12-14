# 0014. Upstream definitions can be pinned, and the commit is recorded

Date: 2026-12-15 · Status: accepted

**Context.** Because definitions come from upstream master (0004), `mavforge check` can
pass one day and fail the next with no change in the user's repository.

**Decision.** `fetch-definitions --ref` and `check --definitions-ref` (the Action's
`definitions-ref` input) take a branch, tag or full commit. The commit actually used is
written to `.mavforge-source.json` next to the XML; `check` prints it and SARIF carries
it. Refs are checked against a safe pattern before use. Re-fetching into a folder
MAVForge filled before removes files the new ref does not have; a folder it did not fill
is never cleaned.

**Consequences.** CI that needs repeatable results pins a commit. The default stays
`master`, so new upstream messages are seen unless pinned.
