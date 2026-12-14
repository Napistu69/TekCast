"""TekCast's main window: the glass shell wired to the library, the player engine, downloads and search.

All app state lives here, never only in widgets, because a look change rebuilds every widget.
Slow work (feeds, downloads, search, chapters, transcripts, artwork) runs on worker threads; results come back to
the window through a Qt signal, so the window stays responsive."""
from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QFileDialog, QMenu

from .. import APP_NAME, APP_VERSION, URL_GITHUB, URL_OVERSEER
from ..core import net, paths, search as pisearch, updates
from ..core.chapters import Chapter as FeedChapter, ChapterError, chapter_index_at, parse_json_chapters
from ..core.downloads import DownloadCancelled, download, target_path
from ..core.feeds import best_transcript
from ..core.opml import OpmlError, OpmlFeed, parse_opml, write_opml
from ..core.refresh import refresh_feed, subscribe
from ..core.settings import Settings
from ..core.store import EpisodeRow, Store
from ..core.timefmt import fmt_time
from ..core.transcripts import TranscriptError, cue_index_at, is_timed, parse_transcript
from ..engine import select
from . import media_keys, player_icons  # noqa: F401  (registers the extra icons)
from . import settings_pages
from .about import AboutPage
from .pages import FindPage, LibraryPage, ListenPage, QueuePage
from .theme.manager import manager
from .theme.settings_kit import PreviewText
from .theme.shell import SETTINGS, GlassShell, NavItem
from .theme.widgets import label

TITLE_ROLES = {"jungle": ("action", "text")}      # theme key -> ("Tek" role, "Cast" role)
DEFAULT_TITLE_ROLES = ("action", "danger")        # Ember: gold #D9A441 "Tek" + ember #E5573B "Cast"
SPEEDS = (0.5, 0.75, 0.9, 1.0, 1.1, 1.2, 1.25, 1.3, 1.5, 1.75, 2.0, 2.5, 3.0)
SLEEP_CHOICES = (("off", "Off"), ("5", "5 minutes"), ("15", "15 minutes"), ("30", "30 minutes"),
                 ("45", "45 minutes"), ("60", "1 hour"), ("chapter", "End of this chapter"),
                 ("episode", "End of this episode"))
AUDIO_EXTS = {".mp3", ".m4a", ".m4b", ".aac", ".ogg", ".oga", ".opus", ".flac", ".wav", ".mka", ".mp4", ".webm"}
OPML_EXTS = {".opml", ".xml"}
TRANSCRIPT_EXTS = (".vtt", ".srt", ".json")
ART_MAX = 6 * 1024 * 1024


def resource_base() -> str:
    return getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))


def asset_path(*parts: str) -> str:
    return os.path.join(resource_base(), "assets", *parts)


class Bridge(QObject):
    done = Signal(object)                      # (on_done, on_error, (ok, value)) from a worker thread
    progress = Signal(int, object, object)     # episode id, bytes done, bytes total


