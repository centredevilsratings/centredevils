"""Publish approved reels evenly across the nightly window, never past the live API quota."""
import logging
import os
import time
from datetime import datetime, timedelta
from datetime import time as clock

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from . import config, graph
from . import db as store

log = logging.getLogger(__name__)
DAY = timedelta(days=1)


def r2():
    return boto3.client(
        "s3", endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com", region_name="auto",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"], aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        config=Config(retries={"max_attempts": 5, "mode": "standard"},
                      request_checksum_calculation="when_required", response_checksum_validation="when_required"))


def window(cfg, now):
    """(start, end) of the publish window that is running now, else the next one."""
    opens, closes = (clock.fromisoformat(t) for t in cfg["publish"]["window"])
    start = datetime.combine(now.date(), opens, now.tzinfo)
    length = (datetime.combine(now.date(), closes) - datetime.combine(now.date(), opens)) % DAY
    if now < start - DAY + length:  # after midnight, still inside the window that opened yesterday
        start -= DAY
    return start, start + length


def plan(cfg, db, page, start, end):
    """(published so far, reels still to go, slot times) for one page: n reels -> n evenly spaced slots."""
    done = db.execute("SELECT COUNT(*) FROM reels WHERE page=? AND status='published' AND published_at>=?",
                      (page, store.iso(start))).fetchone()[0]
    queue = db.execute("SELECT * FROM reels WHERE page=? AND status='approved' ORDER BY id", (page,)).fetchall()
    n = min(cfg["pages"][page]["daily_target"], done + len(queue))
    return done, queue[:n - done], [start + (end - start) * i / n for i in range(n)]


def publish_one(db, g, user_id, reel, s3, now, sleep):
    key = f"{reel['page']}/{reel['id']}.mp4"
    s3.upload_file(reel["render"], os.environ["R2_BUCKET"], key, ExtraArgs={"ContentType": "video/mp4"})
    db.execute("UPDATE reels SET r2_key=? WHERE id=?", (key, reel["id"]))
    container = graph.create_reel(g, user_id, f"{os.environ['R2_PUBLIC_BASE_URL'].rstrip('/')}/{key}", reel["caption"])
    graph.wait_ready(g, container, sleep)
    if config.killed():  # KILL dropped while Instagram was processing the upload
        return
    media_id = graph.publish(g, user_id, container)
    db.execute("UPDATE reels SET status='published', media_id=?, published_at=? WHERE id=?",
               (media_id, store.iso(now()), reel["id"]))
    log.info("published reel %s to %s as media %s", reel["id"], reel["page"], media_id)


def one_now(cfg, db, graph_for, page, s3=None, dry_run=False, sleep=time.sleep):
    """Publish a page's next approved reel right away. Same KILL and live-quota checks, no waiting for the window."""
    reel = db.execute("SELECT * FROM reels WHERE page=? AND status='approved' ORDER BY id LIMIT 1", (page,)).fetchone()
    g, user_id = graph_for(page)
    used, total = graph.quota(g, user_id)
    stop = ("KILL file present" if config.killed() else "no approved reel" if not reel
            else f"quota reached ({used}/{total})" if used >= total else "dry run" if dry_run else None)
    if stop:
        log.warning("%s: nothing published (%s)", page, stop)
        return
    publish_one(db, g, user_id, reel, s3 or r2(), lambda: datetime.now(cfg["tz"]), sleep)


def cleanup(cfg, s3, now):
    """Delete R2 objects and local renders older than the retention period."""
    cutoff = now - timedelta(days=cfg["publish"]["r2_retention_days"])
    for page in cfg["pages"]:  # only our own prefixes, in case the bucket is shared
        for listing in s3.get_paginator("list_objects_v2").paginate(Bucket=os.environ["R2_BUCKET"], Prefix=f"{page}/"):
            for obj in listing.get("Contents", []):
                if obj["LastModified"] < cutoff:
                    s3.delete_object(Bucket=os.environ["R2_BUCKET"], Key=obj["Key"])
    for file in config.path(cfg["render"]["dir"]).glob("*/*.mp4"):
        if file.stat().st_mtime < cutoff.timestamp():
            file.unlink()


def run(cfg, db, graph_for, s3=None, dry_run=False, now=None, sleep=time.sleep):
    now = now or (lambda: datetime.now(cfg["tz"]))
    start, end = window(cfg, now())
    if dry_run:  # everything except the upload and the publish: show the schedule and the live quota
        for page in cfg["pages"]:
            g, user_id = graph_for(page)
            done, queue, slots = plan(cfg, db, page, start, end)
            log.info("[dry-run] %s: quota %d/%d, %d to publish", page, *graph.quota(g, user_id), len(queue))
            for reel, slot in zip(queue, slots[done:]):
                log.info("[dry-run] %s reel %s at %s", page, reel["id"], slot.strftime("%H:%M"))
        return

    s3 = s3 or r2()
    cleanup(cfg, s3, now())
    quota_retry = {}  # page -> when to look at an exhausted quota again
    while now() < end:
        for page in cfg["pages"]:
            if config.killed():
                log.warning("KILL file present: publishing halted")
                return
            done, queue, slots = plan(cfg, db, page, start, end)
            if not queue or now() < max(slots[done], quota_retry.get(page, start)):
                continue
            reel = queue[0]
            try:
                g, user_id = graph_for(page)
                used, total = graph.quota(g, user_id)  # live quota before every publish; never exceed it
                if used >= total:
                    log.warning("%s: publishing quota reached (%d/%d)", page, used, total)
                    quota_retry[page] = now() + timedelta(minutes=10)
                    continue
                publish_one(db, g, user_id, reel, s3, now, sleep)
            except (graph.GraphError, BotoCoreError, ClientError, OSError) as e:
                log.error("reel %s failed to publish: %s", reel["id"], e)
                db.execute("UPDATE reels SET status='failed', reason=? WHERE id=?", (f"publish: {e}"[:500], reel["id"]))
        sleep(20)
