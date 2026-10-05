"""Brand and jargon repair from a user-editable ``glossary.json``."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .align import normalize
from .slots import Slot, split_edges

DEFAULT_PATH = Path(__file__).parent / "data" / "glossary.json"
CONTEXT_WINDOW = 12
CONTEXT_SCORE = 0.7


class GlossaryError(ValueError):
    """The glossary data does not have the expected shape."""


@dataclass(frozen=True)
class _Entry:
    term: str
    context: frozenset[str]


class Glossary:
    """Looks up heard phrases by their letters, so ``type script`` finds ``typescript``."""

    def __init__(self, terms: Sequence[dict[str, Any]]) -> None:
        self._entries: dict[str, list[_Entry]] = {}
        self._longest = 1
        for item in terms:
            term, aliases, context = _validate(item)
            entry = _Entry(term, frozenset(normalize(c) for c in context))
            for phrase in (term, *aliases):
                if entry.context and phrase == term and phrase not in aliases:
                    continue
                key = _key(phrase)
                if not key:
                    raise GlossaryError(f"{term!r} has an alias with no letters: {phrase!r}")
                self._entries.setdefault(key, []).append(entry)
                self._longest = max(self._longest, len(phrase.split()))
        for entries in self._entries.values():
            entries.sort(key=lambda e: not e.context)  # contextual meaning wins when it applies

    @classmethod
    def from_data(cls, data: Any) -> Glossary:
        if not isinstance(data, dict) or not isinstance(data.get("terms"), list):
            raise GlossaryError('expected an object with a "terms" list')
        return cls(data["terms"])

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> Glossary:
        try:
            return cls.from_data(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError as error:
            raise GlossaryError(f"{path.name} is not valid JSON: {error}") from error

    def apply(self, slots: list[Slot]) -> list[Slot]:
        """Replace glossary phrases in unlocked slots, longest phrase first."""
        nearby = [normalize(s.text) for s in slots]
        out: list[Slot] = []
        i = 0
        while i < len(slots):
            for size in range(min(self._longest + 1, len(slots) - i), 0, -1):
                merged = self._match(slots, i, size, nearby)
                if merged is not None:
                    out.append(merged)
                    i += size
                    break
            else:
                out.append(slots[i])
                i += 1
        return out

    def _match(self, slots: list[Slot], i: int, size: int, nearby: list[str]) -> Slot | None:
        window = slots[i : i + size]
        if any(s.locked for s in window):
            return None
        texts = [s.text for s in window]
        # "I used premier. Pro editors..." must not become a product name.
        if any(split_edges(t)[2] for t in texts[:-1]):
            return None
        lead = split_edges(texts[0])[0]
        _, last_core, trail = split_edges(texts[-1])
        if last_core.lower().replace("\u2019", "'").endswith("'s"):
            trail, last_core = last_core[-2:] + trail, last_core[:-2]
        key = "".join(normalize(t) for t in texts[:-1]) + normalize(last_core)

        for entry in self._entries.get(key, ()):
            if entry.context:
                around = nearby[max(0, i - CONTEXT_WINDOW) : i + size + CONTEXT_WINDOW]
                if not entry.context.intersection(around):
                    continue
            replacement = (lead + entry.term + trail).split()
            source = [w for s in window for w in s.source]
            slot = Slot(source, source)
            changed = replacement != " ".join(texts).split()
            score = CONTEXT_SCORE if entry.context else 1.0
            slot.replace(replacement, "glossary" if changed else None, score)
            return slot
        return None


def _key(phrase: str) -> str:
    return "".join(normalize(t) for t in phrase.split())


def _validate(item: Any) -> tuple[str, list[str], list[str]]:
    if not isinstance(item, dict) or not isinstance(item.get("term"), str):
        raise GlossaryError('every glossary entry needs a "term" string')
    lists = []
    for name in ("aliases", "context"):
        value = item.get(name, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise GlossaryError(f"{name!r} of {item['term']!r} must be a list of strings")
        lists.append(value)
    return item["term"].strip(), lists[0], lists[1]
