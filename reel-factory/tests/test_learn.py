from datetime import datetime

from conftest import add_reel
from reel_factory import learn


class FakeGraph:
    def call(self, method, path, **params):
        assert params["metric"] == "views,reach,ig_reels_avg_watch_time,shares"
        return {"data": [{"name": "views", "values": [{"value": 5000}]}, {"name": "reach", "total_value": {"value": 4000}},
                         {"name": "ig_reels_avg_watch_time", "values": [{"value": 6500}]}, {"name": "shares", "values": [{"value": 12}]}]}


def test_metrics_are_pulled_and_reported(cfg, conn):
    now = datetime(2027, 1, 4, 14, 0, tzinfo=cfg["tz"])
    add_reel(conn, status="published", media_id="m1", published_at="2027-01-02T16:00:00+00:00", created_at="2027-01-02T11:30:00+00:00")
    add_reel(conn, status="rejected", reason="blocklist: rape", created_at="2027-01-02T11:30:00+00:00")
    learn.pull(cfg, conn, lambda page: (FakeGraph(), "ig-user"), now)
    assert tuple(conn.execute("SELECT views, reach, watch_time, shares FROM reels WHERE id=1").fetchone()) == (5000, 4000, 6500, 12)

    report = learn.report(cfg, conn, now).read_text()
    assert "Published 1, rejected 1, failed 0" in report
    assert "Views 5,000 | reach 4,000 | shares 12 | avg watch time 6.5s" in report
    assert "- blocklist: 1" in report and "story (1)" in report


def test_top_is_the_best_tenth_by_views(conn):
    for views in range(1, 21):
        add_reel(conn, status="published", views=views)
    add_reel(conn, status="published")  # not measured yet: ignored
    assert [r["views"] for r in learn.top(conn, "actorsmessup", 0.10)] == [20, 19]
    assert learn.top(conn, "acrossthenews", 0.10) == []
