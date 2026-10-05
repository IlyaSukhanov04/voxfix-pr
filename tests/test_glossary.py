import json

import pytest

from companion.glossary import Glossary, GlossaryError
from companion.repair import repair

from .helpers import assert_timing_preserved, fixes_of, say, text_of

DEFAULT = Glossary.load()


def fix(text, glossary=DEFAULT, script=None):
    before = say(text)
    result = repair(before, glossary=glossary, script=script)
    assert_timing_preserved(before, result)
    return result


@pytest.mark.parametrize(
    ("heard", "expected"),
    [
        ("open premier pro now", "open Premiere Pro now"),
        ("write it in type script", "write it in TypeScript"),
        ("write it in typescript", "write it in TypeScript"),
        ("render with f f m peg", "render with FFmpeg"),
        ("export pro rez files", "export ProRes files"),
        ("use whisper ex, please", "use WhisperX, please"),
        ("da vinci resolve is free", "DaVinci Resolve is free"),
        ("is premier pro's timeline slow?", "is Premiere Pro's timeline slow?"),
        ("(get hub) rocks", "(GitHub) rocks"),
    ],
)
def test_brand_repair(heard, expected):
    assert text_of(fix(heard).words) == expected


def test_already_correct_terms_are_not_reported():
    assert fix("Premiere Pro and FFmpeg").fixes == []


def test_ambiguous_alias_needs_context():
    assert text_of(fix("the skater fell over").words) == "the skater fell over"
    result = fix("the skater system reads every plc")
    assert fixes_of(result) == [("skater", "SCADA")]
    assert result.fixes[0].score < 1


def test_phrase_does_not_cross_punctuation():
    text = "i like premier. pro editors agree"
    assert text_of(fix(text).words) == text


def test_script_words_are_not_overridden():
    result = fix("we skipped type script", script="We skipped type script")
    assert text_of(result.words) == "We skipped type script"


def test_merge_keeps_neighbouring_times():
    before = say("a type script file")
    after = repair(before, glossary=DEFAULT).words
    assert (after[1].start, after[1].end) == (before[1].start, before[2].end)
    assert after[2].start == before[3].start


def test_custom_glossary():
    custom = Glossary.from_data({"terms": [{"term": "voxfix", "aliases": ["box fix", "vox fix"]}]})
    assert text_of(fix("try box fix today", custom).words) == "try voxfix today"


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"terms": "x"},
        {"terms": [{"aliases": []}]},
        {"terms": [{"term": "A", "aliases": "a"}]},
        {"terms": [{"term": "A", "aliases": ["..."]}]},
    ],
)
def test_bad_glossary_is_rejected(data):
    with pytest.raises(GlossaryError):
        Glossary.from_data(data)


def test_broken_json_names_the_file(tmp_path):
    path = tmp_path / "glossary.json"
    path.write_text("{oops", encoding="utf-8")
    with pytest.raises(GlossaryError, match="glossary.json"):
        Glossary.load(path)
    path.write_text(json.dumps({"terms": []}), encoding="utf-8")
    assert text_of(repair(say("git hub"), glossary=Glossary.load(path)).words) == "git hub"
