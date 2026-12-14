"""Offscreen GUI: glass window with the 34 px two-colour title, all pages, chapters and transcript following
playback, speed, sleep timer, queue advance, media keys, OPML in/out, opening files, downloads, settings,
About, and that the window goes online for nothing by itself."""
from __future__ import annotations

import os
import shutil

import pytest

from conftest import DATA, FIX, ROOT, pump

pytest.importorskip("PySide6.QtWidgets")


class NoNet:
    def __init__(self):
        self.calls = []

    def __call__(self, url, *a, **kw):
        self.calls.append(url)
        from tekcast.core import net
        raise net.NetError("offline in this test")


def make_window(qapp, theme="ember", fetch=None):
    from tekcast.core.settings import Settings
    from tekcast.gui import app as gui_app
    from tekcast.gui.theme import Appearance, ThemeManager, set_manager
    from tekcast.gui.theme.manager import manager
    from tekcast.gui.window import CastWindow
    gui_app.make_app()
    set_manager(ThemeManager(Appearance(theme=theme), None))
    manager().apply(qapp)
    win = CastWindow(Settings.load(), silent=True, interactive=False)
    win.open_url = lambda *_: None
    if fetch is not None:
        win.fetch = fetch
    win.resize(1600, 900)
    win.show()
    pump(qapp, 0.3)
    return win


@pytest.fixture
def demo(qapp, mpv_lib):
    from tekcast.gui.demo import populate
    win = make_window(qapp)
    populate(win, str(FIX), qapp)
    yield win
    win.close()


def wait_idle(qapp, win, secs=10):
    assert pump(qapp, secs, until=lambda: not win.busy)


def labels(widget):
    from PySide6.QtWidgets import QAbstractButton, QLabel
    found = widget.findChildren(QLabel) + widget.findChildren(QAbstractButton)
    return " | ".join(l.text() for l in found if l.isVisibleTo(widget))


@pytest.mark.parametrize("theme", ["ember", "jungle"])
def test_title_bar_split_title_and_frameless(qapp, theme):
    from PySide6.QtCore import Qt
    from tekcast.gui.theme.manager import manager
    win = make_window(qapp, theme)
    try:
        assert win.titlebar.height() == round(34 * manager().base_px / 13)
        assert win.titlebar.title.parts() == ("Tek", "Cast")
        html = win.titlebar.title.text().lower()
        if theme == "ember":
            assert "#d9a441" in html and "#e5573b" in html
        else:
            assert "#00ff7f" in html and "#ffffff" in html
        assert win.windowFlags() & Qt.FramelessWindowHint
        assert win.windowTitle().startswith("TekCast")
    finally:
        win.close()


def test_opening_the_window_goes_online_for_nothing(qapp):
    spy = NoNet()
    from tekcast.core import net
    orig = net.get
    net.get = spy
    try:
        win = make_window(qapp)
        for key in ("listen", "library", "queue", "find"):
            win.navigate(key)
            pump(qapp, 0.2)
        win.open_settings("updates")
        pump(qapp, 0.3)
        win.close()
    finally:
        net.get = orig
    assert spy.calls == []


def test_demo_library_chapters_ticks_and_transcript(qapp, demo):
    win = demo
    assert [f.title for f in win.store.feeds()] == ["Grove Radio", "Live and Value Show"]
    assert win.current is not None and win.current.guid == "grove-ep-3"
    assert [c.title for c in win.chapters()] == ["Intro", "Seeds", "Story", "Outro"]     # feed JSON beats the file's
    lp = win.pages["listen"]
    assert len(lp.seek.chapters) == 4
    assert win.current_chapter().title == "Seeds"                # parked at 8.2 s
    assert len(win.cues) == 4 and win.current_file == ""         # VTT picked over JSON and HTML
    win.seek(4.0)
    assert pump(qapp, 3, until=lambda: win._cue_idx == 1)
    win.update_setting(drawer_tab="details")
    win.refresh_pages("listen")
    pump(qapp, 0.3)
    text = labels(win.pages["listen"])
    for want in ("Seed Keeper", "Ink Hand", "Tip the guest"):
        assert want in text, want
    for key in ("library", "queue", "find"):
        win.navigate(key)
        pump(qapp, 0.2)
        assert not win.pages[key].grab().isNull()


