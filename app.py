"""
Polymarket Sports Odds Finder V3.2
----------------------------------
Screening tool, not a bettor. Produces ONE ranked view of today's best-fit
sporting markets (team winners, lines, totals, allowlisted player props) and a
compact slate (~14) for LLM analysis. The tool filters and scores; the LLM
judges each pick. Nothing here estimates fair value or edge.

Pipeline (replaces the V2.2 winners-only / standard split):

    discover -> normalize+classify -> admit (gates) -> score -> select slate

  discover   One source: Gamma /events/keyset, sliced into time buckets and
             paged in parallel, plus live=true. One cache of every class.
  classify   classify() -> winner | line | total | prop, else rejected with a
             counted reason. Props are admitted only by typed allowlist.
  admit      Class-aware hard gates (outer price bounds, liquidity floor,
             spread cap, time window). Every rejection is counted and returned.
  score      One function; weights in WEIGHTS. Components are 0-1:
             price fit, depth, friction, activity, class prior.
  select     Greedy by score with per-game / per-class / per-sport caps.

Payload facts verified against the live Gamma response (2026-12):
  - bestBid / bestAsk / spread / volume24hr / liquidityNum / sportsMarketType
    and market-level gameStartTime are present on market objects.
  - bestBid / bestAsk describe outcome 0 only. Outcome 1 of a binary market is
    ask = 1 - bestBid, bid = 1 - bestAsk.
  - Some markets have no bestBid (one-sided book) and spread 0.9+. Those are
    rejected by the spread gate, not scored.
  - Child events (halftime, exact score, props) carry parentEventId. The
    per-game cap groups parent and children under one game id.
  - Event `live` can be true while gameStartTime is still in the future, so
    live always requires start <= now.

V3.1: optional exact-match league filter (`league` param, repeatable) applied as the LAST
admission gate, so `league_hidden` reports only markets that passed every other gate;
`league_pool` lists eligible markets per league for the UI chips; `price_basis=ask|mid`
selects what the price gate tests (the score always uses the ask).

Time model: "today" = now until 04:00 local (late West Coast starts count as
today). Other windows: 3h, 6h, 24h. No time-decay in the score.
Set APP_TZ (e.g. America/Los_Angeles) to pin the timezone; otherwise the
system local timezone is used.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from threading import Lock

import requests
from flask import Flask, jsonify, render_template, request
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def _get_resource_path(relative_path: str) -> str:
    """Resolve resource paths for both source runs and PyInstaller bundles."""
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


app = Flask(__name__, template_folder=_get_resource_path("templates"),
            static_folder=_get_resource_path("static"))

GAMMA_BASE = "https://gamma-api.polymarket.com"
DEBUG = os.environ.get("DEBUG") == "1"


def log(*a):
    if DEBUG:
        print(*a)


# ---------------------------------------------------------------------------
# Tunables. Everything that shapes admission or ranking lives here.
# These are preference encodings, not measurements. Tune after reading the
# `rejections` block of a real response.
# ---------------------------------------------------------------------------
DEFAULT_MIN_PRICE = 0.55          # outer hard bound (exclusive)
DEFAULT_MAX_PRICE = 0.92          # outer hard bound (exclusive)
DEFAULT_EXTRA_LIQUIDITY = 0.0     # user floor, applied as max(class floor, this)
SLATE_SIZE = 14
MAX_SLATE_SIZE = 40
MAX_TABLE_ROWS = 150

CACHE_TTL_SECONDS = 90.0
FETCH_HORIZON_HOURS = 25          # > max window (24h) + TTL, so window changes reuse the cache
MAX_WINDOW_HOURS = 24
BUCKET_HOURS = 3
FETCH_WORKERS = 8
SPORTS_DAY_CUTOFF_HOUR = 4        # 04:00 local ends "today"

# Price-fit plateau inside the outer bounds (score only, not a gate).
PRICE_FLOOR, PRICE_LO, PRICE_HI, PRICE_CEIL = 0.55, 0.66, 0.82, 0.92

CLASS_PRIOR = {"winner": 1.00, "line": 0.85, "total": 0.85, "prop": 0.70}
CLASS_LIQ_FLOOR = {"winner": 2500.0, "line": 2000.0, "total": 2000.0, "prop": 1500.0}
MAX_SPREAD = {"winner": 0.05, "line": 0.05, "total": 0.05, "prop": 0.04}
WEIGHTS = {"price": 0.25, "depth": 0.25, "friction": 0.20, "activity": 0.15, "prior": 0.15}
PROP_LINEUP_HOURS = 5.0           # lineups/scratches unconfirmed beyond this
PROP_LINEUP_PENALTY = 0.10
MIN_CLASS_N = 6                   # below this, percentile terms fall back to absolute scales
TIER_MAP = {"winner": (1, "WINNER"), "line": (2, "SPREAD"), "total": (2, "TOTAL"), "prop": (3, "PROP")}

# ---------------------------------------------------------------------------
# Market type tables (sportsMarketType)
# ---------------------------------------------------------------------------
MONEYLINE_TYPES = {"moneyline", "child_moneyline", "tennis_completed_match"}
FULL_EVENT_WINNER_TYPES = MONEYLINE_TYPES | {
    "cricket_completed_match", "esports_match_result", "f1_race_winner",
    "f1_sprint_winner", "hockey_team_regulation_winner",
}
# Whole-game lines only. First-half / second-half / first-set variants are
# partial-game derivatives and are not admitted.
LINE_TYPES = {"spreads", "map_handicap", "tennis_game_handicap"}
TOTAL_TYPES = {"totals", "tennis_match_totals", "team_totals", "soccer_team_totals"}

# Player-stat props only. Deliberately excluded from the old MAINSTREAM set:
# tennis set markets, both_teams_to_score, soccer_first_to_score,
# kill_over_under_game, team-level touchdown types, two_plus_touchdowns.
# Add NHL (and any other) types after reading `unadmitted_types` in the
# response diagnostics.
PROP_GROUPS = {
    "mlb": ["baseball_player_strikeouts", "baseball_player_hits", "baseball_player_home_runs",
            "baseball_player_total_bases", "baseball_player_rbis", "baseball_player_hits_runs_rbis"],
    "nfl": ["passing_yards", "rushing_yards", "receiving_yards", "receptions",
            "passing_touchdowns", "anytime_touchdowns", "passing_completions", "passing_attempts"],
    # Names verified against Gamma's /sports/market-types list (V3.2). V3.0/3.1 guessed
    # player_points / player_rebounds / player_assists / player_threes, which do not exist,
    # so NBA player props were never admitted. `assists_points_rebounds` is points + rebounds
    # + assists. Left out on purpose as obscure or low-line: steals, blocks, double_doubles,
    # most_*_yards, longest_*, first_touchdowns, two_plus_touchdowns.
    "nba": ["points", "rebounds", "assists", "threes", "assists_points_rebounds"],
}
PROP_ALLOW = {t for group in PROP_GROUPS.values() for t in group}


# ---------------------------------------------------------------------------
# HTTP session
# ---------------------------------------------------------------------------
def create_session() -> requests.Session:
    sess = requests.Session()
    retries = Retry(total=3, backoff_factor=0.3,
                    status_forcelist=[429, 500, 502, 503, 504], raise_on_status=False)
    adapter = HTTPAdapter(max_retries=retries, pool_connections=25, pool_maxsize=25)
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    sess.headers.update({
        "User-Agent": "PolymarketSportsFinder/3.2 (OddsResearchApp)",
        "Accept": "application/json",
    })
    return sess


SESSION = create_session()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _opt_float(val) -> float | None:
    """float or None. Unlike dict.get(a, b), a present-but-null value is None."""
    try:
        if val is None or val == "":
            return None
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _safe_float(val, default=0.0) -> float:
    f = _opt_float(val)
    return default if f is None else f


def _liquidity(m: dict) -> float:
    for key in ("liquidityNum", "liquidity", "liquidityClob"):
        v = _opt_float(m.get(key))
        if v is not None:
            return v
    return 0.0


def parse_polymarket_datetime(raw) -> datetime | None:
    if not raw:
        return None
    s = str(raw).strip().replace("Z", "+00:00")
    if re.search(r"^\d{4}-\d{2}-\d{2} \d{2}:", s):
        s = s.replace(" ", "T", 1)
    if re.search(r"[+-]\d{2}$", s) and not re.search(r"[+-]\d{2}:\d{2}$", s):
        s += ":00"
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except Exception:
        return None


def to_american_odds(prob: float) -> str:
    if prob <= 0 or prob >= 1:
        return "—"
    if prob >= 0.5:
        return f"{-round((100 * prob) / (1 - prob))}"
    return f"+{round((100 * (1 - prob)) / prob)}"


def extract_prices(market: dict) -> list[tuple[str, float]]:
    outcomes = market.get("outcomes")
    prices = market.get("outcomePrices")
    try:
        if isinstance(outcomes, str):
            outcomes = json.loads(outcomes)
        if isinstance(prices, str):
            prices = json.loads(prices)
        prices = [float(p) for p in prices]
    except Exception:
        return []
    if not outcomes or not prices or len(outcomes) != len(prices):
        return []
    return list(zip(outcomes, prices))


def _id_list(value) -> list[str]:
    if isinstance(value, dict):
        value = [value]
    if isinstance(value, list):
        return [str(v.get("id")) if isinstance(v, dict) else str(v) for v in value]
    return [v.strip() for v in str(value or "").split(",") if v.strip()]


def _period_indicates_in_progress(period) -> bool:
    if period is None:
        return False
    p = str(period).strip()
    if not p:
        return False
    if p.upper() in ("NS", "VFT", "FT", "FINAL", "ENDED", "NONE", "N/A", "-"):
        return False
    if re.match(r"^0\s*/\s*\d+$", p) or p in ("0", "0-0", "0:0"):
        return False
    return True


# ---------------------------------------------------------------------------
# Time model
# ---------------------------------------------------------------------------
def _local_tz():
    name = os.environ.get("APP_TZ")
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            log(f"APP_TZ={name!r} not usable; falling back to system timezone")
    return None


def sports_day_end(now_utc: datetime, cutoff_hour: int = SPORTS_DAY_CUTOFF_HOUR) -> datetime:
    """End of the current sports day: the next 04:00 local."""
    tz = _local_tz()
    local = now_utc.astimezone(tz) if tz else now_utc.astimezone()
    end = local.replace(hour=cutoff_hour, minute=0, second=0, microsecond=0)
    if local.hour >= cutoff_hour:
        end += timedelta(days=1)
    return end.astimezone(timezone.utc)


def resolve_window(now: datetime, window: str | None, window_hours: float | None):
    """Return (window_end, label). `window_hours` overrides `window` when given."""
    if window_hours is not None:
        return now + timedelta(hours=window_hours), f"{window_hours:g}h"
    w = (window or "today").strip().lower()
    if w == "3h":
        return now + timedelta(hours=3), "3h"
    if w == "6h":
        return now + timedelta(hours=6), "6h"
    if w == "24h":
        return now + timedelta(hours=24), "24h"
    if w in ("today", ""):
        return min(sports_day_end(now), now + timedelta(hours=MAX_WINDOW_HOURS)), "today"
    raise ValueError("window must be one of: today, 3h, 6h, 24h")


# ---------------------------------------------------------------------------
# Discovery (Gamma keyset)
# ---------------------------------------------------------------------------
def _gamma_pages(path: str, filters: dict, max_pages: int = 400) -> list[dict]:
    """Exhaust a cursor source. Failures raise; they never look like an empty slate.

    No start_date filter: Gamma's listing date is not the scheduled game time.
    Keyset paging avoids Gamma's 2,000-row offset ceiling.
    """
    rows, seen_pages, seen_cursors = [], set(), set()
    cursor = None
    for _ in range(max_pages):
        params = {**filters, "active": "true", "closed": "false",
                  "limit": 100, "order": "id", "ascending": "true"}
        if cursor:
            params["after_cursor"] = cursor
        resp = SESSION.get(f"{GAMMA_BASE}/{path}/keyset", params=params, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
        batch = payload.get(path) if isinstance(payload, dict) else None
        if not isinstance(batch, list):
            raise ValueError(f"Unexpected response from /{path}")
        if not batch:
            return rows
        signature = tuple(str(r.get("id")) for r in batch)
        if signature in seen_pages:
            raise ValueError(f"/{path} repeated a page; pagination is incomplete")
        seen_pages.add(signature)
        rows.extend(batch)
        cursor = payload.get("next_cursor")
        if not cursor:
            return rows
        if cursor in seen_cursors:
            raise ValueError(f"/{path} repeated a cursor; pagination is incomplete")
        seen_cursors.add(cursor)
    raise ValueError(f"/{path} exceeded {max_pages} pages; pagination is incomplete")


def _sports_metadata() -> list[dict]:
    resp = SESSION.get(f"{GAMMA_BASE}/sports", timeout=15)
    resp.raise_for_status()
    data = resp.json()
    items = data if isinstance(data, list) else data.get("sports", data.get("data"))
    if not isinstance(items, list):
        raise ValueError("Unexpected sports metadata response")
    return items


def _meta_index(metadata: list[dict]) -> tuple[dict, dict]:
    by_series, by_tag = {}, {}
    for item in metadata:
        name = item.get("name") or str(item.get("sport") or "Sports")
        sid = item.get("series") or item.get("seriesId")
        if sid:
            by_series.setdefault(str(sid), name)
        ptid = item.get("primaryTagId")
        if ptid:
            by_tag.setdefault(str(ptid), name)
    return by_series, by_tag


_GENERIC_TAGS = {"sports", "games", "featured", "recurring", "hide-from-new"}


def _event_label(ev: dict, by_series: dict, by_tag: dict) -> str:
    for sid in _id_list(ev.get("series")):
        if sid in by_series:
            return by_series[sid]
    for tid in _id_list(ev.get("tags")):
        if tid in by_tag:
            return by_tag[tid]
    sp = ev.get("sport")
    if isinstance(sp, dict) and (sp.get("name") or sp.get("sport")):
        return str(sp.get("name") or sp.get("sport"))
    for tag in reversed(ev.get("tags") or []):
        if isinstance(tag, dict) and str(tag.get("slug", "")).lower() not in _GENERIC_TAGS:
            label = tag.get("label") or tag.get("slug")
            if label:
                return str(label)
    return "Other Sports"


def _is_sports_event(ev: dict, metadata_series: set) -> bool:
    if "1" in _id_list(ev.get("tags")):
        return True
    if isinstance(ev.get("sport"), dict) and ev["sport"]:
        return True
    if metadata_series & set(_id_list(ev.get("series"))):
        return True
    return any(m.get("sportsMarketType") for m in (ev.get("markets") or []))


def _matchup(ev: dict) -> str:
    teams = ev.get("teams")
    if isinstance(teams, list) and len(teams) == 2:
        names = [str(t.get("name") or "").strip() for t in teams if isinstance(t, dict)]
        if len(names) == 2 and all(names):
            return f"{names[0]} vs. {names[1]}"
    return str(ev.get("title") or "")


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------
# Word boundaries avoid false positives such as Somerset, Halfdan, or Mapua.
# Negative lookbehinds allow Swiss/Group tournament stage numbers.
_PARTIAL_WINNER_RE = re.compile(
    r"\b(?:map|game|set|inning|quarter|period)\s*(?:\d+|[ivx]+)\b"
    r"|(?<!(?:group\s|swiss\s|stage\s))\bround\s*(?:\d+|[ivx]+)\b"
    r"|\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|\d+(?:st|nd|rd|th))"
    r"\s+(?:half|map|game|set|round|inning|quarter|period)\b"
    r"|\b(?:half|halftime|half-time|quarter|inning|period|1h|2h)\b"
    r"|\b(?:set|map|game)\s+winner\b|\bfirst\s+(?:five|5)\b", re.I,
)
_NON_WINNER_RE = re.compile(
    r"\bo\s*/\s*u\b|\bover\s*/\s*under\b|\b(?:spread|handicap|totals?|"
    r"draw|tie|tied|double chance|both teams|btts|correct score|exact score|"
    r"winning margin|win by|to score|goalscorer|touchdowns?|strikeouts?|"
    r"kills|assists|rebounds|toss|podium|fastest lap|qualifying|clean sheet|"
    r"to advance|reach|relegated|relegation|"
    r"(?:make|reach|miss|win)\s+(?:the\s+)?(?:playoffs?|division|conference|finals?)|"
    r"season\s+wins?|regular\s+season\s+wins?|"
    r"most sixes|top batter|method of|distance|lose|loses|not win)\b"
    r"|\b(?:over|under)\s+\d|(?<!\w)[+-]\s*\d+(?:\.\d+)?(?!\w)", re.I,
)
_H2H_RE = re.compile(r"\s(?:vs\.?|versus|v\.|@)\s", re.I)


def winner_selections(market: dict) -> list[tuple[str, float, int]]:
    """Affirmative named full-event winners as (name, price, outcome_idx).

    Never a draw/NO side or a partial-game bet. Trusts known full-event types
    and conservatively recovers untyped matchups. Binary Yes/No winners are
    recovered through the 'Will X win' question text.
    """
    q = str(market.get("question") or "").strip()
    smt = str(market.get("sportsMarketType") or "").lower().strip()
    title = str(market.get("_event_title") or "").strip()
    # A numbered fixture in a cricket/baseball series is itself a full match.
    # Keep rejecting 'Game 1 Winner' child markets inside an esports match.
    scope_text = q
    if smt in {"moneyline", "cricket_completed_match"} and q == title:
        scope_text = re.sub(r"\(game\s*\d+\)", "", q, flags=re.I)
    if _PARTIAL_WINNER_RE.search(scope_text) or _NON_WINNER_RE.search(q):
        return []
    prices = extract_prices(market)
    if not prices:
        return []
    binary = {str(name).lower() for name, _ in prices} == {"yes", "no"}
    win_question = re.match(r"^Will\s+(.+?)\s+(?:win|beat|defeat)\b", q, re.I)
    if smt not in FULL_EVENT_WINNER_TYPES:
        # An explicit unknown/prop type must not be rescued by 'vs' text.
        if smt not in {"", "winner", "match_winner", "match winner"}:
            return []
        if binary:
            if not win_question or not _H2H_RE.search(title):
                return []
        else:
            if not _H2H_RE.search(q):
                return []
            if re.search(r"\b(?:hits?|runs?|yards?|points?|corners?|cards?)\b", q, re.I):
                return []
            if ":" in q:
                suffix = q.rsplit(":", 1)[-1].strip().lower()
                if suffix not in {"match winner", "series winner", "winner", "moneyline"}:
                    return []
    if binary:
        name = win_question.group(1).strip() if win_question else str(market.get("groupItemTitle") or "").strip()
        if not name or name.lower() in {"draw", "tie", "no", "yes", "other", "match winner", "winner"}:
            return []
        return [(name, price, i) for i, (outcome, price) in enumerate(prices)
                if str(outcome).lower() == "yes"]
    return [(str(name), price, i) for i, (name, price) in enumerate(prices)
            if str(name).strip().lower() not in {"draw", "tie", "no", "other", "over", "under"}]


def _prop_subject(smt: str, question: str) -> str:
    """Key shared by every line/side of the same player stat, so alt lines collapse."""
    ql = re.sub(r"\s+", " ", (question or "").lower()).strip()
    base = re.split(r"\s+(?:o/u|over/under)\s+", ql, maxsplit=1)[0]
    base = re.sub(r"\d+(?:\.\d+)?\+?", "#", base)
    return f"{smt}|{base}"


def classify(market: dict) -> tuple[str | None, list[tuple[str, float, int]], str, str | None]:
    """Return (cls, selections, subject, reject_reason).

    cls is winner | line | total | prop. reject_reason is set (cls None) when the
    market is not admitted by type. Unknown types are rejected and counted, never
    silently relabelled.
    """
    q = str(market.get("question") or "").strip()
    smt = str(market.get("sportsMarketType") or "").lower().strip()

    sels = winner_selections(market)
    if sels:
        return "winner", sels, "winner", None

    prices = extract_prices(market)
    all_sels = [(str(n), p, i) for i, (n, p) in enumerate(prices) if 0.0 < p < 1.0]

    if smt in LINE_TYPES or smt in TOTAL_TYPES:
        if _PARTIAL_WINNER_RE.search(q):
            return None, [], smt, "partial_game"
        return ("line" if smt in LINE_TYPES else "total"), all_sels, smt, None
    if smt in PROP_ALLOW:
        return "prop", all_sels, _prop_subject(smt, q), None
    if smt in FULL_EVENT_WINNER_TYPES or smt in {"", "winner", "match_winner", "match winner"}:
        return None, [], smt, ("untyped_not_winner" if smt == "" else "not_full_event_winner")
    return None, [], smt, "type_not_admitted"


def _book_for(market: dict, idx: int, n_outcomes: int):
    """(bid, ask, spread) for outcome idx. Gamma's book fields describe outcome 0."""
    bid, ask = _opt_float(market.get("bestBid")), _opt_float(market.get("bestAsk"))
    spread = _opt_float(market.get("spread"))
    if n_outcomes != 2 or idx > 1:
        return None, None, None  # multi-outcome book: unknown, never guessed
    if idx == 1:
        bid, ask = (None if ask is None else 1.0 - ask), (None if bid is None else 1.0 - bid)
    if bid is not None and ask is not None:
        spread = ask - bid
    return bid, ask, spread


