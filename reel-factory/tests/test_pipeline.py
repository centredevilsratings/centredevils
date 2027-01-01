"""Intake -> produce -> QA -> dry-run publish with fake Graph and Claude, real ffmpeg."""
import json
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from reel_factory import config, intake, learn, produce, publish, qa
from reel_factory.__main__ import post_now
from reel_factory.graph import GraphError
from reel_factory.llm import Label, LLMError

from conftest import add_reel


def media(i, product="REELS", **fields):
    return {"id": f"m{i}", "permalink": f"https://www.instagram.com/reel/{i}/", "media_product_type": product,
            "caption": f"caption {i}", "timestamp": "2026-12-30T10:00:00+0000", "like_count": 10, "comments_count": 5, **fields}


class FakeGraph:
    def __init__(self, items, views=True, clip_ids=("m1",)):
        self.items, self.views, self.clip_ids, self.calls = items, views, clip_ids, []

    def call(self, method, path, **params):
        self.calls.append((method, path, params))
        fields = params.get("fields", "")
        if "media_url" in fields:
            return {"business_discovery": {"media": {"data": [{"id": i, "media_url": f"https://cdn.example/{i}.mp4"} for i in self.clip_ids]}}}
        if "business_discovery" in fields:
            if "view_count" in fields and not self.views:
                raise GraphError("nonexisting field (view_count)", code=100)
            return {"business_discovery": {"media": {"data": self.items}}}
        return {"data": [{"quota_usage": 0, "config": {"quota_total": 100}}]}


class FakeLLM:
    def __init__(self, source_text="WHEN THE EXTRA FORGETS HIS ONE LINE"):
        self.source_text, self.scripted = source_text, []

    def classify(self, captions):
        return [Label(i=i, topic=f"topic of {c}", hook_pattern="story", format="clip_reaction") for i, c in enumerate(captions)]

    def look(self, jpeg):
        assert jpeg[:2] == b"\xff\xd8"  # a real JPEG frame grabbed from the clip
        return self.source_text, (0.0, 0.0, 1.0, 1.0)

    def script(self, trend, page, hook="", exemplars=()):
        self.scripted.append(trend["topic"])
        if "unverifiable" in trend["topic"]:
            raise LLMError("topic not verified (end_turn)")
        return SimpleNamespace(hook=hook or "Our own hook", caption="Film bloopers explained. #film",
                               sources=["https://a.example/1", "https://b.example/2"])


def run_pipeline(cfg, conn, clip, monkeypatch, g, llm):
    cfg["sources"] = {"actorsmessup": ["partner_page"]}
    monkeypatch.setattr(produce, "download", lambda url, dest: shutil.copy(clip, dest))
    now = datetime(2027, 1, 1, 15, 0, tzinfo=cfg["tz"])
    graph_for = lambda page: (g, "ig-user")  # noqa: E731
    intake.run(cfg, conn, graph_for, llm, now)
    produce.run(cfg, conn, graph_for, llm, now)
    qa.run(cfg, conn)
    publish.run(cfg, conn, graph_for, dry_run=True, now=lambda: now)
    return conn.execute("SELECT r.*, t.media_id AS src FROM reels r JOIN trends t ON t.id = r.trend_id ORDER BY t.media_id").fetchall()


def test_pipeline_end_to_end_in_dry_run(cfg, conn, clip, monkeypatch):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    g = FakeGraph([media(1, view_count=900_000), media(2, view_count=399_999), media(3, "FEED", view_count=5_000_000),
                   media(4, view_count=700_000), media(5, view_count=600_000, caption="unverifiable rumour"),
                   media(6, view_count=800_000, caption="a school shooting story")], clip_ids=("m1", "m5", "m6"))
    llm = FakeLLM()
    reels = {r["src"]: r for r in run_pipeline(cfg, conn, clip, monkeypatch, g, llm)}

    assert set(reels) == {"m1", "m4", "m5", "m6"}  # below-threshold reel and non-reel post never became trends
    good = reels["m1"]
    assert good["status"] == "approved"
    assert good["hook"] == "WHEN THE EXTRA FORGETS HIS ONE LINE"  # same on-screen text as the source clip
    assert good["caption"] == "Film bloopers explained. #film\n\n#ad"
    assert json.loads(good["sources"]) == ["https://a.example/1", "https://b.example/2"]
    assert qa.probe_fault(cfg, good["render"]) is None
    assert (reels["m4"]["status"], reels["m4"]["reason"]) == ("rejected", "source clip not available from the API")
    assert (reels["m5"]["status"], reels["m5"]["reason"]) == ("rejected", "script: topic not verified (end_turn)")
    assert (reels["m6"]["status"], reels["m6"]["reason"]) == ("rejected", "blocklist: school shooting")
    assert "topic of a school shooting story" not in llm.scripted  # blocklisted before any LLM spend

    intake_calls = [c for c in g.calls if "view_count" in c[2].get("fields", "")]
    assert intake_calls and all("media_url" not in c[2]["fields"] for c in intake_calls)  # intake reads metadata only
    assert all(method == "GET" for method, _, _ in g.calls)  # dry run: nothing created or published
    assert not list(Path(cfg["render"]["dir"]).rglob("*.src"))  # downloaded source clips are deleted after the render


