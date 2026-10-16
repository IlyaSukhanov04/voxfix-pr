"""Turn repaired words into caption cues."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .models import Word
from .render import CaptionStyle, Frame, render_overlay
from .slots import ends_sentence
from .srt import Cue, write_srt

# Keep what carries meaning when spoken: $15, 50%, C++, C#, @name, &.
_STRIP = re.compile(r"^[^\w$@#&+\u20ac\u00a3]+|[^\w%+#\u00b0]+$")


@dataclass(frozen=True)
class CueOptions:
    words_per_cue: int = 1
    max_chars: int = 24
    strip_punctuation: bool = True
    uppercase: bool = False
    break_gap: float = 0.6
    bridge_gap: float = 0.0  # hold a caption over silences shorter than this

    def __post_init__(self) -> None:
        if self.words_per_cue < 1 or self.max_chars < 1:
            raise ValueError("words_per_cue and max_chars must be at least 1")
        if self.break_gap < 0 or self.bridge_gap < 0:
            raise ValueError("gaps cannot be negative")


def clean(text: str, options: CueOptions) -> str:
    if options.strip_punctuation:
        text = _STRIP.sub("", text)
    return text.upper() if options.uppercase else text


def build_cues(words: Sequence[Word], options: CueOptions | None = None) -> list[Cue]:
    """Group words into cues that start and end exactly on spoken word edges.

    Phrases break at the word limit, the width limit, the end of a sentence and
    any pause longer than ``break_gap``.
    """
    options = options or CueOptions()
    cues: list[Cue] = []
    texts: list[str] = []
    start = end = 0.0
    sentence_over = False

    def flush() -> None:
        if texts:
            cues.append(Cue(" ".join(texts), start, end))
            texts.clear()

    for word in words:
        text = clean(word.text, options)
        if not text:
            continue
        too_wide = len(" ".join([*texts, text])) > options.max_chars
        full = len(texts) >= options.words_per_cue
        if sentence_over or full or too_wide or word.start - end > options.break_gap:
            flush()
        if not texts:
            start = word.start
        texts.append(text)
        end = word.end
        sentence_over = ends_sentence(word.text)
    flush()

    if options.bridge_gap:
        cues = [
            Cue(c.text, c.start, n.start) if 0 < n.start - c.end <= options.bridge_gap else c
            for c, n in zip(cues, cues[1:])
        ] + cues[-1:]
    return cues


def export_srt(words: Sequence[Word], path: Path, options: CueOptions | None = None) -> list[Cue]:
    cues = build_cues(words, options)
    if not cues:
        raise ValueError("there are no words to caption")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(write_srt(cues).encode("utf-8"))
    return cues


def export_mov(
    words: Sequence[Word],
    path: Path,
    options: CueOptions | None = None,
    style: CaptionStyle | None = None,
    frame: Frame | None = None,
) -> float:
    """Render a transparent overlay and return the sequence time it must start at."""
    cues = build_cues(words, options)
    if not cues:
        raise ValueError("there are no words to caption")
    path.parent.mkdir(parents=True, exist_ok=True)
    return render_overlay(cues, path, style or CaptionStyle(), frame or Frame())
