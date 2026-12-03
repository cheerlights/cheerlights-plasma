"""The board's pure modules (settings, colors, mqtt, effects), run on a computer."""

import random

import colors
import effects
import mqtt
import pytest
import settings

# --- settings


def test_defaults_are_valid():
    for key, value in settings.DEFAULTS.items():
        assert settings.check(key, value) == value


def test_effect_names_match():
    assert tuple(settings.EFFECTS) == effects.NAMES


@pytest.mark.parametrize(
    "key, value, expected",
    [
        ("leds", "66", 66),
        ("brightness", 1, 1),
        ("brightness", "100", 100),
        ("effect", " Twinkle ", "twinkle"),
        ("color_order", "GRB", "grb"),
        ("transition", "wipe", "wipe"),
    ],
)
def test_check_accepts(key, value, expected):
    assert settings.check(key, value) == expected


@pytest.mark.parametrize(
    "key, value",
    [
        ("leds", 0),
        ("leds", "lots"),
        ("brightness", 101),
        ("speed", 0),
        ("effect", "disco"),
        ("color_order", "rgx"),
        ("nope", 1),
    ],
)
def test_check_refuses(key, value):
    with pytest.raises(ValueError):
        settings.check(key, value)


def test_clean_keeps_good_values_and_drops_bad_ones():
    got = settings.clean({"leds": 66, "brightness": 900, "effect": "comet", "extra": True})
    assert got["leds"] == 66
    assert got["brightness"] == settings.DEFAULTS["brightness"]
    assert got["effect"] == "comet"
    assert "extra" not in got
    assert settings.clean("not a dict") == settings.DEFAULTS


# --- colors


@pytest.mark.parametrize(
    "text, rgb",
    [("#800080", (128, 0, 128)), (b"#00FFFF", (0, 255, 255)), (" #ffa500\n", (255, 165, 0))],
)
def test_parse_hex(text, rgb):
    assert colors.parse_hex(text) == rgb
    assert colors.parse_hex(colors.hex_of(rgb)) == rgb


@pytest.mark.parametrize("text", ["purple", "#12345", "#gg0000", "", None, b"\xff\xfe", 42])
def test_parse_hex_refuses(text):
    assert colors.parse_hex(text) is None


# --- mqtt


@pytest.mark.parametrize(
    "n, encoded",
    # the examples in the MQTT 3.1.1 spec, section 2.2.3
    [
        (0, b"\x00"),
        (127, b"\x7f"),
        (128, b"\x80\x01"),
        (16383, b"\xff\x7f"),
        (16384, b"\x80\x80\x01"),
        (2097151, b"\xff\xff\x7f"),
        (2097152, b"\x80\x80\x80\x01"),
    ],
)
def test_remaining_length(n, encoded):
    assert mqtt._length(n) == encoded
    packet = b"\x30" + encoded + bytes(n)
    first, body, rest = mqtt.take_packet(packet)
    assert first == 0x30 and len(body) == n and rest == b""


def test_connect_packet():
    p = mqtt.connect_packet("abc", 75)
    assert p == b"\x10\x0f\x00\x04MQTT\x04\x02\x00\x4b\x00\x03abc"


def test_subscribe_packet():
    p = mqtt.subscribe_packet("cheerlightsRGB")
    assert p == b"\x82\x13\x00\x01\x00\x0echeerlightsRGB\x00"


def test_connack():
    assert mqtt.connack_ok(b"\x20\x02\x00\x00")
    assert not mqtt.connack_ok(b"\x20\x02\x00\x05")  # not authorized
    assert not mqtt.connack_ok(b"")
    assert not mqtt.connack_ok(None)


def publish(topic, payload, retain=False, qos=0, packet_id=7):
    t = topic.encode()
    body = len(t).to_bytes(2, "big") + t + (packet_id.to_bytes(2, "big") if qos else b"") + payload
    return bytes((0x30 | (qos << 1) | int(retain),)) + mqtt._length(len(body)) + body


def test_publish_round_trip():
    buf = publish("cheerlightsRGB", b"#ff0000", retain=True) + publish("cheerlightsRGB", b"#00ff00") + b"\x30"
    first, body, buf = mqtt.take_packet(buf)
    assert mqtt.read_publish(first, body) == ("cheerlightsRGB", b"#ff0000", True)
    first, body, buf = mqtt.take_packet(buf)
    assert mqtt.read_publish(first, body) == ("cheerlightsRGB", b"#00ff00", False)
    assert mqtt.take_packet(buf) is None  # half a packet waits for more


def test_publish_with_qos1_skips_packet_id():
    first, body, _ = mqtt.take_packet(publish("t", b"#0000ff", qos=1))
    assert mqtt.read_publish(first, body) == ("t", b"#0000ff", False)


