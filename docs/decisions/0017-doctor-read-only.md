# 0017. `doctor` only reads, and proves the link with a real HEARTBEAT

Date: 2026-12-14 · Status: accepted

**Context.** "No heartbeat" has a dozen causes on a companion computer: UART off, serial
console or getty on the port, ModemManager, permissions, another program, wrong baud
rate, swapped TX/RX, signing.

**Decision.** `doctor` changes nothing; it says what is wrong and gives the fix. It reads
the system through a `Host` object, so tests run against fake Pi 4, Pi 5 and Jetson file
trees. It counts a baud rate as right only when a HEARTBEAT with a valid checksum
arrives, and checks the return direction with MAV_CMD_REQUEST_MESSAGE.

**Consequences.** It is safe to run on a vehicle. Board-specific knowledge lives in
`system_checks` and `candidate_ports`; a new board means a new fake tree in
`test_doctor.py`. `pyserial` became a dependency.
