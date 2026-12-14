"""Where TekCast keeps its own files.

Installed:  Windows %APPDATA%\\TekCast    Linux/macOS ~/.config/tekcast
Portable:   ./data beside the program, when a file named portable.flag sits next to the exe or --portable is given
TEKCAST_DATA_DIR overrides both (tests).
Downloaded episodes go to <data>/episodes unless you pick another folder in Settings."""
from __future__ import annotations

import os
import sys
from pathlib import Path

PORTABLE_FLAG = "portable.flag"
_portable_forced = False


def set_portable(on: bool) -> None:
    global _portable_forced
    _portable_forced = bool(on)


def program_dir() -> Path:
    """Folder of TekCast.exe when frozen, else the source checkout root (where app.py lives)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def is_portable() -> bool:
    return _portable_forced or (program_dir() / PORTABLE_FLAG).is_file()


def data_dir() -> Path:
    env = os.environ.get("TEKCAST_DATA_DIR")
    if env:
        p = Path(env)
    elif is_portable():
        p = program_dir() / "data"
    elif sys.platform == "win32":
        p = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "TekCast"
    else:
        p = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tekcast"
    p.mkdir(parents=True, exist_ok=True)
    return p


def settings_path() -> Path:
    return data_dir() / "settings.json"


def library_path() -> Path:
    return data_dir() / "library.db"


def default_download_dir() -> Path:
    return data_dir() / "episodes"