# ---------------------------------------------------------------------------
# Normalization: events -> candidate rows (one per selection), all classes
# ---------------------------------------------------------------------------
def normalize_events(events: list[dict], metadata: list[dict]) -> dict:
    by_series, by_tag = _meta_index(metadata)
    meta_series = set(by_series)
    cands: list[dict] = []
    seen_markets: set[str] = set()
    class_rejects: Counter = Counter()
    unadmitted_types: Counter = Counter()
    stats = Counter()

    for ev in events:
        if ev.get("ended") is True or ev.get("closed") is True or ev.get("archived") is True:
            stats["events_inactive"] += 1
            continue
        if not _is_sports_event(ev, meta_series):
            stats["events_non_sports"] += 1
            continue
        stats["events_sports"] += 1

        event_id = str(ev.get("id") or ev.get("slug") or "")
        game_id = str(ev.get("parentEventId") or event_id)
        event_slug = ev.get("slug") or ""
        sport = _event_label(ev, by_series, by_tag)
        matchup = _matchup(ev)
        event_live = ev.get("live") is True
        period = ev.get("period")

        for raw in ev.get("markets") or []:
            stats["markets_seen"] += 1
            mid = str(raw.get("id"))
            if mid in seen_markets:
                continue
            seen_markets.add(mid)
            if (raw.get("closed") is True or raw.get("archived") is True
                    or raw.get("active") is False or raw.get("acceptingOrders") is False):
                class_rejects["inactive_market"] += 1
                continue

            m = dict(raw)
            m["_event_title"] = ev.get("title") or ""
            # startDate is the listing date, never kickoff.
            start = parse_polymarket_datetime(
                m.get("gameStartTime") or m.get("game_start_time") or m.get("eventStartTime")
                or m.get("startTime") or ev.get("gameStartTime") or ev.get("startTime"))
            if start is None:
                class_rejects["no_start_time"] += 1
                continue

            cls, sels, subject, reason = classify(m)
            if cls is None:
                class_rejects[reason] += 1
                if reason == "type_not_admitted":
                    unadmitted_types[str(m.get("sportsMarketType") or "?")] += 1
                continue

            n_out = len(extract_prices(m))
            liquidity = _liquidity(m)
            volume = _safe_float(m.get("volumeNum", m.get("volume")))
            activity = _safe_float(m.get("volume24hr"))
            for name, price, idx in sels:
                bid, ask, spread = _book_for(m, idx, n_out)
                cands.append({
                    "id": f"{mid}_{idx}",
                    "market_id": mid,
                    "event_id": event_id,
                    "game_id": game_id,
                    "event_slug": event_slug,
                    "matchup": matchup,
                    "sport": sport,
                    "question": str(m.get("question") or "").strip(),
                    "selection": name,
                    "probability": price,
                    "bid": bid, "ask": ask, "spread": spread,
                    "liquidity": liquidity, "volume": volume, "activity": activity,
                    "market_type": str(m.get("sportsMarketType") or ""),
                    "cls": cls, "subject": subject,
                    "start_dt": start,
                    "event_live": event_live, "period": period,
                    "slug": m.get("slug"),
                })
    return {
        "cands": cands,
        "class_rejects": dict(class_rejects),
        "unadmitted_types": dict(unadmitted_types.most_common(30)),
        "stats": dict(stats),
    }


