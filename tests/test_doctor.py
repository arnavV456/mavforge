"""`mavforge doctor`: system checks against fake boards, and the port probe against a
fake flight controller on a pseudo-terminal."""

import os
import struct
import sys
import threading
import time

try:  # the fake flight controller needs a pseudo-terminal (not on Windows)
    import pty
    import tty
except ImportError:
    pty = tty = None

import pytest

from mavforge.doctor import COMMAND_LONG, Host, _frame, format_doctor, run_doctor
from mavforge.inspector import FrameReader


class FakeHost(Host):
    def __init__(self, root, services=(), unreadable=(), groups=("pi",), dev_group="dialout"):
        super().__init__(root)
        self.services, self.unreadable, self.groups, self.dev_group = set(services), set(unreadable), set(groups), dev_group

    def service_active(self, unit):
        return unit in self.services

    def can_open(self, dev):
        return dev not in self.unreadable

    def device_group(self, dev):
        return self.dev_group

    def user_groups(self):
        return self.groups


def make_root(tmp_path, model, config=None, cmdline="", devs=(), links=None):
    r = tmp_path / "root"
    (r / "proc/device-tree").mkdir(parents=True)
    (r / "proc/device-tree/model").write_text(model + "\x00")
    (r / "proc/cmdline").write_text(cmdline)
    (r / "dev/serial/by-id").mkdir(parents=True)
    for d in devs:
        (r / "dev" / d).write_text("")
    for name, target in (links or {}).items():
        os.symlink(target, r / "dev" / name)
    if config is not None:
        (r / "boot/firmware").mkdir(parents=True)
        (r / "boot/firmware/config.txt").write_text(config)
    return r


def titles(rep):
    return [(c["status"], c["title"]) for c in rep["checks"]]


@pytest.mark.skipif(sys.platform == "win32", reason="fakes /dev/serial/by-id symlinks; Linux checks only")
def test_pi4_common_mistakes(tmp_path):
    r = make_root(tmp_path, "Raspberry Pi 4 Model B Rev 1.4", config="[all]\n# enable_uart=1\n",
                  cmdline="console=serial0,115200 console=tty1 root=PARTUUID=1 rootwait",
                  devs=["ttyS0", "ttyAMA0", "ttyACM0"], links={"serial0": "ttyS0", "serial1": "ttyAMA0"})
    os.symlink("../../ttyACM0", r / "dev/serial/by-id/usb-ArduPilot_Pixhawk1_1E0030-if00")
    (r / "proc/4242/fd").mkdir(parents=True)
    os.symlink("/dev/ttyACM0", r / "proc/4242/fd/7")
    (r / "proc/4242/comm").write_text("mavproxy.py\n")
    host = FakeHost(r, services={"ModemManager.service", "serial-getty@ttyS0.service"}, unreadable={"/dev/ttyAMA0"})
    rep = run_doctor(host=host, probe=False)
    t = titles(rep)
    assert ("info", "Board: Raspberry Pi 4 Model B Rev 1.4") in t
    assert ("fail", "The GPIO serial port (pins 8 and 10) is off") in t
    assert ("fail", "The Linux console is on the serial port (serial0)") in t
    assert ("fail", "A login prompt (getty) is running on /dev/ttyS0") in t
    assert ("warn", "ModemManager is running") in t
    assert ("fail", "No permission to open /dev/ttyAMA0") in t
    assert ("warn", "/dev/ttyACM0 is already open in mavproxy.py (pid 4242)") in t
    perm = next(c for c in rep["checks"] if c["title"] == "No permission to open /dev/ttyAMA0")
    assert perm["fix"].startswith("sudo usermod -aG dialout $USER")
    ports = next(c["title"] for c in rep["checks"] if c["title"].startswith("Serial ports"))
    assert "usb-ArduPilot_Pixhawk1" in ports and "/dev/ttyS0 (serial0)" in ports
    assert not rep["healthy"]
    text = format_doctor(rep)
    assert "raspi-config" in text and "FAIL" in text


def test_pi5_with_uart_on_and_clean(tmp_path):
    r = make_root(tmp_path, "Raspberry Pi 5 Model B Rev 1.0", config="enable_uart=1\n",
                  cmdline="console=tty1 root=PARTUUID=1", devs=["ttyAMA0", "ttyAMA10"], links={"serial0": "ttyAMA10"})
    rep = run_doctor(host=FakeHost(r), probe=False)
    t = titles(rep)
    assert ("ok", "The GPIO serial port is turned on") in t
    assert not [x for x in t if x[0] == "fail"]
    assert not any("mini UART" in x[1] for x in t)  # Pi 3/4 only


def test_jetson_nvgetty(tmp_path):
    r = make_root(tmp_path, "NVIDIA Jetson Orin Nano Developer Kit", devs=["ttyTHS1", "ttyS0"])
    rep = run_doctor(host=FakeHost(r, services={"nvgetty.service"}), probe=False)
    assert ("fail", "nvgetty is running") in titles(rep)


def test_no_ports(tmp_path):
    r = make_root(tmp_path, "Raspberry Pi 4 Model B", config="enable_uart=1\n")
    rep = run_doctor(host=FakeHost(r), probe=False)
    assert ("fail", "No serial ports found") in titles(rep)


# --------------------------------------------------------------------------
# A fake flight controller on a pseudo-terminal

def heartbeat(autopilot=3, mtype=2, signed=False):
    fr = bytearray(_frame(0, struct.pack("<IBBBBB", 0, mtype, autopilot, 0x51, 3, 3), sysid=1, compid=1))
    if signed:  # flag + a dummy signature: the doctor only needs to see that it is signed
        from pymavlink.generator.mavcrc import x25crc
        fr[2] |= 1
        body = bytes(fr[:-2])
        crc = x25crc(body[1:]); crc.accumulate([50])
        fr = bytearray(body + struct.pack("<H", crc.crc) + bytes(13))
    return bytes(fr)


