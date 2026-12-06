"""Multi-source live AI & developer trend harvester (DEV.to Top-7, HN Algolia, GitHub REST, PyPI RSS + Seeds)."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from engine.curriculum_30d import EXTRA_21_PILLAR_SEEDS
from engine.db import utc_now_iso
from engine.devto_client import build_ssl_context
from engine.models import TopicSignal
from engine.trend_research import research_market_trends
from engine.verifier import BANNED_SLOP_PHRASES

_HARVESTER_SSL_CTX = build_ssl_context()

USER_AGENT = "FaultlessAI-Autopilot/2.0 (+https://nuwansaratharusha.github.io/kofi-devto-autopilot)"

_MD_LINK_CLEAN_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_RAW_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_UNSAFE_PROSE_CHARS_RE = re.compile(r"[*_`<>[\]()]")
_FLUFF_TITLE_PATTERNS = (
    "top 10 ",
    "top 5 ",
    "meme monday",
    "music monday",
    "welcome thread",
    "what was your win",
    "watercooler",
)

# 9 deterministic, evergreen buyer-intent seeds (3 weeks of Mon/Wed/Fri publishing offline)
DETERMINISTIC_PILLAR_SEEDS: list[TopicSignal] = [
    # Monday — Pillar A: Fault-Tolerant AI & API Guardrails
    TopicSignal(
        pillar="pillar_a",
        blueprint_key="pillar_a_circuit_breaker_json",
        title="Zero-Dependency Python Circuit Breakers & Self-Repairing JSON Routers for Unreliable LLM APIs",
        source="deterministic_seed",
        source_url="https://docs.python.org/3/library/urllib.request.html",
        score=240,
        tags=["python", "ai", "architecture", "backend"],
        summary="Benchmarking deterministic CLOSED -> OPEN -> HALF_OPEN state machines, strict JSON repair loops, and hard token budgets without heavy agent frameworks.",
    ),
    TopicSignal(
        pillar="pillar_a",
        blueprint_key="pillar_a_retry_after_jitter",
        title="Why Naive Exponential Backoff Causes Retry Storms (And Fixing HTTP 429 With Full Jitter in Pure Python)",
        source="deterministic_seed",
        source_url="https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/",
        score=215,
        tags=["python", "api", "reliability", "webdev"],
        summary="Empirical simulation comparing synchronized retries against Retry-After-aware full jitter and sliding-window circuit breakers.",
    ),
    TopicSignal(
        pillar="pillar_a",
        blueprint_key="pillar_a_token_budget_failover",
        title="Enforcing Deterministic Token Ceilings and Multi-Provider Failover in Tool-Calling Loops",
        source="deterministic_seed",
        source_url="https://docs.python.org/3/library/dataclasses.html",
        score=195,
        tags=["python", "ai", "security", "programming"],
        summary="Preventing runaway overnight API bills with strict scalar schema validation and instant secondary-provider failover.",
    ),
    # Wednesday — Pillar B: Zero-Cost Backend, SQLite WAL Queues & Cron Automation
    TopicSignal(
        pillar="pillar_b",
        blueprint_key="pillar_b_sqlite_wal_queue",
        title="Replacing Redis Queue With a 180-Line Transactional SQLite WAL Job Broker & Dead-Letter CLI",
        source="deterministic_seed",
        source_url="https://www.sqlite.org/wal.html",
        score=260,
        tags=["python", "sqlite", "database", "backend"],
        summary="Benchmarking atomic BEGIN IMMEDIATE visibility-timeout leases, crash recovery, and dead-letter replay on a single $0 disk volume.",
    ),
    TopicSignal(
        pillar="pillar_b",
        blueprint_key="pillar_b_idempotent_cron_leases",
        title="Eliminating Overlapping Cron Double-Execution With SQLite WAL Leases and Stale-Lock Takeover",
        source="deterministic_seed",
        source_url="https://www.sqlite.org/lang_transaction.html",
        score=225,
        tags=["python", "devops", "sqlite", "automation"],
        summary="How to stop overlapping GitHub Actions and crontab triggers from double-sending emails while recovering automatically after worker OOM kills.",
    ),
    TopicSignal(
        pillar="pillar_b",
        blueprint_key="pillar_b_priority_backoff_dlq",
        title="Poison-Pill Isolation: Designing Exponential NACK Backoff and Dead-Letter Replay in SQLite",
        source="deterministic_seed",
        source_url="https://www.sqlite.org/pragma.html",
        score=200,
        tags=["python", "sqlite", "architecture", "devops"],
        summary="Isolating malformed background payloads so 1 failing webhook never stalls 10,000 healthy jobs.",
    ),
    # Friday — Pillar C: Idempotent Webhooks & Double-Entry Ledger Teardowns
    TopicSignal(
        pillar="pillar_c",
        blueprint_key="pillar_c_hmac_ledger",
        title="Constant-Time HMAC Webhook Verification & Integer-Cent Double-Entry SQL Ledgers in Python",
        source="deterministic_seed",
        source_url="https://docs.python.org/3/library/hmac.html",
        score=250,
        tags=["python", "security", "sql", "backend"],
        summary="Defending payment webhooks against timing side-channels, 5-minute replay windows, and floating-point rounding drift.",
    ),
    TopicSignal(
        pillar="pillar_c",
        blueprint_key="pillar_c_replay_nonce_dedup",
        title="Why Timestamp Windows Alone Fail Webhook Security (Atomic SQLite Nonce Deduplication Under Load)",
        source="deterministic_seed",
        source_url="https://docs.python.org/3/library/sqlite3.html",
        score=220,
        tags=["security", "python", "api", "database"],
        summary="Blocking captured-payload replay attacks inside the 300-second tolerance window using atomic WAL nonce tables.",
    ),
    TopicSignal(
        pillar="pillar_c",
        blueprint_key="pillar_c_reconciliation_audit",
        title="Zero-Drift Payment Reconciliation: Auditing Payment Webhooks Against Immutable SQL Postings",
        source="deterministic_seed",
        source_url="https://www.sqlite.org/stricttables.html",
        score=190,
        tags=["sql", "python", "fintech", "architecture"],
        summary="Detecting missing webhooks and unbalanced journal entries with pure SQLite views and deterministic invariants.",
    ),
    *EXTRA_21_PILLAR_SEEDS,
]


def _sanitize_external_text(raw: str, *, max_len: int = 140) -> str:
    """Strip HTML, Markdown links, raw URLs, formatting tokens & banned slop phrases from live feeds."""
    txt = _HTML_TAG_RE.sub(" ", str(raw or ""))
    txt = _MD_LINK_CLEAN_RE.sub(r"\1", txt)
    txt = _RAW_URL_RE.sub(" ", txt)
    txt = _UNSAFE_PROSE_CHARS_RE.sub(" ", txt)
    for phrase in BANNED_SLOP_PHRASES:
        txt = re.sub(re.escape(phrase), " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s+", " ", txt).strip(" -:;,.|")
    if len(txt) <= max_len:
        return txt
    clipped = txt[:max_len].rsplit(" ", 1)[0].strip(" -:;,.|")
    return clipped or txt[:max_len].strip()


def _default_http_get(url: str, timeout: float = 4.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
        },
        method="GET",
    )
    ctx = _HARVESTER_SSL_CTX if url.lower().startswith("https://") else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read(262_144)  # Cap read at 256 KiB for memory & disk hygiene


def _fetch_with_backoff(
    url: str,
    http_get: Callable[[str, float], bytes],
    *,
    retries: int = 2,
    timeout: float = 4.0,
    sleeper: Callable[[float], None] = time.sleep,
) -> Optional[bytes]:
    for attempt in range(1, retries + 1):
        try:
            return http_get(url, timeout)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            if attempt < retries:
                sleeper(0.2 * attempt)
    return None


def _classify_pillar(text: str) -> tuple[str, str, list[str]]:
    """Route live developer signals onto high-engagement AI/MCP/SQLite/Security blueprints & tags."""
    lowered = text.lower()

    # 1. AI Abuse, Multi-Account Sybil, Spend Caps, API Key Drain, Webhooks & Replay Protection
    if any(
        k in lowered
        for k in (
            "abuse",
            "multiple account",
            "sybil",
            "bot",
            "wallet",
            "billing",
            "webhook",
            "hmac",
            "replay",
            "nonce",
            "stripe",
        )
    ):
        return ("pillar_c", "pillar_c_ai_api_abuse_guard", ["ai", "python", "security", "webdev"])

    # 2. Multi-Agent Concurrency, SQLite WAL, Shared Agent State, Queues & Local Persistence
    if any(
        k in lowered
        for k in (
            "sqlite",
            "wal",
            "two process",
            "concurrent",
            "lock",
            "queue",
            "worker",
            "memory",
            "cron",
            "scheduler",
            "database",
        )
    ):
        if any(k in lowered for k in ("fts5", "bm25", "search", "rag", "retrieval")):
            return ("pillar_b", "pillar_b_fts5_bm25_hybrid_search", ["ai", "python", "sqlite", "programming"])
        return ("pillar_b", "pillar_b_multi_agent_sqlite_wal", ["ai", "python", "sqlite", "agents"])

    # 3. MCP (Model Context Protocol), Tool-Calling Agents, Sandboxes, Regression & Eval Guardrails
    if any(k in lowered for k in ("mcp", "webmcp", "json-rpc", "sandbox")):
        return ("pillar_a", "pillar_a_mcp_stdio_guard", ["ai", "python", "agents", "security"])
    if any(
        k in lowered
        for k in (
            "tool",
            "agent",
            "agentic",
            "claude",
            "cursor",
            "gemini",
        )
    ):
        if any(k in lowered for k in ("regression", "eval", "shadow", "test", "audit", "diff")):
            return ("pillar_a", "pillar_a_canary_shadow_scoring", ["ai", "python", "programming", "testing"])
        if any(k in lowered for k in ("dag", "workflow", "pipeline", "graph", "orchestrat")):
            return ("pillar_a", "pillar_a_dag_tool_orchestrator", ["ai", "python", "agents", "architecture"])
        return ("pillar_a", "pillar_a_mcp_stdio_guard", ["ai", "python", "agents", "security"])

    # 4. Caching, Embeddings, Streaming, Rate Limits & Token Budgets
    if any(k in lowered for k in ("cache", "dedup", "embedding")):
        return ("pillar_a", "pillar_a_canonical_prompt_cache", ["ai", "python", "sqlite", "performance"])
    if any(k in lowered for k in ("stream", "sse", "timeout", "stall")):
        return ("pillar_a", "pillar_a_streaming_sse_watchdog", ["ai", "python", "backend", "programming"])
    if any(k in lowered for k in ("429", "rate limit", "quota", "jitter", "backoff")):
        return ("pillar_a", "pillar_a_adaptive_aimd_concurrency", ["ai", "python", "api", "programming"])
    return ("pillar_a", "pillar_a_mcp_stdio_guard", ["ai", "python", "agents", "programming"])


def synthesize_trending_hook_title(raw_title: str, blueprint_key: str) -> str:
    """Convert raw feed headlines into visceral, curiosity-driven engineering problem hooks (<= 96 chars)."""
    clean = _sanitize_external_text(raw_title, max_len=52)
    # Remove noisy Show HN / repo prefixes for cleaner hooks
    clean = re.sub(r"^(?:show hn|ask hn|tell hn)\s*:\s*", "", clean, flags=re.IGNORECASE).strip()
    short_topic = clean[:44].rsplit(" ", 1)[0].strip(" -:;,.|") if len(clean) > 44 else clean
    if not short_topic:
        short_topic = "Production AI Agents"

    templates = {
        "pillar_a_mcp_stdio_guard": "How to Stop Hallucinated MCP Tool Calls From Escaping Your Python Sandbox",
        "pillar_b_multi_agent_sqlite_wal": "What SQLite Actually Does When 10 AI Agents Write Shared State at Once",
        "pillar_c_ai_api_abuse_guard": "What Happens When Scripts Farm Multi-Account AI Quotas (Pure Python Guardrails)",
        "pillar_a_canary_shadow_scoring": "Zero Repeat AI Agent Regressions: Deterministic Shadow-Eval Scoring in Python",
        "pillar_a_dag_tool_orchestrator": "Running Multi-Step AI Agent Tool Pipelines Without Cyclic Deadlocks in Python",
        "pillar_a_canonical_prompt_cache": "Cutting Duplicate LLM & Tool Spend 80% With Content-Addressed SQLite Caching",
        "pillar_b_fts5_bm25_hybrid_search": "Replacing Paid Vector Databases With Pure SQLite FTS5 BM25 for Local AI Agents",
        "pillar_a_streaming_sse_watchdog": "Why Stalled LLM Streams Hang Workers for 120s (Monotonic Watchdog Fix in Python)",
        "pillar_a_adaptive_aimd_concurrency": "Stopping HTTP 429 Retry Storms Across Parallel AI Workers With AIMD Control",
    }
    candidate = templates.get(
        blueprint_key,
        f"What Breaks Under Real AI Load: {short_topic} (Zero-Dep Python Benchmark)",
    )
    return candidate[:96].rstrip()


def fetch_devto_trending_signals(
    http_get: Callable[[str, float], bytes] = _default_http_get,
    sleeper: Callable[[float], None] = time.sleep,
) -> list[TopicSignal]:
    """Harvest live top-7-day viral developer discussions from DEV.to `#ai` and `#python`."""
    results: list[TopicSignal] = []
    seen_urls: set[str] = set()
    seen_fps: set[str] = set()
    now_iso = utc_now_iso()

    for tag in ("ai", "python"):
        url = f"https://dev.to/api/articles?top=7&per_page=8&tag={tag}"
        raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
        if not raw:
            continue
        try:
            items = json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            continue
        if not isinstance(items, list):
            continue

        for item in items[:8]:
            if not isinstance(item, dict):
                continue
            raw_title = str(item.get("title") or "").strip()
            low_title = raw_title.lower()
            if len(raw_title) < 18 or any(pat in low_title for pat in _FLUFF_TITLE_PATTERNS):
                continue

            user_obj = item.get("user") if isinstance(item.get("user"), dict) else {}
            author_user = str(user_obj.get("username") or "").strip().lower()
            art_url = str(item.get("url") or item.get("canonical_url") or "").strip()
            if (
                not art_url.startswith("https://")
                or author_user in {"tharushanuwansara", "faultlessai"}
                or "tharushanuwansara" in art_url.lower()
                or "faultlessai" in art_url.lower()
                or "nuwansaratharusha" in art_url.lower()
                or art_url in seen_urls
            ):
                continue

            desc = _sanitize_external_text(str(item.get("description") or raw_title), max_len=120)
            tag_list = item.get("tag_list") if isinstance(item.get("tag_list"), list) else []
            combined = f"{raw_title} {desc} {' '.join(str(t) for t in tag_list)}"
            pillar, bp_key, tags = _classify_pillar(combined)

            reactions = max(0, int(item.get("public_reactions_count") or item.get("positive_reactions_count") or 0))
            comments = max(0, int(item.get("comments_count") or 0))
            velocity = reactions * 3 + comments * 4
            if reactions >= 10 or velocity >= 30:
                score = min(380, max(272, 260 + min(120, velocity // 2)))
            else:
                score = min(268, 235 + velocity)

            hook_title = synthesize_trending_hook_title(raw_title, bp_key)
            clean_ref = _sanitize_external_text(raw_title, max_len=85)
            sig = TopicSignal(
                pillar=pillar,
                blueprint_key=bp_key,
                title=hook_title,
                source="devto_trending",
                source_url=art_url,
                score=score,
                tags=tags,
                summary=f"Inspired by trending community debate on {clean_ref} ({reactions} reactions, {comments} comments)",
                discovered_at=now_iso,
            ).with_defaults(now_iso)
            if sig.fingerprint in seen_fps:
                continue
            seen_urls.add(art_url)
            seen_fps.add(sig.fingerprint)
            results.append(sig)
    return results


def fetch_hn_signals(
    http_get: Callable[[str, float], bytes] = _default_http_get,
    sleeper: Callable[[float], None] = time.sleep,
) -> list[TopicSignal]:
    query = urllib.parse.quote(
        "MCP OR \"AI agent\" OR LLM OR \"SQLite WAL\" OR \"rate limit\" OR \"circuit breaker\""
    )
    url = f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=points%3E30&hitsPerPage=6&query={query}"
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return []
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return []

    results: list[TopicSignal] = []
    seen_urls: set[str] = set()
    seen_fps: set[str] = set()
    now_iso = utc_now_iso()
    for hit in payload.get("hits", [])[:5]:
        raw_title = str(hit.get("title") or "").strip()
        if len(raw_title) < 15:
            continue
        pillar, bp_key, tags = _classify_pillar(raw_title)
        obj_id = str(hit.get("objectID") or "0")
        ext_url = str(hit.get("url") or f"https://news.ycombinator.com/item?id={obj_id}").strip()
        if not ext_url.startswith("https://"):
            ext_url = f"https://news.ycombinator.com/item?id={obj_id}"
        if ext_url in seen_urls:
            continue
        points = max(0, int(hit.get("points") or 50))
        score = min(360, 268 + (points - 80) // 3) if points >= 80 else min(260, 175 + points)
        clean_ref = _sanitize_external_text(raw_title, max_len=90)
        sig = TopicSignal(
            pillar=pillar,
            blueprint_key=bp_key,
            title=synthesize_trending_hook_title(raw_title, bp_key),
            source="hn_algolia",
            source_url=ext_url,
            score=score,
            tags=tags,
            summary=f"Empirical Python benchmark addressing live Hacker News engineering thread on {clean_ref}",
            discovered_at=now_iso,
        ).with_defaults(now_iso)
        if sig.fingerprint in seen_fps:
            continue
        seen_urls.add(ext_url)
        seen_fps.add(sig.fingerprint)
        results.append(sig)
    return results


def fetch_github_trending_signals(
    http_get: Callable[[str, float], bytes] = _default_http_get,
    sleeper: Callable[[float], None] = time.sleep,
) -> list[TopicSignal]:
    since_date = (datetime.now(timezone.utc) - timedelta(days=21)).strftime("%Y-%m-%d")
    q = urllib.parse.quote(f"language:python (mcp OR ai-agent OR agentic OR sqlite) created:>{since_date}")
    url = f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page=4"
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return []
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return []

    results: list[TopicSignal] = []
    seen_urls: set[str] = set()
    seen_fps: set[str] = set()
    now_iso = utc_now_iso()
    for item in payload.get("items", [])[:4]:
        full_name = _sanitize_external_text(str(item.get("full_name") or ""), max_len=60)
        desc = _sanitize_external_text(
            str(item.get("description") or "Zero-dependency Python AI reliability pattern"),
            max_len=110,
        )
        html_url = str(item.get("html_url") or "https://github.com").strip()
        if not full_name or not html_url.startswith("https://") or html_url in seen_urls:
            continue
        pillar, bp_key, tags = _classify_pillar(f"{full_name} {desc}")
        stars = max(0, int(item.get("stargazers_count") or 20))
        score = min(355, 266 + (stars - 100) // 4) if stars >= 100 else min(255, 155 + stars)
        sig = TopicSignal(
            pillar=pillar,
            blueprint_key=bp_key,
            title=synthesize_trending_hook_title(f"{full_name} {desc}", bp_key),
            source="github_rest",
            source_url=html_url,
            score=score,
            tags=tags,
            summary=f"Benchmarked Python stdlib architecture inspired by trending open-source repo {full_name} ({stars} stars)",
            discovered_at=now_iso,
        ).with_defaults(now_iso)
        if sig.fingerprint in seen_fps:
            continue
        seen_urls.add(html_url)
        seen_fps.add(sig.fingerprint)
        results.append(sig)
    return results


def fetch_pypi_rss_signals(
    http_get: Callable[[str, float], bytes] = _default_http_get,
    sleeper: Callable[[float], None] = time.sleep,
) -> list[TopicSignal]:
    url = "https://pypi.org/rss/updates.xml"
    raw = _fetch_with_backoff(url, http_get, sleeper=sleeper)
    if not raw:
        return []
    try:
        root = ET.fromstring(raw.decode("utf-8", errors="replace"))
    except ET.ParseError:
        return []

    results: list[TopicSignal] = []
    now_iso = utc_now_iso()
    for item in root.findall("./channel/item")[:8]:
        title = _sanitize_external_text(item.findtext("title") or "", max_len=60)
        desc = _sanitize_external_text(item.findtext("description") or "", max_len=110)
        link = (item.findtext("link") or "").strip()
        combined = f"{title} {desc}"
        if not any(k in combined.lower() for k in ("sqlite", "retry", "webhook", "queue", "async", "agent", "mcp", "llm")):
            continue
        if not link.startswith("https://"):
            continue
        pillar, bp_key, tags = _classify_pillar(combined)
        results.append(
            TopicSignal(
                pillar=pillar,
                blueprint_key=bp_key,
                title=f"Stdlib First vs Package Bloat: Benchmarking {title[:56]} Patterns",
                source="pypi_rss",
                source_url=link,
                score=185,
                tags=tags,
                summary=f"Evaluating zero-dependency Python stdlib alternatives alongside ecosystem release {title}",
                discovered_at=now_iso,
            ).with_defaults(now_iso)
        )
        if len(results) >= 2:
            break
    return results


def harvest_signals(
    *,
    offline: bool = False,
    http_get: Callable[[str, float], bytes] = _default_http_get,
    sleeper: Callable[[float], None] = time.sleep,
) -> list[TopicSignal]:
    """Return deterministic pillar seeds enriched with multi-source live AI trends when online."""
    now_iso = utc_now_iso()
    collected: list[TopicSignal] = []

    if not offline:
        collected.extend(fetch_devto_trending_signals(http_get=http_get, sleeper=sleeper))
        collected.extend(fetch_hn_signals(http_get=http_get, sleeper=sleeper))
        collected.extend(fetch_github_trending_signals(http_get=http_get, sleeper=sleeper))
        collected.extend(fetch_pypi_rss_signals(http_get=http_get, sleeper=sleeper))
        trend_report = research_market_trends(offline=False, http_get=http_get, sleeper=sleeper)
        collected.extend(trend_report.get("signals", []))

    collected.extend(seed.with_defaults(now_iso) for seed in DETERMINISTIC_PILLAR_SEEDS)

    # Deduplicate by fingerprint preserving highest velocity score
    deduped: dict[str, TopicSignal] = {}
    for sig in collected:
        prev = deduped.get(sig.fingerprint)
        if prev is None or sig.score > prev.score:
            deduped[sig.fingerprint] = sig
    return list(deduped.values())
