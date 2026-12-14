"""A thin, MIT-licensed ctypes binding of the libmpv C client API (client.h). Written from the public header
documentation; no code from python-mpv (GPL/LGPL) or mpv itself is used.

libmpv is loaded at run time as a separate shared library, so users can swap it for another LGPL build:
    Windows  libmpv-2.dll (or mpv-2.dll)   Linux  libmpv.so.2   macOS  libmpv.2.dylib / libmpv.dylib
Search order: TEKCAST_LIBMPV (full path) -> next to TekCast.exe -> ./lib -> PyInstaller _internal -> system.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import (POINTER, Structure, Union, byref, c_char_p, c_double, c_int, c_int64, c_size_t, c_uint64,
                    c_ulong, c_void_p)
from pathlib import Path

# mpv_format
FMT_NONE, FMT_STRING, FMT_OSD_STRING, FMT_FLAG, FMT_INT64, FMT_DOUBLE, FMT_NODE, FMT_NODE_ARRAY, FMT_NODE_MAP, \
    FMT_BYTE_ARRAY = range(10)
# mpv_event_id (the ones TekCast uses)
EV_NONE, EV_SHUTDOWN, EV_LOG_MESSAGE = 0, 1, 2
EV_COMMAND_REPLY, EV_START_FILE, EV_END_FILE, EV_FILE_LOADED = 5, 6, 7, 8
EV_VIDEO_RECONFIG, EV_AUDIO_RECONFIG, EV_SEEK, EV_PLAYBACK_RESTART, EV_PROPERTY_CHANGE = 17, 18, 20, 21, 22
# mpv_error codes TekCast checks
ERR_OPTION_NOT_FOUND = -5
# mpv_end_file_reason
END_EOF, END_STOP, END_QUIT, END_ERROR, END_REDIRECT = 0, 2, 3, 4, 5

LIB_NAMES = {"win32": ["libmpv-2.dll", "mpv-2.dll", "mpv-1.dll"],
             "darwin": ["libmpv.2.dylib", "libmpv.dylib"]}.get(sys.platform, ["libmpv.so.2", "libmpv.so"])


class MpvError(RuntimeError):
    def __init__(self, code: int, what: str, lib=None):
        msg = what
        if lib is not None:
            try:
                msg = f"{what}: {lib.mpv_error_string(code).decode()}"
            except Exception:  # noqa: BLE001
                pass
        super().__init__(msg)
        self.code = code


class MpvByteArray(Structure):
    _fields_ = [("data", c_void_p), ("size", c_size_t)]


class MpvNode(Structure):
    pass


class MpvNodeList(Structure):
    _fields_ = [("num", c_int), ("values", POINTER(MpvNode)), ("keys", POINTER(c_char_p))]


class _NodeUnion(Union):
    _fields_ = [("string", c_char_p), ("flag", c_int), ("int64", c_int64), ("double_", c_double),
                ("list", POINTER(MpvNodeList)), ("ba", POINTER(MpvByteArray))]


MpvNode._fields_ = [("u", _NodeUnion), ("format", c_int)]


class MpvEvent(Structure):
    _fields_ = [("event_id", c_int), ("error", c_int), ("reply_userdata", c_uint64), ("data", c_void_p)]


class MpvEventProperty(Structure):
    _fields_ = [("name", c_char_p), ("format", c_int), ("data", c_void_p)]


class MpvEventLogMessage(Structure):
    _fields_ = [("prefix", c_char_p), ("level", c_char_p), ("text", c_char_p), ("log_level", c_int)]


class MpvEventEndFile(Structure):
    _fields_ = [("reason", c_int), ("error", c_int), ("playlist_entry_id", c_int64),
                ("playlist_insert_id", c_int64), ("playlist_insert_num_entries", c_int)]


def candidate_paths(extra_dirs: list[str | os.PathLike] | None = None) -> list[str]:
    """Places to look for libmpv, best first. Bare names at the end mean 'ask the system loader'."""
    out: list[str] = []
    env = os.environ.get("TEKCAST_LIBMPV")
    if env:
        out.append(env)
    dirs: list[Path] = [Path(d) for d in (extra_dirs or [])]
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve().parent
        dirs += [exe, exe / "lib", exe / "_internal", exe / "_internal" / "lib"]
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs += [Path(meipass), Path(meipass) / "lib"]
    else:
        root = Path(__file__).resolve().parents[3]
        dirs += [root / "lib", root / "vendor" / "libmpv"]
    for d in dirs:
        for n in LIB_NAMES:
            out.append(str(d / n))
    out += LIB_NAMES
    seen: set[str] = set()
    return [p for p in out if not (p in seen or seen.add(p))]


def _bind(lib) -> None:
    lib.mpv_client_api_version.restype = c_ulong
    lib.mpv_create.restype = c_void_p
    lib.mpv_initialize.argtypes = [c_void_p]
    lib.mpv_terminate_destroy.argtypes = [c_void_p]
    lib.mpv_terminate_destroy.restype = None
    lib.mpv_error_string.restype = c_char_p
    lib.mpv_error_string.argtypes = [c_int]
    lib.mpv_free.argtypes = [c_void_p]
    lib.mpv_free.restype = None
    lib.mpv_set_option_string.argtypes = [c_void_p, c_char_p, c_char_p]
    lib.mpv_set_property_string.argtypes = [c_void_p, c_char_p, c_char_p]
    lib.mpv_set_property.argtypes = [c_void_p, c_char_p, c_int, c_void_p]
    lib.mpv_get_property.argtypes = [c_void_p, c_char_p, c_int, c_void_p]
    lib.mpv_get_property_string.argtypes = [c_void_p, c_char_p]
    lib.mpv_get_property_string.restype = c_void_p
    lib.mpv_command.argtypes = [c_void_p, POINTER(c_char_p)]
    lib.mpv_command_node.argtypes = [c_void_p, POINTER(MpvNode), POINTER(MpvNode)]
    lib.mpv_free_node_contents.argtypes = [POINTER(MpvNode)]
    lib.mpv_free_node_contents.restype = None
    lib.mpv_observe_property.argtypes = [c_void_p, c_uint64, c_char_p, c_int]
    lib.mpv_request_log_messages.argtypes = [c_void_p, c_char_p]
    lib.mpv_wait_event.argtypes = [c_void_p, c_double]
    lib.mpv_wait_event.restype = POINTER(MpvEvent)
    lib.mpv_wakeup.argtypes = [c_void_p]
    lib.mpv_wakeup.restype = None


_LIB = None
_LIB_PATH = ""
_LOAD_ERRORS: list[str] = []


FFMPEG_ORDER = ("avutil", "swresample", "swscale", "avcodec", "avformat", "postproc", "avfilter", "placebo")


def preload_siblings(lib_path: str) -> None:
    """Linux/macOS: load the FFmpeg and libplacebo libraries that sit next to a libmpv first (lowest level first),
    so a self-built libmpv in its own folder works without LD_LIBRARY_PATH. Windows finds them by itself."""
    if sys.platform == "win32" or not os.path.isabs(lib_path):
        return
    import glob
    folder = os.path.dirname(lib_path)
    for name in FFMPEG_ORDER:
        hits = sorted(glob.glob(os.path.join(folder, f"lib{name}.so.*")) + glob.glob(os.path.join(folder, f"lib{name}.*.dylib")),
                      key=len)
        if hits:
            try:
                ctypes.CDLL(hits[0], mode=ctypes.RTLD_GLOBAL)
            except OSError:
                pass


def load_library(extra_dirs=None, force: bool = False):
    """Load libmpv once; returns the ctypes library or None (and remembers why in load_errors())."""
    global _LIB, _LIB_PATH
    if _LIB is not None and not force:
        return _LIB
    _LOAD_ERRORS.clear()
    for cand in candidate_paths(extra_dirs):
        if os.sep in cand or "/" in cand:
            if not os.path.isfile(cand):
                continue
        try:
            if sys.platform == "win32" and os.path.isabs(cand):
                os.add_dll_directory(os.path.dirname(cand))   # its FFmpeg DLLs sit beside it
            preload_siblings(cand)
            lib = ctypes.CDLL(cand)
            lib.mpv_create  # noqa: B018  (must be a real libmpv)
        except (OSError, AttributeError) as exc:
            _LOAD_ERRORS.append(f"{cand}: {exc}")
            continue
        _bind(lib)
        _LIB, _LIB_PATH = lib, cand
        return lib
    return None


def library_path() -> str:
    if _LIB is None:
        return ""
    if os.path.isabs(_LIB_PATH):
        return _LIB_PATH
    return _resolve_loaded(_LIB_PATH) or _LIB_PATH


def _resolve_loaded(name: str) -> str:
    """Full path of a library the system loader found (Linux: /proc/self/maps)."""
    try:
        with open("/proc/self/maps", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if "libmpv" in line and "/" in line:
                    return line[line.index("/"):].strip()
    except OSError:
        pass
    return ""


def load_errors() -> list[str]:
    return list(_LOAD_ERRORS)


def api_version(lib) -> tuple[int, int]:
    v = lib.mpv_client_api_version()
    return v >> 16, v & 0xFFFF


# ---- node helpers ---------------------------------------------------------------------------------------------
def node_to_py(node: MpvNode):
    f = node.format
    if f == FMT_STRING or f == FMT_OSD_STRING:
        return node.u.string.decode("utf-8", "replace") if node.u.string else ""
    if f == FMT_FLAG:
        return bool(node.u.flag)
    if f == FMT_INT64:
        return int(node.u.int64)
    if f == FMT_DOUBLE:
        return float(node.u.double_)
    if f == FMT_NODE_ARRAY:
        lst = node.u.list.contents
        return [node_to_py(lst.values[i]) for i in range(lst.num)]
    if f == FMT_NODE_MAP:
        lst = node.u.list.contents
        return {lst.keys[i].decode("utf-8", "replace"): node_to_py(lst.values[i]) for i in range(lst.num)}
    if f == FMT_BYTE_ARRAY:
        ba = node.u.ba.contents
        return ctypes.string_at(ba.data, ba.size)
    return None


class _StrArrayNode:
    """Builds an MPV_FORMAT_NODE_ARRAY of strings for mpv_command_node (keeps the buffers alive)."""

    def __init__(self, args: list[str]):
        self.raw = [str(a).encode("utf-8") for a in args]
        self.values = (MpvNode * len(args))()
        for i, b in enumerate(self.raw):
            self.values[i].format = FMT_STRING
            self.values[i].u.string = b
        self.lst = MpvNodeList(len(args), ctypes.cast(self.values, POINTER(MpvNode)), None)
        self.node = MpvNode()
        self.node.format = FMT_NODE_ARRAY
        self.node.u.list = ctypes.pointer(self.lst)


class Mpv:
    """One libmpv player instance. Not thread-safe by design: call it from one thread (the Qt GUI thread)."""

    def __init__(self, lib=None, options: dict[str, str] | None = None, log_level: str = "",
                 initialize: bool = True):
        self.lib = lib or load_library()
        if self.lib is None:
            raise MpvError(-1, "libmpv not found")
        if sys.platform != "win32":
            import locale
            try:
                locale.setlocale(locale.LC_NUMERIC, "C")    # libmpv refuses to start with a non-C number locale
            except locale.Error:
                pass
        self.handle = c_void_p(self.lib.mpv_create())
        if not self.handle:
            raise MpvError(-1, "mpv_create failed")
        self._observed: dict[int, str] = {}
        self.skipped_options: list[str] = []
        for k, v in (options or {}).items():
            try:
                self.set_option(k, v)
            except MpvError as exc:
                if exc.code != ERR_OPTION_NOT_FOUND:
                    raise
                self.skipped_options.append(k)     # e.g. "ytdl" does not exist in a build without Lua: fine
        if log_level:
            self.lib.mpv_request_log_messages(self.handle, log_level.encode())
        if initialize:
            self.initialize()

    # basic calls
    def _check(self, code: int, what: str) -> int:
        if code < 0:
            raise MpvError(code, what, self.lib)
        return code

    def set_option(self, name: str, value) -> None:
        self._check(self.lib.mpv_set_option_string(self.handle, name.encode(), _s(value).encode()), f"option {name}")

    def initialize(self) -> None:
        self._check(self.lib.mpv_initialize(self.handle), "mpv_initialize")

    def command(self, *args) -> None:
        raw = [str(a).encode("utf-8") for a in args]
        arr = (c_char_p * (len(raw) + 1))(*raw, None)
        self._check(self.lib.mpv_command(self.handle, arr), f"command {args[0] if args else ''}")

    def command_node(self, *args):
        a = _StrArrayNode([str(x) for x in args])
        res = MpvNode()
        self._check(self.lib.mpv_command_node(self.handle, byref(a.node), byref(res)), f"command {args[0]}")
        try:
            return node_to_py(res)
        finally:
            self.lib.mpv_free_node_contents(byref(res))

    def set(self, name: str, value) -> None:
        if isinstance(value, bool):
            v = c_int(1 if value else 0)
            code = self.lib.mpv_set_property(self.handle, name.encode(), FMT_FLAG, byref(v))
        elif isinstance(value, float):
            v = c_double(value)
            code = self.lib.mpv_set_property(self.handle, name.encode(), FMT_DOUBLE, byref(v))
        elif isinstance(value, int):
            v = c_int64(value)
            code = self.lib.mpv_set_property(self.handle, name.encode(), FMT_INT64, byref(v))
        else:
            code = self.lib.mpv_set_property_string(self.handle, name.encode(), _s(value).encode())
        self._check(code, f"set {name}")

    def get_string(self, name: str) -> str | None:
        p = self.lib.mpv_get_property_string(self.handle, name.encode())
        if not p:
            return None
        try:
            return ctypes.string_at(p).decode("utf-8", "replace")
        finally:
            self.lib.mpv_free(p)

    def get_double(self, name: str) -> float | None:
        v = c_double()
        return v.value if self.lib.mpv_get_property(self.handle, name.encode(), FMT_DOUBLE, byref(v)) >= 0 else None

    def get_flag(self, name: str) -> bool | None:
        v = c_int()
        return bool(v.value) if self.lib.mpv_get_property(self.handle, name.encode(), FMT_FLAG, byref(v)) >= 0 else None

    def get_node(self, name: str):
        n = MpvNode()
        if self.lib.mpv_get_property(self.handle, name.encode(), FMT_NODE, byref(n)) < 0:
            return None
        try:
            return node_to_py(n)
        finally:
            self.lib.mpv_free_node_contents(byref(n))

    def observe(self, name: str, fmt: int = FMT_NODE) -> int:
        uid = len(self._observed) + 1
        self._check(self.lib.mpv_observe_property(self.handle, uid, name.encode(), fmt), f"observe {name}")
        self._observed[uid] = name
        return uid

    def events(self, timeout: float = 0.0, limit: int = 200):
        """Yield (event_id, payload) until the queue is empty. Payload: dict for property/log/end-file events."""
        for _ in range(limit):
            ev = self.lib.mpv_wait_event(self.handle, timeout).contents
            timeout = 0.0
            eid = ev.event_id
            if eid == EV_NONE:
                return
            payload = None
            if eid == EV_PROPERTY_CHANGE and ev.data:
                p = ctypes.cast(ev.data, POINTER(MpvEventProperty)).contents
                payload = {"name": p.name.decode(), "value": _prop_value(p)}
            elif eid == EV_LOG_MESSAGE and ev.data:
                m = ctypes.cast(ev.data, POINTER(MpvEventLogMessage)).contents
                payload = {"prefix": (m.prefix or b"").decode("utf-8", "replace"),
                           "level": (m.level or b"").decode(), "text": (m.text or b"").decode("utf-8", "replace")}
            elif eid == EV_END_FILE and ev.data:
                e = ctypes.cast(ev.data, POINTER(MpvEventEndFile)).contents
                payload = {"reason": e.reason, "error": e.error}
            yield eid, payload
            if eid == EV_SHUTDOWN:
                return

    def wakeup(self) -> None:
        self.lib.mpv_wakeup(self.handle)

    def close(self) -> None:
        if self.handle:
            self.lib.mpv_terminate_destroy(self.handle)
            self.handle = c_void_p()

    def __del__(self):  # pragma: no cover  (best effort)
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass


def _s(value) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _prop_value(p: MpvEventProperty):
    if not p.data or p.format == FMT_NONE:
        return None
    if p.format == FMT_DOUBLE:
        return ctypes.cast(p.data, POINTER(c_double)).contents.value
    if p.format == FMT_FLAG:
        return bool(ctypes.cast(p.data, POINTER(c_int)).contents.value)
    if p.format == FMT_INT64:
        return ctypes.cast(p.data, POINTER(c_int64)).contents.value
    if p.format == FMT_STRING:
        s = ctypes.cast(p.data, POINTER(c_char_p)).contents.value
        return s.decode("utf-8", "replace") if s else ""
    if p.format == FMT_NODE:
        return node_to_py(ctypes.cast(p.data, POINTER(MpvNode)).contents)
    return None


# ---- licence / build inspection --------------------------------------------------------------------------------
NETWORK_FEATURES = ("libcurl", "libsmbclient")
GPL_FEATURES = ("gpl", "rubberband", "rubberband-3", "cdda", "dvdnav", "dvbin", "caca", "x11", "xv", "vdpau",
                "jack", "oss-audio", "direct3d")


def build_info(lib=None) -> dict:
    """Create a throwaway headless instance, capture mpv's start-up log and read its version properties.
    Licence = 'GPL' when the feature list contains 'gpl' (mpv's own switch), else 'LGPL'."""
    lib = lib or load_library()
    if lib is None:
        return {"available": False, "errors": load_errors()}
    info: dict = {"available": True, "path": library_path(), "api": "%d.%d" % api_version(lib)}
    m = Mpv(lib, {"vo": "null", "ao": "null", "config": "no", "ytdl": "no", "load-scripts": "no",
                  "idle": "yes", "terminal": "no"}, log_level="v")
    try:
        feats: list[str] = []
        for eid, payload in m.events(timeout=0.5, limit=400):
            if eid == EV_LOG_MESSAGE and payload:
                t = payload["text"].strip()
                if t.startswith("List of enabled features:"):
                    feats = t.split(":", 1)[1].split()
                elif t.startswith("FFmpeg version:"):
                    info["ffmpeg_build"] = t.split(":", 1)[1].strip()
                elif t.startswith("libplacebo version:"):
                    info["libplacebo"] = t.split(":", 1)[1].strip()
        info["version"] = m.get_string("mpv-version") or ""
        info["ffmpeg_version"] = m.get_string("ffmpeg-version") or ""
        info["configuration"] = m.get_string("mpv-configuration") or ""
        info["features"] = feats
        info["license"] = "GPL" if "gpl" in feats else ("LGPL" if feats else "unknown")
        info["gpl_markers"] = [f for f in feats if f in GPL_FEATURES]
        info["network_features"] = [f for f in feats if f in NETWORK_FEATURES]
        try:
            info["hwdec_interop"] = m.get_string("hwdec-interop") or ""
        except Exception:  # noqa: BLE001
            pass
    finally:
        m.close()
    return info
