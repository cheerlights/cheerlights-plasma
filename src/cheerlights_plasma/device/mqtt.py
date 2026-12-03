# The few MQTT 3.1.1 packets a subscribe-only client needs (QoS 0). Pure bytes, no sockets:
# it runs on the board and in the tests on a computer.
import struct


def _length(n):
    # MQTT's variable-length "remaining length": 7 bits a byte, high bit set when more follow
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        out.append(byte | 0x80 if n else byte)
        if not n:
            return bytes(out)


def _text(s):
    b = s.encode()
    return struct.pack("!H", len(b)) + b


def connect_packet(client_id, keepalive):
    # protocol "MQTT", level 4 (3.1.1), flags 0x02 (clean session), keepalive seconds, client id
    body = _text("MQTT") + bytes((4, 0x02)) + struct.pack("!H", keepalive) + _text(client_id)
    return b"\x10" + _length(len(body)) + body


def subscribe_packet(topic, packet_id=1):
    body = struct.pack("!H", packet_id) + _text(topic) + b"\x00"  # QoS 0
    return b"\x82" + _length(len(body)) + body


PINGREQ = b"\xc0\x00"


def connack_ok(ack):
    """True if ack is a CONNACK that accepted the connection."""
    return bool(ack) and len(ack) >= 4 and ack[0] == 0x20 and ack[1] == 2 and ack[3] == 0


def take_packet(buf):
    """Split one whole packet off the front of buf: (first byte, body, rest), or None if incomplete."""
    if len(buf) < 2:
        return None
    n, shift, i = 0, 0, 1
    while True:
        if i >= len(buf):
            return None
        byte = buf[i]
        n |= (byte & 0x7F) << shift
        i += 1
        if not byte & 0x80:
            break
        shift += 7
        if shift > 21:
            raise ValueError("bad MQTT length")
    if len(buf) < i + n:
        return None
    return buf[0], buf[i : i + n], buf[i + n :]


def read_publish(first, body):
    """(topic, payload, retained) from a PUBLISH packet's first byte and body."""
    tlen = (body[0] << 8) | body[1]
    topic = bytes(body[2 : 2 + tlen]).decode()
    start = 2 + tlen + (2 if first & 0x06 else 0)  # QoS 1 or 2 carry a packet id
    return topic, bytes(body[start:]), bool(first & 0x01)
