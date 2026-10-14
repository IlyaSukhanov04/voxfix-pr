import pytest

from companion.captions import CueOptions, build_cues, clean, export_srt
from companion.models import Word
from companion.repair import repair
from companion.srt import parse_srt

from .helpers import HEARD, SCRIPT, say


def texts(words, **options):
    return [c.text for c in build_cues(words, CueOptions(**options))]


def test_one_word_cues_keep_exact_times():
    words = repair(say(HEARD), script=SCRIPT).words
    cues = build_cues(words)
    assert [(c.start, c.end) for c in cues] == [(w.start, w.end) for w in words]
    assert cues[3].text == "alone"
    assert cues[5].text == "editing"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("editing,", "editing"),
        ("(you're)", "you're"),
        ('"Node.js."', "Node.js"),
        ("$15,", "$15"),
        ("50%!", "50%"),
        ("C++.", "C++"),
        ("#1", "#1"),
        ("\u2014", ""),
    ],
)
def test_punctuation_stripping_keeps_meaningful_symbols(raw, expected):
    assert clean(raw, CueOptions()) == expected


def test_uppercase_and_keeping_punctuation():
    words = say("Hello, world!")
    assert texts(words, uppercase=True, strip_punctuation=False) == ["HELLO,", "WORLD!"]


def test_phrases_break_on_count_width_sentence_and_pause():
    assert texts(say("a b c d e"), words_per_cue=2) == ["a b", "c d", "e"]
    assert texts(say("tiny extraordinarily tiny"), words_per_cue=3, max_chars=12) == [
        "tiny",
        "extraordinarily",
        "tiny",
    ]
    assert texts(say("all done. next one"), words_per_cue=4) == ["all done", "next one"]
    paused = [Word("wait", 0, 0.5), Word("for", 0.6, 0.9), Word("it", 2.0, 2.2)]
    assert texts(paused, words_per_cue=3) == ["wait for", "it"]


def test_bridge_fills_short_gaps_only():
    words = [Word("a", 0.0, 0.5), Word("b", 0.6, 0.9), Word("c", 2.0, 2.2)]
    cues = build_cues(words, CueOptions(bridge_gap=0.15))
    assert [(c.start, c.end) for c in cues] == [(0.0, 0.6), (0.6, 0.9), (2.0, 2.2)]


def test_bad_options_are_rejected():
    with pytest.raises(ValueError):
        CueOptions(words_per_cue=0)
    with pytest.raises(ValueError):
        CueOptions(bridge_gap=-1)


def test_export_srt_writes_utf8(tmp_path):
    path = tmp_path / "new" / "captions.srt"
    export_srt([Word("caf\u00e9", 1.0, 1.5)], path)
    assert path.read_bytes() == "1\n00:00:01,000 --> 00:00:01,500\ncaf\u00e9\n".encode()
    assert parse_srt(path.read_text(encoding="utf-8"))[0].text == "caf\u00e9"


def test_export_srt_refuses_empty_transcripts(tmp_path):
    with pytest.raises(ValueError, match="no words"):
        export_srt([Word("...", 0, 1)], tmp_path / "x.srt")
    assert not (tmp_path / "x.srt").exists()
