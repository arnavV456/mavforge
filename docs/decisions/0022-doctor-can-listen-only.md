# 0022. `doctor --can` listens through SLCAN and never transmits

Date: 2026-12-15 · Status: accepted (prototype)

**Context.** The first hardware product is a DroneCAN power module, and its users will
need to see what is on the CAN bus when something does not work. `doctor` only reads
(decision 0017). The cheap, common tools for reaching a CAN bus from a computer are USB
adapters that speak SLCAN, and ArduPilot flight controllers can bridge their CAN port to
USB with the same protocol. No adapter has been bought yet.

**Decision.** `doctor --can DEVICE` talks SLCAN and opens the bus with `L`
(listen-only); it sends no frames, so it cannot disturb a vehicle or answer for a missing
allocator. It decodes only what it needs to diagnose: NodeStatus and BatteryInfo, plus
message names for everything else. The decoder follows libcanard (CAN ID fields, tail
byte, multi-frame CRC seeded with the type's signature, bit packing) and is tested
against frames libcanard produced. Without hardware, it is tested end to end against
ArduCopter and AP_Periph in SITL through a bridge from SITL's multicast CAN bus to an
SLCAN pseudo-terminal.

**Consequences.** It cannot ask a node for GetNodeInfo or parameters; that would need
transmitting and a node ID of our own, and is a later decision. ArduPilot's SLCAN bridge
ignores `L` and `Sn`, which is harmless here because it only forwards bus frames. The
feature stays marked as a prototype until it has run with a physical adapter.
