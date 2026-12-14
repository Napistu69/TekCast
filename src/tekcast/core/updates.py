"""Update check. Runs ONLY when you click "Check for updates" (or switch the start-up check on in Settings,
which is off by default). One HTTPS request to the public GitHub releases page of TekCast; nothing about you or
your library is sent, and nothing is downloaded or installed: it just tells you a newer version exists."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .. import APP_VERSION, URL_GITHUB, URL_LATEST_API, URL_RELEASES
from . import net

NEWER, LATEST, NO_RELEASES, ERROR = "newer", "latest", "no_releases", "error"


@dataclass
class UpdateResult:
    status: str
    message: str
    current: str = APP_VERSION
    latest: str = ""
    url: str = URL_RELEASES

    @property
    def update_available(self) -> bool:
        return self.status == NEWER


_VER = re.compile(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-+._ ]*(.*))?$", re.I)


def parse_version(tag: str):
    m = _VER.match(tag or "")
    if not m:
        return None
    major, minor, patch, rest = m.groups()
    return (int(major), int(minor or 0), int(patch or 0), 0 if rest else 1, rest or "")


def is_newer(latest_tag: str, current: str = APP_VERSION) -> bool:
    a, b = parse_version(latest_tag), parse_version(current)
    return bool(a and b and a > b)


def _safe_release_url(url) -> str:
    return url if isinstance(url, str) and url.startswith(URL_GITHUB + "/") else URL_RELEASES


def check_latest(current: str = APP_VERSION, fetch=net.get) -> UpdateResult:
    try:
        resp = fetch(URL_LATEST_API, headers={"Accept": "application/vnd.github+json"}, max_bytes=1_000_000)
        data = json.loads(resp.body.decode("utf-8", "replace"))
    except net.NetError as exc:
        if "404" in str(exc):
            return UpdateResult(NO_RELEASES, "You're on the latest version (no releases published yet).", current)
        return UpdateResult(ERROR, f"Couldn't check: {exc}", current)
    except ValueError:
        return UpdateResult(ERROR, "GitHub sent a reply this version can't read.", current)
    tag = str(data.get("tag_name") or "") if isinstance(data, dict) else ""
    if not parse_version(tag):
        return UpdateResult(ERROR, "The latest release has a tag this version can't compare.", current, tag)
    url = _safe_release_url(data.get("html_url"))
    if is_newer(tag, current):
        return UpdateResult(NEWER, f"Version {tag.lstrip('vV')} is available (you have {current}).", current, tag, url)
    return UpdateResult(LATEST, f"You're on the latest version ({current}).", current, tag, url)
