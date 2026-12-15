# Starts the program again after something on a computer stops it over USB.
#
# Ctrl-C (byte 3) stops a MicroPython program, and some software sends bytes like it to every serial
# port while it looks for a device of its own. The program then stays stopped, with its last frame still on the lights.
# A timer goes on running when the program stops, so it can tell, and restart the board.
#
# It leaves the board alone once code on the board has imported a module or assigned a name, which a stray
# Ctrl-C never does. Someone at the REPL who has done neither sees a warning first, and watch.stop() keeps
# the board stopped. A soft reset, as the setup tool does, ends the timer.
import time

import machine

import __main__

CHECK_MS = 10000
STOPPED_MS = 120000  # longer than any wait for the network, which also holds up the frames
WARN_MS = STOPPED_MS - 30000

frames = 0  # the program adds 1 for every frame it draws

_seen = 0
_since = 0  # when frames was last seen to change
_warned = False
_names = ()
_timer = None  # kept here so it is not cleaned up


def start():
    """main.py calls this before it loads anything else, so a stop during loading counts too."""
    global _seen, _since, _warned, _names, _timer
    _seen = frames
    _since = time.ticks_ms()
    _warned = False
    _names = set(__main__.__dict__)
    _names.add("app")  # main.py's next import
    _timer = machine.Timer(period=CHECK_MS, callback=_check)


def stop():
    """Keep the program stopped until the next reset: for someone working at the board's REPL."""
    global _timer
    if _timer is not None:
        _timer.deinit()
        _timer = None
        print("The board stays stopped until it is reset.")


def _check(_):
    global _seen, _since, _warned
    now = time.ticks_ms()
    if frames != _seen:
        _seen = frames
        _since = now
        _warned = False
        return
    stopped = time.ticks_diff(now, _since)
    if stopped < WARN_MS or set(__main__.__dict__) - _names:
        return
    if stopped >= STOPPED_MS:
        machine.reset()
    elif not _warned:
        _warned = True
        print("\nThe CheerLights program stopped. The board restarts it in 30 seconds; watch.stop() keeps it stopped.")
