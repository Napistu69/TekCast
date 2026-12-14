#!/usr/bin/env bash
# Build an LGPL-only libmpv (plus the LGPL FFmpeg and libplacebo it uses) from pinned, tagged sources.
#
#   scripts/build_libmpv.sh <prefix>          (Linux, or an MSYS2 UCRT64 shell on Windows)
#
# Result: <prefix>/lib/libmpv.so.2 (Linux) or <prefix>/bin/libmpv-2.dll + FFmpeg/libplacebo DLLs (Windows).
# Nothing here is GPL: FFmpeg is configured WITHOUT --enable-gpl / --enable-nonfree; mpv is configured with
# -Dgpl=false and with rubberband (GPL), libcurl, lua, javascript and the disc/TV extras disabled.
# TekCast streams episodes, so unlike TekVideo's build FFmpeg keeps a SMALL set of protocols: file, http(s), tcp,
# tls (+ the helpers crypto, data, cache, subfile, pipe). Everything else (rtmp, rtp, dtls, rtsp, srt, ftp, smb, ...)
# stays out. udp is compiled in only because FFmpeg 8's TLS code links against it; TekCast blocks it at run time
# (mpv option stream-lavf-o=protocol_whitelist, see engine/mpv_backend.py) and only ever hands http(s) or files to mpv. TLS comes from Windows itself (Schannel) on Windows and from OpenSSL 3 (Apache-2.0, so FFmpeg is LGPL v3)
# on Linux. scripts/check_libmpv.py refuses the result if any GPL marker or any other protocol shows up.
set -euo pipefail

FFMPEG_TAG="${FFMPEG_TAG:-n8.1.4}"
MPV_TAG="${MPV_TAG:-v0.42.0}"
PLACEBO_TAG="${PLACEBO_TAG:-v7.387.0}"     # mpv 0.42 needs libplacebo >= 7.387
PREFIX="$(mkdir -p "${1:?usage: build_libmpv.sh <prefix>}" && cd "$1" && pwd)"
WORK="${WORK:-$PREFIX/../libmpv-src}"
JOBS="${JOBS:-$(nproc)}"
mkdir -p "$WORK"
WORK="$(cd "$WORK" && pwd)"

case "$(uname -s)" in
  MINGW*|MSYS*) OS=windows ;;
  *) OS=linux ;;
esac

fetch() {  # fetch <url> <dir> <tag>
  if [ ! -d "$WORK/$2/.git" ]; then
    git clone --depth 1 --recurse-submodules --shallow-submodules --branch "$3" "$1" "$WORK/$2"
  fi
}
fetch https://github.com/FFmpeg/FFmpeg.git ffmpeg "$FFMPEG_TAG"
fetch https://code.videolan.org/videolan/libplacebo.git libplacebo "$PLACEBO_TAG"
fetch https://github.com/mpv-player/mpv.git mpv "$MPV_TAG"

# ---- FFmpeg (LGPL): shared, http(s) only, no programs, no device capture ---------------------------------------
FF_COMMON=(
  --prefix="$PREFIX" --libdir="$PREFIX/lib" --enable-shared --disable-static
  --disable-programs --disable-doc --disable-debug
  --enable-network --disable-protocols --enable-protocol=file,pipe,http,https,tcp,tls,crypto,data,cache,subfile,udp
  --disable-demuxer=rtsp,sdp,rtp --disable-muxer=rtp,rtp_mpegts,rtsp,sap,whip
  --disable-avdevice
  --disable-autodetect
  --enable-zlib --enable-libdav1d
)
# Deliberately NOT passed (each would make the build GPL or nonfree): --enable-gpl --enable-nonfree
# --enable-libx264 --enable-libx265 --enable-librubberband --enable-libvidstab --enable-libxvid --enable-frei0r
if [ "$OS" = windows ]; then
  FF_PLATFORM=(--enable-d3d11va --enable-d3d12va --enable-dxva2 --enable-w32threads --enable-schannel)
else
  FF_PLATFORM=(--enable-pthreads --enable-vaapi --enable-openssl --enable-version3)
fi
if [ ! -f "$PREFIX/.ffmpeg-$FFMPEG_TAG" ]; then
  ( cd "$WORK/ffmpeg"
    ./configure "${FF_COMMON[@]}" "${FF_PLATFORM[@]}"
    make -j"$JOBS" && make install )
  touch "$PREFIX/.ffmpeg-$FFMPEG_TAG"
fi
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"

# ---- libplacebo (LGPL-2.1+): mpv's renderer (scaling, HDR tone mapping) --------------------------------------
PL_OPTS=(--prefix="$PREFIX" --libdir=lib --buildtype=release --default-library=shared
         -Ddemos=false -Dtests=false -Dbench=false -Dfuzz=false -Dopengl=enabled -Dlcms=auto)
if [ "$OS" = windows ]; then
  PL_OPTS+=(-Dd3d11=enabled -Dshaderc=enabled -Dvulkan=enabled -Dglslang=disabled)
else
  PL_OPTS+=(-Dd3d11=disabled -Dvulkan=disabled -Dshaderc=disabled -Dglslang=disabled)
fi
if [ ! -f "$PREFIX/.libplacebo-$PLACEBO_TAG" ]; then
  ( cd "$WORK/libplacebo"
    rm -rf build
    meson setup build "${PL_OPTS[@]}"
    meson compile -C build -j "$JOBS"
    meson install -C build )
  touch "$PREFIX/.libplacebo-$PLACEBO_TAG"
fi

# ---- libmpv (LGPL via -Dgpl=false), library only -------------------------------------------------------------
MPV_OPTS=(
  --prefix="$PREFIX" --libdir=lib --buildtype=release --default-library=shared
  -Dgpl=false -Dlibmpv=true -Dcplayer=false
  -Drubberband=disabled -Dlibcurl=disabled -Dlua=disabled -Djavascript=disabled
  -Dlibarchive=disabled -Dlibbluray=disabled -Ddvdnav=disabled -Dcdda=disabled -Ddvbin=disabled
  -Dsdl2-audio=disabled -Dsdl2-video=disabled -Dsdl2-gamepad=disabled -Dsixel=disabled -Dcaca=disabled
  -Dmanpage-build=disabled -Dhtml-build=disabled -Dpdf-build=disabled
  -Dzimg=auto -Dlcms2=auto -Duchardet=disabled
)
# subrandr (MPL-2.0, new in 0.42) is not needed: libass covers ASS/SSA/SRT/WebVTT.
if grep -q "option('subrandr'" "$WORK/mpv/meson.options" 2>/dev/null; then MPV_OPTS+=(-Dsubrandr=disabled); fi
if [ "$OS" = windows ]; then
  MPV_OPTS+=(-Dd3d11=enabled -Dd3d-hwaccel=enabled -Dwasapi=enabled -Dshaderc=enabled -Dspirv-cross=enabled)
else
  MPV_OPTS+=(-Dpulse=auto -Dalsa=auto -Dpipewire=auto -Dwayland=auto -Degl=auto -Dvaapi=auto)
fi
( cd "$WORK/mpv"
  rm -rf build
  meson setup build "${MPV_OPTS[@]}"
  meson compile -C build -j "$JOBS"
  meson install -C build )
echo "libmpv built into $PREFIX"
