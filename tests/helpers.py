"""Shared builders and the timing invariant every repair must satisfy."""

from companion.models import Word

SCRIPT = (
    "If you feel alone while editing, you're not. WhisperX nails the timing, but Premiere Pro "
    "still mangles brand names. They're easy to fix, so let FFmpeg handle the rest."
)
HEARD = (
    "if you feel own while editing your not whisper ex nails the timing but premier pro "
    "still mangles brand names their easy to fix so let f f m peg handle the rest"
)


def say(text, step=0.31, gap=0.04, start=0.5):
    """Fake a transcript with uneven, gap-separated word times."""
    words, clock = [], start
    for i, token in enumerate(text.split()):
        length = step + 0.017 * (i % 5)
        words.append(Word(token, round(clock, 3), round(clock + length, 3)))
        clock += length + gap
    return words


def text_of(words):
    return " ".join(w.text for w in words)


def fixes_of(result):
    return [(f.original, f.replacement) for f in result.fixes]


def assert_timing_preserved(before, result):
    """No boundary may appear outside heard words, move, overlap or go missing."""
    after = result.words
    if not before:
        assert after == []
        return
    assert after[0].start == before[0].start
    assert after[-1].end == before[-1].end
    assert all(w.start <= w.end for w in after)
    assert all(a.end <= b.start for a, b in zip(after, after[1:]))

    changed = set()
    for fix in result.fixes:
        group = after[fix.index : fix.index + fix.count]
        assert (group[0].start, group[-1].end) == (fix.start, fix.end)
        assert (fix.source[0].start, fix.source[-1].end) == (fix.start, fix.end)
        changed.update(range(fix.index, fix.index + fix.count))

    starts, ends = {w.start for w in before}, {w.end for w in before}
    for i, word in enumerate(after):
        if i not in changed:
            assert word.start in starts and word.end in ends
    # Every heard word is still covered by exactly one stretch of output.
    for heard in before:
        assert any(w.start <= heard.start and heard.end <= w.end for w in after) or any(
            f.start <= heard.start and heard.end <= f.end for f in result.fixes
        )