def discover_and_normalize() -> dict:
    t_start = time.time()
    now = datetime.now(timezone.utc)
    horizon_end = now + timedelta(hours=FETCH_HORIZON_HOURS)
    t0, t1 = now - timedelta(minutes=5), horizon_end + timedelta(minutes=5)

    buckets, cur = [], t0
    while cur < t1:
        nxt = min(cur + timedelta(hours=BUCKET_HOURS), t1)
        buckets.append((cur, nxt))
        cur = nxt

    warnings: list[str] = []
    metadata: list[dict] = []
    events: dict[str, dict] = {}
    ok_buckets = 0

    with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as ex:
        tasks = {ex.submit(_sports_metadata): ("metadata", None)}
        tasks[ex.submit(_gamma_pages, "events", {"live": "true"})] = ("live", None)
        for i, (a, b) in enumerate(buckets):
            tasks[ex.submit(_gamma_pages, "events", {
                "start_time_min": a.isoformat(), "start_time_max": b.isoformat(),
            })] = ("bucket", i)
        for fut in as_completed(tasks):
            kind, i = tasks[fut]
            try:
                data = fut.result()
            except Exception as exc:
                log(f"discovery {kind} {i}: {exc}")
                label = {"metadata": "Sports metadata", "live": "Live events"}.get(kind, f"Time slice {i}")
                warnings.append(f"{label} unavailable ({exc}); coverage may be incomplete.")
                continue
            if kind == "metadata":
                metadata = data
            else:
                if kind == "bucket":
                    ok_buckets += 1
                for ev in data:
                    events[str(ev.get("id"))] = ev
    if ok_buckets == 0:
        # The live stream alone is not coverage: live markets are excluded
        # by default, so succeeding only there would return a silent empty
        # slate with HTTP 200. Fail loudly instead.
        raise RuntimeError("Event discovery is unavailable. Try Force Refresh.")

    norm = normalize_events(list(events.values()), metadata)
    return {
        "timestamp": time.time(),
        "horizon_end": horizon_end,
        "cands": norm["cands"],
        "class_rejects": norm["class_rejects"],
        "unadmitted_types": norm["unadmitted_types"],
        "sports": sorted({c["sport"] for c in norm["cands"]}),
        "coverage": {
            "complete": not warnings,
            "warnings": warnings,
            "sports_registered": len(metadata),
            "events_scanned": len(events),
            "time_slices": len(buckets),
            "candidates": len(norm["cands"]),
            "fetch_seconds": round(time.time() - t_start, 1),
            **norm["stats"],
        },
    }


