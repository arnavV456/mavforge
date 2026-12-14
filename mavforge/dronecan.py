"""DroneCAN through an SLCAN adapter, for ``mavforge doctor --can`` (prototype).

Listens to a CAN bus through an SLCAN device: a USB-CAN adapter (CANable, Zubax Babel)
or an ArduPilot flight controller with SLCAN passthrough. It opens the bus in
listen-only mode and sends nothing onto it. It reassembles DroneCAN transfers, decodes
NodeStatus and BatteryInfo, and turns what it hears into doctor checks: which nodes are
there and how healthy they are, nodes that restart, nodes waiting for a node ID that
nobody gives them, damaged transfers, and battery readings.

The wire rules (CAN ID fields, tail byte, multi-frame CRC, bit packing) follow libcanard
as ArduPilot and AP_Periph use it.
"""

from __future__ import annotations

import struct
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Callable

from .doctor import FAIL, INFO, OK, WARN, Check

# SLCAN "Sn" bitrate commands.
SLCAN_BITRATES = {10_000: "S0", 20_000: "S1", 50_000: "S2", 100_000: "S3", 125_000: "S4",
                  250_000: "S5", 500_000: "S6", 800_000: "S7", 1_000_000: "S8"}
DEFAULT_BITRATES = [1_000_000, 500_000, 250_000, 125_000]

# Default data type IDs of DroneCAN messages and services (from the DSDL in
# github.com/DroneCAN/DSDL, MIT licence), without the namespace.
MESSAGES = {
    1: "dynamic_node_id.Allocation", 4: "GlobalTimeSync", 5: "Panic", 341: "NodeStatus", 342: "Stats",
    343: "CanStats", 344: "GlobalTime", 380: "enumeration.Indication", 390: "dynamic_node_id.server.Discovery",
    1000: "ahrs.Solution", 1001: "ahrs.MagneticFieldStrength", 1002: "ahrs.MagneticFieldStrength2",
    1003: "ahrs.RawIMU", 1010: "actuator.ArrayCommand", 1011: "actuator.Status", 1020: "air_data.TrueAirspeed",
    1021: "air_data.IndicatedAirspeed", 1025: "air_data.AngleOfAttack", 1026: "air_data.Sideslip",
    1027: "air_data.RawAirData", 1028: "air_data.StaticPressure", 1029: "air_data.StaticTemperature",
    1030: "esc.RawCommand", 1031: "esc.RPMCommand", 1032: "hygrometer.Hygrometer", 1034: "esc.Status",
    1036: "esc.StatusExtended", 1040: "camera_gimbal.AngularCommand", 1041: "camera_gimbal.GEOPOICommand",
    1043: "magnetometer.MagneticFieldStrengthHiRes", 1044: "camera_gimbal.Status", 1045: "rpm.RPM",
    1050: "range_sensor.Measurement", 1060: "gnss.Fix", 1061: "gnss.Auxiliary", 1062: "gnss.RTCMStream",
    1063: "gnss.Fix2", 1070: "hardpoint.Command", 1071: "hardpoint.Status", 1080: "indication.BeepCommand",
    1081: "indication.LightsCommand", 1090: "power.PrimaryPowerSupplyStatus", 1091: "power.CircuitStatus",
    1092: "power.BatteryInfo", 1100: "safety.ArmingStatus", 1110: "device.Temperature",
    1120: "ice.reciprocating.Status", 1129: "ice.FuelTankStatus", 1140: "rc.RCInput",
    2000: "navigation.GlobalNavigationSolution", 2010: "tunnel.Broadcast", 2011: "tunnel.SerialConfig",
    3001: "tunnel.Targetted", 16370: "debug.KeyValue", 16371: "FlexDebug", 16383: "debug.LogMessage",
    20000: "ardupilot.SafetyState", 20001: "ardupilot.Button", 20002: "ardupilot.gnss.Heading",
    20003: "ardupilot.gnss.Status", 20004: "ardupilot.BatteryInfoAux", 20005: "ardupilot.gnss.MovingBaselineData",
    20006: "ardupilot.gnss.RelPosHeading", 20007: "ardupilot.NotifyState", 20010: "ardupilot.BatteryContinuous",
    20011: "ardupilot.BatteryPeriodic", 20012: "ardupilot.BatteryCells", 20030: "remoteid.BasicID",
    20031: "remoteid.Location", 20032: "remoteid.SelfID", 20033: "remoteid.System", 20034: "remoteid.OperatorID",
    20035: "remoteid.ArmStatus", 20500: "ardupilot.BatteryTag", 20790: "ardupilot.TrafficReport",
    21910: "ardupilot.Proximity",
}
SERVICES = {
    1: "GetNodeInfo", 2: "GetDataTypeInfo", 4: "GetTransportStats", 5: "RestartNode", 6: "AccessCommandShell",
    10: "param.ExecuteOpcode", 11: "param.GetSet", 15: "enumeration.Begin", 30: "dynamic_node_id.server.AppendEntries",
    31: "dynamic_node_id.server.RequestVote", 40: "file.BeginFirmwareUpdate", 45: "file.GetInfo",
    46: "file.GetDirectoryEntryInfo", 47: "file.Delete", 48: "file.Read", 49: "file.Write", 63: "tunnel.Call",
    64: "remoteid.SecureCommand",
}
# Data type signatures, needed to check the CRC of multi-frame transfers.
SIGNATURES = {1092: 0x249C26548A711966, 341: 0x0F0868D0C1A7C6F1, 1: 0x0B2A812620A11D40}

