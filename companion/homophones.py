"""Context rules for sound-alike words.

Each rule names the neighbours that make a spelling wrong, so ``your`` changes
before ``going`` but not before ``video``. Rules prefer silence over guessing.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .slots import Slot, match_case, neighbour, split_edges

RULES_PATH = Path(__file__).parent / "data" / "homophones.json"
SCORE = 0.75
SENTENCE_START = "^"
_CONTEXT_KEYS = ("prev", "next", "next2", "not_prev", "not_next")


@dataclass(frozen=True)
class Rule:
    wrong: str
    right: str
    prev: frozenset[str]
    next: frozenset[str]
    next2: frozenset[str]
    not_prev: frozenset[str]
    not_next: frozenset[str]

    def fits(self, before: str, after: str | None, after2: str | None) -> bool:
        if self.prev and before not in self.prev:
            return False
        if self.next and after not in self.next:
            return False
        if self.next2 and after2 not in self.next2:
            return False
        return before not in self.not_prev and after not in self.not_next


@lru_cache(maxsize=1)
def load_rules() -> dict[str, tuple[Rule, ...]]:
    data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    rules: dict[str, tuple[Rule, ...]] = {}
    for item in data["rules"]:
        rule = Rule(
            item["from"],
            item["to"],
            *(frozenset(item.get(key, ())) for key in _CONTEXT_KEYS),
        )
        rules[rule.wrong] = (*rules.get(rule.wrong, ()), rule)
    return rules


def apply_homophones(slots: Sequence[Slot]) -> None:
    """Fix sound-alikes in place, reading left to right so earlier fixes give context."""
    rules = load_rules()
    for i, slot in enumerate(slots):
        if slot.locked:
            continue
        lead, core, trail = split_edges(slot.text)
        candidates = rules.get(core.lower().replace("\u2019", "'"), ())
        if not candidates:
            continue
        before = neighbour(slots, i, -1) or SENTENCE_START
        after = neighbour(slots, i, 1)
        after2 = neighbour(slots, i + 1, 1) if after else None
        for rule in candidates:
            if rule.fits(before, after, after2):
                fixed = lead + match_case(core, rule.right) + trail
                slot.replace(fixed.split(), "homophone", SCORE)
                break
