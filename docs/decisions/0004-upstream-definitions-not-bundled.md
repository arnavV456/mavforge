# 0004. Upstream definitions are fetched, not bundled

Date: 2026-12-09 · Status: accepted

**Context.** Validation needs the upstream `message_definitions/v1.0` XML (to find ID
and name clashes, allocated ID blocks, includes). Upstream changes every week; a copy
inside the package would go stale between releases.

**Decision.** The Python package does not contain the XML. `mavforge fetch-definitions`
downloads it from mavlink/mavlink (GitHub archive, with `git clone` as a fallback that
honours git's proxy and CA settings), or `MAVFORGE_DEFINITIONS` points at any copy, such
as the one inside an autopilot tree. The browser studio is the exception: its build
bundles the XML that was current when the site was built.

**Consequences.** Without definitions, `validate` still runs but reports
`DEFINITIONS_MISSING` and skips the upstream checks. Results can change when upstream
changes; 0014 adds pinning for that.