_CACHE: dict = {}
_CACHE_LOCK = Lock()


def get_candidates(force: bool = False) -> dict:
    """One cache for every class. Incomplete fetches are never cached."""
    with _CACHE_LOCK:
        if not force and _CACHE and time.time() - _CACHE["timestamp"] < CACHE_TTL_SECONDS:
            return {**_CACHE, "cached": True}
        data = discover_and_normalize()
        if data["coverage"]["complete"]:
            _CACHE.clear()
            _CACHE.update(data)
        return {**data, "cached": False}


# ---------------------------------------------------------------------------
# Admission, scoring, selection
# ---------------------------------------------------------------------------
def entry_price(c: dict) -> float:
    ask = c.get("ask")
    return ask if ask is not None and 0.0 < ask < 1.0 else c["probability"]


def is_live(c: dict, now: datetime) -> bool:
    """Live requires the event to have started; the event flag alone is not trusted."""
    if c["start_dt"] > now:
        return False
    return bool(c.get("event_live") or _period_indicates_in_progress(c.get("period")))


def admit(c: dict, ctx: dict, live: bool) -> str | None:
    """Return a rejection reason, or None if admitted."""
    cls = c["cls"]
    if ctx["classes"] and cls not in ctx["classes"]:
        return "class_filtered"
    if live:
        if not ctx["include_live"]:
            return "live_excluded"
    elif not (ctx["now"] <= c["start_dt"] <= ctx["window_end"]):
        return "outside_window"
    if ctx["types"] and c["market_type"] not in ctx["types"]:
        return "type_filtered"
    if ctx["sport"] and ctx["sport"] not in c["sport"].lower():
        return "sport_filtered"
    gate_price = c["probability"] if ctx["price_basis"] == "mid" else entry_price(c)
    if not (ctx["min_price"] < gate_price < ctx["max_price"]):
        return "price_out_of_bounds"
    if c["liquidity"] < max(CLASS_LIQ_FLOOR[cls], ctx["extra_liq"]):
        return "below_liquidity_floor"
    if cls == "prop" and c["market_type"] not in PROP_ALLOW:
        return "prop_not_allowlisted"
    if c.get("spread") is not None and c["spread"] > MAX_SPREAD[cls]:
        return "spread_too_wide"
    # Last gate on purpose: a league_filtered row passed every other gate, so the
    # response can report exactly what the league filter hid.
    if ctx["leagues"] and c["sport"].lower() not in ctx["leagues"]:
        return "league_filtered"
    return None


