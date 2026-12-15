# The CheerLights program: shows the current CheerLights color on the LED string with an effect.
# main.py calls main(). The setup tool also calls preview(), pattern() and off() over USB.
import asyncio
import time

import effects
import plasma
import settings
import watch
from colors import hex_of, parse_hex
from feed import Feed, log

FRAME_MS = 33  # about 30 frames a second
CHANGE_SECONDS = 1.5  # how long a color change takes

ORDERS = {
    "rgb": plasma.COLOR_ORDER_RGB,
    "rbg": plasma.COLOR_ORDER_RBG,
    "grb": plasma.COLOR_ORDER_GRB,
    "gbr": plasma.COLOR_ORDER_GBR,
    "brg": plasma.COLOR_ORDER_BRG,
    "bgr": plasma.COLOR_ORDER_BGR,
}


def speed_factor(speed):
    # 1 is a third as fast as the default 5, and 10 is four times as fast
    return 2 ** ((speed - 5) / 2.5)


def make_strip(cfg):
    strip = plasma.WS2812(cfg["leds"], color_order=ORDERS[cfg["color_order"]])
    strip.start()
    return strip


class Lights:
    def __init__(self, cfg, strip=None):
        self.cfg = cfg
        self.n = cfg["leds"]
        self.strip = strip or make_strip(cfg)
        self.put = self.strip.set_rgb
        self.scale = cfg["brightness"] / 100
        self.speed = speed_factor(cfg["speed"])
        self.wipe = cfg["transition"] == "wipe"
        self.effect = effects.make(cfg["effect"], self.n, cfg["history"])
        self.color = None
        self.old = (0, 0, 0)
        self.changed = None  # ticks_ms when the color last changed
        self.status = lambda: "online"

    def set_color(self, rgb, fresh, history=()):
        e = self.effect
        if not e.uses_color:  # history shows the colors themselves
            if not e.colors:
                e.seed(list(history) or [rgb])
                if e.colors[0] != rgb:
                    e.push(rgb)
            elif fresh or e.colors[0] != rgb:
                e.push(rgb)
        if self.color is not None:
            self.old = self.current()
        self.color = rgb
        self.changed = time.ticks_ms()

    def progress(self):
        if self.changed is None:
            return 1.0
        p = time.ticks_diff(time.ticks_ms(), self.changed) / (CHANGE_SECONDS * 1000)
        return 1.0 if p >= 1 else p

    def current(self):
        # the color on show right now, part way through a fade if one is running
        p = self.progress()
        if self.color is None:
            return (0, 0, 0)
        if p >= 1:
            return self.color
        return effects.blend(self.old, self.color, effects.ease(p))

    def status_frame(self, t, state):
        n, put, s = self.n, self.put, self.scale
        if state == "no-wifi":
            # a slow dim red pulse on the whole string: something needs fixing
            v = int(255 * s * (0.06 + 0.12 * (0.5 - 0.5 * effects.math.cos(effects.TAU * t / 3))))
            for i in range(n):
                put(i, v, 0, 0)
            return
        # one dim white light sweeping back and forth: looking for the color
        span = max(1, n - 1)
        pos = span - abs((t * 12) % (2 * span) - span)
        for i in range(n):
            d = abs(i - pos)
            v = int(90 * s * (1 - d)) if d < 1 else 0
            put(i, v, v, v)

    def frame(self, t, dt):
        watch.frames += 1
        if self.color is None:
            self.status_frame(t, self.status())
            return
        e = self.effect
        e.step(t, dt)
        if not e.uses_color:
            effects.compose_history(e, self.scale, self.put, self.color)
            return
        p = self.progress()
        if p < 1 and self.wipe:
            effects.compose_wipe(e, self.old, self.color, p, self.scale, self.put)
        else:
            effects.compose(e, self.current(), self.scale, self.put)

    async def run(self, seconds=0):
        t = 0.0
        start = last = time.ticks_ms()
        while not seconds or time.ticks_diff(last, start) < seconds * 1000:
            now = time.ticks_ms()
            dt = time.ticks_diff(now, last) / 1000
            last = now
            dt = 0.1 if dt > 0.1 else dt  # after a pause (a network call), do not jump
            t += dt * self.speed
            self.frame(t, dt * self.speed)
            spent = time.ticks_diff(time.ticks_ms(), now)
            await asyncio.sleep_ms(FRAME_MS - spent if spent < FRAME_MS else 1)


