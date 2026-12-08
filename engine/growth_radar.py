"""Automated Daily 60-Minute Follower & $100/mo Distribution Radar (`engine/growth_radar.py`).

Why passive publishing alone gets ~0 followers on a new profile:
- Supply (`22+` verified Python/SQLite tutorials + `4` `.zip` SKUs) is already built.
- Converting `1` buyer in 24h (`1 x $6.00 = ~$5.36 net USD`) and `14` buyers in 30d
  (`10 x $6.00 + 4 x $14.00 = $116 gross -> ~$105.20 net USD`) requires ~250 targeted daily views
  plus compounding followers across Substack Notes, Medium publications, DEV.to, HN, and Reddit.

This pure-stdlib engine runs automatically inside `autopilot.py run-daily` (and `autopilot.py radar`),
fetching live developer threads from Hacker News Algolia, DEV.to API, and Reddit JSON (with non-blocking
offline fallback), pairing 4 of 5 threads with ZERO-LINK pure stdlib answers (so engineers click your
profile & follow organically — zero spam bans!) and 1 rotating daily flagship community drop, rendered
to an unlisted `noindex` operator desk (`site/radar.html` + `exports/daily_1hr_radar.md`).
"""

from __future__ import annotations

import html
import http.client
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from engine.config import AppConfig
from engine.db import PipelineDatabase, utc_now_iso
from engine.devto_client import build_ssl_context
from engine.models import ArticleRecord

_RADAR_SSL_CTX = build_ssl_context()
RADAR_USER_AGENT = "FaultlessAI-Radar/2.0 (+https://faultlessai.whop.site)"

PILLAR_REPLY_SNIPPETS: dict[str, dict[str, str]] = {
    "pillar_a": {
        "topic_badge": "AI / Rate Limits / MCP Guardrails",
        "pure_reply": (
            "Two subtle failure modes bite hard here in production Python:\n\n"
            "1. Fixed 2^n retries wake throttled workers up in lockstep (HTTP 429 retry storms). Using TCP-style AIMD (+1 slot on clean rounds, x0.6 backoff on 429, min_limit=1 floor) converges without deadlocking.\n"
            "2. If validating tool JSON in Python, watch out for isinstance(True, int) == True (bool subclasses int), so always guard with not isinstance(val, bool) and isinstance(val, int) alongside Path.resolve() root checks."
        ),
    },
    "pillar_b": {
        "topic_badge": "SQLite WAL / Queues / Cron Concurrency",
        "pure_reply": (
            "If you're hitting SQLITE_BUSY or overlapping cron double-runs on a single node, you usually don't need Redis yet — two stdlib tweaks fix 99% of contention:\n\n"
            "1. Open connections with PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=5000;.\n"
            "2. Start write transactions with BEGIN IMMEDIATE instead of default deferred BEGIN (which deadlocks when two readers try upgrading to writers simultaneously), and claim jobs using lease_expires_at < now so OOM-killed workers self-heal."
        ),
    },
    "pillar_c": {
        "topic_badge": "Webhooks / Idempotency / Payment Ledgers",
        "pure_reply": (
            "Timestamp windows (abs(now - ts) <= 300) alone still allow replay duplicates within the 5-minute window whenever an upstream webhook retries after a timeout.\n\n"
            "Pair hmac.compare_digest (supporting both active_secret and previous_secret during rotation) with an atomic INSERT INTO webhook_nonces(event_id) inside the same BEGIN IMMEDIATE transaction as your integer-cent ledger write so retries become strict no-ops."
        ),
    },
}

TOPIC_REPLY_STARTERS: list[tuple[str, tuple[str, ...], str, str]] = [
    (
        "topic_429_aimd",
        ("429", "rate limit", "ratelimit", "backoff", "throttle", "retry"),
        "HTTP 429 / AIMD Rate Control",
        (
            "Fixed exponential backoff (2^n) wakes workers up in synchronized waves and keeps tripping upstream 429s.\n\n"
            "Replacing static sleep with a shared TCP-AIMD concurrency window (+1 slot per clean call, x0.6 multiplicative decrease floored at min_limit=1) lets workers drain at the true upstream ceiling without lockstep retry storms."
        ),
    ),
    (
        "topic_mcp_sandbox",
        ("mcp", "stdio", "sandbox", "prompt inject", "tool server", "tool call"),
        "MCP Stdio & Tool Sandboxing",
        (
            "Two production rules that save MCP stdio servers from silent breakage:\n\n"
            "1. Keep stdout strictly reserved for JSON-RPC frames (route every log/warning to stderr) and pin file paths with Path.resolve().is_relative_to(root).\n"
            "2. Reject bool explicitly in integer validators (not isinstance(v, bool) and isinstance(v, int)) so True never slips into a limit or timeout field."
        ),
    ),
    (
        "topic_budget_caps",
        ("openai", "anthropic", "llm", "bill", "cost", "budget", "token", "agent", "loop"),
        "Runaway Agent Cost Guardrails",
        (
            "Post-hoc billing alerts don't stop runaway agent loops — 20 concurrent workers can blow past a daily limit before the first invoice webhook lands.\n\n"
            "Reserve estimated integer cents/tokens up front inside SQLite WAL BEGIN IMMEDIATE, then reconcile actual usage on completion (or release on exception) so concurrent threads cannot race past the hard cap."
        ),
    ),
    (
        "topic_sqlite_wal",
        ("sqlite", "wal", "locked", "sqlite_busy", "busy", "cron", "queue", "celery", "redis"),
        "SQLite WAL & Single-Node Leases",
        (
            "Most SQLITE_BUSY errors come from Python's default deferred BEGIN: two readers start, both try upgrading to a write lock, and SQLite immediately throws busy regardless of busy_timeout.\n\n"
            "Pair PRAGMA journal_mode=WAL + busy_timeout=5000 with explicit BEGIN IMMEDIATE for writes and TTL-based lease_expires_at takeover for cron jobs."
        ),
    ),
    (
        "topic_webhook_hmac",
        ("webhook", "hmac", "stripe", "whop", "payment", "ledger", "idempoten", "replay"),
        "Dual-Key HMAC & Nonce Replay",
        (
            "Checking abs(now - ts) <= 300 still leaves a 5-minute replay window on provider retries.\n\n"
            "Validate dual-key hmac.compare_digest (active + previous secret) and the timestamp window BEFORE touching your webhook_nonces table (so forged headers can't poison valid IDs), then set nonce expiry to max(now, event_ts) + ttl."
        ),
    ),
]

