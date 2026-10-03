from companion.srt import Cue, cues_to_words, format_timestamp, parse_srt, split_span, write_srt


def test_timestamp_rounds_to_milliseconds_and_carries():
    assert format_timestamp(0) == "00:00:00,000"
    assert format_timestamp(3661.2345) == "01:01:01,234"
    assert format_timestamp(59.9996) == "00:01:00,000"
    assert format_timestamp(-1) == "00:00:00,000"


def test_round_trip_keeps_text_and_times():
    cues = [Cue("own", 0.12, 0.48), Cue("whisper ex", 0.5, 1.007)]
    assert parse_srt(write_srt(cues)) == cues


def test_parse_handles_bom_crlf_tags_and_multiline():
    text = (
        "\ufeff1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>hello</i>\r\nthere\r\n\r\n"
        "2\r\n00:00:03.000 --> 00:00:04.000\r\n{\\an8}bye\r\n"
    )
    assert parse_srt(text) == [Cue("hello there", 1.0, 2.5), Cue("bye", 3.0, 4.0)]


def test_parse_keeps_numeric_caption_text():
    text = "1\n00:00:01,000 --> 00:00:02,000\n2026\n\n2\n00:00:02,000 --> 00:00:03,000\nok\n"
    assert [c.text for c in parse_srt(text)] == ["2026", "ok"]


def test_parse_ignores_garbage():
    assert parse_srt("") == []
    assert parse_srt("not a subtitle file") == []


def test_words_fill_cue_without_moving_its_edges():
    words = cues_to_words([Cue("a much longer cue", 2.0, 4.0)])
    assert [w.text for w in words] == ["a", "much", "longer", "cue"]
    assert words[0].start == 2.0
    assert words[-1].end == 4.0
    assert all(a.end == b.start for a, b in zip(words, words[1:]))


def test_split_span_single_word_is_exact():
    (word,) = split_span(["alone"], 1.23456, 1.98765)
    assert (word.start, word.end) == (1.23456, 1.98765)
    assert split_span([], 0, 1) == []
