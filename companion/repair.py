"""Repair misheard words without moving a single timestamp.

Stages run from most to least certain: reference script, glossary, homophone
rules, then an optional language model. A word settled by one stage is locked
for the rest.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .align import Group, align, normalize, similarity
from .glossary import Glossary
from .homophones import apply_homophones
from .llm import LLMClient, apply_llm
from .models import Fix, Word
from .slots import Slot, ends_sentence, split_edges

ACCEPT_ALONE = 0.5
ACCEPT_ANCHORED = 0.3
SOLID = 0.6

_DIRECTIONS = re.compile(r"\[[^\]]*\]")
_DASHES = re.compile(r"[\u2013\u2014]|--+")


@dataclass
class RepairResult:
    words: list[Word]
    fixes: list[Fix]
    skipped: list[str] = field(default_factory=list)


def repair(
    words: Sequence[Word],
    *,
    script: str | None = None,
    glossary: Glossary | None = None,
    homophones: bool = False,
    llm: LLMClient | None = None,
) -> RepairResult:
    """Return corrected words plus a record of every visible change."""
    slots = [Slot.of(w) for w in words]
    skipped: list[str] = []
    if script and script.strip():
        slots, skipped = apply_script(slots, script)
    if glossary is not None:
        slots = glossary.apply(slots)
    if homophones:
        apply_homophones(slots)
    if llm is not None:
        apply_llm(slots, llm)
    return _collect(slots, skipped)


def tokenize_script(script: str) -> list[str]:
    """Split a script into words, dropping ``[stage directions]`` and lone punctuation."""
    text = _DASHES.sub(" ", _DIRECTIONS.sub(" ", script))
    return [t for t in text.split() if any(ch.isalnum() for ch in t)]


def apply_script(slots: list[Slot], script: str) -> tuple[list[Slot], list[str]]:
    """Rewrite heard words to match the script they line up with.

    Ad-libs stay as heard and lines the speaker skipped are reported, not added.
    """
    heard = [w for s in slots for w in s.words]
    written = tokenize_script(script)
    groups = align([w.text for w in heard], written)

    out: list[Slot] = []
    skipped: list[str] = []
    for i, group in enumerate(groups):
        source = heard[group.a0 : group.a1]
        texts = written[group.b0 : group.b1]
        if not _trusted(groups, i):
            out += [Slot.of(w) for w in source]
            skipped += texts
            continue
        slot = Slot(source, source)
        sentence_start = group.b0 == 0 or ends_sentence(written[group.b0 - 1])
        kind = "script" if _is_visible(slot.text, texts, sentence_start) else None
        slot.replace(texts, kind, group.score)
        out.append(slot)
    return out, skipped


def _trusted(groups: Sequence[Group], i: int) -> bool:
    """Accept weak matches only when the words on both sides line up firmly."""
    group = groups[i]
    if not group.paired:
        return False
    if group.score >= ACCEPT_ALONE:
        return True
    around = [groups[j] for j in (i - 1, i + 1) if 0 <= j < len(groups)]
    return (
        group.score >= ACCEPT_ANCHORED
        and bool(around)
        and all(g.paired and g.score >= SOLID for g in around)
    )


def _is_visible(heard: str, texts: Sequence[str], sentence_start: bool) -> bool:
    """Punctuation, number style and sentence capitals are adopted silently."""
    before = split_edges(heard)[1].replace("\u2019", "'")
    after = split_edges(" ".join(texts))[1].replace("\u2019", "'")
    if before == after:
        return False
    if before.lower() != after.lower():
        joined = "".join(normalize(t) for t in texts)
        spelled_number = joined != normalize(heard) and similarity(normalize(heard), joined) == 1.0
        return not spelled_number
    if sentence_start and before[1:] == after[1:]:
        return False
    # A heard capital is usually a sentence guess; a written one is deliberate.
    return any(ch.isupper() for ch in after)


def _collect(slots: Sequence[Slot], skipped: list[str]) -> RepairResult:
    words: list[Word] = []
    fixes: list[Fix] = []
    for slot in slots:
        if slot.kind is not None:
            fixes.append(
                Fix(
                    index=len(words),
                    count=len(slot.words),
                    original=" ".join(w.text for w in slot.source),
                    replacement=slot.text,
                    start=slot.source[0].start,
                    end=slot.source[-1].end,
                    kind=slot.kind,
                    score=round(slot.score, 3),
                    source=list(slot.source),
                )
            )
        words += slot.words
    return RepairResult(words, fixes, skipped)
