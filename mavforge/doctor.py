"""`mavforge doctor`: why does a companion computer or radio get no heartbeat?

Walks the link from a companion computer (Raspberry Pi, Jetson, any Linux or
desktop machine) to a flight controller, the way you would by hand, and says
what is wrong and how to fix it:

* the computer's side: which serial ports exist, whether the board's UART is
  turned on, whether a login console or getty is using it, whether ModemManager
  is probing USB serial devices, whether you have permission to open the port,
  and whether another program already holds it;
* the wire: it listens at the common baud rates for a real HEARTBEAT (checksum
  and all), and tells "nothing arrives" (wiring, port off) apart from "bytes
  arrive but are not MAVLink" (wrong baud, wrong protocol, a console);
* both directions: it asks the flight controller for a message and waits for
  the acknowledgement, which catches a link that only works one way (TX/RX
  half wired) and a flight controller that requires signing.

It changes nothing on the computer or the flight controller: every fix is
printed for you to apply.
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .inspector import FrameReader, InspectError, Link, heartbeat_frame

# --------------------------------------------------------------------------
# MAVLink facts used here (common.xml / minimal.xml)

HEARTBEAT, COMMAND_LONG, COMMAND_ACK, AUTOPILOT_VERSION = 0, 76, 77, 148
CRC_EXTRA = {HEARTBEAT: 50, COMMAND_LONG: 152, COMMAND_ACK: 143, AUTOPILOT_VERSION: 178}
MAV_CMD_REQUEST_MESSAGE = 512
AUTOPILOTS = {0: "a generic autopilot", 3: "ArduPilot", 4: "OpenPilot", 12: "PX4", 8: "no autopilot"}
MAV_TYPES = {0: "generic", 1: "fixed wing", 2: "quadrotor", 3: "coaxial", 4: "helicopter", 6: "ground station",
             10: "ground rover", 11: "surface boat", 12: "submarine", 13: "hexarotor", 14: "octorotor",
             15: "tricopter", 18: "onboard computer", 19: "VTOL", 20: "VTOL", 21: "VTOL", 22: "VTOL"}
ACK_RESULTS = {0: "accepted", 1: "temporarily rejected", 2: "denied", 3: "unsupported", 4: "failed",
               5: "in progress", 6: "cancelled"}

# Most common first: ArduPilot's TELEM default, then companion-computer favourites.
BAUDS = [57600, 115200, 921600, 1500000, 500000, 460800, 230400, 38400, 19200, 9600]

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"


@dataclass
class Check:
    status: str  # ok | warn | fail | info
    title: str
    detail: str = ""
    fix: str = ""


# --------------------------------------------------------------------------
# The computer's side (Linux)

class Host:
    """The machine being checked. Everything it reads goes through here, so tests can fake it."""

    def __init__(self, root: str | Path = "/"):
        self.root = Path(root)

    def path(self, p: str) -> Path:
        return self.root / p.lstrip("/")

    def read(self, p: str) -> str | None:
        try:
            return self.path(p).read_text(errors="replace")
        except OSError:
            return None

    def glob(self, pattern: str) -> list[str]:
        return sorted("/" + q.relative_to(self.root).as_posix() for q in self.root.glob(pattern.lstrip("/")))

    def resolve(self, p: str) -> str:
        q = self.path(p)
        try:
            if q.is_symlink():
                target = os.readlink(q)
                return os.path.normpath(os.path.join(os.path.dirname(p), target))
        except OSError:
            pass
        return p

    def service_active(self, unit: str) -> bool | None:
        """True/False, or None if systemd is not there to ask."""
        try:
            r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout.strip() == "active"

    def exists(self, dev: str) -> bool:
        return self.path(dev).exists() or os.path.exists(dev)

    def can_open(self, dev: str) -> bool:
        return os.access(self.path(dev), os.R_OK | os.W_OK)

    def device_group(self, dev: str) -> str | None:
        try:
            import grp
            return grp.getgrgid(self.path(dev).stat().st_gid).gr_name
        except (OSError, KeyError, ImportError):
            return None

    def user_groups(self) -> set[str]:
        try:
            import grp
            return {grp.getgrgid(g).gr_name for g in os.getgroups()}
        except (OSError, KeyError, ImportError):
            return set()

    def holders(self, dev: str) -> list[tuple[int, str]]:
        """Processes (pid, name) that have ``dev`` open."""
        real = {dev, self.resolve(dev)}
        out = []
        for fd_dir in self.root.glob("proc/[0-9]*/fd"):
            pid = int(fd_dir.parent.name)
            if pid == os.getpid() and self.root == Path("/"):
                continue
            try:
                links = list(fd_dir.iterdir())
            except OSError:
                continue
            for fd in links:
                try:
                    if os.readlink(fd) in real:
                        name = (fd_dir.parent / "comm").read_text().strip()
                        out.append((pid, name))
                        break
                except OSError:
                    continue
        return sorted(out)


def board(host: Host) -> str | None:
    model = host.read("/proc/device-tree/model")
    return model.replace("\x00", "").strip() if model else None


def _kind(model: str | None) -> str:
    m = (model or "").lower()
    if "raspberry pi 5" in m:
        return "pi5"
    if "raspberry pi" in m:
        return "pi"
    if "jetson" in m or "nvidia" in m:
        return "jetson"
    return "other"


def candidate_ports(host: Host, kind: str) -> list[dict]:
    """Serial ports worth probing: [{"dev", "label", "usb"}], one per real device."""
    if sys.platform != "linux" and host.root == Path("/"):
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        return [{"dev": p.device, "label": p.description or "", "usb": bool(p.vid)} for p in list_ports.comports()]
    patterns = ["/dev/ttyACM*", "/dev/ttyUSB*", "/dev/ttyAMA*", "/dev/ttyTHS*"]
    if kind in ("pi", "pi5", "jetson"):
        patterns.append("/dev/ttyS0")
    labels: dict[str, str] = {}
    for link in host.glob("/dev/serial/by-id/*"):
        labels[host.resolve(link)] = Path(link).name
    for alias in ("/dev/serial0", "/dev/serial1"):
        if host.path(alias).exists() or host.path(alias).is_symlink():
            real = host.resolve(alias)
            labels[real] = f"{labels[real]}, {alias[5:]}" if labels.get(real) else alias[5:]
    seen, out = set(), []
    for pat in patterns:
        for dev in host.glob(pat):
            if dev in seen or dev.endswith("AMA10") and kind != "pi5":
                continue
            seen.add(dev)
            out.append({"dev": dev, "label": labels.get(dev, ""), "usb": "/ttyACM" in dev or "/ttyUSB" in dev})
    return out


def _config_txt(host: Host) -> tuple[str | None, str | None]:
    for p in ("/boot/firmware/config.txt", "/boot/config.txt"):
        text = host.read(p)
        if text is not None:
            return p, text
    return None, None


def _active_lines(text: str) -> list[str]:
    return [ln.split("#", 1)[0].strip().replace(" ", "") for ln in text.splitlines() if ln.split("#", 1)[0].strip()]


RASPI_CONFIG_FIX = ("sudo raspi-config  ->  Interface Options  ->  Serial Port:\n"
                    "  'login shell over serial?' No, 'serial port hardware enabled?' Yes. Then reboot.")


def system_checks(host: Host, ports: list[dict], kind: str, model: str | None) -> list[Check]:
    out: list[Check] = []
    if model:
        out.append(Check(INFO, f"Board: {model}"))
    uart_ports = [p for p in ports if not p["usb"]]

    if kind in ("pi", "pi5"):
        cfg_path, cfg = _config_txt(host)
        if cfg is not None:
            lines = _active_lines(cfg)
            on = "enable_uart=1" in lines or any(ln.startswith(("dtoverlay=uart", "dtparam=uart")) for ln in lines)
            if on:
                out.append(Check(OK, "The GPIO serial port is turned on", f"{cfg_path} turns on a UART."))
            else:
                out.append(Check(FAIL, "The GPIO serial port (pins 8 and 10) is off",
                                 f"{cfg_path} has no enable_uart=1 or UART overlay, so nothing is on the TX/RX pins.",
                                 RASPI_CONFIG_FIX))
            if kind == "pi" and "dtoverlay=disable-bt" not in lines and "dtoverlay=miniuart-bt" not in lines:
                out.append(Check(INFO, "The GPIO serial port is the mini UART",
                                 "On a Pi 3 or 4 the better UART (PL011) drives Bluetooth by default, and the mini "
                                 "UART's clock follows the CPU core. It works at 57600 or 115200; for 921600 baud, "
                                 "move Bluetooth off the PL011.",
                                 "Add 'dtoverlay=disable-bt' to config.txt, run 'sudo systemctl disable hciuart', "
                                 "and reboot."))

    cmdline = host.read("/proc/cmdline") or ""
    consoles = [w.split("=", 1)[1].split(",")[0] for w in cmdline.split() if w.startswith("console=")]
    port_names = {Path(p["dev"]).name for p in uart_ports} | {"serial0", "serial1"}
    on_port = [c for c in consoles if c in port_names]
    if on_port:
        out.append(Check(FAIL, f"The Linux console is on the serial port ({', '.join(on_port)})",
                         "Boot messages and a login prompt are written to the flight controller, and anything it "
                         "sends is read as keyboard input.",
                         RASPI_CONFIG_FIX if kind in ("pi", "pi5") else
                         f"Remove console={on_port[0]},... from the kernel command line and reboot."))

    for p in uart_ports:
        name = Path(p["dev"]).name
        if host.service_active(f"serial-getty@{name}.service"):
            out.append(Check(FAIL, f"A login prompt (getty) is running on {p['dev']}",
                             "It answers the flight controller's bytes as if someone were logging in.",
                             f"sudo systemctl disable --now serial-getty@{name}.service"))
    if kind == "jetson" and host.service_active("nvgetty.service"):
        out.append(Check(FAIL, "nvgetty is running", "On Jetson boards nvgetty puts a login console on a UART.",
                         "sudo systemctl disable --now nvgetty"))
    if any(p["usb"] for p in ports) and host.service_active("ModemManager.service"):
        out.append(Check(WARN, "ModemManager is running",
                         "It probes new USB serial devices for a modem, writing AT commands to the flight controller "
                         "or radio and holding the port for several seconds after it is plugged in.",
                         "sudo systemctl disable --now ModemManager   (if you do not use a mobile-broadband modem)"))

    groups = host.user_groups()
    for p in ports:
        dev = p["dev"]
        if not host.exists(dev):
            out.append(Check(FAIL, f"{dev} does not exist",
                             "No device with that name is connected. The name can change when the board is "
                             "replugged (ttyACM0 becomes ttyACM1).",
                             "ls /dev/ttyACM* /dev/ttyUSB* /dev/serial/by-id/   (or run `mavforge doctor` with no "
                             "port to list them)"))
            continue
        if not host.can_open(dev):
            grp_name = host.device_group(dev)
            if grp_name and grp_name not in groups:
                out.append(Check(FAIL, f"No permission to open {dev}",
                                 f"The port belongs to the '{grp_name}' group and you are not in it.",
                                 f"sudo usermod -aG {grp_name} $USER   (then log out and back in)"))
            else:
                out.append(Check(FAIL, f"No permission to open {dev}", fix=f"ls -l {dev}  to see who may open it"))
        holders = host.holders(dev)
        if holders:
            who = ", ".join(f"{n} (pid {pid})" for pid, n in holders)
            out.append(Check(WARN, f"{dev} is already open in {who}",
                             "Two programs reading one serial port each get part of the bytes, so both see "
                             "broken frames. Connect through that program (MAVProxy and mavlink-router can forward "
                             "to UDP) or stop it.",
                             f"Stop it, or connect to its UDP output instead of {dev}."))
    return out


# --------------------------------------------------------------------------
# The wire

@dataclass
class Heard:
    bytes: int = 0
    frames: int = 0  # frames whose checksum is valid for a message we know
    v1: int = 0
    v2: int = 0
    signed: int = 0
    heartbeats: dict = field(default_factory=dict)  # (sysid, compid) -> {autopilot, type, ...}
    ack: dict | None = None  # the flight controller's COMMAND_ACK / AUTOPILOT_VERSION, if any
    text: bytes = b""


def _frame(msgid: int, payload: bytes, seq: int = 0, sysid: int = 255, compid: int = 190) -> bytes:
    from pymavlink.generator.mavcrc import x25crc
    while len(payload) > 1 and payload[-1] == 0:
        payload = payload[:-1]
    header = bytes([0xFD, len(payload), 0, 0, seq & 0xFF, sysid, compid,
                    msgid & 0xFF, (msgid >> 8) & 0xFF, msgid >> 16])
    crc = x25crc(header[1:] + payload)
    crc.accumulate([CRC_EXTRA[msgid]])
    return header + payload + struct.pack("<H", crc.crc)


def request_message_frame(target_system: int, target_component: int, seq: int = 0) -> bytes:
    """COMMAND_LONG(MAV_CMD_REQUEST_MESSAGE, AUTOPILOT_VERSION): anything that answers proves the link is two-way."""
    payload = struct.pack("<7fHBBB", float(AUTOPILOT_VERSION), 0, 0, 0, 0, 0, 0,
                          MAV_CMD_REQUEST_MESSAGE, target_system, target_component, 0)
    return _frame(COMMAND_LONG, payload, seq)


def listen(link, seconds: float, *, heartbeat: bool = True, request_from: tuple[int, int] | None = None,
           stop_early: bool = True) -> Heard:
    """Read ``link`` for up to ``seconds`` and count what arrives."""
    h = Heard()
    reader = FrameReader(dict(CRC_EXTRA))
    end = time.monotonic() + seconds
    seq, next_hb = 0, 0.0
    target = request_from
    while time.monotonic() < end:
        now = time.monotonic()
        if heartbeat and now >= next_hb:
            link.write(heartbeat_frame(seq)); seq += 1
            next_hb = now + 1.0
            if target is not None:
                link.write(request_message_frame(*target, seq)); seq += 1
        data = link.read()
        if data is None:
            break
        if not data:
            continue
        h.bytes += len(data)
        if len(h.text) < 400:
            h.text += data[: 400 - len(h.text)]
        for fr in reader.feed(data):
            if CRC_EXTRA.get(fr.msgid) is None or fr.received_crc != fr.crc_with(CRC_EXTRA[fr.msgid]):
                continue
            h.frames += 1
            if fr.version == 1:
                h.v1 += 1
            else:
                h.v2 += 1
            if fr.signed:
                h.signed += 1
            p = fr.payload + bytes(16)
            if fr.msgid == HEARTBEAT:
                custom, mtype, autopilot, base, status, mver = struct.unpack_from("<IBBBBB", p)
                if mtype != 6:  # not another ground station
                    h.heartbeats[(fr.sysid, fr.compid)] = {
                        "sysid": fr.sysid, "compid": fr.compid, "type": mtype, "autopilot": autopilot,
                        "armed": bool(base & 0x80), "version": fr.version, "signed": fr.signed}
                    if target is None and request_from is not None:
                        target = (fr.sysid, fr.compid)
            elif fr.msgid == COMMAND_ACK:
                cmd, result = struct.unpack_from("<HB", p)
                if cmd == MAV_CMD_REQUEST_MESSAGE:
                    h.ack = {"sysid": fr.sysid, "result": result}
            elif fr.msgid == AUTOPILOT_VERSION:
                h.ack = h.ack or {"sysid": fr.sysid, "result": 0}
        if stop_early and h.heartbeats and (request_from is None or h.ack):
            break
    return h


def _vehicle(hb: dict) -> str:
    ap = AUTOPILOTS.get(hb["autopilot"], f"autopilot type {hb['autopilot']}")
    vt = MAV_TYPES.get(hb["type"], f"vehicle type {hb['type']}")
    return f"{ap}, {vt}, system {hb['sysid']} component {hb['compid']}"


def _ardupilot_baud(baud: int) -> str:
    return "1500" if baud == 1500000 else str(baud // 1000)


def _fc_side(baud: int | None) -> str:
    b = baud or 921600
    return (f"ArduPilot: on the port wired to this computer (TELEM2 is usually SERIAL2) set SERIALn_PROTOCOL = 2 "
            f"(MAVLink 2) and SERIALn_BAUD = {_ardupilot_baud(b)} ({b}), then reboot the flight controller.\n"
            f"PX4: set MAV_1_CONFIG = TELEM 2 (or the port you used), MAV_1_MODE = Onboard and "
            f"SER_TEL2_BAUD = {b}, then reboot.")


def _text(data: bytes) -> str | None:
    printable = sum(32 <= b < 127 or b in (9, 10, 13) for b in data)
    if data and printable >= 0.8 * len(data):
        return " | ".join(x.strip() for x in data.decode("ascii", "replace").splitlines() if x.strip())[:160]
    return None


def probe_serial(dev: str, *, usb: bool, bauds: list[int], seconds: float,
                 open_port: Callable[[str], object]) -> tuple[list[Check], dict]:
    """Find the baud rate a flight controller talks at on ``dev``, then test both directions."""
    order = bauds[:1] if usb else bauds
    tried: dict[int, Heard] = {}
    for baud in order:
        try:
            link = open_port(f"serial:{dev}:{baud}")
        except (InspectError, OSError, ValueError) as e:
            msg = str(e)
            hint = ("Check the permission and 'already open' findings above." if "ermission" in msg or "busy" in msg
                    else "")
            return [Check(FAIL, f"Cannot open {dev}", msg, hint)], {"dev": dev}
        except Exception as e:  # pyserial's SerialException and friends
            return [Check(FAIL, f"Cannot open {dev}", str(e))], {"dev": dev}
        try:
            heard = listen(link, seconds)
            if heard.heartbeats:
                two_way = listen(link, max(seconds, 3.0), heartbeat=True,
                                 request_from=next(iter(heard.heartbeats)))
                heard.ack = two_way.ack
                heard.heartbeats.update(two_way.heartbeats)
        finally:
            link.close()
        tried[baud] = heard
        if heard.heartbeats:
            return _verdict(dev, baud if not usb else None, heard), {"dev": dev, "baud": baud, **_summary(heard)}
    return _silent(dev, usb, tried), {"dev": dev}


def probe_url(url: str, *, seconds: float, open_port: Callable[[str], object]) -> tuple[list[Check], dict]:
    try:
        link = open_port(url)
    except Exception as e:
        return [Check(FAIL, f"Cannot open {url}", str(e))], {"source": url}
    try:
        heard = listen(link, seconds)
        if heard.heartbeats:
            two_way = listen(link, max(seconds, 3.0), request_from=next(iter(heard.heartbeats)))
            heard.ack = two_way.ack
    finally:
        link.close()
    if heard.heartbeats:
        return _verdict(url, None, heard), {"source": url, **_summary(heard)}
    if not heard.bytes:
        return [Check(FAIL, f"Nothing arrived on {url} in {seconds:.0f} s",
                      "No bytes at all: the sender is not running, sends to another address or port, or a "
                      "firewall drops it.",
                      "Check where the flight controller, router or simulator sends (for UDP, the IP and port it "
                      "outputs to), and that this computer is listening there.")], {"source": url}
    return [Check(FAIL, f"Bytes arrive on {url} but no MAVLink heartbeat",
                  _describe_noise(heard))], {"source": url}


def _summary(h: Heard) -> dict:
    return {"heartbeats": list(h.heartbeats.values()), "two_way": h.ack is not None,
            "frames": h.frames, "signed": h.signed}


def _describe_noise(h: Heard) -> str:
    t = _text(h.text)
    if t:
        return f"It is text, not MAVLink: \"{t}\". That is a console or another protocol on this port."
    return f"{h.bytes} bytes, none of them a valid MAVLink frame."


def _verdict(where: str, baud: int | None, h: Heard) -> list[Check]:
    out = []
    at = f" at {baud} baud" if baud else ""
    vehicles = [hb for hb in h.heartbeats.values()]
    names = "; ".join(_vehicle(hb) for hb in vehicles)
    versions = {hb["version"] for hb in vehicles}
    ver = "MAVLink 2" if versions == {2} else "MAVLink 1" if versions == {1} else "MAVLink 1 and 2"
    out.append(Check(OK, f"Heartbeat on {where}{at}", f"{names} ({ver})."))
    if baud:
        out.append(Check(INFO, f"Use {where} at {baud} baud",
                         f"For example: mavproxy.py --master={where} --baudrate {baud}, "
                         f"or in code: mavutil.mavlink_connection('{where}', baud={baud})"))
    if versions == {1}:
        out.append(Check(WARN, "The flight controller sends MAVLink 1",
                         "MAVLink 1 cannot carry message IDs above 255, extension fields or signing.",
                         "ArduPilot: SERIALn_PROTOCOL = 2 (MAVLink 2) instead of 1. PX4 switches to MAVLink 2 "
                         "when the other side does."))
    fc = vehicles[0]
    if h.ack is not None:
        res = ACK_RESULTS.get(h.ack["result"], f"result {h.ack['result']}")
        out.append(Check(OK, "Two-way link", f"The flight controller answered a request ({res}), so this "
                                             "computer's transmit line reaches it."))
    elif fc.get("signed") or h.signed:
        out.append(Check(FAIL, "The flight controller signs its messages and ignored ours",
                         "Signing is on, so it drops unsigned messages from this computer (except on its first "
                         "port, USB on most boards).",
                         "Give your software the same signing key (MAVProxy: 'signing key PASSPHRASE'), or turn "
                         "signing off over USB. 'mavforge inspect SOURCE --key ...' verifies the key."))
    else:
        out.append(Check(FAIL, "One-way link: the flight controller does not answer",
                         "Its heartbeats arrive, but it ignored a request for AUTOPILOT_VERSION. The wire from this "
                         "computer's TX to the flight controller's RX is usually the problem.",
                         "Check that this computer's TX goes to the flight controller's RX, and that the grounds are "
                         "connected."))
    return out


def _silent(dev: str, usb: bool, tried: dict[int, Heard]) -> list[Check]:
    total = sum(h.bytes for h in tried.values())
    if usb:
        if not total:
            return [Check(FAIL, f"No data from {dev}",
                          "A USB flight controller sends heartbeats as soon as it boots. Nothing arrived.",
                          "Wait until the flight controller has finished booting, unplug and replug it, and check "
                          "that it is not in its bootloader (a fast-blinking LED).")]
        return [Check(FAIL, f"Data from {dev} but no MAVLink heartbeat", _describe_noise(max(tried.values(),
                      key=lambda h: h.bytes)), "If this is a flight controller, check it is running its firmware.")]
    if not total:
        return [Check(FAIL, f"No data at all on {dev} at any of {len(tried)} baud rates",
                      "Nothing arrived, so the problem is before the baud rate: the wiring, or the flight "
                      "controller's port is not sending.",
                      "Check: the flight controller's TX to this computer's RX (TX and RX cross over), a shared "
                      "ground, 3.3 V logic levels on both sides, and that you are on the right port.\n"
                      + _fc_side(None))]
    best_baud, best = max(tried.items(), key=lambda kv: kv[1].bytes)
    t = _text(best.text)
    if t:
        return [Check(FAIL, f"Text, not MAVLink, on {dev}",
                      f"At {best_baud} baud: \"{t}\". Something on the other end writes a console here: a debug "
                      "port (for example PX4's NSH console), or this computer's own console echoing.",
                      "Wire to a telemetry port (TELEM1 or TELEM2), not the debug or GPS port.\n" + _fc_side(None))]
    return [Check(FAIL, f"Data on {dev} but no MAVLink at any common baud rate",
                  f"Bytes arrive ({total} in all) but never form a valid frame: the flight controller sends at a "
                  "baud rate not tried here, or this port carries another protocol (GPS, RC, ESC telemetry).",
                  _fc_side(None) + "\nOr give the baud rate you set with --baud.")]


# --------------------------------------------------------------------------
# Putting it together

def default_open(url: str):
    return Link(url, timeout=3.0)


def run_doctor(source: str | None = None, *, host: Host | None = None, bauds: list[int] | None = None,
               seconds: float = 2.0, probe: bool = True,
               open_port: Callable[[str], object] = default_open) -> dict:
    host = host or Host()
    bauds = bauds or BAUDS
    model = board(host) if sys.platform == "linux" or host.root != Path("/") else None
    kind = _kind(model)
    checks: list[Check] = []
    results: list[dict] = []

    if source and not source.startswith(("/dev/", "serial:", "COM")):
        checks.append(Check(INFO, f"Checking {source}"))
        if probe:
            c, r = probe_url(source, seconds=max(seconds, 3.0), open_port=open_port)
            checks += c; results.append(r)
        return _report(checks, results, model)

    ports = candidate_ports(host, kind)
    if source:
        dev = source.split(":")[1] if source.startswith("serial:") else source
        if source.startswith("serial:") and source.count(":") == 2:
            bauds = [int(source.rsplit(":", 1)[1])]
        ports = [p for p in ports if p["dev"] == dev] or [{"dev": dev, "label": "", "usb": "ACM" in dev or "USB" in dev}]
    checks += system_checks(host, ports, kind, model) if (sys.platform == "linux" or host.root != Path("/")) else []
    if not ports:
        checks.append(Check(FAIL, "No serial ports found",
                            "No USB flight controller or radio (ttyACM, ttyUSB) and no board UART.",
                            "Plug the flight controller in with a data USB cable (some cables only charge), or "
                            "turn on the board's serial port." + (f"\n{RASPI_CONFIG_FIX}" if kind in ("pi", "pi5") else "")))
        return _report(checks, results, model)
    checks.append(Check(INFO, "Serial ports: " + ", ".join(
        p["dev"] + (f" ({p['label']})" if p["label"] else "") for p in ports)))
    if not probe:
        return _report(checks, results, model)
    try:
        import serial  # noqa: F401
    except ImportError:
        checks.append(Check(FAIL, "pyserial is not installed", fix="pip install pyserial"))
        return _report(checks, results, model)
    blocked = {c.title.split()[-1] for c in checks if c.status == FAIL and c.title.startswith("No permission")}
    blocked |= {c.title.split()[0] for c in checks if c.status == FAIL and c.title.endswith(" does not exist")}
    for p in ports:
        if p["dev"] in blocked:
            continue
        c, r = probe_serial(p["dev"], usb=p["usb"], bauds=bauds, seconds=seconds, open_port=open_port)
        checks += c; results.append(r)
        if any(x.status == OK and x.title.startswith("Heartbeat") for x in c) and not source:
            break  # found the flight controller; the other ports are not needed
    return _report(checks, results, model)


def _report(checks: list[Check], results: list[dict], model: str | None) -> dict:
    found = any(c.status == OK and c.title.startswith("Heartbeat") for c in checks)
    two_way = any(c.status == OK and c.title == "Two-way link" for c in checks)
    return {"board": model, "checks": [asdict(c) for c in checks], "ports": results,
            "heartbeat": found, "two_way": two_way, "healthy": found and two_way}


MARK = {OK: "OK  ", WARN: "WARN", FAIL: "FAIL", INFO: "    "}


def format_doctor(rep: dict, color: Callable[[str, str], str] | None = None) -> str:
    color = color or (lambda kind, s: s)
    kinds = {OK: "ok", WARN: "warning", FAIL: "error", INFO: "dim"}
    lines = []
    for c in rep["checks"]:
        lines.append(f"{color(kinds[c['status']], MARK[c['status']])} {c['title']}")
        for d in filter(None, [c["detail"]]):
            lines += ["       " + x for x in _wrap(d)]
        if c["fix"]:
            fix = c["fix"].splitlines()
            lines.append("       " + color("ok", "fix: ") + fix[0])
            lines += ["            " + x for x in fix[1:]]
    lines.append("")
    if "can" in rep:
        warned = any(c["status"] == WARN for c in rep["checks"])
        lines.append(color("error", "The CAN bus needs attention. Fix the FAIL items above, from the top.")
                     if not rep["healthy"] else color("warning", "DroneCAN traffic arrives; see the warnings above.")
                     if warned else color("ok", "DroneCAN traffic arrives and no node reports a problem."))
    elif rep["healthy"]:
        lines.append(color("ok", "The link works in both directions."))
    elif rep["heartbeat"]:
        lines.append(color("warning", "Heartbeats arrive, but the link does not work both ways yet."))
    else:
        lines.append(color("error", "No heartbeat from a flight controller yet. Fix the FAIL items above, from the top."))
    return "\n".join(lines)


def _wrap(text: str, width: int = 92) -> list[str]:
    import textwrap
    return [w for para in text.splitlines() for w in (textwrap.wrap(para, width) or [""])]
