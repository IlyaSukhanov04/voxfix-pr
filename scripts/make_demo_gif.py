"""Draw docs/demo.gif: the panel repairing a take beside a Premiere-style timeline.

The words, fixes and times come from the real repair engine.

    python -m scripts.make_demo_gif
"""

from __future__ import annotations

import random
from functools import cache, lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from companion.glossary import Glossary
from companion.repair import repair
from companion.transcribe import mock_transcript

TARGET = Path(__file__).resolve().parent.parent / "docs" / "demo.gif"
W, H, S = 900, 500, 2  # drawn at 2x, then reduced for smooth edges
STEP = 0.07

BG, PANEL, FIELD, LINE = "#161616", "#232323", "#181818", "#3b3b3b"
TEXT, MUTED = "#e2e2e2", "#9b9b9b"
RED, GREEN, AMBER, BLUE = "#ff6b68", "#5fd08a", "#e3b04b", "#1473e6"
RED_BG, GREEN_BG, OLD, FIXED = "#4a2222", "#1d4430", "#9c5554", "#7dffb0"

HEARD = mock_transcript()
RESULT = repair(HEARD, glossary=Glossary.load(), homophones=True)
FIXES = {f.start: f for f in RESULT.fixes}
SHOWN = ["feel", "alone", "while", "WhisperX", "nails", "they're", "easy"]
ROWS = [w for w in RESULT.words if w.text in SHOWN]
DURATION = 12.4

# Scene times in seconds.
TYPE, SCAN, MARK, PRESS, DROP, PLAY, END = 0.3, 1.9, 4.6, 5.3, 5.6, 6.9, 12.2
SCAN_ROW = (MARK - 0.3 - SCAN) / len(ROWS)


@cache
def font(kind: str, size: float) -> ImageFont.FreeTypeFont:
    names = {
        "regular": ("segoeui.ttf", "DejaVuSans.ttf"),
        "bold": ("segoeuib.ttf", "DejaVuSans-Bold.ttf"),
        "heavy": ("seguibl.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        "mono": ("consola.ttf", "DejaVuSansMono.ttf"),
    }[kind]
    for name in names:
        try:
            return ImageFont.truetype(name, round(size * S))
        except OSError:
            continue
    return ImageFont.load_default(round(size * S))


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def mix(a: str, b: str, amount: float) -> str:
    pairs = zip(bytes.fromhex(a[1:]), bytes.fromhex(b[1:]))
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in pairs)


def clock(seconds: float) -> str:
    return f"{int(seconds // 60):02d}:{seconds % 60:06.3f}"


class Canvas:
    """ImageDraw in final-size coordinates."""

    def __init__(self, image: Image.Image) -> None:
        self.image, self.draw = image, ImageDraw.Draw(image)

    def box(self, x0, y0, x1, y1, fill, radius=0, outline=None):
        area = [round(v * S) for v in (x0, y0, x1, y1)]
        if area[2] > area[0] and area[3] > area[1]:
            self.draw.rounded_rectangle(area, round(radius * S), fill, outline, S if outline else 0)

    def text(self, x, y, text, kind="regular", size=12, fill=TEXT, anchor="lm", **extra):
        self.draw.text((x * S, y * S), text, fill, font(kind, size), anchor, **extra)

    def shape(self, points, fill):
        self.draw.polygon([(x * S, y * S) for x, y in points], fill)

    def width(self, text, kind, size):
        return font(kind, size).getlength(text) / S


def lock_icon(c: Canvas, x: float, y: float, color: str) -> None:
    c.draw.arc([(x - 3) * S, (y - 7) * S, (x + 3) * S, (y + 1) * S], 180, 360, color, S + 1)
    c.box(x - 4.5, y - 2.5, x + 4.5, y + 5, color, 1.5)


