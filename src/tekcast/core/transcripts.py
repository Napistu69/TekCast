"""Transcripts that follow playback: WebVTT, SRT and Podcasting 2.0 JSON, plus untimed text/HTML shown as-is.

JSON (podcast namespace transcripts.md):
    {"version": "1.0.0", "segments": [{"speaker": "Adam", "startTime": 0.5, "endTime": 2.1, "body": "Hello"}, ...]}
Some JSON transcripts have one segment per word; those are joined into readable lines (same speaker, ends at a
sentence end, a pause, or about 12 seconds)."""
from __future__ import annotations

import bisect
import html
import json
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str
    speaker: str = ""


class TranscriptError(ValueError):
    pass


_TS = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
_TAGS = re.compile(r"<[^>]+>")
_VOICE = re.compile(r"^<v(?:\.[^\s>]*)?\s+([^>]+)>")


def _ts(s: str) -> float:
    m = _TS.search(s)
    if not m:
        raise TranscriptError(f"bad time {s!r}")
    h, mnt, sec, frac = m.groups()
    return int(h or 0) * 3600 + int(mnt) * 60 + int(sec) + int(frac.ljust(3, "0")[:3]) / 1000


def _blocks(text: str) -> list[list[str]]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    return [b.split("\n") for b in re.split(r"\n\s*\n", text) if b.strip()]


def _cue_text(lines: list[str]) -> tuple[str, str]:
    speaker = ""
    joined = " ".join(l.strip() for l in lines if l.strip())
    m = _VOICE.match(joined)
    if m:
        speaker = m.group(1).strip()
    body = html.unescape(_TAGS.sub("", joined)).strip()
    if not speaker:
        m2 = re.match(r"^([A-Z][\w .'-]{0,40}):\s+(.*)$", body)
        if m2:
            speaker, body = m2.group(1).strip(), m2.group(2).strip()
    return body, speaker


def parse_vtt(text: str) -> list[Cue]:
    blocks = _blocks(text)
    if not blocks or not blocks[0][0].strip().startswith("WEBVTT"):
        raise TranscriptError("not a WebVTT file (no WEBVTT header)")
    cues = []
    for b in blocks[1:]:
        if b[0].startswith(("NOTE", "STYLE", "REGION")):
            continue
        i = next((k for k, l in enumerate(b) if "-->" in l), None)
        if i is None:
            continue
        left, right = b[i].split("-->", 1)
        try:
            start, end = _ts(left), _ts(right.strip().split(" ")[0])
        except TranscriptError:
            continue
        body, speaker = _cue_text(b[i + 1:])
        if body:
            cues.append(Cue(start, end, body, speaker))
    return sorted(cues, key=lambda c: c.start)


def parse_srt(text: str) -> list[Cue]:
    cues = []
    for b in _blocks(text):
        i = next((k for k, l in enumerate(b) if "-->" in l), None)
        if i is None:
            continue
        left, right = b[i].split("-->", 1)
        try:
            start, end = _ts(left), _ts(right)
        except TranscriptError:
            continue
        body, speaker = _cue_text(b[i + 1:])
        if body:
            cues.append(Cue(start, end, body, speaker))
    if not cues:
        raise TranscriptError("no SRT cues found")
    return sorted(cues, key=lambda c: c.start)


def _f(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def parse_json(text: str) -> list[Cue]:
    try:
        obj = json.loads(text)
    except ValueError as exc:
        raise TranscriptError(f"not JSON ({exc})") from None
    segs = obj.get("segments") if isinstance(obj, dict) else None
    if not isinstance(segs, list):
        raise TranscriptError("JSON transcript has no segments")
    raw = []
    for s in segs:
        if not isinstance(s, dict):
            continue
        start, end = _f(s.get("startTime")), _f(s.get("endTime"))
        body = str(s.get("body") or "").strip()
        if start is None or not body:
            continue
        raw.append(Cue(start, end if end is not None else start, body, str(s.get("speaker") or "").strip()))
    raw.sort(key=lambda c: c.start)
    return group_words(raw)


def group_words(cues: list[Cue], max_len: float = 12.0, gap: float = 1.5) -> list[Cue]:
    """Join word-level segments into lines. Segments that already look like lines pass through unchanged."""
    if not cues:
        return []
    words = sum(1 for c in cues if " " not in c.text.strip())
    if words < len(cues) * 0.6:
        return cues
    out: list[Cue] = []
    cur: list[Cue] = []

    def flush():
        if cur:
            out.append(Cue(cur[0].start, cur[-1].end, " ".join(c.text for c in cur), cur[0].speaker))
            cur.clear()
    for c in cues:
        if cur and (c.speaker != cur[0].speaker or c.start - cur[-1].end > gap or c.end - cur[0].start > max_len):
            flush()
        cur.append(c)
        if c.text.endswith((".", "?", "!")):
            flush()
    flush()
    return out


def parse_plain(text: str, is_html: bool = False) -> list[Cue]:
    if is_html:
        from .feeds import strip_html
        text = strip_html(text)
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    return [Cue(-1.0, -1.0, p) for p in paras]          # start < 0 = untimed


def parse_transcript(data: bytes | str, type_hint: str = "", name: str = "") -> list[Cue]:
    text = data.decode("utf-8-sig", "replace") if isinstance(data, bytes) else data
    t = (type_hint or "").split(";")[0].strip().lower()
    ext = name.lower().split("?")[0].rsplit(".", 1)[-1] if "." in name else ""
    stripped = text.lstrip("\ufeff \r\n\t")
    if t == "text/vtt" or ext == "vtt" or stripped.startswith("WEBVTT"):
        return parse_vtt(text)
    if t == "application/json" or ext == "json" or stripped.startswith("{"):
        return parse_json(text)
    if t in ("application/x-subrip", "application/srt", "text/srt") or ext == "srt":
        return parse_srt(text)
    if t == "text/html" or ext in ("html", "htm"):
        return parse_plain(text, is_html=True)
    try:
        return parse_srt(text)
    except TranscriptError:
        return parse_plain(text)


def is_timed(cues: list[Cue]) -> bool:
    return bool(cues) and cues[0].start >= 0


def cue_index_at(cues: list[Cue], t: float) -> int:
    """The cue to highlight at time t: the last one that has started (-1 before the first or when untimed)."""
    if not is_timed(cues):
        return -1
    starts = [c.start for c in cues]
    return bisect.bisect_right(starts, t + 1e-6) - 1
