"""The guided setup and the commands behind it."""

from __future__ import annotations

import ast
import contextlib
import getpass
import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import platformdirs
from rich.console import Console
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table

from . import __version__, firmware
from . import board as boards
from .board import Board, BoardError, Info
from .device import settings as rules
from .device.colors import parse_hex

console = Console(highlight=False)
APP = "cheerlights-plasma"
COLOR_NAMES = {"r": "red", "g": "green", "b": "blue"}
DEFAULT_COLOR = "#800080"
SPINNER = "line"  # - \ | /


class Stop(Exception):
    """A step could not go on; the message says what to do."""


# --- small helpers


def say(text: str = "") -> None:
    console.print(text)


def working(text: str):
    """A spinner beside text while a step runs; rich's default spinner is missing from Consolas."""
    return console.status(text, spinner=SPINNER)


def step(title: str) -> None:
    console.print()
    console.rule(f"[bold]{title}", align="left", style="grey50")


def current_color() -> str:
    """The CheerLights color now, from ThingSpeak, for previews; purple if it cannot be read."""
    try:
        req = urllib.request.Request(
            "https://api.thingspeak.com/channels/1417/field/2/last.txt", headers={"User-Agent": f"{APP}/{__version__}"}
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            text = r.read().decode().strip()
        return text if parse_hex(text) else DEFAULT_COLOR
    except OSError:
        return DEFAULT_COLOR


def shown(path: Path) -> str:
    """A path for the screen, with the home folder as ~."""
    try:
        return str(Path("~") / path.resolve().relative_to(Path.home().resolve()))
    except ValueError:
        return str(path)


def swatch(hex_text: str) -> str:
    return f"[on {hex_text}]    [/] {hex_text}"


def order_from_seen(seen: list[str]) -> str:
    """The strip's color order from what someone saw on lights meant to be red, green, blue.

    Sent as r, g, b, byte k lights the strip's k-th color, so the order is just the initials seen.
    """
    order = "".join(c[0] for c in seen)
    if order not in rules.ORDERS:
        raise ValueError("each of red, green and blue should appear once")
    return order


def secrets_file(ssid: str, password: str) -> bytes:
    return f"WIFI_SSID = {ssid!r}\nWIFI_PASSWORD = {password!r}\n".encode()


def read_ssid(b: Board) -> str | None:
    data = b.read("secrets.py")
    if not data:
        return None
    for line in data.decode(errors="replace").splitlines():
        if line.strip().startswith("WIFI_SSID"):
            try:
                return ast.literal_eval(line.split("=", 1)[1].strip())
            except (ValueError, SyntaxError):
                return None
    return None


def read_config(b: Board) -> dict:
    data = b.read("config.json")
    try:
        return rules.clean(json.loads(data)) if data else dict(rules.DEFAULTS)
    except ValueError:
        return dict(rules.DEFAULTS)


def write_config(b: Board, cfg: dict) -> None:
    b.write("config.json", rules.dumps(cfg).encode())


def pick_port(port: str | None) -> str:
    if port:
        return port
    ports = boards.find_ports()
    if ports:
        return ports[0]
    if firmware.boot_drives():
        raise Stop(
            "The board is in bootloader mode (a drive called RPI-RP2 or RP2350 is open). "
            f"Run [bold]{APP} flash[/] to put firmware on it."
        )
    say("Plug in your Plasma board with a USB cable that carries data (some only charge)...")
    found = boards.wait_for_port(120)
    if not found:
        raise Stop("No board found. Try another cable or USB port.")
    return found


def show_info(info: Info, port: str) -> None:
    t = Table(show_header=False, box=None, padding=(0, 2))
    t.add_row("Board", info.name)
    t.add_row("Port", port)
    fw = f"MicroPython {info.micropython}"
    if info.firmware_date:
        fw += f", built {info.firmware_date}"
    t.add_row("Firmware", fw)
    t.add_row("CheerLights program", "installed" if info.has_program else "not installed")
    console.print(t)


# --- backup


def list_all_files(b: Board) -> list[str]:
    code = """
import os
def _walk(d):
    out = []
    for e in os.ilistdir(d):
        p = (d.rstrip('/') + '/' + e[0]) if d != '/' else '/' + e[0]
        out += _walk(p) if e[1] & 0x4000 else [p]
    return out
print(repr(_walk('/')))
"""
    return ast.literal_eval(b.run(code).strip())


def backup(b: Board, folder: Path | None = None) -> Path | None:
    files = list_all_files(b)
    if not files:
        return None
    if folder is None:
        stamp = datetime.now().strftime("%Y-%m-%d %H%M%S")
        folder = Path(platformdirs.user_documents_dir()) / "CheerLights Plasma backups" / stamp
    for path in files:
        data = b.read(path)
        if data is None:
            continue
        dest = folder / path.lstrip("/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return folder


# --- firmware


def board_build(info: Info) -> str:
    if info.build in boards.WIRELESS_BUILDS:
        return info.build
    if info.build in boards.BOARD_NAMES:
        raise Stop(
            f"The {info.name} has no Wi-Fi, so it cannot follow CheerLights. Use a Plasma Stick 2040 W or a Plasma 2350 W."
        )
    guess = "plasma_2350_w" if "RP2350" in info.machine else "plasma_stick_2040_w"
    say(f"This board runs older firmware that does not say which board it is ([italic]{info.machine}[/]).")
    choice = Prompt.ask(
        "Which board is it? 1 Plasma Stick 2040 W, 2 Plasma 2350 W",
        choices=["1", "2"],
        default="1" if guess == "plasma_stick_2040_w" else "2",
    )
    return "plasma_stick_2040_w" if choice == "1" else "plasma_2350_w"


def update_firmware(port: str, build: str, release: firmware.Release | None = None) -> str:
    """Download, check, and flash Pimoroni's firmware; returns the board's port afterwards."""
    release = release or firmware.latest_release()
    asset = release.asset_for(build)
    with working(f"Downloading {asset['name']}..."):
        path = firmware.download(asset, Path(platformdirs.user_cache_dir(APP)))
    say(f"Downloaded and checked against GitHub's checksum: {path.name}")
    drives = firmware.boot_drives()
    if not drives:
        with Board(port) as b:
            b.bootloader()
        with working("Restarting the board into its bootloader..."):
            end = time.monotonic() + 20
            while not drives and time.monotonic() < end:
                time.sleep(0.5)
                drives = firmware.boot_drives()
    if not drives:
        say(
            "The board did not open its bootloader drive. Hold the [bold]BOOT[/] button, tap [bold]RESET[/], then let go of BOOT."
        )
        with working("Waiting for the RPI-RP2 or RP2350 drive..."):
            end = time.monotonic() + 120
            while not drives and time.monotonic() < end:
                time.sleep(0.5)
                drives = firmware.boot_drives()
        if not drives:
            raise Stop("No bootloader drive appeared.")
    with working(f"Copying the firmware to {drives[0]}..."):
        firmware.flash(path, drives[0])
        new_port = boards.wait_for_port(60)
    if not new_port:
        raise Stop("The board did not come back after the update. Unplug it, plug it back in, and run setup again.")
    time.sleep(1)
    say(f"Firmware {release.tag} is on the board.")
    return new_port


# --- Wi-Fi

SCAN_CODE = """
import network
w = network.WLAN(network.STA_IF)
w.active(True)
nets = {}
for n in w.scan():
    try:
        name = n[0].decode()
    except Exception:
        continue
    if name and (name not in nets or n[3] > nets[name]):
        nets[name] = n[3]
print(repr(sorted(nets.items(), key=lambda x: -x[1])))
"""

TEST_CODE = """
import network, time
w = network.WLAN(network.STA_IF)
w.active(True)
w.disconnect()
w.connect(%r, %r)
bad = (network.STAT_WRONG_PASSWORD, network.STAT_NO_AP_FOUND, network.STAT_CONNECT_FAIL)
# a failure only counts once it lasts 5 seconds: the chip reports one for a moment while joining
bad_since = None
for i in range(40):
    if w.isconnected():
        break
    if w.status() in bad:
        bad_since = time.ticks_ms() if bad_since is None else bad_since
        if time.ticks_diff(time.ticks_ms(), bad_since) >= 5000:
            break
    else:
        bad_since = None
    time.sleep(0.5)
ok = w.isconnected()
print(repr((ok, w.status(), w.ifconfig()[0] if ok else None)))
w.disconnect()
"""

WIFI_PROBLEMS = {
    -3: "the password was not accepted",
    -2: "the board could not see that network",
    -1: "the connection failed",
}


def signal_word(rssi: int) -> str:
    """How strong a network's signal is, in a word: block-element bars are missing from Consolas."""
    if rssi >= -60:
        return "strong signal"
    if rssi >= -70:
        return "good signal"
    if rssi >= -80:
        return "fair signal"
    return "weak signal"


def choose_network(b: Board) -> str:
    with working("Looking for Wi-Fi networks from the board..."):
        try:
            nets = ast.literal_eval(b.run(SCAN_CODE).strip())
        except (BoardError, ValueError, SyntaxError):
            nets = []
    if nets:
        say("Networks the board can see (it only uses 2.4 GHz Wi-Fi):")
        for i, (name, rssi) in enumerate(nets[:15], 1):
            say(f"  {i:>2}  {name}  [grey50]{signal_word(rssi)}[/]")
        answer = Prompt.ask("Pick a number, or type a network name", default="1")
        if answer.isdigit() and 1 <= int(answer) <= len(nets[:15]):
            return nets[int(answer) - 1][0]
        return answer
    return Prompt.ask("Wi-Fi network name (2.4 GHz)")


def can_hide_typing() -> bool:
    """False in a Windows terminal that is not a console, like Git Bash's own window (mintty):
    there, getpass writes its prompt to a hidden console and waits for keys that never come."""
    return sys.platform != "win32" or sys.stdin.isatty()


def check_hidden_typing() -> None:
    if not can_hide_typing():
        raise Stop(
            "This terminal cannot hide a password as you type it (Git Bash's own window cannot). "
            "Run the command again in PowerShell, Windows Terminal, or the VS Code terminal."
        )


def setup_wifi(b: Board, ask_keep: bool = True) -> None:
    ssid_now = read_ssid(b)
    if (
        ssid_now
        and ask_keep
        and Confirm.ask(f"The board is set up for Wi-Fi [bold]{ssid_now}[/]. Keep it?", default=True)
    ):
        return
    check_hidden_typing()
    while True:
        ssid = choose_network(b)
        password = getpass.getpass(f"Password for {ssid} (hidden as you type): ")
        b.fresh()
        with working(f"Testing {ssid} from the board..."):
            ok, status, ip = ast.literal_eval(b.run(TEST_CODE % (ssid, password)).strip())
        if ok:
            b.write("secrets.py", secrets_file(ssid, password))
            say(f"Connected to {ssid} (the board got {ip}). Saved on the board in secrets.py.")
            return
        problem = WIFI_PROBLEMS.get(status, f"it did not connect (status {status})")
        say(f"[bold red]That did not work:[/] {problem}.")
        if not Confirm.ask("Try again?", default=True):
            if Confirm.ask("Save these settings anyway?", default=False):
                b.write("secrets.py", secrets_file(ssid, password))
            return


# --- the lights


def show_pattern(b: Board, kind: str, **values) -> None:
    b.fresh()
    args = ", ".join(f"{k}={v!r}" for k, v in values.items())
    b.run(f"import app\napp.pattern({kind!r}, {args})")


def setup_count(b: Board, cfg: dict) -> None:
    leds = IntPrompt.ask("How many lights are on your string?", default=cfg["leds"])
    while True:
        try:
            leds = rules.check("leds", leds)
        except ValueError as e:
            say(str(e))
            leds = IntPrompt.ask("How many lights are on your string?", default=cfg["leds"])
            continue
        show_pattern(b, "count", leds=leds, color_order="rgb", brightness=60)
        say(f"Lights 1 to {leds} are on, and light {leds} is [red]red[/].")
        if Confirm.ask("Is the red light the last one on the string, with every light before it on?", default=True):
            cfg["leds"] = leds
            return
        say("If lights past the red one are dark, the number is too small; if the red light is missing, it is too big.")
        leds = IntPrompt.ask("How many lights are on your string?", default=leds)


def setup_order(b: Board, cfg: dict) -> None:
    show_pattern(b, "order", leds=cfg["leds"], color_order="rgb", brightness=60)
    say("The first three lights are on. Name their colors in order, using r, g and b.")
    while True:
        answer = Prompt.ask("What do you see (rgb if they look red, green, blue)", default="rgb").strip().lower()
        try:
            cfg["color_order"] = order_from_seen([COLOR_NAMES.get(c, c) for c in answer])
            break
        except ValueError:
            say("Type three letters with r, g and b once each, like rgb or grb.")
    if cfg["color_order"] != "rgb":
        show_pattern(b, "order", leds=cfg["leds"], color_order=cfg["color_order"], brightness=60)
        say(
            f"Your string takes its colors in {cfg['color_order'].upper()} order. They should read red, green, blue now."
        )


def preview(b: Board, effect: str, color: str, cfg: dict) -> None:
    b.start(
        f"import app\napp.preview({effect!r}, {color!r}, brightness={cfg['brightness']}, speed={cfg['speed']}, "
        f"leds={cfg['leds']}, color_order={cfg['color_order']!r})"
    )


def setup_brightness(b: Board, cfg: dict, color: str) -> None:
    while True:
        preview(b, "solid", color, cfg)
        value = Prompt.ask(
            f"Brightness from 1 to 100 (now {cfg['brightness']}; press Enter to keep it)",
            default=str(cfg["brightness"]),
        )
        try:
            new = rules.check("brightness", value)
        except ValueError as e:
            say(str(e))
            continue
        b.stop()
        if new == cfg["brightness"]:
            return
        cfg["brightness"] = new


def list_effects() -> None:
    for i, (name, about) in enumerate(rules.EFFECTS.items(), 1):
        say(f"  {i}  [bold]{name:<8}[/] {about}")


def setup_effect(b: Board, cfg: dict, color: str) -> None:
    names = list(rules.EFFECTS)
    say("Pick an effect to see it on your lights. Press Enter to keep the one showing.")
    list_effects()
    showing = cfg["effect"]
    preview(b, showing, color, cfg)
    while True:
        answer = Prompt.ask(f"Effect (showing [bold]{showing}[/])", default="").strip().lower()
        if not answer:
            break
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            answer = names[int(answer) - 1]
        if answer not in rules.EFFECTS:
            say("Type a number from the list or an effect's name.")
            continue
        b.stop()
        showing = answer
        preview(b, showing, color, cfg)
    b.stop()
    cfg["effect"] = showing
    speed = Prompt.ask("Speed from 1 (slow) to 10 (fast)", default=str(cfg["speed"]))
    try:
        cfg["speed"] = rules.check("speed", speed)
    except ValueError as e:
        say(f"{e}; keeping {cfg['speed']}")


# --- running it


def run_and_watch(port: str, seconds: float = 60) -> str | None:
    """Restart the program and show its log until it shows a color; returns that color."""
    found: list[str] = []

    def on_line(line: str) -> bool:
        if line.startswith("[cheerlights]"):
            text = line[len("[cheerlights]") :].strip()
            console.print(f"  [grey50]{text}[/]")
            if text.startswith("color #"):
                found.append(text.split()[1])
                return True
            if text.startswith("Wi-Fi failed: wrong password"):
                return True
        elif "Traceback" in line or "Error" in line:
            console.print(f"  [red]{line}[/]")
        return False

    boards.watch(port, seconds, on_line, restart=True)
    return found[0] if found else None


def finish(port: str) -> None:
    step("Starting CheerLights")
    color = run_and_watch(port)
    console.print()
    if color:
        say(f"Your lights are showing the current CheerLights color: {swatch(color)}")
        say("They change the moment anyone sets a new color. Try it:")
        say("  - on Discord: type /cheerlights in the CheerLights server, choose Set Color, and pick a color")
        say("  - on Bluesky: post #cheerlights with a color, like #cheerlights red")
        say(
            f"\nChange the effect or brightness any time with [bold]{APP} set[/], for example [bold]{APP} set effect twinkle[/]."
        )
    else:
        say(
            "The board did not show a color within a minute. Watch what it is doing with "
            f"[bold]{APP} logs[/], or run [bold]{APP} wifi[/] to check the Wi-Fi settings."
        )


def setup(port: str | None) -> None:
    console.print(f"[bold]CheerLights for Pimoroni Plasma[/] {__version__}")
    say("This sets up your board to show the CheerLights color, the color everyone shares.")

    step("1. Find the board")
    port = pick_port(port)
    with Board(port) as b:
        info = b.info()
    show_info(info, port)

    step("2. Firmware")
    build = board_build(info)
    release = firmware.latest_release()
    if info.ready and not firmware.is_outdated(info.firmware_date, release):
        say(f"Up to date with Pimoroni's latest ({release.tag}, {release.published}).")
    else:
        why = "needs" if not info.ready else "can update to"
        say(f"The board {why} Pimoroni's Plasma firmware {release.tag} ({release.published}).")
        if not info.ready or Confirm.ask("Update it now?", default=True):
            if info.files and not info.has_program:
                with Board(port) as b:
                    folder = backup(b)
                if folder:
                    say(f"Backed up the board's files to [bold]{shown(folder)}[/].")
                    say("The backup can include an old Wi-Fi password.")
            port = update_firmware(port, build, release)
            with Board(port) as b:
                info = b.info()
            if not info.ready:
                raise Stop(
                    "The board still does not report Pimoroni's Plasma firmware. Unplug it, plug it back in, and run setup again."
                )

    with Board(port) as b:
        step("3. Install the CheerLights program")
        changed = b.install_program()
        say("Installed." if changed else "Already installed and up to date.")
        cfg = read_config(b)

        step("4. Wi-Fi")
        setup_wifi(b)

        step("5. Your lights")
        setup_count(b, cfg)
        setup_order(b, cfg)
        color = current_color()
        say(f"Previews use the current CheerLights color, {swatch(color)}.")
        setup_brightness(b, cfg, color)

        step("6. Effect")
        setup_effect(b, cfg, color)
        write_config(b, cfg)
        say("Saved: " + ", ".join(f"{k} {cfg[k]}" for k in ("leds", "brightness", "effect", "speed", "color_order")))
    finish(port)


# --- the other commands


def status(port: str | None) -> None:
    port = pick_port(port)
    with Board(port) as b:
        info = b.info()
        show_info(info, port)
        if info.has_program:
            cfg = read_config(b)
            say(f"Wi-Fi: {read_ssid(b) or 'not set'}")
            say("Settings: " + ", ".join(f"{k} {v}" for k, v in cfg.items()))
    if info.ready:
        release = firmware.latest_release()
        if firmware.is_outdated(info.firmware_date, release):
            say(
                f"Pimoroni has newer firmware: {release.tag} ({release.published}). Run [bold]{APP} flash[/] to update."
            )
    run_and_watch(port, 30)


def set_values(port: str | None, pairs: list[str]) -> None:
    if not pairs or len(pairs) % 2:
        raise Stop(f"Give settings as name and value pairs, like: {APP} set effect sparkle brightness 40")
    changes = {}
    for key, value in zip(pairs[::2], pairs[1::2], strict=True):
        key = key.replace("-", "_")
        try:
            changes[key] = rules.check(key, value)
        except ValueError as e:
            raise Stop(str(e)) from e
    port = pick_port(port)
    with Board(port) as b:
        if not b.info().has_program:
            raise Stop(f"The CheerLights program is not on this board yet. Run [bold]{APP} setup[/] first.")
        if b.install_program():
            say("Updated the CheerLights program on the board to this version.")
        cfg = read_config(b)
        cfg.update(changes)
        write_config(b, cfg)
    say("Set " + ", ".join(f"{k} {v}" for k, v in changes.items()) + ". Restarting...")
    run_and_watch(port, 45)


def preview_command(port: str | None, effect: str | None, color: str | None) -> None:
    port = pick_port(port)
    color = color or current_color()
    if not parse_hex(color):
        raise Stop("Give the color as #rrggbb, like #ff0000.")
    names = [effect] if effect else list(rules.EFFECTS)
    for name in names:
        if name not in rules.EFFECTS:
            raise Stop(f"No effect called {name}. Effects: {', '.join(rules.EFFECTS)}")
    with Board(port) as b:
        b.install_program()
        cfg = read_config(b)
        try:
            for k, name in enumerate(names):
                say(f"[bold]{name}[/]: {rules.EFFECTS[name]}")
                preview(b, name, color, cfg)
                last = k == len(names) - 1
                Prompt.ask(
                    "Press Enter to stop" if last else "Press Enter for the next one", default="", show_default=False
                )
                b.stop()
        except KeyboardInterrupt:
            b.stop()
    say("Back to CheerLights...")
    run_and_watch(port, 45)


def wifi(port: str | None) -> None:
    port = pick_port(port)
    with Board(port) as b:
        setup_wifi(b, ask_keep=False)
        has_program = b.info().has_program
    if has_program:
        run_and_watch(port, 60)
    else:
        say(f"The CheerLights program is not on this board. Run [bold]{APP}[/] to install it on a Plasma board.")


def flash_command(port: str | None, force: bool) -> None:
    port_found = boards.find_ports()
    if not port_found and firmware.boot_drives():
        build = (
            "plasma_2350_w"
            if Prompt.ask("Which board? 1 Plasma Stick 2040 W, 2 Plasma 2350 W", choices=["1", "2"], default="1") == "2"
            else "plasma_stick_2040_w"
        )
        release = firmware.latest_release()
        asset = release.asset_for(build)
        path = firmware.download(asset, Path(platformdirs.user_cache_dir(APP)))
        firmware.flash(path, firmware.boot_drives()[0])
        say(f"Firmware {release.tag} copied. The board restarts on its own.")
        return
    port = pick_port(port)
    with Board(port) as b:
        info = b.info()
    show_info(info, port)
    build = board_build(info)
    release = firmware.latest_release()
    if info.ready and not firmware.is_outdated(info.firmware_date, release) and not force:
        say(f"Already on Pimoroni's latest ({release.tag}). Use --force to flash it again.")
        return
    if info.files and not info.has_program:
        with Board(port) as b:
            folder = backup(b)
        if folder:
            say(f"Backed up the board's files to [bold]{shown(folder)}[/].")
    update_firmware(port, build, release)


def backup_command(port: str | None, folder: str | None) -> None:
    port = pick_port(port)
    with Board(port) as b:
        where = backup(b, Path(folder) if folder else None)
    say(
        f"Backed up to [bold]{shown(where)}[/] (secrets.py holds your Wi-Fi password)."
        if where
        else "The board has no files."
    )


def logs(port: str | None) -> None:
    port = pick_port(port)
    say("Showing what the board says. Press Ctrl+C to stop (the lights keep running).")

    def show(line: str) -> bool:
        console.print(line, markup=False)
        return False

    with contextlib.suppress(KeyboardInterrupt):
        boards.watch(port, 10**9, show)
