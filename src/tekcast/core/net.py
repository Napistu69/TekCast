"""All of TekCast's own web requests go through here (the player engine streams episodes itself).

Only http(s). An honest User-Agent naming TekCast (Podcast Index terms, section 4). Conditional GET for feeds:
send the ETag / Last-Modified from last time and accept "304 Not Modified" as "nothing new". Uses Python's own
urllib with the system's certificate store (Windows certificate store on Windows), so no extra packages."""
from __future__ import annotations

import gzip
import ssl
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .. import USER_AGENT

MAX_BYTES = 40 * 1024 * 1024        # a feed or chapters file bigger than this is refused
TIMEOUT = 25.0


class NetError(Exception):
    """Plain-language reason a request failed."""


@dataclass
class Response:
    status: int
    url: str
    headers: dict = field(default_factory=dict)   # lower-case names
    body: bytes = b""

    @property
    def not_modified(self) -> bool:
        return self.status == 304

    @property
    def etag(self) -> str:
        return self.headers.get("etag", "")

    @property
    def last_modified(self) -> str:
        return self.headers.get("last-modified", "")

    def text(self) -> str:
        return self.body.decode("utf-8", "replace")


def check_url(url: str) -> str:
    url = (url or "").strip()
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise NetError("That isn't a web address (it should start with https://).")
    return url


_ctx: ssl.SSLContext | None = None


def ssl_context() -> ssl.SSLContext:
    global _ctx
    if _ctx is None:
        _ctx = ssl.create_default_context()     # loads the operating system's trusted certificates
    return _ctx


def _decode(body: bytes, encoding: str) -> bytes:
    enc = (encoding or "").lower()
    try:
        if enc == "gzip":
            return gzip.decompress(body)
        if enc == "deflate":
            return zlib.decompress(body)
    except (OSError, zlib.error):
        pass
    return body


def get(url: str, headers: dict | None = None, etag: str = "", last_modified: str = "",
        timeout: float = TIMEOUT, max_bytes: int = MAX_BYTES) -> Response:
    url = check_url(url)
    h = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate", "Accept": "*/*"}
    if etag:
        h["If-None-Match"] = etag
    if last_modified:
        h["If-Modified-Since"] = last_modified
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    ctx = ssl_context() if url.lower().startswith("https:") else None
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            body = resp.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise NetError("The file is too big to be a podcast feed.")
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return Response(resp.status, resp.geturl(), hdrs, _decode(body, hdrs.get("content-encoding", "")))
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        exc.close()
        if exc.code == 304:
            return Response(304, url, hdrs, b"")
        raise NetError(_http_reason(exc.code)) from None
    except urllib.error.URLError as exc:
        raise NetError(f"Couldn't reach {urlsplit(url).netloc} ({_short(exc.reason)}).") from None
    except (TimeoutError, OSError) as exc:
        raise NetError(f"Couldn't reach {urlsplit(url).netloc} ({_short(exc)}).") from None


def _short(reason) -> str:
    text = str(reason)
    return text if len(text) < 90 else text[:87] + "…"


def _http_reason(code: int) -> str:
    return {401: "The server wants a password for this address (HTTP 401).",
            403: "The server refused this request (HTTP 403).",
            404: "Nothing found at that address (HTTP 404).",
            410: "That feed has been removed (HTTP 410).",
            429: "The server says too many requests; try again in a few minutes (HTTP 429)."}.get(
        code, f"The server answered with an error (HTTP {code}).")
