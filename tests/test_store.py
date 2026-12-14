"""The library database: refreshes never touch your listening state; queue order; cache; removal."""
from conftest import FIX
from tekcast.core.feeds import parse_feed
from tekcast.core.store import Store


def make(tmp_path):
    s = Store(tmp_path / "lib.db")
    fid = s.add_feed("https://grove.example/feed.xml")
    s.apply_feed(fid, parse_feed((FIX / "feed_pc20.xml").read_bytes()), '"e"', "lm")
    return s, fid


def test_refresh_keeps_position_played_and_downloads(tmp_path):
    s, fid = make(tmp_path)
    eps = s.episodes(fid)
    s.set_position(eps[0].id, 123.0)
    s.set_played(eps[1].id)
    s.set_local_path(eps[2].id, "/x/ep1.mp3")
    new = s.apply_feed(fid, parse_feed((FIX / "feed_pc20.xml").read_bytes()))
    assert new == []
    again = {e.guid: e for e in s.episodes(fid)}
    assert again["grove-ep-3"].position == 123.0
    assert again["grove-ep-2"].played and again["grove-ep-2"].position == 0
    assert again["https://grove.example/ep1.mp3"].local_path == "/x/ep1.mp3"


def test_episode_rows_round_trip_pc20_data(tmp_path):
    s, fid = make(tmp_path)
    e3 = next(e for e in s.episodes(fid) if e.guid == "grove-ep-3")
    assert e3.feed_title == "Grove Radio" and e3.feed_image == "https://grove.example/art.png"
    assert [p.name for p in e3.person_list()] == ["Seed Keeper", "Ink Hand"]
    assert [f.url for f in e3.funding_list()] == ["https://seeds.example/tip"]
    assert [t.type for t in e3.transcript_links()] == ["text/html", "application/json", "text/vtt"]
    assert e3.source() == "https://grove.example/ep3.mp3" and not e3.downloaded
    f = s.feed(fid)
    assert f.persons[0]["name"] == "The Weaver" and f.funding[0]["label"] == "Support the grove"
    assert (f.etag, f.last_modified) == ('"e"', "lm")


def test_source_is_the_download_when_present(tmp_path):
    s, fid = make(tmp_path)
    e = s.episodes(fid)[0]
    p = tmp_path / "ep.mp3"
    p.write_bytes(b"x")
    s.set_local_path(e.id, str(p))
    assert s.episode(e.id).source() == str(p) and s.episode(e.id).downloaded
    p.unlink()
    assert s.episode(e.id).source() == e.enclosure_url          # file gone: stream again


def test_queue_order(tmp_path):
    s, fid = make(tmp_path)
    a, b, c = [e.id for e in s.episodes(fid)]
    s.enqueue(a)
    s.enqueue(b)
    s.enqueue(c, front=True)
    assert s.queue_ids() == [c, a, b]
    s.move_in_queue(b, -1)
    assert s.queue_ids() == [c, b, a]
    s.move_in_queue(c, -5)
    assert s.queue_ids() == [c, b, a]
    assert s.next_in_queue(c) == b and s.next_in_queue(a) is None and s.next_in_queue(None) == c
    s.enqueue(a)                                              # already queued: moves to the end, no duplicate
    assert s.queue_ids() == [c, b, a]
    s.dequeue(b)
    assert s.queue_ids() == [c, a]
    s.clear_queue()
    assert s.queue_ids() == []


def test_cache_and_remove_feed_cascades(tmp_path):
    s, fid = make(tmp_path)
    s.cache_put("https://x/chapters.json", "chapters", b"{}")
    assert s.cache_get("https://x/chapters.json") == b"{}" and s.cache_get("nope") is None
    s.enqueue(s.episodes(fid)[0].id)
    s.remove_feed(fid)
    assert s.counts() == {"feeds": 0, "episodes": 0, "queue": 0, "downloads": 0}
