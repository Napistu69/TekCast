"""OPML: forgiving import from other apps, and an export that imports back unchanged."""
import pytest

from conftest import FIX
from tekcast.core.opml import OpmlError, OpmlFeed, parse_opml, write_opml


def test_import_from_another_app():
    feeds = parse_opml((FIX / "other_app.opml").read_bytes())
    assert [(f.title, f.xml_url) for f in feeds] == [
        ("Grove Radio", "https://grove.example/feed.xml"),
        ("No Title Attribute", "https://notitle.example/rss"),
        ("Just a link", "https://link.example/rss"),
        ('Ampersand & Quotes "Show"', "https://amp.example/rss?a=1&b=2")]
    assert feeds[0].html_url == "https://grove.example/"


def test_round_trip():
    original = [OpmlFeed("Grove Radio", "https://grove.example/feed.xml", "https://grove.example/"),
                OpmlFeed('Tricky <&> "name"', "https://amp.example/rss?a=1&b=2"),
                OpmlFeed("Ünïcödé ॐ", "https://unicode.example/rss")]
    text = write_opml(original)
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>') and '<opml version="2.0">' in text
    assert parse_opml(text) == original
    assert parse_opml(text.encode("utf-8")) == original


@pytest.mark.parametrize("bad", [b"<html><body/></html>", b"not xml at all", b""])
def test_not_opml(bad):
    with pytest.raises(OpmlError):
        parse_opml(bad)