def test_intake_falls_back_to_likes_plus_comments_without_view_count(cfg, conn, clip, monkeypatch):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    g = FakeGraph([media(1, like_count=19_000, comments_count=1_000), media(2, like_count=19_000, comments_count=999)], views=False)
    run_pipeline(cfg, conn, clip, monkeypatch, g, FakeLLM())
    assert [(t["media_id"], t["views"], t["score"]) for t in conn.execute("SELECT * FROM trends")] == [("m1", None, 20_000)]


def test_clip_without_on_screen_text_gets_our_own_hook(cfg, conn, clip, monkeypatch):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    reels = run_pipeline(cfg, conn, clip, monkeypatch, FakeGraph([media(1, view_count=900_000)]), FakeLLM(source_text=""))
    assert reels[0]["hook"] == "Our own hook"


def test_top_tenth_of_our_reels_steers_what_gets_made_first(cfg, conn, clip, monkeypatch):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    cfg["pages"]["actorsmessup"]["daily_target"] = 1
    for views in range(1, 11):  # ten measured reels; the single best one is an 'explainer'
        add_reel(conn, status="published", views=views * 1000, format="explainer" if views == 10 else "meme",
                 hook_pattern="question", created_at="2026-12-01T00:00:00+00:00", trend_id=100 + views)
    assert [w["format"] for w in learn.top(conn, "actorsmessup", 0.10)] == ["explainer"]

    class Labels(FakeLLM):
        def classify(self, captions):
            return [Label(i=i, topic=c, hook_pattern="story", format="explainer" if "explained" in c else "meme")
                    for i, c in enumerate(captions)]

    g = FakeGraph([media(1, view_count=2_000_000, caption="a meme"), media(2, view_count=500_000, caption="history explained")],
                  clip_ids=("m1", "m2"))
    reels = run_pipeline(cfg, conn, clip, monkeypatch, g, Labels())
    made = [r["src"] for r in reels if r["created_at"] > "2027"]
    assert made == ["m2"]  # the winning format beats the higher-scoring trend for the one slot


class PublishingGraph(FakeGraph):
    used, total = 0, 100

    def call(self, method, path, **params):
        if path.endswith("content_publishing_limit"):
            self.calls.append((method, path, params))
            return {"data": [{"quota_usage": self.used, "config": {"quota_total": self.total}}]}
        if method == "POST" or "status_code" in params.get("fields", ""):
            self.calls.append((method, path, params))
            return {"id": "live-media-1", "status_code": "FINISHED"}
        return super().call(method, path, **params)


def post_one(cfg, conn, src, monkeypatch, g, **kw):
    cfg["render"].update(min_seconds=2, max_seconds=3)
    monkeypatch.setattr(produce, "download", lambda url, dest: shutil.copy(src, dest))
    uploads = SimpleNamespace(upload_file=lambda *a, **k: uploads.keys.append(a[2]), keys=[])
    post_now(cfg, conn, lambda page: (g, "ig-user"), FakeLLM, "actorsmessup", datetime(2027, 1, 1, 12, 0, tzinfo=cfg["tz"]),
             s3=uploads, sleep=lambda s: None, **kw)
    return [tuple(r) for r in conn.execute("SELECT status, media_id FROM reels WHERE status != 'rejected'")], uploads.keys


def test_now_makes_one_reel_and_publishes_it_immediately(cfg, conn, clip, monkeypatch):
    g = PublishingGraph([media(1, view_count=900_000), media(2, view_count=800_000)], clip_ids=("m1", "m2"))
    assert post_one(cfg, conn, clip, monkeypatch, g) == ([("published", "live-media-1")], ["actorsmessup/1.mp4"])
    paths = [path for _, path, _ in g.calls]
    assert paths.index("ig-user/content_publishing_limit") < paths.index("ig-user/media") < paths.index("ig-user/media_publish")


def test_now_respects_quota_kill_and_dry_run(cfg, conn, clip, monkeypatch):
    g = PublishingGraph([media(1, view_count=900_000)])
    g.used = 100
    assert post_one(cfg, conn, clip, monkeypatch, g) == ([("approved", None)], [])  # made, but the quota is spent
    g.used = 0
    assert post_one(cfg, conn, clip, monkeypatch, g, dry_run=True) == ([("approved", None)], [])
    (config.ROOT / "KILL").touch()
    assert post_one(cfg, conn, clip, monkeypatch, g) == ([("approved", None)], [])
    assert not [c for c in g.calls if c[0] == "POST"]


def test_now_with_a_clip_file_makes_the_reel_from_it_without_touching_source_pages(cfg, conn, clip, monkeypatch, tmp_path):
    mine = shutil.copy(clip, tmp_path / "mine.mp4")
    g = PublishingGraph([media(1, view_count=900_000)])
    monkeypatch.setattr(produce.requests, "get", None)  # any download attempt would blow up

    def post(about, **kw):
        return post_one(cfg, conn, clip, monkeypatch, g, clip=mine, about=about, **kw)[0]

    assert post("unverifiable rumour") == []  # rejected reels are not listed as waiting...
    assert conn.execute("SELECT status FROM reels").fetchone()["status"] == "rejected"
    assert post("an extra forgets his line", dry_run=True) == [("approved", None)]  # ...and a better description retries
    assert post("an extra forgets his line") == [("published", "live-media-1")]
    assert post("an extra forgets his line") == [("published", "live-media-1")]  # the same file is not posted twice
    assert Path(mine).exists() and not any("business_discovery" in c[2].get("fields", "") for c in g.calls)
    assert [t["permalink"] for t in conn.execute("SELECT permalink FROM trends")] == [Path(mine).resolve().as_uri()]
