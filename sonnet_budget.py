"""
Daily USD spend cap and model selection for every Claude call in the bot.

Spend is tracked in SQLite per UTC day. The cap is enforced by
reservation: before a call, reserve() books a worst-case cost estimate;
a call is refused if today's recorded spend + all in-flight reservations
+ its own estimate would exceed the cap. After the call, settle() swaps
the reservation for the real cost. Because concurrent calls count each
other's reservations, several calls starting at once can't jointly push
spend over the cap the way a plain "check spend, then call" did.
"""

from __future__ import annotations

import datetime as _dt
import logging
import os
import sqlite3
import threading

log = logging.getLogger("football-bot.budget")

# Operator's hard ceiling. SONNET_DAILY_CAP_USD can lower the cap but never
# raise it above MAX_DAILY_CAP_USD, so a stale Render value (it was once set
# to 25) can't lift spend past this. Raising it needs a code change.
MAX_DAILY_CAP_USD = 17.0
DAILY_CAP_USD = min(
    float(os.environ.get("SONNET_DAILY_CAP_USD", MAX_DAILY_CAP_USD)),
    MAX_DAILY_CAP_USD,
)

# Separate sub-cap for the interactive #bot-chat assistant. Interactive
# calls also charge the main DAILY_CAP_USD, so a chatty day can't blow the
# total budget — but this sub-cap keeps chat alone from starving the
# auto-drafter even within the main cap.
INTERACTIVE_DAILY_CAP_USD = float(
    os.environ.get("INTERACTIVE_DAILY_CAP_USD", "5.0")
)
DB_PATH = os.environ.get("DB_PATH", "/data/football_ops_v2.db")

# The one Claude model every call site uses (CLAUDE_MODEL overrides).
# resolve_model() probes it at startup and walks down _FALLBACKS if the API
# rejects it, so a bad ID degrades instead of breaking the bot.
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
_FALLBACKS = ["claude-sonnet-5", "claude-sonnet-4-6"]
_active_model = CLAUDE_MODEL

# List prices, USD per 1M (input, output) tokens. Cache write is 1.25x
# input, cache read 0.1x. An unlisted model is costed at the dearest listed
# rate so the cap never under-counts. CLAUDE_PRICE_*_PER_M override.
_MODEL_PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-4-6": (3.00, 15.00),
}
_WEB_SEARCH_FEE = 0.01  # $10 per 1,000 searches

# Sonnet 5.5 rejects thinking={"type": "disabled"} with a 400; its lowest
# setting is "between_tools". Older models don't accept "between_tools".
_BETWEEN_TOOLS_MODELS = {"claude-sonnet-5-5"}


def model() -> str:
    return _active_model


def thinking_config() -> dict:
    if _active_model in _BETWEEN_TOOLS_MODELS:
        return {"type": "between_tools"}
    return {"type": "disabled"}


def resolve_model(client) -> str:
    global _active_model
    for candidate in [CLAUDE_MODEL] + [m for m in _FALLBACKS if m != CLAUDE_MODEL]:
        try:
            client.models.retrieve(candidate)
            _active_model = candidate
            break
        except Exception as e:
            log.error(f"Claude model {candidate!r} unavailable ({e})")
    else:
        _active_model = CLAUDE_MODEL
        log.error("No model probe succeeded; keeping configured model")
    inp, out = _prices()
    log.info(f"Claude model: {_active_model} | ${inp * 1e6:.2f}/${out * 1e6:.2f} "
             f"per 1M in/out | daily cap ${DAILY_CAP_USD:.2f} "
             f"(interactive ${INTERACTIVE_DAILY_CAP_USD:.2f})")
    return _active_model


def _prices() -> tuple[float, float]:
    """(input, output) USD per token for the active model."""
    worst = max(_MODEL_PRICES.values())
    inp, out = _MODEL_PRICES.get(_active_model, worst)
    inp = float(os.environ.get("CLAUDE_PRICE_INPUT_PER_M", inp))
    out = float(os.environ.get("CLAUDE_PRICE_OUTPUT_PER_M", out))
    return inp / 1_000_000, out / 1_000_000


