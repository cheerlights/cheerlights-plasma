"""cheerlights-plasma: set up a Pimoroni Plasma board as a CheerLights display, from a terminal."""

from __future__ import annotations

import argparse
import sys

from . import __version__, wizard
from .board import BoardError
from .device import settings as rules
from .firmware import FirmwareError

EPILOG = """examples:
  cheerlights-plasma                      guided setup, start to finish
  cheerlights-plasma set effect twinkle   change one setting
  cheerlights-plasma set brightness 30 speed 7
  cheerlights-plasma preview              see every effect on your lights
  cheerlights-plasma logs                 watch what the board is doing
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cheerlights-plasma",
        description="Set up a Pimoroni Plasma Stick 2040 W or Plasma 2350 W to show the CheerLights color.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--port", help="the board's serial port, like COM11 or /dev/ttyACM0 (found on its own if left out)")
    sub = p.add_subparsers(dest="command", metavar="command")
    sub.add_parser("setup", help="guided setup: firmware, Wi-Fi, your lights, an effect (the default)")
    sub.add_parser("status", help="show the board, its settings, and what it is doing")
    s = sub.add_parser("set", help="change settings, like: set effect sparkle brightness 40")
    s.add_argument("pairs", nargs="*", metavar="name value")
    sub.add_parser("effects", help="list the effects")
    pv = sub.add_parser("preview", help="show effects on your lights, one after another")
    pv.add_argument("effect", nargs="?", help="just this effect")
    pv.add_argument("--color", help="preview in this color (#rrggbb) instead of the current CheerLights color")
    sub.add_parser("wifi", help="change the Wi-Fi network or password")
    f = sub.add_parser("flash", help="put Pimoroni's latest Plasma firmware on the board")
    f.add_argument("--force", action="store_true", help="flash even if it is already up to date")
    bk = sub.add_parser("backup", help="copy every file on the board to this computer")
    bk.add_argument("folder", nargs="?", help="where to put them (a new dated folder in Documents if left out)")
    sub.add_parser("logs", help="watch what the board is doing (Ctrl+C to stop)")
    return p


def show_settings_help() -> None:
    wizard.say("Settings:")
    wizard.say("  effect       " + ", ".join(rules.EFFECTS))
    wizard.say("  brightness   1 to 100")
    wizard.say("  speed        1 (slow) to 10 (fast)")
    wizard.say("  leds         how many lights are on the string")
    wizard.say("  color_order  " + ", ".join(rules.ORDERS) + " (if red shows as green, try grb)")
    wizard.say("  transition   " + ", ".join(f"{k} ({v})" for k, v in rules.TRANSITIONS.items()))
    wizard.say("  history      how many recent colors the history effect shows, 1 to 50")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        match args.command:
            case None | "setup":
                wizard.setup(args.port)
            case "status":
                wizard.status(args.port)
            case "set":
                if not args.pairs:
                    show_settings_help()
                    return 0
                wizard.set_values(args.port, args.pairs)
            case "effects":
                wizard.list_effects()
            case "preview":
                wizard.preview_command(args.port, args.effect, args.color)
            case "wifi":
                wizard.wifi(args.port)
            case "flash":
                wizard.flash_command(args.port, args.force)
            case "backup":
                wizard.backup_command(args.port, args.folder)
            case "logs":
                wizard.logs(args.port)
    except KeyboardInterrupt:
        wizard.say("\nStopped.")
        return 130
    except EOFError:
        wizard.say("\nStopped: the setup needs answers typed in a terminal.")
        return 1
    except (wizard.Stop, BoardError, FirmwareError) as e:
        wizard.console.print(f"[bold red]Stopped:[/] {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
