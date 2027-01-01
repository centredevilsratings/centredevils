import subprocess

import pytest
from PIL import Image, ImageChops, ImageStat

from conftest import HOOK, make_clip
from reel_factory import qa, render

SMALL = (270, 160)  # the top third, downscaled so every frame fits in memory


def duration(file):
    return float(render.probe(file)["format"]["duration"])


def frame_at(file, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(file), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout
    return Image.frombytes("RGB", (render.W, render.H), raw)


def test_output_is_a_valid_reel(rendered):
    cfg, out = rendered
    assert qa.probe_fault(cfg, out) is None  # 1080x1920, H.264, AAC, 8-50s
    assert duration(out) == pytest.approx(8, abs=0.1)  # the 2s clip is looped up to the minimum


def test_sponsor_logo_and_card_are_on_every_frame(rendered):
    cfg, out = rendered
    expected = render.draw_frame(cfg, "actorsmessup", HOOK).crop((0, 0, render.W, render.CARD_BOTTOM)).resize(SMALL)
    logo_box = (render.W // 2 - 180, cfg["sponsor"]["top"], render.W // 2 + 180, cfg["sponsor"]["top"] + 100)
    assert ImageStat.Stat(render.draw_frame(cfg, "actorsmessup", HOOK).crop(logo_box)).mean[0] > 10  # logo is drawn, top centre
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf", f"crop={render.W}:{render.CARD_BOTTOM}:0:0,"
                          f"scale={SMALL[0]}:{SMALL[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    size = SMALL[0] * SMALL[1] * 3
    frames = [Image.frombytes("RGB", SMALL, raw[i:i + size]) for i in range(0, len(raw), size)]
    assert len(frames) >= 8 * 30 - 2
    worst = max(sum(ImageStat.Stat(ImageChops.difference(f, expected)).mean) / 3 for f in frames)
    assert worst < 4  # every frame's top third is the logo + card, give or take compression


def test_clip_fills_the_area_below_the_card(rendered):
    _, out = rendered
    frame = frame_at(out, 1)
    below = frame.crop((0, render.CARD_BOTTOM, render.W, render.H))
    assert ImageStat.Stat(below).mean[0] > 20  # footage, not black
    assert frame.getpixel((5, render.H - 5)) < (16, 16, 16)  # letterbox around a 16:9 clip stays black


def test_long_clip_is_cut_and_short_clip_is_looped(cfg, tmp_path):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    long = render.render(cfg, "acrossthenews", HOOK, make_clip(tmp_path / "long.mp4", 5), tmp_path / "a.mp4")
    short = render.render(cfg, "acrossthenews", HOOK, make_clip(tmp_path / "short.mp4", 1), tmp_path / "b.mp4")
    assert duration(long) == pytest.approx(3, abs=0.1)
    assert duration(short) == pytest.approx(2, abs=0.1)


def test_silent_clip_still_gets_an_aac_track(cfg, tmp_path):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    out = render.render(cfg, "actorsmessup", HOOK, make_clip(tmp_path / "mute.mp4", audio=False), tmp_path / "out.mp4")
    assert qa.probe_fault(cfg, out) is None


def test_crop_shows_only_the_footage_region(cfg, tmp_path):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    # A "source reel": red header block on top, blue footage underneath.
    src = make_clip(tmp_path / "src.mp4", source="color=red:s=360x320[a];color=blue:s=360x320[b];[a][b]vstack")
    out = render.render(cfg, "actorsmessup", HOOK, src, tmp_path / "out.mp4", crop=(0, 0.5, 1, 1))
    r, g, b = ImageStat.Stat(frame_at(out, 1).crop((0, render.CARD_BOTTOM, render.W, render.H))).mean
    assert b > 100 and r < 30  # the header is gone, only the footage is shown


def test_hook_that_cannot_fit_the_card_overflows(cfg):
    lines, font = render.fit_hook(cfg, HOOK)
    assert len(lines) == 2 and font.size == 56
    with pytest.raises(render.TextOverflow):
        render.fit_hook(cfg, "word " * 400)
    with pytest.raises(render.TextOverflow):
        render.fit_hook(cfg, "x" * 200)  # one unbreakable word wider than the card