def test_speed_and_sleep_timer(qapp, demo):
    win = demo
    win.set_speed(1.5)
    assert win.backend.speed == 1.5 and win.settings.speed == 1.5
    win.set_speed(9)
    assert win.backend.speed == 3.0
    win.set_speed(0.1)
    assert win.backend.speed == 0.5
    win.set_speed(1.0)
    # minutes
    win.backend.play()
    win.set_sleep("5")
    assert win.sleep_text().startswith("Sleep 4:") or win.sleep_text().startswith("Sleep 5:")
    import time
    win.sleep_deadline = time.monotonic() - 1
    win._sleep_tick()
    assert pump(qapp, 2, until=lambda: win.backend.paused) and win.sleep_mode == "off"
    # end of chapter: Seeds ends at 14 s
    win.seek(13.2)
    pump(qapp, 0.5)
    win.set_sleep("chapter")
    win.backend.play()
    assert pump(qapp, 2, until=lambda: not win.backend.paused)
    assert pump(qapp, 5, until=lambda: win.backend.paused), "did not pause at the chapter end"
    assert 13.9 < win.position() < 15.5 and win.sleep_mode == "off"


def test_end_of_episode_marks_played_and_plays_next_in_queue(qapp, demo):
    win = demo
    played = []
    win.play_episode = lambda eid, start=None: played.append(eid) or True
    first = win.store.queue_ids()[0]
    ep = win.current.id
    win._on_ended("eof")
    pump(qapp, 0.3)
    assert win.store.episode(ep).played and played == [first]
    # sleep "end of episode" stops instead
    win.set_sleep("episode")
    played.clear()
    win._on_ended("eof")
    pump(qapp, 0.3)
    assert played == [] and win.sleep_mode == "off"


def test_media_keys_follow_chapters(qapp, demo):
    from tekcast.gui import media_keys
    win = demo
    win.seek(8.0)
    pump(qapp, 0.5, until=lambda: abs(win.position() - 8.0) < 0.3)
    win.media_key("next")
    assert pump(qapp, 2, until=lambda: abs(win.position() - 14.0) < 0.3)
    win.media_key("prev")
    assert pump(qapp, 2, until=lambda: abs(win.position() - 7.0) < 0.3)
    was = win.backend.paused
    win.media_key("play_pause")
    assert pump(qapp, 2, until=lambda: win.backend.paused != was)
    assert media_keys.VK == {0xB3: "play_pause", 0xB0: "next", 0xB1: "prev", 0xB2: "stop"}


def test_refuses_non_web_enclosures(qapp, tmp_path):
    from tekcast.core.feeds import parse_feed
    win = make_window(qapp, fetch=NoNet())
    try:
        fid = win.store.add_feed("https://evil.example/feed.xml")
        xml = (b'<rss version="2.0"><channel><title>Evil</title><item><title>x</title><guid>1</guid>'
               b'<enclosure url="file:///etc/passwd" type="audio/mpeg"/></item></channel></rss>')
        win.store.apply_feed(fid, parse_feed(xml))
        ep = win.store.episodes(fid)[0]
        assert win.play_episode(ep.id) is False and win.backend is None or not win.has_media
    finally:
        win.close()


def test_opml_export_then_import_into_a_fresh_library(qapp, demo, tmp_path, monkeypatch):
    from tekcast.core.opml import parse_opml
    from tekcast.gui.demo import FixtureFetch
    path = tmp_path / "subs.opml"
    assert demo.export_opml(str(path))
    assert [f.xml_url for f in parse_opml(path.read_bytes())] == ["https://grove.example/feed.xml",
                                                                  "https://live.example/feed.xml"]
    demo.close()
    monkeypatch.setenv("TEKCAST_DATA_DIR", str(tmp_path / "fresh"))
    win = make_window(qapp, fetch=FixtureFetch(str(FIX)))
    try:
        assert win.store.feeds() == []
        assert win.handle_paths([str(path)])
        wait_idle(qapp, win)
        assert sorted(f.title for f in win.store.feeds()) == ["Grove Radio", "Live and Value Show"]
    finally:
        win.close()