def test_packet_split_anywhere():
    data = publish("cheerlightsRGB", b"#800080") + b"\xd0\x00"  # a publish, then a ping response
    for cut in range(len(data)):
        buf = data[:cut]
        got = mqtt.take_packet(buf)
        if got is not None:
            assert got[0] == 0x30
        buf = data
        kinds = []
        while (got := mqtt.take_packet(buf)) is not None:
            kinds.append(got[0] >> 4)
            buf = got[2]
        assert kinds == [3, 13]


# --- effects


def run(effect, seconds=6.0, seed=1):
    random.seed(seed)
    t = 0.0
    while t < seconds:
        dt = random.uniform(0.01, 0.1)
        t += dt
        effect.step(t, dt)
        yield t


@pytest.mark.parametrize("name", [n for n in effects.NAMES if n != "history"])
@pytest.mark.parametrize("n", [1, 7, 50])
def test_color_effects_stay_in_range(name, n):
    e = effects.make(name, n)
    for _ in run(e):
        assert all(0.0 <= v <= 1.0001 for v in e.level)
        if e.white is not None:
            assert all(0.0 <= v <= 1.0001 for v in e.white)
        got = []
        effects.compose(e, (255, 255, 255), 0.5, lambda i, r, g, b, got=got: got.append((r, g, b)))
        assert len(got) == n
        assert all(0 <= c <= 127 for px in got for c in px)


def test_solid_is_the_color_at_the_brightness():
    e = effects.make("solid", 3)
    got = []
    effects.compose(e, (128, 0, 128), 0.5, lambda i, r, g, b, got=got: got.append((r, g, b)))
    assert got == [(64, 0, 64)] * 3


def test_unknown_effect_falls_back_to_solid():
    assert isinstance(effects.make("disco", 5), effects.Solid)


def test_breathe_starts_bright_and_dips():
    e = effects.make("breathe", 4)
    e.step(0.0, 0.0)
    assert e.level[0] == pytest.approx(1.0)
    e.step(effects.Breathe.PERIOD / 2, 0.03)
    assert e.level[0] == pytest.approx(effects.Breathe.LOW)


def test_chase_moves():
    e = effects.make("chase", 30)
    e.step(0.0, 0.0)
    before = list(e.level)
    e.step(0.25, 0.25)
    assert list(e.level) != before


def test_sparkle_sparks_then_fades():
    e = effects.make("sparkle", 20)
    random.seed(3)
    e.step(0.0, 1.0)  # a long frame: several sparks
    assert max(e.level) > 0.9
    for k in range(60):
        e.per_second = 0  # no new sparks
        e.step(k, 0.1)
    assert max(e.level) == pytest.approx(effects.Sparkle.BASE)


def test_wipe_goes_from_old_to_new():
    e = effects.make("solid", 10)
    old, new = (255, 0, 0), (0, 0, 255)
    for p, expected in ((0.0, old), (1.0, new)):
        got = []
        effects.compose_wipe(e, old, new, p, 1.0, lambda i, r, g, b, got=got: got.append((r, g, b)))
        assert got == [expected] * 10
    got = []
    effects.compose_wipe(e, old, new, 0.5, 1.0, lambda i, r, g, b, got=got: got.append((r, g, b)))
    assert got[0] == new and got[-1] == old  # sweeping from the start of the string


def picture(e, fallback=(0, 0, 0)):
    got = []
    effects.compose_history(e, 1.0, lambda i, r, g, b, got=got: got.append((r, g, b)), fallback)
    return got


def test_history_slides_a_new_color_in():
    red, green, blue, cyan = (255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 255, 255)
    e = effects.make("history", 12, history=3)
    e.seed([red, green, blue])
    e.step(0.0, 0.0)
    settled = picture(e)
    assert settled == [red] * 4 + [green] * 4 + [blue] * 4
    e.push(cyan)
    e.step(0.0, 0.0)
    assert picture(e) == settled  # nothing jumps the moment it arrives
    for _ in run(e, seconds=3):
        pass
    assert picture(e) == [cyan] * 4 + [red] * 4 + [green] * 4


def test_history_with_few_colors_and_none():
    e = effects.make("history", 10, history=5)
    e.step(0.0, 0.0)
    assert picture(e, fallback=(1, 2, 3)) == [(1, 2, 3)] * 10
    e.seed([(9, 9, 9)])
    e.step(0.0, 0.0)
    assert picture(e) == [(9, 9, 9)] * 10


def test_history_never_more_segments_than_lights():
    e = effects.make("history", 3, history=50)
    assert e.count == 3
