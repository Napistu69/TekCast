"""Licence, privacy and naming audit: TekCast stays MIT, uses only permissive or replaceable-LGPL parts, never
phones home, and talks to the web only from the three files that are meant to."""
import os
import re
import subprocess
import sys

import pytest

from conftest import ROOT

SRC = ROOT / "src" / "tekcast"


def py_files():
    return [p for p in SRC.rglob("*.py")]


def text(p):
    return open(p, encoding="utf-8").read()


NET = re.compile(r"^\s*(import|from)\s+(socket|ssl|urllib(?!\.parse\b)|http|requests|httpx|aiohttp|ftplib|smtplib|websocket|"
                 r"PySide6\.QtNetwork|PySide6\.QtWebEngine\w*|PySide6\.QtWebSockets)\b", re.M)


def test_web_access_only_where_expected():
    hits = sorted(p.relative_to(SRC).as_posix() for p in py_files() if NET.search(text(p)))
    assert hits == ["core/downloads.py", "core/net.py", "gui/single_instance.py"], hits
    si = text(SRC / "gui" / "single_instance.py")
    assert re.search(r"^from PySide6\.QtNetwork import QLocalServer, QLocalSocket$", si, re.M)
    for p in py_files():
        t = text(p)
        for banned in ("QNetworkAccessManager", "QWebEngine", "QTcpSocket", "QUdpSocket", "QSslSocket"):
            assert banned not in t, (p, banned)


def test_no_telemetry_or_analytics():
    pat = re.compile(r"telemetry|analytics|sentry|mixpanel|segment\.io|posthog|google-analytics|crashlytics", re.I)
    for p in py_files():
        for line in text(p).splitlines():
            if pat.search(line):
                assert re.search(r"telemetry\W*:?\s*(False|false|none)|no telemetry", line, re.I), (p, line)


def test_dependencies_are_exactly_the_approved_ones():
    deps = text(ROOT / "pyproject.toml")
    block = deps.split("dependencies = [", 1)[1].split("]", 1)[0]
    names = sorted(re.findall(r'"([A-Za-z0-9_.-]+)==', block))
    assert names == ["PySide6-Addons", "PySide6-Essentials", "feedparser", "sgmllib3k"], names
    reqs = text(ROOT / "requirements.txt").lower()
    for bad in ("python-mpv", "mutagen", "pyqt", "httpx", "certifi", "requests", "openai", "anthropic", "google"):
        assert bad not in reqs, bad
    assert "feedparser==6.0.12" in reqs             # 6.0.13+ pulls in a PSF-licensed sgmllib fork


def test_no_python_mpv_mutagen_pyqt_or_closed_ai():
    pat = re.compile(r"^\s*(import|from)\s+(mpv|mutagen|PyQt5|PyQt6|httpx|openai|anthropic|google)\b", re.M)
    for p in py_files():
        assert not pat.search(text(p)), p


def test_no_api_key_is_built_in():
    for p in py_files():
        t = text(p)
        assert not re.search(r"pi_(key|secret)\s*[:=]\s*str\s*=\s*\"[^\"]+\"", t), p
        assert not re.search(r"X-Auth-Key\"\s*:\s*\"[A-Z0-9]{10,}", t), p


def test_named_tekcast_everywhere():
    skip = {".git", ".venv", "__pycache__", "build", "dist"}
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in skip]
        for f in files:
            if f == "test_audit.py":
                continue
            if f.endswith((".py", ".md", ".toml", ".txt", ".iss", ".spec", ".yml", ".svg", ".xml", ".json", ".opml")):
                body = open(os.path.join(d, f), encoding="utf-8", errors="replace").read()
                assert "TekPod" not in body and "tekpod" not in body.lower(), os.path.join(d, f)
                assert "TekVideo" not in body or f in ("THIRD_PARTY_NOTICES.md", "NOTICE", "README.md",
                                                        "CHANGELOG.md") or "mpv_ctypes" in f, os.path.join(d, f)


def test_imports_do_not_start_the_web():
    code = ("import sys, os; os.environ['QT_QPA_PLATFORM']='offscreen';"
            "import tekcast.entry, tekcast.gui.window, tekcast.engine.mpv_backend;"
            "print('ok')")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, PYTHONPATH=str(ROOT / "src")))
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr


def test_license_files_and_notices():
    lic = text(ROOT / "LICENSE")
    assert lic.startswith("MIT License") and "Napištu" in lic
    tp = text(ROOT / "THIRD_PARTY_NOTICES.md")
    for name in ("libmpv", "FFmpeg", "PySide6", "feedparser", "sgmllib3k", "LGPL-3.0", "LGPL-2.1", "BSD"):
        assert name in tp, name
    for f in ("README.md", "CHANGELOG.md", "NOTICE"):
        assert os.path.getsize(ROOT / f) > 100
    import tekcast
    assert "## " + tekcast.APP_VERSION in text(ROOT / "CHANGELOG.md")