def test_open_audio_file_finds_transcript_beside_it(qapp, mpv_lib, tmp_path):
    win = make_window(qapp, fetch=NoNet())
    try:
        audio = tmp_path / "talk.mp3"
        shutil.copy(DATA / "sample.mp3", audio)
        shutil.copy(FIX / "transcript.vtt", tmp_path / "talk.vtt")
        assert win.handle_paths([str(audio), str(tmp_path / "missing.mp3")])
        assert pump(qapp, 8, until=lambda: win.backend is not None and win.backend.duration > 0)
        assert win.current_file == str(audio) and len(win.cues) == 4
        assert [c.title for c in win.chapters()] == ["Intro", "Story", "Outro"]      # the file's own chapters
    finally:
        win.close()


def test_download_an_episode_end_to_end(qapp, site):
    audio = (DATA / "sample.mp3").read_bytes()
    site.routes["/ep.mp3"] = audio
    site.routes["/feed.xml"] = (f'<rss version="2.0"><channel><title>Local Show</title><item><title>Ep</title>'
                                f'<guid>e1</guid><enclosure url="{site.url("/ep.mp3")}" type="audio/mpeg" '
                                f'length="{len(audio)}"/></item></channel></rss>').encode()
    win = make_window(qapp)
    try:
        win.subscribe_url(site.url("/feed.xml"))
        wait_idle(qapp, win)
        ep = win.store.episodes(win.store.feeds()[0].id)[0]
        win.start_download(ep.id)
        wait_idle(qapp, win)
        got = win.store.episode(ep.id)
        assert got.downloaded and open(got.local_path, "rb").read() == audio
        assert got.local_path.startswith(win.download_dir()) and got.local_path.endswith("Ep [1].mp3")
        win.delete_download(ep.id)
        assert not os.path.exists(got.local_path) and not win.store.episode(ep.id).downloaded
    finally:
        win.close()


def test_search_and_own_key(qapp):
    from tekcast.core import net
    calls = []

    def fake(url, headers=None, **kw):
        calls.append((url, headers or {}))
        return net.Response(200, url, {}, (FIX / "keyless_search.json").read_bytes())
    win = make_window(qapp, fetch=fake)
    try:
        win.search("grove")
        wait_idle(qapp, win)
        assert len(win.search_results) == 3 and "3 shows" in win.search_note and calls[0][1] == {}
        win.save_pi_key("onlykey", "")
        assert not win.settings.has_pi_key
        win.save_pi_key("k", "s")
        assert win.settings.has_pi_key and "own" in win.search_mode_text()
        win.save_pi_key("", "")
        assert not win.settings.has_pi_key and "Keyless" in win.search_mode_text()
    finally:
        win.close()


def test_settings_and_about(qapp):
    win = make_window(qapp, fetch=NoNet())
    try:
        for sec in ("playback", "library", "search", "appearance", "updates"):
            win.open_settings(sec)
            pump(qapp, 0.2)
        win.close_overlay() if hasattr(win, "close_overlay") else None
        win.navigate("about")
        pump(qapp, 0.3)
        about = win.pages["about"]
        assert about.title.parts() == ("Tek", "Cast")
        info = win.about_info()
        assert info["engine"] and "shows" in info["computer"]
        text = labels(about)
        assert "0.1.0" in text and "GitHub" in text and "overseer.ae" in text
        assert win.URL_GITHUB == "https://github.com/Napistu69/TekCast" and win.URL_OVERSEER.startswith("https://overseer.ae")
    finally:
        win.close()


def test_switching_theme_keeps_state(qapp, demo):
    from tekcast.gui.theme.manager import manager
    win = demo
    ep = win.current.id
    manager().set_theme("jungle") if hasattr(manager(), "set_theme") else None
    win.refresh_pages()
    pump(qapp, 0.3)
    assert win.current.id == ep and len(win.chapters()) == 4 and len(win.cues) == 4


