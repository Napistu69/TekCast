# Test fixtures (hand-written for TekCast, no downloads)

- feed_pc20.xml: a Podcasting 2.0 feed: podcast:guid, person (channel and item), funding (one bad ftp link that must
  be skipped), chapters, three transcripts (HTML, JSON, VTT), itunes durations in three formats.
- feed_live_value.xml: liveItem and valueTimeSplit (brief section 12). TekCast 0.1 must read it and ignore both.
- feed_broken.xml: not well-formed XML (unclosed tags, a bare &). The episode must still load.
- chapters.json: JSON chapters 1.2.0, unsorted, with a toc=false marker, a string time and two bad entries.
- transcript.vtt / transcript.srt / transcript.json: the same lines in three formats; words.json is word-level JSON.
- other_app.opml: nested folders, mixed-case attributes, a duplicate, a non-http feed, a BOM, escaped characters.
- ../data/sample.mp3 (20 s, ID3 chapters Intro 0 s, Story 7 s, Outro 14 s), sample.m4a and sample.opus (6 s):
  test tones made with ffmpeg's sine source.
