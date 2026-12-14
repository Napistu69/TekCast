# Third-party notices

TekCast's own code is MIT (see LICENSE). The parts below keep their own licences. The LGPL parts are separate
shared libraries in the program folder, loaded at run time, so you may replace them with your own builds of the
same libraries (LGPL-2.1 section 6 / LGPL-3.0 section 4). No GPL, AGPL, SSPL, MPL or nonfree component is shipped.

| Component | Licence | What it does | Source |
|---|---|---|---|
| libmpv 0.42.0 (built with `-Dgpl=false`) | LGPL-2.1-or-later | Playback: decoding, streaming, file chapters, speed with natural pitch | https://github.com/mpv-player/mpv |
| FFmpeg n8.1.4 (LGPL build, no `--enable-gpl`/`--enable-nonfree`; network protocols limited to http/https over tls) | LGPL-2.1-or-later (Windows, Schannel TLS); LGPL-3.0-or-later on Linux test builds (OpenSSL) | Reading, downloading and decoding audio | https://github.com/FFmpeg/FFmpeg |
| libplacebo v7.387.0 | LGPL-2.1-or-later | Required by libmpv | https://code.videolan.org/videolan/libplacebo |
| libass | ISC | Required by libmpv | https://github.com/libass/libass |
| dav1d | BSD-2-Clause | Required by libmpv | https://code.videolan.org/videolan/dav1d |
| FriBidi | LGPL-2.1-or-later | libass dependency | https://github.com/fribidi/fribidi |
| HarfBuzz | MIT | libass dependency | https://github.com/harfbuzz/harfbuzz |
| FreeType | FreeType License (FTL) | libass dependency (used under the FTL, not the GPL option) | https://freetype.org |
| zlib | zlib | Compression | https://zlib.net |
| Windows Schannel | part of Windows | Secure (https) connections in the Windows build | (operating system) |
| OpenSSL (Linux test builds only, not shipped) | Apache-2.0 | Secure connections | https://www.openssl.org |
| Qt 6.12 / PySide6 6.12.1 / shiboken6 | LGPL-3.0-only | Window, controls, Qt Multimedia fallback player | https://code.qt.io , https://pypi.org/project/PySide6/ |
| feedparser 6.0.12 | BSD-2-Clause | Reading RSS and Atom feeds | https://github.com/kurtmckee/feedparser |
| sgmllib3k 1.0.0 | BSD (Python sgmllib port) | feedparser helper | https://pypi.org/project/sgmllib3k/ |
| Python 3.12 | PSF-2.0 | Language runtime (its urllib/ssl do the web requests, with the Windows certificate store) | https://www.python.org |
| PyInstaller bootloader | GPL-2.0 with the PyInstaller bootloader exception (allows any licence for the bundled app) | Starts TekCast.exe | https://github.com/pyinstaller/pyinstaller |

Exact build options for libmpv, FFmpeg and libplacebo are in `scripts/build_libmpv.sh`. Every release runs
`scripts/check_libmpv.py`, which refuses a libmpv whose feature list contains `gpl`, an FFmpeg that is not LGPL,
or any network protocol beyond file, http, https and their helpers (tcp, tls, crypto, data, cache, subfile, pipe,
udp, which FFmpeg 8's TLS code links in, and dtls, which FFmpeg switches on by itself with Windows Schannel). On top of that, TekCast tells FFmpeg at run time to open only file,
http and https addresses, so udp, dtls, rtp, rtsp and the like are refused even though udp and dtls are present in the library.

Never used: python-mpv (replaced by our own MIT `tekcast/engine/mpv_ctypes.py`), mutagen, PyQt, httpx/certifi
(MPL-2.0), requests, feedparser 6.0.13+ (needs a PSF-licensed sgmllib fork), rubberband (GPL), libcurl, Lua/JavaScript
scripting, any embedded API key, any analytics or AI service.

## Replacing a library
Close TekCast, put your own build of `libmpv-2.dll` (and the FFmpeg DLLs it needs) in the program folder, start
TekCast. `tekcast-cli --diagnose` shows which file is in use and whether it is an LGPL or GPL build. Set
`TEKCAST_LIBMPV` to a full path to load a libmpv from elsewhere.

## Licence texts
LGPL-2.1: https://www.gnu.org/licenses/old-licenses/lgpl-2.1.txt · LGPL-3.0: https://www.gnu.org/licenses/lgpl-3.0.txt
· BSD-2-Clause: https://opensource.org/license/bsd-2-clause (the release carries the full texts in `licenses/`, one per component that ships; `licenses/README.txt` lists them).
