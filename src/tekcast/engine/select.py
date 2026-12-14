"""Pick the playback engine: Auto tries libmpv first, then Qt Multimedia."""
from __future__ import annotations

from . import mpv_ctypes


def mpv_available() -> bool:
    return mpv_ctypes.load_library() is not None


def qt_available() -> bool:
    from .qt_backend import AVAILABLE
    return AVAILABLE


def resolve(preference: str) -> str:
    """'mpv' or 'qt' for a preference of auto / mpv / qt (falls back when the wanted engine is missing)."""
    if preference in ("auto", "mpv") and mpv_available():
        return "mpv"
    if qt_available():
        return "qt"
    return "mpv" if mpv_available() else "none"


def create(preference: str, parent=None, silent: bool = False):
    kind = resolve(preference)
    notes = []
    if preference == "mpv" and kind != "mpv":
        notes.append("libmpv was not found, so TekCast is using Qt Multimedia.")
    if kind == "mpv":
        from .mpv_backend import MpvBackend
        try:
            return MpvBackend(parent, silent=silent), notes
        except Exception as exc:  # noqa: BLE001
            notes.append(f"libmpv failed to start ({exc}); using Qt Multimedia.")
            if not qt_available():
                raise
    from .qt_backend import QtMultimediaBackend
    return QtMultimediaBackend(parent, silent=silent), notes
