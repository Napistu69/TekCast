"""What every playback engine offers the window. Engines speak in seconds."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

SPEED_MIN, SPEED_MAX = 0.5, 3.0


@dataclass(frozen=True)
class Chapter:
    """An embedded chapter (ID3 CHAP in MP3, MP4/M4A chapters), as the engine reports it."""
    index: int
    time: float
    title: str = ""

    def label(self) -> str:
        return self.title or f"Chapter {self.index + 1}"


def is_url(source: str) -> bool:
    return source.lower().startswith(("http://", "https://"))


class Backend(QObject):
    """Base class. Engines emit these signals from the GUI thread."""
    position_changed = Signal(float)
    duration_changed = Signal(float)
    pause_changed = Signal(bool)
    chapters_changed = Signal()
    file_loaded = Signal(str)
    ended = Signal(str)            # "eof" | "error"
    error = Signal(str)
    buffering_changed = Signal(bool)

    name = "none"
    label = "None"
    supports = frozenset()         # "chapters", "streams"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = ""
        self.position = 0.0
        self.duration = 0.0
        self.paused = True
        self.speed = 1.0
        self.volume = 80
        self.muted = False
        self.buffering = False

    def version(self) -> str:
        return ""

    def load(self, source: str, start: float = 0.0) -> None: ...
    def play(self) -> None: ...
    def pause(self) -> None: ...
    def stop(self) -> None: ...
    def seek(self, seconds: float) -> None: ...
    def set_speed(self, speed: float) -> None: ...
    def set_volume(self, volume: int) -> None: ...
    def set_muted(self, muted: bool) -> None: ...
    def chapters(self) -> list[Chapter]: return []
    def close(self) -> None: ...

    @staticmethod
    def clamp_speed(speed: float) -> float:
        return max(SPEED_MIN, min(SPEED_MAX, round(float(speed), 2)))

    def toggle_pause(self) -> None:
        self.play() if self.paused else self.pause()

    def seek_relative(self, delta: float) -> None:
        target = self.position + delta
        if self.duration > 0:
            target = min(target, max(0.0, self.duration - 0.5))
        self.seek(max(0.0, target))
