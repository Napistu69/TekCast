"""Shared fixtures. Hand-written feeds, chapters, transcripts and OPML live in tests/fixtures (see its README);
test tones in tests/data. Nothing here goes online: "web" tests use a small HTTP server on 127.0.0.1.
libmpv tests use TEKCAST_LIBMPV when set (CI: the freshly built LGPL DLL), else whatever libmpv is found."""
from __future__ import annotations

import gzip
import http.server
import os
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).parent / "data"
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _data_dir(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("TEKCAST_DATA_DIR", str(tmp_path_factory.mktemp("data")))


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    return app


def pump(app, secs: float = 0.2, until=None):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.01)
    return until() if until is not None else True


@pytest.fixture(scope="session")
def mpv_lib():
    from tekcast.engine import mpv_ctypes
    lib = mpv_ctypes.load_library()
    if lib is None:
        pytest.skip("no libmpv on this machine")
    return lib


class Site:
    """A tiny local web server. routes: path -> bytes (or callable(handler) -> bytes). Records every request."""

    def __init__(self):
        self.routes: dict = {}
        self.etags: dict = {}
        self.requests: list[dict] = []
        site = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                site.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})
                body = site.routes.get(self.path)
                if callable(body):
                    body = body(self)
                if body is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                etag = site.etags.get(self.path)
                if etag and self.headers.get("If-None-Match") == etag:
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start = 0
                rng = self.headers.get("Range", "")
                if rng.startswith("bytes=") and rng.endswith("-"):
                    start = int(rng[6:-1])
                gz = "gzip" in self.headers.get("Accept-Encoding", "") and self.path.endswith(".gz.xml")
                payload = gzip.compress(body) if gz else body[start:]
                self.send_response(206 if start else 200)
                if etag:
                    self.send_header("ETag", etag)
                if gz:
                    self.send_header("Content-Encoding", "gzip")
                if start:
                    self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def site():
    s = Site()
    yield s
    s.close()


@pytest.fixture
def fixture_fetch():
    from tekcast.gui.demo import FixtureFetch
    return FixtureFetch(str(FIX), art=str(ROOT / "assets" / "tekcast.png"))
