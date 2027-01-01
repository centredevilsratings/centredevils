"""Script + render: turn each kept trend into a rendered reel, best-performing formats first."""
import json
import logging
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
import requests

from . import config, graph, learn, qa, render
from . import db as store

log = logging.getLogger(__name__)
MAX_CLIP_BYTES = 300 * 2**20


def download(url, dest):
    """Fetch a source clip to a temp file for the render; the caller deletes it straight after."""
    if not url.startswith("https://"):
        raise ValueError("clip URL is not https")
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        size = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                size += len(chunk)
                if size > MAX_CLIP_BYTES:
                    raise ValueError("clip larger than 300 MB")
                f.write(chunk)


def make(cfg, llm, page, trend, url, exemplars, terms, fetch=None):
    """One trend -> one rendered reel. Returns the reel's fields, or None to try again on a later run.
    `fetch(url, dest)` puts the clip at dest; the default downloads it."""
    def rejected(reason):
        return {"status": "rejected", "reason": reason}

    if hit := qa.blocked(trend["topic"], terms):  # before spending on the LLM
        return rejected(f"blocklist: {hit}")
    if not url:
        return rejected("source clip not available from the API")
    out = config.path(cfg["render"]["dir"]) / page / f"{trend['id']}.mp4"
    clip = out.with_suffix(".src")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        (fetch or download)(url, clip)
        # shortcut: one frame at 1s decides text and crop, sample several if sources animate their headline in
        text, crop = llm.look(render.grab_frame(clip))
        s = llm.script(trend, cfg["pages"][page], text, exemplars)
        render.render(cfg, page, s.hook, clip, out, crop)
    except (requests.RequestException, anthropic.APIError) as e:  # outage or rate limit, not the trend's fault
        log.warning("trend %s deferred: %s", trend["id"], e)
        return None
    except render.TextOverflow:
        return rejected("text overflows card")
    except subprocess.SubprocessError as e:
        return rejected("render: " + (getattr(e, "stderr", None) or b"timed out").decode(errors="replace")[-300:])
    except ValueError as e:  # unverifiable topic, refusal, malformed output, unusable clip
        return rejected(f"script: {e}")
    finally:
        clip.unlink(missing_ok=True)
    caption = "\n\n".join(filter(None, [s.caption.strip(), cfg["sponsor"].get("caption_tag")]))
    return {"status": "rendered", "hook": s.hook, "caption": caption,
            "sources": json.dumps(s.sources), "render": str(out)}


def record(db, page, trend, fields, now):
    store.insert(db, "reels", page=page, trend_id=trend["id"], topic=trend["topic"], hook_pattern=trend["hook_pattern"],
                 format=trend["format"], created_at=store.iso(now), **fields)
    log.info("trend %s (%s): %s", trend["id"], page, fields.get("reason") or "rendered")


def from_file(cfg, db, llm, page, file, about, now):
    """One reel from a clip file the operator supplies and describes, in place of a source page's clip.
    The file itself is only read: the render works on a copy."""
    uri = Path(file).resolve().as_uri()
    old = db.execute("SELECT t.id, r.status FROM trends t LEFT JOIN reels r ON r.trend_id = t.id "
                     "WHERE t.page=? AND t.permalink=?", (page, uri)).fetchone()
    if old and old["status"] not in (None, "rejected"):
        return log.warning("%s: a reel from %s already exists (%s)", page, file, old["status"])
    if old:  # a rejected try is replaced, so a better description can be given
        db.execute("DELETE FROM reels WHERE trend_id=?", (old["id"],))
        db.execute("DELETE FROM trends WHERE id=?", (old["id"],))
    label = llm.classify([about])[0]
    if not label:
        raise ValueError("could not work out a topic from the description")
    store.insert(db, "trends", page=page, account="", media_id="", permalink=uri, caption=about, score=0,
                 length=len(about.split()), topic=label.topic, hook_pattern=label.hook_pattern, format=label.format,
                 seen_at=store.iso(now))
    trend = db.execute("SELECT * FROM trends WHERE page=? AND permalink=?", (page, uri)).fetchone()
    fields = make(cfg, llm, page, trend, str(file), [], qa.blocklist(cfg), fetch=shutil.copy)
    if fields:
        record(db, page, trend, fields, now)
    else:  # outage: leave no reel-less trend behind for the nightly run to look up on Instagram
        db.execute("DELETE FROM trends WHERE id=?", (trend["id"],))


def run(cfg, db, graph_for, llm, now, limit=None):
    """Make reels up to each page's daily_target; with `limit`, that many more regardless of today's count."""
    terms = qa.blocklist(cfg)
    midnight = store.iso(now.replace(hour=0, minute=0, second=0, microsecond=0))
    for page, p in cfg["pages"].items():
        g, user_id = graph_for(page)
        winners = learn.top(db, page, cfg["learn"]["top_fraction"])
        formats, patterns = {w["format"] for w in winners}, {w["hook_pattern"] for w in winners}
        todo = db.execute("SELECT t.* FROM trends t LEFT JOIN reels r ON r.trend_id = t.id "
                          "WHERE t.page=? AND r.id IS NULL AND t.topic IS NOT NULL ORDER BY t.score DESC", (page,)).fetchall()
        # Feedback loop: trends matching the top 10% of our own formats/hook patterns go first (stable sort keeps score order).
        todo.sort(key=lambda t: not (t["format"] in formats or t["hook_pattern"] in patterns))
        urls = {}  # account -> {media_id: url}; None when the lookup failed and the account is skipped this run

        def made():
            return db.execute("SELECT COUNT(*) FROM reels WHERE page=? AND created_at>=? AND status!='rejected'",
                              (page, midnight)).fetchone()[0]

        target = made() + limit if limit else p["daily_target"]
        while todo and (room := target - made()) > 0:
            batch, todo = todo[:room], todo[room:]
            jobs = []
            for t in batch:
                if t["account"] not in urls:
                    try:
                        urls[t["account"]] = graph.clip_urls(g, user_id, t["account"], cfg["intake"]["media_per_account"])
                    except graph.GraphError as e:
                        log.warning("clip lookup for %s failed: %s", t["account"], e)
                        urls[t["account"]] = None
                if urls[t["account"]] is not None:
                    jobs.append((t, urls[t["account"]].get(t["media_id"])))
            with ThreadPoolExecutor(cfg["render"]["workers"]) as pool:
                results = pool.map(lambda job: make(cfg, llm, page, *job, [w["hook"] for w in winners], terms), jobs)
                for (t, _), fields in zip(jobs, results):
                    if fields:
                        record(db, page, t, fields, now)
