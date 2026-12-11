"""The computer side: the setup helpers, firmware selection, and reading the board's info."""

import hashlib
import itertools

import pytest

from cheerlights_plasma import board, firmware, wizard

# --- color order


@pytest.mark.parametrize("order", ["rgb", "rbg", "grb", "gbr", "brg", "bgr"])
def test_order_from_what_was_seen(order):
    # With the strip wired in `order`, lights sent red, green, blue show these colors:
    seen = [wizard.COLOR_NAMES[c] for c in order]
    assert wizard.order_from_seen(seen) == order


@pytest.mark.parametrize("seen", [["red", "red", "blue"], ["red", "green"], ["white", "green", "blue"]])
def test_order_refuses_impossible_answers(seen):
    with pytest.raises(ValueError):
        wizard.order_from_seen(seen)


# --- secrets.py


@pytest.mark.parametrize(
    "ssid, password",
    [("home-network", "plain"), ('Café "Wi-Fi"', 'it\'s\\a "test"'), ("x", "")]
    + [("net", "".join(p)) for p in itertools.islice(itertools.permutations("'\"\\#\n"), 5)],
)
def test_secrets_file_reads_back_exactly(ssid, password):
    ns = {}
    exec(wizard.secrets_file(ssid, password).decode(), ns)  # the board reads it as Python the same way
    assert ns["WIFI_SSID"] == ssid
    assert ns["WIFI_PASSWORD"] == password


# --- firmware

RELEASE = firmware.Release(
    tag="v1.1.0",
    published="2026-03-02",
    url="",
    assets=[
        {"name": "plasma_stick_2040_w-v1.1.0-micropython-with-filesystem.uf2", "digest": "sha256:aa"},
        {"name": "plasma_stick_2040_w-v1.1.0-micropython.uf2", "digest": "sha256:bb", "browser_download_url": "u"},
        {"name": "plasma_2350_w-v1.1.0-micropython.uf2", "digest": "sha256:cc"},
    ],
)


def test_picks_the_plain_firmware():
    assert RELEASE.asset_for("plasma_stick_2040_w")["name"] == "plasma_stick_2040_w-v1.1.0-micropython.uf2"
    assert RELEASE.asset_for("plasma_2350_w")["digest"] == "sha256:cc"
    with pytest.raises(firmware.FirmwareError):
        RELEASE.asset_for("plasma_2040")


@pytest.mark.parametrize(
    "board_date, outdated",
    [(None, True), ("2022-10-19", True), ("2026-03-01", True), ("2026-03-02", False), ("2026-04-01", False)],
)
def test_is_outdated(board_date, outdated):
    assert firmware.is_outdated(board_date, RELEASE) is outdated


def test_check_digest():
    data = b"firmware"
    good = "sha256:" + hashlib.sha256(data).hexdigest()
    firmware.check_digest(data, good)
    firmware.check_digest(data, good.upper().replace("SHA256", "sha256"))
    with pytest.raises(firmware.FirmwareError, match="does not match"):
        firmware.check_digest(data + b"!", good)
    with pytest.raises(firmware.FirmwareError, match="no checksum"):
        firmware.check_digest(data, None)


def test_download_checks_and_caches(tmp_path, monkeypatch):
    data = b"\x00uf2 image"
    asset = {"name": "x.uf2", "digest": "sha256:" + hashlib.sha256(data).hexdigest(), "browser_download_url": "u"}
    calls = []
    monkeypatch.setattr(firmware, "_get", lambda url: calls.append(url) or data)
    path = firmware.download(asset, tmp_path)
    assert path.read_bytes() == data
    firmware.download(asset, tmp_path)
    assert len(calls) == 1  # the second time comes from the cache
    path.write_bytes(b"corrupt")
    firmware.download(asset, tmp_path)
    assert len(calls) == 2 and path.read_bytes() == data  # a bad cached copy is fetched again


def test_download_refuses_a_bad_file(tmp_path, monkeypatch):
    monkeypatch.setattr(firmware, "_get", lambda url: b"tampered")
    asset = {"name": "x.uf2", "digest": "sha256:" + "0" * 64, "browser_download_url": "u"}
    with pytest.raises(firmware.FirmwareError):
        firmware.download(asset, tmp_path)
    assert not (tmp_path / "x.uf2").exists()


def test_boot_drives(tmp_path):
    rp2040, rp2350, other, empty = (tmp_path / n for n in ("a", "b", "c", "d"))
    for d in (rp2040, rp2350, other, empty):
        d.mkdir()
    (rp2040 / "INFO_UF2.TXT").write_text("UF2 Bootloader v3.0\nModel: Raspberry Pi RP2\nBoard-ID: RPI-RP2\n")
    (rp2350 / "INFO_UF2.TXT").write_text("UF2 Bootloader v1.0\nModel: Raspberry Pi RP2350\nBoard-ID: RP2350\n")
    (other / "INFO_UF2.TXT").write_text("Board-ID: SAMD21\n")
    assert firmware.boot_drives([rp2040, rp2350, other, empty]) == [rp2040, rp2350]