# ---- Play / Add to queue / Subscribe act on the row you picked, however you picked it ---------------------------
def _pick_with_assistive_tech(lw, row):
    """What a screen reader or UI Automation does to pick a row: its 'Select/Toggle' action. Unlike a mouse click
    this selects the row without making it the list's 'current' row."""
    from PySide6.QtGui import QAccessible
    QAccessible.setActive(True)
    iface = QAccessible.queryAccessibleInterface(lw)
    child = iface.child(row)
    names = child.actionInterface().actionNames()
    assert names, "the row offers no accessible action"
    child.actionInterface().doAction(names[0])
    assert [lw.row(i) for i in lw.selectedItems()] == [row]


def _push(widget_button):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(widget_button, Qt.LeftButton)


def _button(holder, label_text):
    from PySide6.QtWidgets import QAbstractButton
    return next(b for b in holder.findChildren(QAbstractButton) if getattr(b, "_label", "") == label_text)


def _spy(win, name):
    got = []
    orig = getattr(win, name)
    setattr(win, name, lambda *a, **k: (got.append(a[0]), orig(*a, **k))[1])
    return got


def test_play_button_plays_the_row_picked_by_a_screen_reader(qapp, demo):
    """Regression: the Podcasts 'Play' button read the list's current row, but assistive tech (UI Automation,
    screen readers) only selects a row. The row showed as picked and Play did nothing."""
    win = demo
    win.navigate("library")
    pump(qapp, 0.2)
    page = win.pages["library"]
    played = _spy(win, "play_episode")
    _pick_with_assistive_tech(page.episodes, 1)
    want = page.episodes.item(1).data(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.UserRole)
    _push(_button(page.actions, "Play"))
    pump(qapp, 0.2)
    assert played == [want]
    assert win.current is not None and win.current.id == want


def test_queue_page_play_button_plays_the_row_picked_by_a_screen_reader(qapp, demo):
    from PySide6.QtCore import Qt
    win = demo
    win.navigate("queue")
    pump(qapp, 0.2)
    page = win.pages["queue"]
    assert page.queue.count() >= 1
    played = _spy(win, "play_episode")
    _pick_with_assistive_tech(page.queue, 0)
    want = page.queue.item(0).data(Qt.UserRole)
    _push(_button(page.queue.parentWidget(), "Play"))
    pump(qapp, 0.2)
    assert played == [want]


def test_find_page_subscribe_uses_the_row_picked_by_a_screen_reader(qapp):
    from PySide6.QtCore import Qt
    from tekcast.core.search import SearchResult
    win = make_window(qapp, fetch=NoNet())
    try:
        win.search_results = [SearchResult("One", "a", "https://example.org/one.xml"),
                              SearchResult("Two", "b", "https://example.org/two.xml")]
        win.navigate("find")
        win.refresh_pages("find")
        pump(qapp, 0.2)
        page = win.pages["find"]
        seen = []
        win.subscribe_url = lambda url, on_done=None: seen.append(url)
        _pick_with_assistive_tech(page.results, 1)
        _push(_button(page.results.parentWidget(), "Subscribe"))
        assert seen == ["https://example.org/two.xml"]
    finally:
        win.close()


def test_mouse_pick_then_play_still_works(qapp, demo):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    win = demo
    win.navigate("library")
    pump(qapp, 0.2)
    page = win.pages["library"]
    played = _spy(win, "play_episode")
    lw = page.episodes
    QTest.mouseClick(lw.viewport(), Qt.LeftButton, Qt.NoModifier, lw.visualItemRect(lw.item(2)).center())
    _push(_button(page.actions, "Play"))
    pump(qapp, 0.2)
    assert played == [lw.item(2).data(Qt.UserRole)]


def test_play_button_with_no_row_picked_does_nothing_and_says_so(qapp, demo):
    win = demo
    win.navigate("library")
    pump(qapp, 0.2)
    page = win.pages["library"]
    page.episodes.clearSelection()
    page.episodes.setCurrentItem(None)
    played = _spy(win, "play_episode")
    _push(_button(page.actions, "Play"))
    pump(qapp, 0.1)
    assert played == []


# ---- screen readers: every button has a name, and click-only lists open on accessibility/keyboard picks -----------
def _acc_name(w):
    from PySide6.QtGui import QAccessible
    ai = QAccessible.queryAccessibleInterface(w)
    return ai.text(QAccessible.Name) if ai is not None else ""


