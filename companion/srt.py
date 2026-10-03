"""SRT reading and writing."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .models import Word

_TIMING = re.compile(
    r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)
_TAG = re.compile(r"<[^>]+>|\{\\[^}]*\}")


@dataclass(frozen=True)
class Cue:
    text: str
    start: float
    end: float


def format_timestamp(seconds: float) -> str:
    """``3.5`` -> ``00:00:03,500``."""
    ms = max(0, round(seconds * 1000))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def write_srt(cues: Iterable[Cue]) -> str:
    blocks = [
        f"{i}\n{format_timestamp(c.start)} --> {format_timestamp(c.end)}\n{c.text}\n"
        for i, c in enumerate(cues, 1)
    ]
    return "\n".join(blocks)


def _seconds(hours: str, minutes: str, secs: str, frac: str) -> float:
    whole = int(hours) * 3600 + int(minutes) * 60 + int(secs)
    return round(whole + int(frac.ljust(3, "0")) / 1000, 3)


def parse_srt(text: str) -> list[Cue]:
    """Parse SRT text, ignoring styling tags, blank cues and cue numbers."""
    cues: list[Cue] = []
    timing: tuple[float, float] | None = None
    body: list[str] = []

    def flush() -> None:
        if timing is not None:
            joined = " ".join(_TAG.sub("", " ".join(body)).split())
            if joined:
                cues.append(Cue(joined, *timing))

    for line in text.lstrip("\ufeff").splitlines():
        match = _TIMING.search(line)
        if match:
            # The line above a timing row is that cue's number, not the previous cue's text.
            if body and body[-1].strip().isdigit():
                body.pop()
            flush()
            parts = match.groups()
            timing = (_seconds(*parts[:4]), _seconds(*parts[4:]))
            body = []
        else:
            body.append(line)
    flush()
    return cues


def cues_to_words(cues: Iterable[Cue]) -> list[Word]:
    """Split cues into words, sharing each cue's time by word length.

    A one-word cue keeps its exact times. Longer cues only have estimated times
    for the words inside them; the outer cue boundaries stay exact.
    """
    words: list[Word] = []
    for cue in cues:
        words.extend(split_span(cue.text.split(), cue.start, cue.end))
    return words


def split_span(texts: list[str], start: float, end: float) -> list[Word]:
    """Lay ``texts`` back to back over ``[start, end]`` in proportion to length."""
    if not texts:
        return []
    if len(texts) == 1:
        return [Word(texts[0], start, end)]
    total = sum(max(1, len(t)) for t in texts)
    edges = [start]
    seen = 0
    for text in texts[:-1]:
        seen += max(1, len(text))
        edge = round(start + (end - start) * seen / total, 3)
        edges.append(min(max(edge, start), end))
    edges.append(end)
    return [Word(t, edges[i], edges[i + 1]) for i, t in enumerate(texts)]
