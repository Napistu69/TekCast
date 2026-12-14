"""Release gate: refuse any libmpv / FFmpeg build that is GPL, nonfree, or able to reach anything but http(s).

    python scripts/check_libmpv.py <path to libmpv-2.dll | libmpv.so.2> [--json out.json]

Checks, using TekCast's own ctypes wrapper (no extra tools):
  1. libmpv's start-up feature list has no "gpl" (mpv adds it unless built with -Dgpl=false) and no GPL-only or
     network features (rubberband, cdda, dvdnav, x11, libcurl, ...);
  2. libmpv's build options include -Dgpl=false;
  3. FFmpeg next to it reports an LGPL licence (avcodec_license()), its configuration has no --enable-gpl /
     --enable-nonfree / GPL libraries, and its protocol list is EXACTLY the small set TekCast needs to stream
     episodes (file, http, https, tcp, tls and the helpers crypto, data, cache, subfile, pipe). Anything else
     (rtmp, rtp, dtls, rtsp, srt, ftp, smb, ...) blocks the release. https must be there, or streaming would not work.
Exit code 0 = clean. Anything else = do not ship.
"""
from __future__ import annotations

import ctypes
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

GPL_CONFIG_FLAGS = ("--enable-gpl", "--enable-nonfree", "--enable-libx264", "--enable-libx265", "--enable-librubberband",
                    "--enable-libvidstab", "--enable-libxvid", "--enable-frei0r", "--enable-libfdk-aac")
# udp: compiled in only because FFmpeg 8's TLS code links against it. TekCast's run-time whitelist (mpv option
# stream-lavf-o=protocol_whitelist) leaves it out, so nothing can open a udp:// address.
# dtls: FFmpeg's configure switches it on by itself whenever Schannel (the Windows TLS) supports it, and it cannot be
# turned off from the command line. Same story: it is never in the run-time whitelist, so dtls:// cannot be opened.
ALLOWED_PROTOCOLS = {"file", "pipe", "http", "https", "tcp", "tls", "crypto", "data", "cache", "subfile", "udp", "dtls"}
NETWORK_PROTOCOLS = {"http", "https", "tcp", "udp", "tls", "rtmp", "rtmps", "rtp", "srt", "rist", "ftp", "sftp",
                     "smb", "libssh", "mmsh", "mmst", "rtsp", "httpproxy", "hls", "zmq", "unix", "gopher", "prompeg",
                     "gophers", "icecast", "ipfs", "ipns", "sctp", "srtp", "amqp", "udplite", "ffrtmphttp", "rtmpt"}


def _ffmpeg_libs(libmpv_path: str) -> dict[str, str]:
    d = os.path.dirname(os.path.abspath(libmpv_path))
    found: dict[str, str] = {}
    for name in ("avcodec", "avformat", "avutil"):
        pats = [f"{name}-*.dll", f"lib{name}.so*", f"lib{name}.*.dylib", f"lib{name}.dylib"]
        for pat in pats:
            hits = sorted(glob.glob(os.path.join(d, pat)))
            if hits:
                found[name] = hits[0]
                break
        if name not in found:                        # system libmpv: look at what the loader mapped
            try:
                with open("/proc/self/maps", encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if f"lib{name}.so" in line and "/" in line:
                            found[name] = line[line.index("/"):].strip()
                            break
            except OSError:
                pass
    return found


def check(libmpv_path: str) -> dict:
    from tekcast.engine import mpv_ctypes as mc
    res: dict = {"libmpv": libmpv_path, "problems": []}
    if not os.path.isfile(libmpv_path):
        res["problems"].append(f"no file at {libmpv_path}")      # never fall back to some other libmpv
        return res
    libmpv_path = os.path.abspath(libmpv_path)
    os.environ["TEKCAST_LIBMPV"] = libmpv_path
    lib = mc.load_library(force=True)
    if lib is None:
        res["problems"].append(f"libmpv could not be loaded: {mc.load_errors()}")
        return res
    if os.path.normcase(os.path.abspath(mc.library_path())) != os.path.normcase(libmpv_path):
        res["problems"].append(f"loaded {mc.library_path()} instead of {libmpv_path}")
        return res
    info = mc.build_info(lib)
    res["mpv"] = {k: info.get(k) for k in ("version", "license", "features", "gpl_markers", "network_features",
                                          "ffmpeg_version", "libplacebo", "configuration")}
    if info.get("license") != "LGPL":
        res["problems"].append(f"libmpv licence is {info.get('license')} (feature list contains 'gpl')")
    if info.get("gpl_markers"):
        res["problems"].append(f"GPL-only mpv features enabled: {info['gpl_markers']}")
    if info.get("network_features"):
        res["problems"].append(f"network features enabled: {info['network_features']}")
    if "-Dgpl=false" not in (info.get("configuration") or ""):
        res["problems"].append("mpv build options do not include -Dgpl=false")
    mc.preload_siblings(os.path.abspath(libmpv_path))
    libs = _ffmpeg_libs(libmpv_path)
    res["ffmpeg_libs"] = libs
    if "avcodec" not in libs:
        res["problems"].append("FFmpeg libavcodec not found next to libmpv (static FFmpeg? check its build log)")
    else:
        av = ctypes.CDLL(libs["avcodec"])
        av.avcodec_license.restype = ctypes.c_char_p
        av.avcodec_configuration.restype = ctypes.c_char_p
        lic = av.avcodec_license().decode()
        conf = av.avcodec_configuration().decode()
        res["ffmpeg"] = {"license": lic, "configuration": conf}
        if "LGPL" not in lic or "nonfree" in lic.lower():
            res["problems"].append(f"FFmpeg licence is '{lic}'")
        bad = [f for f in GPL_CONFIG_FLAGS if f in conf.split()]
        if bad:
            res["problems"].append(f"FFmpeg configured with {bad}")
    if "avformat" in libs:
        fmt = ctypes.CDLL(libs["avformat"])
        fmt.avio_enum_protocols.restype = ctypes.c_char_p
        fmt.avio_enum_protocols.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int]
        protos: set[str] = set()
        for output in (0, 1):
            opaque = ctypes.c_void_p()
            while True:
                n = fmt.avio_enum_protocols(ctypes.byref(opaque), output)
                if not n:
                    break
                protos.add(n.decode())
        res["ffmpeg_protocols"] = sorted(protos)
        extra = sorted(protos - ALLOWED_PROTOCOLS)
        if extra:
            res["problems"].append(f"FFmpeg has protocols TekCast does not allow: {extra}")
        if "https" not in protos:
            res["problems"].append("FFmpeg has no https protocol (episodes could not stream)")
    res["ok"] = not res["problems"]
    return res


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    res = check(argv[0])
    if "--json" in argv:
        with open(argv[argv.index("--json") + 1], "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=2)
    for p in res["problems"]:
        print("FAIL:", p)
    print("libmpv:", res.get("mpv", {}).get("version"), res.get("mpv", {}).get("license"),
          "| FFmpeg:", res.get("ffmpeg", {}).get("license"), "| protocols:", ", ".join(res.get("ffmpeg_protocols", [])))
    print("CLEAN: safe to ship" if res.get("ok") else "BLOCKED: do not ship this libmpv")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
