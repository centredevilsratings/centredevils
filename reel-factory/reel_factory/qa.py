"""Automatic QA gate: blocklist, card overflow and ffprobe checks decide what may be published."""
import json
import logging
import re
import subprocess

from . import config, render

log = logging.getLogger(__name__)


def blocklist(cfg):
    lines = config.path(cfg["qa"]["blocklist"]).read_text(encoding="utf-8").splitlines()
    return [t.strip() for t in lines if t.strip() and not t.startswith("#")]


def blocked(text, terms):
    """The first blocklist term found in text as a whole word or phrase, else None."""
    return next((t for t in terms if re.search(rf"\b{re.escape(t)}\b", text, re.IGNORECASE)), None)


def probe_fault(cfg, file):
    """Why a render is not a valid reel (1080x1920, H.264/AAC, min..max seconds), else None."""
    try:
        info = render.probe(file)
        streams = {s["codec_type"]: s for s in info["streams"]}
        video, audio, seconds = streams.get("video", {}), streams.get("audio", {}), float(info["format"]["duration"])
    except (subprocess.SubprocessError, OSError, KeyError, ValueError, json.JSONDecodeError):
        return "unreadable"
    r = cfg["render"]
    checks = {
        "video codec": video.get("codec_name") == "h264",
        "resolution": (video.get("width"), video.get("height")) == (render.W, render.H),
        "audio codec": audio.get("codec_name") == "aac",
        "duration": r["min_seconds"] - 0.1 <= seconds <= r["max_seconds"] + 0.1,  # container rounding
    }
    return next((name for name, ok in checks.items() if not ok), None)


def check(cfg, reel, terms):
    """Rejection reason for a rendered reel, or None if it passes."""
    if hit := blocked(" ".join([reel["topic"], reel["hook"], reel["caption"]]), terms):
        return f"blocklist: {hit}"
    try:
        render.fit_hook(cfg, reel["hook"])
    except render.TextOverflow:
        return "text overflows card"
    if fault := probe_fault(cfg, reel["render"]):
        return f"ffprobe: {fault}"
    return None


def run(cfg, db):
    terms = blocklist(cfg)
    passed = "approved" if cfg["qa"]["auto_approve"] else "qa_passed"
    for reel in db.execute("SELECT * FROM reels WHERE status='rendered'").fetchall():
        reason = check(cfg, reel, terms)
        db.execute("UPDATE reels SET status=?, reason=? WHERE id=?", ("rejected" if reason else passed, reason, reel["id"]))
        log.info("qa reel %s (%s): %s", reel["id"], reel["page"], reason or passed)
