"""Pimoroni's Plasma firmware: find the latest release, download and check it, and flash it."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import string
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__

REPO = "pimoroni/plasma"
RELEASES = f"https://api.github.com/repos/{REPO}/releases/latest"
USER_AGENT = f"cheerlights-plasma/{__version__}"


class FirmwareError(Exception):
    pass


@dataclass
class Release:
    tag: str  # like v1.1.0
    published: str  # YYYY-MM-DD
    assets: list[dict]
    url: str

    def asset_for(self, build: str) -> dict:
        """The plain firmware for a board (not the -with-filesystem one, which erases the files)."""
        name = f"{build}-{self.tag}-micropython.uf2"
        for a in self.assets:
            if a.get("name") == name:
                return a
        raise FirmwareError(f"release {self.tag} has no {name}")


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def latest_release() -> Release:
    try:
        data = json.loads(_get(RELEASES))
    except OSError as e:
        raise FirmwareError(f"could not reach GitHub for the latest firmware: {e}") from e
    return Release(
        tag=data["tag_name"],
        published=data["published_at"][:10],
        assets=data.get("assets", []),
        url=data["html_url"],
    )


def is_outdated(board_date: str | None, release: Release) -> bool:
    # A board without a build date has firmware from before Pimoroni's Plasma releases.
    return board_date is None or board_date < release.published


def check_digest(data: bytes, digest: str | None) -> None:
    """Raise unless data matches GitHub's sha256 digest for the asset."""
    if not digest or not digest.startswith("sha256:"):
        raise FirmwareError("GitHub gave no checksum for this file, so it cannot be checked")
    have = hashlib.sha256(data).hexdigest()
    if have != digest.split(":", 1)[1].lower():
        raise FirmwareError(f"the download does not match GitHub's checksum (got sha256:{have})")


def download(asset: dict, cache: Path) -> Path:
    """Download an asset into cache (once), check its checksum, and return its path."""
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / asset["name"]
    if path.exists():
        try:
            check_digest(path.read_bytes(), asset.get("digest"))
            return path
        except FirmwareError:
            path.unlink()
    try:
        data = _get(asset["browser_download_url"])
    except OSError as e:
        raise FirmwareError(f"download failed: {e}") from e
    check_digest(data, asset.get("digest"))
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path


# --- the bootloader drive


def candidate_roots() -> list[Path]:
    if sys.platform == "win32":
        return [Path(f"{d}:\\") for d in string.ascii_uppercase if d not in "AB"]
    if sys.platform == "darwin":
        return list(Path("/Volumes").glob("*"))
    user = os.environ.get("USER", "")
    roots = []
    for base in (Path("/media") / user, Path("/run/media") / user, Path("/media"), Path("/mnt")):
        if base.is_dir():
            roots += [p for p in base.iterdir() if p.is_dir()]
    return roots


def boot_drives(roots: list[Path] | None = None) -> list[Path]:
    """Mounted RP2040 or RP2350 bootloader drives (they hold INFO_UF2.TXT)."""
    found = []
    for root in candidate_roots() if roots is None else roots:
        info = root / "INFO_UF2.TXT"
        try:
            text = info.read_text(errors="replace")
        except OSError:
            continue
        if "RPI-RP2" in text or "RP2350" in text:
            found.append(root)
    return found


def flash(uf2: Path, drive: Path) -> None:
    """Copy the firmware onto the bootloader drive; the board reboots into it on its own."""
    try:
        shutil.copyfile(uf2, drive / uf2.name)
    except OSError:
        # The board reboots as soon as the last block lands, so the copy can report an error
        # for a drive that has already gone. That is a success.
        if drive.exists():
            raise
