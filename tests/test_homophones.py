import pytest

from companion.align import normalize
from companion.glossary import Glossary
from companion.homophones import load_rules
from companion.repair import repair

from .helpers import HEARD, assert_timing_preserved, fixes_of, say, text_of


def fix(text):
    before = say(text)
    result = repair(before, homophones=True)
    assert_timing_preserved(before, result)
    return text_of(result.words)


@pytest.mark.parametrize(
    ("heard", "expected"),
    [
        ("their going to love it", "they're going to love it"),
        ("Their going to love it", "They're going to love it"),
        ("their is a bug", "there is a bug"),
        ("your not own", "you're not own"),
        ("i was home own.", "i was home alone."),
        ("if you feel own while editing", "if you feel alone while editing"),
        ("its a trap", "it's a trap"),
        ("this is better then that", "this is better than that"),
        ("that is way to loud", "that is way too loud"),
        ("you should of saved", "you should have saved"),
        ("add the affect here", "add the effect here"),
        ("there making a plugin", "they're making a plugin"),
        ("their free to use", "they're free to use"),
        ("can you here me", "can you hear me"),
        ("the hole thing broke", "the whole thing broke"),
        ("i use alot of tape", "i use a lot of tape"),
        ("lets right code", "lets write code"),
    ],
)
def test_wrong_spelling_is_fixed(heard, expected):
    assert fix(heard) == expected


@pytest.mark.parametrize(
    "text",
    [
        "their video looks great",
        "your video looks great",
        "its shadow moved",
        "and then we export",
        "talk to many people",
        "do not own a car",
        "you feel your own voice",
        "leave own goals out",
        "a loose screw",
        "would of course work",
        "sit over there using headphones",
        "the weather is nice",
        "turn right here",
        "I said better. Then we left",
        "their free plan is enough",
        "your right hand",
        "add your still frame",
        "how does this affect quality",
        "the video affects retention",
        "the goal is to slow down",
        "the guys there making videos",
        "the screw is not loose",
    ],
)
def test_correct_spelling_is_left_alone(text):
    assert fix(text) == text


def test_repair_without_script_catches_the_demo_errors():
    before = say(HEARD)
    result = repair(before, glossary=Glossary.load(), homophones=True)
    assert fixes_of(result) == [
        ("own", "alone"),
        ("your", "you're"),
        ("whisper ex", "WhisperX"),
        ("premier pro", "Premiere Pro"),
        ("their", "they're"),
        ("f f m peg", "FFmpeg"),
    ]
    assert_timing_preserved(before, result)


def test_script_choice_wins_over_rules():
    result = repair(say("their going"), script="their going", homophones=True)
    assert text_of(result.words) == "their going"


def test_rule_context_is_written_in_normalized_form():
    for rules in load_rules().values():
        for rule in rules:
            for word in rule.prev | rule.next | rule.next2 | rule.not_prev | rule.not_next:
                assert word == "^" or word == normalize(word), f"{rule.wrong}: {word}"
