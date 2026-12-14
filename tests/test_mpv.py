"""libmpv engine: plays mp3/opus/m4a, file chapters, speed with pitch kept, http streaming, and the address
lock-down (only file / http / https may be opened). CI runs this with TEKCAST_LIBMPV = the freshly built LGPL DLL."""
import time

import pytest

from conftest import DATA, pump

pytestmark = pytest.mark.mpv


@pytest.fixture
def backend(qapp, mpv_lib):
    from tekcast.engine.mpv_backend import MpvBackend
    b = MpvBackend(silent=True)
    yield b
    b.close()


def load(qapp, b, src, secs=10):
    b.load(str(src))
    return pump(qapp, secs, until=lambda: b.duration > 0)


def test_every_safety_option_is_accepted(backend):
    # A lean LGPL build has no Lua/JavaScript, so the script-only switches don't exist there (nothing to turn off).
    script_only = {"ytdl", "osc", "load-osd-console", "load-stats-overlay", "load-auto-profiles", "load-select",
                   "load-positioning", "load-console", "load-commands", "load-context-menu"}
    assert set(backend.skipped_options) <= script_only, backend.skipped_options
    for must in ("stream-lavf-o", "config", "load-scripts", "vid", "vo", "ao", "cache", "user-agent",
                 "input-default-bindings", "audio-pitch-correction"):
        assert must not in backend.skipped_options, must
    assert backend.m.get_string("audio-pitch-correction") == "yes"


def test_mp3_with_chapters_and_seek(qapp, backend):
    assert load(qapp, backend, DATA / "sample.mp3")
    assert 19 < backend.duration < 21
    pump(qapp, 3, until=lambda: len(backend.chapters()) == 3)
    assert [(round(c.time), c.title) for c in backend.chapters()] == [(0, "Intro"), (7, "Story"), (14, "Outro")]
    backend.pause()
    backend.seek(12.0)
    assert pump(qapp, 3, until=lambda: abs(backend.position - 12.0) < 0.2)


@pytest.mark.parametrize("name", ["sample.opus", "sample.m4a"])
def test_other_formats(qapp, backend, name):
    assert load(qapp, backend, DATA / name)


def test_speed_changes_pace(qapp, backend):
    assert load(qapp, backend, DATA / "sample.mp3")
    backend.set_speed(2.0)
    pump(qapp, 0.5)
    t0, p0 = time.monotonic(), backend.position
    pump(qapp, 1.5)
    rate = (backend.position - p0) / (time.monotonic() - t0)
    assert 1.5 < rate < 2.5, rate
    assert backend.m.get_string("speed").startswith("2.0")
    backend.set_speed(7)
    assert backend.speed == 3.0


def test_ended_signal(qapp, backend):
    got = []
    backend.ended.connect(got.append)
    assert load(qapp, backend, DATA / "sample.m4a")
    backend.seek(5.5)
    assert pump(qapp, 6, until=lambda: got == ["eof"])


def test_streams_over_http(qapp, backend, site):
    site.routes["/ep.mp3"] = (DATA / "sample.mp3").read_bytes()
    assert load(qapp, backend, site.url("/ep.mp3"), 15), "http stream did not start"
    assert 19 < backend.duration < 21
    assert site.requests and site.requests[0]["headers"]["user-agent"].startswith("TekCast/")


@pytest.mark.parametrize("addr", ["udp://127.0.0.1:45999", "rtp://127.0.0.1:45998", "dtls://127.0.0.1:45997", "rtsp://127.0.0.1:9/x",
                                  "ftp://127.0.0.1:9/x.mp3", "gopher://127.0.0.1:9/x"])
def test_blocked_network_addresses_are_refused(qapp, backend, addr):
    errors, ended = [], []
    backend.error.connect(errors.append)
    backend.ended.connect(ended.append)
    backend.load(addr)
    assert pump(qapp, 10, until=lambda: ended == ["error"]), f"{addr} was not refused"
    assert errors and backend.duration == 0


def test_the_refusal_comes_from_tekcasts_whitelist(qapp, mpv_lib):
    """Control: with TekCast's protocol whitelist removed, the same libmpv sits waiting on udp instead of refusing.
    So the refusal above is our lock, not an accident of the build."""
    from tekcast.engine.mpv_backend import MpvBackend
    b = MpvBackend(silent=True, extra_options={"stream-lavf-o": ""})
    try:
        ended = []
        b.ended.connect(ended.append)
        b.load("udp://127.0.0.1:45999")
        pump(qapp, 3)
        if ended == ["error"]:
            pytest.skip("this libmpv has no udp at all, so there is nothing for the whitelist to block")
        assert ended == []
    finally:
        b.close()
