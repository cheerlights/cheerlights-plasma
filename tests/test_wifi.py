"""How the board's program behaves while it joins Wi-Fi, with a pretend network and clock."""

import asyncio
import sys
import types

import pytest


class Clock:
    now = 0

    def ticks_ms(self):
        return self.now

    def ticks_diff(self, a, b):
        return a - b


class Stopped(Exception):
    pass


@pytest.fixture
def feed(monkeypatch):
    for name in ("machine", "network"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["machine"].unique_id = lambda: b"1234"
    monkeypatch.delitem(sys.modules, "feed", raising=False)

    class Wlan:
        up = False

        def __init__(self, *args):
            pass

        def isconnected(self):
            return self.up

    sys.modules["network"].WLAN = Wlan
    sys.modules["network"].STA_IF = 0
    import feed as module

    clock = Clock()

    async def sleep(seconds):
        clock.now += int(seconds * 1000)
        await asyncio.sleep(0)

    monkeypatch.setattr(module, "time", clock)
    monkeypatch.setattr(module, "asyncio", types.SimpleNamespace(sleep=sleep))
    module.clock = clock
    yield module
    sys.modules.pop("feed", None)


def run(module, tries_that_fail, stop_after=None):
    """Run the feed's loop; returns every state it was in and when it got online."""
    f = module.Feed("net", "pw", lambda *a: None)
    states, tries = [], []

    async def join():
        states.append(f.state)
        tries.append(module.clock.now)
        module.clock.now += 6000  # a failed try takes about this long
        if stop_after and len(tries) > stop_after:
            raise Stopped
        if len(tries) <= tries_that_fail:
            return False
        f.wlan.up = True
        return True

    async def session():
        states.append(f.state)
        raise Stopped

    def no_history():
        f.history = [(1, 2, 3)]
        f.newest = (1, 2, 3)

    f.join_wifi, f.mqtt_session, f.load_history = join, session, no_history
    real_sleep = module.asyncio.sleep

    async def sleep(seconds):
        if states[-1] == "online":
            raise Stopped
        await real_sleep(seconds)

    module.asyncio.sleep = sleep
    with pytest.raises(Stopped):
        asyncio.run(f.run())
    return states, tries


def test_one_failed_try_is_not_worth_a_warning(feed):
    states, tries = run(feed, tries_that_fail=1)
    assert "no-wifi" not in states and states[-1] == "online"
    assert tries[1] - tries[0] < 8000  # and the second try comes right after


def test_a_minute_of_failing_shows_on_the_grid(feed):
    states, tries = run(feed, tries_that_fail=99, stop_after=12)
    first = states.index("no-wifi")
    assert 60_000 <= tries[first] <= 130_000
    assert all(s == "no-wifi" for s in states[first:])


def test_it_still_gets_online_after_the_warning(feed):
    states, _ = run(feed, tries_that_fail=9)
    assert "no-wifi" in states and states[-1] == "online"
