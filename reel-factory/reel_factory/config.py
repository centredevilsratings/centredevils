"""Config loading. Secrets live in env vars only; nothing here reads or logs them."""
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent.parent


def path(rel):
    return ROOT / rel


def load(file=None):
    cfg = yaml.safe_load(Path(file or path("config.yaml")).read_text(encoding="utf-8"))
    sources = yaml.safe_load(path("config/sources.yaml").read_text(encoding="utf-8"))
    cfg["sources"] = {page: [a.lstrip("@") for a in accounts] for page, accounts in sources.items()}
    cfg["tz"] = ZoneInfo(cfg["timezone"])
    return cfg


def killed():
    """A KILL file halts publishing. Checked beside the code and one level up (the git root when this is a subfolder)."""
    return any((d / "KILL").exists() for d in (ROOT, ROOT.parent))
