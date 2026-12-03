# CheerLights colors as "#rrggbb" text and (r, g, b) tuples. Runs on the board and on a computer.


def parse_hex(text):
    """'#800080' -> (128, 0, 128); None if it is not a color."""
    if isinstance(text, (bytes, bytearray)):
        try:
            text = bytes(text).decode()
        except Exception:
            return None
    if not isinstance(text, str):
        return None
    text = text.strip()
    if len(text) != 7 or text[0] != "#":
        return None
    try:
        return (int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16))
    except ValueError:
        return None


def hex_of(rgb):
    return "#%02x%02x%02x" % tuple(rgb)
