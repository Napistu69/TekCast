"""One window per user: a second launch hands its files to the running TekCast and exits."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

from conftest import DATA, FIX, ROOT

pytest.importorskip("PySide6.QtWidgets")


def start_gui(*args, env_extra=None):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(ROOT / "src"))
    env.update(env_extra or {})
    return subprocess.Popen([sys.executable, "-m", "tekcast", *args], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_listening(name, secs=20) -> bool:
    from PySide6.QtNetwork import QLocalSocket
    end = time.monotonic() + secs
    while time.monotonic() < end:
        s = QLocalSocket()
        s.connectToServer(name)
        if s.waitForConnected(200):
            s.abort()
            return True
        time.sleep(0.1)
    return False


def stop(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()


@pytest.fixture
def name(qapp):
    from tekcast.gui.single_instance import server_name
    return server_name()


def test_second_launch_hands_files_over_and_exits(qapp, name, tmp_path):
    marker = tmp_path / "handed.txt"
    first = start_gui(env_extra={"TEKCAST_TEST_MARKER": str(marker)})
    try:
        assert wait_listening(name), "first instance did not start listening"
        second = start_gui(str(DATA / "sample.mp3"), str(FIX / "other_app.opml"))
        assert second.wait(30) == 0, "second launch should hand over and exit 0"
        assert first.poll() is None
        end = time.monotonic() + 5
        while time.monotonic() < end and not marker.exists():
            time.sleep(0.1)
    finally:
        stop(first)
    handed = [json.loads(l) for l in marker.read_text(encoding="utf-8").splitlines()]
    assert [[os.path.basename(p) for p in h] for h in handed] == [["sample.mp3", "other_app.opml"]]


def test_toggle_off_opens_its_own_window(qapp, name):
    with open(os.path.join(os.environ["TEKCAST_DATA_DIR"], "settings.json"), "w", encoding="utf-8") as fh:
        json.dump({"single_instance": False}, fh)
    first = start_gui()
    second = None
    try:
        assert wait_listening(name)
        second = start_gui(str(DATA / "sample.mp3"))
        time.sleep(5)
        assert second.poll() is None, "with the toggle off the second launch keeps its own window"
    finally:
        stop(first)
        if second:
            stop(second)
