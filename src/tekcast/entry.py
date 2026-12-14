"""One entry point for TekCast.

    tekcast [audio-file | subscriptions.opml]   open the window (plays the file / imports the OPML)
    tekcast --portable ...            keep settings and the library in ./data beside the program
    tekcast --diagnose [out.json]     no-window self-check (JSON), exit 0 when a playback engine is usable
    tekcast --version                 print the version and exit
    tekcast --smoke-screenshot out.png [--theme jungle] [--scale 1.5] [--page listen] [--demo DIR] [--settings]
"""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--portable" in argv:
        from .core import paths
        paths.set_portable(True)
        argv = [a for a in argv if a != "--portable"]
    if argv[:1] in (["--version"], ["-V"]):
        from . import APP_NAME, APP_VERSION
        _say(f"{APP_NAME} {APP_VERSION}")
        return 0
    if argv[:1] in (["--help"], ["-h"]):
        _say(__doc__.strip())
        return 0
    if argv[:1] == ["--diagnose"]:
        from .core.diagnose import run
        return run(argv[1] if len(argv) > 1 and not argv[1].startswith("--") else None,
                   plain="--plain" in argv)
    from .gui.app import main as gui_main
    return gui_main(argv)


def _say(text: str) -> None:
    try:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except (AttributeError, OSError, ValueError):   # windowed exe: no console
        pass


if __name__ == "__main__":
    sys.exit(main())
