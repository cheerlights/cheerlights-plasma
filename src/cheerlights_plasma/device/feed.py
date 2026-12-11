# Gets the CheerLights color: Wi-Fi, then MQTT for every new color the moment it is set,
# with ThingSpeak over HTTP for the recent colors at start and as a fallback while MQTT is down.
import asyncio
import binascii
import select
import socket
import time

import machine
import network
from colors import hex_of, parse_hex
from mqtt import PINGREQ, connack_ok, connect_packet, read_publish, subscribe_packet, take_packet

MQTT_HOST = "mqtt.cheerlights.com"
MQTT_PORT = 1883
MQTT_TOPIC = "cheerlightsRGB"
THINGSPEAK = "http://api.thingspeak.com/channels/1417"
POLL_SECONDS = 60  # ThingSpeak check while MQTT is down
PING_SECONDS = 30  # we ping the broker this often...
SILENT_SECONDS = 75  # ...and call the connection dead after this long with nothing back
NO_WIFI_MS = 60000  # how long joining has to keep failing before the grid says so
BAD_FOR_MS = 5000  # how long a Wi-Fi failure has to last before it counts

WIFI_REASONS = {
    getattr(network, "STAT_WRONG_PASSWORD", -3): "wrong password",
    getattr(network, "STAT_NO_AP_FOUND", -2): "network not found (the board only sees 2.4 GHz Wi-Fi)",
    getattr(network, "STAT_CONNECT_FAIL", -1): "connection failed",
}


def log(*args):
    print("[cheerlights]", *args)


def board_id():
    return binascii.hexlify(machine.unique_id()).decode()


