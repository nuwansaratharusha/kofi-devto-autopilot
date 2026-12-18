"""Comprehensive 4-Tier Opaque-Box E2E Test Suite for Faultless AI (`kofi-devto-autopilot`).

Tiers & Requirement Groups (140 tests >= 138 threshold for 12 features F1-F12):
- Tier 1 (60 tests, 5 per feature F1-F12):
  - TestE2ETier1GroupASeoGeoSite (10 tests: F1, F3)
  - TestE2ETier1GroupBPostSeoGeo (5 tests: F2)
  - TestE2ETier1GroupCTrendResearch (15 tests: F4, F5, F6)
  - TestE2ETier1GroupDPipelineAndDay31 (10 tests: F7, F8)
  - TestE2ETier1GroupEDistributionAndSkills (5 tests: F9)
  - TestE2ETier1GroupFDashboardSidecarsBudget (15 tests: F10, F11, F12)
- Tier 2 (36 tests, 3 per feature F1-F12):
  - TestE2ETier2Boundaries
- Tier 3 (38 tests, pairwise & full-chain interactions):
  - TestE2ETier3CrossFeature
- Tier 4 (6 tests, multi-feature E2E workloads):
  - TestE2ETier4RealWorldScenarios

Scope Alignment (Follow-up 2026-12-06T12:41:07Z):
Strictly preserves 100% of the existing Faultless AI Python & AI Reliability curriculum,
3 Pillars (`pillar_a`, `pillar_b`, `pillar_c`), Day 01..30 -> Day 31+ ordered series,
and 4 verified `.zip` products ($0, $2 tip, $6, $14, $15).
100% Python 3.11+ stdlib, zero external network calls, zero external browser popups,
strict `tempfile.TemporaryDirectory()` workspace isolation.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import hmac
import inspect
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from unittest import mock

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import autopilot
from autopilot import (
    build_arg_parser,
    cmd_audit_seo_geo,
    cmd_build_site,
    cmd_list_articles,
    cmd_report_30d,
    cmd_research_trends,
    cmd_run_daily,
    cmd_run_pipeline,
    create_dashboard_handler,
    main as autopilot_main,
)
from engine.art_catalog import DAY_CAPTIONS, get_article_art_metadata, resolve_cover_plate
from engine.composer import VALID_BLUEPRINT_KEYS, compose_article
from engine.config import AppConfig
from engine.daily_budget import COLOMBO_TZ, compute_daily_budget_status
from engine.dashboard import build_insights_payload, write_static_dashboard
from engine.db import PipelineDatabase
from engine.devto_client import DevtoClient, HttpResult, sanitize_devto_tags
from engine.distribution_packets import (
    MAX_STOREFRONT_LINKS_PER_ARTICLE,
    PUBLICATIONS,
    RADAR_COMMUNITIES,
    assert_packet_link_cap,
    build_article_distribution_packets,
    collect_storefront_hosts,
    write_distribution_packets,
)
from engine.experiment import compute_series_day_for_date
from engine.exporter import export_article_bundle
from engine.harvester import DETERMINISTIC_PILLAR_SEEDS, harvest_signals
from engine.models import ArticleRecord, ChannelMetricRecord, StoreOrderRecord, TopicSignal, series_day_denominator
from engine.nasio_client import export_nasio_daily_pack
from engine.patreon_client import export_patreon_bundle, generate_patreon_weekly_batch
from engine.pin_renderer import PNG_SIGNATURE, render_pin_png_bytes, render_pin_svg
from engine.seo_geo import (
    AI_CRAWLERS,
    REQUIRED_JSONLD_TYPES,
    audit_site_seo_geo,
    build_article_seo_geo_payload,
    render_llms_full_txt,
    render_llms_txt,
    render_robots_txt,
    render_sitemap_xml,
    submit_indexnow,
)
from engine.site_builder import build_static_site
from engine.trend_research import (
    OFFLINE_PILLAR_TREND_SEEDS,
    PILLAR_TREND_PROFILES,
    research_market_trends,
    score_trend_candidate,
)
from engine.verifier import BANNED_SLOP_PHRASES, count_prose_words, verify_article
from engine.whop_client import export_whop_daily_pack
from products.builder import build_all_products, load_catalog

DEFAULT_TEST_ENV: dict[str, str] = {
    "BRAND_NAME": "Faultless AI",
    "AUTHOR_NAME": "Tharusha Nuwansara",
    "TIMEZONE": "Asia/Colombo",
    "CANONICAL_BASE_URL": "https://nuwansaratharusha.github.io/kofi-devto-autopilot",
    "EXPERIMENT_START_DATE": "2026-11-18",
    "EXPERIMENT_END_DATE": "2026-12-18",
    "DAILY_BUDGET_START_ISO": "2026-12-06T15:30:00+05:30",
    "DAILY_BUDGET_TARGET_CENTS": "100",
    "DAILY_BUDGET_CUTOFF_HOUR": "15",
    "DAILY_BUDGET_CUTOFF_MINUTE": "30",
    "WHOP_COMPANY_ID": "biz_Af4z3lgivbct7t",
    "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
    "WHOP_FREE_CHECKOUT_URL": "https://whop.com/checkout/free-kit",
    "WHOP_MICRO_CHECKOUT_URL": "https://whop.com/checkout/plan_CAcJaGu00Zr9N/",
    "WHOP_IMPULSE_CHECKOUT_URL": "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/",
    "WHOP_PAID_CHECKOUT_URL": "https://whop.com/checkout/pro-kit",
    "WHOP_CHALLENGE_CHECKOUT_URL": "https://whop.com/checkout/challenge-pack",
    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
    "LEMONSQUEEZY_STORE_URL": "https://faultlessai.lemonsqueezy.com",
    "GUMROAD_STORE_URL": "https://faultlessai.gumroad.com",
    "SUBSTACK_PUBLICATION_URL": "https://faultlessai.substack.com",
    "DEVTO_API_KEY": "",
    "WHOP_API_KEY": "",
    "WHOP_WEBHOOK_SECRET": "",
    "PATREON_CREATOR_ACCESS_TOKEN": "",
    "PINTEREST_ACCESS_TOKEN": "",
    "BLOGGER_REFRESH_TOKEN": "",
    "LEMONSQUEEZY_API_KEY": "",
    "GUMROAD_ACCESS_TOKEN": "",
    "NO_PROXY": "127.0.0.1,localhost",
}

SIDECAR_ROOT = Path.home() / ".gemini" / "config" / "sidecars"
USER_CONFIG_PATH = Path.home() / ".gemini" / "config" / "user_config.json"


def _copy_tree_filtered(src: Path, dst: Path) -> None:
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"),
        dirs_exist_ok=True,
    )


def _create_isolated_workspace(
    tmp_dir: str | Path,
    *,
    name: str = "ws",
    copy_code: bool = False,
    copy_art_plates: bool = False,
    env_overrides: dict[str, str] | None = None,
) -> tuple[Path, AppConfig]:
    ws = Path(tmp_dir) / name
    ws.mkdir(parents=True, exist_ok=True)
    _copy_tree_filtered(PROJECT_ROOT / "products", ws / "products")

    if copy_code:
        shutil.copy2(PROJECT_ROOT / "autopilot.py", ws / "autopilot.py")
        _copy_tree_filtered(PROJECT_ROOT / "engine", ws / "engine")

    if copy_art_plates:
        plates_src = PROJECT_ROOT / "site" / "art_plates"
        if plates_src.is_dir():
            plates_dst = ws / "site" / "art_plates"
            plates_dst.mkdir(parents=True, exist_ok=True)
            for jpg in sorted(plates_src.glob("day*.jpg")):
                shutil.copy2(jpg, plates_dst / jpg.name)

    env = dict(DEFAULT_TEST_ENV)
    if env_overrides:
        env.update(env_overrides)

    env_lines = [f"{k}={v}" for k, v in env.items()]
    (ws / ".env").write_text("\n".join(env_lines) + "\n", encoding="utf-8")
    cfg = AppConfig.load(ws, environ=env)
    return ws, cfg


def _load_products_fast(ws: Path) -> list[dict[str, Any]]:
    manifest = ws / "products" / "dist" / "manifest.json"
    if manifest.is_file():
        return list(json.loads(manifest.read_text(encoding="utf-8")).get("products") or [])
    catalog = load_catalog(ws)
    return [
        {
            "slug": p["slug"],
            "title": p["title"],
            "price_usd": p["price_usd"],
            "zip_filename": p["zip_filename"],
            "size_bytes": 1024,
            "file_count": 3,
            "sha256": hashlib.sha256(p["slug"].encode("utf-8")).hexdigest(),
        }
        for p in catalog.get("products", [])
    ]


def _load_live_24_articles_readonly() -> list[ArticleRecord]:
    live_db = PROJECT_ROOT / "state" / "pipeline.db"
    conn = sqlite3.connect(f"file:{live_db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT * FROM articles
             WHERE status = 'published_live'
               AND COALESCE(series_day, id) <= 24
             ORDER BY COALESCE(series_day, id) ASC, id ASC
             LIMIT 24
            """
        ).fetchall()
        return [PipelineDatabase._row_to_article(row) for row in rows]
    finally:
        conn.close()


def _seed_articles_with_fk_signals(db: PipelineDatabase, articles: list[ArticleRecord]) -> None:
    """Insert matching TopicSignal rows before saving pre-built ArticleRecords to satisfy FK constraint."""
    signals: list[TopicSignal] = []
    for art in articles:
        signals.append(
            TopicSignal(
                pillar=art.pillar,
                title=art.title,
                source="deterministic_seed",
                source_url=art.canonical_url or "https://docs.python.org/3/",
                score=200,
                tags=list(art.tags[:4]) or ["python"],
                summary=art.subtitle or art.title,
                blueprint_key="pillar_a_circuit_breaker_json",
                fingerprint=art.signal_fingerprint,
                discovered_at=art.created_at or "2026-11-18T00:00:00Z",
            )
        )
    db.upsert_signals(signals)
    for sig in signals:
        db.mark_signal_used(sig.fingerprint)
    for art in articles:
        db.save_article(art)


def _seed_articles_fast(
    db: PipelineDatabase,
    cfg: AppConfig,
    count: int = 3,
    *,
    start_day: int = 1,
) -> list[ArticleRecord]:
    """Compose `count` valid 3-pillar articles and mark verified quickly for site/dashboard E2E tests."""
    all_seeds = list(DETERMINISTIC_PILLAR_SEEDS)
    created: list[ArticleRecord] = []
    base_dt = datetime(2026, 11, 18, 9, 0, 0, tzinfo=timezone.utc)
    for offset in range(count):
        day_num = start_day + offset
        seed = all_seeds[(day_num - 1) % len(all_seeds)]
        sig = TopicSignal(
            pillar=seed.pillar,
            title=f"{seed.title} Part {day_num}" if day_num > len(all_seeds) else seed.title,
            source=seed.source,
            source_url=seed.source_url,
            score=seed.score,
            tags=list(seed.tags),
            summary=seed.summary,
            blueprint_key=seed.blueprint_key,
        ).with_defaults((base_dt + timedelta(days=day_num - 1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        db.upsert_signals([sig])
        art = compose_article(sig, cfg, series_day=day_num)
        art.status = "published_live"
        art.word_count = count_prose_words(art.markdown_body)
        art.verification = {"code_blocks_tested": 2, "total_duration_ms": 44.5 + offset}
        art.created_at = (base_dt + timedelta(days=day_num - 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        art.updated_at = art.created_at
        saved = db.save_article(art)
        db.mark_signal_used(sig.fingerprint)
        created.append(saved)
    return created


def _run_cli_subprocess(
    ws: Path,
    args: list[str],
    *,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(DEFAULT_TEST_ENV)
    if env_overrides:
        env.update(env_overrides)
    env["PYTHONPATH"] = str(ws)
    return subprocess.run(
        [sys.executable, str(ws / "autopilot.py"), *args],
        cwd=str(ws),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _mock_http_get_all_feeds(
    *,
    fail_sources: set[str] | None = None,
    malformed_sources: set[str] | None = None,
    include_zero_trend: bool = True,
) -> Callable[[str, float], bytes]:
    fails = fail_sources or set()
    malformed = malformed_sources or set()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    hn_hits = [
        {
            "title": "Show HN: Circuit breaker and JSON schema repair for Python LLM routers",
            "url": "https://github.com/acme/py-llm-circuit-breaker",
            "points": 210,
            "num_comments": 48,
            "created_at": now_iso,
            "objectID": "9101",
        },
        {
            "title": "SQLite WAL BEGIN IMMEDIATE queue outperforms Redis for single-node Python workers",
            "url": "https://github.com/acme/sqlite-wal-bench",
            "points": 185,
            "num_comments": 39,
            "created_at": now_iso,
            "objectID": "9102",
        },
    ]
    if include_zero_trend:
        hn_hits.append(
            {
                "title": "Zero point stale noise item",
                "url": "https://news.ycombinator.com/item?id=9103",
                "points": 0,
                "num_comments": 0,
                "objectID": "9103",
            }
        )
    hn_bytes = json.dumps({"hits": hn_hits}).encode("utf-8")

    reddit_python = json.dumps(
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "title": "Eliminating database is locked in SQLite WAL cron workers with BEGIN IMMEDIATE",
                            "selftext": "Transactional SQLite WAL leases and dead-letter backoff in Python stdlib.",
                            "permalink": "/r/Python/comments/py99/sqlite_wal_leases/",
                            "ups": 260,
                            "num_comments": 62,
                            "stickied": False,
                            "over_18": False,
                        }
                    }
                ]
            }
        }
    ).encode("utf-8")

    reddit_localllama = json.dumps(
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "title": "Token budget failover and hedged tail latency for local LLM agents",
                            "selftext": "Circuit breaker and Retry-After jitter guardrails for MCP tool routing.",
                            "permalink": "/r/LocalLLaMA/comments/ll77/token_budget_failover/",
                            "ups": 195,
                            "num_comments": 44,
                            "stickied": False,
                            "over_18": False,
                        }
                    }
                ]
            }
        }
    ).encode("utf-8")

    reddit_backend = json.dumps(
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "title": "Constant-time HMAC webhook verification and double-entry SQLite ledger",
                            "selftext": "Blocking replay nonce attacks inside a 300s timestamp window.",
                            "permalink": "/r/backend/comments/bk88/hmac_double_entry_ledger/",
                            "ups": 170,
                            "num_comments": 29,
                            "stickied": False,
                            "over_18": False,
                        }
                    }
                ]
            }
        }
    ).encode("utf-8")

    reddit_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Reddit Dev</title>
  <entry>
    <title>Shadow evaluation and canary diff scoring for LLM agent tool pipelines</title>
    <link rel="alternate" href="https://www.reddit.com/r/MachineLearning/comments/ml55/shadow_eval/" />
    <content type="html">Evaluating regression risk across tool-calling agents in Python stdlib.</content>
    <updated>{now_iso}</updated>
  </entry>
</feed>""".encode("utf-8")

    arxiv_atom = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2612.00456v1</id>
    <title>Sandboxed MCP Tool Execution and DAG Orchestration for Autonomous LLM Agents</title>
    <summary>Preventing cyclic deadlocks and unsafe stdio tool calls in Python agent runtimes.</summary>
    <published>{now_iso}</published>
    <link rel="alternate" type="text/html" href="http://arxiv.org/abs/2612.00456v1" />
    <category term="cs.AI" />
  </entry>
</feed>""".encode("utf-8")

    github_json = json.dumps(
        {
            "items": [
                {
                    "full_name": "acme-dev/sqlite-outbox-relay",
                    "description": "Transactional SQLite WAL outbox relay and FTS5 hybrid search in stdlib Python",
                    "html_url": "https://github.com/acme-dev/sqlite-outbox-relay",
                    "stargazers_count": 340,
                    "forks_count": 31,
                    "pushed_at": now_iso,
                    "topics": ["python", "sqlite", "outbox"],
                }
            ]
        }
    ).encode("utf-8")

    pypi_rss = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>hmac-webhook-guard 1.4.0</title>
    <link>https://pypi.org/project/hmac-webhook-guard/</link>
    <description>Dual-key HMAC webhook secret rotation and replay nonce deduplication</description>
    <pubDate>Sun, 06 Dec 2026 09:00:00 GMT</pubDate>
  </item>
</channel></rss>""".encode("utf-8")

    devto_json = json.dumps(
        [
            {
                "title": "Stopping Sybil Multi-Account AI API Quota Drain With Pure Python",
                "description": "Subnet spend caps and atomic request idempotency ledgers.",
                "url": "https://dev.to/otherdev/sybil-api-quota-guard-11",
                "public_reactions_count": 96,
                "comments_count": 34,
                "published_at": now_iso,
                "tag_list": ["python", "ai", "security"],
                "user": {"username": "otherdev"},
            }
        ]
    ).encode("utf-8")

    python_blog_atom = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Python 3.14 SQLite WAL Checkpoint Tuning and Subprocess Isolation</title>
    <link rel="alternate" href="https://blog.python.org/2026/12/sqlite-wal-checkpoint.html" />
    <summary>Preventing WAL starvation and tightening sandboxed subprocess execution in Python stdlib.</summary>
    <updated>{now_iso}</updated>
  </entry>
</feed>""".encode("utf-8")

    def _mock_get(url: str, _timeout: float = 8.0) -> bytes:
        low = url.lower()
        if "hn.algolia.com" in low:
            if "hn" in fails:
                raise urllib.error.URLError("HN timeout")
            if "hn" in malformed:
                return b"{broken json"
            return hn_bytes
        if "reddit.com" in low:
            if "reddit" in fails:
                raise urllib.error.URLError("Reddit timeout")
            if "reddit_json" in fails and "hot.json" in low:
                raise urllib.error.URLError("429 JSON blocked")
            if "reddit" in malformed:
                return b"{broken" if "hot.json" in low else b"<feed><broken"
            if "hot.rss" in low:
                return reddit_rss
            if "/r/python/" in low:
                return reddit_python
            if "/r/localllama/" in low:
                return reddit_localllama
            return reddit_backend
        if "export.arxiv.org" in low:
            if "arxiv" in fails:
                raise urllib.error.URLError("arXiv timeout")
            if "arxiv" in malformed:
                return b"<feed><broken"
            return arxiv_atom
        if "api.github.com" in low:
            if "github" in fails:
                raise urllib.error.URLError("GitHub 403")
            if "github" in malformed:
                return b"{broken"
            return github_json
        if "pypi.org" in low:
            if "pypi" in fails:
                raise urllib.error.URLError("PyPI timeout")
            if "pypi" in malformed:
                return b"<rss><broken"
            return pypi_rss
        if "dev.to/api" in low:
            if "devto" in fails:
                raise urllib.error.URLError("DEV.to timeout")
            if "devto" in malformed:
                return b"{broken"
            return devto_json
        if "blog.python.org" in low:
            if "python_blog" in fails:
                raise urllib.error.URLError("Python blog timeout")
            if "python_blog" in malformed:
                return b"<feed><broken"
            return python_blog_atom
        raise urllib.error.URLError(f"Unexpected mock URL: {url}")

    return _mock_get


