"""Web requests against a local server: honest User-Agent, gzip, plain-language errors, and conditional GET
(ETag / If-Modified-Since -> 304) through a full feed refresh."""
import pytest

from conftest import FIX
from tekcast import APP_VERSION
from tekcast.core import net
from tekcast.core.refresh import refresh_feed, subscribe
from tekcast.core.store import Store


def test_user_agent_names_tekcast(site):
    site.routes["/a"] = b"ok"
    r = net.get(site.url("/a"))
    assert r.status == 200 and r.body == b"ok"
    ua = site.requests[0]["headers"]["user-agent"]
    assert ua.startswith(f"TekCast/{APP_VERSION}") and "python" not in ua.lower() and "mozilla" not in ua.lower()


def test_gzip_is_decoded(site):
    site.routes["/feed.gz.xml"] = b"<rss>hello</rss>"
    assert net.get(site.url("/feed.gz.xml")).body == b"<rss>hello</rss>"


def test_conditional_get_returns_304(site):
    site.routes["/f"] = b"feed"
    site.etags["/f"] = '"v1"'
    first = net.get(site.url("/f"))
    assert first.status == 200 and first.etag == '"v1"'
    second = net.get(site.url("/f"), etag=first.etag, last_modified="Sat, 12 Dec 2026 10:00:00 GMT")
    assert second.not_modified and second.body == b""
    h = site.requests[1]["headers"]
    assert h["if-none-match"] == '"v1"' and h["if-modified-since"] == "Sat, 12 Dec 2026 10:00:00 GMT"


def test_errors_are_plain_language(site):
    with pytest.raises(net.NetError, match="Nothing found"):
        net.get(site.url("/missing"))
    with pytest.raises(net.NetError, match="Couldn't reach"):
        net.get("http://127.0.0.1:9/never", timeout=2)
    for bad in ("ftp://x/rss", "file:///etc/passwd", "javascript:alert(1)", "grove.example/rss", ""):
        with pytest.raises(net.NetError):
            net.check_url(bad)


def test_refresh_uses_conditional_get_and_finds_new_episodes(site, tmp_path):
    feed = (FIX / "feed_pc20.xml").read_text(encoding="utf-8")
    site.routes["/feed.xml"] = feed.encode()
    site.etags["/feed.xml"] = '"one"'
    store = Store(tmp_path / "lib.db")
    res = subscribe(store, site.url("/feed.xml"))
    assert res.status == "updated" and res.title == "Grove Radio" and res.new_episode_ids == []
    fid = res.feed_id
    assert store.feed(fid).etag == '"one"'
    again = refresh_feed(store, fid)
    assert again.status == "not_modified"
    assert site.requests[-1]["headers"]["if-none-match"] == '"one"'
    # the show publishes episode 4
    item = ("<item><title>Episode 4: New</title><guid>grove-ep-4</guid><pubDate>Sat, 12 Dec 2026 15:00:00 GMT"
            "</pubDate><enclosure url=\"https://grove.example/ep4.mp3\" type=\"audio/mpeg\"/></item>")
    site.routes["/feed.xml"] = feed.replace("<item>", item + "<item>", 1).encode()
    site.etags["/feed.xml"] = '"two"'
    new = refresh_feed(store, fid)
    assert new.status == "updated" and len(new.new_episode_ids) == 1
    assert store.episode(new.new_episode_ids[0]).title == "Episode 4: New"
    assert store.feed(fid).etag == '"two"' and store.counts()["episodes"] == 4


def test_subscribe_to_a_bad_address_adds_nothing(site, tmp_path):
    site.routes["/notfeed"] = b"<html><body>hello</body></html>"
    store = Store(tmp_path / "lib.db")
    for url in (site.url("/notfeed"), site.url("/404")):
        assert subscribe(store, url).status == "error"
    assert store.feeds() == []


def test_refresh_error_is_remembered(site, tmp_path):
    site.routes["/feed.xml"] = (FIX / "feed_pc20.xml").read_bytes()
    store = Store(tmp_path / "lib.db")
    fid = subscribe(store, site.url("/feed.xml")).feed_id
    del site.routes["/feed.xml"]
    res = refresh_feed(store, fid)
    assert res.status == "error" and "404" in res.message
    assert "404" in store.feed(fid).last_error
