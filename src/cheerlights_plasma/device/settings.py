# Settings for the CheerLights program on the board, kept in config.json.
# This file runs on the board (MicroPython) and on the computer (the setup tool uses the same rules).
import json

EFFECTS = {
    "solid": "the whole string in the current color",
    "breathe": "the color slowly fades down and back up",
    "sparkle": "the color with bright sparks popping on and fading",
    "twinkle": "each light fades in and out on its own, like stars",
    "chase": "bands of color run along the string",
    "comet": "a bright head with a fading tail runs along the string",
    "ripple": "waves of color spread out from random spots",
    "history": "the latest colors along the string, newest first",
}

ORDERS = ("rgb", "rbg", "grb", "gbr", "brg", "bgr")

TRANSITIONS = {
    "fade": "the old color fades into the new one",
    "wipe": "the new color sweeps down the string",
}

DEFAULTS = {
    "leds": 50,
    "brightness": 50,
    "effect": "solid",
    "speed": 5,
    "color_order": "rgb",
    "transition": "fade",
    "history": 10,
}

# key: (kind, low, high) for numbers, or the allowed values for choices
RULES = {
    "leds": ("int", 1, 1000),
    "brightness": ("int", 1, 100),
    "speed": ("int", 1, 10),
    "history": ("int", 1, 50),
    "effect": tuple(EFFECTS),
    "color_order": ORDERS,
    "transition": tuple(TRANSITIONS),
}


def check(key, value):
    """Return the value converted to its type, or raise ValueError saying what is allowed."""
    if key not in RULES:
        raise ValueError("unknown setting %r; settings are: %s" % (key, ", ".join(sorted(RULES))))
    rule = RULES[key]
    if rule[0] == "int":
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ValueError("%s must be a whole number from %d to %d" % (key, rule[1], rule[2])) from None
        if not rule[1] <= number <= rule[2]:
            raise ValueError("%s must be from %d to %d" % (key, rule[1], rule[2]))
        return number
    text = str(value).strip().lower()
    if text not in rule:
        raise ValueError("%s must be one of: %s" % (key, ", ".join(rule)))
    return text


def clean(raw):
    """Defaults plus every valid value from raw; invalid or unknown entries are dropped."""
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        for key, value in raw.items():
            try:
                out[key] = check(key, value)
            except ValueError:
                pass
    return out


def load(path="config.json"):
    try:
        with open(path) as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def dumps(values):
    return json.dumps(clean(values))