class FakeFC(threading.Thread):
    """Writes heartbeats to the pty; answers COMMAND_LONG with COMMAND_ACK when ``answer``."""

    def __init__(self, mode="ok"):
        super().__init__(daemon=True)
        self.master, slave = pty.openpty()
        tty.setraw(self.master); tty.setraw(slave)
        self.dev = os.ttyname(slave)
        self.slave = slave
        self.mode = mode
        self.stop = False

    def run(self):
        reader = FrameReader({76: 152, 0: 50})
        os.set_blocking(self.master, False)
        while not self.stop:
            try:
                if self.mode in ("ok", "oneway", "mav1"):
                    hb = heartbeat()
                    if self.mode == "mav1":
                        from pymavlink.generator.mavcrc import x25crc
                        p = struct.pack("<IBBBBB", 0, 2, 3, 0x51, 3, 3)
                        h = bytes([0xFE, len(p), 0, 1, 1, 0])
                        c = x25crc(h[1:] + p); c.accumulate([50])
                        hb = h + p + struct.pack("<H", c.crc)
                    os.write(self.master, hb)
                elif self.mode == "signed":
                    os.write(self.master, heartbeat(signed=True))
                elif self.mode == "text":
                    os.write(self.master, b"nsh> \r\nNuttShell (NSH)\r\nnsh> ")
                try:
                    data = os.read(self.master, 4096)
                except BlockingIOError:
                    data = b""
                for fr in reader.feed(data):
                    if fr.msgid == COMMAND_LONG and self.mode in ("ok", "mav1"):
                        os.write(self.master, _frame(77, struct.pack("<HB", 512, 0), sysid=1, compid=1))
            except OSError:
                pass
            time.sleep(0.1)


@pytest.fixture
def fc(request):
    if pty is None:
        pytest.skip("needs a pseudo-terminal (pty), which Windows lacks")
    f = FakeFC(request.param)
    f.start()
    yield f
    f.stop = True
    f.join(1)
    os.close(f.master); os.close(f.slave)


def doctor(fc, tmp_path, **kw):
    pytest.importorskip("serial")
    r = make_root(tmp_path, "Raspberry Pi 4 Model B", config="enable_uart=1\n")
    return run_doctor(f"serial:{fc.dev}:57600", host=FakeHost(r), seconds=1.0, **kw)


@pytest.mark.parametrize("fc", ["ok"], indirect=True)
def test_probe_finds_ardupilot_two_way(fc, tmp_path):
    rep = doctor(fc, tmp_path)
    assert rep["healthy"], format_doctor(rep)
    hb = rep["ports"][0]["heartbeats"][0]
    assert (hb["sysid"], hb["autopilot"], hb["type"]) == (1, 3, 2)
    assert "ArduPilot, quadrotor, system 1 component 1" in format_doctor(rep)


@pytest.mark.parametrize("fc", ["oneway"], indirect=True)
def test_probe_one_way_link(fc, tmp_path):
    rep = doctor(fc, tmp_path)
    assert rep["heartbeat"] and not rep["two_way"]
    assert ("fail", "One-way link: the flight controller does not answer") in titles(rep)


@pytest.mark.parametrize("fc", ["signed"], indirect=True)
def test_probe_signed_flight_controller(fc, tmp_path):
    rep = doctor(fc, tmp_path)
    assert ("fail", "The flight controller signs its messages and ignored ours") in titles(rep)


@pytest.mark.parametrize("fc", ["mav1"], indirect=True)
def test_probe_mavlink1(fc, tmp_path):
    rep = doctor(fc, tmp_path)
    assert ("warn", "The flight controller sends MAVLink 1") in titles(rep)


@pytest.mark.parametrize("fc", ["text"], indirect=True)
def test_probe_console_text(fc, tmp_path):
    pytest.importorskip("serial")
    r = make_root(tmp_path, "Raspberry Pi 4 Model B", config="enable_uart=1\n")
    rep = run_doctor(f"serial:{fc.dev}", host=FakeHost(r), seconds=0.5, bauds=[57600, 115200])
    fail = next(c for c in rep["checks"] if c["status"] == "fail")
    assert fail["title"].startswith("Text, not MAVLink") and "NuttShell" in fail["detail"]


@pytest.mark.parametrize("fc", ["silent"], indirect=True)
def test_probe_silent_port(fc, tmp_path):
    pytest.importorskip("serial")
    r = make_root(tmp_path, "Raspberry Pi 4 Model B", config="enable_uart=1\n")
    rep = run_doctor(f"serial:{fc.dev}", host=FakeHost(r), seconds=0.3, bauds=[57600, 115200])
    fail = next(c for c in rep["checks"] if c["status"] == "fail")
    assert fail["title"] == f"No data at all on {fc.dev} at any of 2 baud rates"
    assert "SERIALn_PROTOCOL = 2" in fail["fix"] and "MAV_1_CONFIG" in fail["fix"]


def test_cli_no_probe_json(capsys, monkeypatch, tmp_path):
    import json

    from mavforge import cli, doctor as doc
    r = make_root(tmp_path, "Raspberry Pi 5", config="enable_uart=1\n", devs=["ttyAMA0"])
    monkeypatch.setattr(doc, "Host", lambda root="/": FakeHost(r))
    with pytest.raises(SystemExit) as e:
        cli.main(["doctor", "--no-probe", "--json"])
    rep = json.loads(capsys.readouterr().out)
    assert e.value.code == 0 and rep["board"] == "Raspberry Pi 5"