def test_libmpv_recipe_is_lgpl_with_a_locked_network():
    body = "".join(l for l in open(ROOT / "scripts" / "build_libmpv.sh", encoding="utf-8")
                   if not l.lstrip().startswith("#"))
    assert "-Dgpl=false" in body and "--disable-protocols" in body and "--enable-protocol=" in body
    for bad in ("--enable-gpl", "--enable-nonfree", "-Drubberband=enabled", "-Dlibcurl=enabled"):
        assert bad not in body, bad
    assert "--disable-demuxer=rtsp,sdp,rtp" in body
    wf = text(ROOT / ".github" / "workflows" / "release.yml")
    assert "check_libmpv.py" in wf and "--enable-gpl" not in wf


def test_installer_is_per_user_with_its_own_id():
    iss = text(ROOT / "packaging" / "tekcast.iss")
    assert "PrivilegesRequired=lowest" in iss and "HKLM" not in iss and "HKCR" not in iss
    assert 'Name: "openwith"' in iss and "Flags: unchecked" in iss and "uninsdelete" in iss
    assert ".opml" in iss and ".mkv" not in iss and ".avi" not in iss
    tv = ROOT.parent / "tekvideo" / "packaging" / "tekvideo.iss"
    if tv.exists():
        aid = re.search(r"AppId=\{\{([0-9A-F-]+)", iss, re.I)
        assert aid and aid.group(1) not in text(tv)


@pytest.mark.mpv
def test_release_gate_passes_on_lgpl_build():
    lib = os.environ.get("TEKCAST_LGPL_LIBMPV")
    if not lib or not os.path.exists(lib):
        pytest.skip("set TEKCAST_LGPL_LIBMPV to the LGPL libmpv build")
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_libmpv.py"), lib],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0 and "CLEAN" in out.stdout, out.stdout + out.stderr


def test_release_gate_refuses_a_missing_dll(tmp_path):
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_libmpv.py"),
                          str(tmp_path / "vendor" / "libmpv-2.dll")], capture_output=True, text=True, timeout=120)
    assert out.returncode != 0 and "no file at" in out.stdout + out.stderr


def test_test_files_are_tracked():
    import shutil
    if shutil.which("git") is None or not (ROOT / ".git").is_dir():
        pytest.skip("not a git checkout")
    for f in ("tests/data/sample.mp3", "tests/fixtures/feed_pc20.xml", "tests/fixtures/keyless_search.json"):
        assert subprocess.run(["git", "check-ignore", "--no-index", "-q", f], cwd=ROOT).returncode == 1, f


def test_packaged_licence_texts_are_only_for_what_ships():
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_licenses", ROOT / "scripts" / "check_licenses.py")
    cl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cl)
    assert cl.check({p.name: p.read_bytes() for p in (ROOT / "licenses").iterdir()}) == []
    sp = text(ROOT / "packaging" / "tekcast.spec")
    assert 'os.path.join(ROOT, "licenses")' in sp and "vendor" not in sp.split("lic = ", 1)[1].split("\n", 1)[0]
    wf = text(ROOT / ".github" / "workflows" / "release.yml")
    assert "share/licenses" not in wf and wf.count("check_licenses.py") == 2


def test_licence_gate_refuses_gpl_texts(tmp_path):
    import importlib.util
    import shutil
    import zipfile
    spec = importlib.util.spec_from_file_location("check_licenses", ROOT / "scripts" / "check_licenses.py")
    cl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cl)
    app = tmp_path / "TekCast" / "_internal" / "licenses"
    shutil.copytree(ROOT / "licenses", app)
    run = lambda t: subprocess.run([sys.executable, str(ROOT / "scripts" / "check_licenses.py"), str(t)],
                                   capture_output=True, text=True, timeout=60)
    assert run(tmp_path / "TekCast").returncode == 0
    gpl = "                    GNU GENERAL PUBLIC LICENSE\n                       Version 3, 29 June 2007\n"
    for name in ("COPYING.GPLv3", "COPYING", "COPYING3", "gpl-3.0.txt"):
        (app / name).write_text(gpl, encoding="utf-8")
        out = run(tmp_path / "TekCast")
        assert out.returncode != 0 and "GPL licence text by name" in out.stdout, name
        (app / name).unlink()
    (app / "notes.txt").write_text(gpl, encoding="utf-8")          # GPL text hidden under another name
    out = run(tmp_path / "TekCast")
    assert out.returncode != 0 and "GPL licence text by content" in out.stdout
    (app / "notes.txt").unlink()
    (app / "LGPL-2.1.txt").unlink()
    assert "missing licence text: LGPL-2.1.txt" in run(tmp_path / "TekCast").stdout
    # and inside a portable zip
    shutil.copy(ROOT / "licenses" / "LGPL-2.1.txt", app / "LGPL-2.1.txt")
    (app / "COPYING.GPLv2").write_text(gpl.replace("Version 3, 29 June 2007", "Version 2, June 1991"), encoding="utf-8")
    z = tmp_path / "portable.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in app.iterdir():
            zf.write(p, "TekCast/_internal/licenses/" + p.name)
    out = run(z)
    assert out.returncode != 0 and "COPYING.GPLv2" in out.stdout