X_LIVE_SEARCH_QUERIES: tuple[dict[str, str], ...] = (
    {
        "key": "openai_bill",
        "query": '"OpenAI bill"',
        "topic_badge": "Runaway Agent Spend",
        "search_url": "https://x.com/search?q=%22OpenAI%20bill%22&f=live",
        "reply_starter": (
            "Post-hoc usage alerts always fire too late when an agent loop spins up 20+ calls/sec.\n\n"
            "Enforcing an atomic SQLite WAL BEGIN IMMEDIATE reservation in integer cents before each model call (reconciling actual tokens afterward) guarantees zero overspend across threads with zero extra infra."
        ),
    },
    {
        "key": "mcp_stdio",
        "query": '"MCP stdio"',
        "topic_badge": "MCP Tool Server Safety",
        "search_url": "https://x.com/search?q=%22MCP%20stdio%22&f=live",
        "reply_starter": (
            "Two quick wins when hardening local MCP stdio servers:\n\n"
            "1. Keep stdout 100% pure JSON-RPC (send all diagnostics to stderr).\n"
            "2. Pin paths via Path.resolve().is_relative_to(workspace_root) and reject bool in int schema checks (since isinstance(True, int) is True in Python)."
        ),
    },
    {
        "key": "http_429",
        "query": '"HTTP 429"',
        "topic_badge": "TCP-AIMD Rate Control",
        "search_url": "https://x.com/search?q=%22HTTP%20429%22&f=live",
        "reply_starter": (
            "Fixed 2^n retry sleeps make HTTP 429 storms worse because workers wake up in lockstep.\n\n"
            "A 30-line TCP-AIMD concurrency gate (+1 slot on clean responses, x0.6 backoff on 429 floored at min_limit=1) plus Full Jitter stabilizes throughput automatically."
        ),
    },
    {
        "key": "sqlite_locked",
        "query": '"SQLite locked"',
        "topic_badge": "SQLite WAL Concurrency",
        "search_url": "https://x.com/search?q=%22SQLite%20locked%22&f=live",
        "reply_starter": (
            "If you see 'database is locked' even with WAL + busy_timeout=5000, it's usually deferred transactions trying to upgrade a read lock to a write lock.\n\n"
            "Opening write transactions with BEGIN IMMEDIATE up front serializes writers cleanly via busy_timeout instead of failing mid-flight."
        ),
    },
)

WEEKDAY_COMMUNITY_ROTATION: dict[int, dict[str, str]] = {
    0: {
        "day_name": "Monday",
        "channel": "Reddit r/Python (1.2M devs)",
        "submit_url": "https://www.reddit.com/r/Python/submit",
        "rule": "Post full runnable stdlib breakdown + benchmark numbers in text body; put ONLY 1 ad-free GitHub Pages canonical link at the bottom (never a raw whop.com link).",
    },
    1: {
        "day_name": "Tuesday",
        "channel": "Hacker News — Show HN",
        "submit_url": "https://news.ycombinator.com/submit",
        "rule": "Submit ad-free canonical GitHub Pages URL (`?utm_source=hackernews&utm_medium=show_hn`). Post a calm 4-line technical context comment immediately after submitting.",
    },
    2: {
        "day_name": "Wednesday",
        "channel": "Reddit r/LLMDevs or r/LocalLLaMA",
        "submit_url": "https://www.reddit.com/r/LLMDevs/submit",
        "rule": "Focus on multi-agent SQLite state contention, AIMD 429 control, or MCP tool sandboxing; zero commercial links in the Reddit post itself.",
    },
    3: {
        "day_name": "Thursday",
        "channel": "X (x.com) + LinkedIn Engineering Thread",
        "submit_url": "https://x.com/compose/post",
        "rule": "Post a 2-part zero-hashtag X thread (<= 280 chars/post: Post 1 benchmark hook + canonical link, Post 2 takeaway + 1 utm_source=x CTA) and mirror on LinkedIn.",
    },
    4: {
        "day_name": "Friday",
        "channel": "Reddit r/madeinpython or r/FastAPI",
        "submit_url": "https://www.reddit.com/r/madeinpython/submit",
        "rule": "Share open stdlib architecture pattern + unit-test snippet; answer every technical comment within 2 hours to maximize weekend top-feed placement.",
    },
    5: {
        "day_name": "Saturday",
        "channel": "DEV.to `#discuss` Question Thread + Medium CodeX/Stackademic",
        "submit_url": "https://dev.to/new",
        "rule": "Publish 1 short `#discuss` `#python` architecture question on DEV.to (drives massive comment & follower velocity!) + submit 1 draft from studio.html into CodeX/Stackademic.",
    },
    6: {
        "day_name": "Sunday",
        "channel": "Patreon (29 Warm Subscribers) + Substack Weekly Digest",
        "submit_url": "https://www.patreon.com/NuwansaraT",
        "rule": "Send 1 curated weekly engineering roundup to your warm Patreon + Substack subscribers highlighting top 3 benchmarks + the $6 Complete Python Code Pack.",
    },
}


def _esc_html(val: Any, *, quote: bool = False) -> str:
    return html.escape(str(val), quote=quote).replace("`", "&#96;")


