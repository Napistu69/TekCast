# TekCast

A free podcast player for the Tribe. Follow your shows, line up episodes, download them for offline listening,
and use the newer podcast extras: **chapters**, **live transcripts** that follow along as you listen, and the
**people** and **support links** a show lists. No account. No tracking. MIT licence.

![TekCast in the Ember theme](docs/screenshots/ember-listen.png)

## What it does
- **Follow shows** three ways: paste a feed address, search the Podcast Index, or bring your list from another
  app as an OPML file. You can export your list as OPML too.
- **Listen** with speed from 0.5x to 3x (voices keep their natural pitch), skip back/forward, a sleep timer
  (minutes, end of chapter, end of episode), and your keyboard's play/pause/next keys, even when TekCast is in
  the background.
- **Queue** episodes in the order you want. When one ends, the next starts and the finished one is marked played.
- **Download** episodes to listen offline. Interrupted downloads continue where they stopped.
- **Chapters** show as marks on the seek bar and as a list you can jump through (from the show's chapter file,
  or chapters built into the audio file).
- **Transcripts** (WebVTT, SRT, JSON) scroll along with the episode. Click a line to jump there.
- **People and support**: who hosts and guests, and the show's own support links. Links open only when you click.
- **Looks like the rest of the TekTribe tools**: glass window, Ember (default) and Jungle themes or your own
  colours, sharp on 4K screens at any Windows scaling.

## Install (Windows 10/11)
- **Installer:** run `TekCast-0.1.1-win64-setup.exe`. No admin rights needed. Tick "Open with" if you want TekCast
  in the right-click *Open with* menu for audio files and `.opml` lists. Newer installers update in place and keep
  your shortcuts, settings and library.
- **Portable:** unzip `TekCast-0.1.1-win64-portable.zip` anywhere (a USB stick works). It carries a
  `portable.flag` file, so everything stays in its own `data` folder.

Check a download against `SHA256SUMS.txt` from the same release if you like.

## Use
1. Open **Find & add**. Type a show's name and press Enter, or paste a feed address, or import an OPML file.
2. Open **Podcasts**, pick a show, double-click an episode to play it, or add it to the **Queue**.
3. **Listen** shows the episode with its chapters, transcript and people in the panel on the right.

You can also drop an audio file or an OPML file on the window. An audio file with a transcript next to it
(same name, `.vtt`, `.srt` or `.json`) shows that transcript.

| Key | Does |
|---|---|
| Space | Play / pause |
| Left / Right | Back / forward (15 s / 30 s, change in Settings) |
| PgUp / PgDn | Previous / next chapter |
| [ / ] / Backspace | Slower / faster / normal speed |
| M | Mute |
| Ctrl+F | Find & add |
| Ctrl+O | Open an audio or OPML file |
| F5 | Check all shows for new episodes |
| Media keys | Play/pause, next/previous chapter (or skip), stop |

## Settings
- **Playback:** engine (Auto / libmpv / Qt Multimedia), skip lengths, media keys in the background, "Open files in
  the running window".
- **Library & downloads:** download folder, download new episodes automatically, check for new episodes at start
  (off by default).
- **Search:** works without a key. If you want, paste your own free Podcast Index key and secret
  (api.podcastindex.org). They're saved only on this PC, in TekCast's settings file.
- **Appearance:** Ember, Jungle, or your own text, accent, background and button colours, font and size.
- **Updates:** "Check for updates" asks GitHub only when you click it. There is no automatic check unless you
  turn one on.

## Privacy
TekCast goes online only for what you ask: your shows' feeds, the episodes, chapters, transcripts and artwork
they point to, searches you type, and the update check when you click it. Nothing at start-up unless you turn
that on. No telemetry, no analytics, no account. Search sends only the words you typed. TekCast names itself
honestly to servers (`TekCast/0.1.1`). It plays only http and https addresses and your own files. Every other
kind of network address is refused.

## Self-check
`tekcast-cli --diagnose` prints a report (version, engine, libmpv build and licence, folders) without opening a window.

## Build from source
```
python -m venv .venv && .venv/bin/pip install -r requirements-build.txt -e .
scripts/build_libmpv.sh vendor/libmpv      # LGPL libmpv + FFmpeg + libplacebo from pinned tags
python scripts/check_libmpv.py vendor/libmpv/lib/libmpv.so.2    # must say CLEAN
TEKCAST_LIBMPV=vendor/libmpv/lib/libmpv.so.2 python -m pytest
python scripts/render_shots.py             # screenshots into docs/screenshots
```
Windows releases are built by `.github/workflows/release.yml`: LGPL libmpv from source, the licence gate, the tests,
PyInstaller, the Inno Setup installer, the portable zip and `SHA256SUMS.txt`.

## About the LGPL parts
libmpv, FFmpeg, libplacebo and Qt are LGPL libraries kept as separate files next to TekCast.exe, so you can swap
them for your own builds. See THIRD_PARTY_NOTICES.md.

## Known limits (0.1.1)
- Live shows (podcast:liveItem), "value for value" payments and show recommendations (podroll) come later.
- The Qt Multimedia fallback can't read chapters built into audio files (chapters from the feed still work).

## Links
Source: https://github.com/Napistu69/TekCast · TekTribe: https://overseer.ae
