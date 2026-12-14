"""Search (keyless + your own key), downloads that resume, the update check, settings."""
import hashlib
import json
import threading

import pytest

from conftest import FIX
from tekcast import APP_VERSION, URL_GITHUB, URL_RELEASES
from tekcast.core import net, search, updates
from tekcast.core.downloads import DownloadCancelled, download, file_ext, safe_name, target_path
from tekcast.core.settings import Settings


class Spy:
    def __init__(self, body=b"{}", exc=None):
        self.body, self.exc, self.calls = body, exc, []

    def __call__(self, url, headers=None, **kw):
        self.calls.append((url, dict(headers or {})))
        if self.exc:
            raise self.exc
        return net.Response(200, url, {}, self.body)


# ---- search -------------------------------------------------------------------------------------------------
def test_auth_headers_match_podcast_index_formula():
    h = search.auth_headers("KEY", "SECRET", now=1700000000)
    assert h == {"X-Auth-Date": "1700000000", "X-Auth-Key": "KEY",
                 "Authorization": hashlib.sha1(b"KEYSECRET1700000000").hexdigest()}


def test_keyless_search_reads_real_directory_answer():
    spy = Spy((FIX / "keyless_search.json").read_bytes())
    res = search.search("  grove   radio ", fetch=spy)
    assert spy.calls[0][0] == "https://api.podcastindex.org/search?term=grove+radio"
    assert spy.calls[0][1] == {}                                    # no key, no auth headers
    assert len(res) == 3 and all(r.feed_url.startswith(("http://", "https://")) for r in res)
    assert all(r.title for r in res)


def test_own_key_search_signs_request_and_keeps_secret_out_of_the_address():
    body = json.dumps({"status": "true", "feeds": [
        {"title": "Grove Radio", "author": "W", "url": "https://grove.example/feed.xml", "episodeCount": 3,
         "categories": {"1": "Technology"}},
        {"title": "Bad", "url": "ftp://bad/rss"}]}).encode()
    spy = Spy(body)
    res = search.search("grove", "mykey", "mysecret", fetch=spy)
    url, headers = spy.calls[0]
    assert url.startswith("https://api.podcastindex.org/api/1.0/search/byterm?q=grove")
    assert "mysecret" not in url and "mykey" not in url
    assert headers["X-Auth-Key"] == "mykey" and len(headers["Authorization"]) == 40
    assert [(r.title, r.genre, r.episodes) for r in res] == [("Grove Radio", "Technology", 3)]


def test_search_errors_are_plain():
    with pytest.raises(search.SearchError, match="Couldn't reach"):
        search.search("x", fetch=Spy(exc=net.NetError("Couldn't reach api.podcastindex.org.")))
    with pytest.raises(search.SearchError):
        search.search("x", fetch=Spy(b"<html>"))
    with pytest.raises(search.SearchError, match="bad key"):
        search.search("x", "k", "s", fetch=Spy(b'{"status": "false", "description": "bad key"}'))
    assert search.search("   ", fetch=Spy()) == []


# ---- downloads ----------------------------------------------------------------------------------------------
def test_windows_safe_names():
    assert safe_name('Ep 1: "What?" <now>/later') == "Ep 1 What now later"
    assert safe_name("CON") == "_CON" and safe_name("...") == "episode" and safe_name("nul.txt") == "_nul.txt"
    assert file_ext("https://x/a.m4a?t=1", "") == ".m4a" and file_ext("https://x/stream", "audio/ogg") == ".ogg"
    p = target_path("/d", "Grove: Radio", "Ep/3", 7, "https://x/ep3.mp3", "audio/mpeg")
    assert p.as_posix() == "/d/Grove Radio/Ep 3 [7].mp3"


def test_download_full_and_resume(site, tmp_path):
    data = bytes(range(256)) * 4000                         # ~1 MB
    site.routes["/ep.mp3"] = data
    dest = tmp_path / "show" / "ep.mp3"
    seen = []
    assert download(site.url("/ep.mp3"), dest, lambda d, t: seen.append((d, t))) == dest
    assert dest.read_bytes() == data and seen[-1] == (len(data), len(data))
    assert not dest.with_name("ep.mp3.part").exists()
    # resume: half the file is already there
    dest2 = tmp_path / "ep2.mp3"
    part = tmp_path / "ep2.mp3.part"
    part.write_bytes(data[:300000])
    download(site.url("/ep.mp3"), dest2)
    assert dest2.read_bytes() == data
    assert site.requests[-1]["headers"]["range"] == "bytes=300000-"


def test_download_cancel_keeps_part_for_later(site, tmp_path):
    site.routes["/big.mp3"] = b"x" * (3 * 1024 * 1024)
    stop = threading.Event()
    stop.set()
    with pytest.raises(DownloadCancelled):
        download(site.url("/big.mp3"), tmp_path / "big.mp3", cancel=stop)
    assert not (tmp_path / "big.mp3").exists()


def test_download_refuses_other_schemes(tmp_path):
    for bad in ("file:///etc/passwd", "ftp://x/a.mp3", "udp://127.0.0.1:9"):
        with pytest.raises(net.NetError):
            download(bad, tmp_path / "x.mp3")


# ---- updates -------------------------------------------------------------------------------------------------
def test_update_check_states():
    newer = Spy(json.dumps({"tag_name": "v9.0.0", "html_url": URL_GITHUB + "/releases/tag/v9.0.0"}).encode())
    r = updates.check_latest("0.1.0", fetch=newer)
    assert r.update_available and r.latest == "v9.0.0" and r.url.startswith(URL_GITHUB)
    assert newer.calls[0][0] == "https://api.github.com/repos/Napistu69/TekCast/releases/latest"
    same = Spy(json.dumps({"tag_name": f"v{APP_VERSION}", "html_url": "https://evil.example/"}).encode())
    r = updates.check_latest(fetch=same)
    assert r.status == updates.LATEST and r.url == URL_RELEASES          # never link off GitHub
    assert updates.check_latest(fetch=Spy(exc=net.NetError("Nothing found there (404)."))).status == updates.NO_RELEASES
    assert updates.check_latest(fetch=Spy(exc=net.NetError("Couldn't reach"))).status == updates.ERROR
    assert updates.is_newer("v0.1.1", "0.1.0") and not updates.is_newer("0.1.0-beta", "0.1.0")


# ---- settings ------------------------------------------------------------------------------------------------
def test_settings_round_trip_clamp_and_secret_hidden(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"speed": 9, "volume": -3, "skip_back": 7, "engine": "vlc", "drawer_tab": "x",
                             "pi_key": " k ", "pi_secret": " s3cr3t ", "single_instance": "yes"}), encoding="utf-8")
    s = Settings.load(p)
    assert (s.speed, s.volume, s.skip_back, s.engine, s.drawer_tab) == (3.0, 0, 15, "auto", "chapters")
    assert s.single_instance is True                         # wrong type ignored, default kept
    assert s.has_pi_key and "s3cr3t" not in repr(s)
    s.speed = 0.1
    s.save()
    assert Settings.load(p).speed == 0.5
    d = Settings()
    assert d.refresh_on_start is False and d.check_updates_on_startup is False     # never online by itself
    assert d.single_instance and d.global_media_keys