HEALTH = {0: "OK", 1: "warning", 2: "error", 3: "critical"}
MODES = {0: "operational", 1: "initialising", 2: "maintenance", 3: "updating firmware", 7: "offline"}
BATTERY_FLAGS = {1: "in use", 2: "charging", 4: "charged", 8: "too hot", 16: "too cold", 32: "overloaded",
                 64: "bad battery", 128: "needs service", 256: "BMS error"}
BAD_BATTERY_FLAGS = 8 | 16 | 32 | 64 | 128 | 256


# --------------------------------------------------------------------------
# SLCAN text

def parse_slcan(line: bytes) -> tuple[int, bool, bytes] | None:
    """One SLCAN line (without the CR) to (CAN ID, extended, data); None for anything else."""
    try:
        kind = line[:1]
        if kind == b"T":
            can_id, dlc = int(line[1:9], 16), int(line[9:10], 16)
            data = bytes.fromhex(line[10:10 + 2 * dlc].decode("ascii"))
            ext = True
        elif kind == b"t":
            can_id, dlc = int(line[1:4], 16), int(line[4:5], 16)
            data = bytes.fromhex(line[5:5 + 2 * dlc].decode("ascii"))
            ext = False
        else:
            return None
    except (ValueError, UnicodeDecodeError):
        return None
    if dlc > 8 or len(data) != dlc or (ext and can_id >= 1 << 29):
        return None
    return can_id, ext, data


def slcan_line(can_id: int, data: bytes, extended: bool = True) -> bytes:
    """The SLCAN text for one frame (used by tests and the SITL bridge)."""
    head = f"T{can_id:08X}" if extended else f"t{can_id:03X}"
    return (head + str(len(data)) + data.hex().upper() + "\r").encode()


# --------------------------------------------------------------------------
# DroneCAN transfers

