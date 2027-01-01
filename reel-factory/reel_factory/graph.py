"""Instagram Graph API: one retrying client plus the handful of calls the pipeline needs."""
import logging
import random
import time

import requests

log = logging.getLogger(__name__)
TREND_FIELDS = "id,caption,comments_count,like_count,view_count,media_product_type,permalink,timestamp"


class GraphError(RuntimeError):
    def __init__(self, message, code=None, transient=False):
        super().__init__(message)
        self.code, self.transient = code, transient


class Graph:
    def __init__(self, token, version, attempts=5, sleep=time.sleep):
        self._http = requests.Session()
        # Header, not query string: the token never ends up in a URL, an exception or a log line.
        self._http.headers["Authorization"] = f"Bearer {token}"
        self._base = f"https://graph.facebook.com/{version}"
        self._attempts, self._sleep = attempts, sleep

    def call(self, method, path, **params):
        """Request with exponential backoff on network errors, 429/5xx and errors Meta marks transient."""
        for attempt in range(self._attempts):
            try:
                r = self._http.request(method, f"{self._base}/{path}", timeout=60,
                                       **{"params" if method == "GET" else "data": params})
                body = r.json()
            except (requests.RequestException, ValueError) as e:
                err = GraphError(f"{type(e).__name__}: {e}", transient=True)
            else:
                e = body.get("error") if isinstance(body, dict) else None
                if r.ok and not e:
                    return body
                e = e or {}
                err = GraphError(e.get("message", f"HTTP {r.status_code}"), e.get("code"),
                                 r.status_code >= 500 or r.status_code == 429
                                 or bool(e.get("is_transient")) or e.get("code") in (1, 2))
            if not err.transient or attempt == self._attempts - 1:
                raise err
            delay = 2 ** attempt + random.random()
            log.warning("graph %s %s failed (%s); retry in %.0fs", method, path, err, delay)
            self._sleep(delay)


def _discover(g, user_id, username, limit, fields):
    query = f"business_discovery.username({username}){{media.limit({limit}){{{fields}}}}}"
    return g.call("GET", user_id, fields=query)["business_discovery"].get("media", {}).get("data", [])


def recent_reels(g, user_id, username, limit):
    """Recent reels of a reference account. Metadata only: media_url is never requested here."""
    try:
        media = _discover(g, user_id, username, limit, TREND_FIELDS)
    except GraphError as e:
        if e.code != 100:  # 100 = invalid parameter, i.e. view_count is not exposed on this version
            raise
        media = _discover(g, user_id, username, limit, TREND_FIELDS.replace("view_count,", ""))
    return [m for m in media if m.get("media_product_type") == "REELS"]


def clip_urls(g, user_id, username, limit):
    """{media_id: media_url} for a reference account. Meta omits media_url on media it has flagged for copyright."""
    return {m["id"]: m["media_url"] for m in _discover(g, user_id, username, limit, "id,media_url") if m.get("media_url")}


def quota(g, user_id):
    """(used, total) API publishes in the rolling 24 hours."""
    d = g.call("GET", f"{user_id}/content_publishing_limit", fields="quota_usage,config")["data"][0]
    return d["quota_usage"], d["config"]["quota_total"]


def create_reel(g, user_id, video_url, caption):
    return g.call("POST", f"{user_id}/media", media_type="REELS", video_url=video_url,
                  caption=caption, share_to_feed="true")["id"]


def wait_ready(g, container, sleep=time.sleep, tries=60):
    for _ in range(tries):
        s = g.call("GET", container, fields="status_code,status")
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise GraphError(f"container {s['status_code']}: {s.get('status')}")
        sleep(10)
    raise GraphError("container still processing after 10 minutes")


def publish(g, user_id, container):
    # A container publishes once, so a retry after a lost response cannot double-post;
    # it fails instead and the reel is marked failed for a human to check.
    return g.call("POST", f"{user_id}/media_publish", creation_id=container)["id"]


def insights(g, media_id, metrics):
    data = g.call("GET", f"{media_id}/insights", metric=",".join(metrics))["data"]
    return {d["name"]: (d.get("total_value") or (d.get("values") or [{}])[0]).get("value") for d in data}
