"""CLI: python -m reel_factory [--dry-run] <stage>. Each stage is one timer in deploy/systemd."""
import argparse
import logging
import os
from datetime import datetime

from . import config, db, intake, learn, produce, publish, qa
from .graph import Graph
from .llm import LLM

STAGES = ["intake", "produce", "qa", "publish", "learn", "report", "approve", "all"]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reel_factory")
    ap.add_argument("--dry-run", action="store_true", help="run every stage for real except the R2 upload and the publish")
    ap.add_argument("--config", help="path to config.yaml")
    ap.add_argument("stage", choices=STAGES)
    ap.add_argument("reel_id", nargs="?", type=int, help="for approve: the reel to approve")
    args = ap.parse_args(argv)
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
        "approve": lambda: conn.execute("UPDATE reels SET status='approved' WHERE id=? AND status='qa_passed'", (args.reel_id,)),
    }
    for stage in (["intake", "produce", "qa", "publish"] if args.stage == "all" else [args.stage]):
        run[stage]()


if __name__ == "__main__":
    main()
