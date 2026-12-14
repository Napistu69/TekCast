"""TekCast's screens: Listen (now playing), Podcasts (your shows and their episodes), Queue & downloads, and
Find & add (search, feed address, OPML). Every page redraws from the window's state in refresh()."""
from __future__ import annotations

import time

from PySide6.QtCore import QItemSelectionModel, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QScrollArea, QSizePolicy,
                               QSlider, QStackedWidget, QVBoxLayout, QWidget)

from ..core.chapters import chapter_index_at
from ..core.timefmt import fmt_duration, fmt_time
from .seekbar import SeekBar
from .theme.flowlayout import FlowLayout
from .theme.layout import pad, px
from .theme.manager import manager
from .theme.widgets import (ElidedLabel, GlassPanel, SegmentedControl, ToggleSwitch, button, ibutton, icon_only,
                            label)

ROLE_LABELS = {"host": "Host", "guest": "Guest", "cohost": "Co-host", "co-host": "Co-host", "editor": "Editor",
               "producer": "Producer", "composer": "Composer", "music": "Music"}


def _tool(icon: str, tip: str, cb, name: str | None = None):
    b = icon_only(icon, tip)
    b.setAccessibleName(name or tip)
    b.setFocusPolicy(Qt.NoFocus)          # Space must reach the player, not a focused button
    b.clicked.connect(lambda _=False: cb())
    return b


def _btn(text: str, cb, variant: str | None = None, icon: str | None = None):
    b = ibutton(text, icon, variant) if icon else button(text, variant)
    b.setFocusPolicy(Qt.NoFocus)
    b.clicked.connect(lambda _=False: cb())
    return b


def _row(*widgets, spacing: int = 8) -> QWidget:
    holder = QWidget()
    row = FlowLayout(spacing=px(spacing))
    row.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        row.addWidget(w)
    holder.setLayout(row)
    return holder


def clear_layout(lay) -> None:
    """Empty a layout right away (hide and detach first, so old widgets never show through until deleted)."""
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget() if it is not None else None
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


def list_style() -> str:
    th = manager().theme
    return (f"QListWidget {{ background: transparent; border: none; color: {th.text}; outline: 0; }}"
            f"QListWidget::item {{ padding: {px(7)}px {px(8)}px; border-radius: {px(8)}px; }}"
            f"QListWidget::item:hover {{ background: {th.hover_bg}; }}"
            f"QListWidget::item:selected {{ background: {th.select_bg}; color: {th.text}; }}")


def make_list(on_activate=None, wrap: bool = False, on_pick=None) -> QListWidget:
    lw = PickList()
    lw.setStyleSheet(list_style())
    lw.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    # Tab and Shift+Tab reach every list; arrow keys then move the picked row. A mouse click never gives it
    # keyboard focus, so clicking behaves exactly as before.
    lw.setFocusPolicy(Qt.TabFocus)
    lw.on_pick = on_pick
    if wrap:
        lw.setWordWrap(True)
        lw.setUniformItemSizes(False)
        lw.setResizeMode(QListWidget.Adjust)
    lw.itemSelectionChanged.connect(lambda lw=lw: _current_follows_selection(lw))
    lw.itemSelectionChanged.connect(lambda lw=lw: _picked_by_user(lw))
    if on_pick is not None:
        lw.itemClicked.connect(lambda it, lw=lw: _pick(lw, it))
        lw.itemActivated.connect(lambda it, lw=lw: _pick(lw, it))
    if on_activate is not None:
        lw.itemDoubleClicked.connect(lambda it: on_activate(it.data(Qt.UserRole)))
    return lw


class PickList(QListWidget):
    """A list that remembers when the app itself changes the selection (redraws, the chapter and transcript
    marks that follow playback), so only a pick made by the person counts as a pick."""

    def __init__(self):
        super().__init__()
        self.on_pick = None
        self.quiet = 0
        self.last_picked = None

    def updating(self):
        return _Quiet(self)


class _Quiet:
    def __init__(self, lw):
        self.lw = lw

    def __enter__(self):
        self.lw.quiet += 1

    def __exit__(self, *exc):
        self.lw.quiet -= 1
        return False


def _pick(lw, it) -> None:
    if lw.on_pick is None or it is None:
        return
    lw.last_picked = it.data(Qt.UserRole)
    lw.on_pick(it.data(Qt.UserRole))


def _picked_by_user(lw) -> None:
    """Screen readers and UI Automation pick a row by selecting it, without a click. Open it, unless the app
    changed the selection itself or a mouse button is down (the click that follows does the opening)."""
    if lw.on_pick is None or lw.quiet or QApplication.mouseButtons() != Qt.NoButton:
        return
    picked = lw.selectedItems()
    if picked and picked[0].data(Qt.UserRole) != lw.last_picked:
        _pick(lw, picked[0])


