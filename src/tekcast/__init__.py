"""TekCast: a free, offline-friendly podcast player for the TekTribe.

Subscribe by feed address, search or OPML, download episodes for offline listening, and play them with speed that
keeps the voice natural, chapters, synced transcripts, a sleep timer and media keys. Podcasting 2.0 aware
(chapters, transcripts, people, funding).

Playback comes from libmpv (an LGPL build, loaded at run time as a separate, replaceable library through our own
MIT ctypes wrapper) with Qt Multimedia as a built-in fallback. No telemetry, no accounts. TekCast only goes online
for things you ask for: your feeds, your episodes, a search you type, and the update check when you click it.
"""

APP_NAME = "TekCast"
APP_VERSION = "0.1.0"          # single source of truth: exe resource, installer, spec and CI read this
APP_USER_MODEL_ID = "TekTribe.TekCast"
APP_COPYRIGHT = "Copyright (c) 2026 TekTribe / Napištu"
APP_LICENSE = "MIT"

GITHUB_REPO = "Napistu69/TekCast"
URL_GITHUB = f"https://github.com/{GITHUB_REPO}"
URL_RELEASES = f"{URL_GITHUB}/releases"
URL_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
URL_OVERSEER = "https://overseer.ae"
USER_AGENT = f"TekCast/{APP_VERSION} (+{URL_GITHUB})"   # honest app name, as the Podcast Index terms ask
