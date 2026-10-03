"""Plain data types shared by every stage of the pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Word:
    """One spoken word. ``start`` and ``end`` are seconds."""

    text: str
    start: float
    end: float
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Fix:
    """One correction, addressed by its position in the repaired word list."""

    index: int
    count: int
    original: str
    replacement: str
    start: float
    end: float
    kind: str
    score: float
    source: list[Word] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return self.score < 0.5

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "needs_review": self.needs_review}
