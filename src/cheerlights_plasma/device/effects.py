# The light effects. Pure math, no hardware: it runs on the board and in the tests on a computer.
#
# A color effect works out, for each light, a level (0 to 1, how bright the color is there) and
# optionally a white amount (0 to 1, how far it is pushed toward white). step(t, dt) updates
# self.level and self.white, with t and dt in seconds already scaled by speed. Because the color
# is applied afterwards, a fade between two colors costs nothing extra.
# History is different: it has no level; it sets self.index, which of its colors each light shows.
import math
import random
from array import array

try:
    from micropython import native
except ImportError:  # on a computer

    def native(f):
        return f


TAU = 2 * math.pi


def rnd():
    return random.getrandbits(16) / 65535


def floats(n, value=0.0):
    return array("f", (value for _ in range(n)))


class Effect:
    uses_color = True
    has_white = False

    def __init__(self, n):
        self.n = n
        self.level = floats(n, 1.0)
        self.white = floats(n) if self.has_white else None

    def step(self, t, dt):
        pass


class Solid(Effect):
    pass


class Breathe(Effect):
    PERIOD = 5.0
    LOW = 0.12

    def step(self, t, dt):
        w = 0.5 + 0.5 * math.cos(TAU * t / self.PERIOD)  # starts bright
        v = self.LOW + (1 - self.LOW) * w * w * (3 - 2 * w)
        lv = self.level
        for i in range(self.n):
            lv[i] = v


class Sparkle(Effect):
    has_white = True
    BASE = 0.3
    DECAY = 5.0  # how fast a spark fades

    def __init__(self, n):
        super().__init__(n)
        self.spark = floats(n)
        self.per_second = max(3.0, n * 0.35)

    def step(self, t, dt):
        self._fade(math.exp(-self.DECAY * dt))
        due = self.per_second * dt  # new sparks this frame; the fraction is a chance
        while due > 0:
            if due >= 1 or rnd() < due:
                i = int(rnd() * self.n) % self.n
                self.spark[i] = 1.0
                self.level[i] = 1.0
                self.white[i] = 0.55
            due -= 1

    @native
    def _fade(self, keep):
        s, lv, wh, base = self.spark, self.level, self.white, self.BASE
        for i in range(self.n):
            p = s[i] * keep
            if p < 0.01:
                p = 0.0
            s[i] = p
            lv[i] = base + (1 - base) * p
            wh[i] = 0.55 * p * p


class Twinkle(Effect):
    def __init__(self, n):
        super().__init__(n)
        self.phase = floats(n)
        self.rate = floats(n)
        for i in range(n):
            self.phase[i] = rnd() * TAU
            self.rate[i] = TAU / (2.5 + 4.0 * rnd())

    @native
    def step(self, t, dt):
        lv, ph, rt = self.level, self.phase, self.rate
        sin = math.sin
        for i in range(self.n):
            w = sin(rt[i] * t + ph[i])
            lv[i] = 0.04 + 0.96 * w * w if w > 0 else 0.04


class Chase(Effect):
    SPACING = 8  # lights from one band to the next
    WIDTH = 3.0  # lights in a band
    SPEED = 6.0  # lights per second

    @native
    def step(self, t, dt):
        sp = self.SPACING
        offset = (t * self.SPEED) % sp
        edge = self.WIDTH / 2 - 0.5
        lv = self.level
        for i in range(self.n):
            d = (i - offset) % sp
            if d > sp - d:
                d = sp - d
            if d <= edge:
                v = 1.0
            else:
                v = 1.0 - (d - edge)
                if v < 0:
                    v = 0.0
            lv[i] = 0.06 + 0.94 * v


class Comet(Effect):
    has_white = True
    SPEED = 14.0  # lights per second
    TAIL = 9.0  # lights for the tail to fade to about a third
    GAP = 0.6  # seconds dark at the end before the next one

    @native
    def step(self, t, dt):
        lap = (self.n + 3 * self.TAIL) / self.SPEED + self.GAP
        h = (t % lap) * self.SPEED
        lv, wh, tail = self.level, self.white, self.TAIL
        exp = math.exp
        for i in range(self.n):
            d = h - i  # lights behind the head
            if d < -1:
                v, w = 0.0, 0.0
            elif d < 0:
                v, w = 1.0 + d, 0.35 * (1.0 + d)
            else:
                v = exp(-d / tail)
                w = 0.35 if d < 1 else 0.0
            lv[i] = 0.04 + 0.96 * v
            wh[i] = w