def price_fit(p, floor=PRICE_FLOOR, lo=PRICE_LO, hi=PRICE_HI, ceil=PRICE_CEIL) -> float:
    """Trapezoid: plateau lo..hi, linear to 0 at floor and ceil."""
    if p <= floor or p >= ceil:
        return 0.0
    if p < lo:
        return (p - floor) / (lo - floor)
    if p <= hi:
        return 1.0
    return (ceil - p) / (ceil - hi)


def log_depth(x, lo=500.0, hi=200_000.0) -> float:
    x = max(float(x or 0.0), lo)
    return min(1.0, math.log10(x / lo) / math.log10(hi / lo))


def pct_rank(value, sorted_vals) -> float:
    if not sorted_vals:
        return 0.5
    lo, hi = bisect_left(sorted_vals, value), bisect_right(sorted_vals, value)
    return ((lo + hi) / 2.0) / len(sorted_vals)


def friction(ask, bid) -> float | None:
    """1 - (half-spread / max upside) / 10%. None when the book is unknown."""
    if ask is None or bid is None or not (0.0 < bid <= ask < 1.0):
        return None
    mid = (ask + bid) / 2.0
    cost = (ask - mid) / (1.0 - ask)
    return max(0.0, 1.0 - cost / 0.10)


def score_parts(c: dict, liq_pct, act_pct, hours: float) -> dict:
    """Component scores (each 0-1). liq_pct / act_pct are within-class percentiles,
    or None to fall back to absolute scales when the class is too small to rank."""
    liq = c["liquidity"]
    depth = log_depth(liq) if liq_pct is None else 0.6 * liq_pct + 0.4 * log_depth(liq)
    activity = log_depth(c["activity"], lo=100.0, hi=100_000.0) if act_pct is None else act_pct
    fr = friction(c.get("ask"), c.get("bid"))
    prior = CLASS_PRIOR[c["cls"]]
    if c["cls"] == "prop" and hours > PROP_LINEUP_HOURS:
        prior -= PROP_LINEUP_PENALTY
    return {
        "price": price_fit(entry_price(c)),
        "depth": depth,
        "friction": 0.5 if fr is None else fr,
        "activity": activity,
        "prior": prior,
    }


