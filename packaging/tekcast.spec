# PyInstaller spec for TekCast (one-folder build, windowed).
#   pyinstaller packaging/tekcast.spec --noconfirm
# Put the verified LGPL libmpv-2.dll and its DLLs in vendor/libmpv/bin first (CI does this; see release.yml).
import glob
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VENDOR = os.environ.get("TEKCAST_VENDOR", os.path.join(ROOT, "vendor", "libmpv", "bin"))

binaries = [(p, ".") for p in sorted(glob.glob(os.path.join(VENDOR, "*.dll")))]
datas = [
    (os.path.join(ROOT, "assets"), "assets"),
    (os.path.join(ROOT, "LICENSE"), "."),
    (os.path.join(ROOT, "NOTICE"), "."),
    (os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), "."),
    (os.path.join(ROOT, "README.md"), "."),
    (os.path.join(ROOT, "CHANGELOG.md"), "."),
]
# Licence texts come only from the repository folder licenses/ (one text per component that ships).
# Never from vendor/ or the MSYS2 build environment, which carry unrelated GPL texts.
lic = os.path.join(ROOT, "licenses")
datas += [(os.path.join(lic, f), "licenses") for f in sorted(os.listdir(lic)) if f.endswith(".txt")]

# Qt parts TekCast never uses. QtNetwork stays: TekCast uses only its QLocalServer/QLocalSocket (a private pipe
# between two TekCast windows on the same PC). Web requests go through Python's own urllib, so nothing stdlib is cut.
excludes = ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
            "PySide6.QtWebSockets", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql",
            "PySide6.QtPdf", "PySide6.QtHttpServer", "PySide6.QtRemoteObjects", "urllib3", "requests"]

a = Analysis([os.path.join(ROOT, "app.py")], pathex=[os.path.join(ROOT, "src")], binaries=binaries, datas=datas,
             hiddenimports=["PySide6.QtMultimedia", "PySide6.QtSvg", "PySide6.QtNetwork", "feedparser", "sgmllib"],
             excludes=excludes, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TekCast", console=False,
          icon=os.path.join(ROOT, "assets", "tekcast.ico"), version=None, upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="tekcast-cli", console=True,
          icon=os.path.join(ROOT, "assets", "tekcast.ico"), upx=False)
coll = COLLECT(exe, cli, a.binaries, a.datas, name="TekCast", upx=False)
