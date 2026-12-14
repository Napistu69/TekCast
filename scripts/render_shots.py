"""Render the README / release screenshots into docs/screenshots (offscreen, demo library from tests/fixtures).

    TEKCAST_LIBMPV=/path/to/lgpl/libmpv.so.2 python scripts/render_shots.py

Normal size is 1600x900. "-4k" shots are a 2560x1440 window at 150 % scaling = 3840x2160 pixels, like a 4K monitor
on Windows at 150 %."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "screenshots")
FIX = os.path.join(ROOT, "tests", "fixtures")

SHOTS = [  # name, theme, page, drawer tab, settings section, 4k
    ("ember-listen", "ember", "listen", "chapters", None, False),
    ("ember-transcript", "ember", "listen", "transcript", None, False),
    ("ember-people", "ember", "listen", "details", None, False),
    ("ember-podcasts", "ember", "library", None, None, False),
    ("ember-queue", "ember", "queue", None, None, False),
    ("ember-find", "ember", "find", None, None, False),
    ("ember-settings", "ember", "listen", None, "appearance", False),
    ("ember-about", "ember", "about", None, None, False),
    ("jungle-listen", "jungle", "listen", "chapters", None, False),
    ("jungle-transcript", "jungle", "listen", "transcript", None, False),
    ("jungle-podcasts", "jungle", "library", None, None, False),
    ("jungle-settings", "jungle", "listen", None, "appearance", False),
    ("ember-listen-4k", "ember", "listen", "chapters", None, True),
    ("ember-transcript-4k", "ember", "listen", "transcript", None, True),
    ("ember-podcasts-4k", "ember", "library", None, None, True),
    ("jungle-listen-4k", "jungle", "listen", "chapters", None, True),
    ("jungle-transcript-4k", "jungle", "listen", "transcript", None, True),
]


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=os.path.join(ROOT, "src"))
    failed = 0
    for name, theme, page, tab, settings, big in SHOTS:
        env["TEKCAST_DATA_DIR"] = tempfile.mkdtemp(prefix="tekcast-shot-")
        args = [sys.executable, "-m", "tekcast", "--smoke-screenshot", os.path.join(OUT, name + ".png"),
                "--theme", theme, "--demo", FIX, "--page", page]
        args += ["--size", "2560x1440", "--scale", "1.5"] if big else ["--size", "1600x900"]
        if tab:
            args += ["--tab", tab]
        if settings:
            args += ["--settings", settings]
        p = subprocess.run(args, env=env, capture_output=True, text=True, timeout=180)
        print(name, (p.stdout.strip().splitlines() or ["?"])[-1])
        failed += p.returncode != 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