def score_all(cands: list[dict], now: datetime) -> list[dict]:
    ref: dict = defaultdict(lambda: {"liq": [], "act": []})
    for c in cands:
        ref[c["cls"]]["liq"].append(c["liquidity"])
        ref[c["cls"]]["act"].append(c["activity"])
    for v in ref.values():
        v["liq"].sort()
        v["act"].sort()
    for c in cands:
        r = ref[c["cls"]]
        ranked = len(r["liq"]) >= MIN_CLASS_N
        hours = 0.0 if c.get("live") else max(0.0, (c["start_dt"] - now).total_seconds() / 3600.0)
        parts = score_parts(
            c,
            pct_rank(c["liquidity"], r["liq"]) if ranked else None,
            pct_rank(c["activity"], r["act"]) if ranked else None,
            hours,
        )
        c["score_parts"] = {k: round(v, 3) for k, v in parts.items()}
        c["score"] = round(sum(WEIGHTS[k] * parts[k] for k in WEIGHTS), 4)
        c["book_known"] = c.get("spread") is not None
    return cands


def select_slate(scored: list[dict], limit: int = SLATE_SIZE, per_game: int = 2,
                 per_class: int = 9, per_sport: int = 6) -> tuple[list[dict], list[dict]]:
    """Return (slate, rest). Both are score-ordered; `rest` is the deduped remainder.

    One row per (game, class, subject): the best-scoring side/line wins, so Over
    and Under compete symmetrically and alt lines collapse. Caps are applied in a
    strict pass first, then relaxed to fill the slate if candidates remain.
    """
    ranked = sorted(scored, key=lambda c: (-c["score"], -c["liquidity"], c["start_dt"]))
    seen, best = set(), []
    for c in ranked:
        k = (c["game_id"], c["cls"], c["subject"])
        if k not in seen:
            seen.add(k)
            best.append(c)

    slate, taken = [], set()
    per_g, per_c, per_s = Counter(), Counter(), Counter()
    for strict in (True, False):
        for c in best:
            if len(slate) >= limit:
                break
            if id(c) in taken or per_g[c["game_id"]] >= per_game:
                continue
            if strict and (per_c[c["cls"]] >= per_class or per_s[c["sport"]] >= per_sport):
                continue
            slate.append(c)
            taken.add(id(c))
            per_g[c["game_id"]] += 1
            per_c[c["cls"]] += 1
            per_s[c["sport"]] += 1
    # The relaxed pass appends rows the strict caps skipped, so restore score order.
    slate.sort(key=lambda c: (-c["score"], -c["liquidity"], c["start_dt"]))
    rest = [c for c in best if id(c) not in taken]
    return slate, rest


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
def _flag(val, default=False) -> bool:
    if val is None:
        return default
    return str(val).lower() in ("1", "true", "yes", "on")


