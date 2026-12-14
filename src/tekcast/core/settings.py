"""TekCast's own settings (settings.json in the data folder). The look lives in appearance.json (glass kit).

The optional Podcast Index key and secret live here too, on this computer only. They are never logged, never
sent anywhere except to api.podcastindex.org when you search, and never shipped with TekCast."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .paths import settings_path

ENGINES = ("auto", "mpv", "qt")
ENGINE_LABELS = {"auto": "Auto (libmpv → Qt)", "mpv": "libmpv", "qt": "Qt Multimedia"}
SPEED_MIN, SPEED_MAX = 0.5, 3.0
SKIP_CHOICES = (5, 10, 15, 30, 45, 60)


@dataclass
class Settings:
    engine: str = "auto"
    volume: int = 80
    muted: bool = False
    speed: float = 1.0
    skip_back: int = 15
    skip_forward: int = 30
    download_dir: str = ""            # "" = <data>/episodes
    auto_download_new: bool = False   # fetch new episodes of subscribed shows after a refresh
    refresh_on_start: bool = False    # off by default: TekCast never goes online by itself unless you say so
    keep_played_downloads: bool = True
    global_media_keys: bool = True    # Windows: play/pause/next keys work while TekCast is in the background
    single_instance: bool = True      # open files in the running window
    check_updates_on_startup: bool = False
    pi_key: str = ""                  # optional Podcast Index API key (bring your own)
    pi_secret: str = ""
    drawer_tab: str = "chapters"
    last_dir: str = ""
    window_zoomed: bool = False
    path: str = ""

    @classmethod
    def load(cls, path: str | os.PathLike | None = None) -> "Settings":
        p = Path(path) if path else settings_path()
        s = cls(path=str(p))
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        if isinstance(data, dict):
            for f in fields(cls):
                if f.name == "path" or f.name not in data:
                    continue
                cur, new = getattr(s, f.name), data[f.name]
                if isinstance(cur, float) and isinstance(new, (int, float)) and not isinstance(new, bool):
                    setattr(s, f.name, float(new))
                elif type(new) is type(cur):
                    setattr(s, f.name, new)
        s.clamp()
        return s

    def clamp(self) -> None:
        self.volume = max(0, min(100, self.volume))
        self.speed = round(max(SPEED_MIN, min(SPEED_MAX, self.speed)), 2)
        if self.engine not in ENGINES:
            self.engine = "auto"
        if self.skip_back not in SKIP_CHOICES:
            self.skip_back = 15
        if self.skip_forward not in SKIP_CHOICES:
            self.skip_forward = 30
        if self.drawer_tab not in ("chapters", "transcript", "details"):
            self.drawer_tab = "chapters"
        self.pi_key, self.pi_secret = self.pi_key.strip(), self.pi_secret.strip()

    @property
    def has_pi_key(self) -> bool:
        return bool(self.pi_key and self.pi_secret)

    def save(self) -> None:
        self.clamp()
        p = Path(self.path) if self.path else settings_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".settings-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({k: v for k, v in asdict(self).items() if k != "path"}, fh, indent=2)
        os.replace(tmp, p)

    def __repr__(self) -> str:          # never print the secret
        return f"Settings(engine={self.engine!r}, speed={self.speed}, pi_key={'set' if self.pi_key else 'none'})"
