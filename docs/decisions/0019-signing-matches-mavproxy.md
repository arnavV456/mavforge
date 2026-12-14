# 0019. Signing keys and signatures match MAVProxy and pymavlink

Date: 2026-12-14 · Status: accepted

**Context.** A key made by one tool must work with the others, or signing silently
blocks the link.

**Decision.** A passphrase key is SHA-256 of the passphrase, as MAVProxy's
`signing setup` makes it. Signatures are checked byte for byte against pymavlink, and an
opt-in test gives ArduCopter SITL a key with our SETUP_SIGNING frame and verifies
everything it sends.

**Consequences.** MAVProxy uses only the first word of a passphrase; the tutorial says so.