def _unnamed_buttons():
    from PySide6.QtWidgets import QAbstractButton, QApplication
    bad = []
    for top in QApplication.topLevelWidgets():
        widgets = [top] if isinstance(top, QAbstractButton) else []
        widgets += top.findChildren(QAbstractButton)
        for b in widgets:
            if b.isVisible() and not _acc_name(b).strip():
                bad.append(f"{type(b).__name__}(text={b.text()!r}, label={getattr(b, '_label', '')!r}, "
                           f"tip={b.toolTip()!r})")
    return bad


def test_every_visible_button_has_an_accessible_name(qapp, demo):
    """Sweep: screen readers and UI Automation read a button's accessible name. Icon/pill buttons painted their
    label themselves, so they were announced as blank buttons."""
    
    win = demo
    seen = {}
    for page in ("listen", "library", "queue", "find", "about"):
        win.navigate(page)
        pump(qapp, 0.2)
        seen[page] = _unnamed_buttons()
    for sec in ("playback", "library", "search", "appearance", "updates"):
        win.open_settings(sec)
        pump(qapp, 0.3)
        seen["settings " + sec] = _unnamed_buttons()
    pass
    pump(qapp, 0.2)
    if hasattr(win, "show_message"):
        try:
            win.show_message("Hello", "World")
            pump(qapp, 0.3)
            seen["message"] = _unnamed_buttons()
        except Exception:  # noqa: BLE001
            pass
    bad = {k: v for k, v in seen.items() if v}
    assert not bad, bad


def _feeds(win, qapp):
    win.navigate("library")
    pump(qapp, 0.2)
    return win.pages["library"]


def _row_of_other_show(page, win):
    lw = page.feeds
    for i in range(lw.count()):
        if lw.item(i).data(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.UserRole) != win.selected_feed:
            return i
    raise AssertionError("need a second show")


def test_show_picked_by_a_screen_reader_opens(qapp, demo):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAccessible
    win = demo
    page = _feeds(win, qapp)
    row = _row_of_other_show(page, win)
    want = page.feeds.item(row).data(Qt.UserRole)
    QAccessible.setActive(True)
    child = QAccessible.queryAccessibleInterface(page.feeds).child(row)
    child.actionInterface().doAction(child.actionInterface().actionNames()[0])
    pump(qapp, 0.3)
    assert win.selected_feed == want
    assert win.pages["library"].feeds.item(row).isSelected()


def test_show_picked_with_the_keyboard_opens_on_enter(qapp, demo):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    win = demo
    page = _feeds(win, qapp)
    lw = page.feeds
    row = _row_of_other_show(page, win)
    want = lw.item(row).data(Qt.UserRole)
    lw.setFocus(Qt.TabFocusReason)
    pump(qapp, 0.1)
    assert lw.hasFocus(), "the show list can't be reached with the keyboard"
    lw.setCurrentRow(row)
    QTest.keyClick(lw, Qt.Key_Return)
    pump(qapp, 0.3)
    assert win.selected_feed == want


def test_mouse_click_on_a_show_still_opens_it_once(qapp, demo):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    win = demo
    page = _feeds(win, qapp)
    lw = page.feeds
    row = _row_of_other_show(page, win)
    want = lw.item(row).data(Qt.UserRole)
    calls = []
    orig = lw.on_pick                      # the list holds the callback it was built with
    lw.on_pick = lambda fid: (calls.append(fid), orig(fid))[1]
    QTest.mouseClick(lw.viewport(), Qt.LeftButton, Qt.NoModifier, lw.visualItemRect(lw.item(row)).center())
    pump(qapp, 0.3)
    assert win.selected_feed == want and calls == [want]


def test_playback_moving_the_chapter_and_transcript_marks_does_not_seek(qapp, demo):
    """The chapter and transcript lists follow playback by selecting the current row. That must never count as
    the user picking a row, or playback would jump back on its own."""
    win = demo
    seeks = []
    orig = win.seek
    win.seek = lambda *a, **k: (seeks.append(a), orig(*a, **k))[1]
    win.navigate("listen")
    for _ in range(6):
        pump(qapp, 0.5)
        win.refresh_pages("listen")
    assert seeks == []
