import os
from datetime import datetime, timedelta

import pytest

from conftest import Clock, add_reel
from reel_factory import config, publish

PAGE = "actorsmessup"


class FakeGraph:
    def __init__(self, clock, used=0, total=100):
        self.clock, self.used, self.total, self.calls, self.published_at = clock, used, total, [], []

    def call(self, method, path, **params):
        self.calls.append((method, path))
        if path.endswith("content_publishing_limit"):
            return {"data": [{"quota_usage": self.used, "config": {"quota_total": self.total}}]}
        if path.endswith("/media_publish"):
            self.used += 1
            self.published_at.append(self.clock.now())
            return {"id": f"media{self.used}"}
        return {"id": "container", "status_code": "FINISHED"}

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]


class FakeS3:
    def __init__(self, objects=()):
        self.objects, self.uploaded, self.deleted = list(objects), [], []

    def upload_file(self, file, bucket, key, ExtraArgs=None):
        self.uploaded.append(key)

    def get_paginator(self, name):
        return self

    def paginate(self, Bucket, Prefix):
        return [{"Contents": [o for o in self.objects if o["Key"].startswith(Prefix)]}]

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)


@pytest.fixture
def night(cfg, conn):
    """Run the publish job through a whole 21:00-02:00 window on a fake clock."""
    clock = Clock(datetime(2027, 1, 1, 21, 0, tzinfo=cfg["tz"]))
    g, s3 = FakeGraph(clock), FakeS3()

    def run(**kw):
        publish.run(cfg, conn, lambda page: (g, "ig-user"), s3=s3, now=clock.now, sleep=clock.sleep, **kw)
        return [r[0] for r in conn.execute("SELECT status FROM reels ORDER BY id")]

    return g, s3, clock, run


def test_publishing_stops_at_the_live_quota(conn, night):
    g, s3, _, run = night
    g.used, g.total = 98, 100
    for _ in range(5):
        add_reel(conn)
    assert run() == ["published", "published", "approved", "approved", "approved"]
    assert g.used == 100 and len(s3.uploaded) == 2  # never past quota_total, nothing uploaded for the rest


def test_exhausted_quota_publishes_nothing(conn, night):
    g, s3, _, run = night
    g.used = g.total = 100
    add_reel(conn)
    assert run() == ["approved"]
    assert g.posts() == [] and s3.uploaded == []


def test_quota_is_checked_before_every_publish(conn, night):
    g, _, _, run = night
    for _ in range(3):
        add_reel(conn)
    run()
    paths = [path for _, path in g.calls]
    for i, path in enumerate(paths):
        if path.endswith("/media"):  # each container creation is directly preceded by a quota read
            assert paths[i - 1].endswith("content_publishing_limit")
    assert sum(p.endswith("/media_publish") for p in paths) == 3


def test_daily_target_caps_the_night(cfg, conn, night):
    cfg["pages"][PAGE]["daily_target"] = 3
    for _ in range(5):
        add_reel(conn)
    assert night[3]().count("published") == 3


def test_publishes_are_evenly_spaced_across_the_window(cfg, conn, night):
    g, _, _, run = night
    for _ in range(5):
        add_reel(conn)
    run()
    start = datetime(2027, 1, 1, 21, 0, tzinfo=cfg["tz"])
    for i, at in enumerate(g.published_at):  # 5 reels over 5 hours: one an hour from 21:00
        assert timedelta(0) <= at - (start + timedelta(hours=i)) < timedelta(minutes=1)
    assert len(g.published_at) == 5


def test_kill_file_halts_publishing_immediately(conn, night):
    g, _, clock, run = night
    for _ in range(5):
        add_reel(conn)
    clock.on_sleep = lambda: len(g.published_at) == 1 and (config.ROOT / "KILL").touch()
    assert run().count("published") == 1
    assert clock.now().hour == 21  # returned at once instead of waiting out the window


def test_kill_file_before_start_publishes_nothing(conn, night):
    g, s3, _, run = night
    add_reel(conn)
    (config.ROOT.parent / "KILL").touch()  # the git-root location works too
    assert run() == ["approved"]
    assert g.calls == [] and s3.uploaded == []


def test_dry_run_plans_but_never_uploads_or_publishes(conn, night):
    g, s3, _, run = night
    add_reel(conn)
    assert run(dry_run=True) == ["approved"]
    assert g.posts() == [] and s3.uploaded == []


def test_failed_publish_is_recorded_and_the_queue_moves_on(conn, night):
    g, s3, _, run = night
    add_reel(conn)
    add_reel(conn)
    calls = []

    def flaky(file, bucket, key, ExtraArgs=None):
        calls.append(key)
        if len(calls) == 1:
            raise OSError("render file missing")
        s3.uploaded.append(key)

    s3.upload_file = flaky
    assert run() == ["failed", "published"]
    assert conn.execute("SELECT reason FROM reels WHERE id=1").fetchone()[0].startswith("publish: render file missing")


@pytest.mark.parametrize("hour, minute, start_day", [(20, 0, 1), (21, 0, 1), (23, 59, 1), (0, 30, 31), (1, 59, 31), (3, 0, 1)])
def test_window_spans_midnight(cfg, hour, minute, start_day):
    now = datetime(2027, 1, 1, hour, minute, tzinfo=cfg["tz"])
    start, end = publish.window(cfg, now)
    assert (start.day, start.hour, end - start) == (start_day, 21, timedelta(hours=5))


def test_cleanup_deletes_r2_files_and_renders_older_than_7_days(cfg):
    now = datetime(2027, 1, 10, 21, 0, tzinfo=cfg["tz"])
    s3 = FakeS3([{"Key": f"{PAGE}/old.mp4", "LastModified": now - timedelta(days=8)},
                 {"Key": f"{PAGE}/new.mp4", "LastModified": now - timedelta(days=6)},
                 {"Key": "someone-else/old.mp4", "LastModified": now - timedelta(days=30)}])
    renders = config.path(cfg["render"]["dir"]) / PAGE
    renders.mkdir(parents=True)
    for name, age in (("old.mp4", 8), ("new.mp4", 1)):
        (renders / name).touch()
        os.utime(renders / name, (0, (now - timedelta(days=age)).timestamp()))
    publish.cleanup(cfg, s3, now)
    assert s3.deleted == [f"{PAGE}/old.mp4"]
    assert [f.name for f in renders.iterdir()] == ["new.mp4"]
