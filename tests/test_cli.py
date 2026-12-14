"""Command line: --version and --diagnose need no display; the screenshot mode renders 4K at 150 %."""
import json
import os
import subprocess
import sys

from conftest import FIX, ROOT
from tekcast import APP_VERSION


def run(*args, env_extra=None, display=False):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    if not display:
        for k in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
            env.pop(k, None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "tekcast", *args], capture_output=True, text=True, env=env,
                          timeout=180)


def test_version():
    p = run("--version")
    assert p.returncode == 0 and p.stdout.strip() == f"TekCast {APP_VERSION}"


def test_diagnose(tmp_path):
    out = tmp_path / "d.json"
    p = run("--diagnose", str(out))
    assert p.returncode == 0, p.stderr
    r = json.loads(out.read_text(encoding="utf-8"))
    assert r["app"] == "TekCast" and r["version"] == APP_VERSION
    assert r["privacy"]["telemetry"] is False and r["privacy"]["update_check_at_start"] is False
    assert r["paths"]["data_dir"] == os.environ["TEKCAST_DATA_DIR"] and r["paths"]["library"].endswith("library.db")


def test_4k_screenshot_at_150_percent(tmp_path):
    from PySide6.QtGui import QImage
    out = tmp_path / "4k.png"
    p = run("--smoke-screenshot", str(out), "--size", "2560x1440", "--scale", "1.5", "--theme", "jungle",
            "--demo", str(FIX), env_extra={"QT_QPA_PLATFORM": "offscreen"}, display=True)
    assert p.returncode == 0, p.stdout + p.stderr
    img = QImage(str(out))
    assert (img.width(), img.height()) == (3840, 2160)
    assert "dpr 1.50" in p.stdout
