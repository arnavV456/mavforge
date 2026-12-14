# 0011. ID blocks are parsed from comments in all.xml

Date: 2026-12-09 · Status: accepted

**Context.** Upstream hands out message and command ID blocks to vendors, but records them
only as XML comments in `all.xml`. A custom message inside another vendor's block clashes
as soon as both are used.

**Decision.** `id_ranges.py` parses those comments. The validator warns about IDs in
another vendor's, a reserved, or the next-allocation block, and `suggest-id` skips them.

**Consequences.** If upstream changes the comment format, `parse_comment` must follow;
`test_validate.py` (`test_parse_range_comment` and the ID block tests) covers it.