def _num_arg(name: str, default: float | None):
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default, None
    v = _opt_float(raw)
    if v is None:
        return None, f"{name} must be a finite number"
    return v, None


def _row(c: dict, rank: int, in_slate: bool) -> dict:
    p = c["probability"]
    tier_int, tier_label = TIER_MAP[c["cls"]]
    event_slug = c.get("event_slug") or ""
    r4 = lambda v: None if v is None else round(v, 4)  # noqa: E731
    return {
        "id": c["id"],
        "rank": rank,
        "in_slate": in_slate,
        "cls": c["cls"],
        "tier_int": tier_int,
        "tier_label": tier_label,
        "sport": c["sport"],
        "matchup": c["matchup"],
        "question": c["question"],
        "selection": c["selection"],
        "probability": round(p, 3),
        "ask": r4(c.get("ask")),
        "bid": r4(c.get("bid")),
        "spread": r4(c.get("spread")),
        "book_known": c.get("book_known", False),
        "odds_multiplier": round(1 / p, 2) if p > 0 else None,
        "american_odds": to_american_odds(p),
        "liquidity": round(c["liquidity"]),
        "volume": round(c["volume"]),
        "volume24hr": round(c["activity"]),
        "score": c["score"],
        "score_parts": c["score_parts"],
        "start_iso": c["start_dt"].isoformat(),
        "live": c["live"],
        "period": c["period"] if c["live"] else None,
        "market_type": c["market_type"],
        "slug": c.get("slug"),
        "event_slug": event_slug,
        "event_id": c["event_id"],
        "polymarket_url": f"https://polymarket.com/event/{event_slug}" if event_slug else "https://polymarket.com",
    }


@app.route("/")
def index():
    return render_template(
        "index.html",
        min_price=DEFAULT_MIN_PRICE,
        max_price=DEFAULT_MAX_PRICE,
        extra_liq=int(DEFAULT_EXTRA_LIQUIDITY),
        slate_size=SLATE_SIZE,
        prop_groups=PROP_GROUPS,
    )


@app.route("/api/sports")
def api_sports():
    """Sport labels seen in the last discovery (the UI builds its chips from results)."""
    return jsonify({"sports": [{"id": s} for s in _CACHE.get("sports", [])]})


