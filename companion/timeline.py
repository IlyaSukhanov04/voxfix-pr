"""Move word times from source media onto the edited sequence."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .models import Word


@dataclass(frozen=True)
class Clip:
    """A stretch of ``media_path`` as it sits on the sequence. All times are seconds."""

    media_path: str
    start: float
    end: float
    in_point: float
    out_point: float

    def __post_init__(self) -> None:
        if self.end <= self.start or self.out_point <= self.in_point:
            raise ValueError("a clip must have a positive duration")

    @property
    def speed(self) -> float:
        return (self.out_point - self.in_point) / (self.end - self.start)

    def to_sequence(self, media_time: float) -> float:
        clamped = min(max(media_time, self.in_point), self.out_point)
        return round(self.start + (clamped - self.in_point) / self.speed, 3)


def trim(clips: Iterable[Clip], start: float, end: float) -> list[Clip]:
    """Keep only what lies between the sequence in and out points."""
    kept = []
    for clip in clips:
        lo, hi = max(clip.start, start), min(clip.end, end)
        if hi > lo:
            kept.append(
                Clip(
                    clip.media_path,
                    lo,
                    hi,
                    clip.in_point + (lo - clip.start) * clip.speed,
                    clip.in_point + (hi - clip.start) * clip.speed,
                )
            )
    return kept


def media_ranges(clips: Iterable[Clip]) -> dict[str, tuple[float, float]]:
    """The widest in/out range used from each media file."""
    ranges: dict[str, tuple[float, float]] = {}
    for clip in clips:
        lo, hi = ranges.get(clip.media_path, (clip.in_point, clip.out_point))
        ranges[clip.media_path] = (min(lo, clip.in_point), max(hi, clip.out_point))
    return ranges


def to_sequence(clips: Iterable[Clip], transcripts: dict[str, list[Word]]) -> list[Word]:
    """Place each media file's words wherever its clips use them.

    A word belongs to a clip when its midpoint is inside, so a cut through a
    word keeps it on one side only. Words cut out of the edit disappear.
    """
    placed: list[Word] = []
    for clip in sorted(clips, key=lambda c: c.start):
        for word in transcripts.get(clip.media_path, ()):
            middle = (word.start + word.end) / 2
            if clip.in_point <= middle < clip.out_point:
                start, end = clip.to_sequence(word.start), clip.to_sequence(word.end)
                placed.append(Word(word.text, start, end, word.confidence))
    return placed
