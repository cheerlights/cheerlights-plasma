# How it works

## Getting the color

The program on the board gets the CheerLights color three ways.

1. At start, it reads the last colors from ThingSpeak channel 1417 over HTTP (`/feeds.json?results=10`), so the lights show the current color, and the `history` effect has colors to show, within a few seconds of joining Wi-Fi.
2. Then it subscribes to `cheerlightsRGB` on `mqtt.cheerlights.com` port 1883.
   The broker keeps the latest color and sends it at once; after that, every new color arrives the moment someone sets it.
3. While MQTT cannot be reached, it checks ThingSpeak's latest entry every 60 seconds, and keeps trying MQTT with a wait that grows to 30 seconds.

The MQTT client is a subscribe-only MQTT 3.1.1 client written for this program (`mqtt.py` builds and reads the packets, `feed.py` runs the connection).
It pings the broker every 30 seconds and treats 75 seconds with nothing back as a dead connection, so a connection that dies without closing does not leave the lights on an old color.
It reads without blocking, so the animation keeps running while it waits for a message.

## Wi-Fi

The board joins the network in `secrets.py` and turns Wi-Fi power saving off, which keeps the MQTT connection steadier.
The Wi-Fi chip can report a failure, even a wrong password, for a moment while it is still joining, so a failure only counts once it has lasted 5 seconds.
After a failure the program tries again after 1 second, doubling the wait up to 2 minutes.
The first try after power-up can fail and the next one work, so the lights keep looking for the color at first, and show a slow dim red pulse only once joining has failed for a minute.
The setup tool tests a new password from the board before saving it, with the same 5-second rule.

## Drawing the lights

About 30 times a second, the effect works out a level for each light (how bright the color is there) and, for `sparkle` and `comet`, how far it is pushed toward white.
The color and the brightness are applied last, so a fade between two colors is one pass with the in-between color.
The `history` effect picks one of its colors for each light instead.
The busiest loops are compiled with MicroPython's native code emitter (`@micropython.native`).

Time to work out and send one frame, on a Plasma Stick 2040 W with Pimoroni firmware v1.1.0 (MicroPython 1.27.0), measured 2026-12-02 over 20 frames each:

| Effect | 50 lights | 50 lights, during a wipe | 150 lights | 150 lights, during a wipe |
|---|---|---|---|---|
| `solid` | 4.5 ms | 10.9 ms | 13.1 ms | 31.0 ms |
| `breathe` | 5.1 ms | 11.4 ms | 14.3 ms | 32.2 ms |
| `sparkle` | 12.7 ms | 15.1 ms | 36.3 ms | 43.8 ms |
| `twinkle` | 9.0 ms | 15.1 ms | 25.9 ms | 43.5 ms |
| `chase` | 8.4 ms | 14.5 ms | 24.2 ms | 42.3 ms |
| `comet` | 12.0 ms | 14.3 ms | 33.6 ms | 40.7 ms |
| `ripple` | 10.2 ms | 13.7 ms | 23.3 ms | 36.1 ms |
| `history` | 4.1 ms | (no wipe) | 10.4 ms | (no wipe) |

A frame is due every 33 ms.
A slower frame lowers the frame rate rather than the speed: effects move by the time that has passed.
The Plasma 2350 W was not measured.

## Restarting after a stray Ctrl-C

Ctrl-C (byte 3 over USB serial) stops a MicroPython program, and the lights keep their last frame.
A timer in `watch.py` starts before the rest of the program loads.
It checks every 10 seconds whether a new frame has been drawn.
After 2 minutes with no new frame, it restarts the board with `machine.reset()`.
It leaves the board alone once code on the board has imported a module or assigned a name, which a stray Ctrl-C never does.
Someone at the board's REPL who has done neither sees a warning 30 seconds before the restart, and `watch.stop()` keeps the board stopped until its next reset.
A soft reset, which the setup tool does each time it connects, ends the timer.

## What setup does to the board

- It reads the board's build name from `sys.implementation._build` (`plasma_stick_2040_w` or `plasma_2350_w`).
  Firmware from before Pimoroni's Plasma releases does not report one, and setup asks which board it is.
- It compares the firmware's build date with Pimoroni's latest release of [pimoroni/plasma](https://github.com/pimoroni/plasma/releases/latest) and offers the update.
  It downloads the plain build, not the `-with-filesystem` one, which erases the board's files, and checks it against the SHA-256 checksum GitHub publishes for the file before copying it.
- Before an update, it backs up the board's files when they are not this program's.
- It restarts the board into its USB bootloader with `machine.bootloader()`, copies the firmware to the drive that appears, and waits for the board to come back.
- It copies only the program files that differ from the ones on the board.
- Previews and test patterns run after a soft reset, so the board never has two LED drivers running at once.