_LOCK = threading.Lock()
# In-flight reservations (process-local; the bot runs as one process).
_outstanding = {"main": 0.0, "interactive": 0.0}


def _today() -> str:
    return _dt.datetime.utcnow().strftime("%Y-%m-%d")


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.execute(
        "CREATE TABLE IF NOT EXISTS sonnet_spend("
        " day TEXT PRIMARY KEY,"
        " input_tokens INTEGER NOT NULL DEFAULT 0,"
        " output_tokens INTEGER NOT NULL DEFAULT 0,"
        " cache_creation_tokens INTEGER NOT NULL DEFAULT 0,"
        " cache_read_tokens INTEGER NOT NULL DEFAULT 0,"
        " usd_spent REAL NOT NULL DEFAULT 0.0,"
        " calls INTEGER NOT NULL DEFAULT 0)"
    )
    # Interactive sub-budget — separate counter so a chatty operator can't
    # starve the auto-drafter even when total spend is under the main cap.
    c.execute(
        "CREATE TABLE IF NOT EXISTS sonnet_spend_interactive("
        " day TEXT PRIMARY KEY,"
        " usd_spent REAL NOT NULL DEFAULT 0.0,"
        " calls INTEGER NOT NULL DEFAULT 0)"
    )
    return c


def _cost(input_t: int, output_t: int, cache_create_t: int, cache_read_t: int,
          searches: int = 0) -> float:
    inp, out = _prices()
    return (
        input_t * inp
        + output_t * out
        + cache_create_t * inp * 1.25
        + cache_read_t * inp * 0.10
        + searches * _WEB_SEARCH_FEE
    )


def estimate_usd(*texts: str, max_tokens: int, searches: int = 0,
                 search_result_tokens: int = 20_000) -> float:
    """Worst-case cost of one call, for reserve().

    Input tokens are bounded by UTF-8 bytes (every token covers at least
    one byte) plus a fixed overhead for message framing, all priced at the
    cache-write rate — the dearest input rate — and output at max_tokens.
    For non-search calls that is a true upper bound. With web search, each
    search is assumed to add `search_result_tokens` of results, re-read on
    every later model turn in the same request; that part is an estimate,
    since result size isn't knowable up front.
    """
    inp, out = _prices()
    prompt = sum(len((t or "").encode("utf-8")) for t in texts) + 500
    turns = searches + 1
    in_tokens = prompt * turns + search_result_tokens * searches * turns // 2
    return in_tokens * inp * 1.25 + max_tokens * out + searches * _WEB_SEARCH_FEE


def _spent_locked(c: sqlite3.Connection, table: str) -> float:
    row = c.execute(f"SELECT usd_spent FROM {table} WHERE day=?",
                    (_today(),)).fetchone()
    return float(row[0]) if row else 0.0


def reserve(estimate: float, *, interactive: bool = False) -> bool:
    """Book `estimate` against today's cap. False = refused (would exceed)."""
    with _LOCK:
        with _conn() as c:
            main = _spent_locked(c, "sonnet_spend")
            if main + _outstanding["main"] + estimate > DAILY_CAP_USD:
                return False
            if interactive:
                inter = _spent_locked(c, "sonnet_spend_interactive")
                if (inter + _outstanding["interactive"] + estimate
                        > INTERACTIVE_DAILY_CAP_USD):
                    return False
        _outstanding["main"] += estimate
        if interactive:
            _outstanding["interactive"] += estimate
    return True


def settle(estimate: float, usage=None, *, interactive: bool = False) -> None:
    """Release a reservation and record the call's real cost (if it ran)."""
    try:
        if usage is not None:
            record_usage(usage, interactive=interactive)
    finally:
        with _LOCK:
            _outstanding["main"] = max(0.0, _outstanding["main"] - estimate)
            if interactive:
                _outstanding["interactive"] = max(
                    0.0, _outstanding["interactive"] - estimate)


