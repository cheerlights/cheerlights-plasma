"""Talking to a Plasma board over USB: find it, run code on it, copy files, watch its output."""

from __future__ import annotations

import ast
import contextlib
import re
import time
from dataclasses import dataclass, field
from importlib import resources

import serial
from mpremote.transport import TransportError
from mpremote.transport_serial import SerialTransport
from serial.tools import list_ports

RASPBERRY_PI_VID = 0x2E8A  # every RP2040 and RP2350 board running MicroPython
MICROPYTHON_PIDS = (0x0005,)

# The program's files, copied to the board as they are.
PROGRAM_FILES = ("watch.py", "main.py", "app.py", "effects.py", "feed.py", "mqtt.py", "colors.py", "settings.py")
ADDED_LATER = ("watch.py",)  # a board set up by an earlier version does not have these yet

BOARD_NAMES = {
    "plasma_stick_2040_w": "Plasma Stick 2040 W",
    "plasma_2350_w": "Plasma 2350 W",
    "plasma_2350": "Plasma 2350",
    "plasma_2040": "Plasma 2040",
}
WIRELESS_BUILDS = ("plasma_stick_2040_w", "plasma_2350_w")


class BoardError(Exception):
    pass


def program_files() -> dict[str, bytes]:
    folder = resources.files("cheerlights_plasma") / "device"
    return {name: (folder / name).read_bytes() for name in PROGRAM_FILES}


def find_ports() -> list[str]:
    """Serial ports of plugged-in boards running MicroPython, best guess first."""
    ports = [p for p in list_ports.comports() if p.vid == RASPBERRY_PI_VID]
    ports.sort(key=lambda p: (p.pid not in MICROPYTHON_PIDS, p.device))
    return [p.device for p in ports]


@dataclass
class Info:
    build: str | None  # Pimoroni's build name, like plasma_stick_2040_w; None on older firmware
    machine: str
    micropython: str
    firmware_date: str | None  # YYYY-MM-DD the firmware was built
    has_plasma: bool
    has_wifi: bool
    files: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        if self.build in BOARD_NAMES:
            return BOARD_NAMES[self.build]
        return self.machine

    @property
    def ready(self) -> bool:
        """Firmware that can run the program: Pimoroni's plasma driver and Wi-Fi."""
        return self.has_plasma and self.has_wifi and self.build in WIRELESS_BUILDS

    @property
    def has_program(self) -> bool:
        return all(f in self.files for f in PROGRAM_FILES if f not in ADDED_LATER)


INFO_CODE = """
import os, sys
def _has(m):
    try:
        __import__(m)
        return 1
    except ImportError:
        return 0
print(repr((getattr(sys.implementation, '_build', None), sys.implementation._machine,
 '.'.join(str(x) for x in sys.implementation.version[:3]), os.uname().version,
 _has('plasma'), _has('network'), sorted(os.listdir('/')))))
"""


def parse_info(text: str) -> Info:
    build, machine, version, uname_version, plasma, network, files = ast.literal_eval(text.strip())
    m = re.search(r"on (\d{4}-\d{2}-\d{2})", uname_version)
    return Info(
        build=build or None,
        machine=machine,
        micropython=version,
        firmware_date=m.group(1) if m else None,
        has_plasma=bool(plasma),
        has_wifi=bool(network),
        files=list(files),
    )


