# Changelog

TekCast uses semantic versions (major.minor.patch).

## 0.1.2 (2026-12-24)
- Settings → Appearance: clicking a built-in theme preset (Ember, Jungle, etc.) now clears any saved custom colour overrides so the chosen theme applies right away.
- CI: upgraded GitHub Actions workflow steps off deprecated Node.js 20 majors.

## 0.1.1 (2026-12-15)
- Jungle theme accent changed to #55FF00 (was #005500); other Jungle colours unchanged.

## 0.1.0 (2026-12-14)
First release: "Listen".
- Follow shows by feed address, Podcast Index search (keyless, or your own key), or OPML import. OPML export.
- Feeds checked politely: only changed feeds are downloaded again (ETag / Last-Modified).
- Episode lists per show, played marks, resume where you left off.
- Queue that plays on by itself. Downloads for offline listening that resume after an interruption.
- Speed 0.5x to 3x with natural pitch, skip back/forward, sleep timer (minutes, end of chapter, end of episode).
- Keyboard media keys, also in the background on Windows.
- Podcasting 2.0: chapters (JSON chapter files and chapters inside the audio) with marks on the seek bar;
  synced transcripts (WebVTT, SRT, JSON, word-level JSON); people (host, guests) and support links.
- One window: files opened from Explorer play in the window that's already open (can be turned off).
- Glass interface shared with the TekTribe tools: Ember (default) and Jungle themes, custom colours, 4K/DPI aware.
- Screen readers and UI Automation: every button now has a name to read out, and a show in "Your shows" (or a chapter or transcript line) picked that way, or with the keyboard and Enter, opens like a mouse click.
- Works with screen readers and UI Automation: a row picked that way is the row Play, Add to queue and Subscribe act on.
- Settings and About screens with GitHub and overseer.ae links, and an update check that only runs when clicked.
- LGPL libmpv engine (only file, http and https addresses allowed), Qt Multimedia as a fallback.
