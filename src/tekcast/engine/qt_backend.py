"""Fallback engine: Qt Multimedia (LGPL, part of PySide6). Used when libmpv is missing or you pick it in Settings.
Plays files and web addresses with speed (pitch kept on Qt 6.10+), volume and seeking. No embedded chapters (feed
chapters still work, because TekCast draws those itself)."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl

from .base import Backend, is_url

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    AVAILABLE = True
except ImportError:  # pragma: no cover
    AVAILABLE = False


def qt_version() -> str:
    from PySide6 import QtCore
    return QtCore.qVersion()


class QtMultimediaBackend(Backend):
    name = "qt"
    label = "Qt Multimedia"
    supports = frozenset({"streams"})

    def __init__(self, parent=None, silent: bool = False):
        super().__init__(parent)
        if not AVAILABLE:
            raise RuntimeError("Qt Multimedia is not available")
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        if hasattr(self.player, "setPitchCompensation"):
            try:
                self.player.setPitchCompensation(True)
            except Exception:  # noqa: BLE001
                pass
        self._start = 0.0
        self.player.positionChanged.connect(self._on_pos)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(lambda _e, msg: self.error.emit(msg or "This episode can't be played."))
        self.set_volume(self.volume)
        if silent:
            self.audio.setMuted(True)

    def version(self) -> str:
        return f"Qt {qt_version()} Multimedia"

    def _on_pos(self, ms: int):
        self.position = ms / 1000.0
        self.position_changed.emit(self.position)

    def _on_duration(self, ms: int):
        self.duration = ms / 1000.0
        self.duration_changed.emit(self.duration)

    def _on_state(self, state):
        self.paused = state != QMediaPlayer.PlaybackState.PlayingState
        self.pause_changed.emit(self.paused)

    def _on_status(self, status):
        S = QMediaPlayer.MediaStatus
        if status in (S.LoadedMedia, S.BufferedMedia) and self.path and self._start > 0:
            self.player.setPosition(int(self._start * 1000))
            self._start = 0.0
        if status == S.LoadedMedia and self.path:
            self.file_loaded.emit(self.path)
        elif status == S.EndOfMedia:
            self.ended.emit("eof")
        elif status == S.InvalidMedia:
            self.ended.emit("error")
        buffering = status in (S.LoadingMedia, S.StalledMedia)
        if buffering != self.buffering:
            self.buffering = buffering
            self.buffering_changed.emit(buffering)

    def load(self, source: str, start: float = 0.0) -> None:
        self.path = source
        self.position = self.duration = 0.0
        self._start = start
        self.player.setSource(QUrl(source) if is_url(source) else QUrl.fromLocalFile(os.path.abspath(source)))
        self.player.setPlaybackRate(self.speed)
        self.player.play()

    def play(self) -> None:
        self.player.play()

    def pause(self) -> None:
        self.player.pause()

    def stop(self) -> None:
        self.player.stop()
        self.player.setSource(QUrl())
        self.path = ""
        self.position = self.duration = 0.0

    def seek(self, seconds: float) -> None:
        if self.path:
            self.player.setPosition(int(max(0.0, seconds) * 1000))

    def set_speed(self, speed: float) -> None:
        self.speed = self.clamp_speed(speed)
        self.player.setPlaybackRate(self.speed)

    def set_volume(self, volume: int) -> None:
        self.volume = max(0, min(100, int(volume)))
        self.audio.setVolume(self.volume / 100.0)

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        self.audio.setMuted(self.muted)

    def close(self) -> None:
        self.player.stop()
