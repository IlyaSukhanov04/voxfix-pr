"""HTTP bridge between the Premiere panel and the repair engine.

The service listens on localhost only. Because any website can send requests to
localhost, every route except ``/health`` needs the token from
``~/.voxfix/token``, which the panel reads through Premiere.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, FiniteFloat, model_validator

from . import __version__
from .captions import CueOptions, export_mov, export_srt
from .glossary import DEFAULT_PATH, Glossary, GlossaryError
from .llm import LLMClient, LLMError
from .models import Word
from .render import CaptionStyle, Frame, RenderError
from .repair import repair
from .srt import write_srt
from .timeline import Clip, media_ranges, to_sequence, trim
from .transcribe import (
    TranscribeError,
    available_backends,
    from_srt,
    mock_transcript,
    transcribe,
)

PORT = 47890
DATA_DIR = Path.home() / ".voxfix"
PANEL_DIR = Path(__file__).resolve().parent.parent / "cep-panel" / "panel"

# Pydantic evaluates annotations at runtime, so Python 3.9 needs Optional here.
# ruff: noqa: UP007, UP045


class WordIn(BaseModel):
    text: str
    start: FiniteFloat = Field(ge=0)
    end: FiniteFloat = Field(ge=0)
    confidence: Optional[float] = None

    @model_validator(mode="after")
    def _forward(self) -> WordIn:
        if self.end < self.start:
            raise ValueError("a word cannot end before it starts")
        return self


class ClipIn(BaseModel):
    media_path: str
    start: FiniteFloat
    end: FiniteFloat
    in_point: FiniteFloat
    out_point: FiniteFloat


class TranscribeIn(BaseModel):
    backend: str = "mock"
    clips: list[ClipIn] = []
    range_start: Optional[FiniteFloat] = None
    range_end: Optional[FiniteFloat] = None
    srt_path: Optional[str] = None
    model: str = "small"
    language: Optional[str] = None
    prompt: Optional[str] = None


class LLMIn(BaseModel):
    model: str
    base_url: str = "http://localhost:11434/v1"
    api_key: str = Field(default="", repr=False)


class RepairIn(BaseModel):
    words: list[WordIn]
    script: Optional[str] = None
    glossary: bool = True
    homophones: bool = True
    llm: Optional[LLMIn] = None


class CueOptionsIn(BaseModel):
    words_per_cue: int = Field(default=1, le=20)
    max_chars: int = Field(default=24, le=200)
    strip_punctuation: bool = True
    uppercase: bool = False
    break_gap: FiniteFloat = 0.6
    bridge_gap: FiniteFloat = 0.0


class StyleIn(BaseModel):
    font: Optional[str] = None
    size: FiniteFloat = 0.11
    color: str = "#ffffff"
    outline_color: str = "#000000"
    outline: FiniteFloat = 0.09
    position: FiniteFloat = 0.72
    max_width: FiniteFloat = 0.86
    animate: bool = True


class FrameIn(BaseModel):
    width: int = 1920
    height: int = 1080
    fps: FiniteFloat = 30.0


class CaptionsIn(BaseModel):
    words: list[WordIn]
    options: CueOptionsIn = CueOptionsIn()
    name: str = "captions"
    out_dir: Optional[str] = None


class OverlayIn(CaptionsIn):
    style: StyleIn = StyleIn()
    frame: FrameIn = FrameIn()


def load_token(data_dir: Path) -> str:
    """Read the shared token, creating it on first run."""
    path = data_dir / "token"
    if path.is_file():
        token = path.read_text(encoding="ascii").strip()
        if token:
            return token
    data_dir.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    token = secrets.token_urlsafe(24)
    path.write_text(token, encoding="ascii")
    return token


def create_app(data_dir: Path = DATA_DIR, panel_dir: Path = PANEL_DIR) -> FastAPI:
    token = load_token(data_dir)
    user_glossary = data_dir / "glossary.json"

    def authorize(x_voxfix_token: str = Header(default="")) -> None:
        if not secrets.compare_digest(x_voxfix_token.encode(), token.encode()):
            raise HTTPException(401, "missing or wrong VoxFix token")

    app = FastAPI(title="VoxFix companion", version=__version__, docs_url=None, redoc_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["null", "file://"],  # how a CEP panel's local page identifies itself
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "X-Voxfix-Token"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    def fail(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=400)

    for kind in (TranscribeError, RenderError, ValueError, OSError):
        app.add_exception_handler(kind, fail)

    protected: dict[str, Any] = {"dependencies": [Depends(authorize)]}

    def glossary_path() -> Path:
        return user_glossary if user_glossary.is_file() else DEFAULT_PATH

    def output_path(request: CaptionsIn, suffix: str) -> Path:
        """A fresh name each time: Premiere keeps imported files open on Windows."""
        folder = Path(request.out_dir) if request.out_dir else data_dir / "exports"
        if not folder.is_absolute():
            raise ValueError("out_dir must be an absolute path")
        stem = re.sub(r"[^\w.-]+", "-", request.name).strip("-.")[:80] or "captions"
        base = f"{stem}-{datetime.now():%Y%m%d-%H%M%S}"
        path, n = folder / f"{base}{suffix}", 2
        while path.exists():
            path, n = folder / f"{base}-{n}{suffix}", n + 1
        return path

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "version": __version__,
            "backends": available_backends(),
            "ffmpeg": shutil.which("ffmpeg") is not None,
        }

    @app.post("/transcribe", **protected)
    def transcribe_route(request: TranscribeIn) -> dict[str, Any]:
        if request.backend == "srt":
            if not request.srt_path:
                raise TranscribeError("choose an SRT file to import")
            words = from_srt(Path(request.srt_path))
        elif request.backend == "mock" and not request.clips:
            words = mock_transcript()
        else:
            clips = trim(
                [Clip(**c.model_dump()) for c in request.clips],
                request.range_start if request.range_start is not None else float("-inf"),
                request.range_end if request.range_end is not None else float("inf"),
            )
            if not clips:
                raise TranscribeError("no clips with media between the in and out points")
            transcripts = {
                media: transcribe(
                    Path(media),
                    start,
                    end,
                    backend=request.backend,
                    model=request.model,
                    language=request.language,
                    prompt=request.prompt,
                )
                for media, (start, end) in media_ranges(clips).items()
            }
            words = to_sequence(clips, transcripts)
        return {"words": [w.to_dict() for w in words]}

    @app.post("/repair", **protected)
    def repair_route(request: RepairIn) -> dict[str, Any]:
        words = _words(request.words)
        stages: dict[str, Any] = {
            "script": request.script,
            "glossary": Glossary.load(glossary_path()) if request.glossary else None,
            "homophones": request.homophones,
        }
        warnings = []
        try:
            client = LLMClient(**request.llm.model_dump()) if request.llm else None
            result = repair(words, **stages, llm=client)
        except LLMError as error:
            warnings.append(f"Skipped the language model pass: {error}")
            result = repair(words, **stages)
        return {
            "words": [w.to_dict() for w in result.words],
            "fixes": [f.to_dict() for f in result.fixes],
            "skipped": result.skipped,
            "warnings": warnings,
        }

    @app.post("/captions/srt", **protected)
    def srt_route(request: CaptionsIn) -> dict[str, Any]:
        path = output_path(request, ".srt")
        cues = export_srt(_words(request.words), path, CueOptions(**request.options.model_dump()))
        return {"path": str(path), "cues": len(cues), "srt": write_srt(cues)}

    @app.post("/captions/mov", **protected)
    def mov_route(request: OverlayIn) -> dict[str, Any]:
        path = output_path(request, ".mov")
        start = export_mov(
            _words(request.words),
            path,
            CueOptions(**request.options.model_dump()),
            CaptionStyle(**request.style.model_dump()),
            Frame(**request.frame.model_dump()),
        )
        return {"path": str(path), "start": start}

    @app.get("/glossary", **protected)
    def read_glossary() -> Any:
        return json.loads(glossary_path().read_text(encoding="utf-8"))

    @app.put("/glossary", **protected)
    def save_glossary(data: dict[str, Any]) -> dict[str, Any]:
        try:
            Glossary.from_data(data)
        except GlossaryError as error:
            raise HTTPException(422, str(error)) from error
        draft = user_glossary.with_suffix(".tmp")
        draft.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        draft.replace(user_glossary)
        return {"ok": True, "path": str(user_glossary)}

    if panel_dir.is_dir():
        app.mount("/panel", StaticFiles(directory=panel_dir, html=True), name="panel")
    return app


def _words(items: list[WordIn]) -> list[Word]:
    return [Word(**item.model_dump()) for item in items]
