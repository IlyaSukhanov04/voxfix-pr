import pytest

from companion.models import Word
from companion.timeline import Clip, media_ranges, to_sequence, trim

WORDS = [Word("one", 1.0, 1.4), Word("two", 2.0, 2.4), Word("three", 3.0, 3.4)]


def test_words_follow_their_clip():
    placed = to_sequence([Clip("a.mp4", 10.0, 14.0, 0.0, 4.0)], {"a.mp4": WORDS})
    assert [(w.text, w.start, w.end) for w in placed] == [
        ("one", 11.0, 11.4),
        ("two", 12.0, 12.4),
        ("three", 13.0, 13.4),
    ]


def test_cut_words_disappear_and_reordered_clips_work():
    clips = [Clip("a.mp4", 0.0, 1.0, 2.8, 3.8), Clip("a.mp4", 1.0, 2.0, 0.8, 1.8)]
    placed = to_sequence(clips, {"a.mp4": WORDS})
    assert [(w.text, w.start) for w in placed] == [("three", 0.2), ("one", 1.2)]


def test_word_across_a_cut_lands_once_and_is_clamped():
    clips = [Clip("a", 0.0, 1.1, 0.0, 1.1), Clip("a", 1.1, 5.0, 1.1, 5.0)]
    placed = to_sequence(clips, {"a": WORDS})
    assert [w.text for w in placed] == ["one", "two", "three"]
    assert placed[0].start == 1.1


def test_speed_change_scales_times():
    placed = to_sequence([Clip("a", 0.0, 2.0, 0.0, 4.0)], {"a": WORDS})
    assert (placed[1].start, placed[1].end) == (1.0, 1.2)


def test_trim_moves_media_points_with_the_sequence_range():
    (clip,) = trim([Clip("a", 10.0, 20.0, 0.0, 20.0)], 12.0, 15.0)
    assert clip == Clip("a", 12.0, 15.0, 4.0, 10.0)
    assert trim([clip], 0.0, 12.0) == []


def test_media_ranges_cover_all_uses():
    clips = [Clip("a", 0, 1, 5, 6), Clip("b", 1, 2, 0, 1), Clip("a", 2, 3, 1, 2)]
    assert media_ranges(clips) == {"a": (1, 6), "b": (0, 1)}


def test_empty_clip_is_rejected():
    with pytest.raises(ValueError):
        Clip("a", 1.0, 1.0, 0.0, 1.0)
