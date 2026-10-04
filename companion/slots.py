"""Editable transcript positions that remember what was originally heard."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .align import normalize, retime
from .models import Word

_EDGES = re.compile(r"^([^\w+#]*)(.*?)([^\w+#]*)$", re.DOTALL)
_SENTENCE_END = re.compile(r"[.!?\u2026][\"'\u201d\u2019)\]]*$")


@dataclass
class Slot:
    """A run of heard words and the words that currently stand in for them.

    ``kind`` is set only when the change is worth showing to the editor.
    ``locked`` slots are settled and later stages must not touch them.
    """

    source: list[Word]
    words: list[Word]
    kind: str | None = None
    score: float = 1.0
    locked: bool = False

    @classmethod
    def of(cls, word: Word) -> Slot:
        return cls([word], [word])

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    def replace(self, texts: Sequence[str], kind: str | None, score: float) -> None:
        self.words = retime(self.source, texts)
        self.kind, self.score, self.locked = kind, score, True


def split_edges(text: str) -> tuple[str, str, str]:
    """``"(their,"`` -> ``("(", "their", ",")``."""
    match = _EDGES.match(text)
    assert match is not None  # the pattern accepts every string
    return match.group(1), match.group(2), match.group(3)


def ends_sentence(text: str) -> bool:
    return bool(_SENTENCE_END.search(text))


def match_case(original: str, replacement: str) -> str:
    """Carry sentence capitals over to a lowercase replacement."""
    core = split_edges(original)[1]
    if len(core) > 1 and core.isupper():
        return replacement.upper()
    if core[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def neighbour(slots: Sequence[Slot], index: int, step: int) -> str | None:
    """Normalized adjacent word, or ``None`` across a sentence break or the ends."""
    other = index + step
    if not 0 <= other < len(slots):
        return None
    left = slots[min(index, other)]
    if ends_sentence(left.words[-1].text):
        return None
    word = slots[other].words[0 if step > 0 else -1]
    return normalize(word.text)