def _current_follows_selection(lw: QListWidget) -> None:
    """The Play, Queue and Subscribe buttons act on the list's current row. A mouse click sets both the selection
    and the current row, but screen readers and UI Automation only select, so a row could look picked while the
    buttons saw nothing. Keep the two together."""
    picked = lw.selectedItems()
    if picked and lw.currentItem() is not picked[0]:
        lw.selectionModel().setCurrentIndex(lw.indexFromItem(picked[0]), QItemSelectionModel.NoUpdate)


def panel(spacing: int = 8, radius: int = 16) -> tuple[GlassPanel, QVBoxLayout]:
    p = GlassPanel("panel", radius)
    v = QVBoxLayout(p)
    v.setContentsMargins(pad(14), pad(12), pad(14), pad(12))
    v.setSpacing(px(spacing))
    return p, v


def date_text(ts: float) -> str:
    return time.strftime("%d %b %Y", time.localtime(ts)) if ts > 0 else ""


class ArtWidget(QWidget):
    """Square artwork with rounded corners; a glyph tile when there is no picture yet."""

    def __init__(self, size: int):
        super().__init__()
        self.side = px(size)
        self.pixmap = None
        self.setFixedSize(self.side, self.side)

    def set_pixmap(self, pm):
        self.pixmap = pm
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(self.side, self.side)

    def paintEvent(self, ev):
        th = manager().theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, px(14), px(14))
        p.setClipPath(path)
        if self.pixmap is not None and not self.pixmap.isNull():
            dpr = self.devicePixelRatioF()
            pm = self.pixmap.scaled(round(r.width() * dpr), round(r.height() * dpr), Qt.KeepAspectRatioByExpanding,
                                    Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            p.drawPixmap(r.topLeft(), pm)
        else:
            c = QColor(th.accent_fg)
            c.setAlpha(60)
            p.fillRect(r, c)
            from .theme.icons import draw_icon
            s = r.width() * 0.5
            from PySide6.QtCore import QRectF
            draw_icon(p, "cast", QRectF(r.center().x() - s / 2, r.center().y() - s / 2, s, s), QColor(th.text), 1.6)
        p.end()


class NowBar(GlassPanel):
    """Slim now-playing strip at the bottom of the non-player pages."""

    def __init__(self, win):
        super().__init__("panel", 14)
        self.win = win
        h = QHBoxLayout(self)
        h.setContentsMargins(pad(10), px(6), pad(12), px(6))
        h.setSpacing(px(8))
        self.play_btn = _tool("play", "Play / pause (Space)", win.toggle_play, "Play")
        h.addWidget(self.play_btn)
        self.title = ElidedLabel("")
        self.title.setProperty("role", "title")
        h.addWidget(self.title, 1)
        self.time = label("", "caption")
        h.addWidget(self.time)
        h.addWidget(_btn("Open player", lambda: win.navigate("listen")))
        self.refresh()

    def refresh(self):
        t, show = self.win.now_title()
        self.title.setText(f"{t}  ·  {show}" if self.win.current is not None else t)
        self.refresh_time()
        self.refresh_transport()

    def refresh_time(self):
        pos, dur = self.win.time_text()
        self.time.setText(f"{pos} / {dur}" if self.win.has_media else "")

    def refresh_transport(self):
        w = self.win
        playing = w.has_media and not w.backend.paused
        self.play_btn.set_icon_name("pause" if playing else "play")


class _PageWithBar(QWidget):
    def _wrap(self, body: QWidget):
        v = QVBoxLayout(self)
        m = pad(10)
        v.setContentsMargins(m, m, m, m)
        v.setSpacing(pad(10))
        v.addWidget(body, 1)
        self.nowbar = NowBar(self.win)
        v.addWidget(self.nowbar)

    def refresh_time(self):
        self.nowbar.refresh_time()

    def refresh_transport(self):
        self.nowbar.refresh_transport()


# ---- Listen ------------------------------------------------------------------------------------------------------
class ListenPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        root = QHBoxLayout(self)
        m = pad(10)
        root.setContentsMargins(m, m, m, m)
        root.setSpacing(pad(10))
        col = QVBoxLayout()
        col.setSpacing(pad(10))
        root.addLayout(col, 1)

        hero, hv = panel(6, 18)
        top = QHBoxLayout()
        top.setSpacing(pad(16))
        self.art = ArtWidget(170)
        top.addWidget(self.art, 0, Qt.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(px(4))
        self.show_lbl = label("", "eyebrow")
        self.title = label("", "h2", wrap=True)
        self.meta = label("", "caption")
        self.chips = QHBoxLayout()
        self.chips.setSpacing(px(6))
        self.source_chip = label("", chip="accent")
        self.buffer_chip = label("Buffering…", chip="accent")
        self.chips.addWidget(self.source_chip)
        self.chips.addWidget(self.buffer_chip)
        self.chips.addStretch(1)
        info.addWidget(self.show_lbl)
        info.addWidget(self.title)
        info.addWidget(self.meta)
        info.addLayout(self.chips)
        info.addStretch(1)
        self.chapter_lbl = label("", "title", wrap=True)
        info.addWidget(self.chapter_lbl)
        top.addLayout(info, 1)
        hv.addLayout(top)
        col.addWidget(hero)

        bar, bv = panel(4, 14)
        srow = QHBoxLayout()
        srow.setSpacing(px(8))
        self.pos_lbl = label("0:00", "caption")
        self.dur_lbl = label("0:00", "caption")
        self.seek = SeekBar()
        self.seek.seek_requested.connect(win.seek)
        srow.addWidget(self.pos_lbl)
        srow.addWidget(self.seek, 1)
        srow.addWidget(self.dur_lbl)
        bv.addLayout(srow)
        crow = QHBoxLayout()
        crow.setSpacing(px(4))
        crow.addWidget(_tool("prev", "Previous chapter (PgUp)", lambda: win.chapter_step(-1)))
        self.back_btn = _tool("back", "", lambda: win.skip(False), "Skip back")
        crow.addWidget(self.back_btn)
        self.play_btn = _tool("play", "Play / pause (Space)", win.toggle_play, "Play")
        crow.addWidget(self.play_btn)
        self.fwd_btn = _tool("fwd", "", lambda: win.skip(True), "Skip forward")
        crow.addWidget(self.fwd_btn)
        crow.addWidget(_tool("next", "Next chapter (PgDown)", lambda: win.chapter_step(1)))
        crow.addSpacing(px(8))
        self.speed_btn = button("1.00×", None)
        self.speed_btn.setFocusPolicy(Qt.NoFocus)
        self.speed_btn.setToolTip("Speed 0.5× to 3×, the voice keeps its natural pitch. [ slower, ] faster, "
                                  "Backspace back to 1×")
        self.speed_btn.clicked.connect(lambda _=False: win.speed_menu(self.speed_btn))
        crow.addWidget(self.speed_btn)
        self.sleep_btn = ibutton("Sleep", "moon", None)
        self.sleep_btn.setFocusPolicy(Qt.NoFocus)
        self.sleep_btn.setToolTip("Sleep timer: pause after a while, or at the end of the chapter or episode")
        self.sleep_btn.clicked.connect(lambda _=False: win.sleep_menu(self.sleep_btn))
        crow.addWidget(self.sleep_btn)
        crow.addStretch(1)
        self.mute_btn = _tool("volume", "Mute (M)", win.toggle_mute)
        crow.addWidget(self.mute_btn)
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setFixedWidth(px(120))
        self.vol.setFocusPolicy(Qt.NoFocus)
        self.vol.setAccessibleName("Volume")
        self.vol.valueChanged.connect(win.set_volume)
        crow.addWidget(self.vol)
        bv.addLayout(crow)
        col.addWidget(bar)

        self.desc_panel, dv = panel(6, 16)
        dv.addWidget(label("ABOUT THIS EPISODE", "eyebrow"))
        self.desc = label("", "dim", wrap=True)
        self.desc.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.desc.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget "
                         "{ background: transparent; }")
        sc.setWidget(self.desc)
        dv.addWidget(sc, 1)
        col.addWidget(self.desc_panel, 1)

        # drawer: chapters / transcript / people & support
        self.drawer, drv = panel(8, 16)
        self.drawer.setFixedWidth(px(400))
        self.drawer.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.tabs = SegmentedControl([("chapters", "Chapters"), ("transcript", "Transcript"),
                                      ("details", "People")], win.settings.drawer_tab)
        self.tabs.changed.connect(self._tab)
        drv.addWidget(self.tabs)
        self.stack = QStackedWidget()
        # chapters
        chw = QWidget()
        chv = QVBoxLayout(chw)
        chv.setContentsMargins(0, 0, 0, 0)
        self.ch_list = make_list(win.go_chapter, on_pick=win.go_chapter)
        chv.addWidget(self.ch_list, 1)
        self.ch_note = label("", "faint", wrap=True)
        chv.addWidget(self.ch_note)
        self.stack.addWidget(chw)
        # transcript
        tw = QWidget()
        tv = QVBoxLayout(tw)
        tv.setContentsMargins(0, 0, 0, 0)
        frow = QHBoxLayout()
        frow.addWidget(label("Follow along", "caption"))
        frow.addStretch(1)
        self.follow = ToggleSwitch(win.follow_transcript)
        self.follow.setAccessibleName("Follow along")
        self.follow.toggled.connect(win.set_follow_transcript)
        frow.addWidget(self.follow)
        tv.addLayout(frow)
        self.tr_list = make_list(wrap=True, on_pick=self._cue_picked)
        tv.addWidget(self.tr_list, 1)
        self.tr_note = label("", "faint", wrap=True)
        tv.addWidget(self.tr_note)
        self.stack.addWidget(tw)
        # people & support
        self.details = QWidget()
        self.details_v = QVBoxLayout(self.details)
        self.details_v.setContentsMargins(0, 0, 0, 0)
        self.details_v.setSpacing(px(6))
        dsc = QScrollArea()
        dsc.setWidgetResizable(True)
        dsc.setFrameShape(QScrollArea.NoFrame)
        dsc.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget "
                          "{ background: transparent; }")
        dsc.setWidget(self.details)
        self.stack.addWidget(dsc)
        drv.addWidget(self.stack, 1)
        root.addWidget(self.drawer)
        self._cue_rows = 0
        self.refresh()

    def _tab(self, key: str):
        self.win.update_setting(drawer_tab=key)
        self.stack.setCurrentIndex(("chapters", "transcript", "details").index(key))
        if key == "transcript":
            self.refresh_cue(force=True)

    def _cue_picked(self, cue):
        if cue is not None and cue.start >= 0:
            self.win.seek(cue.start)

    # ---- state -> widgets --------------------------------------------------------------------------------
    def refresh(self):
        w = self.win
        title, show = w.now_title()
        self.title.setText(title)
        self.show_lbl.setText(show.upper())
        ep = w.current
        bits = []
        if ep is not None:
            bits = [x for x in (date_text(ep.published), fmt_duration(ep.duration or w.duration()),
                                f"Season {ep.season}" if ep.season else "", f"Episode {ep.number}" if ep.number else "")
                    if x]
        self.meta.setText("  ·  ".join(bits))
        if ep is not None:
            self.source_chip.setText("Downloaded · plays offline" if ep.downloaded else "Streaming")
        elif w.current_file:
            self.source_chip.setText("File on this computer")
        else:
            self.source_chip.setText("")
        self.source_chip.setVisible(bool(self.source_chip.text()))
        self.buffer_chip.setVisible(bool(w.backend is not None and w.backend.buffering and w.has_media))
        self.art.set_pixmap(w.art_for(ep.image or ep.feed_image) if ep is not None else None)
        self.desc.setText(ep.description if ep is not None and ep.description else
                          ("" if ep is not None else "Subscribe to shows in Find & add, then pick an episode in "
                           "Podcasts. Downloaded episodes play without internet. Speed, chapters, transcripts, "
                           "the sleep timer and your keyboard's media keys all work here."))
        self.back_btn.setToolTip(f"Back {w.settings.skip_back} s (←)")
        self.fwd_btn.setToolTip(f"Forward {w.settings.skip_forward} s (→)")
        if self.tabs.current != w.settings.drawer_tab:
            self.tabs.current = w.settings.drawer_tab
            self.tabs.update()
        self.stack.setCurrentIndex(("chapters", "transcript", "details").index(w.settings.drawer_tab))
        self.refresh_time()
        self.refresh_transport()
        self.refresh_chapters()
        self.refresh_transcript()
        self.refresh_details()

    def refresh_time(self):
        w = self.win
        pos, dur = w.time_text()
        self.pos_lbl.setText(pos)
        self.dur_lbl.setText(dur)
        self.seek.set_state(w.position(), w.duration() if w.has_media else 0.0)

    def refresh_transport(self):
        w = self.win
        playing = w.has_media and not w.backend.paused
        self.play_btn.set_icon_name("pause" if playing else "play")
        self.play_btn.setToolTip("Pause (Space)" if playing else "Play (Space)")
        sp = w.settings.speed
        self.speed_btn.setText(f"{sp:.2f}×")
        self.speed_btn.setProperty("variant", "primary" if abs(sp - 1.0) > 1e-6 else None)
        self.sleep_btn.setLabel(w.sleep_text())
        self.sleep_btn.setProperty("variant", "primary" if w.sleep_mode != "off" else None)
        for b in (self.speed_btn, self.sleep_btn):
            b.style().unpolish(b)
            b.style().polish(b)
        self.mute_btn.set_icon_name("mute" if w.settings.muted else "volume")
        self.vol.blockSignals(True)
        self.vol.setValue(w.settings.volume)
        self.vol.blockSignals(False)

    def refresh_chapters(self):
        with self.ch_list.updating():
            w = self.win
            chs = w.chapters()
            self.seek.set_chapters(chs)
            self.ch_list.clear()
            cur = chapter_index_at(chs, w.position())
            for i, c in enumerate(chs):
                it = QListWidgetItem(f"{fmt_time(c.time)}   {c.label()}")
                it.setData(Qt.UserRole, i)
                self.ch_list.addItem(it)
                if i == cur:
                    it.setSelected(True)
            src = "From the podcast's chapters file." if w.feed_chapters else ("From the audio file." if chs else "")
            self.ch_note.setText(w.chapters_note or (src if chs else "This episode has no chapters."))
            self.refresh_chapter()

    def refresh_chapter(self):
        with self.ch_list.updating():
            w = self.win
            c = w.current_chapter()
            self.chapter_lbl.setText(f"▸ {c.label()}" if c is not None else "")
            cur = chapter_index_at(w.chapters(), w.position())
            if 0 <= cur < self.ch_list.count():
                self.ch_list.setCurrentRow(cur)

    def refresh_transcript(self):
        with self.tr_list.updating():
            w = self.win
            self.tr_list.clear()
            for c in w.cues:
                who = f"{c.speaker}: " if c.speaker else ""
                stamp = f"{fmt_time(c.start)}  " if c.start >= 0 else ""
                it = QListWidgetItem(f"{stamp}{who}{c.text}")
                it.setData(Qt.UserRole, c)
                self.tr_list.addItem(it)
            self._cue_rows = len(w.cues)
            self.tr_note.setText(w.transcript_note)
            self.tr_note.setVisible(bool(w.transcript_note))
            self.refresh_cue(force=True)

    def refresh_cue(self, force: bool = False):
        with self.tr_list.updating():
            w = self.win
            i = w._cue_idx
            if 0 <= i < self.tr_list.count():
                self.tr_list.setCurrentRow(i)
                if w.follow_transcript and (force or self.stack.currentIndex() == 1):
                    self.tr_list.scrollToItem(self.tr_list.item(i), QListWidget.PositionAtCenter)

    def refresh_details(self):
        w = self.win
        v = self.details_v
        clear_layout(v)
        ep = w.current
        feed = w.store.feed(ep.feed_id) if ep is not None else None
        persons = (ep.person_list() if ep is not None else []) or \
            ([p for p in _persons(feed.persons)] if feed is not None else [])
        funding = (ep.funding_list() if ep is not None else []) + (_funding(feed.funding) if feed is not None else [])
        v.addWidget(label("PEOPLE", "eyebrow"))
        if persons:
            for p in persons:
                role = ROLE_LABELS.get(p.role, p.role.title())
                row = QHBoxLayout()
                row.addWidget(label(p.name, "title", wrap=True), 1)
                row.addWidget(label(role, chip="accent"))
                holder = QWidget()
                holder.setLayout(row)
                v.addWidget(holder)
                if p.href:
                    v.addWidget(_btn("Open their page", lambda u=p.href: w.open_url(u)))
        else:
            v.addWidget(label("The feed doesn't list who is on this show.", "faint", wrap=True))
        v.addSpacing(px(10))
        v.addWidget(label("SUPPORT THE SHOW", "eyebrow"))
        seen = set()
        shown = 0
        for f in funding:
            if f.url in seen:
                continue
            seen.add(f.url)
            shown += 1
            v.addWidget(_btn(f.label or "Support", lambda u=f.url: w.open_url(u), "primary"))
            v.addWidget(label(f.url, "faint", wrap=True))
        if not shown:
            v.addWidget(label("No support links in this feed.", "faint", wrap=True))
        v.addWidget(label("Links open in your browser only when you click them.", "faint", wrap=True))
        v.addStretch(1)