# --- the board's info


def test_parse_info_new_firmware():
    text = repr(
        (
            "plasma_stick_2040_w",
            "Plasma Stick 2040 W with RP2040",
            "1.27.0",
            "cyw43-breakout/1.27.0, on 2026-03-02 (GNU 14.2.1 MinSizeRel)",
            1,
            1,
            ["main.py", "secrets.py"],
        )
    )
    info = board.parse_info(text)
    assert info.name == "Plasma Stick 2040 W"
    assert info.firmware_date == "2026-03-02"
    assert info.ready and not info.has_program


def test_parse_info_2022_firmware():
    text = repr(
        (
            None,
            "Raspberry Pi Pico W with RP2040",
            "1.19.1",
            "9dfabcd on 2022-10-19 (GNU 9.2.1 MinSizeRel)",
            1,
            1,
            ["WIFI_CONFIG.py", "main.py"],
        )
    )
    info = board.parse_info(text)
    assert info.build is None and info.name == "Raspberry Pi Pico W with RP2040"
    assert info.firmware_date == "2022-10-19"
    assert not info.ready  # it needs Pimoroni's current firmware first


def test_program_files_are_all_there():
    files = board.program_files()
    assert set(files) == set(board.PROGRAM_FILES)
    assert all(files.values())


# --- what the terminal shows


@pytest.mark.parametrize(
    "rssi, word",
    [
        (-40, "strong"),
        (-60, "strong"),
        (-61, "good"),
        (-70, "good"),
        (-71, "fair"),
        (-80, "fair"),
        (-81, "weak"),
        (-100, "weak"),
    ],
)
def test_signal_word(rssi, word):
    assert wizard.signal_word(rssi) == f"{word} signal"


def test_host_text_is_ascii():
    # Consolas, Lucida Console and Courier New, the Windows console fonts, lack many symbols
    # (the block-element signal bars showed as boxes), so the computer side prints plain ASCII.
    from pathlib import Path

    import cheerlights_plasma

    package = Path(cheerlights_plasma.__file__).parent
    for path in package.glob("*.py"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            assert line.isascii(), f"{path.name}:{n} has a character the Windows console fonts may not have"


class _Stdin:
    def __init__(self, tty):
        self.tty = tty

    def isatty(self):
        return self.tty


@pytest.mark.parametrize(
    "platform, tty, hides",
    [("win32", True, True), ("win32", False, False), ("linux", False, True), ("darwin", True, True)],
)
def test_can_hide_typing(monkeypatch, platform, tty, hides):
    # Git Bash's own window gives Python a pipe, not a console; getpass then waits forever on Windows.
    monkeypatch.setattr(wizard.sys, "platform", platform)
    monkeypatch.setattr(wizard.sys, "stdin", _Stdin(tty))
    assert wizard.can_hide_typing() is hides
    if not hides:
        with pytest.raises(wizard.Stop, match="cannot hide a password"):
            wizard.check_hidden_typing()


# --- the wifi command


def test_watch_reports_a_lost_port(monkeypatch):
    def broken(*args, **kwargs):
        raise board.serial.SerialException("Cannot configure port, something went wrong.")

    monkeypatch.setattr(board.serial, "Serial", broken)
    with pytest.raises(board.BoardError, match="lost the board on COM13.*plug it back in"):
        board.watch("COM13", 1, lambda line: False, restart=True)


@pytest.mark.parametrize("has_program", [True, False])
def test_wifi_watches_only_our_program(monkeypatch, has_program):
    class FakeBoard:
        def __init__(self, port):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def info(self):
            files = list(board.PROGRAM_FILES) if has_program else ["main.py"]
            return board.Info(None, "Pico W", "1.19.1", None, False, True, files)

    watched = []
    monkeypatch.setattr(wizard, "Board", FakeBoard)
    monkeypatch.setattr(wizard, "setup_wifi", lambda b, ask_keep: None)
    monkeypatch.setattr(wizard, "run_and_watch", lambda port, seconds: watched.append(port))
    wizard.wifi("COM13")
    assert watched == (["COM13"] if has_program else [])


def test_spinner_is_ascii():
    from rich.spinner import SPINNERS

    assert "".join(SPINNERS[wizard.SPINNER]["frames"]).isascii()
    assert wizard.working("Testing...").renderable.name == wizard.SPINNER
