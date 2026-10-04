import random

import pytest

from companion.repair import repair, tokenize_script

from .helpers import HEARD, SCRIPT, assert_timing_preserved, fixes_of, say, text_of


def test_demo_transcript_becomes_the_script():
    before = say(HEARD)
    result = repair(before, script=SCRIPT)
    assert text_of(result.words) == SCRIPT
    assert fixes_of(result) == [
        ("own", "alone"),
        ("your", "you're"),
        ("whisper ex", "WhisperX"),
        ("premier", "Premiere"),
        ("pro", "Pro"),
        ("their", "They're"),
        ("f f m peg", "FFmpeg"),
    ]
    assert result.skipped == []
    assert_timing_preserved(before, result)


def test_one_to_one_fix_keeps_exact_times():
    before = say("if you feel own while editing")
    after = repair(before, script="If you feel alone while editing").words
    assert [(w.start, w.end) for w in after] == [(w.start, w.end) for w in before]


def test_merged_words_span_the_whole_group():
    before = say("try whisper ex now")
    after = repair(before, script="Try WhisperX now").words
    assert (after[1].start, after[1].end) == (before[1].start, before[2].end)
    assert after[2].start == before[3].start


def test_split_word_stays_inside_the_heard_word():
    before = say("we use alot of tape")
    result = repair(before, script="We use a lot of tape")
    assert text_of(result.words) == "We use a lot of tape"
    assert_timing_preserved(before, result)


def test_adlibs_survive_and_skipped_lines_are_reported():
    before = say("so honestly this plugin works great today")
    result = repair(before, script="So this plugin works great today. Subscribe for more.")
    assert "honestly" in text_of(result.words)
    assert "Subscribe" not in text_of(result.words)
    assert result.skipped == ["Subscribe", "for", "more."]
    assert_timing_preserved(before, result)


def test_paraphrase_is_not_overwritten():
    result = repair(say("this is really good"), script="this is very good")
    assert text_of(result.words) == "this is really good"
    assert result.skipped == ["very"]


def test_weak_match_needs_agreement_on_both_sides():
    anchored = repair(say("you feel own while"), script="you feel alone while")
    assert fixes_of(anchored) == [("own", "alone")]
    assert anchored.fixes[0].needs_review
    loose = repair(say("banana own kettle"), script="river alone mountain")
    assert fixes_of(loose) == []


def test_punctuation_numbers_and_sentence_case_are_silent():
    result = repair(say("well it costs fifteen dollars"), script="Well, it costs 15 dollars.")
    assert text_of(result.words) == "Well, it costs 15 dollars."
    assert result.fixes == []


def test_apostrophe_and_brand_casing_are_reported():
    result = repair(say("its built in typescript"), script="It's built in TypeScript")
    assert fixes_of(result) == [("its", "It's"), ("typescript", "TypeScript")]


def test_unrelated_script_changes_nothing():
    before = say("mix the flour with two eggs")
    result = repair(before, script="Quarterly shareholder briefing: revenue climbed again.")
    assert result.words == before
    assert result.fixes == []


@pytest.mark.parametrize("script", [None, "", "   ", "[music only]"])
def test_blank_script_is_a_no_op(script):
    before = say("hello there")
    assert repair(before, script=script).words == before


def test_empty_transcript():
    result = repair([], script="Anything")
    assert result.words == []
    assert result.fixes == []


def test_tokenize_drops_directions_and_dashes():
    assert tokenize_script("[B-ROLL: city] Hey\u2014you there - now") == [
        "Hey",
        "you",
        "there",
        "now",
    ]


@pytest.mark.parametrize("seed", range(40))
def test_random_corruption_never_breaks_timing(seed):
    rng = random.Random(seed)
    heard = []
    for token in SCRIPT.split() * 3:
        roll = rng.random()
        if roll < 0.1:
            continue
        if roll < 0.2:
            heard.append("".join(rng.sample(token, len(token))))
        elif roll < 0.3 and len(token) > 3:
            heard += [token[: len(token) // 2], token[len(token) // 2 :]]
        elif roll < 0.35 and heard:
            heard[-1] += token
        else:
            heard.append(token.lower())
    before = say(" ".join(heard))
    assert_timing_preserved(before, repair(before, script=" ".join([SCRIPT] * 3)))


def test_long_transcript_with_errors_is_recovered():
    script = " ".join(f"{SCRIPT} Part {i} covers topic{i * 7}." for i in range(40))
    heard = " ".join(f"{HEARD} part {i} covers topic{i * 7}" for i in range(40))
    result = repair(say(heard), script=script)
    assert text_of(result.words) == script
