import pytest

from companion.align import align, levenshtein, normalize, retime, similarity, sound_key
from companion.models import Word


def pairs(heard, written):
    a, b = heard.split(), written.split()
    return [(" ".join(a[g.a0 : g.a1]), " ".join(b[g.b0 : g.b1])) for g in align(a, b)]


@pytest.mark.parametrize(
    ("a", "b", "distance"), [("", "", 0), ("own", "alone", 4), ("kitten", "sitting", 3)]
)
def test_levenshtein(a, b, distance):
    assert levenshtein(a, b) == levenshtein(b, a) == distance


def test_normalize_drops_case_and_punctuation():
    assert normalize("They\u2019re,") == normalize("they're") == "theyre"
    assert normalize("C++") == "c++"
    assert normalize("\u2014") == ""


def test_similarity_separates_mishearings_from_paraphrases():
    assert similarity("their", "theyre") > 0.6
    assert similarity("own", "alone") > similarity("really", "very")
    assert similarity("fifteen", "15") == 1.0
    assert sound_key("knight") == sound_key("nite".replace("i", "igh"))


def test_merges_and_splits():
    assert pairs("whisper ex works", "WhisperX works") == [
        ("whisper ex", "WhisperX"),
        ("works", "works"),
    ]
    assert pairs("let f f m peg run", "let FFmpeg run")[1] == ("f f m peg", "FFmpeg")
    assert pairs("use alot of", "use a lot of")[1] == ("alot", "a lot")


def test_adlibs_and_skipped_lines_are_left_unpaired():
    assert ("um", "") in pairs("so um this works", "so this works")
    assert ("", "never") in pairs("this works", "this never works")


def test_groups_cover_both_sides_in_order():
    heard = "the quick brown focks jumps over over the lazy dog today".split()
    written = "The quick brown fox jumped over the very lazy dog".split()
    groups = align(heard, written)
    assert [i for g in groups for i in range(g.a0, g.a1)] == list(range(len(heard)))
    assert [j for g in groups for j in range(g.b0, g.b1)] == list(range(len(written)))


def test_empty_sides():
    assert align([], []) == []
    assert [g.paired for g in align(["a"], [])] == [False]
    assert [g.paired for g in align([], ["a"])] == [False]


def test_unrelated_long_texts_finish_quickly_and_pair_nothing_exactly():
    heard = [f"alpha{i}" for i in range(1500)]
    written = [f"omega{i}" for i in range(1500)]
    groups = align(heard, written)
    assert not any(g.paired for g in groups)


def test_retime_merge_keeps_outer_edges_and_lowest_confidence():
    source = [Word("whisper", 1.0, 1.4, 0.9), Word("ex", 1.45, 1.7, 0.4)]
    assert retime(source, ["WhisperX"]) == [Word("WhisperX", 1.0, 1.7, 0.4)]


def test_retime_split_stays_inside_source_word():
    first, second = retime([Word("alot", 2.0, 2.5, 0.8)], ["a", "lot"])
    assert first.start == 2.0
    assert first.end == second.start
    assert second.end == 2.5


def test_retime_uneven_phrase_lands_on_real_boundaries():
    source = [Word("da", 0.0, 0.1), Word("vinci", 0.1, 0.5), Word("resolve", 0.6, 1.0)]
    assert retime(source, ["DaVinci", "Resolve"]) == [
        Word("DaVinci", 0.0, 0.5),
        Word("Resolve", 0.6, 1.0),
    ]