class CastWindow(GlassShell):
    URL_GITHUB = URL_GITHUB
    URL_OVERSEER = URL_OVERSEER

    def __init__(self, settings: Settings | None = None, store: Store | None = None, silent: bool = False,
                 interactive: bool = True):
        icon = asset_path("tekcast.png")
        super().__init__(APP_NAME, APP_VERSION, glyph="cast", start_page="listen", defer_build=True,
                         logo_path=icon if os.path.isfile(icon) else None, split_prefix="Tek")
        self.settings = settings or Settings.load()
        self.store = store or Store(paths.library_path())
        self.silent = silent
        self.interactive = interactive
        self.open_url = webbrowser.open          # only runs when a link button is clicked
        self.fetch = net.get                     # tests swap this for a local fake
        self.bridge = Bridge()
        self.bridge.done.connect(self._job_done)
        self.bridge.progress.connect(self._on_progress)
        self._jobs = 0
        self.backend = None
        self.engine_notes: list[str] = []
        self._mpv_info: dict | None = None
        self.current: EpisodeRow | None = None
        self.current_file = ""
        self.feed_chapters: list[FeedChapter] = []
        self.chapters_note = ""
        self.cues: list = []
        self.transcript_note = ""
        self.follow_transcript = True
        self._cue_idx = -1
        self._chapter_idx = -1
        self.selected_feed: int | None = None
        self.selected_episode: int | None = None
        self.search_results: list = []
        self.search_note = ""
        self.downloads: dict[int, dict] = {}     # episode id -> {"done", "total", "cancel", "error"}
        self.art: dict[str, QPixmap] = {}
        self._art_pending: set[str] = set()
        self.sleep_mode = "off"
        self.sleep_deadline = 0.0
        self.update_status = ""
        self.show_notices = False
        self.status_note = ""
        self.instance_server = None
        self._hotkeys = None
        self.save_timer = QTimer(self)
        self.save_timer.setInterval(5000)
        self.save_timer.timeout.connect(self.save_position)
        self.save_timer.start()
        self.sleep_timer = QTimer(self)
        self.sleep_timer.setInterval(1000)
        self.sleep_timer.timeout.connect(self._sleep_tick)
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(self.hide_toast)
        self.setAcceptDrops(True)
        feeds = self.store.feeds()
        self.selected_feed = feeds[0].id if feeds else None
        self._shortcuts()
        self.build()

    # ---- shell hooks ------------------------------------------------------------------------------------
    def nav_items(self):
        return [NavItem("listen", "cast", "Listen", lambda: ListenPage(self)),
                NavItem("library", "music", "Podcasts", lambda: LibraryPage(self)),
                NavItem("queue", "queue", "Queue", lambda: QueuePage(self)),
                NavItem("find", "search", "Find & add", lambda: FindPage(self)),
                NavItem(SETTINGS, "settings", "Settings", None, bottom=True),
                NavItem("about", "info", "About", lambda: AboutPage(self), bottom=True)]

    def settings_sections(self):
        return settings_pages.sections(self)

    def sidebar_footer(self):
        return label(f"v{APP_VERSION} · no tracking", "faint")

    def badge(self, key: str) -> str:
        if key == "queue":
            n = len(self.store.queue_ids())
            return str(n) if n else ""
        return ""

    def preview_text(self):
        return PreviewText("Grove Radio · Episode 12", "Chapters · transcript · 1.25×", "1.25×", "Play")

    def title_roles(self) -> tuple[str, str]:
        return TITLE_ROLES.get(manager().appearance.theme, DEFAULT_TITLE_ROLES)

    def on_built(self):
        tb = getattr(self, "titlebar", None)
        if tb is not None and hasattr(getattr(tb, "title", None), "first_role"):
            tb.title.first_role, tb.title.second_role = self.title_roles()
            tb.title._refresh()
        self.refresh_pages()

    def page_obj(self, key: str):
        return self.pages.get(key)

    def refresh_pages(self, *keys: str):
        for key in keys or ("listen", "library", "queue", "find", "about"):
            p = self.pages.get(key)
            if p is not None and hasattr(p, "refresh"):
                try:
                    p.refresh()
                except RuntimeError:          # widget deleted during a rebuild
                    pass
        try:
            self.set_badge("queue", self.badge("queue"))
        except Exception:  # noqa: BLE001
            pass

    def _refresh_nowbars(self):
        for key in ("listen", "library", "queue", "find"):
            p = self.pages.get(key)
            if p is not None and hasattr(p, "refresh_time"):
                try:
                    p.refresh_time()
                except RuntimeError:
                    pass

    # ---- background work ------------------------------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self._jobs > 0

    def run_bg(self, work, on_done=None, on_error=None):
        self._jobs += 1

        def runner():
            try:
                res = (True, work())
            except Exception as exc:  # noqa: BLE001  (handed to the GUI thread)
                res = (False, exc)
            self.bridge.done.emit((on_done, on_error, res))
        threading.Thread(target=runner, daemon=True).start()

    def _job_done(self, payload):
        self._jobs = max(0, self._jobs - 1)
        on_done, on_error, (ok, value) = payload
        try:
            if ok:
                if on_done:
                    on_done(value)
            elif on_error:
                on_error(value)
            else:
                self.notify("Something went wrong", str(value) or type(value).__name__, 6000)
        except RuntimeError:                  # a page was rebuilt meanwhile
            pass

    # ---- engine -------------------------------------------------------------------------------------------
    def ensure_backend(self):
        if self.backend is not None:
            return self.backend
        self.backend, self.engine_notes = select.create(self.settings.engine, self, silent=self.silent)
        b = self.backend
        b.position_changed.connect(self._on_position)
        b.duration_changed.connect(self._on_duration)
        b.pause_changed.connect(lambda _p: self._refresh_transport())
        b.chapters_changed.connect(self._on_engine_chapters)
        b.file_loaded.connect(lambda _p: self.refresh_pages("listen"))
        b.ended.connect(self._on_ended)
        b.error.connect(lambda msg: self.notify("Can't play this", msg, 7000))
        b.buffering_changed.connect(lambda _b: self.refresh_pages("listen"))
        b.set_volume(self.settings.volume)
        b.set_muted(self.settings.muted)
        b.set_speed(self.settings.speed)
        for note in self.engine_notes:
            self.notify("Playback engine", note, 6000)
        return b

    def engine_label(self) -> str:
        if self.backend is not None:
            return self.backend.label
        return {"mpv": "libmpv", "qt": "Qt Multimedia"}.get(select.resolve(self.settings.engine), "No engine")

    def set_engine(self, pref: str):
        if pref == self.settings.engine:
            return
        self.update_setting(engine=pref)
        was = self.current, self.current_file, (self.backend.position if self.backend else 0.0)
        self.save_position()
        if self.backend is not None:
            self.backend.close()
            self.backend.deleteLater()
            self.backend = None
        self._mpv_info = None
        self.ensure_backend()
        ep, f, pos = was
        if ep is not None:
            self.play_episode(ep.id, start=pos)
        elif f:
            self.play_file(f, start=pos)
        self.notify("Playback engine", f"Now using {self.engine_label()}.", 3000)

    @property
    def has_media(self) -> bool:
        return self.backend is not None and bool(self.backend.path)

    def position(self) -> float:
        return self.backend.position if self.has_media else 0.0

    def duration(self) -> float:
        if self.has_media and self.backend.duration > 0:
            return self.backend.duration
        return self.current.duration if self.current is not None else 0.0

    # ---- engine events ---------------------------------------------------------------------------------------
    def _on_position(self, pos: float):
        self._refresh_nowbars()
        lp = self.pages.get("listen")
        idx = chapter_index_at(self.chapters(), pos)
        if idx != self._chapter_idx:
            self._chapter_idx = idx
            if lp is not None:
                lp.refresh_chapter()
            if self.sleep_mode == "chapter" and idx > self._sleep_chapter:
                self._sleep_fire()
        cidx = cue_index_at(self.cues, pos)
        if cidx != self._cue_idx:
            self._cue_idx = cidx
            if lp is not None:
                lp.refresh_cue()

    def _on_duration(self, d: float):
        if self.current is not None and d > 0 and self.current.duration <= 0:
            self.store.set_duration(self.current.id, d)
        self._refresh_nowbars()

    def _refresh_transport(self):
        for key in ("listen", "library", "queue", "find"):
            p = self.pages.get(key)
            if p is not None and hasattr(p, "refresh_transport"):
                try:
                    p.refresh_transport()
                except RuntimeError:
                    pass

    def _on_engine_chapters(self):
        if not self.feed_chapters:
            self._chapter_idx = -1
            self.refresh_pages("listen")

    def _on_ended(self, reason: str):
        if reason != "eof":
            self._refresh_transport()
            return
        finished = self.current
        if finished is not None:
            self.store.set_played(finished.id, True)
            self.store.dequeue(finished.id)
        if self.sleep_mode == "episode":
            self._sleep_fire()
            self.refresh_pages()
            return
        nxt = self.store.next_in_queue(finished.id if finished else None)
        if nxt is not None:
            QTimer.singleShot(0, lambda: self.play_episode(nxt))
        self.refresh_pages()

    # ---- chapters / transcript -----------------------------------------------------------------------------
    def chapters(self) -> list:
        """Feed chapters (Podcasting 2.0 JSON) when the episode has them, else the file's own chapters."""
        if self.feed_chapters:
            return self.feed_chapters
        if self.backend is not None and self.has_media:
            return self.backend.chapters()
        return []

    def current_chapter(self):
        chs = self.chapters()
        i = chapter_index_at(chs, self.position())
        return chs[i] if 0 <= i < len(chs) else None

    def go_chapter(self, index: int):
        chs = self.chapters()
        if 0 <= index < len(chs) and self.has_media:
            self.seek(chs[index].time)

    def chapter_step(self, delta: int):
        chs = self.chapters()
        if not chs or not self.has_media:
            return
        i = chapter_index_at(chs, self.position())
        if delta < 0 and i >= 0 and self.position() - chs[i].time > 3:
            target = i                           # first press goes back to the start of this chapter
        else:
            target = max(0, min(len(chs) - 1, i + delta))
        self.go_chapter(target)

    def _load_extras(self, ep: EpisodeRow | None, local_file: str = ""):
        self.feed_chapters, self.chapters_note = [], ""
        self.cues, self.transcript_note = [], ""
        self._cue_idx = self._chapter_idx = -1
        if ep is not None and ep.chapters_url:
            self.chapters_note = "Loading chapters…"
            self._fetch_cached(ep.chapters_url, "chapters", lambda body, eid=ep.id: self._chapters_ready(eid, body),
                               lambda exc: self._chapters_failed(exc))
        if ep is not None:
            t = best_transcript(ep.transcript_links())
            if t is not None:
                self.transcript_note = "Loading transcript…"
                self._fetch_cached(t.url, "transcript",
                                   lambda body, eid=ep.id, tl=t: self._transcript_ready(eid, body, tl.type, tl.url),
                                   lambda exc: self._transcript_failed(exc))
            else:
                self.transcript_note = "This episode has no transcript."
        elif local_file:
            stem = os.path.splitext(local_file)[0]
            for ext in TRANSCRIPT_EXTS:
                if os.path.isfile(stem + ext):
                    try:
                        with open(stem + ext, "rb") as fh:
                            self.cues = parse_transcript(fh.read(), "", stem + ext)
                    except (OSError, TranscriptError) as exc:
                        self.transcript_note = f"Couldn't read {os.path.basename(stem + ext)} ({exc})."
                    break
            if not self.cues and not self.transcript_note:
                self.transcript_note = "No transcript file next to this audio file (same name, .vtt / .srt / .json)."

    def _fetch_cached(self, url: str, kind: str, on_body, on_error):
        cached = self.store.cache_get(url)
        if cached is not None:
            on_body(cached)
            return
        store, fetch = self.store, self.fetch

        def work():
            body = fetch(url, max_bytes=8 * 1024 * 1024).body
            store.cache_put(url, kind, body)
            return body
        self.run_bg(work, on_body, on_error)

    def _chapters_ready(self, episode_id: int, body: bytes):
        if self.current is None or self.current.id != episode_id:
            return
        try:
            self.feed_chapters = parse_json_chapters(body)
            self.chapters_note = "" if self.feed_chapters else "The chapters file is empty."
        except ChapterError as exc:
            self.feed_chapters, self.chapters_note = [], f"The chapters file can't be read ({exc})."
        self._chapter_idx = -1
        self.refresh_pages("listen")

    def _chapters_failed(self, exc):
        self.chapters_note = f"Chapters didn't load: {exc}"
        self.refresh_pages("listen")

    def _transcript_ready(self, episode_id: int, body: bytes, type_: str, url: str):
        if self.current is None or self.current.id != episode_id:
            return
        try:
            self.cues = parse_transcript(body, type_, url)
            self.transcript_note = "" if self.cues else "The transcript is empty."
            if self.cues and not is_timed(self.cues):
                self.transcript_note = "This transcript has no timings, so it can't follow along."
        except TranscriptError as exc:
            self.cues, self.transcript_note = [], f"The transcript can't be read ({exc})."
        self._cue_idx = -1
        self.refresh_pages("listen")

    def _transcript_failed(self, exc):
        self.transcript_note = f"Transcript didn't load: {exc}"
        self.refresh_pages("listen")

    def set_follow_transcript(self, on: bool):
        self.follow_transcript = bool(on)
        lp = self.pages.get("listen")
        if lp is not None:
            lp.refresh_cue()

    # ---- playing ---------------------------------------------------------------------------------------------
    def play_episode(self, episode_id: int, start: float | None = None) -> bool:
        ep = self.store.episode(episode_id)
        if ep is None:
            return False
        src = ep.source()
        if not src:
            self.notify("Nothing to play", "This episode has no audio file in its feed.", 5000)
            return False
        if src == ep.enclosure_url and not src.lower().startswith(("http://", "https://")):
            self.notify("Can't play this", "The feed points to an address TekCast won't open (only http and https "
                        "are allowed).", 6000)
            return False
        self.save_position()
        b = self.ensure_backend()
        pos = ep.position if start is None else start
        if ep.duration and pos > ep.duration - 10:
            pos = 0.0
        self.current, self.current_file = ep, ""
        b.set_speed(self.settings.speed)
        b.load(src, pos)
        self._load_extras(ep)
        self.fetch_art(ep.image or ep.feed_image)
        self.refresh_pages()
        return True

    def play_file(self, path: str, start: float = 0.0) -> bool:
        if not os.path.isfile(path):
            return False
        self.save_position()
        b = self.ensure_backend()
        self.current, self.current_file = None, os.path.abspath(path)
        b.set_speed(self.settings.speed)
        b.load(self.current_file, start)
        self._load_extras(None, self.current_file)
        self.refresh_pages()
        return True

    def now_title(self) -> tuple[str, str]:
        if self.current is not None:
            return self.current.title, self.current.feed_title
        if self.current_file:
            return os.path.basename(self.current_file), "File on this computer"
        return "Nothing playing", "Pick an episode in Podcasts, or open an audio file"

    def toggle_play(self):
        if self.has_media:
            self.backend.toggle_pause()
        elif self.current is not None:
            self.play_episode(self.current.id)
        else:
            nxt = self.store.next_in_queue(None)
            if nxt is not None:
                self.play_episode(nxt)
        self._refresh_transport()

    def stop(self):
        self.save_position()
        if self.backend is not None:
            self.backend.stop()
        self._refresh_transport()
        self._refresh_nowbars()

    def seek(self, t: float):
        if self.has_media:
            self.backend.seek(t)

    def skip(self, forward: bool):
        if self.has_media:
            self.backend.seek_relative(self.settings.skip_forward if forward else -self.settings.skip_back)

    def set_speed(self, speed: float):
        speed = round(max(0.5, min(3.0, speed)), 2)
        self.update_setting(speed=speed)
        if self.backend is not None:
            self.backend.set_speed(speed)
        self._refresh_transport()

    def change_speed(self, direction: int):
        self.set_speed(self.settings.speed + 0.1 * direction)

    def speed_menu(self, anchor=None) -> QMenu:
        menu = QMenu(self)
        for s in SPEEDS:
            act = menu.addAction(f"{s:.2f}×" + ("  (normal)" if s == 1.0 else ""))
            act.setCheckable(True)
            act.setChecked(abs(s - self.settings.speed) < 1e-6)
            act.triggered.connect(lambda _=False, v=s: self.set_speed(v))
        if anchor is not None and self.interactive:
            menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        return menu

    def set_volume(self, v: int):
        v = max(0, min(100, int(v)))
        self.update_setting(volume=v)
        if self.backend is not None:
            self.backend.set_volume(v)

    def toggle_mute(self):
        self.update_setting(muted=not self.settings.muted)
        if self.backend is not None:
            self.backend.set_muted(self.settings.muted)
        self._refresh_transport()

    def save_position(self):
        b = self.backend
        if self.current is None or b is None or not b.path or b.duration <= 0:
            return
        try:
            self.store.set_position(self.current.id, b.position)
        except Exception:  # noqa: BLE001  (never let a save stop playback)
            pass

    # ---- sleep timer ---------------------------------------------------------------------------------------
    _sleep_chapter = -1

    def set_sleep(self, mode: str):
        self.sleep_mode = mode
        self.sleep_deadline = 0.0
        if mode.isdigit():
            self.sleep_deadline = time.monotonic() + int(mode) * 60
            self.sleep_timer.start()
        else:
            self.sleep_timer.stop()
        self._sleep_chapter = chapter_index_at(self.chapters(), self.position()) if mode == "chapter" else -1
        if mode == "chapter" and not self.chapters():
            self.sleep_mode = "episode"
            self.notify("Sleep timer", "This episode has no chapters, so TekCast will stop at the end of the episode.",
                        4000)
        self._refresh_transport()

    def sleep_text(self) -> str:
        if self.sleep_mode == "off":
            return "Sleep"
        if self.sleep_mode == "episode":
            return "Sleep: end of episode"
        if self.sleep_mode == "chapter":
            return "Sleep: end of chapter"
        left = max(0, int(self.sleep_deadline - time.monotonic()))
        return f"Sleep {left // 60}:{left % 60:02d}"

    def _sleep_tick(self):
        if self.sleep_mode.isdigit() and time.monotonic() >= self.sleep_deadline:
            self._sleep_fire()
        else:
            lp = self.pages.get("listen")
            if lp is not None:
                lp.refresh_transport()

    def _sleep_fire(self):
        self.sleep_mode, self.sleep_deadline = "off", 0.0
        self.sleep_timer.stop()
        if self.has_media:
            self.backend.pause()
        self.save_position()
        self.notify("Sleep timer", "Paused. Sleep well.", 4000)
        self._refresh_transport()

    def sleep_menu(self, anchor=None) -> QMenu:
        menu = QMenu(self)
        for key, text in SLEEP_CHOICES:
            act = menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(key == self.sleep_mode)
            act.triggered.connect(lambda _=False, k=key: self.set_sleep(k))
        if anchor is not None and self.interactive:
            menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        return menu

    # ---- library ---------------------------------------------------------------------------------------------
    def select_feed(self, feed_id: int | None):
        self.selected_feed = feed_id
        self.selected_episode = None
        self.refresh_pages("library")

    def subscribe_url(self, url: str, on_done=None):
        url = (url or "").strip()
        try:
            net.check_url(url)
        except net.NetError as exc:
            self.notify("Can't add that", str(exc), 5000)
            return
        store, fetch = self.store, self.fetch
        self.status_note = "Adding the show…"
        self.refresh_pages("find")

        def done(res):
            self.status_note = ""
            if res.status == "error":
                self.notify("Couldn't add the show", res.message, 7000)
            else:
                self.notify("Subscribed", f"{res.title} is in your Podcasts now.", 3500)
                self.selected_feed = res.feed_id
                f = store.feed(res.feed_id)
                if f is not None:
                    self.fetch_art(f.image)
            self.refresh_pages()
            if on_done:
                on_done(res)
        self.run_bg(lambda: subscribe(store, url, fetch), done)

    def refresh_all(self):
        feeds = self.store.feeds()
        if not feeds:
            self.notify("Nothing to refresh", "Add a show first (Find & add).", 3000)
            return
        store, fetch = self.store, self.fetch
        self.status_note = f"Checking {len(feeds)} show{'s' if len(feeds) != 1 else ''} for new episodes…"
        self.refresh_pages("library")

        def work():
            return [refresh_feed(store, f.id, fetch) for f in feeds]

        def done(results):
            self.status_note = ""
            new = sum(len(r.new_episode_ids) for r in results)
            errs = [r for r in results if r.status == "error"]
            same = sum(1 for r in results if r.status == "not_modified")
            parts = [f"{new} new episode{'s' if new != 1 else ''}"]
            if same:
                parts.append(f"{same} unchanged")
            if errs:
                parts.append(f"{len(errs)} couldn't be checked")
            self.notify("Shows checked", ", ".join(parts) + ".", 4000)
            if self.settings.auto_download_new:
                for r in results:
                    for eid in r.new_episode_ids:
                        self.start_download(eid)
            self.refresh_pages()
        self.run_bg(work, done)

    def remove_feed(self, feed_id: int):
        f = self.store.feed(feed_id)
        if f is None:
            return
        if self.current is not None and self.current.feed_id == feed_id:
            self.stop()
            self.current = None
        self.store.remove_feed(feed_id)
        feeds = self.store.feeds()
        self.selected_feed = feeds[0].id if feeds else None
        self.notify("Show removed", f"{f.title} is gone from your Podcasts. Downloaded files stay on disk.", 4000)
        self.refresh_pages()

    def toggle_played(self, episode_id: int):
        ep = self.store.episode(episode_id)
        if ep is not None:
            self.store.set_played(episode_id, not ep.played)
            self.refresh_pages("library", "queue")

    def enqueue(self, episode_id: int, front: bool = False):
        self.store.enqueue(episode_id, front)
        self.refresh_pages("queue", "library")

    def dequeue(self, episode_id: int):
        self.store.dequeue(episode_id)
        self.refresh_pages("queue", "library")

    def move_queue(self, episode_id: int, delta: int):
        self.store.move_in_queue(episode_id, delta)
        self.refresh_pages("queue")

    def clear_queue(self):
        self.store.clear_queue()
        self.refresh_pages("queue", "library")

    # ---- downloads -----------------------------------------------------------------------------------------
    def download_dir(self) -> str:
        return self.settings.download_dir or str(paths.default_download_dir())

    def start_download(self, episode_id: int):
        ep = self.store.episode(episode_id)
        if ep is None or episode_id in self.downloads or ep.downloaded or not ep.enclosure_url:
            return
        dest = target_path(self.download_dir(), ep.feed_title or "Podcast", ep.title, ep.id, ep.enclosure_url,
                           ep.enclosure_type)
        cancel = threading.Event()
        self.downloads[episode_id] = {"done": 0, "total": ep.enclosure_length, "cancel": cancel, "error": ""}
        last = [0.0]
        bridge = self.bridge

        def progress(done, total):
            now = time.monotonic()
            if now - last[0] > 0.25:
                last[0] = now
                bridge.progress.emit(episode_id, done, total)

        def done(path):
            self.downloads.pop(episode_id, None)
            self.store.set_local_path(episode_id, str(path))
            self.refresh_pages("queue", "library")

        def failed(exc):
            info = self.downloads.pop(episode_id, None)
            if not isinstance(exc, DownloadCancelled):
                self.notify("Download stopped", f"{ep.title}: {exc}", 6000)
            elif info is not None:
                self.notify("Download cancelled", ep.title, 2500)
            self.refresh_pages("queue", "library")
        self.run_bg(lambda: download(ep.enclosure_url, dest, progress, cancel), done, failed)
        self.refresh_pages("queue", "library")

    def _on_progress(self, episode_id: int, done, total):
        d = self.downloads.get(episode_id)
        if d is not None:
            d["done"], d["total"] = done, total or d["total"]
            qp = self.pages.get("queue")
            if qp is not None:
                qp.refresh_downloads()

    def cancel_download(self, episode_id: int):
        d = self.downloads.get(episode_id)
        if d is not None:
            d["cancel"].set()

    def delete_download(self, episode_id: int):
        ep = self.store.episode(episode_id)
        if ep is None or not ep.local_path:
            return
        if self.current is not None and self.current.id == episode_id and self.has_media and \
                self.backend.path == ep.local_path:
            self.notify("Still playing", "Stop this episode before deleting its file.", 4000)
            return
        try:
            if os.path.isfile(ep.local_path):
                os.remove(ep.local_path)
        except OSError as exc:
            self.notify("Couldn't delete the file", str(exc), 5000)
            return
        self.store.set_local_path(episode_id, "")
        self.refresh_pages("queue", "library")

    def download_text(self, ep: EpisodeRow) -> str:
        d = self.downloads.get(ep.id)
        if d is not None:
            if d["total"]:
                return f"downloading {int(d['done'] * 100 / max(1, d['total']))}%"
            return f"downloading {d['done'] // (1024 * 1024)} MB"
        return "downloaded" if ep.downloaded else ""

    def choose_download_dir(self):
        if not self.interactive:
            return
        d = QFileDialog.getExistingDirectory(self, "Folder for downloaded episodes", self.download_dir())
        if d:
            self.update_setting(download_dir=d)
            lb = getattr(self, "w_download_dir", None)
            if lb is not None:
                try:
                    lb.setText(self.download_dir())
                except RuntimeError:
                    pass

    def open_download_dir(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        os.makedirs(self.download_dir(), exist_ok=True)
        if self.interactive:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.download_dir()))

    # ---- search ----------------------------------------------------------------------------------------------
    def search(self, term: str):
        term = (term or "").strip()
        if not term:
            return
        key, secret, fetch = self.settings.pi_key, self.settings.pi_secret, self.fetch
        self.search_note = "Searching the Podcast Index…"
        self.refresh_pages("find")

        def done(results):
            self.search_results = results
            self.search_note = (f"{len(results)} show{'s' if len(results) != 1 else ''} found."
                                if results else "No shows found. Try other words.")
            self.refresh_pages("find")

        def failed(exc):
            self.search_results = []
            self.search_note = f"Search didn't work: {exc}"
            self.refresh_pages("find")
        self.run_bg(lambda: pisearch.search(term, key, secret, fetch), done, failed)

    def search_mode_text(self) -> str:
        if self.settings.has_pi_key:
            return "Using your own Podcast Index key (Settings › Search)."
        return "Keyless Podcast Index search. Add your own free key in Settings › Search for better results."

    # ---- OPML ------------------------------------------------------------------------------------------------
    def import_opml_dialog(self):
        if not self.interactive:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import subscriptions (OPML)", self.settings.last_dir,
                                              "OPML files (*.opml *.xml);;All files (*)")
        if path:
            self.import_opml_file(path)

    def import_opml_file(self, path: str):
        try:
            with open(path, "rb") as fh:
                items = parse_opml(fh.read())
        except (OSError, OpmlError) as exc:
            self.notify("Can't import that file", str(exc), 6000)
            return
        self.update_setting(last_dir=os.path.dirname(path))
        todo = [i for i in items if not self.store.has_feed(i.xml_url)]
        if not todo:
            self.notify("Nothing new", "Every show in that file is already in your Podcasts.", 4000)
            return
        store, fetch = self.store, self.fetch
        self.status_note = f"Adding {len(todo)} shows from the OPML file…"
        self.refresh_pages("find", "library")

        def work():
            return [subscribe(store, i.xml_url, fetch) for i in todo]

        def done(results):
            self.status_note = ""
            ok = [r for r in results if r.status != "error"]
            bad = len(results) - len(ok)
            msg = f"Added {len(ok)} show{'s' if len(ok) != 1 else ''}."
            if bad:
                msg += f" {bad} couldn't be read (address gone or not a feed)."
            self.notify("Subscriptions imported", msg, 6000)
            if ok and self.selected_feed is None:
                self.selected_feed = ok[0].feed_id
            for f in store.feeds():
                self.fetch_art(f.image)
            self.refresh_pages()
        self.run_bg(work, done)

    def opml_text(self) -> str:
        return write_opml([OpmlFeed(f.title or f.url, f.url, f.link) for f in self.store.feeds()])

    def export_opml_dialog(self):
        if not self.interactive:
            return
        start = os.path.join(self.settings.last_dir or os.path.expanduser("~"), "TekCast subscriptions.opml")
        path, _ = QFileDialog.getSaveFileName(self, "Export subscriptions (OPML)", start, "OPML files (*.opml)")
        if path:
            self.export_opml(path)

    def export_opml(self, path: str) -> bool:
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.opml_text())
        except OSError as exc:
            self.notify("Couldn't save the file", str(exc), 5000)
            return False
        self.notify("Subscriptions exported", f"Saved {len(self.store.feeds())} shows to {path}", 4000)
        return True

    # ---- artwork ---------------------------------------------------------------------------------------------
    def art_for(self, url: str) -> QPixmap | None:
        if not url:
            return None
        if url in self.art:
            return self.art[url]
        body = self.store.cache_get(url)
        if body is not None:
            pm = QPixmap()
            if pm.loadFromData(body):
                self.art[url] = pm
                return pm
        return None

    def fetch_art(self, url: str):
        """Show artwork of YOUR shows and episodes (never search results), cached in the library."""
        if not url or url in self._art_pending or self.art_for(url) is not None:
            return
        self._art_pending.add(url)
        store, fetch = self.store, self.fetch

        def work():
            body = fetch(url, max_bytes=ART_MAX).body
            store.cache_put(url, "art", body)
            return body

        def done(_body):
            self._art_pending.discard(url)
            self.refresh_pages("listen", "library")

        def failed(_exc):
            self._art_pending.discard(url)
        self.run_bg(work, done, failed)

    # ---- opening files ---------------------------------------------------------------------------------------
    def handle_paths(self, targets: list[str]) -> bool:
        audio = [t for t in targets if os.path.splitext(t)[1].lower() in AUDIO_EXTS and os.path.isfile(t)]
        opml = [t for t in targets if os.path.splitext(t)[1].lower() in OPML_EXTS and os.path.isfile(t)]
        for o in opml:
            self.import_opml_file(o)
        if audio:
            self.play_file(audio[0])
            self.navigate("listen")
            if len(audio) > 1:
                self.notify("One file at a time", f"Playing {os.path.basename(audio[0])}. TekCast plays one audio "
                            "file at a time; podcasts go through the queue.", 5000)
        return bool(audio or opml)

    def open_from_other_instance(self, targets: list[str]) -> None:
        """A second launch handed its files over: open them here and come to the front."""
        from .single_instance import bring_to_front
        targets = [t for t in targets if os.path.exists(t)]
        marker = os.environ.get("TEKCAST_TEST_MARKER")      # tests: record what arrived
        if marker:
            import json
            with open(marker, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(targets) + "\n")
        if targets:
            if self._settings_open:
                self.settings_panel.close_panel()
            self.handle_paths(targets)
        bring_to_front(self)

    def open_file_dialog(self):
        if not self.interactive:
            return
        exts = " ".join(f"*{e}" for e in sorted(AUDIO_EXTS | OPML_EXTS))
        path, _ = QFileDialog.getOpenFileName(self, "Open an audio file or OPML", self.settings.last_dir,
                                              f"Audio and OPML ({exts});;All files (*)")
        if path:
            self.update_setting(last_dir=os.path.dirname(path))
            self.handle_paths([path])

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files and self.handle_paths(files):
            e.acceptProposedAction()

    # ---- keys --------------------------------------------------------------------------------------------
    def _shortcuts(self):
        def sc(keys, fn):
            for k in keys if isinstance(keys, (list, tuple)) else [keys]:
                s = QShortcut(QKeySequence(k), self)
                s.setContext(Qt.WindowShortcut)
                s.activated.connect(fn)
        sc("Space", self.toggle_play)
        sc("Left", lambda: self.skip(False))
        sc("Right", lambda: self.skip(True))
        sc("[", lambda: self.change_speed(-1))
        sc("]", lambda: self.change_speed(1))
        sc("Backspace", lambda: self.set_speed(1.0))
        sc("PgUp", lambda: self.chapter_step(-1))
        sc("PgDown", lambda: self.chapter_step(1))
        sc("M", self.toggle_mute)
        sc("Ctrl+O", self.open_file_dialog)
        sc("Ctrl+F", lambda: self.navigate("find"))
        sc("F5", self.refresh_all)
        sc("Escape", self.on_escape)
        # keyboard media keys while TekCast has focus (all systems); global ones on Windows: media_keys.py
        sc([QKeySequence(Qt.Key_MediaTogglePlayPause), QKeySequence(Qt.Key_MediaPlay),
            QKeySequence(Qt.Key_MediaPause)], self.toggle_play)
        sc(QKeySequence(Qt.Key_MediaStop), self.stop)
        sc(QKeySequence(Qt.Key_MediaNext), lambda: self.media_key("next"))
        sc(QKeySequence(Qt.Key_MediaPrevious), lambda: self.media_key("prev"))

    def media_key(self, action: str):
        if action == "play_pause":
            self.toggle_play()
        elif action == "stop":
            self.stop()
        elif action == "next":
            if self.chapters():
                self.chapter_step(1)
            else:
                self.skip(True)
        elif action == "prev":
            if self.chapters():
                self.chapter_step(-1)
            else:
                self.skip(False)

    def set_global_media_keys(self, on: bool):
        self.update_setting(global_media_keys=on)
        self._sync_hotkeys()

    def _sync_hotkeys(self):
        if self._hotkeys is None:
            self._hotkeys = media_keys.GlobalMediaKeys()
        if self.settings.global_media_keys and self.isVisible():
            self._hotkeys.register(int(self.winId()))
        else:
            self._hotkeys.unregister()

    def nativeEvent(self, event_type, message):
        if self._hotkeys is not None and self._hotkeys.active:
            action = self._hotkeys.action_for(event_type, message)
            if action:
                self.media_key(action)
                return True, 0
        return super().nativeEvent(event_type, message)

    def on_escape(self):
        self.close_overlay()

    def notify(self, title: str, body: str, auto_hide_ms: int = 0):
        self.show_toast(title, body)
        if auto_hide_ms:
            self.toast_timer.start(auto_hide_ms)

    # ---- settings / updates / about ------------------------------------------------------------------------------
    def _save_settings(self):
        try:
            self.settings.save()
        except OSError:
            pass

    def update_setting(self, **changes):
        for k, v in changes.items():
            setattr(self.settings, k, v)
        self._save_settings()

    def save_pi_key(self, key: str, secret: str):
        key, secret = key.strip(), secret.strip()
        if bool(key) != bool(secret):
            self.notify("Key and secret go together", "Paste both the API key and the API secret.", 5000)
            return
        self.update_setting(pi_key=key, pi_secret=secret)
        self.notify("Search", "Saved. Search now uses your own key." if key else "Key removed. Search is keyless.",
                    3000)
        self.refresh_pages("find")

    def check_updates(self):
        self._set_update_status("Checking GitHub for a newer TekCast…")
        fetch = self.fetch

        def done(res):
            self._set_update_status(res.message)
            if res.update_available:
                self.show_toast("A newer TekCast is out", res.message,
                                [("Later", "flat", None), ("Open the release page", "primary",
                                                           lambda: self.open_url(res.url))])
        self.run_bg(lambda: updates.check_latest(fetch=fetch), done)

    def _set_update_status(self, text: str):
        self.update_status = text
        for w in (getattr(self, "w_update_status", None), getattr(self.pages.get("about"), "update_status", None)):
            try:
                if w is not None:
                    w.setText(text)
            except RuntimeError:
                pass

    def mpv_info(self) -> dict:
        if self._mpv_info is None:
            from ..engine import mpv_ctypes
            try:
                self._mpv_info = mpv_ctypes.build_info()
            except Exception as exc:  # noqa: BLE001
                self._mpv_info = {"available": False, "error": str(exc)}
        return self._mpv_info

    def about_info(self) -> dict:
        b = self.backend
        kind = b.name if b is not None else select.resolve(self.settings.engine)
        if kind == "mpv":
            mi = self.mpv_info()
            ver = (b.version() if b is not None else "") or mi.get("version", "")
            engine = f"libmpv · {ver}"
            lic = mi.get("license", "?")
            detail = [f"{lic} build" + (" (from this system, not shipped by TekCast)" if lic == "GPL" else ""),
                      f"FFmpeg {mi.get('ffmpeg_version', '?')}", f"Library: {mi.get('path', '?')}",
                      "Speed keeps the natural voice (scaletempo2)."]
        elif kind == "qt":
            engine = f"Qt Multimedia · Qt {self._qt_version()}"
            detail = ["Fallback engine: plays files and streams with speed and seeking.",
                      "Not available here: chapters inside the audio file (feed chapters still work)."]
        else:
            engine, detail = "No playback engine found", ["Install TekCast again to restore libmpv."]
        scr = QGuiApplication.primaryScreen()
        disp = ""
        if scr is not None:
            g = scr.geometry()
            dpr = scr.devicePixelRatio()
            disp = f"{round(g.width() * dpr)}×{round(g.height() * dpr)} at {round(dpr * 100)}% scaling"
        c = self.store.counts()
        lib = f"{c['feeds']} shows, {c['episodes']} episodes, {c['downloads']} downloaded"
        computer = "  ·  ".join(x for x in (disp, lib, f"Data: {paths.data_dir()}" +
                                            (" (portable)" if paths.is_portable() else "")) if x)
        return {"engine": engine, "engine_detail": "\n".join(detail), "computer": computer}

    @staticmethod
    def _qt_version() -> str:
        from PySide6 import QtCore
        return QtCore.qVersion()

    def third_party_text(self) -> str:
        for name in ("THIRD_PARTY_NOTICES.md", "NOTICE"):
            p = os.path.join(resource_base(), name)
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as fh:
                    return fh.read()
        return "THIRD_PARTY_NOTICES.md is missing from this copy of TekCast."

    def copy_details(self):
        info = self.about_info()
        text = f"{APP_NAME} {APP_VERSION}\n{info['engine']}\n{info['engine_detail']}\n{info['computer']}"
        QGuiApplication.clipboard().setText(text)
        self.notify("Copied", "Version and engine details are on the clipboard.", 2500)

    def time_text(self) -> tuple[str, str]:
        d = self.duration()
        hours = d >= 3600
        return fmt_time(self.position(), hours), fmt_time(d, hours)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.ensure_backend)
        QTimer.singleShot(0, self._sync_hotkeys)

    def closeEvent(self, e):
        self.save_position()
        self.settings.window_zoomed = self.isMaximized()
        self._save_settings()
        for d in self.downloads.values():
            d["cancel"].set()
        if self._hotkeys is not None:
            self._hotkeys.unregister()
        if self.backend is not None:
            self.backend.close()
        try:
            self.store.close()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(e)
