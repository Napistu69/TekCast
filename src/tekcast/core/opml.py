"""OPML import and export (the file other podcast apps use to move subscriptions).

Import is forgiving: nested folders, any letter case in xmlUrl, missing titles, duplicate feeds, a BOM.
Export writes OPML 2.0 with one outline per show (type="rss", text, title, xmlUrl, htmlUrl)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from xml.sax.saxutils import quoteattr


@dataclass(frozen=True)
class OpmlFeed:
    title: str
    xml_url: str
    html_url: str = ""


class OpmlError(ValueError):
    pass


def _attr(el, name: str) -> str:
    low = name.lower()
    for k, v in el.attrib.items():
        if k.lower() == low:
            return (v or "").strip()
    return ""


def parse_opml(data: bytes | str) -> list[OpmlFeed]:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    try:
        root = ET.fromstring(raw.lstrip(b"\xef\xbb\xbf \r\n\t"))
    except ET.ParseError as exc:
        raise OpmlError(f"This OPML file can't be read ({exc}).") from None
    if root.tag.lower() != "opml":
        raise OpmlError("This file isn't OPML (no <opml> at the top).")
    out, seen = [], set()
    for el in root.iter():
        if el.tag.lower() != "outline":
            continue
        url = _attr(el, "xmlUrl") or (_attr(el, "url") if _attr(el, "type").lower() in ("rss", "link") else "")
        if not url.lower().startswith(("http://", "https://")):
            continue
        key = url.rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        out.append(OpmlFeed(_attr(el, "title") or _attr(el, "text") or url, url, _attr(el, "htmlUrl")))
    return out


def write_opml(feeds: list[OpmlFeed], title: str = "TekCast subscriptions") -> str:
    now = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<opml version="2.0">', "  <head>",
             f"    <title>{_esc(title)}</title>", f"    <dateCreated>{now}</dateCreated>", "  </head>", "  <body>"]
    for f in feeds:
        attrs = f'type="rss" text={quoteattr(f.title)} title={quoteattr(f.title)} xmlUrl={quoteattr(f.xml_url)}'
        if f.html_url:
            attrs += f" htmlUrl={quoteattr(f.html_url)}"
        lines.append(f"    <outline {attrs}/>")
    lines += ["  </body>", "</opml>", ""]
    return "\n".join(lines)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
