"""Word similarity, sequence alignment and timing transfer.

Everything here answers one question: which heard words correspond to which
written words? Nothing in this module invents a timestamp; new word boundaries
are only ever placed inside a span the transcriber already reported.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import combinations

from .models import Word
from .srt import split_span

MAX_SPAN = 4  # "f f m peg" -> "FFmpeg"
GAP_COST = 0.8
SPAN_COST = 0.1
MIN_SPAN_SIMILARITY = 0.6
MAX_CELLS = 60_000  # a 245-word gap with no shared phrase is not the same script

_ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()
_NUMBERS = {w: str(i) for i, w in enumerate(_ONES)}
_NUMBERS.update(
    {
        w: str(n * 10)
        for n, w in enumerate("thirty forty fifty sixty seventy eighty ninety".split(), 3)
    }
)

# Order matters: digraphs first, then single letters.
_SOUNDS = [
    (re.compile(p), r)
    for p, r in (
        (r"^kn", "n"),
        (r"^wr", "r"),
        (r"ph", "f"),
        (r"gh", ""),
        (r"ck", "k"),
        (r"sch|sh|ch", "S"),
        (r"th", "T"),
        (r"dg", "j"),
        (r"c(?=[eiy])", "s"),
        (r"[cq]", "k"),
        (r"x", "ks"),
        (r"z", "s"),
        (r"v", "f"),
        (r"[aeiouywh]", ""),
        (r"(.)\1+", r"\1"),
    )
]


@lru_cache(maxsize=65536)
def normalize(text: str) -> str:
    """Lowercase and drop punctuation: ``"They're,"`` -> ``theyre``."""
    return "".join(ch for ch in text.lower() if ch.isalnum() or ch in "+#")


def levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]


def _ratio(a: str, b: str) -> float:
    longest = max(len(a), len(b))
    return 1.0 if longest == 0 else 1.0 - levenshtein(a, b) / longest


@lru_cache(maxsize=65536)
def sound_key(norm: str) -> str:
    """Rough consonant skeleton, so ``own`` and ``alone`` still share a sound."""
    for pattern, repl in _SOUNDS:
        norm = pattern.sub(repl, norm)
    return norm


@lru_cache(maxsize=262144)
def similarity(a: str, b: str) -> float:
    """How likely two normalized words are the same spoken word, from 0 to 1."""
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    if _NUMBERS.get(a, a) == _NUMBERS.get(b, b):
        return 1.0
    spelling = _ratio(a, b)
    key_a, key_b = sound_key(a), sound_key(b)
    if not key_a or not key_b:
        return spelling if key_a == key_b else spelling / 2
    return (spelling + _ratio(key_a, key_b)) / 2


@dataclass(frozen=True)
class Group:
    """Heard words ``[a0:a1]`` line up with written words ``[b0:b1]``.

    An empty heard side is a line the speaker skipped. An empty written side is
    something the speaker ad-libbed.
    """

    a0: int
    a1: int
    b0: int
    b1: int
    score: float

    @property
    def paired(self) -> bool:
        return self.a1 > self.a0 and self.b1 > self.b0


def align(heard: Sequence[str], written: Sequence[str]) -> list[Group]:
    """Align two word lists, allowing one word to match up to ``MAX_SPAN`` words."""
    a = [normalize(t) for t in heard]
    b = [normalize(t) for t in written]
    return _align_region(a, b, 0, len(a), 0, len(b), min_block=3)


def _align_region(
    a: list[str], b: list[str], a0: int, a1: int, b0: int, b1: int, min_block: int
) -> list[Group]:
    """Pin long exact runs first, then solve the gaps between them exactly."""
    if a0 == a1 or b0 == b1:
        return _unmatched(a0, a1, b0, b1)
    if min_block == 0:
        if (a1 - a0) * (b1 - b0) > MAX_CELLS:
            return _unmatched(a0, a1, b0, b1)  # nothing in common: probably the wrong script
        return _align_gap(a, b, a0, a1, b0, b1)

    groups: list[Group] = []
    i, j = a0, b0
    matcher = SequenceMatcher(None, a[a0:a1], b[b0:b1], autojunk=False)
    for block in matcher.get_matching_blocks():
        start_a, start_b = a0 + block.a, b0 + block.b
        if 0 < block.size < min_block:
            continue
        gap_cells = (start_a - i) * (start_b - j)
        next_block = min_block - 1 if gap_cells > MAX_CELLS else 0
        groups += _align_region(a, b, i, start_a, j, start_b, next_block)
        groups += [
            Group(start_a + k, start_a + k + 1, start_b + k, start_b + k + 1, 1.0)
            for k in range(block.size)
        ]
        i, j = start_a + block.size, start_b + block.size
    return groups


def _unmatched(a0: int, a1: int, b0: int, b1: int) -> list[Group]:
    groups = [Group(i, i + 1, b0, b0, 0.0) for i in range(a0, a1)]
    return groups + [Group(a1, a1, j, j + 1, 0.0) for j in range(b0, b1)]


def _align_gap(a: list[str], b: list[str], a0: int, a1: int, b0: int, b1: int) -> list[Group]:
    n, m = a1 - a0, b1 - b0
    cost = [[0.0] * (m + 1) for _ in range(n + 1)]
    step = [[(0, 0, 0.0)] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        cost[i][0], step[i][0] = i * GAP_COST, (1, 0, 0.0)
    for j in range(1, m + 1):
        cost[0][j], step[0][j] = j * GAP_COST, (0, 1, 0.0)

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            ai, bj = a0 + i, b0 + j
            score = similarity(a[ai - 1], b[bj - 1])
            best = cost[i - 1][j - 1] + 2 * (1 - score)
            move = (1, 1, score)
            for candidate, m_step in (
                (cost[i - 1][j] + GAP_COST, (1, 0, 0.0)),
                (cost[i][j - 1] + GAP_COST, (0, 1, 0.0)),
            ):
                if candidate < best:
                    best, move = candidate, m_step
            if score < 1.0:
                for k in range(2, MAX_SPAN + 1):
                    if i >= k:
                        s = _span_similarity(a, ai - k, ai, b[bj - 1])
                        c = cost[i - k][j - 1] + 2 * (1 - s) + SPAN_COST
                        if s >= MIN_SPAN_SIMILARITY and c < best:
                            best, move = c, (k, 1, s)
                    if j >= k:
                        s = _span_similarity(b, bj - k, bj, a[ai - 1])
                        c = cost[i - 1][j - k] + 2 * (1 - s) + SPAN_COST
                        if s >= MIN_SPAN_SIMILARITY and c < best:
                            best, move = c, (1, k, s)
            cost[i][j], step[i][j] = best, move

    groups: list[Group] = []
    i, j = n, m
    while i or j:
        da, db, score = step[i][j]
        groups.append(Group(a0 + i - da, a0 + i, b0 + j - db, b0 + j, score))
        i, j = i - da, j - db
    return groups[::-1]


def _span_similarity(words: list[str], lo: int, hi: int, single: str) -> float:
    length = sum(len(w) for w in words[lo:hi])
    if length > 2 * len(single) + 2 or 2 * length + 2 < len(single):
        return 0.0
    return similarity("".join(words[lo:hi]), single)


def _partitions(items: int, parts: int):
    for cuts in combinations(range(1, items), parts - 1):
        yield (0, *cuts, items)


def retime(source: Sequence[Word], texts: Sequence[str]) -> list[Word]:
    """Give ``texts`` the timing of ``source``.

    Equal counts map one to one. Otherwise neighbours are grouped by best match:
    merged words keep the outer times of the group, and split words divide the
    time of the single word they came from. The outer span never moves.
    """
    n, m = len(source), len(texts)
    if not n or not m:
        return []
    many, few = (n, m) if n >= m else (m, n)
    many_norm = [normalize(w.text) for w in source] if n >= m else [normalize(t) for t in texts]
    few_norm = [normalize(t) for t in texts] if n >= m else [normalize(w.text) for w in source]
    edges = max(
        _partitions(many, few),
        key=lambda e: sum(
            similarity("".join(many_norm[e[i] : e[i + 1]]), few_norm[i]) for i in range(few)
        ),
    )

    out: list[Word] = []
    for i in range(few):
        lo, hi = edges[i], edges[i + 1]
        if n >= m:
            chunk = source[lo:hi]
            known = [w.confidence for w in chunk if w.confidence is not None]
            out.append(Word(texts[i], chunk[0].start, chunk[-1].end, min(known) if known else None))
        else:
            word = source[i]
            out += [
                Word(w.text, w.start, w.end, word.confidence)
                for w in split_span(list(texts[lo:hi]), word.start, word.end)
            ]
    return out