class Feed:
    def __init__(self, ssid, password, on_color, history_size=10):
        self.ssid = ssid
        self.password = password
        self.on_color = on_color  # called with (rgb, fresh); fresh means someone just set it
        self.history_size = history_size
        self.wlan = network.WLAN(network.STA_IF)
        self.state = "connecting"  # connecting, no-wifi, online
        self.newest = None
        self.history = []  # newest first, read once from ThingSpeak

    # --- Wi-Fi

    async def join_wifi(self):
        w = self.wlan
        if w.isconnected():
            log("Wi-Fi connected", w.ifconfig()[0])
            return True
        try:
            network.hostname("cheerlights-" + board_id()[-4:])
        except Exception:
            pass
        w.active(True)
        pm_none = getattr(network.WLAN, "PM_NONE", None)
        if pm_none is not None:
            w.config(pm=pm_none)  # power saving off: steadier for a connection that stays open
        log("joining Wi-Fi", self.ssid)
        w.connect(self.ssid, self.password)
        # The Wi-Fi chip can report a failure (even "wrong password") for a moment while it is
        # still joining, so a failure only counts once it has lasted BAD_FOR_MS.
        bad_since = None
        for _ in range(40):  # about 20 seconds
            if w.isconnected():
                log("Wi-Fi connected", w.ifconfig()[0])
                return True
            status = w.status()
            if status in WIFI_REASONS:
                now = time.ticks_ms()
                if bad_since is None:
                    bad_since = now
                elif time.ticks_diff(now, bad_since) >= BAD_FOR_MS:
                    log("Wi-Fi failed:", WIFI_REASONS[status])
                    break
            else:
                bad_since = None
            await asyncio.sleep_ms(500)
        else:
            log("Wi-Fi failed: no answer after 20 seconds")
        w.disconnect()
        return False

    # --- ThingSpeak

    def _get_json(self, path):
        import requests

        r = requests.get(THINGSPEAK + path, timeout=10)
        try:
            if r.status_code != 200:
                raise OSError("HTTP %d" % r.status_code)
            return r.json()
        finally:
            r.close()

    def load_history(self):
        try:
            data = self._get_json("/feeds.json?results=%d" % self.history_size)
        except Exception as e:
            log("recent colors unavailable:", repr(e))
            return
        colors = [parse_hex(f.get("field2") or "") for f in data.get("feeds") or []]
        self.history = [c for c in reversed(colors) if c]  # ThingSpeak lists oldest first
        log("recent colors:", " ".join(hex_of(c) for c in self.history))

    def poll_once(self):
        try:
            entry = self._get_json("/feeds/last.json")
        except Exception as e:
            log("ThingSpeak check failed:", repr(e))
            return
        self.take(entry.get("field2") or "", "thingspeak", fresh=False)

    # --- colors

    def take(self, hex_text, source, fresh):
        # fresh: a color someone just set. Not fresh: a reading of the current color
        # (a poll, or the broker's retained copy at connect), news only if it differs.
        rgb = parse_hex(hex_text)
        if rgb is None:
            log("ignored a message that is not a color:", repr(hex_text))
            return
        if not fresh and rgb == self.newest:
            return
        self.newest = rgb
        log("color", hex_of(rgb), "from", source)
        self.on_color(rgb, fresh)

    # --- MQTT

    async def mqtt_session(self):
        addr = socket.getaddrinfo(MQTT_HOST, MQTT_PORT)[0][-1]
        s = socket.socket()
        try:
            s.settimeout(10)
            s.connect(addr)
            s.write(connect_packet("cheerlights-plasma-" + board_id(), SILENT_SECONDS))
            ack = s.read(4)
            if not connack_ok(ack):
                raise OSError("broker refused the connection: %r" % (ack,))
            s.write(subscribe_packet(MQTT_TOPIC))
            s.setblocking(False)
            poller = select.poll()
            poller.register(s, select.POLLIN)
            log("MQTT connected")
            buf = b""
            heard = pinged = time.ticks_ms()
            while self.wlan.isconnected():
                for _obj, event in poller.poll(0):
                    if event & (select.POLLHUP | select.POLLERR):
                        raise OSError("broker closed the connection")
                    chunk = s.read(512)
                    if chunk == b"":
                        raise OSError("broker closed the connection")
                    if chunk:
                        buf += chunk
                        heard = time.ticks_ms()
                while True:
                    packet = take_packet(buf)
                    if packet is None:
                        break
                    first, body, buf = packet
                    if first >> 4 == 3:  # PUBLISH
                        topic, payload, retained = read_publish(first, body)
                        if topic == MQTT_TOPIC:
                            self.take(payload, "mqtt", fresh=not retained)
                now = time.ticks_ms()
                if time.ticks_diff(now, heard) > SILENT_SECONDS * 1000:
                    raise OSError("no word from the broker for %d seconds" % SILENT_SECONDS)
                if time.ticks_diff(now, pinged) > PING_SECONDS * 1000:
                    s.write(PINGREQ)
                    pinged = now
                await asyncio.sleep_ms(50)
        finally:
            s.close()

    # --- the loop that keeps it all going

    async def run(self):
        wifi_wait = 1
        failing_since = None
        mqtt_fails = 0
        last_poll = None
        while True:
            if not self.wlan.isconnected():
                began = time.ticks_ms()
                if not await self.join_wifi():
                    # The first try after power-up can fail and the next one work, so it stays quiet at first.
                    if failing_since is None:
                        failing_since = began
                    if time.ticks_diff(time.ticks_ms(), failing_since) >= NO_WIFI_MS:
                        self.state = "no-wifi"
                    log("trying Wi-Fi again in", wifi_wait, "seconds")
                    await asyncio.sleep(wifi_wait)
                    wifi_wait = min(wifi_wait * 2, 120)
                    continue
                wifi_wait = 1
            failing_since = None
            self.state = "online"
            if not self.history:
                self.load_history()
                if self.history and self.newest is None:
                    self.take(hex_of(self.history[0]), "thingspeak", fresh=False)
            try:
                await self.mqtt_session()
                mqtt_fails = 0
            except Exception as e:
                mqtt_fails += 1
                log("MQTT dropped:", repr(e))
            # While MQTT is down, ThingSpeak keeps the color current.
            if mqtt_fails and self.wlan.isconnected():
                now = time.ticks_ms()
                if last_poll is None or time.ticks_diff(now, last_poll) > POLL_SECONDS * 1000:
                    if mqtt_fails == 1:
                        log("checking ThingSpeak every", POLL_SECONDS, "seconds until MQTT is back")
                    self.poll_once()
                    last_poll = now
            await asyncio.sleep(min(2 * mqtt_fails, 30) if mqtt_fails else 1)
