"""Trend intake: read reference accounts' recent reels (metadata only) and keep the ones above the bar."""
import logging

from . import db as store
from . import graph

log = logging.getLogger(__name__)


def run(cfg, db, graph_for, llm, now):
    c = cfg["intake"]
    for page, accounts in cfg["sources"].items():
        g, user_id = graph_for(page)
        for account in accounts:
            try:
                reels = graph.recent_reels(g, user_id, account, c["media_per_account"])
            except graph.GraphError as e:
                log.warning("intake %s <- %s skipped: %s", page, account, e)
                continue
            for m in reels:
                views, likes, comments = m.get("view_count"), m.get("like_count") or 0, m.get("comments_count") or 0
                score, bar = (likes + comments, c["min_likes_comments"]) if views is None else (views, c["min_views"])
                if score >= bar and m.get("caption"):
                    store.insert(db, "trends", page=page, account=account, media_id=m["id"], permalink=m["permalink"],
                                 caption=m["caption"], posted_at=m.get("timestamp"), views=views, likes=likes,
                                 comments=comments, score=score, length=len(m["caption"].split()), seen_at=store.iso(now))

    # Label after all fetching, so an LLM failure loses nothing: unlabelled rows are picked up next run.
    new = db.execute("SELECT id, caption FROM trends WHERE topic IS NULL").fetchall()
    for start in range(0, len(new), 40):
        chunk = new[start:start + 40]
        for row, label in zip(chunk, llm.classify([r["caption"] for r in chunk])):
            if label:
                db.execute("UPDATE trends SET topic=?, hook_pattern=?, format=? WHERE id=?",
                           (label.topic, label.hook_pattern, label.format, row["id"]))
    log.info("intake: %d new trends", len(new))
