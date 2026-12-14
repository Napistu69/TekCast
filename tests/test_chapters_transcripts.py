"""Podcasting 2.0 JSON chapters and synced transcripts (WebVTT, SRT, JSON lines, JSON words, HTML)."""
import pytest

from conftest import FIX
from tekcast.core.chapters import ChapterError, chapter_index_at, parse_json_chapters
from tekcast.core.transcripts import (Cue, TranscriptError, cue_index_at, group_words, is_timed, parse_json,
                                      parse_srt, parse_transcript, parse_vtt)


def test_json_chapters_sorted_filtered_and_tolerant():
    chs = parse_json_chapters((FIX / "chapters.json").read_bytes())
    assert [(c.time, c.title) for c in chs] == [(0.0, "Intro"), (7.0, "Seeds"), (14.0, "Story"), (18.25, "Outro")]
    assert [c.index for c in chs] == [0, 1, 2, 3]
    assert chs[2].img == "https://grove.example/ep3/story.png" and chs[2].url == "https://grove.example/story"
    assert chs[3].end == 20.0


def test_chapter_index_at():
    chs = parse_json_chapters((FIX / "chapters.json").read_bytes())
    assert [chapter_index_at(chs, t) for t in (0, 6.99, 7, 13.9, 14.0, 19, 999)] == [0, 0, 1, 1, 2, 3, 3]
    assert chapter_index_at([], 5) == -1


@pytest.mark.parametrize("bad", [b"not json", b"[]", b'{"chapters": "x"}'])
def test_bad_chapters_file(bad):
    with pytest.raises(ChapterError):
        parse_json_chapters(bad)


def test_vtt_with_voices_tags_and_entities():
    cues = parse_vtt((FIX / "transcript.vtt").read_text(encoding="utf-8"))
    assert [(c.start, c.end) for c in cues] == [(0.5, 3.0), (3.0, 6.5), (7.0, 10.0), (62.25, 65.0)]
    assert [c.speaker for c in cues] == ["The Weaver", "Seed Keeper", "", "Seed Keeper"]
    assert cues[1].text == "Thanks for having me. It is good to be here."
    assert cues[2].text == "Seeds & signals, part one."
    assert cues[3].text == "A long pause, then this."


def test_vtt_needs_header():
    with pytest.raises(TranscriptError):
        parse_vtt("00:00.000 --> 00:01.000\nhi")


def test_srt():
    cues = parse_srt((FIX / "transcript.srt").read_text(encoding="utf-8"))
    assert [c.start for c in cues] == [0.5, 3.0, 3607.0]
    assert cues[1].speaker == "The Weaver" and cues[2].text == "One hour in."


def test_json_lines_pass_through():
    cues = parse_json((FIX / "transcript.json").read_text(encoding="utf-8"))
    assert [(c.start, c.speaker, c.text) for c in cues] == [
        (0.5, "The Weaver", "Welcome to the grove."),
        (3.0, "Seed Keeper", "Thanks for having me. It is good to be here."),
        (7.0, "The Weaver", "Seeds and signals, part one.")]


def test_json_words_are_joined_into_lines():
    cues = parse_json((FIX / "words.json").read_text(encoding="utf-8"))
    assert [(c.start, c.end, c.speaker, c.text) for c in cues] == [
        (0.0, 1.5, "Host", "Hello and welcome."),
        (1.6, 3.0, "Host", "Today we plant"),
        (3.1, 4.0, "Guest", "Great idea!"),
        (9.0, 10.0, "Guest", "Later words")]


def test_group_words_long_run_is_split():
    words = [Cue(i * 0.5, i * 0.5 + 0.4, "w") for i in range(60)]
    lines = group_words(words, max_len=12.0)
    assert len(lines) >= 3 and all(c.end - c.start <= 12.0 for c in lines)


def test_cue_index_follows_time():
    cues = parse_vtt((FIX / "transcript.vtt").read_text(encoding="utf-8"))
    assert [cue_index_at(cues, t) for t in (0.0, 0.5, 2.9, 3.0, 6.8, 9.0, 61.0, 70.0)] == [-1, 0, 0, 1, 1, 2, 2, 3]


def test_dispatch_by_type_extension_and_sniffing():
    vtt = (FIX / "transcript.vtt").read_bytes()
    js = (FIX / "transcript.json").read_bytes()
    srt = (FIX / "transcript.srt").read_bytes()
    assert len(parse_transcript(vtt, "text/vtt")) == 4
    assert len(parse_transcript(vtt, "", "https://x/t.vtt?x=1")) == 4
    assert len(parse_transcript(js, "application/json; charset=utf-8")) == 3
    assert len(parse_transcript(js)) == 3                          # sniffed: starts with {
    assert len(parse_transcript(srt, "application/x-subrip")) == 3
    html = parse_transcript(b"<p>Hello there.</p><p>Second line.</p>", "text/html")
    assert [c.text for c in html] == ["Hello there.", "Second line."] and not is_timed(html)
    assert cue_index_at(html, 5.0) == -1