def _urlopen_mock_router(mock_get: Callable[[str, float], bytes]) -> Callable[..., Any]:
    class _FakeResp:
        def __init__(self, status: int, body: bytes) -> None:
            self.status = status
            self._body = body
            self.headers: dict[str, str] = {}

        def read(self, _amt: int | None = None) -> bytes:
            return self._body

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *_a: Any) -> None:
            return None

    def _fake_urlopen(req_or_url: Any, timeout: float = 8.0, **_kw: Any) -> _FakeResp:
        url = req_or_url.full_url if hasattr(req_or_url, "full_url") else str(req_or_url)
        if "api.indexnow.org" in url.lower():
            return _FakeResp(202, b"Accepted")
        return _FakeResp(200, mock_get(url, timeout))

    return _fake_urlopen


def _http_req(
    url: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    if isinstance(body, dict):
        raw = json.dumps(body).encode("utf-8")
    else:
        raw = body
    hdrs = dict(headers or {})
    if isinstance(body, dict) and "Content-Type" not in hdrs:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url=url, data=raw, headers=hdrs, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=8) as resp:
            return int(resp.status), resp.read(), {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as err:
        try:
            data = err.read()
        finally:
            err.close()
        return int(err.code), data, {}


def _extract_json_ld_blocks(post_html: str) -> list[dict[str, Any]]:
    pattern = re.compile(
        r'<script\s+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        re.DOTALL | re.IGNORECASE,
    )
    out: list[dict[str, Any]] = []
    for raw in pattern.findall(post_html):
        obj = json.loads(raw)
        if isinstance(obj, list):
            out.extend(x for x in obj if isinstance(x, dict))
        elif isinstance(obj, dict):
            out.append(obj)
    return out


def _no_scripts_html(raw_html: str) -> str:
    return re.sub(r"<script\b[^>]*>.*?</script>", "", raw_html, flags=re.DOTALL | re.IGNORECASE)


# =============================================================================
# TIER 1 — GROUP A: SEO/GEO Site Files & Audit (F1, F3: 10 Tests)
# =============================================================================
class TestE2ETier1GroupASeoGeoSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.ws, cls.cfg = _create_isolated_workspace(
            cls._tmp.name,
            name="group_a",
            copy_code=True,
            copy_art_plates=True,
        )
        cls.db = PipelineDatabase(cls.cfg.db_path)
        cls.articles = _seed_articles_fast(cls.db, cls.cfg, count=3)
        cls.products = _load_products_fast(cls.ws)
        cls.build_res = build_static_site(cls.articles, cls.products, cls.cfg)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_t1_f1_01_robots_txt_allows_all_9_crawlers_and_sitemap(self) -> None:
        robots_path = self.cfg.site_dir / "robots.txt"
        self.assertTrue(robots_path.is_file())
        robots = robots_path.read_text(encoding="utf-8")
        expected_crawlers = (
            "Googlebot",
            "Bingbot",
            "GPTBot",
            "OAI-SearchBot",
            "ChatGPT-User",
            "ClaudeBot",
            "PerplexityBot",
            "Google-Extended",
            "Applebot-Extended",
        )
        for crawler in expected_crawlers:
            self.assertIn(f"User-agent: {crawler}\nAllow: /", robots)
        self.assertIn("User-agent: *\nAllow: /", robots)
        self.assertIn(
            f"Sitemap: {self.cfg.canonical_base_url}/sitemap.xml",
            robots,
        )

    def test_t1_f1_02_llms_txt_lists_3_pillars_kits_and_ordered_articles(self) -> None:
        llms_path = self.cfg.site_dir / "llms.txt"
        self.assertTrue(llms_path.is_file())
        llms = llms_path.read_text(encoding="utf-8")
        self.assertTrue(llms.startswith("# Faultless AI"))
        self.assertIn("\n> ", llms)
        for p in ("pillar_a", "pillar_b", "pillar_c"):
            self.assertIn(p, llms)
        for price in ("$0", "$6", "$14", "$15"):
            self.assertIn(price, llms)
        self.assertLess(llms.index("Day 01/30"), llms.index("Day 02/30"))
        self.assertLess(llms.index("Day 02/30"), llms.index("Day 03/30"))
        for art in self.articles:
            self.assertIn(art.canonical_url, llms)

    def test_t1_f1_03_llms_full_txt_contains_summaries_metrics_and_faqs(self) -> None:
        llms_full = (self.cfg.site_dir / "llms-full.txt").read_text(encoding="utf-8")
        self.assertIn("## Full Article Dossiers", llms_full)
        self.assertIn("FAQs:", llms_full)
        self.assertIn("verified blocks", llms_full)
        for art in self.articles:
            self.assertIn(art.canonical_url, llms_full)
            self.assertIn(art.pillar, llms_full)
        self.assertLess(llms_full.index("### [Day 01/30]"), llms_full.index("### [Day 02/30]"))

    def test_t1_f1_04_sitemap_xml_indexes_root_posts_feeds_and_llms(self) -> None:
        sm_path = self.cfg.site_dir / "sitemap.xml"
        root = ET.fromstring(sm_path.read_text(encoding="utf-8"))
        locs = {el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text}
        base = self.cfg.canonical_base_url
        for expected in (
            f"{base}/",
            f"{base}/llms.txt",
            f"{base}/llms-full.txt",
            f"{base}/feed.xml",
            f"{base}/substack_feed.xml",
            f"{base}/pinterest_feed.xml",
            f"{base}/articles.json",
            *(art.canonical_url for art in self.articles),
        ):
            self.assertIn(expected, locs)
        lastmods = [el.text.strip() for el in root.iter() if el.tag.endswith("lastmod") and el.text]
        self.assertEqual(len(lastmods), len(self.articles))

    def test_t1_f1_05_indexnow_offline_keyfile_and_mocked_live_submit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            base = self.cfg.canonical_base_url
            urls = [f"{base}/", self.articles[0].canonical_url]
            called = False

            def _unexpected_post(*_a: Any, **_kw: Any) -> tuple[int, str]:
                nonlocal called
                called = True
                return 200, "ok"

            with mock.patch.dict(os.environ, {"INDEXNOW_KEY": ""}, clear=False):
                off = submit_indexnow(
                    urls,
                    base,
                    offline=True,
                    site_dir=site_dir,
                    http_post=_unexpected_post,
                )
            self.assertFalse(called)
            self.assertTrue(off["ok"])
            self.assertIn(off["status"], {"skipped_offline", "dry_run"})
            self.assertEqual(off["submitted"], 0)
            self.assertTrue(Path(off["key_file"]).is_file())

            captured: dict[str, Any] = {}

            def _mock_post(endpoint: str, body: bytes, headers: dict[str, str]) -> tuple[int, str]:
                captured["endpoint"] = endpoint
                captured["payload"] = json.loads(body.decode("utf-8"))
                captured["headers"] = headers
                return 202, "Accepted"

            live = submit_indexnow(
                urls,
                base,
                key="e2e_test_indexnow_key_2026",
                offline=False,
                site_dir=site_dir,
                http_post=_mock_post,
            )
            self.assertTrue(live["ok"])
            self.assertEqual(live["status"], "submitted")
            self.assertEqual(live["submitted"], 2)
            self.assertEqual(captured["payload"]["host"], "nuwansaratharusha.github.io")
            self.assertEqual(captured["payload"]["key"], "e2e_test_indexnow_key_2026")
            self.assertEqual(
                captured["payload"]["keyLocation"],
                f"{base}/e2e_test_indexnow_key_2026.txt",
            )
            self.assertEqual(captured["payload"]["urlList"], urls)

    def test_t1_f3_01_audit_site_seo_geo_passes_on_valid_built_site(self) -> None:
        audit = audit_site_seo_geo(
            self.cfg.site_dir,
            articles=self.articles,
            base_url=self.cfg.canonical_base_url,
        )
        self.assertTrue(audit["passed"], audit["errors"])
        self.assertEqual(audit["errors"], [])
        self.assertTrue(all(audit["checks"].values()))

    def test_t1_f3_02_cli_audit_seo_geo_json_exit_zero(self) -> None:
        proc = _run_cli_subprocess(self.ws, ["audit-seo-geo", "--json"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["passed"], payload.get("errors"))
        self.assertEqual(payload["checked_posts"], len(self.articles))

    def test_t1_f3_03_cli_audit_seo_geo_human_readable_output(self) -> None:
        proc = _run_cli_subprocess(self.ws, ["audit-seo-geo"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertIn("robots=True", proc.stdout)
        self.assertIn("llms=True", proc.stdout)
        self.assertIn("sitemap=True", proc.stdout)
        self.assertIn(f"posts={len(self.articles)}/{len(self.articles)}", proc.stdout)

    def test_t1_f3_04_audit_reports_exact_post_and_crawler_counts(self) -> None:
        audit = audit_site_seo_geo(
            self.cfg.site_dir,
            articles=self.articles,
            base_url=self.cfg.canonical_base_url,
        )
        self.assertEqual(audit["checked_posts"], len(self.articles))
        self.assertEqual(audit["checks"]["posts_passed"], len(self.articles))
        self.assertEqual(audit["checks"]["posts_total"], len(self.articles))
        self.assertGreaterEqual(len(AI_CRAWLERS), 9)

    def test_t1_f3_05_audit_supports_custom_canonical_base_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_base = "https://custom.example/hub"
            ws, cfg = _create_isolated_workspace(
                tmp,
                name="custom_base",
                copy_code=True,
                env_overrides={"CANONICAL_BASE_URL": custom_base},
            )
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=2)
            build_static_site(arts, _load_products_fast(ws), cfg)
            proc = _run_cli_subprocess(
                ws,
                ["audit-seo-geo", "--json"],
                env_overrides={"CANONICAL_BASE_URL": custom_base},
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertTrue(res["passed"], res.get("errors"))
            self.assertEqual(res["base_url"], custom_base)
            self.assertIn(f"Sitemap: {custom_base}/sitemap.xml", (cfg.site_dir / "robots.txt").read_text(encoding="utf-8"))
            self.assertIn(f"{custom_base}/llms-full.txt", (cfg.site_dir / "llms.txt").read_text(encoding="utf-8"))


# =============================================================================
# TIER 1 — GROUP B: 24-Post Retrofit & New Post SEO/GEO (F2: 5 Tests)
# =============================================================================
class TestE2ETier1GroupBPostSeoGeo(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.ws, cls.cfg = _create_isolated_workspace(
            cls._tmp.name,
            name="group_b_24",
            copy_art_plates=True,
        )
        cls.live_24 = _load_live_24_articles_readonly()
        cls.products = _load_products_fast(cls.ws)
        cls.build_res = build_static_site(cls.live_24, cls.products, cls.cfg)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_t1_f2_01_all_24_retrofitted_posts_contain_4_json_ld_schemas(self) -> None:
        self.assertEqual(len(self.live_24), 24)
        for art in self.live_24:
            post_html = (self.cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
            blocks = _extract_json_ld_blocks(post_html)
            types = {b.get("@type") for b in blocks}
            self.assertTrue(
                set(REQUIRED_JSONLD_TYPES).issubset(types),
                f"{art.slug} missing schemas: {set(REQUIRED_JSONLD_TYPES) - types}",
            )

    def test_t1_f2_02_all_24_posts_contain_og_and_twitter_meta_tags(self) -> None:
        required_tags = (
            'property="og:site_name"',
            'property="og:title"',
            'property="og:description"',
            'property="og:url"',
            'property="og:image"',
            'property="og:type" content="article"',
            'property="article:published_time"',
            'property="article:modified_time"',
            'property="article:section"',
            'name="twitter:card" content="summary_large_image"',
            'name="twitter:title"',
            'name="twitter:description"',
            'name="twitter:image"',
        )
        for art in self.live_24:
            post_html = (self.cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
            for marker in required_tags:
                self.assertIn(marker, post_html, f"{art.slug} missing {marker}")

    def test_t1_f2_03_visible_geo_citation_summary_and_faq_parity(self) -> None:
        dt_re = re.compile(r"<dt>(.*?)</dt>", re.DOTALL)
        for art in self.live_24:
            post_html = (self.cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
            self.assertIn('<section class="geo-citation-summary"', post_html)
            self.assertIn('<section class="geo-faq"', post_html)
            faq_section = post_html.split('<section class="geo-faq"', 1)[1].split("</section>", 1)[0]
            visible_qs = [re.sub(r"\s+", " ", q).strip() for q in dt_re.findall(faq_section)]
            blocks = _extract_json_ld_blocks(post_html)
            faq_ld = next(b for b in blocks if b.get("@type") == "FAQPage")
            ld_qs = [re.sub(r"\s+", " ", item["name"]).strip() for item in faq_ld["mainEntity"]]
            import html as _html
            visible_unescaped = [_html.unescape(q) for q in visible_qs]
            self.assertEqual(visible_unescaped, ld_qs, f"FAQ parity mismatch for {art.slug}")

    def test_t1_f2_04_internal_pillar_and_topic_cluster_links(self) -> None:
        for art in self.live_24:
            post_html = (self.cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
            self.assertIn('<nav class="geo-cluster-links"', post_html)
            cluster_nav = post_html.split('<nav class="geo-cluster-links"', 1)[1].split("</nav>", 1)[0]
            self.assertIn("../", cluster_nav)
            self.assertIn("?topic=", cluster_nav)
            econtent = post_html.split('<div class="e-content">', 1)[1].split("</article>", 1)[0]
            hrefs = re.findall(r'href="([^"]+)"', econtent)
            sf_count = sum(1 for h in hrefs if "whop.com" in h or "gumroad.com" in h or "lemonsqueezy.com" in h)
            self.assertLessEqual(sf_count, 2)

    def test_t1_f2_05_new_post_html_single_article_and_zero_table_invariant(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="day25_new", copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            # Seed Days 1..24 into temp DB quickly, then compose Day 25 via cmd_run_daily
            _seed_articles_with_fk_signals(db, self.live_24)
            daily = cmd_run_daily(
                cfg,
                date_str="2026-12-12",
                offline=True,
                advance_series=True,
                max_new_articles=1,
                slot_cooldown_minutes=0,
            )
            self.assertEqual(daily["series_day"], 25)
            slug = daily["article"]["slug"]
            post_html = (cfg.site_dir / "posts" / slug / "index.html").read_text(encoding="utf-8")
            self.assertEqual(post_html.count("<article"), 1)
            self.assertNotIn("<table", post_html.lower())
            types = {b.get("@type") for b in _extract_json_ld_blocks(post_html)}
            self.assertTrue(set(REQUIRED_JSONLD_TYPES).issubset(types))
            self.assertIn("geo-citation-summary", post_html)
            self.assertIn("geo-faq", post_html)


# =============================================================================
# TIER 1 — GROUP C: 3-Pillar Developer Trend Research (F4, F5, F6: 15 Tests)
# =============================================================================
class TestE2ETier1GroupCTrendResearch(unittest.TestCase):
    def test_t1_f4_01_live_mocked_harvester_parses_all_zero_key_dev_sources(self) -> None:
        mock_get = _mock_http_get_all_feeds()
        res = research_market_trends(
            offline=False,
            limit=20,
            http_get=mock_get,
            sleeper=lambda _s: None,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "live")
        sources = {c["source"] for c in res["candidates"]}
        self.assertGreaterEqual(len(sources), 4)
        self.assertIn("hn_algolia", sources)

    def test_t1_f4_02_reddit_atom_rss_fallback_when_json_fails(self) -> None:
        mock_get = _mock_http_get_all_feeds(fail_sources={"reddit_json"})
        res = research_market_trends(
            offline=False,
            limit=20,
            http_get=mock_get,
            sleeper=lambda _s: None,
        )
        self.assertTrue(res["ok"])
        sources = {c["source"] for c in res["candidates"]}
        self.assertIn("reddit_rss", sources)

    def test_t1_f4_03_offline_mode_returns_deterministic_3pillar_trend_seeds(self) -> None:
        res = research_market_trends(offline=True, limit=9)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "offline")
        self.assertGreaterEqual(len(res["signals"]), 3)
        pillars = {s.pillar for s in res["signals"]}
        self.assertEqual(pillars, {"pillar_a", "pillar_b", "pillar_c"})

    def test_t1_f4_04_harvester_integrates_trends_preserving_30_seeds(self) -> None:
        self.assertEqual(len(DETERMINISTIC_PILLAR_SEEDS), 30)
        before_fps = [s.fingerprint for s in DETERMINISTIC_PILLAR_SEEDS]
        mock_get = _mock_http_get_all_feeds()
        signals = harvest_signals(offline=False, http_get=mock_get, sleeper=lambda _s: None)
        self.assertEqual(len(DETERMINISTIC_PILLAR_SEEDS), 30)
        self.assertEqual([s.fingerprint for s in DETERMINISTIC_PILLAR_SEEDS], before_fps)
        self.assertGreater(len(signals), 30)
        self.assertTrue(any(s.source != "deterministic_seed" and s.score >= 270 for s in signals))

    def test_t1_f4_05_cli_research_trends_offline_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, _ = _create_isolated_workspace(tmp, name="cli_rt", copy_code=True)
            proc = _run_cli_subprocess(ws, ["research-trends", "--offline", "--limit", "6", "--json"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["mode"], "offline")
            self.assertIn("filtered_zero_trend", payload)
            self.assertLessEqual(len(payload["candidates"]), 6)
            self.assertGreaterEqual(len(payload["candidates"]), 3)

    def test_t1_f5_01_composite_score_equals_velocity_times_pillar_fit(self) -> None:
        scored = score_trend_candidate(
            {
                "title": "Replacing Redis queue with SQLite WAL BEGIN IMMEDIATE leases in Python",
                "summary": "Benchmarking concurrent worker leases and dead-letter recovery in SQLite WAL.",
                "source": "reddit_json",
                "source_url": "https://www.reddit.com/r/Python/comments/1/wal/",
                "points": 220,
                "comments": 45,
            }
        )
        self.assertFalse(scored["is_zero_trend"])
        self.assertGreater(scored["trend_velocity"], 0.0)
        self.assertLessEqual(scored["trend_velocity"], 100.0)
        self.assertGreater(scored["pillar_fit"], 0.0)
        self.assertLessEqual(scored["pillar_fit"], 1.0)
        self.assertEqual(
            scored["composite_score"],
            round(scored["trend_velocity"] * scored["pillar_fit"], 4),
        )

    def test_t1_f5_02_nonzero_signals_map_to_270_400_topic_signal_score(self) -> None:
        res = research_market_trends(offline=True, limit=12)
        for sig in res["signals"]:
            self.assertGreaterEqual(sig.score, 270)
            self.assertLessEqual(sig.score, 400)
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="db_prio")
            db = PipelineDatabase(cfg.db_path)
            db.upsert_signals([s.with_defaults("2026-12-06T00:00:00Z") for s in DETERMINISTIC_PILLAR_SEEDS])
            db.boost_or_upsert_trending_signals(res["signals"])
            picked = db.select_unused_signals(limit=3, prefer_trending=True)
            self.assertEqual(len(picked), 3)
            self.assertTrue(all(s.score >= 270 for s in picked))

    def test_t1_f5_03_pillar_filter_restricts_candidates_to_requested_pillar(self) -> None:
        res = research_market_trends(offline=True, pillar="pillar_b", limit=6)
        self.assertTrue(res["candidates"])
        self.assertTrue(all(c["pillar"] == "pillar_b" for c in res["candidates"]))
        self.assertTrue(all(s.pillar == "pillar_b" for s in res["signals"]))
        with tempfile.TemporaryDirectory() as tmp:
            ws, _ = _create_isolated_workspace(tmp, name="cli_pb", copy_code=True)
            proc = _run_cli_subprocess(
                ws, ["research-trends", "--offline", "--pillar", "pillar_b", "--json"]
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(all(c["pillar"] == "pillar_b" for c in data["candidates"]))

    def test_t1_f5_04_zero_trend_items_filtered_and_counted(self) -> None:
        def _feed_with_zero(url: str, _timeout: float = 8.0) -> bytes:
            if "hn.algolia.com" in url:
                return json.dumps(
                    {
                        "hits": [
                            {
                                "title": "Circuit breaker for Python LLM routers",
                                "url": "https://github.com/acme/cb1",
                                "points": 140,
                                "num_comments": 20,
                                "objectID": "1",
                            },
                            {
                                "title": "SQLite WAL queue worker benchmark",
                                "url": "https://github.com/acme/wal1",
                                "points": 120,
                                "num_comments": 15,
                                "objectID": "2",
                            },
                            {
                                "title": "Constant-time HMAC webhook verification",
                                "url": "https://github.com/acme/hmac1",
                                "points": 110,
                                "num_comments": 12,
                                "objectID": "3",
                            },
                            {
                                "title": "Zero engagement Python thread",
                                "url": "https://news.ycombinator.com/item?id=4",
                                "points": 0,
                                "num_comments": 0,
                                "objectID": "4",
                            },
                            {
                                "title": "Meme Monday stale fluff post",
                                "url": "https://news.ycombinator.com/item?id=5",
                                "points": 250,
                                "num_comments": 30,
                                "objectID": "5",
                            },
                        ]
                    }
                ).encode("utf-8")
            raise urllib.error.URLError("skip")

        res = research_market_trends(offline=False, http_get=_feed_with_zero, sleeper=lambda _s: None)
        self.assertGreaterEqual(res["filtered_zero_trend"], 2)
        titles = [c["title"] for c in res["candidates"]]
        self.assertNotIn("Zero engagement Python thread", titles)
        self.assertNotIn("Meme Monday stale fluff post", titles)

    def test_t1_f5_05_higher_velocity_and_pillar_fit_ranks_first(self) -> None:
        high = score_trend_candidate(
            {
                "title": "SQLite WAL BEGIN IMMEDIATE job queue with dead-letter recovery in Python stdlib",
                "summary": "Transactional SQLite WAL queue leases and backoff.",
                "source": "reddit_json",
                "source_url": "https://www.reddit.com/r/Python/comments/high/wal/",
                "ups": 450,
                "comments": 95,
            }
        )
        low = score_trend_candidate(
            {
                "title": "Small Python asyncio helper",
                "summary": "Minor stdlib utility.",
                "source": "reddit_json",
                "source_url": "https://www.reddit.com/r/Python/comments/low/util/",
                "ups": 5,
                "comments": 1,
            }
        )
        self.assertGreater(high["composite_score"], low["composite_score"])
        res = research_market_trends(offline=True, pillar="pillar_b", limit=6)
        scores = [c["composite_score"] for c in res["candidates"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_t1_f6_01_all_trend_signals_stay_in_strict_3_pillars_no_niche_pivot(self) -> None:
        res_live = research_market_trends(
            offline=False,
            http_get=_mock_http_get_all_feeds(),
            sleeper=lambda _s: None,
        )
        res_off = research_market_trends(offline=True)
        for sig in [*res_live["signals"], *res_off["signals"]]:
            self.assertIn(sig.pillar, {"pillar_a", "pillar_b", "pillar_c"})
            self.assertIn(sig.blueprint_key, VALID_BLUEPRINT_KEYS)
            self.assertLessEqual(len(sig.tags), 4)
            self.assertNotIn("marketing", sig.tags)
            self.assertNotIn("economics", sig.tags)

    def test_t1_f6_02_trend_signals_bridge_into_valid_composer_blueprints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="bridge")
            res = research_market_trends(offline=True, limit=9)
            # Verify 3 representative signals across pillar_a, pillar_b, pillar_c via real python3 -I
            picked: dict[str, TopicSignal] = {}
            for sig in res["signals"]:
                picked.setdefault(sig.pillar, sig)
            self.assertEqual(set(picked.keys()), {"pillar_a", "pillar_b", "pillar_c"})
            for sig in picked.values():
                draft = compose_article(sig, cfg, series_day=25)
                verified, rep = verify_article(draft, config=cfg)
                self.assertTrue(rep.passed, f"{sig.blueprint_key} failed: {rep.lint_errors}")
                self.assertGreaterEqual(rep.word_count, 750)
                self.assertGreaterEqual(rep.storefront_link_count, 1)
                self.assertLessEqual(rep.storefront_link_count, 2)
                self.assertEqual(verified.status, "code_verified")

    def test_t1_f6_03_live_mocked_hn_devto_trends_compose_and_pass_python_I_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="hn_sandbox")
            db = PipelineDatabase(cfg.db_path)
            res = research_market_trends(
                offline=False,
                limit=6,
                http_get=_mock_http_get_all_feeds(),
                sleeper=lambda _s: None,
            )
            db.boost_or_upsert_trending_signals(res["signals"])
            top = db.select_unused_signals(limit=1, prefer_trending=True)
            self.assertEqual(len(top), 1)
            draft = compose_article(top[0], cfg, series_day=25)
            verified, rep = verify_article(draft, config=cfg)
            self.assertTrue(rep.passed, rep.lint_errors)
            self.assertGreaterEqual(rep.code_blocks_tested, 1)
            self.assertTrue(all(c.returncode == 0 for c in rep.checks))
            self.assertNotIn("(Pending isolated python3 -I verification...)", verified.markdown_body)

    def test_t1_f6_04_composer_accepts_all_33_valid_reliability_blueprints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="all_bps")
            # VALID_BLUEPRINT_KEYS covers all 9 core + 21/24 curriculum blueprints
            self.assertGreaterEqual(len(VALID_BLUEPRINT_KEYS), 30)
            for idx, bp_key in enumerate(sorted(VALID_BLUEPRINT_KEYS), start=1):
                pillar = "pillar_a" if bp_key.startswith("pillar_a") else ("pillar_b" if bp_key.startswith("pillar_b") else "pillar_c")
                sig = TopicSignal(
                    pillar=pillar,
                    title=f"Stdlib Reliability Test Pattern {idx} ({bp_key})",
                    source="unit_test",
                    source_url="https://docs.python.org/3/",
                    score=280,
                    tags=["python", "reliability"],
                    summary="Zero-dependency stdlib production pattern.",
                    blueprint_key=bp_key,
                ).with_defaults("2026-12-06T00:00:00Z")
                art = compose_article(sig, cfg, series_day=idx)
                self.assertIn("```python", art.markdown_body)
                self.assertIn("<!-- EMPIRICAL_OUTPUT_START -->", art.markdown_body)
                self.assertGreaterEqual(count_prose_words(art.markdown_body), 750)

    def test_t1_f6_05_devto_tags_normalized_and_alphanumeric_max_4(self) -> None:
        scored = score_trend_candidate(
            {
                "title": "Sandboxed MCP Tool Execution and DAG Orchestration in Python",
                "summary": "Cycle-free tool routing and C++ / Node.js FFI guardrails.",
                "source": "devto_trending",
                "source_url": "https://dev.to/other/mcp-dag",
                "reactions": 85,
                "comments": 19,
                "tags": ["node.js", "c++", "ai-agents", "fintech", "python-3.11", "extra-tag"],
            }
        )
        self.assertLessEqual(len(scored["tags"]), 4)
        self.assertNotIn("fintech", scored["tags"])
        sanitized = sanitize_devto_tags(scored["tags"])
        self.assertLessEqual(len(sanitized), 4)
        for tag in sanitized:
            self.assertRegex(tag, r"^[a-z0-9]{1,30}$")


# =============================================================================
# TIER 1 — GROUP D: 3x-Daily Pipeline & Day 25..30 -> Day 31+ (F7, F8: 10 Tests)
# =============================================================================
class TestE2ETier1GroupDPipelineAndDay31(unittest.TestCase):
    def test_t1_f7_01_day_25_to_30_preserve_unique_jpg_plates_and_30_denom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="d25_30", copy_art_plates=True)
            seen_ids: set[str] = set()
            for day in range(25, 31):
                plate = resolve_cover_plate(day, site_dir=cfg.site_dir)
                self.assertEqual(plate["plate_id"], f"day{day:02d}")
                self.assertEqual(plate["rel_file"], f"art_plates/day{day:02d}.jpg")
                self.assertFalse(plate["is_svg"])
                self.assertEqual(series_day_denominator(day), 30)
                self.assertNotIn(plate["plate_id"], seen_ids)
                seen_ids.add(plate["plate_id"])

    def test_t1_f7_02_day_31_plus_generates_unique_deterministic_svg_plates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="d31_35")
            seen_svg: set[str] = set()
            for day in range(31, 36):
                p1 = resolve_cover_plate(day, site_dir=cfg.site_dir)
                p2 = resolve_cover_plate(day, site_dir=cfg.site_dir)
                self.assertEqual(p1, p2)
                self.assertTrue(p1["is_svg"])
                self.assertEqual(p1["rel_file"], f"art_plates/day{day:02d}.svg")
                svg_file = cfg.site_dir / p1["rel_file"]
                self.assertTrue(svg_file.is_file())
                svg_txt = svg_file.read_text(encoding="utf-8")
                ET.fromstring(svg_txt)
                self.assertIn('width="1200"', svg_txt)
                self.assertIn('height="675"', svg_txt)
                self.assertNotIn(svg_txt, seen_svg)
                seen_svg.add(svg_txt)

    def test_t1_f7_03_pin_renderer_uses_dynamic_series_day_denominator_day31_plus(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="pin_d31")
            art10 = ArticleRecord(
                slug="day-10-sample",
                signal_fingerprint="fp10",
                pillar="pillar_a",
                scheduled_slot="Mon",
                title="Circuit Breakers",
                subtitle="Sub",
                tags=["python"],
                canonical_url="https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/day-10-sample/",
                markdown_body="Body",
                series_day=10,
            )
            art31 = ArticleRecord(
                slug="day-31-sample",
                signal_fingerprint="fp31",
                pillar="pillar_b",
                scheduled_slot="Wed",
                title="SQLite WAL Leases",
                subtitle="Sub",
                tags=["python"],
                canonical_url="https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/day-31-sample/",
                markdown_body="Body",
                series_day=31,
            )
            svg10 = render_pin_svg(art10, cfg)
            self.assertIn("DAY 10/30 SERIES", svg10)
            svg31 = render_pin_svg(art31, cfg)
            self.assertIn("DAY 31/60 SERIES", svg31)
            self.assertNotIn("DAY 31/30", svg31)
            png31 = render_pin_png_bytes(art31, cfg)
            self.assertTrue(png31.startswith(PNG_SIGNATURE))
            self.assertIn(b"IHDR", png31)
            self.assertIn(b"IEND", png31)

    def test_t1_f7_04_whop_patreon_nasio_exports_use_dynamic_denominator_past_day30(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="clients_d32")
            art32 = ArticleRecord(
                slug="day-32-sample",
                signal_fingerprint="fp32",
                pillar="pillar_c",
                scheduled_slot="Fri",
                title="HMAC Replay Guard",
                subtitle="Constant time verification.",
                tags=["python", "security"],
                canonical_url=f"{cfg.canonical_base_url}/posts/day-32-sample/",
                markdown_body="HMAC guard\n1. https://whop.com/checkout/free-kit\n2. https://whop.com/checkout/pro-kit\n",
                word_count=810,
                status="code_verified",
                verification={"code_blocks_tested": 2, "total_duration_ms": 20.0},
                series_day=32,
            )
            whop_paths = export_whop_daily_pack(art32, cfg, series_articles=[art32])
            whop_md = Path(whop_paths["whop_daily_pack"]).read_text(encoding="utf-8")
            self.assertIn("Day 32/60", whop_md)
            self.assertNotIn("/30", whop_md)

            pt_paths = export_patreon_bundle(art32, cfg, series_articles=[art32])
            pt_md = Path(pt_paths["patreon_public_md"]).read_text(encoding="utf-8")
            self.assertIn("[Day 32/60]", pt_md)
            self.assertNotIn("/30", pt_md)

            ns_paths = export_nasio_daily_pack(art32, cfg, series_articles=[art32])
            ns_md = Path(ns_paths["nasio_daily_pack"]).read_text(encoding="utf-8")
            self.assertIn("Day 32/60", ns_md)
            self.assertNotIn("/30", ns_md)

    def test_t1_f7_05_patreon_weekly_batch_continues_cleanly_past_day30(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="pt_batch_34")
            batch = generate_patreon_weekly_batch(
                cfg,
                start_date="2026-12-15",
                days=7,
                offline=True,
                clamp_30d=False,
            )
            self.assertEqual([it["series_day"] for it in batch["items"]], [28, 29, 30, 31, 32, 33, 34])
            day34 = batch["items"][-1]
            self.assertEqual(day34["series_denominator"], 60)
            self.assertIn("[Day 34/60]", day34["public_title"])

    def test_t1_f8_01_run_daily_advance_series_produces_3_slots_per_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="slots_3")
            days_seen: list[int] = []
            slugs_seen: list[str] = []
            for _ in range(3):
                res = cmd_run_daily(
                    cfg,
                    date_str="2026-12-06",
                    offline=True,
                    advance_series=True,
                    max_new_articles=1,
                    slot_cooldown_minutes=0,
                )
                self.assertTrue(res["composed_fresh"])
                self.assertEqual(res["article"]["status"], "code_verified")
                days_seen.append(res["series_day"])
                slugs_seen.append(res["article"]["slug"])
            self.assertEqual(days_seen, [1, 2, 3])
            self.assertEqual(len(set(slugs_seen)), 3)

    def test_t1_f8_02_run_daily_cli_subprocess_creates_seo_geo_and_packets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="cli_daily", copy_code=True, copy_art_plates=True)
            proc = _run_cli_subprocess(
                ws,
                ["run-daily", "--advance-series", "--force-devto", "--offline", "--json"],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["composed_fresh"])
            slug = payload["article"]["slug"]
            self.assertTrue((cfg.site_dir / "robots.txt").is_file())
            self.assertTrue((cfg.site_dir / "llms.txt").is_file())
            self.assertTrue((cfg.site_dir / "sitemap.xml").is_file())
            self.assertTrue((cfg.exports_dir / slug / "listing_packets.json").is_file())
            self.assertTrue((cfg.exports_dir / slug / "listing_packets.md").is_file())

    def test_t1_f8_03_cli_list_articles_ascending_series_day_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="cli_list", copy_code=True)
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=5)
            proc = _run_cli_subprocess(ws, ["list-articles", "--json"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["count"], 5)
            self.assertEqual([a["series_day"] for a in data["articles"]], [1, 2, 3, 4, 5])
            for row in data["articles"]:
                for key in (
                    "slug",
                    "series_day",
                    "series_denominator",
                    "pillar",
                    "pillar_label",
                    "word_count",
                    "canonical_url",
                    "devto_live",
                    "whop_live",
                ):
                    self.assertIn(key, row)

    def test_t1_f8_04_cli_list_articles_filters_by_pillar_and_day_range(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="cli_filter", copy_code=True)
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=9)
            proc = _run_cli_subprocess(
                ws,
                ["list-articles", "--pillar", "pillar_a", "--day-min", "2", "--day-max", "7", "--json"],
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertGreaterEqual(data["count"], 1)
            for row in data["articles"]:
                self.assertEqual(row["pillar"], "pillar_a")
                self.assertGreaterEqual(row["series_day"], 2)
                self.assertLessEqual(row["series_day"], 7)

    def test_t1_f8_05_run_daily_respects_slot_cooldown_dedup_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="cooldown")
            r1 = cmd_run_daily(
                cfg,
                date_str="2026-12-06",
                offline=True,
                advance_series=True,
                max_new_articles=1,
                slot_cooldown_minutes=90,
            )
            self.assertTrue(r1["composed_fresh"])
            self.assertFalse(r1["slot_dedup_reused"])
            r2 = cmd_run_daily(
                cfg,
                date_str="2026-12-06",
                offline=True,
                advance_series=True,
                max_new_articles=1,
                slot_cooldown_minutes=90,
            )
            self.assertTrue(r2["slot_dedup_reused"])
            self.assertFalse(r2["composed_fresh"])
            self.assertEqual(r2["article"]["slug"], r1["article"]["slug"])


# =============================================================================
# TIER 1 — GROUP E: Subagent Distribution Packets & Skills (F9: 5 Tests)
# =============================================================================
class TestE2ETier1GroupEDistributionAndSkills(unittest.TestCase):
    def _sample_art(self, cfg: AppConfig, day: int = 25) -> ArticleRecord:
        slug = f"day-{day:02d}-dist-sample"
        return ArticleRecord(
            slug=slug,
            signal_fingerprint=f"fp_{day}",
            pillar="pillar_a",
            scheduled_slot="Mon 18:30 Asia/Colombo",
            title="Circuit Breakers and Retry Budgets in Python",
            subtitle="Zero-dependency stdlib LLM router guardrails.",
            tags=["python", "ai", "agents", "reliability"],
            canonical_url=f"{cfg.canonical_base_url}/posts/{slug}/",
            markdown_body="Problem statement.\n\n```python\nassert True\n```\n",
            word_count=820,
            status="code_verified",
            verification={"code_blocks_tested": 2, "total_duration_ms": 18.0},
            series_day=day,
        )

    def test_t1_f9_01_distribution_packets_include_all_configured_channels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="dist_ch")
            art = self._sample_art(cfg)
            packets = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            expected = {"canonical_web_hub", "whop_forum", "devto", "substack", "patreon", "medium", "x"}
            self.assertEqual(set(packets["channels"].keys()), expected)
            for name, ch in packets["channels"].items():
                self.assertEqual(ch["canonical_url"], art.canonical_url, name)
                self.assertTrue(ch["copy"].strip(), name)
                self.assertLessEqual(ch["storefront_links"], MAX_STOREFRONT_LINKS_PER_ARTICLE)

    def test_t1_f9_02_distribution_packets_include_all_5_discovery_signals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="dist_disc")
            art = self._sample_art(cfg)
            packets = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            disc = packets["discovery_signals"]
            self.assertEqual(set(disc.keys()), {"sitemap", "rss", "indexnow", "llms", "llms_full"})
            base = cfg.canonical_base_url
            self.assertEqual(disc["sitemap"]["url"], f"{base}/sitemap.xml")
            self.assertIn(f"{base}/feed.xml", disc["rss"]["feeds"])
            self.assertEqual(disc["llms"]["url"], f"{base}/llms.txt")
            self.assertEqual(disc["llms_full"]["url"], f"{base}/llms-full.txt")
            self.assertEqual(disc["indexnow"]["endpoint"], "https://api.indexnow.org/indexnow")

    def test_t1_f9_03_distribution_packets_include_5_tech_pubs_and_hn_reddit_radar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="dist_pubs")
            art = self._sample_art(cfg)
            packets = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            pubs = packets["publications_and_radar"]["publications"]
            self.assertEqual(
                [p["publication"] for p in pubs],
                ["The Repo", "Stackademic", "Towards AI", "Level Up Coding", "Python in Plain English"],
            )
            radars = packets["publications_and_radar"]["radar_threads"]
            self.assertEqual(
                [r["community"] for r in radars],
                ["Hacker News", "r/Python", "r/LocalLLaMA", "r/MachineLearning", "r/backend", "r/programming"],
            )
            for r in radars:
                self.assertEqual(r["storefront_links"], 0)

    def test_t1_f9_04_export_article_bundle_writes_listing_packets_json_and_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="exp_bundle")
            art = self._sample_art(cfg, day=26)
            paths = export_article_bundle(art, cfg, series_articles=[art])
            json_p = Path(paths["listing_packets_json"])
            md_p = Path(paths["listing_packets_md"])
            self.assertTrue(json_p.is_file())
            self.assertTrue(md_p.is_file())
            parsed = json.loads(json_p.read_text(encoding="utf-8"))
            self.assertLessEqual(parsed["max_storefront_links_observed"], 2)
            md_txt = md_p.read_text(encoding="utf-8")
            self.assertIn("Configured Channels", md_txt)
            self.assertIn("Tech Publications", md_txt)

    def test_t1_f9_05_workspace_subagent_skills_exist_with_valid_frontmatter_and_guardrails(self) -> None:
        skills_dir = PROJECT_ROOT / ".agents" / "skills"
        for skill_name in ("seo-geo-trend-publishing", "subagent-listing-distribution"):
            skill_md = skills_dir / skill_name / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"Missing {skill_md}")
            text = skill_md.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"))
            fm = text.split("---", 2)[1]
            self.assertIn(f"name: {skill_name}", fm)
            self.assertIn("description:", fm)
            self.assertIn("pillar_a", text)
            self.assertIn("<= 2", text)
            self.assertIn("Playwright", text)  # prohibition stated cleanly
            self.assertNotIn("launch_playwright", text.lower())