class Board:
    """A connection to the board in MicroPython's raw REPL, which stops main.py while it is open."""

    def __init__(self, port: str):
        self.port = port
        self.t: SerialTransport | None = None

    def __enter__(self) -> Board:
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def open(self) -> None:
        last = None
        for _ in range(3):
            try:
                self.t = SerialTransport(self.port, 115200)
                self.t.enter_raw_repl(soft_reset=True)
                return
            except (TransportError, serial.SerialException, OSError) as e:
                last = e
                if self.t:
                    with contextlib.suppress(Exception):
                        self.t.close()
                    self.t = None
                time.sleep(1)
        raise BoardError(
            f"could not talk to the board on {self.port} ({last}). Close any other program using it "
            "(Thonny, another terminal), then unplug the board and plug it back in."
        )

    def close(self) -> None:
        """Hand the board back: leave the raw REPL and soft-reset, so main.py (the lights) runs again."""
        if self.t:
            with contextlib.suppress(Exception):
                self.t.exit_raw_repl()
                self.t.serial.write(b"\x04")
            self.t.close()
            self.t = None

    # --- running code

    def run(self, code: str, timeout: float = 30) -> str:
        """Run code and return what it printed; a Python error on the board raises BoardError."""
        assert self.t
        try:
            out, err = self.t.exec_raw(code, timeout=timeout)
        except TransportError as e:
            raise BoardError(f"the board did not finish in {timeout:g} seconds ({e})") from e
        if err:
            lines = err.decode(errors="replace").strip().splitlines()
            raise BoardError(lines[-1] if lines else "the board reported an error")
        return out.decode(errors="replace")

    def fresh(self) -> None:
        """Soft reset: a clean MicroPython with nothing running (main.py does not start)."""
        assert self.t
        self.t.enter_raw_repl(soft_reset=True)

    def start(self, code: str) -> None:
        """Start code that keeps running (a preview) and return at once; stop() ends it."""
        assert self.t
        self.fresh()
        self.t.exec_raw_no_follow(code)

    def stop(self) -> None:
        assert self.t
        self.t.serial.write(b"\x03")
        with contextlib.suppress(TransportError):
            self.t.follow(timeout=5)
        self.fresh()

    # --- files

    def info(self) -> Info:
        return parse_info(self.run(INFO_CODE))

    def read(self, name: str) -> bytes | None:
        assert self.t
        try:
            return self.t.fs_readfile(name)
        except Exception:
            return None

    def write(self, name: str, data: bytes) -> None:
        assert self.t
        self.t.fs_writefile(name, data)

    def remove(self, name: str) -> None:
        assert self.t
        self.t.fs_rmfile(name)

    def install_program(self) -> list[str]:
        """Copy the program's files; returns the names that changed."""
        changed = []
        for name, data in program_files().items():
            if self.read(name) != data:
                self.write(name, data)
                changed.append(name)
        return changed

    def bootloader(self) -> None:
        """Reboot into the USB bootloader (the RPI-RP2 or RP2350 drive) for a firmware update."""
        assert self.t
        self.t.exec_raw_no_follow("import machine\nmachine.bootloader()")
        time.sleep(0.5)
        with contextlib.suppress(Exception):
            self.t.close()
        self.t = None


def watch(port: str, seconds: float, on_line, restart: bool = False) -> None:
    """Print the board's output line by line for up to seconds; on_line returns True to stop early.

    restart=True soft-resets the board first, so main.py starts and its first lines are caught.
    """
    try:
        with serial.Serial(port, 115200, timeout=0.2) as s:
            _watch(s, seconds, on_line, restart)
    except serial.SerialException as e:
        raise BoardError(
            f"lost the board on {port} ({e}). Unplug the board, plug it back in, and run the command again."
        ) from e


def _watch(s: serial.Serial, seconds: float, on_line, restart: bool) -> None:
    if restart:
        s.write(b"\x03\x03\x02")  # stop anything running, leave the raw REPL
        time.sleep(0.3)
        s.reset_input_buffer()
        s.write(b"\x04")
    end = time.monotonic() + seconds
    line = b""
    while time.monotonic() < end:
        for byte in s.read(256):
            if byte == 10:
                if on_line(line.decode(errors="replace").rstrip("\r")):
                    return
                line = b""
            else:
                line += bytes((byte,))


def wait_for_port(seconds: float = 30) -> str | None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        ports = find_ports()
        if ports:
            return ports[0]
        time.sleep(0.5)
    return None
