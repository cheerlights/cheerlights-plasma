# Troubleshooting

`cheerlights-plasma logs` shows what the board is doing; most problems show up there.

## No board found

- Use a USB cable that carries data.
  Many cables only charge.
- Close Thonny, a serial monitor, or anything else using the board's port, then unplug the board and plug it back in.
- On Linux, add yourself to the `dialout` group (`sudo usermod -aG dialout $USER`) and log in again.

## The setup says the Wi-Fi password was not accepted, or the network was not found

- The board only uses 2.4 GHz Wi-Fi.
  If your router gives the 2.4 GHz and 5 GHz bands different names, pick the 2.4 GHz one.
- The network list comes from the board's own scan.
  A network missing from it is out of range for the board, or 5 GHz only.
- Run `cheerlights-plasma wifi` to try again.
  The password is hidden as you type.

## The setup says the terminal cannot hide a password

On Windows, Git Bash's own window cannot hide what you type.
Run the command in PowerShell, Windows Terminal, or the VS Code terminal instead.

## The lights pulse dim red

The board has no Wi-Fi settings, or has not been able to join Wi-Fi for a minute.
`cheerlights-plasma logs` says which; `cheerlights-plasma wifi` fixes either.

## One dim white light sweeps back and forth

The board is joining Wi-Fi or waiting for its first color.
It usually takes a few seconds; if it keeps going, `cheerlights-plasma logs` shows whether ThingSpeak and MQTT can be reached.

## The lights stop moving while the board is plugged into a computer

Some software on a computer sends bytes to every serial port while it looks for a device of its own.
One of those bytes can be Ctrl-C, which stops the program and leaves the lights on their last frame.
The board restarts itself after about two minutes.
To restart it sooner, unplug it and plug it back in.
If it keeps happening, power the board from a USB charger.
See [Restarting after a stray Ctrl-C](how-it-works.md#restarting-after-a-stray-ctrl-c).

## The colors are wrong

When red shows as green, or blue as red, the string expects its colors in a different order.
Run `cheerlights-plasma setup` again: its color order step shows red, green, and blue on the first three lights and works out the order from what you see.
Or set it yourself, for example `cheerlights-plasma set color_order grb`.

## Only part of the string lights up, or the end flickers

Set the number of lights: `cheerlights-plasma set leds 66`.
The setup's count step lights the last light red so you can check.
Flicker at high brightness on a long string can come from the power supply; lower the brightness to test that.

## The board does not open its bootloader drive

`flash` and `setup` restart the board into its bootloader on their own.
If no `RPI-RP2` or `RP2350` drive appears, hold the BOOT button, tap RESET, and let go of BOOT; the tool waits up to 2 minutes for the drive.

## Undo everything

Run `cheerlights-plasma backup` before you start to keep a copy of the board's files.
To go back to Pimoroni's examples, copy the ones you want from [pimoroni/plasma's examples folder](https://github.com/pimoroni/plasma/tree/main/examples) onto the board (with Thonny, or `mpremote cp`), and delete or replace `main.py`, which starts this program.
