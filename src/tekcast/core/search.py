"""Find shows in the Podcast Index (podcastindex.org), the open podcast directory.

Two ways, both only when you press Search:
  * keyless (default): https://api.podcastindex.org/search?term=...  (Apple-style answer, no key needed)
  * your own free API key and secret (Settings > Search): /api/1.0/search/byterm, better results.
TekCast never ships a key (Podcast Index terms, section 4), never scrapes, and sends an honest User-Agent."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from urllib.parse import quote_plus

from . import net

KEYLESS_URL = "https://api.podcastindex.org/search?term={term}"
BYTERM_URL = "https://api.podcastindex.org/api/1.0/search/byterm?q={term}&max={max}"
MAX_RESULTS = 40


@dataclass(frozen=True)
class SearchResult:
    title: str
    author: str
    feed_url: str
    image: str = ""
    genre: str = ""
    episodes: int = 0


class SearchError(Exception):
    pass


def auth_headers(key: str, secret: str, now: int | None = None) -> dict:
    """Podcast Index API auth: X-Auth-Date (UTC epoch seconds), X-Auth-Key, Authorization = sha1(key+secret+date)."""
    epoch = str(int(time.time() if now is None else now))
    digest = hashlib.sha1((key + secret + epoch).encode("utf-8")).hexdigest()
    return {"X-Auth-Date": epoch, "X-Auth-Key": key, "Authorization": digest}


def parse_keyless(body: bytes | str) -> list[SearchResult]:
    try:
        data = json.loads(body)
    except ValueError:
        raise SearchError("The directory sent an answer TekCast can't read.") from None
    out = []
    for r in (data.get("results") or [])[:MAX_RESULTS] if isinstance(data, dict) else []:
        url = str(r.get("feedUrl") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            continue
        out.append(SearchResult(str(r.get("collectionName") or r.get("trackName") or url).strip(),
                                str(r.get("artistName") or "").strip(), url,
                                str(r.get("artworkUrl600") or r.get("artworkUrl100") or "").strip(),
                                str(r.get("primaryGenreName") or "").strip(), int(r.get("trackCount") or 0)))
    return out


def parse_byterm(body: bytes | str) -> list[SearchResult]:
    try:
        data = json.loads(body)
    except ValueError:
        raise SearchError("The directory sent an answer TekCast can't read.") from None
    if not isinstance(data, dict) or str(data.get("status", "true")).lower() == "false":
        raise SearchError(str(data.get("description") or "The directory refused the search.") if isinstance(data, dict)
                          else "The directory refused the search.")
    out = []
    for r in (data.get("feeds") or [])[:MAX_RESULTS]:
        url = str(r.get("url") or r.get("originalUrl") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            continue
        cats = r.get("categories") or {}
        genre = next(iter(cats.values()), "") if isinstance(cats, dict) else ""
        out.append(SearchResult(str(r.get("title") or url).strip(), str(r.get("author") or "").strip(), url,
                                str(r.get("artwork") or r.get("image") or "").strip(), str(genre),
                                int(r.get("episodeCount") or 0)))
    return out


def search(term: str, key: str = "", secret: str = "", fetch=net.get) -> list[SearchResult]:
    term = " ".join((term or "").split())
    if not term:
        return []
    try:
        if key and secret:
            resp = fetch(BYTERM_URL.format(term=quote_plus(term), max=MAX_RESULTS), headers=auth_headers(key, secret))
            return parse_byterm(resp.body)
        resp = fetch(KEYLESS_URL.format(term=quote_plus(term)))
        return parse_keyless(resp.body)
    except net.NetError as exc:
        raise SearchError(str(exc)) from None
