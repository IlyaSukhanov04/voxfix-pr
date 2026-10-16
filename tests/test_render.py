import json
import shutil
import subprocess
from fractions import Fraction

import pytest
from PIL import Image

from companion.captions import CueOptions, export_mov
from companion.models import Word
from companion.render import (
    POP_SCALES,
    CaptionStyle,
    Frame,
    RenderError,
    _strip,
    draw_caption,
    fit_font_size,
    frame_plan,
    load_font,
    render_overlay,
)
from companion.srt import Cue

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")
SMALL = Frame(320, 180, 25)


@pytest.mark.parametrize(
    ("fps", "rate"),
    [
        (25, Fraction(25)),
        (23.976, Fraction(24000, 1001)),
        (29.97, Fraction(30000, 1001)),
        (59.94, Fraction(60000, 1001)),
        (12.5, Fraction(25, 2)),
    ],
)
def test_frame_rates_are_exact(fps, rate):
    assert Frame(fps=fps).rate == rate


def test_frame_plan_trims_the_lead_and_pops_each_cue():
    start, plan = frame_plan([Cue("a", 2.0, 2.2), Cue("b", 2.4, 2.48)], SMALL)
    assert start == 2
    assert plan == [
        (0, 0), (0, 1), (0, 2), (0, 3), (0, 3),
        None, None, None, None, None,
        (1, 0), (1, 1),
    ]  # fmt: skip


def test_cues_shorter_than_a_frame_still_show():
    _, plan = frame_plan([Cue("a", 1.0, 1.001), Cue("b", 1.002, 1.003)], SMALL)
    assert [item[0] for item in plan] == [0, 1]


def test_animation_can_be_turned_off():
    _, plan = frame_plan([Cue("a", 0.0, 0.2)], SMALL, animate=False)
    assert {step for _, step in plan} == {len(POP_SCALES)}


def test_long_words_shrink_to_fit():
    style = CaptionStyle(size=0.3)
    assert fit_font_size("hi", style, SMALL) == round(180 * 0.3)
    long = "extraordinarily"
    size = fit_font_size(long, style, SMALL)
    assert size < round(180 * 0.3)
    assert load_font(None, size).getlength(long) <= 320 * style.max_width


@pytest.mark.parametrize("scale", [*POP_SCALES, 1.0])
def test_text_is_centred_and_never_clipped(scale):
    style = CaptionStyle(size=0.25, position=0.5)
    strip = _strip(style, SMALL)
    left, top, right, bottom = (
        draw_caption("Typography", scale, style, SMALL, strip).getchannel("A").getbbox()
    )
    assert 0 < left and right < 320 and 0 < top and bottom < strip.height
    assert abs((left + right) / 2 - 160) <= 4


@pytest.mark.parametrize("bad", [{"color": "nope"}, {"size": 5}, {"position": 2}])
def test_bad_styles_are_rejected(bad):
    with pytest.raises(ValueError):
        CaptionStyle(**bad)


def test_missing_ffmpeg_and_font(tmp_path, monkeypatch):
    with pytest.raises(RenderError, match="font"):
        load_font("no-such-font.ttf", 20)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RenderError, match="FFmpeg"):
        render_overlay([Cue("a", 0, 1)], tmp_path / "a.mov", CaptionStyle(), SMALL)


@needs_ffmpeg
def test_mov_is_prores_4444_with_alpha_and_expected_length(tmp_path):
    path = tmp_path / "overlay.mov"
    words = [Word("alone", 1.0, 1.4), Word("WhisperX", 1.6, 2.0)]
    start = export_mov(words, path, CueOptions(), CaptionStyle(size=0.3, position=0.5), SMALL)
    assert start == 1.0

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
        capture_output=True,
        check=True,
    )
    (stream,) = json.loads(probe.stdout)["streams"]
    assert stream["codec_name"] == "prores"
    assert stream["profile"] == "4444"
    assert stream["pix_fmt"].startswith("yuva444p")
    assert (stream["width"], stream["height"]) == (320, 180)
    assert stream["nb_frames"] == "25"

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
        capture_output=True,
        check=True,
    ).stdout
    size = 320 * 180 * 4
    frames = [
        Image.frombytes("RGBA", (320, 180), raw[i : i + size]) for i in range(0, len(raw), size)
    ]
    captioned, blank = frames[5], frames[12]
    assert captioned.getchannel("A").getextrema() == (0, 255)
    assert captioned.getpixel((2, 2))[3] == 0
    assert max(captioned.convert("L").getdata()) > 240
    assert blank.getchannel("A").getextrema()[1] == 0
    assert list(tmp_path.iterdir()) == [path]


@needs_ffmpeg
def test_failed_render_reports_and_cleans_up(tmp_path):
    with pytest.raises(RenderError, match="FFmpeg failed"):
        render_overlay([Cue("a", 0, 1)], tmp_path / "bad.nope", CaptionStyle(), SMALL)
    assert list(tmp_path.iterdir()) == []
