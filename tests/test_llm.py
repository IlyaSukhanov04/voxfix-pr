import json

import pytest

from companion.llm import CHUNK, LLMClient, LLMError
from companion.repair import repair

from .helpers import assert_timing_preserved, fixes_of, say, text_of


def client(*replies, calls=None):
    queue = list(replies)

    def transport(url, headers, body):
        if calls is not None:
            calls.append((url, headers, body))
        content = queue.pop(0)
        return {"choices": [{"message": {"content": content}}]}

    return LLMClient(model="local", base_url="http://host/v1/", api_key="k", transport=transport)


def reply(**fixes):
    return json.dumps({"fixes": [{"i": int(k[1:]), "text": v} for k, v in fixes.items()]})


def test_proposals_are_applied_with_original_times_and_punctuation():
    before = say("the mic games, are fine")
    result = repair(before, llm=client(reply(_2="gains")))
    assert text_of(result.words) == "the mic gains, are fine"
    assert result.fixes[0].kind == "llm"
    assert [(w.start, w.end) for w in result.words] == [(w.start, w.end) for w in before]


def test_unrelated_rewrites_and_bad_indexes_are_dropped():
    before = say("this is a good shot")
    result = repair(before, llm=client(reply(_3="spectacular", _99="x", _4="", _0="one two th is")))
    assert result.words == before
    assert result.fixes == []


def test_locked_words_are_not_changed():
    result = repair(say("we film own"), script="We film own", llm=client(reply(_2="alone")))
    assert text_of(result.words) == "We film own"


def test_split_proposal_stays_inside_the_word():
    before = say("we use alot here")
    result = repair(before, llm=client("```json\n" + reply(_2="a lot") + "\n```"))
    assert fixes_of(result) == [("alot", "a lot")]
    assert_timing_preserved(before, result)


def test_request_shape_carries_no_timestamps():
    calls = []
    repair(say("hello there"), llm=client(reply(), calls=calls))
    ((url, headers, body),) = calls
    assert url == "http://host/v1/chat/completions"
    assert headers == {"Authorization": "Bearer k"}
    assert json.loads(body["messages"][1]["content"]) == [[0, "hello"], [1, "there"]]


def test_long_transcripts_are_sent_in_chunks():
    calls = []
    before = say(" ".join(["word"] * (CHUNK + 5)))
    result = repair(before, llm=client(reply(), reply(**{f"_{CHUNK}": "ward"}), calls=calls))
    assert len(calls) == 2
    assert result.words[CHUNK].text == "ward"


@pytest.mark.parametrize("content", ["no json", "{}", '{"fixes": 3}', "{broken}"])
def test_unusable_reply_is_an_error(content):
    with pytest.raises(LLMError):
        repair(say("hi"), llm=client(content))


def test_only_http_urls_are_allowed():
    with pytest.raises(LLMError, match="http"):
        repair(say("hi"), llm=LLMClient(model="m", base_url="file:///etc"))


def test_unreachable_endpoint_is_an_error():
    with pytest.raises(LLMError):
        repair(say("hi"), llm=LLMClient(model="m", base_url="http://127.0.0.1:9/v1"))


def test_api_key_is_not_shown_in_repr():
    assert "secret" not in repr(LLMClient(model="m", api_key="secret"))
