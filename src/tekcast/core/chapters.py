"""Podcasting 2.0 JSON chapters (application/json+chapters, version 1.2.0).

    {"version": "1.2.0", "chapters": [{"startTime": 0, "title": "Intro", "img": "...", "url": "...",
                                        "toc": true, "endTime": 60}, ...]}

Chapters with "toc": false are silent markers (for artwork changes); they are left out of the list and the scrubber
ticks. Embedded chapters (ID3 CHAP in MP3, MP4 chapters) come from libmpv instead, and only when the feed has none."""
from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Chapter:
    index: int
    time: float            # start, seconds (the seek bar and the engine use .time)
    title: str = ""
    img: str = ""
    url: str = ""
    end: float = 0.0

    def label(self) -> str:
        return self.title or f"Chapter {self.index + 1}"


class ChapterError(ValueError):
    pass


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if v >= 0 else None
    if isinstance(v, str):
        try:
            f = float(v.strip())
            return f if f >= 0 else None
        except ValueError:
            return None
    return None


def parse_json_chapters(data: bytes | str) -> list[Chapter]:
    try:
        obj = json.loads(data.decode("utf-8-sig", "replace") if isinstance(data, bytes) else data)
    except ValueError as exc:
        raise ChapterError(f"chapters file is not JSON ({exc})") from None
    raw = obj.get("chapters") if isinstance(obj, dict) else None
    if not isinstance(raw, list):
        raise ChapterError("chapters file has no chapters list")
    rows = []
    for c in raw:
        if not isinstance(c, dict) or c.get("toc") is False:
            continue
        start = _num(c.get("startTime"))
        if start is None:
            continue
        end = _num(c.get("endTime")) or 0.0
        rows.append((start, str(c.get("title") or "").strip(), str(c.get("img") or "").strip(),
                     str(c.get("url") or "").strip(), end))
    rows.sort(key=lambda r: r[0])
    return [Chapter(i, *r) for i, r in enumerate(rows)]


def chapter_index_at(chapters, t: float) -> int:
    """Index of the chapter playing at time t, -1 before the first."""
    idx = -1
    for i, c in enumerate(chapters):
        if c.time <= t + 1e-6:
            idx = i
        else:
            break
    return idx