@app.route("/api/games")
def api_games():
    include_live = _flag(request.args.get("live"))
    force = _flag(request.args.get("force"))
    min_price, e1 = _num_arg("min_price", DEFAULT_MIN_PRICE)
    max_price, e2 = _num_arg("max_price", DEFAULT_MAX_PRICE)
    extra_liq, e3 = _num_arg("min_liq", DEFAULT_EXTRA_LIQUIDITY)
    window_hours, e4 = _num_arg("window_hours", None)
    limit_raw, e5 = _num_arg("limit", float(SLATE_SIZE))
    err = e1 or e2 or e3 or e4 or e5
    if err:
        return jsonify({"error": err}), 400
    if not (0.0 <= min_price < max_price <= 1.0):
        return jsonify({"error": "Use 0 <= min_price < max_price <= 1."}), 400
    if extra_liq < 0:
        return jsonify({"error": "min_liq must be nonnegative."}), 400
    if window_hours is not None and not (0 < window_hours <= MAX_WINDOW_HOURS):
        return jsonify({"error": f"window_hours must be in (0, {MAX_WINDOW_HOURS}]."}), 400
    limit = int(limit_raw)
    if not (1 <= limit <= MAX_SLATE_SIZE):
        return jsonify({"error": f"limit must be 1-{MAX_SLATE_SIZE}."}), 400

    classes = {c.strip().lower() for c in (request.args.get("classes") or "").split(",") if c.strip()}
    bad = classes - set(CLASS_PRIOR)
    if bad:
        return jsonify({"error": f"Unknown class: {', '.join(sorted(bad))}"}), 400
    types = {t.strip().lower() for t in (request.args.get("types") or "").split(",") if t.strip()}
    sport = (request.args.get("sport") or "").strip().lower() or None
    # Exact label match (case-insensitive). Repeated param, never comma-split:
    # league labels can contain commas, and substring matching would let
    # "Bundesliga" admit "Bundesliga 2".
    leagues = {v.strip().lower() for v in request.args.getlist("league") if v.strip()}
    price_basis = (request.args.get("price_basis") or "ask").strip().lower()
    if price_basis not in ("ask", "mid"):
        return jsonify({"error": "price_basis must be ask or mid."}), 400

    now = datetime.now(timezone.utc)
    try:
        window_end, window_label = resolve_window(now, request.args.get("window"), window_hours)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        cache = get_candidates(force)
    except Exception as exc:
        return jsonify({"error": f"Failed to reach Polymarket: {exc}"}), 502

    ctx = {"now": now, "window_end": window_end, "include_live": include_live,
           "min_price": min_price, "max_price": max_price, "extra_liq": extra_liq,
           "classes": classes, "types": types, "sport": sport,
           "leagues": leagues, "price_basis": price_basis}

    rejections: dict = defaultdict(Counter)
    admitted = []
    pool: dict = defaultdict(set)     # league -> distinct markets that passed every non-league gate
    hidden: dict = defaultdict(set)   # ...of which the league filter removed
    for c in cache["cands"]:
        live = is_live(c, now)
        reason = admit(c, ctx, live)
        if reason and reason != "league_filtered":
            rejections[c["cls"]][reason] += 1
            continue
        key = (c["game_id"], c["cls"], c["subject"])
        pool[c["sport"]].add(key)
        if reason:
            rejections[c["cls"]][reason] += 1
            hidden[c["sport"]].add(key)
            continue
        admitted.append(dict(c, live=live))  # copy: the cache is shared across requests

    score_all(admitted, now)
    slate, rest = select_slate(admitted, limit=limit)
    ordered = (slate + rest)[:max(MAX_TABLE_ROWS, limit)]
    slate_ids = {id(c) for c in slate}
    games = [_row(c, i + 1, id(c) in slate_ids) for i, c in enumerate(ordered)]
    llm_games = [g for g in games if g["in_slate"]]

    class_counts = Counter(c["cls"] for c in admitted)
    return jsonify({
        "count": len(games),
        "games": games,
        "llm_games": llm_games,
        "llm_count": len(llm_games),
        "admitted_before_dedupe": len(admitted),
        "class_counts": dict(class_counts),
        "cached": cache["cached"],
        "cache_age_seconds": round(time.time() - cache["timestamp"], 1),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "window_end": window_end.isoformat(),
        "coverage": cache["coverage"],
        "league_pool": {k: len(v) for k, v in sorted(pool.items(), key=lambda kv: -len(kv[1]))},
        "league_hidden": {k: len(v) for k, v in sorted(hidden.items(), key=lambda kv: -len(kv[1]))},
        "rejections": {
            "admission": {k: dict(v) for k, v in rejections.items()},
            "classification": cache["class_rejects"],
            "unadmitted_types": cache["unadmitted_types"],
            "note": "admission and classification counts are per selection / per market respectively",
        },
        "params": {
            "window": window_label,
            "min_price": min_price,
            "max_price": max_price,
            "min_liq": extra_liq,
            "include_live": include_live,
            "limit": limit,
            "classes": sorted(classes),
            "types": sorted(types),
            "sport": sport,
            "leagues": sorted(leagues),
            "price_basis": price_basis,
            "class_liq_floor": CLASS_LIQ_FLOOR,
            "max_spread": MAX_SPREAD,
            "weights": WEIGHTS,
        },
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5055))
    print(f"Starting Polymarket Sports Odds Finder V3.2 on http://127.0.0.1:{port}")
    print("  Ranked view:  GET /api/games            (window=today|3h|6h|24h)")
    print("  + Live:       GET /api/games?live=1")
    print("  Props only:   GET /api/games?classes=prop")
    print("  Leagues:      GET /api/games?league=NBA&league=MLB   (exact labels; see league_pool)")
    print("  Diagnostics:  see `rejections` and `coverage` in the response")
    app.run(host="127.0.0.1", port=port, debug=DEBUG)