def crc16(data: bytes, crc: int = 0xFFFF) -> int:
    """CRC-16-CCITT as libcanard computes it."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def transfer_crc(signature: int, payload: bytes) -> int:
    return crc16(payload, crc16(signature.to_bytes(8, "little")))


@dataclass
class Transfer:
    type_id: int
    source: int  # 0 = anonymous
    service: bool
    payload: bytes
    priority: int
    transfer_id: int
    dest: int | None = None
    request: bool | None = None
    crc_ok: bool | None = None  # True: CRC checked; None: single frame, or a type whose signature we do not know
    t: float = 0.0

    @property
    def name(self) -> str:
        table = SERVICES if self.service else MESSAGES
        return table.get(self.type_id, f"{'service' if self.service else 'message'} {self.type_id}")


def split_id(can_id: int) -> dict:
    """The fields of a 29-bit DroneCAN CAN ID."""
    source = can_id & 0x7F
    service = bool(can_id >> 7 & 1)
    out = {"priority": can_id >> 24 & 0x1F, "source": source, "service": service}
    if service:
        out.update(type_id=can_id >> 16 & 0xFF, request=bool(can_id >> 15 & 1), dest=can_id >> 8 & 0x7F)
    elif source == 0:
        out.update(type_id=can_id >> 8 & 0x3)  # anonymous: 2 bits of type ID, the rest is a discriminator
    else:
        out.update(type_id=can_id >> 8 & 0xFFFF)
    return out


class Assembler:
    """Joins DroneCAN frames into transfers, with libcanard's toggle and CRC rules."""

    def __init__(self) -> None:
        self.state: dict[tuple, dict] = {}
        self.bad_frames = 0      # frames that cannot be DroneCAN (no tail byte, broken sequence)
        self.crc_errors: Counter = Counter()

    def feed(self, can_id: int, data: bytes, t: float = 0.0) -> Transfer | None:
        if not data:
            self.bad_frames += 1
            return None
        f = split_id(can_id)
        tail = data[-1]
        sot, eot, toggle, tid = bool(tail & 0x80), bool(tail & 0x40), bool(tail & 0x20), tail & 0x1F
        key = (f["type_id"], f["service"], f["source"], f.get("dest"), f.get("request"))
        if sot and eot:
            if toggle:
                self.bad_frames += 1
                return None
            self.state.pop(key, None)
            return Transfer(f["type_id"], f["source"], f["service"], data[:-1], f["priority"], tid,
                            f.get("dest"), f.get("request"), None, t)
        if f["source"] == 0 and not f["service"]:
            self.bad_frames += 1  # anonymous transfers are single-frame only
            return None
        if sot:
            if toggle or len(data) < 4:
                self.bad_frames += 1
                return None
            self.state[key] = {"tid": tid, "toggle": True, "crc": data[0] | data[1] << 8, "buf": bytearray(data[2:-1])}
            return None
        st = self.state.get(key)
        if st is None or st["tid"] != tid or st["toggle"] != toggle:
            self.bad_frames += 1
            self.state.pop(key, None)
            return None
        st["buf"] += data[:-1]
        st["toggle"] = not toggle
        if not eot:
            return None
        self.state.pop(key)
        payload = bytes(st["buf"])
        sig = None if f["service"] else SIGNATURES.get(f["type_id"])
        crc_ok = None if sig is None else transfer_crc(sig, payload) == st["crc"]
        if crc_ok is False:  # libcanard drops these too
            self.crc_errors[f["type_id"]] += 1
            return None
        return Transfer(f["type_id"], f["source"], f["service"], payload, f["priority"], tid,
                        f.get("dest"), f.get("request"), crc_ok, t)


