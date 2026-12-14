"""TekCast's own settings sections (Appearance, with Ember / Jungle / custom colours, font and size, comes from
the glass kit). Every change saves at once."""
from __future__ import annotations

from PySide6.QtWidgets import QLineEdit, QWidget

from ..core.settings import ENGINE_LABELS, ENGINES, SKIP_CHOICES
from .theme.flowlayout import FlowLayout
from .theme.layout import px
from .theme.settings_kit import APPEARANCE, Section, SettingRow, combo, field, section
from .theme.widgets import ToggleSwitch, button, label


def _switch(on: bool, name: str, cb):
    t = ToggleSwitch(on)
    t.setAccessibleName(name)
    t.toggled.connect(cb)
    return t


def _buttons(*pairs):
    holder = QWidget()
    row = FlowLayout(spacing=px(8))
    row.setContentsMargins(0, 0, 0, 0)
    for text, cb in pairs:
        b = button(text, None)
        b.clicked.connect(lambda _=False, c=cb: c())
        row.addWidget(b)
    holder.setLayout(row)
    return holder


def _choice(items: list[str], cur: int, name: str, cb, width: int = 220):
    c = combo(items, cur, width)
    c.setAccessibleName(name)
    c.currentIndexChanged.connect(cb)
    return c


def sections(win) -> list[Section]:
    s = win.settings

    def playback():
        eng = _choice([ENGINE_LABELS[e] for e in ENGINES], ENGINES.index(s.engine), "Playback engine",
                      lambda i: win.set_engine(ENGINES[i]))
        skips = [f"{n} s" for n in SKIP_CHOICES]
        back = _choice(skips, SKIP_CHOICES.index(s.skip_back), "Skip back",
                       lambda i: win.update_setting(skip_back=SKIP_CHOICES[i]), 120)
        fwd = _choice(skips, SKIP_CHOICES.index(s.skip_forward), "Skip forward",
                      lambda i: win.update_setting(skip_forward=SKIP_CHOICES[i]), 120)
        return section("Playback", [
            SettingRow("Playback engine", "Auto uses libmpv (chapters inside audio files, every format, smooth "
                       f"streaming) and falls back to Qt Multimedia when libmpv is missing. In use now: "
                       f"{win.engine_label()}.", eng),
            SettingRow("Skip back", "The ← key and the back button.", back),
            SettingRow("Skip forward", "The → key and the forward button.", fwd),
            SettingRow("Media keys in the background", "Your keyboard's Play/Pause, Next and Previous keys control "
                       "TekCast even when another window is in front (Windows). Next/Previous jump by chapter, or "
                       "skip when there are no chapters. Off: they only work while TekCast is in front.",
                       _switch(s.global_media_keys, "Media keys in the background", win.set_global_media_keys)),
            SettingRow("Open files in the running window", "When TekCast is already open, an audio or OPML file "
                       "opened from Explorer, \"Open with\" or the command line goes to that window and brings it "
                       "to the front. Off: every launch opens its own window.",
                       _switch(s.single_instance, "Open files in the running window",
                               lambda on: win.update_setting(single_instance=on))),
        ])

    def library():
        win.w_download_dir = label(win.download_dir(), "caption", wrap=True)
        return section("Library & downloads", [
            SettingRow("Download folder", "Where downloaded episodes are saved, one folder per show.",
                       _buttons(("Change…", win.choose_download_dir), ("Open folder", win.open_download_dir))),
            win.w_download_dir,
            SettingRow("Check for new episodes at start", "Off by default: TekCast only goes online when you ask. "
                       "On: it checks your shows once when it opens.",
                       _switch(s.refresh_on_start, "Check for new episodes at start",
                               lambda on: win.update_setting(refresh_on_start=on))),
            SettingRow("Download new episodes", "After a check finds new episodes, download them automatically.",
                       _switch(s.auto_download_new, "Download new episodes",
                               lambda on: win.update_setting(auto_download_new=on))),
        ], "Your library lives in one file on this computer. Nothing about what you listen to is sent anywhere.")

    def search_section():
        key = field(s.pi_key, mono=True, width=320)
        key.setPlaceholderText("API key")
        key.setAccessibleName("Podcast Index API key")
        secret = field(s.pi_secret, mono=True, width=320)
        secret.setEchoMode(QLineEdit.Password)
        secret.setPlaceholderText("API secret")
        secret.setAccessibleName("Podcast Index API secret")
        return section("Search", [
            SettingRow("How search works", "Without a key TekCast uses the Podcast Index's free keyless search. With "
                       "your own free key the results are better. Get one at api.podcastindex.org (they ask for an "
                       "email address that isn't a free webmail one). The key stays on this computer and is only "
                       "sent to api.podcastindex.org when you search.",
                       _buttons(("Get a key", lambda: win.open_url("https://api.podcastindex.org/signup")))),
            SettingRow("API key", "", key),
            SettingRow("API secret", "", secret),
            SettingRow("", "", _buttons(("Save key", lambda: win.save_pi_key(key.text(), secret.text())),
                                        ("Remove key", lambda: (key.clear(), secret.clear(),
                                                                win.save_pi_key("", ""))))),
        ])

    def updates_section():
        win.w_update_status = label(win.update_status, "caption", wrap=True)
        return section("Updates", [
            SettingRow("Check for updates at start-up", "Off by default. When on, TekCast asks GitHub once at "
                       "start-up whether a newer version exists. Nothing about you or your library is sent.",
                       _switch(s.check_updates_on_startup, "Check for updates at start-up",
                               lambda on: win.update_setting(check_updates_on_startup=on))),
            SettingRow("Check for a newer TekCast now", "", _buttons(("Check now", win.check_updates))),
            win.w_update_status,
        ])

    return [Section("playback", "Playback", "cast", playback),
            Section("library", "Library & downloads", "download", library),
            Section("search", "Search", "search", search_section),
            Section(APPEARANCE, "Appearance", "palette"),
            Section("updates", "Updates", "retry", updates_section)]
