# 0016. `inspect` understands how ground stations log

Date: 2026-12-14 · Status: accepted

**Context.** On a real 30-minute flight log, `inspect` reported 1,390 damaged RADIO_STATUS
frames and 86% sequence loss. Both were wrong. QGroundControl logs a re-serialised copy of
each frame that drops trailing zero bytes but keeps the original checksum, and a ground
station's own messages skip and interleave sequence numbers for reasons unrelated to the
link.

**Decision.** Before calling a frame damaged, put the trimmed zeros back and check again
(`TRIMMED_AFTER_CRC`; the frame decodes). Leave senders whose HEARTBEAT says
`MAV_TYPE_GCS` out of the loss count. Report senders whose counter keeps stepping
backwards as `SEQUENCE_INTERLEAVED` (several counters, or two devices on one ID), not as
loss.

**Consequences.** Diagnosis rules are checked against real logs from real ground stations,
not only synthetic frames.