def load_secrets():
    try:
        import secrets

        return secrets.WIFI_SSID, secrets.WIFI_PASSWORD
    except (ImportError, AttributeError):
        return None, None


async def _main(cfg):
    lights = Lights(cfg)
    ssid, password = load_secrets()
    if not ssid:
        log("no Wi-Fi settings: run the setup tool on your computer (cheerlights-plasma wifi)")
        lights.status = lambda: "no-wifi"
        await lights.run()
        return
    feed = Feed(ssid, password, None, cfg["history"])
    feed.on_color = lambda rgb, fresh: lights.set_color(rgb, fresh, feed.history)
    lights.status = lambda: feed.state
    await asyncio.gather(lights.run(), feed.run())


def main():
    cfg = settings.load()
    log(
        "starting:",
        cfg["leds"],
        "lights,",
        cfg["effect"],
        "effect,",
        "brightness",
        cfg["brightness"],
        "speed",
        cfg["speed"],
    )
    try:
        asyncio.run(_main(cfg))
    except Exception as e:  # anything unexpected: say what, then start over in a few seconds
        log("stopped by an error:", repr(e))
        time.sleep(5)
        import machine

        machine.reset()


# --- used by the setup tool over USB


def preview(effect=None, color="#800080", seconds=0, **changes):
    """Show an effect in a fixed color with no network, until interrupted (or for seconds)."""
    cfg = settings.load()
    if effect:
        changes["effect"] = effect
    for key, value in changes.items():
        cfg[key] = settings.check(key, value)
    lights = Lights(cfg)
    rgb = parse_hex(color) or (128, 0, 128)
    if lights.effect.uses_color:
        lights.color = rgb
    else:
        # history: a sample run of CheerLights colors
        sample = ["#ff0000", "#008000", "#0000ff", "#00ffff", "#800080", "#ffa500", "#ffc0cb", "#ffff00"]
        lights.set_color(rgb, True, [parse_hex(c) for c in sample])
    lights.changed = None
    print("previewing", cfg["effect"], hex_of(rgb))
    asyncio.run(lights.run(seconds))


def pattern(kind, leds=None, color_order=None, brightness=None):
    """Still patterns for setup: 'count' (all dim white, last light red) or 'order' (red, green, blue)."""
    cfg = settings.load()
    for key, value in (("leds", leds), ("color_order", color_order), ("brightness", brightness)):
        if value is not None:
            cfg[key] = settings.check(key, value)
    strip = make_strip(cfg)
    n = cfg["leds"]
    s = cfg["brightness"] / 100
    for i in range(n):
        strip.set_rgb(i, 0, 0, 0)
    if kind == "count":
        for i in range(n - 1):
            strip.set_rgb(i, int(60 * s), int(60 * s), int(60 * s))
        strip.set_rgb(n - 1, int(255 * s), 0, 0)
    elif kind == "order":
        for i, rgb in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255))):
            if i < n:
                strip.set_rgb(i, int(rgb[0] * s), int(rgb[1] * s), int(rgb[2] * s))
    print("pattern", kind, n)


def off(leds=None):
    cfg = settings.load()
    if leds is not None:
        cfg["leds"] = settings.check("leds", leds)
    strip = make_strip(cfg)
    for i in range(cfg["leds"]):
        strip.set_rgb(i, 0, 0, 0)
