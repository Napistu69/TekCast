"""Demo library for screenshots and tests: serves the hand-written fixtures in tests/fixtures as if they came from
the web (nothing goes online), subscribes to them, and starts the 20-second test tone with chapters and a
transcript. Used by --smoke-screenshot --demo and by the GUI tests."""
from __future__ import annotations

import os
import time

from ..core import net
from ..core.search import SearchResult

GROVE = "https://grove.example/feed.xml"
LIVE = "https://live.example/feed.xml"
ART = "https://grove.example/art.png"


class FixtureFetch:
    """Drop-in for net.get that answers from local files. Unknown addresses raise net.NetError (HTTP 404)."""

    def __init__(self, fixtures: str, data: str | None = None, art: str | None = None):
        self.fixtures = fixtures
        self.calls: list[tuple[str, dict]] = []
        f = lambda n: os.path.join(fixtures, n)  # noqa: E731
        self.routes = {
            GROVE: f("feed_pc20.xml"), LIVE: f("feed_live_value.xml"),
            "https://broken.example/feed.xml": f("feed_broken.xml"),
            "https://grove.example/ep3/chapters.json": f("chapters.json"),
            "https://grove.example/ep3/transcript.vtt": f("transcript.vtt"),
            "https://grove.example/ep3/transcript.json": f("transcript.json"),
            "https://grove.example/ep2/words.json": f("words.json"),
        }
        if art:
            self.routes[ART] = art

    def __call__(self, url, headers=None, etag="", last_modified="", timeout=0, max_bytes=net.MAX_BYTES):
        self.calls.append((url, {"etag": etag, "last_modified": last_modified, **(headers or {})}))
        path = self.routes.get(url)
        if path is None or not os.path.isfile(path):
            raise net.NetError(net._http_reason(404))
        with open(path, "rb") as fh:
            body = fh.read()
        tag = f'"{os.path.getsize(path)}-{int(os.path.getmtime(path))}"'
        if etag and etag == tag:
            return net.Response(304, url, {"etag": tag}, b"")
        return net.Response(200, url, {"etag": tag}, body)


def pump(app, secs: float, until=None):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.01)
    return until() if until is not None else True


def populate(win, fixtures: str, app, play: bool = True, at: float = 8.2) -> None:
    root = os.path.dirname(os.path.abspath(fixtures))
    sample = os.path.join(root, "data", "sample.mp3")
    art = os.path.join(os.path.dirname(root), "assets", "tekcast.png")
    win.fetch = FixtureFetch(fixtures, art=art if os.path.isfile(art) else None)
    win.subscribe_url(GROVE)
    pump(app, 10, until=lambda: not win.busy)
    win.subscribe_url(LIVE)
    pump(app, 10, until=lambda: not win.busy)
    feed = next(f for f in win.store.feeds() if f.url == GROVE)
    eps = win.store.episodes(feed.id)
    ep3 = next(e for e in eps if e.guid == "grove-ep-3")
    if os.path.isfile(sample):
        win.store.set_local_path(ep3.id, sample)
    for e in eps:
        if e.id != ep3.id:
            win.store.enqueue(e.id)
    win.store.set_position(eps[-1].id, 600)
    win.selected_feed = feed.id
    win.search_results = [SearchResult("Grove Radio", "The Weaver", GROVE, "", "Technology", 3),
                          SearchResult("Homestead Hour", "Feathered Shepherd", "https://homestead.example/rss", "",
                                       "Leisure", 120),
                          SearchResult("Ancient Tongues", "Tablet Tutor", "https://tongues.example/rss", "",
                                       "Education", 48)]
    win.search_note = "3 shows found."
    if play:
        win.play_episode(ep3.id)
        pump(app, 8, until=lambda: win.backend is not None and win.backend.duration > 0 and not win.busy)
        win.backend.pause()
        win.seek(at)
        pump(app, 1.0, until=lambda: abs(win.position() - at) < 0.3)
    pump(app, 5, until=lambda: not win.busy)
    win.hide_toast()
    win.refresh_pages()
    pump(app, 0.3)