# =============================================================================
# TIER 1 — GROUP F: 5-Page Dashboard, Sidecars, $1/day Budget & Deliverables
# =============================================================================
class TestE2ETier1GroupFDashboardSidecarsBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.ws, cls.cfg = _create_isolated_workspace(cls._tmp.name, name="group_f")
        cls.db = PipelineDatabase(cls.cfg.db_path)
        cls.articles = _seed_articles_fast(cls.db, cls.cfg, count=4)
        cls.products = _load_products_fast(cls.ws)
        build_static_site(cls.articles, cls.products, cls.cfg)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_t1_f10_01_all_5_static_dashboard_pages_render_under_110kb_with_seo_trend_panels(self) -> None:
        files = (
            "dashboard.html",
            "dashboard-platforms.html",
            "dashboard-actions.html",
            "dashboard-revenue.html",
            "dashboard-curriculum.html",
        )
        for fname in files:
            fpath = self.cfg.site_dir / fname
            self.assertTrue(fpath.is_file(), fname)
            self.assertLess(fpath.stat().st_size, 110_000, fname)
            raw = fpath.read_text(encoding="utf-8")
            self.assertNotIn("`", _no_scripts_html(raw), fname)
        overview_html = (self.cfg.site_dir / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("SEO &amp; GEO Health", overview_html)
        self.assertIn("Dev/AI Trend &amp; Listing Readiness", overview_html)

    def test_t1_f10_02_curriculum_ledger_json_emitted_compact_and_complete(self) -> None:
        ledger_path = self.cfg.site_dir / "curriculum_ledger.json"
        self.assertTrue(ledger_path.is_file())
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(data["count"], len(self.articles))
        self.assertEqual(len(data["articles"]), len(self.articles))
        required_keys = (
            "slug",
            "day_badge",
            "series_day",
            "series_denominator",
            "title",
            "pillar",
            "pillar_label",
            "verify_ms",
            "views",
            "word_count",
            "canonical_url",
            "devto_live",
            "whop_live",
            "patreon_live",
            "medium_live",
            "substack_live",
        )
        for row in data["articles"]:
            self.assertNotIn("html_body", row)
            for k in required_keys:
                self.assertIn(k, row)

    def test_t1_f10_03_articles_json_contains_all_hydration_and_channel_fields(self) -> None:
        cat = json.loads((self.cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cat["articles"]), len(self.articles))
        for item in cat["articles"]:
            for key in (
                "series_denominator",
                "devto_live",
                "whop_live",
                "patreon_live",
                "medium_live",
                "substack_live",
                "medium_url",
                "medium_publication",
                "substack_url",
                "whop_site_url",
            ):
                self.assertIn(key, item)

    def test_t1_f10_04_dashboard_js_supports_curriculum_ledger_hydration_and_ssr_fallback(self) -> None:
        js_txt = (self.cfg.site_dir / "dashboard.js").read_text(encoding="utf-8")
        self.assertIn("curriculum_ledger.json", js_txt)
        self.assertIn("catch", js_txt)
        curr_html = (self.cfg.site_dir / "dashboard-curriculum.html").read_text(encoding="utf-8")
        self.assertIn('data-ledger-card="1"', curr_html)

    def test_t1_f10_05_localhost_http_serves_5_pages_and_curriculum_ledger_json(self) -> None:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(self.cfg))
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            for route in ("/", "/platforms", "/actions", "/revenue", "/curriculum"):
                code, body, _ = _http_req(f"http://127.0.0.1:{port}{route}")
                self.assertEqual(code, 200)
                self.assertIn("Faultless AI", body.decode("utf-8"))
            code_l, body_l, _ = _http_req(f"http://127.0.0.1:{port}/site/curriculum_ledger.json")
            self.assertEqual(code_l, 200)
            self.assertEqual(json.loads(body_l.decode("utf-8"))["count"], len(self.articles))
            code_i, body_i, _ = _http_req(f"http://127.0.0.1:{port}/api/insights")
            self.assertEqual(code_i, 200)
            self.assertEqual(json.loads(body_i.decode("utf-8"))["kpis"]["verified_articles"], len(self.articles))
        finally:
            srv.shutdown()
            srv.server_close()

    @unittest.skipUnless(
        (SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json").is_file(),
        "Host Antigravity sidecar directory is not present on CI runners",
    )
    def test_t1_f11_01_kofi_content_autopilot_sidecar_valid_cron_and_grants(self) -> None:
        sc_path = SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json"
        self.assertTrue(sc_path.is_file(), sc_path)
        sc = json.loads(sc_path.read_text(encoding="utf-8"))
        self.assertEqual(sc["args"][0], "CRON_TZ=Asia/Colombo 30 8 * * *")
        self.assertEqual(sc["restart_policy"], "always")
        grants = sc["agent_permissions"]["access_grants"]
        self.assertTrue(all("*" not in g for g in grants))
        self.assertIn("read_url(export.arxiv.org)", grants)
        self.assertIn("execute_url(api.indexnow.org)", grants)
        prompt = sc["args"][-1]
        self.assertIn("research-trends", prompt)
        self.assertIn("audit-seo-geo", prompt)

    @unittest.skipUnless(
        (SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json").is_file(),
        "Host Antigravity sidecar directory is not present on CI runners",
    )
    def test_t1_f11_02_daily_1usd_target_sidecar_valid_cron_and_grants(self) -> None:
        sc_path = SIDECAR_ROOT / "faultless-daily-1usd-target" / "sidecar.json"
        self.assertTrue(sc_path.is_file(), sc_path)
        sc = json.loads(sc_path.read_text(encoding="utf-8"))
        self.assertEqual(sc["args"][0], "CRON_TZ=Asia/Colombo 30 15 * * *")
        grants = sc["agent_permissions"]["access_grants"]
        self.assertTrue(all("*" not in g for g in grants))
        prompt = sc["args"][-1]
        self.assertIn("check-daily-target", prompt)
        self.assertIn("radar", prompt)
        self.assertIn("build-site", prompt)
        self.assertIn("audit-seo-geo", prompt)

    def test_t1_f11_03_user_config_json_valid_and_untouched_by_pipeline(self) -> None:
        target_cfg = USER_CONFIG_PATH if USER_CONFIG_PATH.is_file() else (Path.home() / ".gemini" / "config" / "config.json")
        existed_user_cfg = USER_CONFIG_PATH.is_file()
        raw_before = target_cfg.read_bytes() if target_cfg.is_file() else b""
        if raw_before:
            json.loads(raw_before.decode("utf-8"))
        sha_before = hashlib.sha256(raw_before).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="uc_check")
            cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True)
            cmd_build_site(cfg)
        self.assertEqual(USER_CONFIG_PATH.is_file(), existed_user_cfg)
        raw_after = target_cfg.read_bytes() if target_cfg.is_file() else b""
        self.assertEqual(hashlib.sha256(raw_after).hexdigest(), sha_before)
        for src_py in (PROJECT_ROOT / "autopilot.py", *(PROJECT_ROOT / "engine").glob("*.py")):
            self.assertNotIn("user_config.json", src_py.read_text(encoding="utf-8"))

    def test_t1_f11_04_daily_budget_colombo_330pm_cycle_and_cli_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="budget_cli", copy_code=True)
            db = PipelineDatabase(cfg.db_path)
            now_ist = datetime.now(COLOMBO_TZ).strftime("%Y-%m-%dT%H:%M:%S+05:30")
            db.upsert_store_orders(
                [
                    StoreOrderRecord(
                        storefront="whop",
                        order_id="ord_tip_1",
                        sku="daily-dispatch-supporter-tip",
                        gross_cents=200,
                        fee_cents=41,
                        net_cents=159,
                        created_at=now_ist,
                    ),
                    StoreOrderRecord(
                        storefront="whop",
                        order_id="ord_pack_1",
                        sku="complete-18day-python-reliability-code-pack",
                        gross_cents=600,
                        fee_cents=64,
                        net_cents=536,
                        created_at=now_ist,
                    ),
                ]
            )
            proc = _run_cli_subprocess(
                ws,
                ["check-daily-target", "--json"],
                env_overrides={
                    "DAILY_BUDGET_START_ISO": (datetime.now(COLOMBO_TZ) - timedelta(days=2)).replace(
                        hour=15, minute=30, second=0, microsecond=0
                    ).isoformat()
                },
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["target_usd"], 1.0)
            self.assertEqual(res["cutoff_label"], "3:30 PM Asia/Colombo")
            self.assertTrue((cfg.project_root / "state" / "daily_budget_target.json").is_file())
            self.assertTrue(res["active_cycle"]["met_directly"])

    def test_t1_f11_05_four_zip_products_built_and_budget_multipliers_aligned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="prods_zip", copy_code=True)
            proc = _run_cli_subprocess(ws, ["build-products", "--json"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            prods = res["products"]
            self.assertEqual(len(prods), 4)
            self.assertEqual(sorted(p["price_usd"] for p in prods), [0, 6, 14, 15])
            for p in prods:
                zp = Path(p["zip_path"])
                self.assertTrue(zp.is_file())
                self.assertEqual(hashlib.sha256(zp.read_bytes()).hexdigest(), p["sha256"])
            budget = compute_daily_budget_status([], cfg)
            mult_prices = [m["gross_usd"] for m in budget["sku_multipliers"]]
            self.assertEqual(mult_prices, [2.0, 5.0, 6.0, 14.0, 15.0])

    def test_t1_f12_01_implementation_plan_md_exists_with_followup_3_pillar_scope(self) -> None:
        plan_path = PROJECT_ROOT / "implementation_plan.md"
        self.assertTrue(plan_path.is_file())
        txt = plan_path.read_text(encoding="utf-8")
        self.assertGreater(len(txt), 1000)
        for token in ("R1", "R2", "R3", "R4", "R5", "pillar_a", "pillar_b", "pillar_c", "Day 31+"):
            self.assertIn(token, txt)

    def test_t1_f12_02_learning_proposal_md_exists_with_skill_and_rule_proposals(self) -> None:
        lp_path = PROJECT_ROOT / "learning_proposal.md"
        self.assertTrue(lp_path.is_file())
        txt = lp_path.read_text(encoding="utf-8")
        self.assertIn(".agents/skills/", txt)
        self.assertIn(".agents/rules/", txt)
        self.assertIn("seo-geo-trend-publishing", txt)
        self.assertIn("subagent-listing-distribution", txt)

    def test_t1_f12_03_ast_zero_third_party_imports_across_all_python_files(self) -> None:
        allowed = set(sys.stdlib_module_names) | {"engine", "products", "autopilot", "tests", "__future__"}
        py_files = [
            PROJECT_ROOT / "autopilot.py",
            *(PROJECT_ROOT / "engine").glob("*.py"),
            *(PROJECT_ROOT / "products").glob("*.py"),
            *(PROJECT_ROOT / "tests").glob("*.py"),
        ]
        for py_file in py_files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, allowed, f"Third-party import {top} in {py_file}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, allowed, f"Third-party import {top} in {py_file}")
        pyproject = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("dependencies = []", pyproject)

    def test_t1_f12_04_zero_external_chrome_playwright_osascript_in_repo(self) -> None:
        forbidden_patterns = (
            re.compile(r"\bplaywright\b", re.IGNORECASE),
            re.compile(r"osascript.*chrome", re.IGNORECASE),
            re.compile(r"\bgoogle\s+chrome\b", re.IGNORECASE),
            re.compile(r"\bselenium\b", re.IGNORECASE),
            re.compile(r"undetected_chromedriver", re.IGNORECASE),
            re.compile(r"bypass.?captcha", re.IGNORECASE),
        )
        scan_files = [
            PROJECT_ROOT / "autopilot.py",
            *(PROJECT_ROOT / "engine").glob("*.py"),
            *(PROJECT_ROOT / "products").glob("*.py"),
        ]
        github_dir = PROJECT_ROOT / ".github"
        if github_dir.is_dir():
            scan_files.extend(p for p in github_dir.rglob("*") if p.is_file())
        for path in scan_files:
            txt = path.read_text(encoding="utf-8")
            for pat in forbidden_patterns:
                self.assertIsNone(pat.search(txt), f"Forbidden pattern {pat.pattern} in {path}")

        self_file = Path(__file__).resolve()
        forbidden_pkgs = {"playwright", "selenium", "undetected_chromedriver"}
        for test_py in (PROJECT_ROOT / "tests").glob("*.py"):
            src = test_py.read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0].lower(), forbidden_pkgs, f"{test_py}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0].lower(), forbidden_pkgs, f"{test_py}")
            if test_py.resolve() == self_file:
                skip_ranges: list[tuple[int, int]] = []
                excluded_funcs = {
                    "test_t1_f9_05_workspace_subagent_skills_exist_with_valid_frontmatter_and_guardrails",
                    "test_t1_f12_04_zero_external_chrome_playwright_osascript_in_repo",
                }
                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef) and node.name in excluded_funcs and node.end_lineno:
                        skip_ranges.append((node.lineno, node.end_lineno))
                kept_lines = [
                    line
                    for idx, line in enumerate(src.splitlines(), start=1)
                    if not any(lo <= idx <= hi for lo, hi in skip_ranges)
                ]
                scan_txt = "\n".join(kept_lines)
            else:
                scan_txt = src
            for pat in forbidden_patterns:
                self.assertIsNone(pat.search(scan_txt), f"Forbidden pattern {pat.pattern} in {test_py}")

    def test_t1_f12_05_omnichannel_brand_rule_consistent_with_day31_scaling(self) -> None:
        rule_path = PROJECT_ROOT / ".agents" / "rules" / "omnichannel-brand-and-ordering.md"
        self.assertTrue(rule_path.is_file())
        txt = rule_path.read_text(encoding="utf-8")
        self.assertIn("Day 01 -> Day N", txt)
        self.assertIn("[Day NN/{denom}]", txt)
        self.assertIn("day31.jpg", txt)
        self.assertIn("day43.svg", txt)
        self.assertIn("pillar_a", txt)