def _is_safe_http_url(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    cleaned = url.strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return False
    try:
        parsed = urllib.parse.urlparse(cleaned)
    except ValueError:
        return False
    return (
        parsed.scheme.lower() in ("http", "https")
        and bool(parsed.netloc)
        and bool(parsed.hostname)
    )


def _safe_http_url(url: Any, fallback: str = "") -> str:
    if _is_safe_http_url(url):
        return str(url).strip()
    return fallback


def _safe_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    if isinstance(val, float) and not math.isfinite(val):
        return default
    try:
        return int(val)
    except (ValueError, TypeError, OverflowError):
        return default


_FETCH_ERRORS = (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def _select_topic_reply(title: str, pillar: str, used_keys: set[str]) -> tuple[str, str]:
    low = title.lower()
    for key, keywords, badge, reply in TOPIC_REPLY_STARTERS:
        if key not in used_keys and any(k in low for k in keywords):
            used_keys.add(key)
            return badge, reply
    p_key = f"pillar_{pillar}"
    if p_key not in used_keys:
        used_keys.add(p_key)
        snip = PILLAR_REPLY_SNIPPETS.get(pillar, PILLAR_REPLY_SNIPPETS["pillar_a"])
        return snip["topic_badge"], snip["pure_reply"]
    for key, _keywords, badge, reply in TOPIC_REPLY_STARTERS:
        if key not in used_keys:
            used_keys.add(key)
            return badge, reply
    snip = PILLAR_REPLY_SNIPPETS.get(pillar, PILLAR_REPLY_SNIPPETS["pillar_a"])
    return snip["topic_badge"], snip["pure_reply"]


def _classify_pillar(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("webhook", "hmac", "stripe", "payment", "ledger", "idempoten", "billing", "escrow")):
        return "pillar_c"
    if any(k in low for k in ("sqlite", "queue", "redis", "celery", "cron", "wal", "deadlock", "lock", "postgres", "database")):
        return "pillar_b"
    return "pillar_a"


def _default_json_fetcher(url: str, timeout: float = 6.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": RADAR_USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_RADAR_SSL_CTX) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _default_text_fetcher(url: str, timeout: float = 6.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": RADAR_USER_AGENT,
            "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_RADAR_SSL_CTX) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _parse_reddit_rss(raw_xml: Any, sub_name: str) -> list[dict[str, Any]]:
    if isinstance(raw_xml, bytes):
        text = raw_xml.decode("utf-8", errors="replace")
    elif isinstance(raw_xml, str):
        text = raw_xml
    else:
        return []
    text = text.strip()
    if not text or "<" not in text:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []

    items: list[dict[str, Any]] = []
    entries = root.findall(".//{http://www.w3.org/2005/Atom}entry")
    if not entries:
        entries = root.findall(".//entry")
    if not entries:
        entries = root.findall(".//item")

    for entry in entries[:6]:
        t_el = entry.find("{http://www.w3.org/2005/Atom}title")
        if t_el is None:
            t_el = entry.find("title")
        title = (t_el.text or "").strip() if t_el is not None else ""

        link_els = entry.findall("{http://www.w3.org/2005/Atom}link")
        plain_links = entry.findall("link")
        if not link_els:
            link_els = plain_links
        elif plain_links:
            link_els = link_els + plain_links

        preferred_url = ""
        fallback_url = ""
        for l_el in link_els:
            cand = (l_el.attrib.get("href") or l_el.text or "").strip()
            if not _is_safe_http_url(cand):
                continue
            rel = str(l_el.attrib.get("rel") or "").strip().lower()
            if rel in ("", "alternate"):
                preferred_url = cand
                break
            if not fallback_url:
                fallback_url = cand

        link_url = preferred_url or fallback_url
        if not title or not link_url:
            continue
        items.append(
            {
                "platform": f"Reddit r/{sub_name}",
                "title": title,
                "url": link_url,
                "points": 5,
                "comments": 1,
                "pillar": _classify_pillar(title),
            }
        )
    return items


def discover_live_developer_threads(
    *,
    offline: bool = False,
    fetcher: Callable[[str, float], Any] = _default_json_fetcher,
    max_items: int = 8,
) -> list[dict[str, Any]]:
    """Fetch active developer threads from HN Algolia, DEV.to, and Reddit JSON/RSS with platform balance."""
    fallback_threads = [
        {
            "platform": "Hacker News",
            "title": "Ask HN: Lightweight alternatives to Redis/Celery for single-node Python background jobs?",
            "url": "https://news.ycombinator.com/from?site=sqlite.org",
            "points": 42,
            "comments": 29,
            "pillar": "pillar_b",
        },
        {
            "platform": "DEV.to #python",
            "title": "Handling OpenAI & Anthropic HTTP 429 rate limits cleanly in async/threaded Python agents",
            "url": "https://dev.to/t/python",
            "points": 28,
            "comments": 11,
            "pillar": "pillar_a",
        },
        {
            "platform": "Reddit r/LocalLLaMA",
            "title": "Securing local MCP tool servers against prompt-injected file reads and runaway tool loops",
            "url": "https://www.reddit.com/r/LocalLLaMA/hot/",
            "points": 35,
            "comments": 18,
            "pillar": "pillar_a",
        },
        {
            "platform": "Reddit r/Python",
            "title": "SQLite WAL concurrency gotchas when multiple worker processes write simultaneously",
            "url": "https://www.reddit.com/r/Python/hot/",
            "points": 51,
            "comments": 34,
            "pillar": "pillar_b",
        },
        {
            "platform": "DEV.to #security",
            "title": "Idempotent webhook processing & secret rotation without dropping in-flight Stripe/Whop events",
            "url": "https://dev.to/t/security",
            "points": 19,
            "comments": 7,
            "pillar": "pillar_c",
        },
    ]
    if offline:
        return fallback_threads[:max_items]

    hn_bucket: list[dict[str, Any]] = []
    devto_bucket: list[dict[str, Any]] = []
    reddit_bucket: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # 1. Hacker News Algolia (recent 72h stories on Python / SQLite / MCP / OpenAI / 429 / webhooks)
    try:
        min_ts = int(time.time()) - 72 * 3600
        hn_q = urllib.parse.quote('Python OR SQLite OR MCP OR OpenAI OR "429" OR webhook')
        hn_url = (
            f"https://hn.algolia.com/api/v1/search_by_date?"
            f"tags=story&numericFilters=created_at_i%3E{min_ts},points%3E3&query={hn_q}&hitsPerPage=8"
        )
        hn_data = fetcher(hn_url, 6.0)
        hits = hn_data.get("hits") if isinstance(hn_data, dict) else None
        if isinstance(hits, list):
            for hit in hits[:8]:
                if not isinstance(hit, dict):
                    continue
                oid = str(hit.get("objectID") or "").strip()
                title = str(hit.get("title") or "").strip()
                if not oid or not title:
                    continue
                item_url = f"https://news.ycombinator.com/item?id={urllib.parse.quote(oid, safe='')}"
                if not _is_safe_http_url(item_url) or item_url in seen_urls:
                    continue
                seen_urls.add(item_url)
                hn_bucket.append(
                    {
                        "platform": "Hacker News",
                        "title": title,
                        "url": item_url,
                        "points": _safe_int(hit.get("points")),
                        "comments": _safe_int(hit.get("num_comments")),
                        "pillar": _classify_pillar(title),
                    }
                )
    except _FETCH_ERRORS:
        pass

    # 2. DEV.to active Python & AI articles (excluding our own @tharushanuwansara / @faultlessai posts!)
    for tag in ("python", "ai"):
        try:
            dev_url = f"https://dev.to/api/articles?tag={tag}&per_page=8&top=2"
            dev_items = fetcher(dev_url, 6.0)
            if isinstance(dev_items, list):
                for item in dev_items:
                    if not isinstance(item, dict):
                        continue
                    u_str = str(item.get("url") or "").strip()
                    user_obj = item.get("user")
                    org_obj = item.get("organization")
                    author_u = str((user_obj.get("username") if isinstance(user_obj, dict) else "") or "").lower()
                    org_u = str((org_obj.get("slug") if isinstance(org_obj, dict) else "") or "").lower()
                    if not _is_safe_http_url(u_str) or u_str in seen_urls or author_u == "tharushanuwansara" or org_u == "faultlessai":
                        continue
                    t_str = str(item.get("title") or "").strip()
                    if not t_str:
                        continue
                    raw_tags = item.get("tag_list")
                    if isinstance(raw_tags, list):
                        tag_str = " ".join(str(t) for t in raw_tags if isinstance(t, str))
                    elif isinstance(raw_tags, str):
                        tag_str = raw_tags
                    else:
                        tag_str = ""
                    seen_urls.add(u_str)
                    devto_bucket.append(
                        {
                            "platform": f"DEV.to #{tag}",
                            "title": t_str,
                            "url": u_str,
                            "points": _safe_int(item.get("public_reactions_count")),
                            "comments": _safe_int(item.get("comments_count")),
                            "pillar": _classify_pillar(t_str + " " + tag_str),
                        }
                    )
        except _FETCH_ERRORS:
            pass

    # 3. Reddit (`r/Python`, `r/LocalLLaMA`, `r/LLMDevs`) JSON with Atom .rss fallback
    for sub_name in ("Python", "LocalLLaMA", "LLMDevs"):
        sub_added = 0
        try:
            r_url = f"https://www.reddit.com/r/{sub_name}/hot.json?limit=6"
            r_data = fetcher(r_url, 5.0)
            data_obj = r_data.get("data") if isinstance(r_data, dict) else None
            children = data_obj.get("children") if isinstance(data_obj, dict) else None
            if isinstance(children, list):
                for ch in children:
                    if not isinstance(ch, dict):
                        continue
                    d = ch.get("data")
                    if not isinstance(d, dict):
                        continue
                    perm = str(d.get("permalink") or "").strip()
                    t_str = str(d.get("title") or "").strip()
                    if not perm or not t_str:
                        continue
                    full_u = f"https://www.reddit.com{perm}" if (perm.startswith("/") and not perm.startswith("//")) else perm
                    if not _is_safe_http_url(full_u) or full_u in seen_urls:
                        continue
                    seen_urls.add(full_u)
                    reddit_bucket.append(
                        {
                            "platform": f"Reddit r/{sub_name}",
                            "title": t_str,
                            "url": full_u,
                            "points": _safe_int(d.get("score")),
                            "comments": _safe_int(d.get("num_comments")),
                            "pillar": _classify_pillar(t_str),
                        }
                    )
                    sub_added += 1
        except _FETCH_ERRORS:
            pass

        if sub_added == 0:
            try:
                rss_url = f"https://www.reddit.com/r/{sub_name}/hot.rss?limit=6"
                raw_rss = _default_text_fetcher(rss_url, 5.0) if fetcher is _default_json_fetcher else fetcher(rss_url, 5.0)
                for item in _parse_reddit_rss(raw_rss, sub_name):
                    item_url = str(item.get("url") or "").strip()
                    if not _is_safe_http_url(item_url) or item_url in seen_urls:
                        continue
                    seen_urls.add(item_url)
                    reddit_bucket.append(item)
            except _FETCH_ERRORS:
                pass

    for bucket in (hn_bucket, devto_bucket, reddit_bucket):
        bucket.sort(key=lambda x: (x["comments"] * 2 + x["points"]), reverse=True)

    # Round-robin across available platform buckets for balanced multi-community discovery
    balanced: list[dict[str, Any]] = []
    buckets = [hn_bucket, devto_bucket, reddit_bucket]
    while len(balanced) < max_items and any(buckets):
        for bucket in buckets:
            if bucket and len(balanced) < max_items:
                balanced.append(bucket.pop(0))

    if not balanced:
        return fallback_threads[:max_items]
    return balanced[:max_items]


def _pick_matching_article(articles: list[ArticleRecord], pillar: str) -> Optional[ArticleRecord]:
    matching = [a for a in reversed(articles) if a.pillar == pillar]
    if matching:
        return matching[0]
    return articles[-1] if articles else None


def generate_daily_growth_radar(
    db: PipelineDatabase,
    config: AppConfig,
    *,
    as_of_date: Optional[str] = None,
    offline: bool = False,
    fetcher: Callable[[str, float], Any] = _default_json_fetcher,
) -> dict[str, Any]:
    """Generate `site/radar.html` (`noindex`, unlisted) & `exports/daily_1hr_radar.md` for 60-min execution."""
    eff_date = (as_of_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
    try:
        weekday_idx = datetime.strptime(eff_date[:10], "%Y-%m-%d").weekday()
    except ValueError:
        weekday_idx = datetime.now(timezone.utc).weekday()

    articles = sorted(
        db.list_articles(verified_only=True),
        key=lambda a: (int(a.series_day or 999), a.slug),
    )
    latest_art = articles[-1] if articles else None
    rotation = WEEKDAY_COMMUNITY_ROTATION.get(weekday_idx, WEEKDAY_COMMUNITY_ROTATION[0])

    # Pull live revenue & view totals from SQLite + 3:30 PM Daily Budget Window + 24h Reach Forecast
    from engine.daily_budget import compute_daily_budget_status
    from engine.reach_forecast import compute_24h_reach_forecast
    from engine.rich_syndicator import build_x_thread_copy

    orders = db.list_store_orders()
    budget_stat = compute_daily_budget_status(orders, config)
    reach_forecast = compute_24h_reach_forecast(db, config, daily_budget=budget_stat)
    active_cyc = budget_stat["active_cycle"]
    runway_stat = budget_stat["runway"]
    tgt_usd = float(budget_stat.get("target_usd", 1.0))
    net_cents = sum(int(o.net_cents) for o in orders if not o.refunded and int(o.gross_cents) > 0)
    paid_orders_n = sum(1 for o in orders if not o.refunded and int(o.gross_cents) > 0)
    free_leads_n = sum(1 for o in orders if not o.refunded and int(o.gross_cents) == 0)
    net_usd = round(net_cents / 100.0, 2)
    rem_24h = float(active_cyc["remaining_usd"])
    rem_30d = round(max(0.0, 100.0 - net_usd), 2)

    threads = discover_live_developer_threads(offline=offline, fetcher=fetcher, max_items=5)
    enriched_threads: list[dict[str, Any]] = []
    used_reply_keys: set[str] = set()
    for idx, th in enumerate(threads):
        p_code = th["pillar"]
        topic_badge, reply_text = _select_topic_reply(th["title"], p_code, used_reply_keys)
        matched_art = _pick_matching_article(articles, p_code)
        # Strict Anti-Ban Rule: 4 of 5 replies contain ZERO links (pure technical value -> organic profile clicks/follows!).
        # Only card #1 (idx == 0) includes an optional ad-free canonical GitHub Pages benchmark citation.
        if idx == 0 and matched_art is not None and _is_safe_http_url(matched_art.canonical_url):
            reply_text += f"\n\n(Full stdlib benchmark if useful: {matched_art.canonical_url.strip()})"
        enriched_threads.append(
            {
                **th,
                "url": _safe_http_url(th.get("url"), fallback=""),
                "topic_badge": topic_badge,
                "reply_template": reply_text,
                "zero_link": idx > 0,
            }
        )

    hub_url = "https://faultlessai.whop.site/" if config.whop_store_url else f"{config.canonical_base_url}/"
    lead_title = latest_art.title if latest_art else "Zero-Dependency Python 3.11 & SQLite WAL Reliability"
    lead_sub = latest_art.subtitle if latest_art else "Deterministic stdlib benchmarks for production AI agents."
    lead_canon = (
        f"{latest_art.canonical_url}?utm_source=community&utm_medium=daily_drop&utm_campaign=radar_{eff_date}"
        if latest_art
        else hub_url
    )
    substack_note = (
        f"Production Python reliability rule of thumb:\n\n"
        f"{lead_sub}\n\n"
        f"Just verified [{lead_title}] inside an isolated `python3 -I` sandbox (`0` third-party pip packages). "
        f"Full benchmark + stdlib code on Faultless AI: {hub_url}"
    )
    whop_dm_welcome = (
        "Hey! Saw you grabbed the Free Python Cron & Circuit-Breaker Mini-Kit on Faultless AI — thank you! "
        "Curious what kind of Python / AI workflow you're building right now? "
        "(Also just upgraded the $6 Complete 30-Day Suite + runnable AI Cost-Firewall Gateway in faultless_gateway.py if you ever want the full stack in one zip.)"
    )
    x_source_art = latest_art or ArticleRecord(
        slug="zero-dependency-python-reliability",
        signal_fingerprint="radar_x_fallback",
        pillar="pillar_a",
        scheduled_slot="Thu",
        title="Zero-Dependency Python 3.11 & SQLite WAL Reliability",
        subtitle="Deterministic stdlib benchmarks for production AI agents.",
        tags=["python", "sqlite"],
        canonical_url=f"{config.canonical_base_url}/",
        markdown_body="",
        word_count=800,
        status="code_verified",
        verification={"code_blocks_tested": 2, "total_duration_ms": 12.0},
        series_day=1,
    )
    x_pkt = build_x_thread_copy(x_source_art, config)
    x_thread_copy = x_pkt["copy"]
    rf_tot = reach_forecast["totals"]
    rf_imp = rf_tot["impressions"]
    rf_clk = rf_tot["clicks"]
    rf_fol = rf_tot["new_followers"]
    x_search_queries = [dict(q) for q in X_LIVE_SEARCH_QUERIES]
    flagship_post_body = (
        f"Title Idea: {lead_title} (Pure Python 3.11+ Stdlib Benchmark)\n\n"
        f"{lead_sub}\n\n"
        f"- Tested inside an isolated `python3 -I` environment (`returncode == 0`, zero pip dependencies).\n"
        f"- Covers deterministic failure-injection + sub-millisecond SQLite WAL / stdlib guardrails.\n\n"
        f"Full runnable code & captured stdout benchmark:\n{lead_canon}"
    )

    # Write Markdown summary (`exports/daily_1hr_radar.md`)
    md_lines = [
        f"# Daily 60-Minute Follower & $100/mo Execution Desk ({eff_date} · {rotation['day_name']})",
        "",
        f"- **Current Net Earned:** `${net_usd:.2f} USD` (`{paid_orders_n}` paid sales, `{free_leads_n}` free Whop leads)",
        f"- **24-Hour `${tgt_usd:.2f}` Net Target:** `1 × $6.00` Complete `.py` Pack = **`~$5.36 net USD`** (`${rem_24h:.2f}` remaining)",
        f"- **30-Day `$100+` Net Target:** `10 × $6.00 + 4 × $14.00 = 14 sales` = **`~$105.20 net USD`** (`${rem_30d:.2f}` remaining)",
        f"- **24h Reach Forecast (`{reach_forecast['hours_remaining']:.1f}h` until 3:30 PM IST):** `{rf_imp['conservative']}-{rf_imp['upside']}` impressions (base `{rf_imp['base']}`), `{rf_clk['conservative']}-{rf_clk['upside']}` est. clicks (base `{rf_clk['base']}`), `+{rf_fol['conservative']}-{rf_fol['upside']}` new followers (base `+{rf_fol['base']}`)",
        "",
        "## Block 1 (Minutes 0–15): Owned Channels, Substack Note, X Thread & Medium Publication",
        f"1. **Post 1 Substack Note (`substack.com/notes`):**\n\n```text\n{substack_note}\n```\n",
        f"2. **Post 1 Zero-Hashtag 2-Part X Thread (`https://x.com/compose/post` · `<= 280` chars/post):**\n\n```text\n{x_thread_copy}\n```\n",
        f"3. **Submit 1 Lesson from Studio (`{config.canonical_base_url}/studio.html`) to `CodeX` or `Stackademic` (`88K+` followers).**",
        f"4. **Warm Welcome DM to New Free-Kit Downloaders on Whop:**\n\n```text\n{whop_dm_welcome}\n```\n",
        "## Block 2 (Minutes 15–40): 5 Pure Technical Replies on Active Developer Threads (Follower Magnet)",
    ]
    for i, item in enumerate(enriched_threads, start=1):
        safe_thread_url = _safe_http_url(item.get("url"), fallback="")
        md_lines.append(
            f"### {i}. [{item['platform']}] {item['title']} ({item['points']} pts · {item['comments']} comments)\n"
            f"- Open Thread: {safe_thread_url or '(omitted: unsafe URL)'}\n"
            f"- Reply Angle ({'ZERO-LINK Profile Magnet' if item['zero_link'] else 'Includes 1 Canonical Benchmark Link'}):\n\n"
            f"```text\n{item['reply_template']}\n```\n"
        )
    md_lines.append("## Block 2B: Live X Conversation Search Radar (Zero-Link Senior-Engineer Replies)")
    for q_item in x_search_queries:
        md_lines.append(
            f"### {q_item['query']} — {q_item['topic_badge']}\n"
            f"- Live X Search: {q_item['search_url']}\n"
            f"- Zero-Link Reply Starter:\n\n"
            f"```text\n{q_item['reply_starter']}\n```\n"
        )
    md_lines.extend(
        [
            f"## Block 3 (Minutes 40–60): Today's Rotating Flagship Drop — {rotation['channel']}",
            f"- Submit Page: {rotation['submit_url']}",
            f"- Anti-Ban Rule: {rotation['rule']}",
            f"\n```text\n{flagship_post_body}\n```\n",
        ]
    )
    md_path = config.exports_dir / "daily_1hr_radar.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    # Build unlisted `noindex` `site/radar.html` (zero raw backticks outside <script>)
    copy_payloads: dict[str, str] = {
        "substack_note": substack_note,
        "x_thread": x_thread_copy,
        "whop_dm": whop_dm_welcome,
        "flagship_post": flagship_post_body,
    }
    thread_cards_html: list[str] = []
    for i, item in enumerate(enriched_threads, start=1):
        key = f"reply_{i}"
        copy_payloads[key] = item["reply_template"]
        badge_cls = "tag-safe" if item["zero_link"] else "tag-canon"
        badge_txt = "Zero-Link Follower Reply" if item["zero_link"] else "1 Canonical Benchmark Link"
        safe_thread_url = _safe_http_url(item.get("url"), fallback="")
        open_thread_el = (
            f'<a class="rbtn rbtn-primary" href="{_esc_html(safe_thread_url, quote=True)}" target="_blank" rel="noopener">1. Open Live Thread ↗</a>'
            if safe_thread_url
            else '<span class="rbtn" aria-disabled="true">1. Thread Link Unavailable</span>'
        )
        thread_cards_html.append(
            f'<div class="rcard">'
            f'<label class="chk-row"><input type="checkbox" data-task="thread_{i}" /> '
            f'<span><strong>[{_esc_html(item["platform"])}]</strong> {_esc_html(item["title"])}</span></label>'
            f'<div class="rmeta"><span>{_esc_html(item["topic_badge"])}</span> · '
            f'<span>{item["points"]} reactions/pts · {item["comments"]} comments</span> · '
            f'<span class="{badge_cls}">{badge_txt}</span></div>'
            f"<pre>{_esc_html(item['reply_template'])}</pre>"
            f'<div class="ractions">'
            f"{open_thread_el}"
            f'<button type="button" class="rbtn" data-copy="{key}">2. Copy Technical Reply</button>'
            f"</div></div>"
        )

    x_search_cards_html: list[str] = []
    for idx_q, q_item in enumerate(x_search_queries, start=1):
        q_key = f"x_search_{q_item['key']}"
        copy_payloads[q_key] = q_item["reply_starter"]
        safe_search_url = _safe_http_url(q_item.get("search_url"), fallback="https://faultlessai.whop.site/")
        x_search_cards_html.append(
            f'<div class="rcard">'
            f'<label class="chk-row"><input type="checkbox" data-task="xsearch_{idx_q}" /> '
            f'<span><strong>[{_esc_html(q_item["query"])}]</strong> {_esc_html(q_item["topic_badge"])}</span></label>'
            f'<div class="rmeta"><span class="tag-safe">Zero-Link Follower Reply</span> · '
            f'<span>Live X conversation triage</span></div>'
            f"<pre>{_esc_html(q_item['reply_starter'])}</pre>"
            f'<div class="ractions">'
            f'<a class="rbtn rbtn-primary" href="{_esc_html(safe_search_url, quote=True)}" target="_blank" rel="noopener">Open Live X Search ↗</a>'
            f'<button type="button" class="rbtn" data-copy="{q_key}">Copy Zero-Link X Reply</button>'
            f"</div></div>"
        )

    safe_json = json.dumps(copy_payloads).replace("</", "<\\/")
    studio_url = _safe_http_url(f"{config.canonical_base_url}/studio.html", fallback="https://faultlessai.whop.site/")
    safe_submit_url = _safe_http_url(rotation.get("submit_url"), fallback="https://faultlessai.whop.site/")
    radar_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <title>Faultless AI — Daily 60-Min Engineering Triage &amp; Distribution Desk ({_esc_html(eff_date)})</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@500;600;700&family=Gilda+Display&family=Inter:wght@400;500;600&display=swap" rel="stylesheet" />
  <style>
    :root {{ --bg: #faf9f5; --surface: #ffffff; --ink: #171717; --muted: #525252; --border: #e5e2da; --accent: #1d4ed8; --ok: #15803d; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: 'Inter', system-ui, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.55; text-align: left; }}
    .wrap {{ max-width: 1040px; margin: 0 auto; padding: 2rem 1.25rem 4rem; }}
    .kicker {{ font-family: 'Cinzel', Georgia, serif; letter-spacing: 0.05em; font-size: 0.85rem; color: var(--muted); text-transform: uppercase; }}
    h1 {{ font-family: 'Gilda Display', Georgia, serif; font-weight: 400; font-size: 2rem; margin: 0.3rem 0 0.9rem; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 0.85rem; margin-bottom: 1.5rem; }}
    .kpi {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem; }}
    .kpi-lbl {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }}
    .kpi-val {{ font-size: 1.45rem; font-weight: 600; margin-top: 0.2rem; }}
    .kpi-sub {{ font-size: 0.82rem; color: var(--muted); margin-top: 0.2rem; }}
    .block-sec {{ margin-top: 1.75rem; }}
    .block-sec h2 {{ font-family: 'Cinzel', Georgia, serif; font-size: 1rem; letter-spacing: 0.04em; border-bottom: 1px solid var(--border); padding-bottom: 0.45rem; }}
    .rcard {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.15rem; margin-top: 0.85rem; }}
    .chk-row {{ display: flex; align-items: flex-start; gap: 0.6rem; cursor: pointer; font-size: 0.98rem; }}
    .chk-row input {{ width: 20px; height: 20px; margin-top: 0.15rem; flex-shrink: 0; }}
    .rmeta {{ font-size: 0.82rem; color: var(--muted); margin: 0.4rem 0 0.6rem 1.85rem; }}
    .tag-safe {{ color: var(--ok); font-weight: 600; }}
    .tag-canon {{ color: var(--accent); font-weight: 600; }}
    pre {{ background: #f5f3ec; border: 1px solid var(--border); border-radius: 6px; padding: 0.75rem; overflow-x: auto; white-space: pre-wrap; font-size: 0.85rem; margin: 0.5rem 0 0.75rem 1.85rem; }}
    .ractions {{ display: flex; flex-wrap: wrap; gap: 0.5rem; margin-left: 1.85rem; }}
    .rbtn {{ min-height: 44px; padding: 0.5rem 0.9rem; border-radius: 6px; border: 1px solid var(--border); background: #f8f7f3; color: var(--ink); font-size: 0.85rem; font-weight: 500; cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; }}
    .rbtn-primary {{ background: #171717; color: #fff; border-color: #171717; }}
    #toast {{ position: fixed; bottom: 1.25rem; right: 1.25rem; background: #171717; color: #fff; padding: 0.7rem 1.1rem; border-radius: 8px; font-size: 0.9rem; opacity: 0; pointer-events: none; transition: opacity 0.18s ease; }}
    #toast.show {{ opacity: 1; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="kicker">Faultless AI · Unlisted Operator Desk ({_esc_html(eff_date)} · {_esc_html(rotation["day_name"])})</div>
    <h1>Daily 60-Minute Follower &amp; $100/Month Execution Radar</h1>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-lbl">Net Earned Balance</div>
        <div class="kpi-val">${net_usd:.2f} USD</div>
        <div class="kpi-sub">{paid_orders_n} paid orders · {free_leads_n} Whop free leads</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">Daily ${tgt_usd:.2f} Target (3:30 PM IST)</div>
        <div class="kpi-val">${active_cyc["net_usd"]:.2f} / ${tgt_usd:.2f}</div>
        <div class="kpi-sub">Runway: {runway_stat["days_funded"]:.2f}d · ${rem_24h:.2f} left ({_esc_html(active_cyc["countdown_short"])})</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">30-Day $100+ Net Target</div>
        <div class="kpi-val">14 Total Sales</div>
        <div class="kpi-sub">10 × $6 + 4 × $14 = ~$105.20 net (${rem_30d:.2f} to go)</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">Automated Supply Live</div>
        <div class="kpi-val">{len(articles)} Tutorials</div>
        <div class="kpi-sub">1x/day flagship cadence</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">24h Reach &amp; Follower Forecast</div>
        <div class="kpi-val">{rf_imp["conservative"]}–{rf_imp["upside"]} Views</div>
        <div class="kpi-sub">Base {rf_imp["base"]} views · {rf_clk["base"]} est. clicks · +{rf_fol["conservative"]}–{rf_fol["upside"]} followers</div>
      </div>
    </div>

    <section class="block-sec">
      <h2>Minutes 0–15 · Substack Note, X Thread, Medium &amp; Warm Subscribers</h2>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b1_x_thread" /> <span><strong>Post 1 Zero-Hashtag 2-Part X Thread</strong> (<code>&le; 280</code> chars/post, <code>0</code> hashtags, <code>&le; 1</code> <code>utm_source=x</code> link)</span></label>
        <pre>{_esc_html(x_thread_copy)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="https://x.com/compose/post" target="_blank" rel="noopener">Open X Compose ↗</a>
          <button type="button" class="rbtn" data-copy="x_thread">Copy X 2-Post Thread</button>
          <a class="rbtn" href="{_esc_html(studio_url, quote=True)}" target="_blank" rel="noopener">Open Ordered Studio ↗</a>
        </div>
      </div>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b1_substack" /> <span><strong>Post Today's Substack Note</strong> (reaches non-followers across Substack's AI/Python feed) + import <code>substack_feed.xml</code> if not done yet</span></label>
        <pre>{_esc_html(substack_note)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="https://substack.com/notes" target="_blank" rel="noopener">Open Substack Notes ↗</a>
          <button type="button" class="rbtn" data-copy="substack_note">Copy Substack Note</button>
          <a class="rbtn" href="{_esc_html(studio_url, quote=True)}" target="_blank" rel="noopener">Open Ordered 01→{len(articles):02d} Rich Studio ↗</a>
        </div>
      </div>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b1_warm" /> <span><strong>Send 1 Warm Welcome / Patreon Release Note</strong> (message new Whop free-kit downloaders + 29 Patreon followers)</span></label>
        <pre>{_esc_html(whop_dm_welcome)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="https://whop.com/dashboard/biz_Af4z3lgivbct7t/" target="_blank" rel="noopener">Open Whop Members ↗</a>
          <a class="rbtn" href="https://www.patreon.com/NuwansaraT" target="_blank" rel="noopener">Open Patreon (29 Followers) ↗</a>
          <button type="button" class="rbtn" data-copy="whop_dm">Copy Warm Welcome Note</button>
        </div>
      </div>
    </section>

    <section class="block-sec">
      <h2>Minutes 15–40 · Live Developer Q&amp;A Radar (5 Pure Technical Replies = Daily Followers)</h2>
      {"".join(thread_cards_html)}
    </section>

    <section class="block-sec">
      <h2>Minutes 30–45 · Live X Conversation Search Radar (Zero-Link Senior-Engineer Replies)</h2>
      {"".join(x_search_cards_html)}
    </section>

    <section class="block-sec">
      <h2>Minutes 40–60 · Today's Rotating Flagship Drop: {_esc_html(rotation["channel"])}</h2>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b3_flagship" /> <span><strong>Publish Today's Flagship Benchmark</strong> ({_esc_html(rotation["rule"])})</span></label>
        <pre>{_esc_html(flagship_post_body)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="{_esc_html(safe_submit_url, quote=True)}" target="_blank" rel="noopener">Open {_esc_html(rotation["channel"])} ↗</a>
          <button type="button" class="rbtn" data-copy="flagship_post">Copy Flagship Benchmark Post</button>
        </div>
      </div>
    </section>
  </div>
  <div id="toast" role="status" aria-live="polite"></div>
  <script>
    var PAYLOADS = {safe_json};
    var STORAGE_PREFIX = 'faultless_radar_{_esc_html(eff_date)}_';
    var toastEl = document.getElementById('toast');
    var tmr = null;
    function toast(msg) {{
      toastEl.textContent = msg;
      toastEl.classList.add('show');
      if (tmr) clearTimeout(tmr);
      tmr = setTimeout(function() {{ toastEl.classList.remove('show'); }}, 2200);
    }}
    document.querySelectorAll('input[type="checkbox"][data-task]').forEach(function(cb) {{
      var k = STORAGE_PREFIX + cb.getAttribute('data-task');
      try {{ cb.checked = localStorage.getItem(k) === '1'; }} catch (e) {{}}
      cb.addEventListener('change', function() {{
        try {{ localStorage.setItem(k, cb.checked ? '1' : '0'); }} catch (e) {{}}
      }});
    }});
    document.addEventListener('click', function(ev) {{
      var btn = ev.target.closest('button[data-copy]');
      if (!btn) return;
      var k = btn.getAttribute('data-copy');
      if (PAYLOADS[k]) {{
        navigator.clipboard.writeText(PAYLOADS[k]).then(function() {{
          toast('Copied to clipboard!');
        }});
      }}
    }});
  </script>
</body>
</html>
"""
    site_radar_path = config.site_dir / "radar.html"
    site_radar_path.parent.mkdir(parents=True, exist_ok=True)
    site_radar_path.write_text(radar_html, encoding="utf-8")

    exp_radar_html = config.exports_dir / "daily_1hr_radar.html"
    exp_radar_html.write_text(radar_html, encoding="utf-8")

    return {
        "generated_at": utc_now_iso(),
        "date": eff_date,
        "weekday": rotation["day_name"],
        "flagship_channel": rotation["channel"],
        "threads_discovered": len(enriched_threads),
        "x_search_queries": x_search_queries,
        "radar_html": str(site_radar_path),
        "radar_md": str(md_path),
        "net_usd": net_usd,
        "target_24h_usd": round(tgt_usd, 2),
        "daily_cutoff": "15:30 Asia/Colombo",
        "daily_active_net_usd": float(active_cyc["net_usd"]),
        "daily_days_funded": float(runway_stat["days_funded"]),
        "target_30d_net_usd": 105.2,
        "reach_forecast": reach_forecast,
    }