def _persons(raw: list):
    from ..core.feeds import Person
    return [Person(p.get("name", ""), p.get("role", "host"), p.get("group", "cast"), p.get("href", ""),
                   p.get("img", "")) for p in raw if isinstance(p, dict) and p.get("name")]


def _funding(raw: list):
    from ..core.feeds import Funding
    return [Funding(f.get("url", ""), f.get("label", "")) for f in raw if isinstance(f, dict) and f.get("url")]


# ---- Podcasts ------------------------------------------------------------------------------------------------------
class LibraryPage(_PageWithBar):
    def __init__(self, win):
        super().__init__()
        self.win = win
        body = QWidget()
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(pad(10))
        left, lv = panel(8)
        left.setFixedWidth(px(320))
        lv.addWidget(label("Your shows", "h2"))
        self.feeds = make_list(on_pick=win.select_feed)
        lv.addWidget(self.feeds, 1)
        self.empty = label("No shows yet. Add some in Find & add: search, paste a feed address, or import an "
                           "OPML file from another app.", "faint", wrap=True)
        lv.addWidget(self.empty)
        self.status = label("", "caption", wrap=True)
        lv.addWidget(self.status)
        lv.addWidget(_row(_btn("Check for new episodes", win.refresh_all, None, "retry")))
        h.addWidget(left)
        right, rv = panel(8)
        top = QHBoxLayout()
        top.setSpacing(pad(14))
        self.art = ArtWidget(96)
        top.addWidget(self.art, 0, Qt.AlignTop)
        tcol = QVBoxLayout()
        tcol.setSpacing(px(3))
        self.ftitle = label("", "h2", wrap=True)
        self.fauthor = label("", "caption", wrap=True)
        self.fpeople = label("", "dim", wrap=True)
        self.ferror = label("", "caption", wrap=True)
        tcol.addWidget(self.ftitle)
        tcol.addWidget(self.fauthor)
        tcol.addWidget(self.fpeople)
        tcol.addWidget(self.ferror)
        self.fund_holder = QWidget()
        self.fund_row = FlowLayout(spacing=px(8))
        self.fund_row.setContentsMargins(0, 0, 0, 0)
        self.fund_holder.setLayout(self.fund_row)
        tcol.addWidget(self.fund_holder)
        top.addLayout(tcol, 1)
        rv.addLayout(top)
        self.episodes = make_list(lambda eid: win.play_episode(eid), wrap=True)
        self.episodes.itemSelectionChanged.connect(self._ep_selected)
        rv.addWidget(self.episodes, 1)
        self.actions = _row(_btn("Play", self._play, "primary", "play"), _btn("Add to queue", self._queue, None, "queue"),
                            _btn("Play next", self._queue_front, None, "plus"),
                            _btn("Download", self._download, None, "download"),
                            _btn("Played / not played", self._played, None, "check"),
                            _btn("Remove show", self._remove, None, "trash"))
        rv.addWidget(self.actions)
        h.addWidget(right, 1)
        self._wrap(body)
        self.refresh()

    def _sel(self) -> int | None:
        it = self.episodes.currentItem()
        return it.data(Qt.UserRole) if it is not None else None

    def _ep_selected(self):
        self.win.selected_episode = self._sel()

    def _play(self):
        e = self._sel()
        if e is not None:
            self.win.play_episode(e)
            self.win.navigate("listen")

    def _queue(self):
        e = self._sel()
        if e is not None:
            self.win.enqueue(e)

    def _queue_front(self):
        e = self._sel()
        if e is not None:
            self.win.enqueue(e, front=True)

    def _download(self):
        e = self._sel()
        if e is not None:
            self.win.start_download(e)

    def _played(self):
        e = self._sel()
        if e is not None:
            self.win.toggle_played(e)

    def _remove(self):
        if self.win.selected_feed is not None:
            self.win.remove_feed(self.win.selected_feed)

    def refresh(self):
        with self.feeds.updating():
            self._refresh()

    def _refresh(self):
        w = self.win
        feeds = w.store.feeds()
        self.feeds.clear()
        for f in feeds:
            it = QListWidgetItem(f"{f.title or f.url}" + (f"   ({f.unplayed} new)" if f.unplayed else ""))
            it.setData(Qt.UserRole, f.id)
            it.setToolTip(f.url)
            self.feeds.addItem(it)
            if f.id == w.selected_feed:
                it.setSelected(True)
                self.feeds.setCurrentItem(it)
        self.empty.setVisible(not feeds)
        self.status.setText(w.status_note)
        self.status.setVisible(bool(w.status_note))
        feed = w.store.feed(w.selected_feed) if w.selected_feed is not None else None
        self.ftitle.setText(feed.title if feed else "Pick a show")
        self.fauthor.setText(feed.author if feed else "")
        people = ", ".join(f"{p.name} ({ROLE_LABELS.get(p.role, p.role.title())})" for p in _persons(feed.persons)) \
            if feed else ""
        self.fpeople.setText(people)
        self.fpeople.setVisible(bool(people))
        self.ferror.setText(f"Last check: {feed.last_error}" if feed and feed.last_error else "")
        self.ferror.setVisible(bool(feed and feed.last_error))
        clear_layout(self.fund_row)
        for f in (_funding(feed.funding) if feed else []):
            self.fund_row.addWidget(_btn(f.label or "Support the show", lambda u=f.url: w.open_url(u), "primary",
                                         "star"))
        self.art.set_pixmap(w.art_for(feed.image) if feed else None)
        self.episodes.clear()
        queued = set(w.store.queue_ids())
        if feed:
            for ep in w.store.episodes(feed.id):
                status = []
                if ep.played:
                    status.append("✓ played")
                elif ep.position > 1:
                    left = (ep.duration - ep.position) if ep.duration else 0
                    status.append(f"▶ {fmt_duration(left)} left" if left > 60 else "▶ started")
                else:
                    status.append("● new")
                dl = w.download_text(ep)
                if dl:
                    status.append(f"⬇ {dl}")
                if ep.id in queued:
                    status.append("in queue")
                meta = "  ·  ".join(x for x in (date_text(ep.published), fmt_duration(ep.duration), *status) if x)
                it = QListWidgetItem(f"{ep.title}\n{meta}")
                it.setData(Qt.UserRole, ep.id)
                self.episodes.addItem(it)
                if ep.id == w.selected_episode:
                    self.episodes.setCurrentItem(it)
        self.actions.setVisible(feed is not None)
        self.nowbar.refresh()


