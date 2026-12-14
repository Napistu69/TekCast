"""Feed reading: RSS basics, Podcasting 2.0 tags (person, funding, chapters, transcript, guid, medium), broken
feeds, and the liveItem / valueTimeSplit feed that 0.1 must read without breaking."""
import pytest

from conftest import FIX
from tekcast.core.feeds import FeedError, TranscriptLink, best_transcript, parse_duration, parse_feed, strip_html


def load(name):
    return (FIX / name).read_bytes()


def test_pc20_channel():
    f = parse_feed(load("feed_pc20.xml"), "https://grove.example/feed.xml")
    assert f.title == "Grove Radio" and f.author == "The Weaver"
    assert f.description == "Talks from the grove: tools, land and the Tribe."
    assert f.image == "https://grove.example/art.png"
    assert f.podcast_guid == "917393e3-1b1e-5cef-ace4-edaa54e1f810" and f.medium == "podcast"
    assert [(p.name, p.role, p.href) for p in f.persons] == [("The Weaver", "host", "https://grove.example/weaver")]
    assert [(x.url, x.label) for x in f.funding] == [("https://grove.example/support", "Support the grove")]


def test_pc20_items_newest_first_with_extras():
    f = parse_feed(load("feed_pc20.xml"))
    assert [e.title for e in f.episodes] == ["Episode 3: Seeds and signals", "Episode 2: Word-level transcript",
                                            "Episode 1: Plain RSS"]
    e3, e2, e1 = f.episodes
    assert (e3.duration, e2.duration, e1.duration) == (3723.0, 2723.0, 2710.0)
    assert e3.guid == "grove-ep-3" and e3.season == 1 and e3.number == 3
    assert (e3.enclosure_url, e3.enclosure_type, e3.enclosure_length) == ("https://grove.example/ep3.mp3",
                                                                         "audio/mpeg", 12345678)
    assert e3.chapters_url == "https://grove.example/ep3/chapters.json"
    assert e3.chapters_type == "application/json+chapters"
    assert [t.type for t in e3.transcripts] == ["text/html", "application/json", "text/vtt"]
    assert e3.transcripts[2].rel == "captions" and e3.transcripts[2].language == "en"
    assert [(p.name, p.role, p.group) for p in e3.persons] == [("Seed Keeper", "guest", "cast"),
                                                             ("Ink Hand", "editor", "writing")]
    assert [x.label for x in e3.funding] == ["Tip the guest"]
    assert "Full notes with a link." in e3.description and "<p>" not in e3.description
    assert e1.guid == "https://grove.example/ep1.mp3"          # no <guid>: the audio address is the identity
    assert e1.transcripts == [] and e1.chapters_url == ""


def test_live_item_and_value_time_split_feed_is_read_and_ignored():
    f = parse_feed(load("feed_live_value.xml"))
    assert f.title == "Live and Value Show"
    assert [e.title for e in f.episodes] == ["Music episode with time splits"]   # liveItem is a v0.2 feature


def test_broken_feed_still_gives_episodes():
    f = parse_feed(load("feed_broken.xml"), "https://broken.example/feed.xml")
    assert [e.title for e in f.episodes] == ["Still playable"]
    assert f.episodes[0].enclosure_url == "https://broken.example/1.mp3"
    assert f.warnings, "the user is told the feed had mistakes"


@pytest.mark.parametrize("data", [b"", b"   ", b"hello, not a feed", b"<html><body>hello</body></html>",
                                  b"<html><head><title>Hi</title><link rel='alternate' href='x'></head><body><p>x</p></body></html>",
                                  b'{"title": "json"}'])
def test_not_a_feed(data):
    with pytest.raises(FeedError):
        parse_feed(data)


@pytest.mark.parametrize("raw,secs", [("3723", 3723), ("1:02:03", 3723), ("62:03", 3723), ("45", 45),
                                      ("12.5", 12.5), ("", 0), (None, 0), ("abc", 0), ("-5", 0), ("1:2:3:4", 0)])
def test_parse_duration(raw, secs):
    assert parse_duration(raw) == secs


def test_best_transcript_prefers_timed_formats():
    links = [TranscriptLink("a.html", "text/html"), TranscriptLink("b.json", "application/json"),
             TranscriptLink("c.vtt", "text/vtt")]
    assert best_transcript(links).url == "c.vtt"
    assert best_transcript(links[:2]).url == "b.json"
    assert best_transcript([TranscriptLink("x.srt", ""), TranscriptLink("y.txt", "")]).url == "x.srt"
    assert best_transcript([]) is None


def test_strip_html():
    assert strip_html("<p>One &amp; two</p><p>Three<br>four</p><script>x()</script>") .split("\n") == ["One & two", "Three", "four"]


def test_new_show_with_no_episodes_yet_is_still_a_feed():
    f = parse_feed(b'<?xml version="1.0"?><rss version="2.0"><channel><title>New show</title></channel></rss>')
    assert f.title == "New show" and f.episodes == []
    assert parse_feed(b'<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title></feed>').title == "A"
