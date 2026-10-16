"""Render caption cues to a transparent ProRes 4444 overlay.

Pillow draws each distinct caption image once. FFmpeg receives raw RGBA for a
horizontal strip around the text and pads it to the full frame, which keeps the
pipe small even for 4K sequences.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .srt import Cue

POP_SCALES = (0.78, 1.08, 1.03)  # first frames of a cue; every later frame is 1.0
MIN_FONT = 12
_FONTS = (
    "seguibl.ttf",
    "arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Black.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "DejaVuSans-Bold.ttf",
    "LiberationSans-Bold.ttf",
)


class RenderError(RuntimeError):
    """The overlay could not be rendered, with a message fit to show in the panel."""


@dataclass(frozen=True)
class Frame:
    """Sequence frame size and rate. ``fps`` accepts broadcast rates such as 23.976."""

    width: int = 1920
    height: int = 1080
    fps: float = 30.0

    def __post_init__(self) -> None:
        if not (16 <= self.width <= 8192 and 16 <= self.height <= 8192):
            raise ValueError("frame size must be between 16 and 8192 pixels")
        if not 1 <= self.fps <= 240:
            raise ValueError("fps must be between 1 and 240")

    @property
    def rate(self) -> Fraction:
        """Exact rate: 29.97 becomes 30000/1001 so long overlays do not drift."""
        nearest = round(self.fps)
        ntsc = Fraction(nearest * 1000, 1001)
        if abs(self.fps - nearest) < 1e-3:
            return Fraction(nearest)
        if abs(self.fps - float(ntsc)) < 6e-3:
            return ntsc
        return Fraction(self.fps).limit_denominator(1001)


@dataclass(frozen=True)
class CaptionStyle:
    font: str | None = None
    size: float = 0.11  # share of the shorter frame side
    color: str = "#ffffff"
    outline_color: str = "#000000"
    outline: float = 0.09  # share of the font size
    position: float = 0.72  # vertical centre, from the top
    max_width: float = 0.86  # share of the frame width
    animate: bool = True

    def __post_init__(self) -> None:
        for color in (self.color, self.outline_color):
            ImageColor.getrgb(color)  # raises ValueError on a bad colour
        if not 0.01 <= self.size <= 0.6 or not 0.1 <= self.max_width <= 1:
            raise ValueError("size or max_width is out of range")
        if not 0 <= self.position <= 1 or not 0 <= self.outline <= 0.3:
            raise ValueError("position or outline is out of range")


@lru_cache(maxsize=512)
def load_font(name: str | None, size: int) -> ImageFont.FreeTypeFont:
    if name is not None:
        try:
            return ImageFont.truetype(name, size)
        except OSError as error:
            raise RenderError(f"cannot open the font {name}") from error
    for candidate in _FONTS:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def fit_font_size(text: str, style: CaptionStyle, frame: Frame) -> int:
    """Shrink long captions until the outlined, fully popped text fits the width."""
    size = max(MIN_FONT, round(min(frame.width, frame.height) * style.size))
    limit = frame.width * style.max_width
    peak = max(POP_SCALES) if style.animate else 1.0
    while size > MIN_FONT:
        stroke = 2 * round(size * style.outline)
        width = (load_font(style.font, size).getlength(text) + stroke) * peak
        if width <= limit:
            break
        size = max(MIN_FONT, min(size - 1, int(size * limit / width)))
    return size


@dataclass(frozen=True)
class _Strip:
    """The horizontal band of the frame that text can touch."""

    top: int
    height: int
    center: float


def _strip(style: CaptionStyle, frame: Frame) -> _Strip:
    tallest = min(frame.width, frame.height) * style.size * max(POP_SCALES)
    half = tallest * (0.9 + style.outline)
    center = frame.height * style.position
    top = max(0, int(center - half) // 2 * 2)
    bottom = min(frame.height, (int(center + half) + 2) // 2 * 2)
    return _Strip(top, max(2, bottom - top), center - top)


def draw_caption(
    text: str, scale: float, style: CaptionStyle, frame: Frame, strip: _Strip
) -> Image.Image:
    size = max(1, round(fit_font_size(text, style, frame) * scale))
    # Transparent pixels carry the outline colour, so straight-alpha edges never fringe.
    background = (*ImageColor.getrgb(style.outline_color)[:3], 0)
    image = Image.new("RGBA", (frame.width, strip.height), background)
    ImageDraw.Draw(image).text(
        (frame.width / 2, strip.center),
        text,
        font=load_font(style.font, size),
        fill=style.color,
        anchor="mm",
        stroke_width=round(size * style.outline),
        stroke_fill=style.outline_color,
    )
    return image


def frame_plan(
    cues: Sequence[Cue], frame: Frame, animate: bool = True
) -> tuple[Fraction, list[tuple[int, int] | None]]:
    """Map every output frame to ``(cue, pop step)`` or ``None`` for a blank frame.

    Returns the overlay's start time too: leading silence is trimmed to the
    frame where the first caption appears. Every cue is shown for at least one
    frame, even when it is shorter than that.
    """
    rate = frame.rate
    starts = [round(Fraction(c.start) * rate) for c in cues]
    for i in range(1, len(starts)):
        starts[i] = max(starts[i], starts[i - 1] + 1)
    ends = [max(round(Fraction(c.end) * rate), s + 1) for c, s in zip(cues, starts)]

    plan: list[tuple[int, int] | None] = []
    for n in range(starts[0], ends[-1]):
        i = bisect_right(starts, n) - 1
        if n >= ends[i]:
            plan.append(None)
        else:
            step = min(n - starts[i], len(POP_SCALES)) if animate else len(POP_SCALES)
            plan.append((i, step))
    return starts[0] / rate, plan


def _frames(
    cues: Sequence[Cue],
    plan: Sequence[tuple[int, int] | None],
    style: CaptionStyle,
    frame: Frame,
    strip: _Strip,
) -> Iterator[bytes]:
    blank = draw_caption("", 1.0, style, frame, strip).tobytes()
    scales = (*POP_SCALES, 1.0)
    previous, data = None, blank
    for item in plan:
        if item is None:
            yield blank
            continue
        if item != previous:
            cue, step = item
            data = draw_caption(cues[cue].text, scales[step], style, frame, strip).tobytes()
            previous = item
        yield data


def ffmpeg_command(path: Path, frame: Frame, strip: _Strip, background: str) -> list[str]:
    red, green, blue = ImageColor.getrgb(background)[:3]
    pad = (
        f"pad={frame.width}:{frame.height}:0:{strip.top}"
        f":color=0x{red:02x}{green:02x}{blue:02x}@0.0,format=yuva444p10le"
    )
    return [
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgba",
        "-s", f"{frame.width}x{strip.height}",
        "-r", f"{frame.rate.numerator}/{frame.rate.denominator}",
        "-i", "pipe:0",
        "-vf", pad,
        "-c:v", "prores_ks", "-profile:v", "4444", "-vendor", "apl0",
        "-alpha_bits", "16", "-qscale:v", "9",
        "-movflags", "+faststart",
        str(path),
    ]  # fmt: skip


def render_overlay(cues: Sequence[Cue], path: Path, style: CaptionStyle, frame: Frame) -> float:
    """Write the overlay to ``path`` and return its start time on the sequence."""
    if shutil.which("ffmpeg") is None:
        raise RenderError("FFmpeg is not on PATH")
    if not cues:
        raise ValueError("there are no captions to render")
    strip = _strip(style, frame)
    start, plan = frame_plan(cues, frame, style.animate)
    draft = path.with_name(f"{path.stem}.part{path.suffix}")
    command = ffmpeg_command(draft, frame, strip, style.outline_color)
    try:
        # stderr goes to a file so a chatty FFmpeg can never block the frame pipe.
        with tempfile.TemporaryFile() as log:
            with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log) as process:
                assert process.stdin is not None
                try:
                    for data in _frames(cues, plan, style, frame, strip):
                        process.stdin.write(data)
                    process.stdin.close()
                except OSError:
                    pass  # FFmpeg exited early; its return code and log say why
                except BaseException:
                    process.kill()
                    raise
            if process.returncode != 0:
                log.seek(0)
                lines = log.read().decode(errors="replace").strip().splitlines()
                raise RenderError(f"FFmpeg failed: {lines[-1] if lines else 'unknown error'}")
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)
    return round(float(start), 6)