class Ripple(Effect):
    BASE = 0.15
    SPEED = 10.0  # lights per second a ring travels
    LIFE = 2.5  # seconds a ring lasts
    EVERY = 1.1  # seconds between new rings, on average

    def __init__(self, n):
        super().__init__(n)
        self.rings = []  # [center, age]

    def step(self, t, dt):
        rings = [r for r in self.rings if r[1] + dt < self.LIFE]
        for r in rings:
            r[1] += dt
        if not rings or rnd() < dt / self.EVERY:
            rings.append([rnd() * (self.n - 1), 0.0])
        self.rings = rings[-5:]
        lv = self.level
        for i in range(self.n):
            lv[i] = self.BASE
        for center, age in self.rings:
            self._ring(center, age * self.SPEED, 1.0 - age / self.LIFE)

    @native
    def _ring(self, center, radius, fade):
        lv, base, n = self.level, self.BASE, self.n
        lo = int(center - radius - 2)
        hi = int(center + radius + 2)
        if lo < 0:
            lo = 0
        if hi > n - 1:
            hi = n - 1
        for i in range(lo, hi + 1):
            d = abs(abs(i - center) - radius)
            if d < 1.5:
                v = base + (1 - base) * fade * (1 - d / 1.5)
                if v > lv[i]:
                    lv[i] = v


class History(Effect):
    # the latest colors side by side, newest at the start of the string; each new color slides in
    uses_color = False
    SLIDE = 1.2  # seconds for a new color to slide in

    def __init__(self, n, count=10):
        super().__init__(n)
        self.count = max(1, min(count, n))
        self.colors = []  # newest first; one more than count while the last slides out
        self.slide = 1.0  # 0 just after a new color, 1 when settled
        self.index = bytearray(n)

    def seed(self, colors):
        self.colors = list(colors[: self.count + 1])
        self.slide = 1.0

    def push(self, color):
        self.colors.insert(0, color)
        del self.colors[self.count + 1 :]
        self.slide = 0.0

    def step(self, t, dt):
        if self.slide < 1.0:
            self.slide = min(1.0, self.slide + dt / self.SLIDE)
        # while a new color slides in, the picture is still (1 - ease) of a segment behind,
        # so light i shows the color one segment further along
        seg = self.n / self.count
        e = self.slide * self.slide * (3 - 2 * self.slide)
        lag = (1.0 - e) * seg
        last = max(0, len(self.colors) - 1)
        idx = self.index
        for i in range(self.n):
            k = int((i + lag) / seg)
            idx[i] = k if k < last else last


NAMES = ("solid", "breathe", "sparkle", "twinkle", "chase", "comet", "ripple", "history")


def make(name, n, history=10):
    if name == "history":
        return History(n, history)
    return {
        "solid": Solid,
        "breathe": Breathe,
        "sparkle": Sparkle,
        "twinkle": Twinkle,
        "chase": Chase,
        "comet": Comet,
        "ripple": Ripple,
    }.get(name, Solid)(n)


def blend(old, new, q):
    return (
        old[0] + (new[0] - old[0]) * q,
        old[1] + (new[1] - old[1]) * q,
        old[2] + (new[2] - old[2]) * q,
    )


def ease(p):
    return p * p * (3 - 2 * p)


# The compose functions hand each light's final r, g, b (whole numbers, 0 to 255) to put(i, r, g, b):
# the strip's set_rgb on the board, a recorder in the tests. scale is the brightness, 0 to 1.


@native
def compose(effect, color, scale, put):
    """A color effect in one color."""
    lv, wh = effect.level, effect.white
    r, g, b = color[0] * scale, color[1] * scale, color[2] * scale
    top = 255 * scale
    for i in range(effect.n):
        v = lv[i]
        if wh is None:
            put(i, int(r * v), int(g * v), int(b * v))
        else:
            x = top * wh[i]
            put(i, int(min(r * v + x, top)), int(min(g * v + x, top)), int(min(b * v + x, top)))


def compose_wipe(effect, old, new, p, scale, put):
    """A color effect while the new color sweeps down the string, at progress p (0 to 1)."""
    lv, wh, n = effect.level, effect.white, effect.n
    top = 255 * scale
    edge = p * (n + 3)
    for i in range(n):
        w = (edge - i) / 3
        c = new if w >= 1 else (old if w <= 0 else blend(old, new, w))
        v = lv[i] * scale
        x = top * wh[i] if wh is not None else 0.0
        put(i, int(min(c[0] * v + x, top)), int(min(c[1] * v + x, top)), int(min(c[2] * v + x, top)))


def compose_history(effect, scale, put, fallback):
    cols = effect.colors or [fallback]
    scaled = [(int(c[0] * scale), int(c[1] * scale), int(c[2] * scale)) for c in cols]
    idx = effect.index
    last = len(scaled) - 1
    for i in range(effect.n):
        k = idx[i]
        r, g, b = scaled[k if k < last else last]
        put(i, r, g, b)
