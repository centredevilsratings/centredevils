"""Learn: pull per-reel metrics, expose the top performers to script selection, write the weekly report."""
import logging
import math
from collections import Counter
from datetime import timedelta

from . import config, graph
from . import db as store

log = logging.getLogger(__name__)


def pull(cfg, db, graph_for, now):
    """Refresh views, reach, watch time and shares for recently published reels."""
    metrics = cfg["learn"]["metrics"]  # our column -> Graph metric name
    since = store.iso(now - timedelta(days=cfg["learn"]["lookback_days"]))
    for reel in db.execute("SELECT id, page, media_id FROM reels WHERE status='published' AND published_at>=?", (since,)).fetchall():
        try:
            got = graph.insights(graph_for(reel["page"])[0], reel["media_id"], list(metrics.values()))
        except graph.GraphError as e:
            log.warning("insights for reel %s failed: %s", reel["id"], e)
            continue
        db.execute("UPDATE reels SET views=?, reach=?, watch_time=?, shares=?, metrics_at=? WHERE id=?",
                   (*(got.get(metrics[c]) for c in ("views", "reach", "watch_time", "shares")), store.iso(now), reel["id"]))


def top(db, page, fraction):
    """The best `fraction` of a page's measured reels by views: their hooks, hook patterns and formats."""
    rows = db.execute("SELECT hook, hook_pattern, format, views FROM reels WHERE page=? AND views IS NOT NULL "
                      "ORDER BY views DESC", (page,)).fetchall()
    return rows[:math.ceil(len(rows) * fraction)]


def report(cfg, db, now):
    """Markdown report for the seven days up to now. Returns the file written."""
    since = store.iso(now - timedelta(days=7))
    out = [f"# Reel Factory weekly report: {(now - timedelta(days=7)).date()} to {now.date()}"]
    for page, p in cfg["pages"].items():
        reels = db.execute("SELECT * FROM reels WHERE page=? AND created_at>=?", (page, since)).fetchall()
        live = sorted((r for r in reels if r["status"] == "published"), key=lambda r: -(r["views"] or 0))
        status = Counter(r["status"] for r in reels)

        def total(col):
            return sum(r[col] or 0 for r in live)

        watched = [r["watch_time"] for r in live if r["watch_time"]]
        out += [f"\n## {p['handle']}",
                f"- Published {len(live)}, rejected {status['rejected']}, failed {status['failed']}, "
                f"waiting {status['approved'] + status['qa_passed'] + status['rendered']}",
                f"- Views {total('views'):,} | reach {total('reach'):,} | shares {total('shares'):,} | "
                f"avg watch time {sum(watched) / len(watched) / 1000 if watched else 0:.1f}s",
                "\n### Top reels", "| Views | Reach | Shares | Pattern | Format | Hook |", "|---|---|---|---|---|---|"]
        out += [f"| {r['views'] or 0:,} | {r['reach'] or 0:,} | {r['shares'] or 0:,} | {r['hook_pattern']} | {r['format']} | "
                f"{' / '.join(r['hook'].splitlines())} |" for r in live[:10]]
        winners = top(db, page, cfg["learn"]["top_fraction"])
        for title, col in (("hook patterns", "hook_pattern"), ("formats", "format")):
            counts = Counter(w[col] for w in winners).most_common()
            out.append(f"\n### Top 10% {title} (fed back into selection)\n" + (", ".join(f"{k} ({n})" for k, n in counts) or "none yet"))
        reasons = Counter((r["reason"] or "").split(":")[0] for r in reels if r["status"] in ("rejected", "failed"))
        out.append("\n### Rejections and failures\n" + ("\n".join(f"- {k}: {n}" for k, n in reasons.most_common()) or "none"))
    year, week, _ = now.isocalendar()
    file = config.path(cfg["learn"]["report_dir"]) / f"{year}-W{week:02d}.md"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("\n".join(out) + "\n", encoding="utf-8")
    return file
