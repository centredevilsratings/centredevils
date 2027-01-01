import subprocess
from datetime import timedelta

import pytest

from reel_factory import config, db, render

REAL_ROOT = config.ROOT
HOOK = "Nobody told him\nthe camera was still rolling"


def _cfg(tmp):
    """The shipped config with every path made absolute and all output under a temp dir."""
    cfg = config.load()
    cfg["db"] = str(tmp / "test.db")
    cfg["render"] = {**cfg["render"], "dir": str(tmp / "renders")}
    cfg["learn"] = {**cfg["learn"], "report_dir": str(tmp / "reports")}
    cfg["sponsor"] = {**cfg["sponsor"], "image": str(REAL_ROOT / cfg["sponsor"]["image"])}
    cfg["qa"] = {**cfg["qa"], "blocklist": str(REAL_ROOT / cfg["qa"]["blocklist"])}
    return cfg


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.setattr(config, "ROOT", root)  # KILL files are looked up here, not in the real checkout
    monkeypatch.setenv("R2_BUCKET", "bucket")
    monkeypatch.setenv("R2_PUBLIC_BASE_URL", "https://media.example.com/")
    return cfg


@pytest.fixture
def conn(cfg):
    return db.connect(cfg)


def make_clip(file, seconds=2, audio=True, source="testsrc=s=640x360:r=30"):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", str(seconds), "-i", source]
    cmd += ["-f", "lavfi", "-t", str(seconds), "-i", "sine", "-c:a", "aac"] if audio else []
    subprocess.run(cmd + ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(file)], check=True)
    return file


@pytest.fixture(scope="session")
def clip(tmp_path_factory):
    return make_clip(tmp_path_factory.mktemp("clip") / "clip.mp4")


@pytest.fixture(scope="session")
def rendered(tmp_path_factory, clip):
    """One real render with the shipped config, shared by the renderer and QA tests."""
    tmp = tmp_path_factory.mktemp("render")
    cfg = _cfg(tmp)
    return cfg, render.render(cfg, "actorsmessup", HOOK, clip, tmp / "reel.mp4")


def add_reel(conn, page="actorsmessup", status="approved", **cols):
    n = conn.execute("SELECT COUNT(*) FROM reels").fetchone()[0] + 1
    fields = {"page": page, "trend_id": n, "status": status, "topic": "a film blooper", "hook": HOOK,
              "caption": "A caption #film", "hook_pattern": "story", "format": "clip_reaction",
              "created_at": "2027-01-01T10:00:00+00:00", **cols}
    db.insert(conn, "reels", **fields)
    return n


class Clock:
    """Fake time: sleeping moves the clock instead of waiting."""

    def __init__(self, start):
        self.t = start
        self.on_sleep = lambda: None

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += timedelta(seconds=seconds)
        self.on_sleep()