@lru_cache(maxsize=1)
def footage() -> Image.Image:
    """A softly lit talking head for the program monitor."""
    w, h = 526 * S, 270 * S
    image = Image.new("RGB", (w, h), "#1b2a33")
    glow = Image.new("RGB", (w, h), "#1b2a33")
    d = ImageDraw.Draw(glow)
    d.ellipse([w * 0.5, -h * 0.5, w * 1.15, h * 0.9], "#4d6b78")
    d.ellipse([-w * 0.25, h * 0.2, w * 0.22, h * 1.2], "#5a4334")
    image.paste(glow.filter(ImageFilter.GaussianBlur(70 * S)))
    d = ImageDraw.Draw(image)
    cx = w * 0.5
    d.rounded_rectangle([cx - 105 * S, 178 * S, cx + 105 * S, 420 * S], 62 * S, "#34474f")
    d.rounded_rectangle([cx - 21 * S, 140 * S, cx + 21 * S, 200 * S], 14 * S, "#b5846a")
    d.ellipse([cx - 44 * S, 48 * S, cx + 44 * S, 164 * S], "#c49172")
    d.pieslice([cx - 49 * S, 36 * S, cx + 49 * S, 150 * S], 176, 364, "#2a201c")
    d.rounded_rectangle([cx - 36 * S, 82 * S, cx + 36 * S, 100 * S], 9 * S, "#c49172")
    # Fixed grain hides colour banding without shimmering between frames.
    rng = random.Random(4)
    small = Image.new("L", (w // S, h // S))
    small.putdata([rng.randint(0, 9) for _ in range(small.width * small.height)])
    grain = small.resize((w, h), Image.NEAREST).convert("RGB")
    return ImageChops.subtract(image, grain)


def draw_panel(c: Canvas, t: float) -> None:
    c.box(8, 8, 338, H - 8, PANEL, 4)
    c.text(22, 28, "VoxFix", "bold", 15)
    c.box(258, 24, 266, 32, GREEN, 4)
    c.text(271, 28, "Companion", size=11, fill=MUTED)
    c.box(8, 48, 338, 49, LINE)
    c.text(22, 66, "Start", size=11, fill=MUTED)
    c.text(112, 66, "Word", size=11, fill=MUTED)

    fixed = 0
    for i, word in enumerate(ROWS):
        y = 94 + i * 43
        born = TYPE + i * 0.17
        if t < born:
            continue
        shift = (1 - ease((t - born) / 0.25)) * 14
        scan_at = SCAN + i * SCAN_ROW
        active = scan_at <= t < scan_at + SCAN_ROW
        c.box(18, y - 18, 328, y + 18, "#2b3646" if active else FIELD, 4)
        c.text(28, y, clock(word.start), "mono", 12.5, "#c9c9c9" if t > scan_at else MUTED)

        fix = FIXES.get(word.start)
        x = 112 + shift
        if fix is None:
            c.text(x, y, word.text, size=16)
            continue
        snap = scan_at + SCAN_ROW * 0.55
        if t < snap:
            flagged = ease((t - born - 0.25) / 0.2)
            wide = c.width(fix.original, "bold", 16)
            c.box(x - 6, y - 13, x + wide + 6, y + 13, mix(FIELD, RED_BG, flagged), 4)
            c.text(x, y - 1, fix.original, "bold", 16, mix(TEXT, RED, flagged))
            if flagged == 1:
                for k in range(int(wide // 4)):
                    dip = 1.6 if k % 2 else 0
                    c.box(x + k * 4, y + 9 + dip, x + k * 4 + 3, y + 10.4 + dip, RED)
        else:
            fixed += 1
            pop = 1 + 0.28 * (1 - ease((t - snap) / 0.3))
            wide = c.width(word.text, "bold", 16 * pop)
            c.box(x - 6, y - 13 * pop, x + wide + 6, y + 13 * pop, GREEN_BG, 4)
            c.text(x, y - 1, word.text, "bold", 16 * pop, GREEN)
            old = ease((t - snap - 0.1) / 0.25)
            if old > 0:
                right = 300
                size = 12
                span = c.width(fix.original, "regular", size)
                faded = mix(FIELD, OLD, old)
                c.text(right, y, fix.original, size=size, fill=faded, anchor="rm")
                c.box(right - span, y + 0.5, right, y + 1.6, faded)
            lock_icon(c, 316, y, GREEN)

    done = t >= MARK - 0.3
    note = f"{fixed} fixed" if fixed else ""
    if done:
        note = f"{len(RESULT.fixes)} fixes in this take, every timestamp locked"
    c.text(22, 401, note, size=12, fill=GREEN)
    pressed = PRESS <= t < PRESS + 0.25
    ready = t >= MARK - 0.3
    fill = "#0d56ad" if pressed else BLUE if ready else "#2c3a4d"
    inset = 1.5 if pressed else 0
    c.box(20 + inset, 420 + inset, 326 - inset, 450 - inset, fill, 4)
    c.text(173, 435, "Render to V2", "bold", 13, "#ffffff" if ready else "#8290a3", "mm")
    status = "Transcript repaired" if done else "Repairing"
    if t > DROP + 1:
        status = "Captions placed on V2"
    c.text(22, 472, "" if t < SCAN else status, size=11.5, fill=MUTED)


LEFT, RIGHT = 390, 884


def at(seconds: float) -> float:
    return LEFT + (RIGHT - LEFT) * seconds / DURATION


def draw_timeline(c: Canvas, t: float, head: float) -> None:
    top = 304
    c.box(346, top, W - 8, H - 8, PANEL, 4)
    for s in range(0, 13, 2):
        c.text(at(s) + 2, top + 21, f"00:{s:02d}", size=9.5, fill="#8f8f8f")
    c.box(346, top + 32, W - 8, top + 33, "#0e0e0e")

    lanes = {"V2": top + 36, "V1": top + 86, "A1": top + 126}
    heights = {"V2": 46, "V1": 36, "A1": 50}
    for name, y in lanes.items():
        c.box(350, y, LEFT - 4, y + heights[name], "#2b2b2b", 2)
        c.text((346 + LEFT) / 2, y + heights[name] / 2, name, size=11, fill=MUTED, anchor="mm")
        c.box(LEFT, y, RIGHT, y + heights[name], "#1a1a1a")
    c.box(LEFT, lanes["V1"], RIGHT, lanes["V1"] + 36, "#3f6fa8", 2)
    c.text(LEFT + 6, lanes["V1"] + 10, "take-04.mp4", size=10, fill="#ffffff")
    c.box(LEFT, lanes["A1"], RIGHT, lanes["A1"] + 50, "#24593f", 2)
    middle = lanes["A1"] + 25
    for word in HEARD:
        x, stop, k = at(word.start), at(word.end), 0
        while x < stop:
            level = 5 + 14 * abs(((k * 37 + len(word.text) * 13) % 17) / 17 - 0.35)
            c.box(x, middle - level, x + 1.4, middle + level, "#68c795")
            x, k = x + 2.4, k + 1

    y = lanes["V2"]
    for i, word in enumerate(RESULT.words):
        fall = ease((t - DROP - i * 0.032) / 0.22)
        if fall > 0:
            drop = (1 - fall) * -26
            repaired = word.start in FIXES or any(
                f.start <= word.start < f.end for f in RESULT.fixes
            )
            color = "#7d4fc0" if not repaired else "#2f9a5d"
            c.box(at(word.start), y + 3 + drop, at(word.end) - 0.6, y + 43 + drop, color, 2)

    for i, fix in enumerate(RESULT.fixes):
        fall = ease((t - MARK - i * 0.06) / 0.25)
        if fall > 0:
            x, my = at(fix.start), top + 3 - (1 - fall) * 10
            tip = [(x - 5, my), (x + 5, my), (x + 5, my + 7), (x, my + 12), (x - 5, my + 7)]
            c.shape(tip, AMBER if fix.needs_review else GREEN)

    x = at(head)
    c.box(x - 0.7, top + 14, x + 0.7, H - 12, "#4a9bff")
    c.shape([(x - 5, top + 12), (x + 5, top + 12), (x, top + 20)], "#4a9bff")


def draw_monitor(c: Canvas, t: float, head: float) -> None:
    c.box(346, 8, W - 8, 296, PANEL, 4)
    c.image.paste(footage(), (356 * S, 17 * S))
    if t < PLAY:
        return
    word = next((w for w in RESULT.words if w.start <= head < w.end + 0.06), None)
    if word is None:
        return
    age = head - word.start
    scale = 0.78 if age < 0.05 else 1.08 if age < 0.12 else 1.0
    color = FIXED if any(f.start <= word.start < f.end for f in RESULT.fixes) else "#ffffff"
    size = 50 * scale
    outline = {"stroke_width": round(size * 0.09 * S), "stroke_fill": "#000000"}
    c.text(619, 226, word.text.upper(), "heavy", size, color, "mm", **outline)


def render(t: float) -> Image.Image:
    head = 0.4 if t < PLAY else 0.4 + (t - PLAY) * 1.55
    image = Image.new("RGB", (W * S, H * S), BG)
    canvas = Canvas(image)
    draw_panel(canvas, t)
    draw_monitor(canvas, t, head)
    draw_timeline(canvas, t, head)
    return image.resize((W, H), Image.LANCZOS)


def main() -> None:
    frames = [render(i * STEP) for i in range(round(END / STEP))]
    # One palette for every frame, so still areas do not shimmer.
    picks = [frames[round(p * (len(frames) - 1))] for p in (0.1, 0.25, 0.36, 0.5, 0.62, 0.8)]
    sheet = Image.new("RGB", (W, H * len(picks)))
    for i, frame in enumerate(picks):
        sheet.paste(frame, (0, i * H))
    ramps = [
        (RED_BG, RED),
        (GREEN_BG, GREEN),
        (FIELD, OLD),
        (FIELD, TEXT),
        (BLUE, "#ffffff"),
        ("#000000", FIXED),
    ]
    signal = [mix(a, b, k / 7) for a, b in ramps for k in range(8)]
    keep = 255 - len(signal)
    colors = sheet.quantize(keep, method=Image.Quantize.MEDIANCUT).getpalette()[: keep * 3]
    palette = Image.new("P", (1, 1))
    palette.putpalette(colors + [v for color in signal for v in bytes.fromhex(color[1:])])
    indexed = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    indexed[0].save(
        TARGET,
        save_all=True,
        append_images=indexed[1:],
        duration=[round(STEP * 1000)] * (len(indexed) - 1) + [900],
        loop=0,
        optimize=False,
        disposal=1,
    )
    print(f"wrote {TARGET} ({len(indexed)} frames, {TARGET.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