# =============================================================================
# TIER 2 — Boundary & Corner Cases (36 Tests: 3 per Feature F1-F12)
# =============================================================================
class TestE2ETier2Boundaries(unittest.TestCase):
    def _build_minimal_site(self, tmp: str, count: int = 2) -> tuple[Path, AppConfig, list[ArticleRecord]]:
        ws, cfg = _create_isolated_workspace(tmp, name="b_site", copy_code=True, copy_art_plates=True)
        db = PipelineDatabase(cfg.db_path)
        arts = _seed_articles_fast(db, cfg, count=count)
        build_static_site(arts, _load_products_fast(ws), cfg)
        return ws, cfg, arts

    # F1 Boundaries (3)
    def test_t2_f1_01_audit_fails_when_ai_crawler_missing_from_robots_txt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg, arts = self._build_minimal_site(tmp)
            rob = cfg.site_dir / "robots.txt"
            rob.write_text(rob.read_text(encoding="utf-8").replace("PerplexityBot", "OtherBot"), encoding="utf-8")
            audit = audit_site_seo_geo(cfg.site_dir, articles=arts, base_url=cfg.canonical_base_url)
            self.assertFalse(audit["passed"])
            self.assertTrue(any("PerplexityBot" in e for e in audit["errors"]))

    def test_t2_f1_02_audit_fails_when_llms_txt_or_sitemap_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg, arts = self._build_minimal_site(tmp)
            llms = cfg.site_dir / "llms.txt"
            orig_llms = llms.read_text(encoding="utf-8")
            llms.unlink()
            self.assertFalse(audit_site_seo_geo(cfg.site_dir, articles=arts, base_url=cfg.canonical_base_url)["passed"])
            proc = _run_cli_subprocess(ws, ["audit-seo-geo", "--json"])
            self.assertEqual(proc.returncode, 1)
            llms.write_text(orig_llms, encoding="utf-8")
            (cfg.site_dir / "sitemap.xml").unlink()
            self.assertFalse(audit_site_seo_geo(cfg.site_dir, articles=arts, base_url=cfg.canonical_base_url)["passed"])
            self.assertEqual(_run_cli_subprocess(ws, ["audit-seo-geo", "--json"]).returncode, 1)

    def test_t2_f1_03_indexnow_live_http_500_or_network_error_is_non_fatal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            base = DEFAULT_TEST_ENV["CANONICAL_BASE_URL"]
            res_500 = submit_indexnow(
                [f"{base}/"],
                base,
                offline=False,
                site_dir=site_dir,
                http_post=lambda *_a: (500, "Server Error"),
            )
            self.assertFalse(res_500["ok"])
            self.assertEqual(res_500["status"], "http_error")
            self.assertEqual(res_500["submitted"], 0)

            def _raise_url(*_a: Any) -> Any:
                raise urllib.error.URLError("down")

            res_err = submit_indexnow(
                [f"{base}/"],
                base,
                offline=False,
                site_dir=site_dir,
                http_post=_raise_url,
            )
            self.assertFalse(res_err["ok"])
            self.assertEqual(res_err["status"], "error")
            self.assertEqual(res_err["submitted"], 0)

    # F2 Boundaries (3)
    def test_t2_f2_01_post_audit_rejects_nested_article_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg, arts = self._build_minimal_site(tmp)
            p = cfg.site_dir / "posts" / arts[0].slug / "index.html"
            txt = p.read_text(encoding="utf-8")
            mutated = txt.replace("</article>", "<article>nested</article></article>", 1)
            self.assertNotEqual(mutated, txt)
            p.write_text(mutated, encoding="utf-8")
            audit = audit_site_seo_geo(cfg.site_dir, articles=arts, base_url=cfg.canonical_base_url)
            self.assertFalse(audit["passed"])
            self.assertTrue(any("<article" in e for e in audit["errors"]))

    def test_t2_f2_02_post_audit_rejects_table_element_in_post_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg, arts = self._build_minimal_site(tmp)
            p = cfg.site_dir / "posts" / arts[0].slug / "index.html"
            txt = p.read_text(encoding="utf-8")
            mutated = txt.replace("</article>", "<table><tr><td>x</td></tr></table></article>", 1)
            self.assertNotEqual(mutated, txt)
            p.write_text(mutated, encoding="utf-8")
            audit = audit_site_seo_geo(cfg.site_dir, articles=arts, base_url=cfg.canonical_base_url)
            self.assertFalse(audit["passed"])
            self.assertTrue(any("<table>" in e for e in audit["errors"]))

    def test_t2_f2_03_post_audit_rejects_missing_json_ld_or_faq_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg, arts = self._build_minimal_site(tmp)
            p = cfg.site_dir / "posts" / arts[0].slug / "index.html"
            txt = p.read_text(encoding="utf-8")
            # Remove FAQPage JSON-LD block
            stripped = re.sub(
                r'<script\s+type="application/ld\+json">[^<]*"FAQPage"[^<]*</script>',
                "",
                txt,
                count=1,
                flags=re.DOTALL,
            )
            self.assertNotEqual(stripped, txt)
            p.write_text(stripped, encoding="utf-8")
            audit = audit_site_seo_geo(cfg.site_dir, articles=arts, base_url=cfg.canonical_base_url)
            self.assertFalse(audit["passed"])
            self.assertTrue(any("FAQPage" in e and arts[0].slug in e for e in audit["errors"]))

    # F3 Boundaries (3)
    def test_t2_f3_01_cli_audit_seo_geo_exits_nonzero_on_corrupt_sitemap_xml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg, _ = self._build_minimal_site(tmp)
            (cfg.site_dir / "sitemap.xml").write_text("<urlset><broken", encoding="utf-8")
            proc = _run_cli_subprocess(ws, ["audit-seo-geo", "--json"])
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            self.assertFalse(data["passed"])
            self.assertTrue(any("invalid XML" in e for e in data["errors"]))

    def test_t2_f3_02_cli_audit_seo_geo_fails_on_empty_site_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_site = Path(tmp) / "empty_site"
            empty_site.mkdir()
            audit = audit_site_seo_geo(empty_site, base_url=DEFAULT_TEST_ENV["CANONICAL_BASE_URL"])
            self.assertFalse(audit["passed"])
            self.assertTrue(any("robots.txt" in e for e in audit["errors"]))
            self.assertTrue(any("llms.txt" in e for e in audit["errors"]))
            self.assertTrue(any("sitemap.xml" in e for e in audit["errors"]))

    def test_t2_f3_03_audit_detects_missing_og_or_twitter_meta_on_single_post(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg, arts = self._build_minimal_site(tmp, count=2)
            p = cfg.site_dir / "posts" / arts[1].slug / "index.html"
            txt = p.read_text(encoding="utf-8")
            p.write_text(txt.replace('name="twitter:card"', 'name="twitter:disabled"'), encoding="utf-8")
            audit = audit_site_seo_geo(cfg.site_dir, articles=arts, base_url=cfg.canonical_base_url)
            self.assertFalse(audit["passed"])
            self.assertTrue(any(arts[1].slug in e and "twitter:card" in e for e in audit["errors"]))

    # F4 Boundaries (3)
    def test_t2_f4_01_full_network_outage_falls_back_to_offline_without_hanging(self) -> None:
        def _fail_all(url: str, _timeout: float = 8.0) -> bytes:
            raise urllib.error.URLError(f"offline: {url}")

        res = research_market_trends(offline=False, http_get=_fail_all, sleeper=lambda _s: None)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "offline")
        self.assertGreaterEqual(len(res["signals"]), 3)

    def test_t2_f4_02_partial_network_outage_returns_hybrid_mode(self) -> None:
        mock_get = _mock_http_get_all_feeds(fail_sources={"arxiv", "reddit", "github", "pypi", "python_blog"})
        res = research_market_trends(offline=False, limit=12, http_get=mock_get, sleeper=lambda _s: None)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "hybrid")
        self.assertTrue(any(s.source in {"hn_algolia", "devto_trending"} for s in res["signals"]))

    def test_t2_f4_03_malformed_json_and_xml_feeds_ignored_safely(self) -> None:
        mock_get = _mock_http_get_all_feeds(
            malformed_sources={"hn", "reddit", "arxiv", "github", "pypi", "devto", "python_blog"}
        )
        res = research_market_trends(offline=False, http_get=mock_get, sleeper=lambda _s: None)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "offline")
        self.assertGreaterEqual(len(res["signals"]), 3)

    # F5 Boundaries (3)
    def test_t2_f5_01_zero_engagement_and_stale_candidates_filtered_out(self) -> None:
        zero_eng = score_trend_candidate(
            {
                "title": "Circuit breaker for Python LLM API",
                "summary": "Handling 429 retries.",
                "points": 0,
                "comments": 0,
            }
        )
        self.assertTrue(zero_eng["is_zero_trend"])
        self.assertEqual(zero_eng["composite_score"], 0.0)
        fluff = score_trend_candidate(
            {
                "title": "Meme Monday SQLite jokes",
                "summary": "Funny meme",
                "points": 500,
                "comments": 80,
            }
        )
        self.assertTrue(fluff["is_zero_trend"])
        self.assertEqual(fluff["composite_score"], 0.0)

    def test_t2_f5_02_limit_zero_and_invalid_pillar_rejected(self) -> None:
        with self.assertRaises(ValueError):
            research_market_trends(offline=True, pillar="business_finance")
        empty_res = research_market_trends(offline=True, limit=0)
        self.assertEqual(empty_res["candidates"], [])
        self.assertEqual(empty_res["signals"], [])
        one_res = research_market_trends(offline=True, limit=1)
        self.assertLessEqual(len(one_res["signals"]), 1)

    def test_t2_f5_03_score_boundary_clamping_stays_within_270_400(self) -> None:
        viral = score_trend_candidate(
            {
                "title": "SQLite WAL BEGIN IMMEDIATE job queue circuit breaker HMAC ledger",
                "summary": "Production Python stdlib reliability patterns.",
                "points": 999_999,
                "comments": 50_000,
            }
        )
        minimal = score_trend_candidate(
            {
                "title": "SQLite WAL BEGIN IMMEDIATE job queue in Python",
                "summary": "Minimal valid signal.",
                "points": 1,
                "comments": 0,
            }
        )
        self.assertGreaterEqual(viral["scaled_score"], 270)
        self.assertLessEqual(viral["scaled_score"], 400)
        self.assertGreaterEqual(minimal["scaled_score"], 270)
        self.assertLessEqual(minimal["scaled_score"], 400)

    # F6 Boundaries (3)
    def test_t2_f6_01_unknown_blueprint_key_raises_value_error_no_silent_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="bad_bp")
            for p in ("pillar_a", "pillar_b", "pillar_c"):
                sig = TopicSignal(
                    pillar=p,
                    title="Rogue unknown blueprint signal",
                    source="test",
                    source_url="https://docs.python.org/3/",
                    score=300,
                    tags=["python"],
                    summary="Invalid blueprint test.",
                    blueprint_key="unknown_fake_blueprint",
                ).with_defaults("2026-12-06T00:00:00Z")
                with self.assertRaises(ValueError):
                    compose_article(sig, cfg, series_day=1)

    def test_t2_f6_02_verifier_rejects_over_2_storefront_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="over_links")
            prose = " ".join(["reliability"] * 780)
            art = ArticleRecord(
                slug="over-3-links",
                signal_fingerprint="fp_over",
                pillar="pillar_a",
                scheduled_slot="Mon",
                title="Three Storefront Links",
                subtitle="Should fail lint.",
                tags=["python"],
                canonical_url=f"{cfg.canonical_base_url}/posts/over-3-links/",
                markdown_body=(
                    f"{prose}\n\n"
                    "```python\nassert 1 + 1 == 2\n```\n\n"
                    "<!-- EMPIRICAL_OUTPUT_START -->\n```text\nok\n```\n<!-- EMPIRICAL_OUTPUT_END -->\n\n"
                    "[Link 1](https://whop.com/a) [Link 2](https://whop.com/b) [Link 3](https://gumroad.com/l/c)\n"
                ),
            )
            verified, rep = verify_article(art, config=cfg)
            self.assertFalse(rep.passed)
            self.assertEqual(rep.storefront_link_count, 3)
            self.assertEqual(verified.status, "verification_failed")
            self.assertTrue(any("anti-spam cap" in e for e in rep.lint_errors))

    def test_t2_f6_03_verifier_rejects_failing_python_I_code_or_banned_slop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="fail_py")
            prose = " ".join(["reliability"] * 780)
            bad_py = ArticleRecord(
                slug="bad-python",
                signal_fingerprint="fp_badpy",
                pillar="pillar_b",
                scheduled_slot="Wed",
                title="Failing Python Block",
                subtitle="Should fail sandbox.",
                tags=["python"],
                canonical_url=f"{cfg.canonical_base_url}/posts/bad-python/",
                markdown_body=(
                    f"{prose}\n\n"
                    "```python\nraise RuntimeError('boom')\n```\n\n"
                    "[Kit](https://whop.com/checkout/free-kit)\n"
                ),
            )
            v1, r1 = verify_article(bad_py, config=cfg)
            self.assertFalse(r1.passed)
            self.assertEqual(v1.status, "verification_failed")

            slop_art = ArticleRecord(
                slug="slop-art",
                signal_fingerprint="fp_slop",
                pillar="pillar_b",
                scheduled_slot="Wed",
                title="Banned Slop",
                subtitle="Should fail slop check.",
                tags=["python"],
                canonical_url=f"{cfg.canonical_base_url}/posts/slop-art/",
                markdown_body=(
                    f"{prose} We will delve into this topic.\n\n"
                    "```python\nprint('ok')\n```\n\n"
                    "[Kit](https://whop.com/checkout/free-kit)\n"
                ),
            )
            v2, r2 = verify_article(slop_art, config=cfg)
            self.assertFalse(r2.passed)
            self.assertEqual(v2.status, "verification_failed")

    # F7 Boundaries (3)
    def test_t2_f7_01_day_30_to_31_cover_plate_boundary_zero_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="d30_31", copy_art_plates=True)
            plates = {d: resolve_cover_plate(d, site_dir=cfg.site_dir) for d in (1, 30, 31, 60, 61)}
            self.assertEqual(plates[1]["rel_file"], "art_plates/day01.jpg")
            self.assertEqual(plates[30]["rel_file"], "art_plates/day30.jpg")
            self.assertEqual(plates[31]["rel_file"], "art_plates/day31.jpg")
            self.assertEqual(plates[60]["rel_file"], "art_plates/day60.svg")
            self.assertEqual(plates[61]["rel_file"], "art_plates/day61.svg")
            self.assertEqual(len({p["plate_id"] for p in plates.values()}), 5)

    def test_t2_f7_02_compute_series_day_clamp_true_vs_false_boundary(self) -> None:
        self.assertEqual(compute_series_day_for_date("2026-12-17", "2026-11-18"), 30)
        self.assertEqual(compute_series_day_for_date("2026-12-25", "2026-11-18", clamp_30d=True), 30)
        self.assertEqual(compute_series_day_for_date("2026-12-25", "2026-11-18", clamp_30d=False), 38)

    def test_t2_f7_03_series_day_denominator_boundaries_0_1_30_31_60_61(self) -> None:
        self.assertEqual(series_day_denominator(0), 30)
        self.assertEqual(series_day_denominator(1), 30)
        self.assertEqual(series_day_denominator(30), 30)
        self.assertEqual(series_day_denominator(31), 60)
        self.assertEqual(series_day_denominator(60), 60)
        self.assertEqual(series_day_denominator(61), 90)

    # F8 Boundaries (3)
    def test_t2_f8_01_run_daily_clamps_max_new_articles_to_1_to_3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg1 = _create_isolated_workspace(tmp, name="clamp_hi")
            res_hi = cmd_run_daily(
                cfg1,
                date_str="2026-12-06",
                offline=True,
                advance_series=True,
                max_new_articles=9,
                slot_cooldown_minutes=0,
            )
            self.assertEqual(len(res_hi["articles_batch"]), 3)

            _, cfg2 = _create_isolated_workspace(tmp, name="clamp_lo")
            res_lo = cmd_run_daily(
                cfg2,
                date_str="2026-12-06",
                offline=True,
                advance_series=True,
                max_new_articles=0,
                slot_cooldown_minutes=0,
            )
            self.assertEqual(len(res_lo["articles_batch"]), 1)

    def test_t2_f8_02_list_articles_empty_db_and_out_of_range_day_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="empty_list", copy_code=True)
            p1 = _run_cli_subprocess(ws, ["list-articles", "--json"])
            self.assertEqual(p1.returncode, 0, p1.stderr)
            self.assertEqual(json.loads(p1.stdout), {"count": 0, "articles": []})

            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=2)
            p2 = _run_cli_subprocess(ws, ["list-articles", "--day-min", "99", "--json"])
            self.assertEqual(p2.returncode, 0, p2.stderr)
            self.assertEqual(json.loads(p2.stdout), {"count": 0, "articles": []})

    def test_t2_f8_03_run_daily_exhausted_signals_graceful_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="exhausted")
            db = PipelineDatabase(cfg.db_path)
            # Pre-seed and mark all deterministic seeds used, with harvest_signals returning []
            seeds = [s.with_defaults("2026-12-06T00:00:00Z") for s in DETERMINISTIC_PILLAR_SEEDS]
            db.upsert_signals(seeds)
            for s in seeds:
                db.mark_signal_used(s.fingerprint)
            with mock.patch("autopilot.harvest_signals", return_value=[]):
                res = cmd_run_daily(
                    cfg,
                    date_str="2026-12-06",
                    offline=True,
                    advance_series=True,
                    slot_cooldown_minutes=0,
                )
            self.assertFalse(res["composed_fresh"])
            self.assertIsNone(res["article"])
            self.assertEqual(res["articles_batch"], [])

    # F9 Boundaries (3)
    def test_t2_f9_01_distribution_packets_reject_more_than_2_storefront_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="rej_3sf")
            hosts = collect_storefront_hosts(cfg, cfg.canonical_base_url)
            with self.assertRaises(ValueError):
                assert_packet_link_cap(
                    "bad_packet",
                    ["https://whop.com/a https://whop.com/b https://gumroad.com/l/c"],
                    [],
                    hosts,
                )
            # Also verify build_article_distribution_packets rejects when canonical_url adds a 3rd storefront URL
            art_bad = ArticleRecord(
                slug="bad-sf-article",
                signal_fingerprint="fp_bad_sf",
                pillar="pillar_a",
                scheduled_slot="Mon",
                title="Test",
                subtitle="Sub",
                tags=["python"],
                canonical_url="https://whop.com/faultless-ai/extra-storefront-url",
                markdown_body="Body",
                word_count=800,
                status="code_verified",
                verification={"code_blocks_tested": 2, "total_duration_ms": 10.0},
                series_day=25,
            )
            with self.assertRaises(ValueError):
                build_article_distribution_packets(art_bad, cfg, cfg.canonical_base_url)

    def test_t2_f9_02_distribution_packets_handle_missing_optional_channel_urls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(
                tmp,
                name="empty_channels",
                env_overrides={
                    "WHOP_STORE_URL": "",
                    "WHOP_FREE_CHECKOUT_URL": "",
                    "WHOP_IMPULSE_CHECKOUT_URL": "",
                    "WHOP_PAID_CHECKOUT_URL": "",
                    "WHOP_CHALLENGE_CHECKOUT_URL": "",
                    "PATREON_URL": "",
                    "LEMONSQUEEZY_STORE_URL": "",
                    "GUMROAD_STORE_URL": "",
                    "SUBSTACK_PUBLICATION_URL": "",
                    "DEVTO_API_KEY": "",
                },
            )
            art = ArticleRecord(
                slug="day-25-min",
                signal_fingerprint="fp_min",
                pillar="pillar_b",
                scheduled_slot="Wed",
                title="Minimal Config Test",
                subtitle="No optional storefront env vars.",
                tags=["python"],
                canonical_url=f"{cfg.canonical_base_url}/posts/day-25-min/",
                markdown_body="Body",
                word_count=800,
                status="code_verified",
                verification={"code_blocks_tested": 2, "total_duration_ms": 12.0},
                series_day=25,
            )
            packets = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            self.assertEqual(len(packets["channels"]), 7)
            self.assertLessEqual(packets["max_storefront_links_observed"], 2)

    def test_t2_f9_03_distribution_packets_sanitize_raw_backticks_and_long_titles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="san_pkt")
            long_raw = (
                "Circuit breaker and `SQLite WAL` `BEGIN IMMEDIATE` queue resilience " * 3
                + "https://example.com/spam"
            )
            scored = score_trend_candidate(
                {
                    "title": long_raw,
                    "summary": "Resilient `python` stdlib queue and `hmac` guard.",
                    "source": "hn_algolia",
                    "source_url": "https://github.com/acme/wal-guard",
                    "points": 160,
                    "comments": 30,
                }
            )
            self.assertLessEqual(len(scored["hook_title"]), 96)
            self.assertNotIn("`", scored["hook_title"])
            sig = TopicSignal(
                pillar=scored["pillar"],
                title=scored["hook_title"],
                source=scored["source"],
                source_url=scored["source_url"],
                score=scored["scaled_score"],
                tags=scored["tags"],
                summary=scored["summary"],
                blueprint_key=scored["blueprint_key"],
            ).with_defaults("2026-12-06T00:00:00Z")
            art = compose_article(sig, cfg, series_day=25)
            art.status = "code_verified"
            art.word_count = count_prose_words(art.markdown_body)
            art.verification = {"code_blocks_tested": 2, "total_duration_ms": 15.0}
            seo_payload = build_article_seo_geo_payload(art, [art], cfg.canonical_base_url)
            packets = build_article_distribution_packets(art, cfg, cfg.canonical_base_url, seo_geo_payload=seo_payload)
            written = write_distribution_packets(cfg.exports_dir / art.slug, packets)
            self.assertTrue(written["json_path"].is_file())
            for r in packets["publications_and_radar"]["radar_threads"]:
                self.assertNotIn("`", r["headline"])
                self.assertLessEqual(len(r["headline"]), 220)
                self.assertEqual(r["storefront_links"], 0)

    # F10 Boundaries (3)
    def test_t2_f10_01_60_plus_article_curriculum_dashboard_stays_under_110kb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="scale_62")
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=62)
            write_static_dashboard(cfg, db=db)
            for fname in (
                "dashboard.html",
                "dashboard-platforms.html",
                "dashboard-actions.html",
                "dashboard-revenue.html",
                "dashboard-curriculum.html",
            ):
                p = cfg.site_dir / fname
                self.assertLess(p.stat().st_size, 110_000, f"{fname} exceeded 110 KB at 62 articles")
            curr_html = (cfg.site_dir / "dashboard-curriculum.html").read_text(encoding="utf-8")
            self.assertLessEqual(curr_html.count('data-ledger-card="1"'), 16)
            ledger = json.loads((cfg.site_dir / "curriculum_ledger.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["count"], 62)
            self.assertEqual(len(ledger["articles"]), 62)

    def test_t2_f10_02_backtick_outside_script_stripped_on_all_5_dashboards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="bt_dash")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=1)
            arts[0].title = "Handling `OperationalError` with `BEGIN IMMEDIATE`"
            arts[0].medium_publication = "`The Repo`"
            db.save_article(arts[0])
            write_static_dashboard(cfg, db=db)
            for fname in (
                "dashboard.html",
                "dashboard-platforms.html",
                "dashboard-actions.html",
                "dashboard-revenue.html",
                "dashboard-curriculum.html",
            ):
                raw = (cfg.site_dir / fname).read_text(encoding="utf-8")
                self.assertNotIn("`", _no_scripts_html(raw), fname)

    def test_t2_f10_03_dashboard_http_rejects_missing_csrf_and_boolean_metric(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="http_csrf")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=1)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                c1, _, _ = _http_req(f"http://127.0.0.1:{port}/api/actions/sync", method="POST", body={})
                self.assertEqual(c1, 403)
                c2, b2, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/actions/log-metric",
                    method="POST",
                    body={"slug": arts[0].slug, "channel": "medium", "views": True},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(c2, 400)
                self.assertFalse(json.loads(b2.decode("utf-8"))["ok"])
            finally:
                srv.shutdown()
                srv.server_close()

    # F11 Boundaries (3)
    @unittest.skipUnless(
        (SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json").is_file(),
        "Host Antigravity sidecar directory is not present on CI runners",
    )
    def test_t2_f11_01_sidecar_access_grants_contain_zero_wildcard_asterisks(self) -> None:
        for sc_name in ("kofi-content-autopilot", "faultless-daily-1usd-target"):
            sc = json.loads((SIDECAR_ROOT / sc_name / "sidecar.json").read_text(encoding="utf-8"))
            for grant in sc["agent_permissions"]["access_grants"]:
                self.assertNotIn("*", grant, f"Wildcard found in {sc_name}: {grant}")

    def test_t2_f11_02_daily_budget_exact_152959_vs_153000_colombo_rollover_and_refund(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="ist_rollover")
            refunded = StoreOrderRecord(
                storefront="whop",
                order_id="ref_1",
                gross_cents=1400,
                fee_cents=110,
                net_cents=1290,
                refunded=True,
                created_at="2026-12-06T16:00:00+05:30",
            )
            t_before = datetime(2026, 12, 7, 15, 29, 59, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st_before = compute_daily_budget_status([refunded], cfg, now_utc=t_before)
            self.assertEqual(st_before["active_cycle"]["cycle_num"], 1)
            self.assertEqual(st_before["active_cycle"]["net_cents"], 0)

            t_exact = datetime(2026, 12, 7, 15, 30, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st_exact = compute_daily_budget_status([refunded], cfg, now_utc=t_exact)
            self.assertEqual(st_exact["active_cycle"]["cycle_num"], 2)
            self.assertEqual(st_exact["runway"]["cumulative_net_cents"], 0)

    def test_t2_f11_03_daily_budget_shortfall_and_runway_coverage_transitions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="runway_tr")
            pack = StoreOrderRecord(
                storefront="whop",
                order_id="pack_6",
                gross_cents=600,
                fee_cents=64,
                net_cents=536,
                created_at="2026-12-06T17:00:00+05:30",
            )
            t_c5 = datetime(2026, 12, 10, 16, 0, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st5 = compute_daily_budget_status([pack], cfg, now_utc=t_c5)
            self.assertEqual(st5["active_cycle"]["verdict"], "COVERED BY RUNWAY")

            t_c6 = datetime(2026, 12, 11, 16, 0, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st6 = compute_daily_budget_status([pack], cfg, now_utc=t_c6)
            self.assertEqual(st6["active_cycle"]["verdict"], "IN PROGRESS")

            t_c7 = datetime(2026, 12, 12, 16, 0, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st7 = compute_daily_budget_status([pack], cfg, now_utc=t_c7)
            c6_row = next(c for c in st7["cycles"] if c["cycle_num"] == 6)
            self.assertEqual(c6_row["verdict"], "SHORTFALL")

    # F12 Boundaries (3)
    def test_t2_f12_01_no_bare_exception_swallowing_on_unknown_blueprint_or_cli_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="cli_err", copy_code=True)
            bad_cmd = _run_cli_subprocess(ws, ["unknown-cmd"])
            self.assertNotEqual(bad_cmd.returncode, 0)
            bad_audit = _run_cli_subprocess(ws, ["audit-seo-geo"])
            self.assertEqual(bad_audit.returncode, 1)

    def test_t2_f12_02_no_table_tags_in_substack_feed_or_post_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="no_tbl", copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=3)
            build_static_site(arts, _load_products_fast(ws), cfg)
            sub_xml = (cfg.site_dir / "substack_feed.xml").read_text(encoding="utf-8")
            self.assertNotIn("<table", sub_xml.lower())
            for art in arts:
                p_html = (cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
                self.assertNotIn("<table", p_html.lower())

    def test_t2_f12_03_skill_files_contain_no_stale_business_finance_course_pivot(self) -> None:
        files = [
            PROJECT_ROOT / "implementation_plan.md",
            PROJECT_ROOT / "learning_proposal.md",
            PROJECT_ROOT / ".agents" / "skills" / "seo-geo-trend-publishing" / "SKILL.md",
            PROJECT_ROOT / ".agents" / "skills" / "subagent-listing-distribution" / "SKILL.md",
        ]
        for f in files:
            txt = f.read_text(encoding="utf-8")
            self.assertIn("pillar_a", txt)
            self.assertIn("pillar_b", txt)
            self.assertIn("pillar_c", txt)
            self.assertNotIn("AI Marketing Course", txt)
            self.assertNotIn("AI Economics Course", txt)


# =============================================================================
# TIER 3 — Cross-Feature Combinations (38 Tests)
# =============================================================================
class TestE2ETier3CrossFeature(unittest.TestCase):
    def test_t3_01_trend_research_to_harvester_to_db_priority_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_01")
            db = PipelineDatabase(cfg.db_path)
            signals = harvest_signals(
                offline=False,
                http_get=_mock_http_get_all_feeds(),
                sleeper=lambda _s: None,
            )
            db.boost_or_upsert_trending_signals(signals)
            picked = db.select_unused_signals(limit=3, prefer_trending=True)
            self.assertEqual(len(picked), 3)
            self.assertTrue(all(s.source != "deterministic_seed" and s.score >= 270 for s in picked))

    def test_t3_02_trend_signal_to_composer_to_python_I_verifier(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_02")
            res = research_market_trends(offline=True, limit=6)
            by_p = {}
            for s in res["signals"]:
                by_p.setdefault(s.pillar, s)
            for p_key in ("pillar_a", "pillar_b", "pillar_c"):
                draft = compose_article(by_p[p_key], cfg, series_day=25)
                verified, rep = verify_article(draft, config=cfg)
                self.assertTrue(rep.passed, rep.lint_errors)
                self.assertLessEqual(rep.storefront_link_count, 2)
                self.assertGreaterEqual(rep.storefront_link_count, 1)

    def test_t3_03_verified_trend_article_to_site_builder_seo_geo_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_03")
            res = research_market_trends(offline=True, limit=3)
            draft = compose_article(res["signals"][0], cfg, series_day=25)
            verified, rep = verify_article(draft, config=cfg)
            self.assertTrue(rep.passed)
            build_static_site([verified], _load_products_fast(ws), cfg)
            post_html = (cfg.site_dir / "posts" / verified.slug / "index.html").read_text(encoding="utf-8")
            self.assertEqual({b.get("@type") for b in _extract_json_ld_blocks(post_html)}, set(REQUIRED_JSONLD_TYPES))
            self.assertIn("geo-citation-summary", post_html)
            self.assertIn("geo-faq", post_html)
            self.assertIn("geo-cluster-links", post_html)

    def test_t3_04_site_builder_to_robots_llms_sitemap_and_indexnow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_04")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=2)
            with mock.patch.dict(os.environ, {"INDEXNOW_KEY": "t3_indexnow_key_99"}, clear=False):
                res = build_static_site(arts, _load_products_fast(ws), cfg)
            self.assertTrue((cfg.site_dir / "robots.txt").is_file())
            self.assertTrue((cfg.site_dir / "llms.txt").is_file())
            self.assertTrue((cfg.site_dir / "llms-full.txt").is_file())
            self.assertTrue((cfg.site_dir / "sitemap.xml").is_file())
            self.assertTrue(Path(res["indexnow_key_file"]).is_file())

    def test_t3_05_site_builder_to_audit_seo_geo_cli_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_05", copy_code=True, copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=2)
            p_build = _run_cli_subprocess(ws, ["build-site", "--json"])
            self.assertEqual(p_build.returncode, 0, p_build.stderr)
            p_audit = _run_cli_subprocess(ws, ["audit-seo-geo", "--json"])
            self.assertEqual(p_audit.returncode, 0, p_audit.stderr)
            self.assertTrue(json.loads(p_audit.stdout)["passed"])

    def test_t3_06_day31_plus_art_catalog_to_pin_renderer_png_svg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_06", copy_art_plates=True)
            art31 = ArticleRecord(
                slug="day-31-pin",
                signal_fingerprint="fp31",
                pillar="pillar_a",
                scheduled_slot="Mon",
                title="Day 31 Agent Guardrails",
                subtitle="Sub",
                tags=["python"],
                canonical_url=f"{cfg.canonical_base_url}/posts/day-31-pin/",
                markdown_body="Body",
                series_day=31,
            )
            meta = get_article_art_metadata(art31, cfg)
            self.assertTrue(meta["cover_url"].endswith("/art_plates/day31.jpg"))
            svg = render_pin_svg(art31, cfg)
            self.assertIn("DAY 31/60 SERIES", svg)
            png = render_pin_png_bytes(art31, cfg)
            self.assertTrue(png.startswith(PNG_SIGNATURE))
            self.assertIn(b"IHDR", png)
            self.assertIn(b"PLTE", png)
            self.assertIn(b"IDAT", png)
            self.assertIn(b"IEND", png)

    def test_t3_07_day31_plus_to_whop_patreon_nasio_clients(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_07")
            for day in (31, 32):
                art = ArticleRecord(
                    slug=f"day-{day}-clients",
                    signal_fingerprint=f"fp{day}",
                    pillar="pillar_b",
                    scheduled_slot="Wed",
                    title=f"SQLite Pattern {day}",
                    subtitle="Sub",
                    tags=["python"],
                    canonical_url=f"{cfg.canonical_base_url}/posts/day-{day}-clients/",
                    markdown_body="1. https://whop.com/checkout/free-kit\n2. https://whop.com/checkout/pro-kit\n",
                    word_count=800,
                    status="code_verified",
                    verification={"code_blocks_tested": 2, "total_duration_ms": 15.0},
                    series_day=day,
                )
                w_p = export_whop_daily_pack(art, cfg, series_articles=[art])
                p_p = export_patreon_bundle(art, cfg, series_articles=[art])
                n_p = export_nasio_daily_pack(art, cfg, series_articles=[art])
                self.assertIn(f"Day {day}/60", Path(w_p["whop_daily_pack"]).read_text(encoding="utf-8"))
                self.assertIn(f"[Day {day}/60]", Path(p_p["patreon_public_md"]).read_text(encoding="utf-8"))
                self.assertIn(f"Day {day}/60", Path(n_p["nasio_daily_pack"]).read_text(encoding="utf-8"))

    def test_t3_08_day31_plus_to_site_builder_og_image_and_articles_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_08")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=1, start_day=31)
            build_static_site(arts, _load_products_fast(ws), cfg)
            post_html = (cfg.site_dir / "posts" / arts[0].slug / "index.html").read_text(encoding="utf-8")
            self.assertIn("art_plates/day31.svg", post_html)
            cat = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            self.assertEqual(cat["articles"][0]["series_denominator"], 60)
            self.assertTrue(cat["articles"][0]["cover_url"].endswith("/art_plates/day31.svg"))
            self.assertTrue(cat["articles"][0]["thumb_url"].endswith("/art_plates/day31.svg"))

    def test_t3_09_run_daily_to_exporter_to_distribution_packets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_09")
            res = cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True)
            lp_json = Path(res["articles_batch"][0]["listing_packets_json"])
            lp_md = Path(res["articles_batch"][0]["listing_packets_md"])
            self.assertTrue(lp_json.is_file())
            self.assertTrue(lp_md.is_file())
            data = json.loads(lp_json.read_text(encoding="utf-8"))
            self.assertLessEqual(data["max_storefront_links_observed"], 2)

    def test_t3_10_distribution_packets_consistency_with_seo_geo_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_10")
            res = cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True)
            pkts = json.loads(Path(res["articles_batch"][0]["listing_packets_json"]).read_text(encoding="utf-8"))
            disc = pkts["discovery_signals"]
            base = cfg.canonical_base_url
            self.assertEqual(disc["sitemap"]["url"], f"{base}/sitemap.xml")
            self.assertTrue((cfg.site_dir / "sitemap.xml").is_file())
            self.assertEqual(disc["llms"]["url"], f"{base}/llms.txt")
            self.assertTrue((cfg.site_dir / "llms.txt").is_file())
            self.assertEqual(disc["llms_full"]["url"], f"{base}/llms-full.txt")
            self.assertTrue((cfg.site_dir / "llms-full.txt").is_file())
            for rss_u in disc["rss"]["feeds"]:
                fname = rss_u.rsplit("/", 1)[-1]
                self.assertTrue((cfg.site_dir / fname).is_file())

    def test_t3_11_run_daily_to_list_articles_cli_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_11", copy_code=True)
            with mock.patch.object(autopilot.AppConfig, "load", return_value=cfg):
                for _ in range(3):
                    cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True, slot_cooldown_minutes=0)
            proc = _run_cli_subprocess(ws, ["list-articles", "--pillar", "pillar_b", "--json"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = json.loads(proc.stdout)["articles"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["pillar"], "pillar_b")

    def test_t3_12_run_daily_to_5_page_dashboard_and_curriculum_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_12")
            cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True)
            ledger = json.loads((cfg.site_dir / "curriculum_ledger.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["count"], 1)
            self.assertIn("SEO &amp; GEO Health", (cfg.site_dir / "dashboard.html").read_text(encoding="utf-8"))
            self.assertLess((cfg.site_dir / "dashboard-curriculum.html").stat().st_size, 110_000)

    def test_t3_13_dashboard_http_actions_sync_refreshes_seo_and_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_13")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=1)
            build_static_site(arts, _load_products_fast(cfg.project_root), cfg)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                c_ord, _, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/actions/log-order",
                    method="POST",
                    body={"storefront": "whop", "order_id": "wh_ord_6", "gross_usd": "6.00", "utm_source": "devto"},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(c_ord, 200)
                c_met, _, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/actions/log-metric",
                    method="POST",
                    body={"slug": arts[0].slug, "channel": "medium", "views": 120, "clicks": 15},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(c_met, 200)
                _, ins_b, _ = _http_req(f"http://127.0.0.1:{port}/api/insights")
                ins = json.loads(ins_b.decode("utf-8"))
                self.assertEqual(ins["kpis"]["total_views"], 120)
                self.assertEqual(ins["kpis"]["paid_orders"], 1)
                ledger = json.loads((cfg.site_dir / "curriculum_ledger.json").read_text(encoding="utf-8"))
                self.assertEqual(ledger["articles"][0]["views"], 120)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t3_14_daily_budget_target_to_dashboard_revenue_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_14", copy_code=True)
            now_ist = datetime.now(COLOMBO_TZ)
            anchor = (now_ist - timedelta(days=2)).replace(hour=15, minute=30, second=0, microsecond=0).isoformat()
            env_ov = {"DAILY_BUDGET_START_ISO": anchor}
            self.assertEqual(
                _run_cli_subprocess(
                    ws,
                    ["log-order", "--storefront", "whop", "--order-id", "tip_t3_14", "--gross-usd", "2.00", "--json"],
                    env_overrides=env_ov,
                ).returncode,
                0,
            )
            p_chk = _run_cli_subprocess(ws, ["check-daily-target", "--json"], env_overrides=env_ov)
            self.assertEqual(p_chk.returncode, 0)
            chk = json.loads(p_chk.stdout)
            self.assertEqual(chk["active_cycle"]["verdict"], "MET DIRECTLY")
            rev_p = cfg.site_dir / "dashboard-revenue.html"
            self.assertLess(rev_p.stat().st_size, 110_000)
            rev_html = rev_p.read_text(encoding="utf-8")
            self.assertIn("MET DIRECTLY", rev_html)
            self.assertIn("$1.59", rev_html)

    def test_t3_15_full_pipeline_chain_cli_to_audit_to_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, _ = _create_isolated_workspace(tmp, name="t3_15", copy_code=True, copy_art_plates=True)
            for cmd in (
                ["research-trends", "--offline", "--json"],
                ["run-daily", "--advance-series", "--offline", "--json"],
                ["build-site", "--json"],
                ["audit-seo-geo", "--json"],
                ["list-articles", "--json"],
                ["check-daily-target", "--json"],
            ):
                proc = _run_cli_subprocess(ws, cmd)
                self.assertEqual(proc.returncode, 0, f"{cmd} failed: {proc.stderr}")

    def test_t3_16_medium_substack_whop_live_flags_flow_db_to_articles_json_and_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_16")
            db = PipelineDatabase(cfg.db_path)
            art = _seed_articles_fast(db, cfg, count=1)[0]
            art.devto_article_id = 12345
            art.devto_url = "https://dev.to/tharushanuwansara/p1"
            art.whop_post_id = "post_wh_1"
            art.patreon_post_id = "pt_1"
            art.medium_url = "https://medium.com/@nuwansarat/p1"
            art.medium_publication = "The Repo"
            art.substack_url = "https://faultlessai.substack.com/p/p1"
            db.save_article(art)
            build_static_site([art], _load_products_fast(ws), cfg)
            cat_art = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))["articles"][0]
            led_art = json.loads((cfg.site_dir / "curriculum_ledger.json").read_text(encoding="utf-8"))["articles"][0]
            for obj in (cat_art, led_art):
                self.assertTrue(obj["devto_live"])
                self.assertTrue(obj["whop_live"])
                self.assertTrue(obj["patreon_live"])
                self.assertTrue(obj["medium_live"])
                self.assertTrue(obj["substack_live"])
                self.assertEqual(obj["medium_publication"], "The Repo")

    def test_t3_17_30d_experiment_report_verdicts_coexist_with_day31_plus(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_17")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=4, start_day=30)
            db.upsert_channel_metrics(slug=arts[-1].slug, channel="devto", views=250, clicks=20)
            db.upsert_store_orders(
                [
                    StoreOrderRecord(
                        storefront="whop",
                        order_id="o_d33",
                        gross_cents=600,
                        fee_cents=64,
                        net_cents=536,
                        utm_source="devto",
                        attributed_slug=arts[-1].slug,
                        created_at="2026-12-20T10:00:00Z",
                    )
                ]
            )
            rep = cmd_report_30d(cfg, as_of="2026-12-20")
            self.assertEqual(rep["window"]["verified_articles_built"], 4)
            self.assertTrue(rep["channels"]["devto"]["verdict"].startswith("WORKING"))

    def test_t3_18_whop_webhook_http_ingests_order_and_updates_daily_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret = "whsec_test_secret_2026"
            _, cfg = _create_isolated_workspace(
                tmp,
                name="t3_18",
                env_overrides={"WHOP_WEBHOOK_SECRET": secret},
            )
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=1)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                raw = json.dumps(
                    {
                        "type": "payment.succeeded",
                        "data": {
                            "id": "pay_pro_14",
                            "company_id": cfg.whop_company_id,
                            "final_amount": 14.00,
                            "currency": "usd",
                            "status": "paid",
                            "created_at": now_iso,
                        },
                    }
                ).encode("utf-8")
                sig_hex = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
                code, resp_b, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/webhooks/whop",
                    method="POST",
                    body=raw,
                    headers={"Content-Type": "application/json", "X-Whop-Signature": sig_hex},
                )
                self.assertEqual(code, 200, resp_b.decode("utf-8"))
                _, dt_b, _ = _http_req(f"http://127.0.0.1:{port}/api/daily-target")
                dt_json = json.loads(dt_b.decode("utf-8"))
                self.assertGreater(dt_json["runway"]["cumulative_net_cents"], 1200)
                self.assertGreater(dt_json["runway"]["days_funded"], 12.0)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t3_19_growth_radar_and_distribution_packets_share_dev_communities(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_19", copy_code=True)
            p_rad = _run_cli_subprocess(ws, ["radar", "--offline", "--json"])
            self.assertEqual(p_rad.returncode, 0, p_rad.stderr)
            rad = json.loads(p_rad.stdout)
            self.assertGreaterEqual(rad["threads_discovered"], 1)
            rad_md = Path(rad["radar_md"]).read_text(encoding="utf-8")
            self.assertTrue(any(comm in rad_md for comm in ("Hacker News", "Reddit", "DEV.to")))
            art = _seed_articles_fast(PipelineDatabase(cfg.db_path), cfg, count=1)[0]
            pkts = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            radar_comms = {r["community"] for r in pkts["publications_and_radar"]["radar_threads"]}
            self.assertIn("Hacker News", radar_comms)
            self.assertIn("r/Python", radar_comms)

    @unittest.skipUnless(
        (SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json").is_file(),
        "Host Antigravity sidecar directory is not present on CI runners",
    )
    def test_t3_20_sidecar_commands_match_actual_autopilot_cli_subcommands(self) -> None:
        parser = build_arg_parser()
        sub_action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        valid_cmds = set(sub_action.choices.keys())
        cmd_re = re.compile(r"autopilot\.py\s+([a-z0-9-]+)")
        for sc_name in ("kofi-content-autopilot", "faultless-daily-1usd-target"):
            sc = json.loads((SIDECAR_ROOT / sc_name / "sidecar.json").read_text(encoding="utf-8"))
            found = cmd_re.findall(sc["args"][-1])
            self.assertTrue(found, sc_name)
            for cmd in found:
                self.assertIn(cmd, valid_cmds, f"Unknown subcommand {cmd} in {sc_name}")

    def test_t3_21_all_33_blueprints_compatible_with_seo_geo_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_21")
            for idx, bp_key in enumerate(sorted(VALID_BLUEPRINT_KEYS), start=1):
                pillar = "pillar_a" if bp_key.startswith("pillar_a") else ("pillar_b" if bp_key.startswith("pillar_b") else "pillar_c")
                sig = TopicSignal(
                    pillar=pillar,
                    title=f"Blueprint {idx} ({bp_key})",
                    source="test",
                    source_url="https://docs.python.org/3/",
                    score=280,
                    tags=["python"],
                    summary="Stdlib production reliability teardown.",
                    blueprint_key=bp_key,
                ).with_defaults("2026-12-06T00:00:00Z")
                art = compose_article(sig, cfg, series_day=idx)
                payload = build_article_seo_geo_payload(art, [art], cfg.canonical_base_url)
                self.assertEqual({b["@type"] for b in payload["json_ld_blocks"]}, set(REQUIRED_JSONLD_TYPES))
                for frag in (payload["citation_summary_html"], payload["faq_html"], payload["cluster_links_html"]):
                    self.assertNotIn("<table", frag.lower())
                    self.assertNotIn("<article", frag.lower())

    def test_t3_22_cluster_links_only_reference_existing_published_slugs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_22")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=6)
            build_static_site(arts, _load_products_fast(ws), cfg)
            valid_slugs = {a.slug for a in arts}
            for art in arts:
                post_html = (cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
                nav = post_html.split('<nav class="geo-cluster-links"', 1)[1].split("</nav>", 1)[0]
                for target_slug in re.findall(r'href="\.\./([^/"]+)/index\.html"', nav):
                    self.assertIn(target_slug, valid_slugs)
                    self.assertTrue((cfg.site_dir / "posts" / target_slug / "index.html").is_file())

    def test_t3_23_llms_full_txt_reflects_updated_article_after_second_run_daily(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_23")
            r1 = cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True, slot_cooldown_minutes=0)
            llms1 = (cfg.site_dir / "llms-full.txt").read_text(encoding="utf-8")
            self.assertIn(r1["article"]["slug"], llms1)
            r2 = cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True, slot_cooldown_minutes=0)
            llms2 = (cfg.site_dir / "llms-full.txt").read_text(encoding="utf-8")
            self.assertIn(r1["article"]["slug"], llms2)
            self.assertIn(r2["article"]["slug"], llms2)
            self.assertLess(llms2.index(r1["article"]["slug"]), llms2.index(r2["article"]["slug"]))

    def test_t3_24_devto_client_422_fallback_compatible_with_trend_bridged_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(
                tmp,
                name="t3_24",
                env_overrides={"DEVTO_API_KEY": "fake_devto_key_for_mock"},
            )
            res = research_market_trends(offline=True, limit=3)
            sig = res["signals"][0]
            art = compose_article(sig, cfg, series_day=31)
            art.status = "code_verified"
            calls: list[dict[str, Any]] = []

            def _mock_sender(req: urllib.request.Request, _timeout: float) -> HttpResult:
                body = json.loads(req.data.decode("utf-8"))
                calls.append(body)
                if len(calls) == 1:
                    return HttpResult(status=422, headers={}, body=b'{"error":"invalid field"}')
                return HttpResult(
                    status=201,
                    headers={},
                    body=json.dumps({"id": 777, "url": "https://dev.to/tharushanuwansara/d31", "published": False}).encode("utf-8"),
                )

            client = DevtoClient(cfg, sender=_mock_sender, sleeper=lambda _s: None)
            out = client.stage_or_publish(art, series_articles=[art])
            self.assertTrue(out["used_422_fallback"])
            self.assertEqual(len(calls), 2)
            self.assertLessEqual(len(calls[1]["article"]["tags"]), 4)
            self.assertTrue(calls[1]["article"]["main_image"].endswith("/art_plates/day31.svg"))

    def test_t3_25_pinterest_rss_enclosure_compatible_with_day31_plus(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_25")
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=30)
            db.upsert_signals(research_market_trends(offline=True, limit=3)["signals"])
            res = cmd_run_daily(cfg, date_str="2026-12-18", offline=True, advance_series=True, slot_cooldown_minutes=0)
            self.assertEqual(res["series_day"], 31)
            pin_xml = (cfg.site_dir / "pinterest_feed.xml").read_text(encoding="utf-8")
            root = ET.fromstring(pin_xml)
            enclosures = list(root.iter("enclosure"))
            self.assertGreaterEqual(len(enclosures), 1)
            self.assertTrue(any(res["article"]["slug"] in (e.attrib.get("url") or "") for e in enclosures))

    def test_t3_26_offline_indexnow_triggered_by_build_site_and_run_daily(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_26")
            with mock.patch("engine.seo_geo._default_http_post", side_effect=AssertionError("No live network!")):
                res = cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True)
            self.assertEqual(res["indexnow"]["status"], "skipped_offline")
            self.assertTrue(Path(res["indexnow"]["key_file"]).is_file())

    def test_t3_27_audit_seo_geo_detects_stale_unretrofitted_post_mixed_with_new_posts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_27")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=2)
            build_static_site(arts, _load_products_fast(ws), cfg)
            stale_dir = cfg.site_dir / "posts" / "legacy-stale-post"
            stale_dir.mkdir(parents=True, exist_ok=True)
            (stale_dir / "index.html").write_text("<html><body><article>Legacy</article></body></html>", encoding="utf-8")
            audit = audit_site_seo_geo(cfg.site_dir, articles=None, base_url=cfg.canonical_base_url)
            self.assertFalse(audit["passed"])
            self.assertTrue(any("legacy-stale-post" in e for e in audit["errors"]))

    def test_t3_28_learning_proposal_references_existing_workspace_skills_and_rules(self) -> None:
        lp = (PROJECT_ROOT / "learning_proposal.md").read_text(encoding="utf-8")
        for rel in (
            ".agents/skills/seo-geo-trend-publishing/SKILL.md",
            ".agents/skills/subagent-listing-distribution/SKILL.md",
            ".agents/skills/zero-capital-monetization/SKILL.md",
            ".agents/rules/omnichannel-brand-and-ordering.md",
        ):
            self.assertIn(rel, lp)
            self.assertTrue((PROJECT_ROOT / rel).is_file(), rel)

    def test_t3_29_implementation_plan_contracts_match_runtime_signatures(self) -> None:
        self.assertIn("site_dir", inspect.signature(submit_indexnow).parameters)
        self.assertIn("http_post", inspect.signature(submit_indexnow).parameters)
        self.assertIn("http_get", inspect.signature(research_market_trends).parameters)
        self.assertIn("sleeper", inspect.signature(research_market_trends).parameters)
        self.assertIn("clamp_30d", inspect.signature(compute_series_day_for_date).parameters)
        self.assertEqual(
            list(inspect.signature(audit_site_seo_geo).parameters.keys()),
            ["site_dir", "articles", "base_url"],
        )
        self.assertEqual(
            list(inspect.signature(resolve_cover_plate).parameters.keys()),
            ["series_day", "site_dir"],
        )
        self.assertEqual(
            list(inspect.signature(build_article_distribution_packets).parameters.keys()),
            ["article", "config", "base_url", "seo_geo_payload"],
        )
        self.assertEqual(series_day_denominator(31), 60)

    def test_t3_30_storefront_products_zip_referenced_in_llms_txt_and_dashboard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_30")
            built = build_all_products(ws)
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=1)
            build_static_site(arts, built["products"], cfg)
            llms = (cfg.site_dir / "llms.txt").read_text(encoding="utf-8")
            rev_html = (cfg.site_dir / "dashboard-revenue.html").read_text(encoding="utf-8")
            for prod in built["products"]:
                self.assertIn(prod["title"], llms)
                self.assertIn(prod["zip_filename"], rev_html)

    def test_t3_31_harvester_to_distribution_packet_preserves_canonical_and_source_attribution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_31")
            res = research_market_trends(
                offline=False,
                limit=3,
                http_get=_mock_http_get_all_feeds(),
                sleeper=lambda _s: None,
            )
            sig = res["signals"][0]
            art = compose_article(sig, cfg, series_day=25)
            art.status = "code_verified"
            art.word_count = count_prose_words(art.markdown_body)
            art.verification = {"code_blocks_tested": 2, "total_duration_ms": 18.0}
            self.assertIn(sig.source_url, art.markdown_body)
            pkts = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            self.assertEqual(pkts["canonical_url"], art.canonical_url)
            for phrase in BANNED_SLOP_PHRASES:
                self.assertNotIn(phrase, json.dumps(pkts).lower())

    def test_t3_32_pillar_rotation_under_3x_daily_advance_series(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_32")
            pillars: list[str] = []
            picked_scores: list[int] = []
            picked_sources: list[str] = []
            mock_get = _mock_http_get_all_feeds(include_zero_trend=True)
            with (
                mock.patch("urllib.request.urlopen", side_effect=_urlopen_mock_router(mock_get)),
                mock.patch("engine.trend_research.time.sleep", return_value=None),
                mock.patch("engine.harvester.research_market_trends", wraps=research_market_trends) as mock_rt,
            ):
                for _ in range(3):
                    res = cmd_run_daily(
                        cfg,
                        date_str="2026-12-06",
                        offline=False,
                        advance_series=True,
                        slot_cooldown_minutes=0,
                    )
                    art = PipelineDatabase(cfg.db_path).get_article(res["article"]["slug"])
                    assert art is not None
                    pillars.append(art.pillar)
                    conn = sqlite3.connect(cfg.db_path)
                    conn.row_factory = sqlite3.Row
                    try:
                        sig_row = conn.execute(
                            "SELECT score, source FROM signals WHERE fingerprint = ?",
                            (art.signal_fingerprint,),
                        ).fetchone()
                    finally:
                        conn.close()
                    assert sig_row is not None
                    picked_scores.append(int(sig_row["score"]))
                    picked_sources.append(str(sig_row["source"]))
            self.assertEqual(mock_rt.call_count, 3)
            self.assertTrue(all(sc >= 270 for sc in picked_scores), f"Expected trend score >= 270: {picked_scores}")
            self.assertTrue(
                all(src != "deterministic_seed" for src in picked_sources),
                f"Expected live-mocked trend sources, got: {picked_sources}",
            )
            self.assertEqual(len(pillars), 3)
            self.assertEqual(set(pillars), {"pillar_a", "pillar_b", "pillar_c"})

    def test_t3_33_archive_31_plus_preserves_day01_to_30_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_33", copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=33)
            build_static_site(arts, _load_products_fast(ws), cfg)
            cat = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            for item in cat["articles"]:
                d = int(item["series_day"])
                if d <= 30:
                    self.assertTrue(item["cover_url"].endswith(f"/art_plates/day{d:02d}.jpg"))
                    self.assertEqual(item["series_denominator"], 30)
                elif (cfg.site_dir / "art_plates" / f"day{d:02d}.jpg").is_file():
                    self.assertTrue(item["cover_url"].endswith(f"/art_plates/day{d:02d}.jpg"))
                    self.assertEqual(item["series_denominator"], 60)
                else:
                    self.assertTrue(item["cover_url"].endswith(f"/art_plates/day{d:02d}.svg"))
                    self.assertEqual(item["series_denominator"], 60)

    def test_t3_34_dashboard_curriculum_filter_badges_match_articles_json_channel_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_34")
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=3)
            arts[0].medium_url = "https://medium.com/@nuwansarat/a1"
            arts[1].substack_url = "https://faultlessai.substack.com/p/a2"
            arts[2].patreon_post_id = "pt3"
            for a in arts:
                db.save_article(a)
            build_static_site(arts, _load_products_fast(ws), cfg)
            cat = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))["articles"]
            led = json.loads((cfg.site_dir / "curriculum_ledger.json").read_text(encoding="utf-8"))["articles"]
            led_by_slug = {r["slug"]: r for r in led}
            self.assertEqual(len(cat), len(led_by_slug))
            for c_row in cat:
                l_row = led_by_slug[c_row["slug"]]
                for flag in ("devto_live", "whop_live", "patreon_live", "medium_live", "substack_live"):
                    self.assertEqual(c_row[flag], l_row[flag], f"{c_row['slug']} mismatch on {flag}")

    @unittest.skipUnless(
        (SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json").is_file(),
        "Host Antigravity sidecar directory is not present on CI runners",
    )
    def test_t3_35_sidecar_domains_cover_all_trend_research_and_indexnow_hosts(self) -> None:
        sc = json.loads((SIDECAR_ROOT / "kofi-content-autopilot" / "sidecar.json").read_text(encoding="utf-8"))
        grants_str = "\n".join(sc["agent_permissions"]["access_grants"])
        required_hosts = (
            "hn.algolia.com",
            "www.reddit.com",
            "export.arxiv.org",
            "api.github.com",
            "pypi.org",
            "dev.to",
            "blog.python.org",
            "api.indexnow.org",
        )
        for host in required_hosts:
            self.assertTrue(
                f"read_url({host})" in grants_str or f"execute_url({host})" in grants_str,
                f"Host {host} missing from kofi-content-autopilot grants",
            )

    def test_t3_36_cli_list_articles_and_audit_seo_geo_after_partial_channel_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t3_36", copy_code=True)
            db = PipelineDatabase(cfg.db_path)
            art = _seed_articles_fast(db, cfg, count=1)[0]
            art.whop_post_id = "wh_post_99"
            db.save_article(art)
            build_static_site([art], _load_products_fast(ws), cfg)
            p_list = _run_cli_subprocess(ws, ["list-articles", "--json"])
            p_aud = _run_cli_subprocess(ws, ["audit-seo-geo", "--json"])
            self.assertEqual(p_list.returncode, 0)
            self.assertEqual(p_aud.returncode, 0)
            row = json.loads(p_list.stdout)["articles"][0]
            self.assertTrue(row["whop_live"])
            self.assertFalse(row["devto_live"])
            self.assertTrue(json.loads(p_aud.stdout)["passed"])

    def test_t3_37_composer_strict_guard_propagates_through_harvester_and_run_daily(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, cfg = _create_isolated_workspace(tmp, name="t3_37")
            db = PipelineDatabase(cfg.db_path)
            rogue = TopicSignal(
                pillar="pillar_a",
                title="Rogue Unknown Blueprint",
                source="rogue_live",
                source_url="https://docs.python.org/3/",
                score=400,
                tags=["python"],
                summary="Rogue test.",
                blueprint_key="nonexistent_blueprint_xyz",
            ).with_defaults("2026-12-06T00:00:00Z")
            db.upsert_signals([rogue])
            mock_get = _mock_http_get_all_feeds(include_zero_trend=True)
            with (
                mock.patch("urllib.request.urlopen", side_effect=_urlopen_mock_router(mock_get)),
                mock.patch("engine.trend_research.time.sleep", return_value=None),
                mock.patch("autopilot.harvest_signals", wraps=autopilot.harvest_signals) as mock_hs,
            ):
                with self.assertRaises(ValueError) as ctx:
                    cmd_run_daily(cfg, date_str="2026-12-06", offline=False, advance_series=True)
            mock_hs.assert_called_once_with(offline=False)
            self.assertIn("nonexistent_blueprint_xyz", str(ctx.exception))

    def test_t3_38_static_site_nojekyll_and_subpath_urls_across_seo_and_dashboard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sub_base = "https://org.example.io/sub/hub"
            ws, cfg = _create_isolated_workspace(
                tmp,
                name="t3_38",
                env_overrides={"CANONICAL_BASE_URL": sub_base},
            )
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=2)
            build_static_site(arts, _load_products_fast(ws), cfg)
            self.assertTrue((cfg.site_dir / ".nojekyll").is_file())
            self.assertIn(f"Sitemap: {sub_base}/sitemap.xml", (cfg.site_dir / "robots.txt").read_text(encoding="utf-8"))
            self.assertIn(f"{sub_base}/llms-full.txt", (cfg.site_dir / "llms.txt").read_text(encoding="utf-8"))
            self.assertIn(f"{sub_base}/posts/{arts[0].slug}/", (cfg.site_dir / "sitemap.xml").read_text(encoding="utf-8"))
            cat = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            self.assertEqual(cat["canonical_base_url"], sub_base)
            self.assertTrue(cat["articles"][0]["canonical_url"].startswith(sub_base))


# =============================================================================
# TIER 4 — Real-World Application Scenarios (6 Multi-Feature E2E Workloads)
# =============================================================================
class TestE2ETier4RealWorldScenarios(unittest.TestCase):
    def test_t4_s1_3x_daily_day30_to_33_live_and_offline_colombo_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t4_s1", copy_code=True, copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            _seed_articles_fast(db, cfg, count=30)
            db.upsert_signals(research_market_trends(offline=True, limit=3)["signals"])

            # Slot 1: offline fallback -> Day 31
            r31 = cmd_run_daily(cfg, date_str="2026-12-18", offline=True, advance_series=True, slot_cooldown_minutes=0)
            self.assertEqual(r31["series_day"], 31)
            self.assertEqual(r31["series_denominator"], 60)

            # Slots 2 & 3: mocked live dev feeds -> Day 32, Day 33
            mock_get = _mock_http_get_all_feeds()
            with (
                mock.patch("urllib.request.urlopen", side_effect=_urlopen_mock_router(mock_get)),
                mock.patch("engine.trend_research.time.sleep", return_value=None),
            ):
                r32 = cmd_run_daily(cfg, date_str="2026-12-18", offline=False, advance_series=True, slot_cooldown_minutes=0)
                r33 = cmd_run_daily(cfg, date_str="2026-12-18", offline=False, advance_series=True, slot_cooldown_minutes=0)

            self.assertEqual(r32["series_day"], 32)
            self.assertEqual(r33["series_day"], 33)
            for d in (31, 32, 33):
                self.assertTrue(
                    (cfg.site_dir / "art_plates" / f"day{d}.jpg").is_file()
                    or (cfg.site_dir / "art_plates" / f"day{d}.svg").is_file()
                )
            for r in (r31, r32, r33):
                pkts = json.loads(Path(r["articles_batch"][0]["listing_packets_json"]).read_text(encoding="utf-8"))
                self.assertLessEqual(pkts["max_storefront_links_observed"], 2)

            p_aud = _run_cli_subprocess(ws, ["audit-seo-geo", "--json"])
            self.assertEqual(p_aud.returncode, 0, p_aud.stdout)
            p_list = _run_cli_subprocess(ws, ["list-articles", "--json"])
            self.assertEqual(json.loads(p_list.stdout)["count"], 33)
            p_chk = _run_cli_subprocess(ws, ["check-daily-target", "--json"])
            self.assertEqual(json.loads(p_chk.stdout)["target_usd"], 1.0)

    def test_t4_s2_60_plus_article_scaling_dashboard_under_110kb_and_zero_backticks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t4_s2", copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            arts = _seed_articles_fast(db, cfg, count=62)
            build_static_site(arts, _load_products_fast(ws), cfg)

            for fname in (
                "dashboard.html",
                "dashboard-platforms.html",
                "dashboard-actions.html",
                "dashboard-revenue.html",
                "dashboard-curriculum.html",
            ):
                p = cfg.site_dir / fname
                self.assertLess(p.stat().st_size, 110_000, fname)
                self.assertNotIn("`", _no_scripts_html(p.read_text(encoding="utf-8")), fname)

            curr_html = (cfg.site_dir / "dashboard-curriculum.html").read_text(encoding="utf-8")
            self.assertLessEqual(curr_html.count('data-ledger-card="1"'), 16)
            ledger = json.loads((cfg.site_dir / "curriculum_ledger.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["count"], 62)
            self.assertTrue(all("html_body" not in r for r in ledger["articles"]))
            self.assertEqual(series_day_denominator(61), 90)
            self.assertEqual(series_day_denominator(62), 90)
            svg_plates = {p.name for p in (cfg.site_dir / "art_plates").glob("day*.svg")}
            extra_jpgs = {p.name for p in (cfg.site_dir / "art_plates").glob("day*.jpg") if int(p.stem[3:]) > 30}
            self.assertEqual(len(svg_plates) + len(extra_jpgs), 32)

            srv = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                c1, _, _ = _http_req(f"http://127.0.0.1:{port}/curriculum")
                c2, b2, _ = _http_req(f"http://127.0.0.1:{port}/site/curriculum_ledger.json")
                self.assertEqual(c1, 200)
                self.assertEqual(c2, 200)
                self.assertEqual(json.loads(b2.decode("utf-8"))["count"], 62)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t4_s3_24_post_retrofit_plus_hybrid_outage_and_offline_indexnow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t4_s3", copy_code=True, copy_art_plates=True)
            db = PipelineDatabase(cfg.db_path)
            live_24 = _load_live_24_articles_readonly()
            _seed_articles_with_fk_signals(db, live_24)

            partial_mock = _mock_http_get_all_feeds(fail_sources={"arxiv", "reddit", "github", "pypi", "python_blog"})
            trend_res = research_market_trends(offline=False, limit=6, http_get=partial_mock, sleeper=lambda _s: None)
            self.assertEqual(trend_res["mode"], "hybrid")

            sig25 = trend_res["signals"][0]
            db.upsert_signals([sig25])
            draft25 = compose_article(sig25, cfg, series_day=25)
            ver25, rep25 = verify_article(draft25, config=cfg)
            self.assertTrue(rep25.passed)
            ver25.status = "published_live"
            db.save_article(ver25)
            db.mark_signal_used(sig25.fingerprint)

            all_25 = db.list_articles(verified_only=True)
            self.assertEqual(len(all_25), 25)
            build_static_site(all_25, _load_products_fast(ws), cfg)
            in_res = submit_indexnow([a.canonical_url for a in all_25], cfg.canonical_base_url, offline=True, site_dir=cfg.site_dir)
            self.assertEqual(in_res["status"], "skipped_offline")
            self.assertTrue(Path(in_res["key_file"]).is_file())

            proc = _run_cli_subprocess(ws, ["audit-seo-geo", "--json"])
            self.assertEqual(proc.returncode, 0, proc.stdout)
            aud = json.loads(proc.stdout)
            self.assertTrue(aud["passed"], aud["errors"])
            self.assertEqual(aud["checked_posts"], 25)

    def test_t4_s4_omnichannel_listing_packets_and_1usd_colombo_monetization_runway(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret = "whsec_s4_2026"
            ws, cfg = _create_isolated_workspace(
                tmp,
                name="t4_s4",
                copy_code=True,
                env_overrides={"WHOP_WEBHOOK_SECRET": secret},
            )
            daily = cmd_run_daily(cfg, date_str="2026-12-06", offline=True, advance_series=True)
            slug = daily["article"]["slug"]
            pkts = json.loads(Path(daily["articles_batch"][0]["listing_packets_json"]).read_text(encoding="utf-8"))
            self.assertEqual(len(pkts["channels"]), 7)
            self.assertEqual(len(pkts["discovery_signals"]), 5)
            self.assertEqual(len(pkts["publications_and_radar"]["publications"]), 5)
            self.assertEqual(len(pkts["publications_and_radar"]["radar_threads"]), 6)
            self.assertLessEqual(pkts["max_storefront_links_observed"], 2)

            srv = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                now_c1 = "2026-12-06T16:30:00+05:30"
                tip_payload = json.dumps(
                    {
                        "type": "payment.succeeded",
                        "data": {
                            "id": "pay_tip_s4",
                            "company_id": cfg.whop_company_id,
                            "final_amount": 2.00,
                            "currency": "usd",
                            "status": "paid",
                            "created_at": now_c1,
                        },
                    }
                ).encode("utf-8")
                sig = hmac.new(secret.encode("utf-8"), tip_payload, hashlib.sha256).hexdigest()
                c_wh, _, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/webhooks/whop",
                    method="POST",
                    body=tip_payload,
                    headers={"Content-Type": "application/json", "X-Whop-Signature": sig},
                )
                self.assertEqual(c_wh, 200)

                c_o2, _, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/actions/log-order",
                    method="POST",
                    body={"storefront": "whop", "order_id": "ord_6_s4", "gross_usd": "6.00", "utm_source": "devto"},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(c_o2, 200)
                c_ref, _, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/actions/log-order",
                    method="POST",
                    body={"storefront": "whop", "order_id": "ord_ref_s4", "gross_usd": "14.00", "refunded": True},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(c_ref, 200)
                c_m, _, _ = _http_req(
                    f"http://127.0.0.1:{port}/api/actions/log-metric",
                    method="POST",
                    body={"slug": slug, "channel": "medium", "views": 95, "clicks": 12},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(c_m, 200)

                _, ins_b, _ = _http_req(f"http://127.0.0.1:{port}/api/insights")
                ins = json.loads(ins_b.decode("utf-8"))
                self.assertEqual(ins["daily_budget"]["runway"]["cumulative_net_cents"], 695)
                self.assertEqual(ins["daily_budget"]["runway"]["days_funded"], 6.95)
                ledger = json.loads((cfg.site_dir / "curriculum_ledger.json").read_text(encoding="utf-8"))
                self.assertEqual(ledger["articles"][0]["views"], 95)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_t4_s5_host_compliance_sidecars_skills_and_deliverables_audit(self) -> None:
        # 1. Stdlib-only AST & pyproject
        self.assertIn("dependencies = []", (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        # 2. Deliverables & skills
        self.assertTrue((PROJECT_ROOT / "implementation_plan.md").is_file())
        self.assertTrue((PROJECT_ROOT / "learning_proposal.md").is_file())
        self.assertTrue((PROJECT_ROOT / ".agents" / "skills" / "seo-geo-trend-publishing" / "SKILL.md").is_file())
        self.assertTrue((PROJECT_ROOT / ".agents" / "skills" / "subagent-listing-distribution" / "SKILL.md").is_file())
        # 3. Sidecars & CLI commands
        parser = build_arg_parser()
        sub_action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        valid_cmds = set(sub_action.choices.keys())
        for sc_name in ("kofi-content-autopilot", "faultless-daily-1usd-target"):
            sc_path = SIDECAR_ROOT / sc_name / "sidecar.json"
            if not sc_path.is_file():
                continue
            sc = json.loads(sc_path.read_text(encoding="utf-8"))
            self.assertIn("CRON_TZ=Asia/Colombo", sc["args"][0])
            self.assertTrue(all("*" not in g for g in sc["agent_permissions"]["access_grants"]))
            for cmd in re.findall(r"autopilot\.py\s+([a-z0-9-]+)", sc["args"][-1]):
                self.assertIn(cmd, valid_cmds)
        if USER_CONFIG_PATH.is_file():
            json.loads(USER_CONFIG_PATH.read_text(encoding="utf-8"))

    def test_t4_s6_three_pillar_live_trend_to_verified_publish_and_list_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws, cfg = _create_isolated_workspace(tmp, name="t4_s6", copy_code=True, copy_art_plates=True)
            mock_get = _mock_http_get_all_feeds(include_zero_trend=True)
            with (
                mock.patch("urllib.request.urlopen", side_effect=_urlopen_mock_router(mock_get)),
                mock.patch("engine.trend_research.time.sleep", return_value=None),
                mock.patch.object(autopilot.AppConfig, "load", return_value=cfg),
            ):
                buf_rt = io.StringIO()
                with contextlib.redirect_stdout(buf_rt):
                    self.assertEqual(autopilot_main(["research-trends", "--json"]), 0)
                rt = json.loads(buf_rt.getvalue())
                self.assertGreater(rt["filtered_zero_trend"], 0)
                self.assertTrue(all(270 <= s["score"] <= 400 for s in rt["signals"]))
                self.assertEqual({s["pillar"] for s in rt["signals"]}, {"pillar_a", "pillar_b", "pillar_c"})

                buf_rd = io.StringIO()
                with contextlib.redirect_stdout(buf_rd):
                    self.assertEqual(
                        autopilot_main(
                            ["run-daily", "--advance-series", "--max-new-articles", "3", "--force-devto", "--json"]
                        ),
                        0,
                    )
                rd = json.loads(buf_rd.getvalue())
                self.assertEqual(len(rd["articles_batch"]), 3)
                self.assertTrue(all(a["status"] == "code_verified" for a in rd["articles_batch"]))

                buf_la = io.StringIO()
                with contextlib.redirect_stdout(buf_la):
                    self.assertEqual(autopilot_main(["list-articles", "--json"]), 0)
                la = json.loads(buf_la.getvalue())
                self.assertEqual([a["series_day"] for a in la["articles"]], [1, 2, 3])
                self.assertEqual({a["pillar"] for a in la["articles"]}, {"pillar_a", "pillar_b", "pillar_c"})
                self.assertEqual({a["slug"] for a in la["articles"]}, {b["slug"] for b in rd["articles_batch"]})

                rt_fps = {s["fingerprint"] for s in rt["signals"]}
                conn = sqlite3.connect(cfg.db_path)
                conn.row_factory = sqlite3.Row
                try:
                    rows = conn.execute(
                        """
                        SELECT a.slug, a.pillar, a.title, s.fingerprint, s.source, s.score
                          FROM articles a
                          JOIN signals s ON s.fingerprint = a.signal_fingerprint
                         ORDER BY a.series_day ASC
                        """
                    ).fetchall()
                finally:
                    conn.close()
                self.assertEqual(len(rows), 3)
                self.assertEqual({r["pillar"] for r in rows}, {"pillar_a", "pillar_b", "pillar_c"})
                self.assertTrue(all(r["source"] != "deterministic_seed" and int(r["score"]) >= 270 for r in rows))
                self.assertTrue(all(r["fingerprint"] in rt_fps for r in rows))

                buf_aud = io.StringIO()
                with contextlib.redirect_stdout(buf_aud):
                    self.assertEqual(autopilot_main(["audit-seo-geo", "--json"]), 0)
                self.assertTrue(json.loads(buf_aud.getvalue())["passed"])


if __name__ == "__main__":
    unittest.main()
