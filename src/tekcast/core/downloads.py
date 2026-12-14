"""Download episodes for offline listening. Resumes a half-finished download (HTTP Range) and never leaves a
broken file behind: data goes to <name>.part and is renamed only when complete."""
from __future__ import annotations

import os
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .. import USER_AGENT
from . import net

CHUNK = 256 * 1024
EXT_BY_TYPE = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
               "audio/aac": ".aac", "audio/ogg": ".ogg", "audio/opus": ".opus", "audio/flac": ".flac",
               "audio/wav": ".wav", "audio/x-wav": ".wav", "video/mp4": ".mp4", "video/webm": ".webm"}


class DownloadCancelled(Exception):
    pass


def safe_name(text: str, limit: int = 90) -> str:
    """A file or folder name that works on Windows: no reserved characters or names, no trailing dot/space."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text or "")
    s = re.sub(r"\s+", " ", s).strip(" .")[:limit].strip(" .")
    if not s or s.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                                            *(f"LPT{i}" for i in range(1, 10))}:
        s = f"_{s}" if s else "episode"
    return s


def file_ext(url: str, mime: str) -> str:
    ext = os.path.splitext(urlsplit(url).path)[1].lower()
    if re.fullmatch(r"\.[a-z0-9]{2,5}", ext or ""):
        return ext
    return EXT_BY_TYPE.get((mime or "").split(";")[0].strip().lower(), ".mp3")


def target_path(folder: str | Path, show: str, title: str, episode_id: int, url: str, mime: str) -> Path:
    return Path(folder) / safe_name(show, 60) / f"{safe_name(title, 80)} [{episode_id}]{file_ext(url, mime)}"


def download(url: str, dest: str | Path, progress=None, cancel: threading.Event | None = None,
             timeout: float = 30.0) -> Path:
    """Fetch url to dest. progress(done_bytes, total_bytes_or_0). Raises net.NetError or DownloadCancelled."""
    url = net.check_url(url)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(url, headers=headers)
    ctx = net.ssl_context() if url.lower().startswith("https:") else None
    try:
        resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 416 and have:           # we already have every byte
            os.replace(part, dest)
            return dest
        raise net.NetError(net._http_reason(exc.code)) from None
    except (urllib.error.URLError, OSError) as exc:
        raise net.NetError(f"Couldn't reach {urlsplit(url).netloc} ({net._short(getattr(exc, 'reason', exc))}).") from None
    with resp:
        if have and resp.status != 206:        # server ignored Range: start over
            have = 0
        length = int(resp.headers.get("Content-Length") or 0)
        total = have + length if length else 0
        done = have
        with open(part, "ab" if have else "wb") as fh:
            while True:
                if cancel is not None and cancel.is_set():
                    raise DownloadCancelled()
                try:
                    chunk = resp.read(CHUNK)
                except (OSError, TimeoutError) as exc:
                    raise net.NetError(f"The download stopped ({net._short(exc)}). Try again to continue.") from None
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    if total and done < total:
        raise net.NetError("The download ended early. Try again to continue where it stopped.")
    os.replace(part, dest)
    return dest
