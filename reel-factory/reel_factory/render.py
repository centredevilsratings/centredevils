"""Render a reel: Pillow draws the static frame (sponsor logo + tweet-style card), ffmpeg lays the clip under it."""
import json
import subprocess

from PIL import Image, ImageDraw, ImageFont

from . import config

W, H = 1080, 1920
CARD_BOTTOM = H // 3  # sponsor logo and card share the top third; the clip fills the rest
PAD, AVATAR, LINE = 56, 88, 1.25


class TextOverflow(ValueError):
    """The hook does not fit the card at the smallest font size."""


def _layout(cfg):
    sp = cfg["sponsor"]
    logo = Image.open(config.path(sp["image"])).convert("RGBA")
    logo = logo.resize((sp["width"], round(logo.height * sp["width"] / logo.width)))
    card_top = sp["top"] + logo.height + 24
    return logo, card_top, (PAD, card_top + AVATAR + 20, W - PAD, CARD_BOTTOM - 16)


def _wrap(text, font, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and font.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


def fit_hook(cfg, hook):
    """(lines, font) for the largest font at which the hook fits the card. Raises TextOverflow."""
    _, _, (x0, y0, x1, y1) = _layout(cfg)
    for size in range(56, 31, -4):
        font = ImageFont.truetype(cfg["render"]["font"], size)
        lines = [line for para in hook.splitlines() for line in _wrap(para, font, x1 - x0)]
        if lines and len(lines) * size * LINE <= y1 - y0 and all(font.getlength(line) <= x1 - x0 for line in lines):
            return lines, font
    raise TextOverflow(hook)


def draw_frame(cfg, page, hook):
    """The 1080x1920 frame every video frame is built on, so logo and card are on all of them."""
    p, r = cfg["pages"][page], cfg["render"]
    logo, top, (x0, y0, _, _) = _layout(cfg)
    lines, font = fit_hook(cfg, hook)
    img = Image.new("RGB", (W, H), "black")
    img.paste(logo, ((W - logo.width) // 2, cfg["sponsor"]["top"]), logo)
    d = ImageDraw.Draw(img)
    avatar = config.path(p.get("avatar", ""))
    if avatar.is_file():
        mask = Image.new("L", (AVATAR, AVATAR), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, AVATAR, AVATAR), fill=255)
        img.paste(Image.open(avatar).convert("RGB").resize((AVATAR, AVATAR)), (PAD, top), mask)
    else:
        d.ellipse((PAD, top, PAD + AVATAR, top + AVATAR), fill="#1d9bf0")
        d.text((PAD + AVATAR / 2, top + AVATAR / 2), p["name"][0].upper(),
               font=ImageFont.truetype(r["font_bold"], 44), fill="white", anchor="mm")
    d.text((PAD + AVATAR + 20, top + 4), p["name"], font=ImageFont.truetype(r["font_bold"], 36), fill="white")
    d.text((PAD + AVATAR + 20, top + 50), p["handle"], font=ImageFont.truetype(r["font"], 30), fill="#8b98a5")
    for i, line in enumerate(lines):
        d.text((x0, y0 + i * font.size * LINE), line, font=font, fill="white")
    return img


def probe(file):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(file)],
                         check=True, capture_output=True, timeout=60).stdout
    return json.loads(out)


def grab_frame(clip, at=1.0):
    """One frame of the clip as JPEG bytes, 840 px tall (small enough that Claude sees it unresized)."""
    jpeg = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(clip), "-frames:v", "1",
                           "-vf", "scale=-2:840", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
                          check=True, capture_output=True, timeout=60).stdout
    if not jpeg:
        raise ValueError("clip shorter than one second")
    return jpeg


def render(cfg, page, hook, clip, out, crop=(0, 0, 1, 1)):
    """1080x1920 H.264/AAC: clip looped up to min_seconds, cut at max_seconds, silence added if it has no audio.
    crop is the part of the clip to show, as left/top/right/bottom fractions of its frame."""
    r = cfg["render"]
    info = probe(clip)
    seconds = min(max(float(info["format"]["duration"]), r["min_seconds"]), r["max_seconds"])
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    frame = out.with_suffix(".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    draw_frame(cfg, page, hook).save(frame)
    area = H - CARD_BOTTOM
    left, top, right, bottom = crop
    cmd = ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-i", str(frame),
           "-stream_loop", "-1", "-i", str(clip)]
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd += ["-filter_complex",
            f"[1:v]crop=iw*{right - left:.4f}:ih*{bottom - top:.4f}:iw*{left:.4f}:ih*{top:.4f},"
            f"scale={W}:{area}:force_original_aspect_ratio=decrease,setsar=1[clip];"
            f"[0:v][clip]overlay=(W-w)/2:{CARD_BOTTOM}+({area}-h)/2,format=yuv420p[v]",
            "-map", "[v]", "-map", "1:a:0" if has_audio else "2:a:0", "-t", f"{seconds:.3f}", "-r", "30",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(out)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=900)
    finally:
        frame.unlink(missing_ok=True)
    return out
