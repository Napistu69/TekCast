"""Primary engine: libmpv (LGPL build) through tekcast.engine.mpv_ctypes (our own MIT ctypes binding).

Audio only (no video window). Locked-down options: no config files, no scripts (Lua/JS), no youtube-dl, no
on-screen controller, no input bindings of its own. Speed changes keep the pitch (mpv's scaletempo2 filter).
Episodes play from a downloaded file or stream over http(s) with a read-ahead cache. Embedded chapters (ID3 CHAP,
MP4 chapters) come from libmpv's chapter list."""
from __future__ import annotations

from PySide6.QtCore import QTimer

from .. import USER_AGENT
from . import mpv_ctypes as mc
from .base import Backend, Chapter

SAFE_OPTIONS = {
    "config": "no", "ytdl": "no", "load-scripts": "no", "osc": "no", "load-osd-console": "no",
    "load-stats-overlay": "no", "load-auto-profiles": "no", "load-select": "no", "load-positioning": "no",
    "input-default-bindings": "no", "input-vo-keyboard": "no", "input-builtin-bindings": "no",
    "terminal": "no", "idle": "yes", "keep-open": "yes", "sub-auto": "no", "audio-file-auto": "no",
    "cover-art-auto": "no", "audio-display": "no", "vid": "no", "vo": "null", "force-window": "no",
    "audio-pitch-correction": "yes", "save-position-on-quit": "no", "resume-playback": "no", "hr-seek": "yes",
    "cache": "yes", "demuxer-max-bytes": "96MiB", "demuxer-readahead-secs": "60", "network-timeout": "30",
    "user-agent": USER_AGENT,
    # FFmpeg may only open these (udp is linked into FFmpeg 8's TLS code but never allowed to be used):
    "stream-lavf-o": "protocol_whitelist=[file,http,https,tcp,tls,crypto,data,cache,subfile]",
}
ALLOWED_SCHEMES = ("http://", "https://")
OBSERVE = (("time-pos", mc.FMT_DOUBLE), ("duration", mc.FMT_DOUBLE), ("pause", mc.FMT_FLAG),
           ("chapter-list", mc.FMT_NODE), ("eof-reached", mc.FMT_FLAG), ("paused-for-cache", mc.FMT_FLAG))


class MpvBackend(Backend):
    name = "mpv"
    label = "libmpv"
    supports = frozenset({"chapters", "streams"})

    def __init__(self, parent=None, silent: bool = False, lib=None, extra_options: dict | None = None,
                 poll_ms: int = 30):
        """silent=True: no sound device (tests, screenshots)."""
        super().__init__(parent)
        opts = dict(SAFE_OPTIONS)
        if silent:
            opts["ao"] = "null"
        opts.update(extra_options or {})
        self.m = mc.Mpv(lib, initialize=False)
        self.skipped_options: list[str] = []
        for k, v in opts.items():
            try:
                self.m.set_option(k, v)
            except mc.MpvError:
                self.skipped_options.append(k)      # option unknown to this libmpv version
        self.m.initialize()
        for prop, fmt in OBSERVE:
            self.m.observe(prop, fmt)
        self._chapters: list[dict] = []
        self._ended = False
        self.timer = QTimer(self)
        self.timer.setInterval(poll_ms)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def version(self) -> str:
        return self.m.get_string("mpv-version") or "mpv"

    # ---- events ---------------------------------------------------------------------------------------------
    def poll(self) -> None:
        if not self.m.handle:
            return
        for eid, p in self.m.events():
            if eid == mc.EV_PROPERTY_CHANGE and p:
                self._on_prop(p["name"], p["value"])
            elif eid == mc.EV_FILE_LOADED:
                self._on_loaded()
            elif eid == mc.EV_END_FILE and p and p["reason"] == mc.END_ERROR:
                self.error.emit(f"This episode can't be played ({p['error']}).")
                self.ended.emit("error")

    def _on_prop(self, name: str, value) -> None:
        if name == "time-pos" and value is not None:
            self.position = float(value)
            self.position_changed.emit(self.position)
        elif name == "duration" and value is not None:
            self.duration = float(value)
            self.duration_changed.emit(self.duration)
        elif name == "pause" and value is not None:
            self.paused = bool(value)
            self.pause_changed.emit(self.paused)
        elif name == "chapter-list":
            self._chapters = value or []
            self.chapters_changed.emit()
        elif name == "paused-for-cache" and value is not None:
            self.buffering = bool(value)
            self.buffering_changed.emit(self.buffering)
        elif name == "eof-reached":
            if value and not self._ended and self.path:
                self._ended = True
                self.ended.emit("eof")
            elif not value:
                self._ended = False

    def _on_loaded(self) -> None:
        self._try_set("start", "none")
        self._try_set("speed", float(self.speed))
        self._try_set("volume", float(self.volume))
        self._try_set("mute", bool(self.muted))
        self.file_loaded.emit(self.path)

    def _try_set(self, name, value) -> bool:
        try:
            self.m.set(name, value)
            return True
        except mc.MpvError:
            return False

    # ---- transport --------------------------------------------------------------------------------------------
    def load(self, source: str, start: float = 0.0) -> None:
        self.path = source
        self.position, self.duration, self._ended = 0.0, 0.0, False
        self._chapters = []
        self._try_set("start", f"{start:.3f}" if start > 0 else "none")
        self.m.command("loadfile", source, "replace")
        self._try_set("pause", False)

    def play(self) -> None:
        if self._ended and self.duration:
            self.seek(0.0)
        self._try_set("pause", False)

    def pause(self) -> None:
        self._try_set("pause", True)

    def stop(self) -> None:
        try:
            self.m.command("stop")
        except mc.MpvError:
            pass
        self.path = ""
        self.position = self.duration = 0.0
        self._chapters = []

    def seek(self, seconds: float) -> None:
        if not self.path:
            return
        try:
            self.m.command("seek", f"{max(0.0, seconds):.3f}", "absolute+exact")
        except mc.MpvError:
            pass

    def set_speed(self, speed: float) -> None:
        self.speed = self.clamp_speed(speed)
        self._try_set("speed", float(self.speed))

    def set_volume(self, volume: int) -> None:
        self.volume = max(0, min(100, int(volume)))
        self._try_set("volume", float(self.volume))

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        self._try_set("mute", self.muted)

    def chapters(self) -> list[Chapter]:
        return [Chapter(i, float(c.get("time", 0.0)), c.get("title", "") or "") for i, c in enumerate(self._chapters)]

    def audio_filter(self) -> str:
        """What mpv is using to change speed (scaletempo2 = speed without the chipmunk voice)."""
        try:
            node = self.m.get_node("af") or []
            names = [str(f.get("name")) for f in node if isinstance(f, dict)]
            return ",".join(names)
        except mc.MpvError:
            return ""

    def close(self) -> None:
        self.timer.stop()
        self.m.close()