def bits(payload: bytes, offset: int, length: int) -> int:
    """An unsigned field as libcanard's canardDecodeScalar reads it (missing bits are zero)."""
    out = bytearray((length + 7) // 8)
    for i in range(length):
        src = offset + i
        if src // 8 < len(payload) and payload[src // 8] >> (7 - src % 8) & 1:
            out[i // 8] |= 0x80 >> (i % 8)
    if length % 8:
        out[-1] >>= 8 - length % 8
    return int.from_bytes(out, "little")


def _f16(payload: bytes, offset: int) -> float:
    return struct.unpack("<e", bits(payload, offset, 16).to_bytes(2, "little"))[0]


def node_status(payload: bytes) -> dict:
    return {"uptime_s": bits(payload, 0, 32), "health": bits(payload, 32, 2), "mode": bits(payload, 34, 3),
            "sub_mode": bits(payload, 37, 3), "vendor_status": bits(payload, 40, 16)}


def battery_info(payload: bytes) -> dict:
    """uavcan.equipment.power.BatteryInfo, with the tail-array optimisation of a top-level message."""
    names = ["temperature_k", "voltage", "current", "average_power_10sec", "remaining_capacity_wh",
             "full_charge_capacity_wh", "hours_to_full_charge"]
    out = {n: _f16(payload, 16 * i) for i, n in enumerate(names)}
    out.update(status_flags=bits(payload, 112, 11), state_of_health_pct=bits(payload, 123, 7),
               state_of_charge_pct=bits(payload, 130, 7), state_of_charge_pct_stdev=bits(payload, 137, 7),
               battery_id=bits(payload, 144, 8), model_instance_id=bits(payload, 152, 32))
    name = payload[23:23 + 31]
    out["model_name"] = name.decode("ascii", "replace")
    return out


# --------------------------------------------------------------------------
# What the bus says

@dataclass
class Node:
    id: int
    status: dict | None = None
    statuses: int = 0
    restarts: int = 0
    backsteps: int = 0      # uptime went backwards (a restart, or two nodes with this ID)
    max_uptime: int = 0
    last_uptime: int | None = None
    types: Counter = field(default_factory=Counter)
    first_t: float | None = None
    last_t: float | None = None


class BusMonitor:
    def __init__(self) -> None:
        self.asm = Assembler()
        self.frames = 0
        self.standard_frames = 0
        self.transfers = 0
        self.nodes: dict[int, Node] = {}
        self.anonymous_requests = 0
        self.allocations_sent = 0     # Allocation messages from a node with an ID: an allocator answering
        self.batteries: dict[tuple[int, int], dict] = {}
        self.first_t: float | None = None
        self.last_t: float | None = None

    def feed(self, can_id: int, extended: bool, data: bytes, t: float) -> Transfer | None:
        self.frames += 1
        self.first_t = t if self.first_t is None else self.first_t
        self.last_t = t
        if not extended:
            self.standard_frames += 1
            return None
        tr = self.asm.feed(can_id, data, t)
        if tr is None:
            return None
        self.transfers += 1
        if tr.source == 0:
            if not tr.service and tr.type_id == 1:
                self.anonymous_requests += 1
            return tr
        node = self.nodes.setdefault(tr.source, Node(tr.source))
        node.first_t = t if node.first_t is None else node.first_t
        node.last_t = t
        node.types[("srv " if tr.service else "") + tr.name] += 1
        if tr.service:
            return tr
        if tr.type_id == 341 and len(tr.payload) >= 7:
            st = node_status(tr.payload)
            if node.last_uptime is not None and st["uptime_s"] + 1 < node.last_uptime:
                node.backsteps += 1
                if st["uptime_s"] < 30:
                    node.restarts += 1
            node.last_uptime = st["uptime_s"]
            node.max_uptime = max(node.max_uptime, st["uptime_s"])
            node.status = st
            node.statuses += 1
        elif tr.type_id == 1:
            self.allocations_sent += 1
        elif tr.type_id == 1092 and len(tr.payload) >= 23:
            b = battery_info(tr.payload)
            self.batteries[(tr.source, b["battery_id"])] = b
        return tr

    def summary(self) -> dict:
        return {
            "frames": self.frames, "standard_frames": self.standard_frames, "transfers": self.transfers,
            "bad_frames": self.asm.bad_frames, "crc_errors": {MESSAGES.get(k, str(k)): v for k, v in self.asm.crc_errors.items()},
            "anonymous_allocation_requests": self.anonymous_requests, "allocations_sent": self.allocations_sent,
            "nodes": [{"id": n.id, "status": n.status, "restarts": n.restarts, "backsteps": n.backsteps,
                       "sends": dict(n.types)} for n in sorted(self.nodes.values(), key=lambda n: n.id)],
            "batteries": [{"node": k[0], **v} for k, v in sorted(self.batteries.items())],
        }

    def _rate(self, node: Node, count: int) -> str:
        span = (self.last_t or 0) - (self.first_t or 0)
        return f"{count / span:.1f} Hz" if span > 0.5 else f"{count}x"

    def checks(self, where: str, bitrate: int | None) -> list[Check]:
        rate = f" at {bitrate // 1000} kbit/s" if bitrate else ""
        out: list[Check] = []
        if not self.frames:
            return out
        dronecan = self.frames - self.standard_frames - self.asm.bad_frames
        out.append(Check(OK if dronecan > 0 else WARN, f"CAN frames on {where}{rate}",
                         f"{self.frames} frames, {self.transfers} DroneCAN transfers."))
        if self.standard_frames and self.standard_frames * 2 > self.frames:
            out.append(Check(WARN, "Most frames use 11-bit IDs, which DroneCAN never uses",
                             "Another CAN protocol is on this bus (or the adapter shows a different bus).",
                             "Check the flight controller's CAN_D1_PROTOCOL and which port the adapter is on."))
        if self.asm.bad_frames and self.asm.bad_frames * 10 > self.frames:
            out.append(Check(WARN, f"{self.asm.bad_frames} frames are not valid DroneCAN",
                             "Their tail byte or sequence is wrong: another protocol, or frames lost on the bus.",
                             "Check termination (about 60 ohm between CAN_H and CAN_L with power off) and wiring."))
        for name, n in self.summary()["crc_errors"].items():
            out.append(Check(WARN, f"{n} {name} transfers failed their checksum",
                             "Multi-frame transfers arrived damaged: frames lost or corrupted on the bus.",
                             "Check termination, cable length and the CAN_H/CAN_L twist."))
        if self.anonymous_requests and not self.allocations_sent:
            out.append(Check(FAIL, "A node is asking for a node ID and nothing answers",
                             f"{self.anonymous_requests} anonymous node ID requests and no allocation reply. "
                             "Without an ID the node sends nothing else.",
                             "On the flight controller: CAN_P1_DRIVER = 1 and CAN_D1_PROTOCOL = 1 (DroneCAN), then "
                             "reboot; it hands out IDs.\nOr give the node a fixed ID in its own settings "
                             "(AP_Periph: CAN_NODE)."))
        for node in sorted(self.nodes.values(), key=lambda n: n.id):
            out += self._node_checks(node)
        for (src, bid), b in sorted(self.batteries.items()):
            flags = [v for k, v in BATTERY_FLAGS.items() if b["status_flags"] & k]
            soc = b["state_of_charge_pct"]
            temp = f", {b['temperature_k'] - 273.15:.0f} °C" if b["temperature_k"] > 0 else ""
            detail = f"{b['voltage']:.2f} V, {b['current'] + 0.0:.2f} A, {soc}% charge{temp}" + \
                     (f"; {', '.join(flags)}" if flags else "") + (f"; model {b['model_name']}" if b["model_name"] else "")
            bad = b["status_flags"] & BAD_BATTERY_FLAGS
            out.append(Check(WARN if bad else OK, f"Battery {bid} from node {src}", detail,
                             "The battery or its monitor reports a fault; see the flags." if bad else ""))
        if self.nodes and not any(n.statuses for n in self.nodes.values()):
            out.append(Check(WARN, "No NodeStatus from any node",
                             "Every DroneCAN node sends NodeStatus at least once a second."))
        return out

    def _node_checks(self, node: Node) -> list[Check]:
        sends = ", ".join(f"{name} ({self._rate(node, c)})" for name, c in node.types.most_common(6))
        st = node.status
        if st is None:
            return [Check(INFO, f"Node {node.id}", f"Sends {sends}; no NodeStatus yet.")]
        mode, health = st["mode"], st["health"]
        state = f"{HEALTH.get(health, health)}, {MODES.get(mode, f'mode {mode}')}, up {st['uptime_s']} s"
        out = []
        if health >= 2:
            out.append(Check(FAIL, f"Node {node.id}: health {HEALTH[health]}", f"{state}. Sends {sends}.",
                             "The node reports a fault: check its own log or status messages."))
        elif health == 1 or mode not in (0,):
            out.append(Check(WARN, f"Node {node.id}: {HEALTH.get(health)}, {MODES.get(mode, mode)}",
                             f"{state}. Sends {sends}."))
        else:
            out.append(Check(OK, f"Node {node.id}: {state}", f"Sends {sends}."))
        if node.backsteps > node.restarts or node.backsteps >= 3:
            out.append(Check(FAIL, f"Two nodes may share node ID {node.id}",
                             f"Its uptime jumped backwards {node.backsteps} times.",
                             "Give each node its own ID (AP_Periph: CAN_NODE), or let the flight controller "
                             "allocate them (CAN_NODE = 0)."))
        elif node.restarts:
            out.append(Check(WARN, f"Node {node.id} restarted while listening",
                             ("Its uptime went back to 0" if node.restarts == 1 else
                              f"Its uptime went back to 0 {node.restarts} times") + f", after up to {node.max_uptime} s.",
                             "A node that restarts on its own is often a power problem: check its supply under load."))
        return out


# --------------------------------------------------------------------------
# Talking to the adapter

def _looks_like_mavlink(data: bytes) -> bool:
    return data.count(b"\xfd") + data.count(b"\xfe") >= 3 and b"T" not in data[:64]


class SlcanReader:
    """Line splitter for the bytes an SLCAN device sends."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.acks = 0
        self.nacks = 0
        self.raw = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        if len(self.raw) < 512:
            self.raw += data[:512 - len(self.raw)]
        self.buf += data
        lines = []
        while True:
            i = next((k for k, b in enumerate(self.buf) if b in (13, 7)), -1)
            if i < 0:
                break
            line, end = bytes(self.buf[:i]), self.buf[i]
            del self.buf[:i + 1]
            if not line:
                self.acks += end == 13
                self.nacks += end == 7
                continue
            lines.append(line)
        if len(self.buf) > 4096:
            del self.buf[:-64]
        return lines


def default_open(url: str):
    from .inspector import Link
    return Link(url, timeout=3.0)


def _url(source: str) -> str:
    s = source.removeprefix("slcan:")
    if s.startswith(("/dev/", "COM")):
        return f"serial:{s}:115200" if s.count(":") == 0 else f"serial:{s}"
    return s


def listen(link, seconds: float, monitor: BusMonitor, reader: SlcanReader,
           clock: Callable[[], float] = time.monotonic) -> None:
    end = clock() + seconds
    while clock() < end:
        data = link.read()
        if data is None:  # a TCP link was closed
            break
        if not data:
            continue
        now = clock()
        for line in reader.feed(data):
            fr = parse_slcan(line)
            if fr is not None:
                monitor.feed(*fr, now)


def run_can(source: str, *, bitrates: list[int] | None = None, seconds: float = 3.0,
            open_port: Callable[[str], object] | None = None,
            clock: Callable[[], float] = time.monotonic) -> tuple[list[Check], dict]:
    """Listen to a DroneCAN bus through SLCAN. Returns doctor checks and a JSON-able result."""
    bitrates = bitrates or DEFAULT_BITRATES
    open_port = open_port or default_open
    checks: list[Check] = [Check(INFO, f"Listening to the CAN bus through {source} (listen-only, sends nothing "
                                       "onto the bus)")]
    result: dict = {"source": source, "bitrate": None, "slcan": False}
    try:
        link = open_port(_url(source))
    except Exception as e:  # noqa: BLE001 - any failure to open is reported, not raised
        checks.append(Check(FAIL, f"Cannot open {source}", str(e),
                            "Check the device name and permissions (see `mavforge doctor` without --can)."))
        return checks, result
    try:
        reader = SlcanReader()
        link.write(b"\r\r\rC\r")
        listen(link, 0.5, BusMonitor(), reader, clock)
        if not reader.acks and not reader.nacks and _looks_like_mavlink(bytes(reader.raw)):
            checks.append(Check(FAIL, f"{source} speaks MAVLink, not SLCAN",
                                "This is a flight controller's MAVLink port.",
                                "ArduPilot can bridge its CAN bus to this USB port: set CAN_SLCAN_CPORT = 1 "
                                "(the CAN port) and CAN_SLCAN_SERNUM = 0 (USB). It switches back to MAVLink after "
                                "CAN_SLCAN_TIMOUT seconds or a reboot. Mission Planner's DroneCAN page does the same."))
            return checks, result
        result["slcan"] = bool(reader.acks)
        monitor = BusMonitor()
        used = None
        for rate in bitrates:
            used = rate
            monitor = BusMonitor()
            link.write(f"C\r{SLCAN_BITRATES[rate]}\rL\r".encode())
            listen(link, seconds, monitor, reader, clock)
            if monitor.transfers:
                break
        link.write(b"C\r")
    finally:
        link.close()
    result["bitrate"] = used if monitor.frames else None
    result.update(monitor.summary())
    if not monitor.frames:
        tried = ", ".join(f"{r // 1000}k" for r in bitrates)
        no_reply = "" if reader.acks or reader.nacks else \
            " The device did not answer SLCAN commands either, so it may not be an SLCAN adapter."
        checks.append(Check(FAIL, f"No CAN frames from {source}",
                            f"Listened {seconds:g} s at each bitrate ({tried} bit/s).{no_reply}",
                            "- DroneCAN runs at 1 Mbit/s unless CAN_P1_BITRATE says otherwise.\n"
                            "- Termination: about 60 ohm between CAN_H and CAN_L with power off "
                            "(120 ohm at each end of the bus).\n"
                            "- Power: the nodes need their own supply or 5 V on the CAN connector.\n"
                            "- Wiring: CAN_H to CAN_H, CAN_L to CAN_L, and a common ground.\n"
                            "- Flight controller passthrough: CAN_P1_DRIVER = 1 so the port is running."))
    else:
        checks += monitor.checks(source, used)
    return checks, result


def doctor_report(source: str, **kw) -> dict:
    """``mavforge doctor --can``: the same report shape as the MAVLink checks."""
    checks, result = run_can(source, **kw)
    ok = result.get("transfers", 0) > 0 and not any(c.status == FAIL for c in checks)
    return {"board": None, "checks": [asdict(c) for c in checks], "ports": [], "can": result,
            "heartbeat": False, "two_way": False, "healthy": ok}
