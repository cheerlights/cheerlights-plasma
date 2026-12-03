# Commands and settings

Every command finds the board on its own.
Add `--port COM11` (Windows) or `--port /dev/ttyACM0` (Linux, macOS) before the command when more than one board is plugged in.

## Commands

| Command | What it does |
|---|---|
| `cheerlights-plasma` or `cheerlights-plasma setup` | The guided setup: firmware, the program, Wi-Fi, how many lights, color order, brightness, effect, then it starts the lights and waits for the first color. Safe to run again; each step keeps what is already set unless you change it. |
| `cheerlights-plasma status` | The board, its firmware, the Wi-Fi network name, the settings, whether Pimoroni has newer firmware, then 30 seconds of the board's log. |
| `cheerlights-plasma set <name> <value> ...` | Changes one or more settings, updates the program on the board if the tool is newer, and restarts the lights. `set` alone lists the settings. |
| `cheerlights-plasma effects` | Lists the effects. |
| `cheerlights-plasma preview [effect] [--color #rrggbb]` | Shows each effect on your lights, one at a time, pressing Enter between them; with an effect name, only that one. Uses the current CheerLights color unless `--color` is given. The lights go back to CheerLights afterwards. |
| `cheerlights-plasma wifi` | Picks a network from the ones the board can see, asks for the password (hidden), tests it from the board, and saves it. |
| `cheerlights-plasma flash [--force]` | Puts Pimoroni's latest Plasma firmware on the board. Skips it when the board is already up to date unless `--force` is given. Also works on a board already showing its bootloader drive. |
| `cheerlights-plasma backup [folder]` | Copies every file on the board to the computer. Without a folder it makes a dated one in `Documents/CheerLights Plasma backups`. |
| `cheerlights-plasma logs` | Shows what the board prints, live. Ctrl+C stops watching; the lights keep running. |

## Settings

Settings live on the board in `config.json`.
Change them with `set`, for example `cheerlights-plasma set effect comet speed 7`.

| Setting | Values | Default | What it does |
|---|---|---|---|
| `effect` | `solid`, `breathe`, `sparkle`, `twinkle`, `chase`, `comet`, `ripple`, `history` | `solid` | How the color is shown; see below. |
| `brightness` | 1 to 100 | 50 | Percent of full brightness for every light. |
| `speed` | 1 to 10 | 5 | How fast effects move. 1 is a third of the default speed and 10 is four times it. |
| `leds` | 1 to 1000 | 50 | How many lights are on the string. |
| `color_order` | `rgb`, `rbg`, `grb`, `gbr`, `brg`, `bgr` | `rgb` | The order the string expects red, green, and blue. Pimoroni's LED strings take `rgb`; many other WS2812 strips take `grb`. |
| `transition` | `fade`, `wipe` | `fade` | How a new color arrives: the old color fades into the new one, or the new color sweeps down the string. |
| `history` | 1 to 50 | 10 | How many recent colors the `history` effect shows. |

## Effects

| Effect | What you see |
|---|---|
| `solid` | The whole string in the current color. |
| `breathe` | The color fades down to about an eighth and back up, every 5 seconds at speed 5. |
| `sparkle` | The color at 30%, with sparks that flash toward white and fade. |
| `twinkle` | Each light fades in and out on its own timing. |
| `chase` | Bands of 3 lights, 8 apart, run along the string. |
| `comet` | A bright head with a fading tail runs from the start of the string to the end. |
| `ripple` | Rings of color spread out from random spots and fade. |
| `history` | The latest CheerLights colors side by side, newest at the start of the string. Each new color slides in and pushes the others along. |

## Files on the board

| File | Written by | Holds |
|---|---|---|
| `main.py`, `app.py`, `effects.py`, `feed.py`, `mqtt.py`, `colors.py`, `settings.py` | `setup`, `set`, `preview` | The program. |
| `config.json` | `setup`, `set` | The settings above. |
| `secrets.py` | `setup`, `wifi` | `WIFI_SSID` and `WIFI_PASSWORD`, in the same format Pimoroni's own examples read. |

The tool never deletes files it did not write.
