"""CLI: python -m reel_factory [--dry-run] <stage>. Each stage is one timer in deploy/systemd."""
import argparse
import logging
import os
from datetime import datetime

from . import config, db, intake, learn, produce, publish, qa
from .graph import Graph
from .llm import LLM

STAGES = ["intake", "produce", "qa", "publish", "learn", "report", "approve", "now", "all"]


def post_now(cfg, conn, graph_for, llm, page, now, clip=None, about=None, **publish_args):
    """Make one reel for one page if none is waiting, then publish it immediately.
    With `clip`, the reel is made from that file of the operator's instead of a source page's clip."""
    one = {**cfg, "sources": {page: cfg["sources"][page]}, "pages": {page: cfg["pages"][page]}}
    if not conn.execute("SELECT 1 FROM reels WHERE page=? AND status='approved'", (page,)).fetchone():
        if clip:
            produce.from_file(one, conn, llm(), page, clip, about, now)
        else:
            intake.run(one, conn, graph_for, llm(), now)
            produce.run(one, conn, graph_for, llm(), now, limit=1)
        qa.run(one, conn)
    publish.one_now(cfg, conn, graph_for, page, **publish_args)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reel_factory")
    ap.add_argument("--dry-run", action="store_true", help="run every stage for real except the R2 upload and the publish")
    ap.add_argument("--config", help="path to config.yaml")
    ap.add_argument("stage", choices=STAGES)
    ap.add_argument("target", nargs="?", help="approve: the reel id; now: the page key, e.g. actorsmessup")
    ap.add_argument("--clip", help="now: make the reel from this video file of yours instead of a source page's clip")
    ap.add_argument("--about", help="with --clip: one line on what the clip shows; it becomes the research topic")
    args = ap.parse_args(argv)
    if bool(args.clip) != bool(args.about) or (args.clip and args.stage != "now"):
        ap.error("--clip and --about go together, with the now stage")
    if args.clip and not os.path.isfile(args.clip):
        ap.error(f"no such file: {args.clip}")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    cfg = config.load(args.config)
    conn = db.connect(cfg)
    now = datetime.now(cfg["tz"])
    clients = {}

    def graph_for(page):  # (client, ig_user_id); env var names are logged on a miss, values never
        if page not in clients:
            clients[page] = (Graph(os.environ[f"IG_ACCESS_TOKEN_{page.upper()}"], cfg["graph_api_version"]),
                             os.environ[f"IG_USER_ID_{page.upper()}"])
        return clients[page]

    run = {
        "intake": lambda: intake.run(cfg, conn, graph_for, LLM(cfg), now),
        "produce": lambda: produce.run(cfg, conn, graph_for, LLM(cfg), now),
        "qa": lambda: qa.run(cfg, conn),
        "publish": lambda: publish.run(cfg, conn, graph_for, dry_run=args.dry_run),
        "learn": lambda: learn.pull(cfg, conn, graph_for, now),
        "report": lambda: print(learn.report(cfg, conn, now)),
        "approve": lambda: conn.execute("UPDATE reels SET status='approved' WHERE id=? AND status='qa_passed'", (args.target,)),
        "now": lambda: post_now(cfg, conn, graph_for, lambda: LLM(cfg), args.target, now, clip=args.clip, about=args.about,
                                dry_run=args.dry_run),
    }
    for stage in (["intake", "produce", "qa", "publish"] if args.stage == "all" else [args.stage]):
        run[stage]()


if __name__ == "__main__":
    main()
