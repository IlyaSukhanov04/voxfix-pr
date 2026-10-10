import math
import shutil
import subprocess
import wave
from types import SimpleNamespace

import pytest

from companion import transcribe as t


def test_mock_is_deterministic_ordered_and_offset():
    words = t.mock_transcript()
    assert words == t.mock_transcript()
    assert all(a.end <= b.start for a, b in zip(words, words[1:]))
    shifted = t.mock_transcript(offset=10)
    assert shifted[0].start == pytest.approx(words[0].start + 10)


def test_mock_respects_the_range(tmp_path):
    words = t.transcribe(tmp_path / "unused.mp4", 5.0, 7.0)
    assert words
    assert all(5.0 <= w.start and w.end <= 7.0 for w in words)


def test_srt_import(tmp_path):
    path = tmp_path / "subs.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,000\nhello there\n", encoding="utf-8")
    assert [w.text for w in t.from_srt(path)] == ["hello", "there"]


def test_srt_import_errors(tmp_path):
    with pytest.raises(t.TranscribeError, match="cannot read"):
        t.from_srt(tmp_path / "missing.srt")
    empty = tmp_path / "empty.srt"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(t.TranscribeError, match="no subtitle cues"):
        t.from_srt(empty)


def test_srt_import_reads_legacy_encoding(tmp_path):
    path = tmp_path / "old.srt"
    path.write_bytes("1\n00:00:01,000 --> 00:00:02,000\ncafé\n".encode("cp1252"))
    assert t.from_srt(path)[0].text == "café"


def test_collect_reads_object_segments_with_offset():
    word = SimpleNamespace(word=" own", start=0.1, end=0.4, probability=0.61234)
    segment = SimpleNamespace(words=[word], start=0.1, end=0.4)
    (result,) = t._collect([segment], t._from_attr, 2.0)
    assert (result.text, result.start, result.end, result.confidence) == ("own", 2.1, 2.4, 0.612)


def test_collect_fits_untimed_words_between_neighbours():
    segment = {
        "start": 0.0,
        "end": 3.0,
        "words": [
            {"word": "costs", "start": 0.5, "end": 1.0, "score": 0.9},
            {"word": "$15"},
            {"word": "today", "start": 1.6, "end": 2.0, "score": 0.9},
            {"word": "24/7"},
        ],
    }
    words = t._collect([segment], t._from_key, 0.0)
    assert [(w.text, w.start, w.end) for w in words] == [
        ("costs", 0.5, 1.0),
        ("$15", 1.0, 1.6),
        ("today", 1.6, 2.0),
        ("24/7", 2.0, 3.0),
    ]


def test_unknown_and_missing_backends(tmp_path, monkeypatch):
    with pytest.raises(t.TranscribeError, match="unknown backend"):
        t.transcribe(tmp_path / "a.mp4", 0, 1, backend="nope")
    monkeypatch.setattr(t, "find_spec", lambda name: None)
    with pytest.raises(t.TranscribeError, match="pip install whisperx"):
        t.transcribe(tmp_path / "a.mp4", 0, 1, backend="whisperx")
    assert t.available_backends() == {"faster-whisper": False, "whisperx": False, "mock": True}


def test_missing_media(tmp_path):
    with pytest.raises(t.TranscribeError, match="not found"):
        t.extract_audio(tmp_path / "gone.mp4", tmp_path / "out.wav", 0, 1)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")
def test_audio_extraction_cuts_the_requested_range(tmp_path):
    source, target = tmp_path / "tone.wav", tmp_path / "cut.wav"
    tone = "sine=frequency=440:duration=3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", tone, str(source)], check=True)
    t.extract_audio(source, target, 1.0, 2.5)
    with wave.open(str(target)) as audio:
        assert (audio.getframerate(), audio.getnchannels()) == (16000, 1)
        assert math.isclose(audio.getnframes() / 16000, 1.5, abs_tol=0.02)