# ---- Queue & downloads ---------------------------------------------------------------------------------------------
class QueuePage(_PageWithBar):
    def __init__(self, win):
        super().__init__()
        self.win = win
        body = QWidget()
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(pad(10))
        q, qv = panel(8)
        qv.addWidget(label("Up next", "h2"))
        qv.addWidget(label("When an episode ends, the next one here starts. Finished episodes leave the queue.",
                           "caption", wrap=True))
        self.queue = make_list(lambda eid: win.play_episode(eid), wrap=True)
        qv.addWidget(self.queue, 1)
        self.q_empty = label("The queue is empty. In Podcasts, pick an episode and press Add to queue.", "faint",
                             wrap=True)
        qv.addWidget(self.q_empty)
        qv.addWidget(_row(_btn("Play", lambda: self._q(win.play_episode), "primary", "play"),
                          _btn("Up", lambda: self._q(lambda e: win.move_queue(e, -1)), None, "chevron_up"),
                          _btn("Down", lambda: self._q(lambda e: win.move_queue(e, 1)), None, "chevron_down"),
                          _btn("Remove", lambda: self._q(win.dequeue), None, "close"),
                          _btn("Clear", win.clear_queue, None, "trash")))
        h.addWidget(q, 1)
        d, dv = panel(8)
        dv.addWidget(label("Downloads", "h2"))
        self.dl_dir = label("", "caption", wrap=True)
        dv.addWidget(self.dl_dir)
        self.dls = make_list(lambda eid: win.play_episode(eid), wrap=True)
        dv.addWidget(self.dls, 1)
        self.d_empty = label("No downloads yet. Downloaded episodes play without internet.", "faint", wrap=True)
        dv.addWidget(self.d_empty)
        dv.addWidget(_row(_btn("Play", lambda: self._d(win.play_episode), "primary", "play"),
                          _btn("Cancel download", lambda: self._d(win.cancel_download), None, "close"),
                          _btn("Delete file", lambda: self._d(win.delete_download), None, "trash"),
                          _btn("Open folder", win.open_download_dir, None, "folder")))
        h.addWidget(d, 1)
        self._wrap(body)
        self.refresh()

    def _q(self, fn):
        it = self.queue.currentItem()
        if it is not None:
            fn(it.data(Qt.UserRole))

    def _d(self, fn):
        it = self.dls.currentItem()
        if it is not None:
            fn(it.data(Qt.UserRole))

    def refresh(self):
        w = self.win
        sel = self.queue.currentItem().data(Qt.UserRole) if self.queue.currentItem() is not None else None
        self.queue.clear()
        rows = w.store.queue()
        for n, ep in enumerate(rows, 1):
            playing = w.current is not None and w.current.id == ep.id
            meta = "  ·  ".join(x for x in (ep.feed_title, fmt_duration(ep.duration),
                                            "downloaded" if ep.downloaded else "streams") if x)
            it = QListWidgetItem(f"{'▶' if playing else n}.  {ep.title}\n{meta}")
            it.setData(Qt.UserRole, ep.id)
            self.queue.addItem(it)
            if ep.id == sel:
                self.queue.setCurrentItem(it)
        self.q_empty.setVisible(not rows)
        self.refresh_downloads()
        self.nowbar.refresh()

    def refresh_downloads(self):
        w = self.win
        self.dl_dir.setText(f"Saved in {w.download_dir()}")
        sel = self.dls.currentItem().data(Qt.UserRole) if self.dls.currentItem() is not None else None
        self.dls.clear()
        active = [w.store.episode(eid) for eid in list(w.downloads)]
        done = [e for e in w.store.downloaded() if e.id not in w.downloads]
        for ep in [e for e in active if e is not None] + done:
            it = QListWidgetItem(f"{ep.title}\n{ep.feed_title}  ·  {w.download_text(ep) or 'file missing'}")
            it.setData(Qt.UserRole, ep.id)
            self.dls.addItem(it)
            if ep.id == sel:
                self.dls.setCurrentItem(it)
        self.d_empty.setVisible(self.dls.count() == 0)


