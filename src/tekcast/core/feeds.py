"""Read a podcast feed: the show, its episodes, and the Podcasting 2.0 extras TekCast uses in v0.1.

feedparser (BSD) reads the RSS/Atom basics and copes with broken feeds. A second, strict pass with Python's own
XML reader picks up the Podcasting 2.0 tags (namespace https://podcastindex.org/namespace/1.0):
podcast:chapters, podcast:transcript, podcast:person, podcast:funding, podcast:guid, podcast:medium.
When a feed is too broken for the strict pass, the episodes still load, just without those extras.
(podcast:value, liveItem and podroll are read in later versions.)"""
from __future__ import annotations

import calendar
import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import feedparser

PC_NS = "https://podcastindex.org/namespace/1.0"
PC_NS_ALT = ("https://podcastindex.org/namespace/1.0", "http://podcastindex.org/namespace/1.0",
             "https://github.com/Podcastindex-org/podcast-namespace/blob/main/docs/1.0.md")
ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
AUDIO_HINT = re.compile(r"\.(mp3|m4a|m4b|aac|ogg|oga|opus|flac|wav|mp4|webm)(\?|$)", re.I)


@dataclass
class Person:
    name: str
    role: str = "host"
    group: str = "cast"
    href: str = ""
    img: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "role": self.role, "group": self.group, "href": self.href, "img": self.img}


@dataclass
class Funding:
    url: str
    label: str = ""

    def to_dict(self) -> dict:
        return {"url": self.url, "label": self.label}


@dataclass
class TranscriptLink:
    url: str
    type: str = ""
    language: str = ""
    rel: str = ""

    def to_dict(self) -> dict:
        return {"url": self.url, "type": self.type, "language": self.language, "rel": self.rel}


@dataclass
class Episode:
    guid: str
    title: str
    published: float = 0.0          # UTC epoch seconds, 0 = unknown
    duration: float = 0.0           # seconds, 0 = unknown
    enclosure_url: str = ""
    enclosure_type: str = ""
    enclosure_length: int = 0
    description: str = ""
    link: str = ""
    image: str = ""
    chapters_url: str = ""
    chapters_type: str = ""
    transcripts: list[TranscriptLink] = field(default_factory=list)
    persons: list[Person] = field(default_factory=list)
    funding: list[Funding] = field(default_factory=list)
    season: int = 0
    number: int = 0


@dataclass
class Feed:
    url: str
    title: str = ""
    author: str = ""
    description: str = ""
    link: str = ""
    image: str = ""
    podcast_guid: str = ""
    medium: str = "podcast"
    persons: list[Person] = field(default_factory=list)
    funding: list[Funding] = field(default_factory=list)
    episodes: list[Episode] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class FeedError(Exception):
    pass


# ---- small helpers ------------------------------------------------------------------------------------------
def parse_duration(value) -> float:
    """itunes:duration: '3723', '1:02:03', '62:03', '3723.5'. Anything else: 0."""
    if value is None:
        return 0.0
    s = str(value).strip()
    if not s:
        return 0.0
    try:
        if ":" in s:
            parts = [float(p) for p in s.split(":")]
            if len(parts) > 3 or any(p < 0 for p in parts):
                return 0.0
            total = 0.0
            for p in parts:
                total = total * 60 + p
            return total
        v = float(s)
        return v if v >= 0 else 0.0
    except ValueError:
        return 0.0


