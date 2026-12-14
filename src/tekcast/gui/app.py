"""Start TekCast: the Qt application, the glass look (appearance.json) and the main window.

    TekCast.exe [audio-file | subscriptions.opml]
    TekCast.exe --smoke-screenshot out.png [--theme jungle] [--size 1600x900] [--scale 1.5] [--page listen]
                [--demo FIXTURES_DIR] [--settings SECTION]
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

from .. import APP_NAME, APP_USER_MODEL_ID, APP_VERSION


def set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:  # noqa: BLE001  (cosmetic only)
        pass


def _opt(argv: list[str], name: str, default: str | None = None) -> str | None:
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            return argv[i + 1]
    return default


def make_app():
    # Crisp 4K: Qt 6 is per-monitor DPI aware; keep fractional scale factors (150 %) exact instead of rounding.
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication([sys.argv[0] if sys.argv else APP_NAME])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("TekTribe")
    app.setStyle("Fusion")
    from .window import asset_path
    if os.path.isfile(asset_path("tekcast.png")):
        app.setWindowIcon(QIcon(asset_path("tekcast.png")))
    if sys.platform.startswith("linux"):
        import locale
        try:
            locale.setlocale(locale.LC_NUMERIC, "C")      # libmpv needs C number formatting
        except locale.Error:
            pass
    return app


def pump(app, secs: float = 0.2, until=None):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.01)
    return until() if until is not None else True


def smoke_screenshot(argv: list[str]) -> int:
    out = _opt(argv, "--smoke-screenshot")
    theme = _opt(argv, "--theme", "ember")
    size = _opt(argv, "--size", "1600x900")
    scale = _opt(argv, "--scale")
    if scale:
        os.environ["QT_SCALE_FACTOR"] = scale          # e.g. 1.5 = Windows 150 % scaling
    w, h = (int(x) for x in size.lower().split("x"))
    os.environ.setdefault("TEKCAST_DATA_DIR", tempfile.mkdtemp(prefix="tekcast-smoke-"))
    app = make_app()
    from .theme import Appearance, ThemeManager, set_manager
    from .theme.manager import manager
    from .theme.wheel import install_wheel_router
    set_manager(ThemeManager(Appearance(theme=theme), None))
    manager().apply(app)
    install_wheel_router()
    from ..core.settings import Settings
    from .window import CastWindow
    win = CastWindow(Settings.load(), silent=True, interactive=False)
    win.resize(w, h)
    win.show()
    pump(app, 0.3)
    demo = _opt(argv, "--demo")
    if demo:
        from .demo import populate
        populate(win, demo, app)
    tab = _opt(argv, "--tab")
    if tab:
        win.update_setting(drawer_tab=tab)
        win.refresh_pages("listen")
    page = _opt(argv, "--page", "listen")
    win.navigate(page)
    if "--settings" in argv:
        win.open_settings(_opt(argv, "--settings", "appearance") or "appearance")
    pump(app, 0.8)
    img = win.grab()
    ok = img.save(out)
    print(f"{'wrote' if ok else 'FAILED to write'} {out} ({img.width()}x{img.height()} px, "
          f"dpr {img.devicePixelRatio():.2f}) engine={win.engine_label()}")
    win.close()
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--smoke-screenshot" in argv:
        return smoke_screenshot(argv)
    set_windows_app_id()
    app = make_app()
    from ..core.paths import data_dir
    from ..core.settings import Settings
    from .theme.manager import install
    from .theme.wheel import install_wheel_router
    install(data_dir())
    install_wheel_router()
    settings = Settings.load()
    targets = [os.path.abspath(a) for a in argv if not a.startswith("--") and os.path.exists(a)]
    from .single_instance import InstanceServer, send_to_running, server_name
    name = server_name()
    if settings.single_instance and send_to_running(name, targets):
        return 0                                   # handed over to the running window
    server = InstanceServer(name)
    if not server.listen() and settings.single_instance and send_to_running(name, targets):
        return 0                                   # another launch won the race and is listening now
    from .window import CastWindow
    win = CastWindow(settings)
    server.received.connect(win.open_from_other_instance)
    win.instance_server = server
    app.aboutToQuit.connect(server.close)
    win.showMaximized() if settings.window_zoomed else win.show()
    from PySide6.QtCore import QTimer
    if targets:
        QTimer.singleShot(50, lambda: win.handle_paths(targets))
    if settings.refresh_on_start:
        QTimer.singleShot(800, win.refresh_all)
    if settings.check_updates_on_startup:
        QTimer.singleShot(1500, win.check_updates)
    return app.exec()
