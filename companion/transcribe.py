"""Pluggable transcription backends that all return word-level timings.

Heavy libraries are imported only when their backend runs, so the service
starts without a GPU or any speech package installed.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from .models import Word
from .srt import cues_to_words, parse_srt, split_span

DEMO_TRANSCRIPT = (
    "if you feel own while editing your not whisper ex nails the timing but premier pro "
    "still mangles brand names their easy to fix so let f f m peg handle the rest"
)


class TranscribeError(RuntimeError):
    """Transcription could not run, with a message fit to show in the panel."""


def mock_transcript(offset: float = 0.0, limit: float = float("inf")) -> list[Word]:
    """A fixed, deliberately garbled transcript for demos and tests."""
    words, clock = [], 0.4
    for token in DEMO_TRANSCRIPT.split():
        length = round(0.16 + 0.035 * len(token), 3)
        if clock + length > limit:
            break
        end = round(clock + length, 3)
        words.append(Word(token, round(offset + clock, 3), round(offset + end, 3), 0.9))
        clock = round(end + 0.05, 3)
    return words


def from_srt(path: Path) -> list[Word]:
    """Import an existing SRT, such as one exported from Premiere's Text panel."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="cp1252", errors="replace")
    except OSError as error:
        raise TranscribeError(f"cannot read {path}: {error.strerror}") from error
    words = cues_to_words(parse_srt(text))
    if not words:
        raise TranscribeError(f"{path.name} contains no subtitle cues")
    return words


def _collect(segments: Iterable[Any], get: Callable[[Any, str], Any], offset: float) -> list[Word]:
    """Flatten backend segments, tolerating words that arrive without times."""
    words: list[Word] = []
    for segment in segments:
        raw = list(get(segment, "words") or ())
        i = 0
        while i < len(raw):
            if get(raw[i], "start") is not None and get(raw[i], "end") is not None:
                start, end = float(get(raw[i], "start")), float(get(raw[i], "end"))
                text = str(get(raw[i], "word")).strip()
                if text:
                    words.append(
                        Word(text, _at(offset, start), _at(offset, end), _score(get, raw[i]))
                    )
                i += 1
                continue
            # WhisperX cannot time digits and symbols: fit the run between its neighbours.
            run = i
            while run < len(raw) and get(raw[run], "start") is None:
                run += 1
            before = words[-1].end if i and words else _at(offset, float(get(segment, "start")))
            after = _at(
                offset, float(get(raw[run] if run < len(raw) else segment, _edge(run, raw)))
            )
            texts = [str(get(w, "word")).strip() for w in raw[i:run]]
            words.extend(split_span([t for t in texts if t], before, max(before, after)))
            i = run
    return words


def _edge(run: int, raw: list[Any]) -> str:
    return "start" if run < len(raw) else "end"


def _at(offset: float, seconds: float) -> float:
    return round(offset + seconds, 3)


def _score(get: Callable[[Any, str], Any], word: Any) -> float | None:
    for key in ("probability", "score"):
        value = get(word, key)
        if value is not None:
            return round(float(value), 3)
    return None


def _from_attr(item: Any, key: str) -> Any:
    return getattr(item, key, None)


def _from_key(item: Any, key: str) -> Any:
    return item.get(key)


def extract_audio(media: Path, target: Path, start: float, end: float) -> None:
    """Write the used range of ``media`` as the 16 kHz mono WAV speech models expect."""
    if not media.is_file():
        raise TranscribeError(f"media file not found: {media}")
    if shutil.which("ffmpeg") is None:
        raise TranscribeError("FFmpeg is not on PATH")
    command = ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(media)]
    command += ["-t", f"{end - start:.3f}", "-vn", "-ac", "1", "-ar", "16000", str(target)]
    done = subprocess.run(command, capture_output=True, text=True, errors="replace")
    if done.returncode != 0:
        detail = (done.stderr.strip().splitlines() or ["unknown error"])[-1]
        raise TranscribeError(f"FFmpeg could not read the audio: {detail}")


@lru_cache(maxsize=1)
def _whisper_model(name: str) -> Any:
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="auto", compute_type="auto")


def _run_faster_whisper(
    audio: Path, offset: float, model: str, language: str | None, prompt: str | None
) -> list[Word]:
    segments, _ = _whisper_model(model).transcribe(
        str(audio), language=language, word_timestamps=True, vad_filter=True, initial_prompt=prompt
    )
    return _collect(segments, _from_attr, offset)


def _run_whisperx(
    audio: Path, offset: float, model: str, language: str | None, prompt: str | None
) -> list[Word]:
    import torch
    import whisperx

    device = "cuda" if torch.cuda.is_available() else "cpu"
    compute = "float16" if device == "cuda" else "int8"
    options = {"initial_prompt": prompt} if prompt else None
    asr = whisperx.load_model(
        model, device, compute_type=compute, language=language, asr_options=options
    )
    samples = whisperx.load_audio(str(audio))
    result = asr.transcribe(samples, batch_size=8)
    aligner, metadata = whisperx.load_align_model(language_code=result["language"], device=device)
    aligned = whisperx.align(result["segments"], aligner, metadata, samples, device)
    return _collect(aligned["segments"], _from_key, offset)


_SPEECH_BACKENDS = {
    "faster-whisper": ("faster_whisper", _run_faster_whisper),
    "whisperx": ("whisperx", _run_whisperx),
}


def available_backends() -> dict[str, bool]:
    """Every backend name and whether it can run on this machine."""
    speech = {name: find_spec(module) is not None for name, (module, _) in _SPEECH_BACKENDS.items()}
    return {**speech, "mock": True}


def transcribe(
    media: Path,
    start: float,
    end: float,
    *,
    backend: str = "mock",
    model: str = "small",
    language: str | None = None,
    prompt: str | None = None,
) -> list[Word]:
    """Transcribe ``media`` between two media times and return media-time words."""
    if backend == "mock":
        return mock_transcript(offset=start, limit=end - start)
    if backend not in _SPEECH_BACKENDS:
        raise TranscribeError(f"unknown backend: {backend}")
    module, run = _SPEECH_BACKENDS[backend]
    if find_spec(module) is None:
        raise TranscribeError(f"{backend} is not installed; run: pip install {backend}")
    with tempfile.TemporaryDirectory(prefix="voxfix-") as folder:
        audio = Path(folder) / "audio.wav"
        extract_audio(media, audio, start, end)
        return run(audio, start, model, language, prompt)
