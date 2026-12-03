# CheerLights for Pimoroni Plasma

Turn a Pimoroni Plasma Stick 2040 W (Raspberry Pi Pico W on board) or Plasma 2350 W and its NeoPixel LED string lights into a [CheerLights](https://cheerlights.com/) display, from a terminal.

<img src="https://raw.githubusercontent.com/cheerlights/cheerlights-plasma/main/docs/images/gift-box.jpg" width="420" alt="A galvanized metal gift box with a green corrugated bow, lit purple from inside through rows of slots by an LED string, with the Plasma Stick 2040 W that drives it on a USB cable in front">

[![PyPI](https://img.shields.io/pypi/v/cheerlights-plasma)](https://pypi.org/project/cheerlights-plasma/)
[![CI](https://github.com/cheerlights/cheerlights-plasma/actions/workflows/ci.yml/badge.svg)](https://github.com/cheerlights/cheerlights-plasma/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/cheerlights/cheerlights-plasma/blob/main/LICENSE)

## What you need

- A Plasma Stick 2040 W or Plasma 2350 W with a WS2812 (NeoPixel) LED string connected.
- A USB cable that carries data.
- 2.4 GHz Wi-Fi, without a sign-in page.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) on Windows, macOS, or Linux.

## Set up your lights

Plug the board into your computer and run:

```bash
uvx cheerlights-plasma
```

<img src="https://raw.githubusercontent.com/cheerlights/cheerlights-plasma/main/docs/images/setup.png" width="720" alt="The setup in a terminal: step 1 finds a Plasma Stick 2040 W on COM11 with older firmware and no CheerLights program, step 2 backs up the board and updates it to Pimoroni's firmware v1.1.0, and step 3 installs the CheerLights program">

The setup takes you through six steps:

1. It finds the board on USB.
2. It puts Pimoroni's latest Plasma firmware on the board, if the board needs it.
3. It installs the CheerLights program.
4. It lists the Wi-Fi networks the board can see, asks for the password, and tests it from the board.
5. It lights your string to check how many lights it has and which order it takes its colors in, then lets you set the brightness.
6. It shows each effect on your lights so you can pick one.

When it finishes, your lights show the current CheerLights color and change the moment anyone sets a new one.
Run it again any time to change anything; each step keeps what is already set.

## Change the color

Anyone can change the color for every CheerLights display:

- On Discord, type `/cheerlights` in the [CheerLights server](https://cheerlights.com/discord), choose Set Color, and pick a color.
- On Bluesky, post `#cheerlights` with a color, like `#cheerlights red`.

## Change your settings

Change one or more settings, and the lights restart with them:

```bash
uvx cheerlights-plasma set effect twinkle
uvx cheerlights-plasma set brightness 30 speed 7
```

The effects are `solid`, `breathe`, `sparkle`, `twinkle`, `chase`, `comet`, `ripple`, and `history`, which shows the latest colors side by side.
See them all on your lights, one at a time:

```bash
uvx cheerlights-plasma preview
```

Other commands:

- `uvx cheerlights-plasma wifi` changes the Wi-Fi network or password.
- `uvx cheerlights-plasma status` shows the board, its settings, and what it is doing.
- `uvx cheerlights-plasma logs` shows what the board is doing as it happens.
- `uvx cheerlights-plasma flash` updates the board to Pimoroni's latest firmware.
- `uvx cheerlights-plasma backup` copies the files on the board to your computer.

## Documentation

- [Commands and settings](https://github.com/cheerlights/cheerlights-plasma/blob/main/docs/commands.md): every command, setting, and effect, and the files on the board.
- [Troubleshooting](https://github.com/cheerlights/cheerlights-plasma/blob/main/docs/troubleshooting.md): no board found, Wi-Fi problems, wrong colors, and the bootloader.
- [How it works](https://github.com/cheerlights/cheerlights-plasma/blob/main/docs/how-it-works.md): where the color comes from, Wi-Fi, and drawing the effects.

## Development

```bash
uv sync
uv run pytest
uv run cheerlights-plasma
```

## License

MIT. See [LICENSE](https://github.com/cheerlights/cheerlights-plasma/blob/main/LICENSE).
The firmware it installs is Pimoroni's, from [pimoroni/plasma](https://github.com/pimoroni/plasma), under its own license.