def _int(value) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def strip_html(html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", html or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    import html as _html
    text = _html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _pc(tag: str) -> list[str]:
    return [f"{{{ns}}}{tag}" for ns in PC_NS_ALT]


def _find_all(el, tag: str):
    out = []
    for t in _pc(tag):
        out.extend(el.findall(t))
    return out


def _person(el) -> Person | None:
    name = _clean(el.text)
    if not name:
        return None
    return Person(name, (el.get("role") or "host").strip().lower(), (el.get("group") or "cast").strip().lower(),
                  (el.get("href") or "").strip(), (el.get("img") or "").strip())


def _funding(el) -> Funding | None:
    url = (el.get("url") or "").strip()
    if not url.lower().startswith(("https://", "http://")):
        return None
    return Funding(url, _clean(el.text)[:128])


def _pc_extras(el) -> dict:
    """Podcasting 2.0 children of a <channel> or an <item>."""
    out: dict = {"persons": [], "funding": [], "transcripts": []}
    for p in _find_all(el, "person"):
        person = _person(p)
        if person:
            out["persons"].append(person)
    for f in _find_all(el, "funding"):
        fund = _funding(f)
        if fund:
            out["funding"].append(fund)
    for t in _find_all(el, "transcript"):
        url = (t.get("url") or "").strip()
        if url:
            out["transcripts"].append(TranscriptLink(url, (t.get("type") or "").strip().lower(),
                                                     (t.get("language") or "").strip(), (t.get("rel") or "").strip()))
    ch = _find_all(el, "chapters")
    if ch and (ch[0].get("url") or "").strip():
        out["chapters"] = ((ch[0].get("url") or "").strip(), (ch[0].get("type") or "").strip().lower())
    g = _find_all(el, "guid")
    if g and _clean(g[0].text):
        out["podcast_guid"] = _clean(g[0].text)
    m = _find_all(el, "medium")
    if m and _clean(m[0].text):
        out["medium"] = _clean(m[0].text).lower()
    return out


def _item_key(guid: str, enclosure: str, title: str) -> str:
    return guid or enclosure or title


def _strict_pass(data: bytes) -> tuple[dict, dict[str, dict]] | None:
    try:
        root = ET.fromstring(data)       # stdlib expat: no external entities, guarded against entity bombs
    except ET.ParseError:
        return None
    channel = root.find("channel")
    if channel is None:
        return None
    chan = _pc_extras(channel)
    items: dict[str, dict] = {}
    for it in channel.findall("item"):
        guid = _clean(it.findtext("guid"))
        enc = it.find("enclosure")
        enc_url = (enc.get("url") or "").strip() if enc is not None else ""
        items[_item_key(guid, enc_url, _clean(it.findtext("title")))] = _pc_extras(it)
    return chan, items


def _enclosure(entry) -> tuple[str, str, int]:
    for enc in entry.get("enclosures", []) or []:
        href = (enc.get("href") or enc.get("url") or "").strip()
        typ = (enc.get("type") or "").lower()
        if href and (typ.startswith(("audio/", "video/")) or AUDIO_HINT.search(href) or not typ):
            return href, typ, _int(enc.get("length"))
    for link in entry.get("links", []) or []:
        if link.get("rel") == "enclosure" and link.get("href"):
            return link["href"].strip(), (link.get("type") or "").lower(), _int(link.get("length"))
    return "", "", 0


def _published(entry) -> float:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            try:
                return float(calendar.timegm(t))
            except (TypeError, ValueError, OverflowError):
                pass
    return 0.0


def _image(obj) -> str:
    img = obj.get("image")
    if isinstance(img, dict):
        return (img.get("href") or img.get("url") or "").strip()
    return ""


def parse_feed(data: bytes, url: str = "") -> Feed:
    if not data or not data.strip():
        raise FeedError("The address answered with an empty page, not a podcast feed.")
    parsed = feedparser.parse(data)
    # feedparser reads almost anything (an HTML page comes back with a "summary"), so the only reliable sign of a
    # feed is that it recognised an RSS, Atom or RDF document: parsed.version is "" for everything else.
    if not parsed.get("version"):
        raise FeedError("That address is a web page, not a podcast feed. Look for an RSS or feed link on the page.")
    f = parsed.feed
    feed = Feed(url=url, title=_clean(f.get("title")) or url, author=_clean(f.get("author") or f.get("itunes_author")),
                description=strip_html(f.get("summary") or f.get("subtitle") or ""), link=(f.get("link") or "").strip(),
                image=_image(f))
    if parsed.get("bozo"):
        feed.warnings.append("The feed has mistakes in it; TekCast read what it could.")
    strict = _strict_pass(data)
    chan, items = strict if strict else ({}, {})
    feed.persons = chan.get("persons", [])
    feed.funding = chan.get("funding", [])
    feed.podcast_guid = chan.get("podcast_guid", "")
    feed.medium = chan.get("medium", "podcast")
    seen: set[str] = set()
    for e in parsed.entries:
        enc_url, enc_type, enc_len = _enclosure(e)
        title = _clean(e.get("title")) or "Untitled episode"
        raw_guid = _clean(e.get("id") or e.get("guid"))
        guid = raw_guid or enc_url or e.get("link") or hashlib.sha1(f"{title}|{_published(e)}".encode()).hexdigest()
        if guid in seen:
            continue
        seen.add(guid)
        ex = items.get(_item_key(raw_guid, enc_url, title), {})
        content = ""
        if e.get("content"):
            content = e.content[0].get("value", "")
        ep = Episode(guid=guid, title=title, published=_published(e), duration=parse_duration(e.get("itunes_duration")),
                     enclosure_url=enc_url, enclosure_type=enc_type, enclosure_length=enc_len,
                     description=strip_html(content or e.get("summary") or ""), link=(e.get("link") or "").strip(),
                     image=_image(e), season=_int(e.get("itunes_season")), number=_int(e.get("itunes_episode")))
        if "chapters" in ex:
            ep.chapters_url, ep.chapters_type = ex["chapters"]
        ep.transcripts = ex.get("transcripts", [])
        ep.persons = ex.get("persons", [])
        ep.funding = ex.get("funding", [])
        feed.episodes.append(ep)
    feed.episodes.sort(key=lambda x: x.published, reverse=True)
    return feed


TRANSCRIPT_PREFERENCE = ("text/vtt", "application/json", "application/x-subrip", "application/srt", "text/srt",
                         "text/html", "text/plain")


def best_transcript(links: list[TranscriptLink]) -> TranscriptLink | None:
    """Pick the timed transcript TekCast can follow best: WebVTT, then JSON, then SRT, then untimed text."""
    def rank(t: TranscriptLink) -> int:
        typ = t.type.split(";")[0].strip()
        if not typ:
            low = t.url.lower().split("?")[0]
            typ = {"vtt": "text/vtt", "json": "application/json", "srt": "application/x-subrip",
                   "html": "text/html", "txt": "text/plain"}.get(low.rsplit(".", 1)[-1], "")
        return TRANSCRIPT_PREFERENCE.index(typ) if typ in TRANSCRIPT_PREFERENCE else len(TRANSCRIPT_PREFERENCE)
    cands = [t for t in links if t.url]
    return min(cands, key=rank) if cands else None