# ---- Find & add ----------------------------------------------------------------------------------------------------
class FindPage(_PageWithBar):
    def __init__(self, win):
        super().__init__()
        self.win = win
        body = QWidget()
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(pad(10))
        s, sv = panel(8)
        sv.addWidget(label("Search the Podcast Index", "h2"))
        self.mode = label("", "caption", wrap=True)
        sv.addWidget(self.mode)
        srow = QHBoxLayout()
        self.term = QLineEdit()
        self.term.setPlaceholderText("Show name, topic or person")
        self.term.setAccessibleName("Search words")
        self.term.returnPressed.connect(lambda: win.search(self.term.text()))
        srow.addWidget(self.term, 1)
        srow.addWidget(_btn("Search", lambda: win.search(self.term.text()), "primary", "search"))
        sv.addLayout(srow)
        self.note = label("", "caption", wrap=True)
        sv.addWidget(self.note)
        self.results = make_list(self._subscribe_url, wrap=True)
        sv.addWidget(self.results, 1)
        sv.addWidget(_row(_btn("Subscribe", self._subscribe, "primary", "plus")))
        h.addWidget(s, 3)
        a, av = panel(8)
        av.addWidget(label("Add by feed address", "h2"))
        av.addWidget(label("Paste the RSS feed address of any podcast (it often ends in /rss or /feed).",
                           "caption", wrap=True))
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://example.com/podcast/rss")
        self.url.setAccessibleName("Feed address")
        self.url.returnPressed.connect(self._add_url)
        av.addWidget(self.url)
        av.addWidget(_row(_btn("Add show", self._add_url, "primary", "plus")))
        self.status = label("", "caption", wrap=True)
        av.addWidget(self.status)
        av.addSpacing(px(14))
        av.addWidget(label("Move from another app", "h2"))
        av.addWidget(label("OPML is the file podcast apps use to move subscriptions. Import one from your old app, "
                           "or export yours as a backup.", "caption", wrap=True))
        av.addWidget(_row(_btn("Import OPML…", win.import_opml_dialog, None, "open"),
                          _btn("Export OPML…", win.export_opml_dialog, None, "save")))
        av.addSpacing(px(14))
        av.addWidget(label("Open an audio file…", "h2"))
        av.addWidget(label("Plays any audio file on this computer, with its chapters and a transcript file of "
                           "the same name (.vtt, .srt or .json).", "caption", wrap=True))
        av.addWidget(_row(_btn("Open file…", win.open_file_dialog, None, "folder")))
        av.addStretch(1)
        h.addWidget(a, 2)
        self._wrap(body)
        self.refresh()

    def _subscribe_url(self, url):
        if url:
            self.win.subscribe_url(url)

    def _subscribe(self):
        it = self.results.currentItem()
        if it is not None:
            self._subscribe_url(it.data(Qt.UserRole))

    def _add_url(self):
        self.win.subscribe_url(self.url.text(), on_done=lambda r: r.status != "error" and self.url.clear())

    def refresh(self):
        w = self.win
        self.mode.setText(w.search_mode_text())
        self.note.setText(w.search_note)
        self.note.setVisible(bool(w.search_note))
        self.status.setText(w.status_note)
        self.status.setVisible(bool(w.status_note))
        self.results.clear()
        for r in w.search_results:
            have = w.store.has_feed(r.feed_url)
            meta = "  ·  ".join(x for x in (r.author, r.genre, f"{r.episodes} episodes" if r.episodes else "",
                                            "✓ subscribed" if have else "") if x)
            it = QListWidgetItem(f"{r.title}\n{meta}")
            it.setData(Qt.UserRole, r.feed_url)
            it.setToolTip(r.feed_url)
            self.results.addItem(it)
        self.nowbar.refresh()