def daily_spend_usd() -> float:
    """Return today's UTC-day Sonnet spend in USD (0.0 if nothing yet)."""
    with _LOCK:
        with _conn() as c:
            row = c.execute(
                "SELECT usd_spent FROM sonnet_spend WHERE day=?",
                (_today(),),
            ).fetchone()
    return float(row[0]) if row else 0.0


def under_budget() -> tuple[bool, float]:
    """(ok_to_call, spent_usd). ok_to_call is False once we're at/over cap."""
    spent = daily_spend_usd()
    return (spent < DAILY_CAP_USD, spent)


def record_usage(usage, *, interactive: bool = False) -> float:
    """Record one Claude call's usage on today's row. Returns new total USD.

    `usage` is the response.usage object from the anthropic SDK — has
    `input_tokens`, `output_tokens`, `cache_creation_input_tokens`,
    `cache_read_input_tokens`. Missing/None fields treated as 0.

    When `interactive=True`, the call ALSO charges the interactive sub-cap
    table (in addition to the main one) — interactive calls hit both, so
    they can't blow either budget.
    """
    inp = int(getattr(usage, "input_tokens", 0) or 0)
    out = int(getattr(usage, "output_tokens", 0) or 0)
    cwrite = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
    cread = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
    searches = int(getattr(getattr(usage, "server_tool_use", None),
                           "web_search_requests", 0) or 0)
    delta = _cost(inp, out, cwrite, cread, searches)
    day = _today()
    with _LOCK:
        with _conn() as c:
            c.execute(
                "INSERT INTO sonnet_spend(day, input_tokens, output_tokens, "
                "cache_creation_tokens, cache_read_tokens, usd_spent, calls) "
                "VALUES(?,?,?,?,?,?,1) "
                "ON CONFLICT(day) DO UPDATE SET "
                " input_tokens=input_tokens+excluded.input_tokens,"
                " output_tokens=output_tokens+excluded.output_tokens,"
                " cache_creation_tokens=cache_creation_tokens"
                "  +excluded.cache_creation_tokens,"
                " cache_read_tokens=cache_read_tokens+excluded.cache_read_tokens,"
                " usd_spent=usd_spent+excluded.usd_spent,"
                " calls=calls+1",
                (day, inp, out, cwrite, cread, delta),
            )
            if interactive:
                c.execute(
                    "INSERT INTO sonnet_spend_interactive(day, usd_spent, calls)"
                    " VALUES(?,?,1) "
                    "ON CONFLICT(day) DO UPDATE SET "
                    " usd_spent=usd_spent+excluded.usd_spent, calls=calls+1",
                    (day, delta),
                )
            total = c.execute(
                "SELECT usd_spent FROM sonnet_spend WHERE day=?", (day,)
            ).fetchone()[0]
    return float(total)


def interactive_daily_spend_usd() -> float:
    """Today's UTC-day spend on interactive #bot-chat calls."""
    with _LOCK:
        with _conn() as c:
            row = c.execute(
                "SELECT usd_spent FROM sonnet_spend_interactive WHERE day=?",
                (_today(),),
            ).fetchone()
    return float(row[0]) if row else 0.0


def interactive_under_budget() -> tuple[bool, float, float]:
    """Returns (ok_to_call, interactive_spent_usd, main_spent_usd).

    Interactive calls must be under BOTH the interactive sub-cap AND the
    main cap. ok_to_call is True only when both hold.
    """
    interactive_spent = interactive_daily_spend_usd()
    main_spent = daily_spend_usd()
    ok = (
        interactive_spent < INTERACTIVE_DAILY_CAP_USD
        and main_spent < DAILY_CAP_USD
    )
    return (ok, interactive_spent, main_spent)
