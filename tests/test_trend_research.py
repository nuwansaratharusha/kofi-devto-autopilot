"""Tests for 3-pillar developer/AI trend research, harvester wiring, and strict composer hardening."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from engine.composer import VALID_BLUEPRINT_KEYS, compose_article
from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.harvester import DETERMINISTIC_PILLAR_SEEDS, harvest_signals
from engine.models import TopicSignal
from engine.trend_research import (
    _STRONG_DEV_ANCHORS,
    _SUPPORTING_DEV_TERMS,
    OFFLINE_PILLAR_TREND_SEEDS,
    PILLAR_TREND_PROFILES,
    research_market_trends,
    score_trend_candidate,
)
from engine.verifier import BANNED_SLOP_PHRASES, count_prose_words, verify_article


def _build_all_7_feeds_mock():
    """Return an injectable `http_get(url, timeout)` covering all 7 zero-key feeds + Reddit RSS fallback."""
    hn_payload = json.dumps(
        {
            "hits": [
                {
                    "title": "Show HN: Circuit breaker and JSON schema repair for Python LLM routers",
                    "url": "https://github.com/example-org/py-llm-breaker",
                    "points": 190,
                    "num_comments": 42,
                    "objectID": "9001",
                },
                {
                    "title": "Zero point stale noise item",
                    "url": "https://news.ycombinator.com/item?id=9002",
                    "points": 0,
                    "num_comments": 0,
                    "objectID": "9002",
                },
            ]
        }
    ).encode("utf-8")

    reddit_python_json = json.dumps(
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "title": "Replacing Redis queue with SQLite WAL BEGIN IMMEDIATE leases in Python",
                            "selftext": "Benchmarking concurrent worker leases and dead-letter recovery in SQLite WAL.",
                            "permalink": "/r/Python/comments/abc123/sqlite_wal_queue/",
                            "ups": 240,
                            "num_comments": 55,
                            "stickied": False,
                            "over_18": False,
                        }
                    }
                ]
            }
        }
    ).encode("utf-8")

    reddit_ml_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>MachineLearning</title>
      <entry>
        <title>Shadow evaluation and canary diff scoring for LLM agent tool pipelines</title>
        <link rel="alternate" href="https://www.reddit.com/r/MachineLearning/comments/ml99/shadow_eval/" />
        <content type="html">Evaluating regression risk across tool-calling agents.</content>
        <updated>2026-12-06T08:00:00Z</updated>
      </entry>
    </feed>"""

    reddit_generic_json = json.dumps(
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "title": "Constant-time HMAC webhook verification and double-entry SQLite ledger",
                            "selftext": "Blocking replay nonce attacks inside a 300s timestamp window.",
                            "permalink": "/r/backend/comments/bk45/hmac_webhook_ledger/",
                            "ups": 175,
                            "num_comments": 31,
                            "stickied": False,
                            "over_18": False,
                        }
                    }
                ]
            }
        }
    ).encode("utf-8")

    arxiv_atom = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>http://arxiv.org/abs/2612.00123v1</id>
        <title>Sandboxed MCP Tool Execution and DAG Orchestration for Autonomous Agents</title>
        <summary>Preventing cyclic deadlocks and unsafe stdio tool calls in LLM agent runtimes.</summary>
        <published>2026-12-06T06:00:00Z</published>
        <link rel="alternate" type="text/html" href="http://arxiv.org/abs/2612.00123v1" />
        <category term="cs.AI" />
      </entry>
    </feed>"""

    github_json = json.dumps(
        {
            "items": [
                {
                    "full_name": "acme-dev/sqlite-outbox-relay",
                    "description": "Transactional SQLite WAL outbox relay and FTS5 hybrid search in stdlib Python",
                    "html_url": "https://github.com/acme-dev/sqlite-outbox-relay",
                    "stargazers_count": 320,
                    "forks_count": 28,
                    "topics": ["python", "sqlite", "outbox"],
                }
            ]
        }
    ).encode("utf-8")

    pypi_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>hmac-webhook-guard 1.4.0</title>
        <link>https://pypi.org/project/hmac-webhook-guard/</link>
        <description>Dual-key HMAC webhook secret rotation and replay nonce deduplication</description>
        <pubDate>Sun, 06 Dec 2026 09:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    devto_json = json.dumps(
        [
            {
                "title": "Stopping Sybil Multi-Account AI API Quota Drain With Pure Python",
                "description": "Subnet spend caps and atomic request idempotency ledgers.",
                "url": "https://dev.to/otherdev/sybil-api-quota-guard-11",
                "public_reactions_count": 88,
                "comments_count": 34,
                "tag_list": ["python", "ai", "security"],
                "user": {"username": "otherdev"},
            },
            {
                "title": "Self-authored article must be skipped",
                "description": "SQLite WAL queue benchmark",
                "url": "https://dev.to/tharushanuwansara/self-article-99",
                "public_reactions_count": 999,
                "comments_count": 100,
                "tag_list": ["python"],
                "user": {"username": "tharushanuwansara"},
            },
            {
                "title": "Meme Monday: funniest Python bugs this week",
                "description": "Weekly memes",
                "url": "https://dev.to/fun/meme-monday-python",
                "public_reactions_count": 250,
                "comments_count": 40,
                "tag_list": ["python"],
                "user": {"username": "fun"},
            },
        ]
    ).encode("utf-8")

    python_blog_atom = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Python 3.14 SQLite WAL Checkpoint Tuning and Subprocess Isolation</title>
        <link rel="alternate" href="https://blog.python.org/2026/12/sqlite-wal-checkpoint.html" />
        <summary>Preventing WAL starvation and tightening sandboxed subprocess execution in Python stdlib.</summary>
        <updated>2026-12-06T07:30:00Z</updated>
      </entry>
    </feed>"""

    def mock_get(url: str, _timeout: float) -> bytes:
        if "hn.algolia.com" in url:
            return hn_payload
        if "reddit.com/r/MachineLearning/hot.json" in url:
            raise urllib.error.URLError("429 JSON blocked; trigger RSS fallback")
        if "reddit.com/r/MachineLearning/hot.rss" in url:
            return reddit_ml_rss
        if "reddit.com/r/Python/hot.json" in url:
            return reddit_python_json
        if "reddit.com/r/" in url and "hot.json" in url:
            return reddit_generic_json
        if "export.arxiv.org" in url:
            return arxiv_atom
        if "api.github.com" in url:
            return github_json
        if "pypi.org/rss" in url:
            return pypi_rss
        if "dev.to/api/articles" in url:
            return devto_json
        if "blog.python.org" in url:
            return python_blog_atom
        raise urllib.error.URLError(f"Unexpected URL in mock: {url}")

    return mock_get


class TestTrendResearchAndComposerHardening(unittest.TestCase):
    def test_profiles_and_offline_seeds_cover_all_three_pillars_strictly(self) -> None:
        self.assertEqual(set(PILLAR_TREND_PROFILES.keys()), {"pillar_a", "pillar_b", "pillar_c"})
        self.assertEqual(len(VALID_BLUEPRINT_KEYS), 33)
        for seed in OFFLINE_PILLAR_TREND_SEEDS:
            self.assertIn(seed["pillar"], {"pillar_a", "pillar_b", "pillar_c"})
            self.assertIn(seed["blueprint_key"], VALID_BLUEPRINT_KEYS)

        res = research_market_trends(offline=True, limit=12)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "offline")
        self.assertIsNone(res["pillar_filter"])
        self.assertGreaterEqual(len(res["signals"]), 9)
        self.assertEqual(len(res["candidates"]), len(res["signals"]))

        pillars_seen = {sig.pillar for sig in res["signals"]}
        self.assertEqual(pillars_seen, {"pillar_a", "pillar_b", "pillar_c"})
        for sig in res["signals"]:
            self.assertIn(sig.blueprint_key, VALID_BLUEPRINT_KEYS)
            self.assertTrue(270 <= sig.score <= 400, f"Out-of-range score {sig.score} for {sig.title}")
            self.assertTrue(sig.source_url.startswith("https://"))
            self.assertLessEqual(len(sig.tags), 4)
            self.assertLessEqual(len(sig.title), 96)

    def test_network_outage_fallback_never_raises(self) -> None:
        def failing_get(_url: str, _timeout: float) -> bytes:
            raise urllib.error.URLError("total network outage")

        res = research_market_trends(offline=False, limit=9, http_get=failing_get, sleeper=lambda _s: None)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "offline")
        self.assertEqual(len(res["signals"]), 9)
        self.assertEqual({s.pillar for s in res["signals"]}, {"pillar_a", "pillar_b", "pillar_c"})
        self.assertTrue(all(270 <= s.score <= 400 for s in res["signals"]))

    def test_mocked_all_7_feeds_reddit_rss_fallback_and_arxiv_https_normalization(self) -> None:
        mock_get = _build_all_7_feeds_mock()
        res = research_market_trends(offline=False, limit=20, http_get=mock_get, sleeper=lambda _s: None)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "live")
        self.assertGreaterEqual(res["total_raw"], 9)
        self.assertGreaterEqual(res["filtered_zero_trend"], 2)  # HN zero-point + DEV.to Meme Monday

        sources = {s.source for s in res["signals"]}
        self.assertIn("hn_algolia", sources)
        self.assertIn("reddit_json", sources)
        self.assertIn("reddit_rss", sources)
        self.assertIn("arxiv_atom", sources)
        self.assertIn("github_rest", sources)
        self.assertIn("pypi_rss", sources)
        self.assertIn("devto_trending", sources)
        self.assertIn("python_blog_rss", sources)

        arxiv_sigs = [s for s in res["signals"] if s.source == "arxiv_atom"]
        self.assertEqual(len(arxiv_sigs), 1)
        self.assertTrue(arxiv_sigs[0].source_url.startswith("https://arxiv.org/"))

        titles_joined = " ".join(s.title.lower() for s in res["signals"])
        self.assertNotIn("self-authored", titles_joined)
        self.assertNotIn("meme monday", titles_joined)
        self.assertNotIn("zero point stale", titles_joined)

        for sig in res["signals"]:
            self.assertIn(sig.pillar, {"pillar_a", "pillar_b", "pillar_c"})
            self.assertIn(sig.blueprint_key, VALID_BLUEPRINT_KEYS)
            self.assertTrue(270 <= sig.score <= 400)
            self.assertLessEqual(len(sig.tags), 4)
            self.assertLessEqual(len(sig.title), 96)

        # Pillar filter & validation
        only_b = research_market_trends(
            offline=False, pillar="pillar_b", limit=10, http_get=mock_get, sleeper=lambda _s: None
        )
        self.assertEqual(only_b["pillar_filter"], "pillar_b")
        self.assertTrue(len(only_b["signals"]) >= 1)
        self.assertTrue(all(s.pillar == "pillar_b" for s in only_b["signals"]))

        with self.assertRaises(ValueError):
            research_market_trends(offline=True, pillar="pillar_business")

    def test_partial_feed_outage_returns_hybrid_mode(self) -> None:
        base_mock = _build_all_7_feeds_mock()

        def partial_mock(url: str, timeout: float) -> bytes:
            if "hn.algolia.com" in url or "api.github.com" in url:
                return base_mock(url, timeout)
            raise urllib.error.URLError("partial outage")

        res = research_market_trends(offline=False, limit=12, http_get=partial_mock, sleeper=lambda _s: None)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "hybrid")
        self.assertEqual({s.pillar for s in res["signals"]}, {"pillar_a", "pillar_b", "pillar_c"})
        self.assertTrue(all(270 <= s.score <= 400 for s in res["signals"]))

    def test_score_trend_candidate_zero_trend_filtering_and_270_400_scaling(self) -> None:
        zero_eng = score_trend_candidate(
            {"title": "SQLite WAL job queue benchmark", "points": 0, "comments": 0}
        )
        self.assertTrue(zero_eng["is_zero_trend"])
        self.assertEqual(zero_eng["composite_score"], 0.0)
        self.assertEqual(zero_eng["scaled_score"], 0)

        off_topic = score_trend_candidate(
            {"title": "Best Chocolate Cake Recipe With Vanilla Frosting", "points": 500, "comments": 90}
        )
        self.assertTrue(off_topic["is_zero_trend"])
        self.assertEqual(off_topic["pillar_fit"], 0.0)
        self.assertEqual(off_topic["composite_score"], 0.0)

        explicit_zero = score_trend_candidate(
            {"title": "Python MCP agent sandbox", "points": 120, "is_zero_trend": True}
        )
        self.assertTrue(explicit_zero["is_zero_trend"])
        self.assertEqual(explicit_zero["composite_score"], 0.0)

        high_a = score_trend_candidate(
            {
                "title": "MCP stdio JSON-RPC sandbox and circuit breaker failover for Python LLM agents",
                "summary": "Deterministic tool calling guardrails and token ceilings.",
                "points": 180,
                "comments": 45,
            }
        )
        self.assertFalse(high_a["is_zero_trend"])
        self.assertEqual(high_a["pillar"], "pillar_a")
        self.assertIn(high_a["blueprint_key"], VALID_BLUEPRINT_KEYS)
        self.assertTrue(0.0 < high_a["trend_velocity"] <= 100.0)
        self.assertTrue(0.0 < high_a["pillar_fit"] <= 1.0)
        self.assertEqual(
            high_a["composite_score"],
            round(high_a["trend_velocity"] * high_a["pillar_fit"], 4),
        )
        self.assertEqual(
            high_a["scaled_score"],
            max(270, min(400, 270 + round(high_a["composite_score"] * 1.3))),
        )
        self.assertTrue(270 <= high_a["scaled_score"] <= 400)

    def test_harvester_integration_preserves_30_seeds_and_db_priority(self) -> None:
        self.assertEqual(len(DETERMINISTIC_PILLAR_SEEDS), 30)

        offline_seeds = harvest_signals(offline=True)
        self.assertEqual(len(offline_seeds), 30)
        self.assertTrue(all(s.source == "deterministic_seed" for s in offline_seeds))

        mock_get = _build_all_7_feeds_mock()
        live_harvested = harvest_signals(offline=False, http_get=mock_get, sleeper=lambda _s: None)
        self.assertGreater(len(live_harvested), 30)
        live_trend_sigs = [s for s in live_harvested if s.source != "deterministic_seed"]
        self.assertTrue(any(270 <= s.score <= 400 for s in live_trend_sigs))

        def failing_get(_url: str, _timeout: float) -> bytes:
            raise urllib.error.URLError("offline")

        outage_harvested = harvest_signals(offline=False, http_get=failing_get, sleeper=lambda _s: None)
        self.assertGreaterEqual(len(outage_harvested), 30)

        with tempfile.TemporaryDirectory() as tmp:
            db = PipelineDatabase(Path(tmp) / "pipeline.db")
            db.upsert_signals(live_harvested)
            picked = db.select_unused_signals(limit=3, prefer_trending=True)
            self.assertEqual(len(picked), 3)
            self.assertTrue(all(p.source != "deterministic_seed" and p.score >= 270 for p in picked))
            self.assertEqual(len({p.pillar for p in picked}), 3)

    def test_composer_rejects_unknown_blueprint_key_with_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(Path(tmp) / "ws")
            for bad_bp in ("unknown_blueprint", "", "pillar_a_nonexistent", "pillar_b_missing", "pillar_c_nope"):
                for p_name in ("pillar_a", "pillar_b", "pillar_c", "pillar_x"):
                    sig = TopicSignal(
                        pillar=p_name,
                        blueprint_key=bad_bp,
                        title="Invalid blueprint guard test",
                        source="trend_research",
                        source_url="https://docs.python.org/3/",
                        score=310,
                        tags=["python"],
                        summary="Should raise ValueError instead of silent fallback.",
                    ).with_defaults("2026-12-06T00:00:00Z")
                    with self.assertRaisesRegex(ValueError, "Unknown blueprint_key"):
                        compose_article(sig, cfg, series_day=31)

            # Confirm all 33 valid blueprint keys still compose cleanly >= 750 words
            for idx, bp in enumerate(sorted(VALID_BLUEPRINT_KEYS), start=1):
                pillar = bp[:8]  # "pillar_a" | "pillar_b" | "pillar_c"
                sig = TopicSignal(
                    pillar=pillar,
                    blueprint_key=bp,
                    title=f"Valid Blueprint {bp}",
                    source="trend_research",
                    source_url="https://docs.python.org/3/",
                    score=300,
                    tags=["python"],
                    summary="Validating all 33 blueprints compose cleanly.",
                ).with_defaults("2026-12-06T00:00:00Z")
                art = compose_article(sig, cfg, series_day=idx)
                self.assertGreaterEqual(count_prose_words(art.markdown_body), 750, bp)

    def test_bridged_trend_articles_pass_python_I_sandbox_across_all_3_pillars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp) / "ws",
                environ={
                    "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
                    "CANONICAL_BASE_URL": "https://nuwansaratharusha.github.io/kofi-devto-autopilot",
                },
            )
            dirty_signals = [
                TopicSignal(
                    pillar="pillar_a",
                    blueprint_key="pillar_a_mcp_stdio_guard",
                    title="Sandboxed MCP Tool Execution for Autonomous Agents",
                    source="arxiv_atom",
                    source_url="http://arxiv.org/abs/2612.00123v1",
                    score=355,
                    tags=["python", "ai", "agents", "security"],
                    summary="*Hallucinated* [bad](http://example.com) TODO: check `MCP` tool sandboxing.",
                ).with_defaults("2026-12-06T00:00:00Z"),
                TopicSignal(
                    pillar="pillar_b",
                    blueprint_key="pillar_b_multi_agent_sqlite_wal",
                    title="Concurrent Multi-Agent Writes in SQLite WAL",
                    source="reddit_rss",
                    source_url="https://gumroad.com/l/external-promo-trap",
                    score=345,
                    tags=["python", "sqlite", "ai", "agents"],
                    summary="Delve into <script>alert(1)</script> concurrent SQLite WAL writes in Python.",
                ).with_defaults("2026-12-06T00:00:00Z"),
                TopicSignal(
                    pillar="pillar_c",
                    blueprint_key="pillar_c_ai_api_abuse_guard",
                    title="Blocking Multi-Account Sybil AI Quota Drain",
                    source="hn_algolia",
                    source_url="https://news.ycombinator.com/item?id=9001",
                    score=340,
                    tags=["python", "security", "api", "ai"],
                    summary="In today's fast-paced APIs, block Sybil free-tier drain at https://example.com/bad.",
                ).with_defaults("2026-12-06T00:00:00Z"),
            ]

            for offset, sig in enumerate(dirty_signals):
                draft = compose_article(sig, cfg, series_day=31 + offset)
                verified, rep = verify_article(draft, config=cfg)
                self.assertTrue(rep.passed, f"{sig.blueprint_key} failed: {rep.lint_errors}")
                self.assertEqual(rep.lint_errors, [])
                self.assertGreaterEqual(rep.word_count, 750)
                self.assertTrue(1 <= rep.storefront_link_count <= 2)
                self.assertGreaterEqual(rep.code_blocks_tested, 2)
                self.assertTrue(all(c.passed and c.returncode == 0 for c in rep.checks))
                lowered_body = verified.markdown_body.lower()
                for phrase in BANNED_SLOP_PHRASES:
                    self.assertNotIn(phrase, lowered_body)

    def test_offtopic_tag_injection_and_generic_english_keywords_rejected(self) -> None:
        # 1. Generic non-engineering titles with hold/capture/drain/fx/billing/payment/lease/escrow
        generic_titles = (
            "How to Hold a Chef Knife and Drain Pasta Water Properly",
            "Corporate Finance FX Billing and Payment Terms Guide",
            "Commercial Real Estate Lease Hold and Escrow Closing Guide",
            "How to Capture Great Food Photos and Hold Temp on Cast Iron",
        )
        for title in generic_titles:
            scored = score_trend_candidate({"title": title, "points": 9000, "comments": 500})
            self.assertTrue(scored["is_zero_trend"], title)
            self.assertEqual(scored["pillar_fit"], 0.0, title)
            self.assertEqual(scored["composite_score"], 0.0, title)
            self.assertEqual(scored["scaled_score"], 0, title)

        # Genuine short Python/SQLite developer titles still score strongly
        for dev_title in ("Python SQLite WAL Queue", "SQLite WAL queue"):
            scored_dev = score_trend_candidate({"title": dev_title, "points": 140, "comments": 30})
            self.assertFalse(scored_dev["is_zero_trend"], dev_title)
            self.assertGreater(scored_dev["pillar_fit"], 0.0, dev_title)
            self.assertTrue(270 <= scored_dev["scaled_score"] <= 400, dev_title)

        # 2. Mocked HN, Reddit, and arXiv off-topic posts must NOT leak via synthetic tags
        hn_offtopic = json.dumps(
            {
                "hits": [
                    {
                        "title": "Best Sourdough Bread Recipe",
                        "url": "https://cooking.example.org/bread",
                        "points": 9999,
                        "num_comments": 500,
                        "objectID": "101",
                    },
                    {
                        "title": "Python Circuit Breaker Pattern for LLM Routers",
                        "url": "https://engineering.example.org/breaker",
                        "points": 180,
                        "num_comments": 35,
                        "objectID": "102",
                    },
                ]
            }
        ).encode("utf-8")
        reddit_offtopic = json.dumps(
            {
                "data": {
                    "children": [
                        {
                            "data": {
                                "title": "Weekly Career Advice and Resume Roast Thread",
                                "permalink": "/r/Python/comments/career1/weekly_career/",
                                "ups": 450,
                                "num_comments": 120,
                                "stickied": False,
                                "over_18": False,
                            }
                        }
                    ]
                }
            }
        ).encode("utf-8")
        arxiv_offtopic = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>http://arxiv.org/abs/2612.99999v1</id>
            <title>Biped Humanoid Locomotion via Reinforcement Learning</title>
            <summary>Control policy optimization for walking bipedal robot actuators.</summary>
            <published>2026-12-06T08:00:00Z</published>
            <link rel="alternate" type="text/html" href="http://arxiv.org/abs/2612.99999v1" />
            <category term="cs.AI" />
          </entry>
        </feed>"""

        def offtopic_mock(url: str, _timeout: float) -> bytes:
            if "hn.algolia.com" in url:
                return hn_offtopic
            if "reddit.com/r/Python/hot.json" in url:
                return reddit_offtopic
            if "export.arxiv.org" in url:
                return arxiv_offtopic
            raise urllib.error.URLError("feed unavailable")

        res = research_market_trends(offline=False, limit=10, http_get=offtopic_mock, sleeper=lambda _s: None)
        self.assertGreaterEqual(res["filtered_zero_trend"], 3)
        returned_titles = " ".join(c["title"].lower() for c in res["candidates"])
        signal_titles = " ".join(s.title.lower() for s in res["signals"])
        for banned in ("sourdough", "career advice", "biped humanoid"):
            self.assertNotIn(banned, returned_titles)
            self.assertNotIn(banned, signal_titles)
        self.assertIn("circuit breaker", returned_titles)

    def test_non_numeric_engagement_and_reddit_fallback_resilience(self) -> None:
        # Direct scorer resilience against non-numeric, bool, NaN, and inf values
        for bad_val in ("not_an_int", "", None, False, float("nan"), float("inf")):
            scored = score_trend_candidate({"title": "Python SQLite WAL Queue", "points": bad_val})
            self.assertTrue(scored["is_zero_trend"])
            self.assertEqual(scored["scaled_score"], 0)

        # Feed resilience: bad 'ups' in r/Python JSON does not abort r/Python .rss fallback or r/LocalLLaMA
        bad_python_json = json.dumps(
            {
                "data": {
                    "children": [
                        {
                            "data": {
                                "title": "Corrupt engagement Python post",
                                "permalink": "/r/Python/comments/bad1/corrupt/",
                                "ups": "bad",
                                "num_comments": "not_int",
                                "stickied": False,
                                "over_18": False,
                            }
                        }
                    ]
                }
            }
        ).encode("utf-8")
        python_rss_fallback = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>SQLite WAL Transactional Outbox Relay in Python</title>
            <link rel="alternate" href="https://www.reddit.com/r/Python/comments/rss1/sqlite_outbox/" />
            <content type="html">Reliable outbox relay pattern using SQLite WAL in Python.</content>
            <updated>2026-12-06T08:00:00Z</updated>
          </entry>
        </feed>"""
        localllama_json = json.dumps(
            {
                "data": {
                    "children": [
                        {
                            "data": {
                                "title": "MCP stdio JSON-RPC Guardrails for Local LLM Agents",
                                "selftext": "Circuit breaker and schema validation for local LLM tools.",
                                "permalink": "/r/LocalLLaMA/comments/llama1/mcp_guard/",
                                "ups": 210,
                                "num_comments": 40,
                                "stickied": False,
                                "over_18": False,
                            }
                        }
                    ]
                }
            }
        ).encode("utf-8")

        def malformed_reddit_mock(url: str, _timeout: float) -> bytes:
            if "reddit.com/r/Python/hot.json" in url:
                return bad_python_json
            if "reddit.com/r/Python/hot.rss" in url:
                return python_rss_fallback
            if "reddit.com/r/LocalLLaMA/hot.json" in url:
                return localllama_json
            raise urllib.error.URLError("other feeds offline")

        res = research_market_trends(offline=False, limit=12, http_get=malformed_reddit_mock, sleeper=lambda _s: None)
        sources = {s.source for s in res["signals"]}
        titles_joined = " ".join(s.title.lower() for s in res["signals"])
        self.assertIn("reddit_rss", sources)
        self.assertIn("reddit_json", sources)
        self.assertIn("outbox relay", titles_joined)
        self.assertIn("mcp stdio", titles_joined)
        self.assertNotIn("corrupt engagement", titles_joined)

    def test_storefront_port_and_userinfo_urls_sanitized_in_trend_and_composer(self) -> None:
        bypass_urls = (
            "https://whop.com:443/faultless-ai/",
            "https://user@whop.com/faultless-ai/",
            "https://KO-FI.COM:443/faultless",
        )
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp) / "ws",
                environ={
                    "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
                    "CANONICAL_BASE_URL": "https://nuwansaratharusha.github.io/kofi-devto-autopilot",
                },
            )
            for idx, bad_url in enumerate(bypass_urls):
                cand = score_trend_candidate(
                    {
                        "title": "Python MCP Circuit Breaker",
                        "points": 200,
                        "source_url": bad_url,
                    }
                )
                self.assertEqual(cand["source_url"], "https://docs.python.org/3/", bad_url)

                sig = TopicSignal(
                    pillar="pillar_a",
                    blueprint_key="pillar_a_canary_shadow_scoring",
                    title=f"Canary Shadow Scoring Test {idx}",
                    source="trend_research",
                    source_url=bad_url,
                    score=320,
                    tags=["python", "ai"],
                    summary="Validating storefront port and userinfo sanitization in composer.",
                ).with_defaults("2026-12-06T00:00:00Z")
                draft = compose_article(sig, cfg, series_day=31 + idx)
                self.assertNotIn(bad_url, draft.markdown_body)
                self.assertIn("https://docs.python.org/3/", draft.markdown_body)
                _verified, rep = verify_article(draft, config=cfg)
                self.assertTrue(rep.passed, f"{bad_url} failed verify_article: {rep.lint_errors}")
                self.assertTrue(1 <= rep.storefront_link_count <= 2)

    def test_blueprint_override_without_pillar_syncs_pillar_fit(self) -> None:
        no_b_fit = score_trend_candidate(
            {
                "title": "Circuit breaker and LLM failover",
                "blueprint_key": "pillar_b_sqlite_wal_queue",
                "points": 100,
                "comments": 20,
            }
        )
        self.assertEqual(no_b_fit["pillar"], "pillar_b")
        self.assertEqual(no_b_fit["blueprint_key"], "pillar_b_sqlite_wal_queue")
        self.assertEqual(no_b_fit["pillar_fit"], 0.0)
        self.assertEqual(no_b_fit["composite_score"], 0.0)
        self.assertTrue(no_b_fit["is_zero_trend"])

        with_b_fit = score_trend_candidate(
            {
                "title": "SQLite circuit breaker and LLM failover",
                "blueprint_key": "pillar_b_sqlite_wal_queue",
                "points": 100,
                "comments": 20,
            }
        )
        self.assertEqual(with_b_fit["pillar"], "pillar_b")
        self.assertEqual(with_b_fit["blueprint_key"], "pillar_b_sqlite_wal_queue")
        self.assertFalse(with_b_fit["is_zero_trend"])
        self.assertTrue(0.0 < with_b_fit["pillar_fit"] < 0.6)
        self.assertEqual(
            with_b_fit["composite_score"],
            round(with_b_fit["trend_velocity"] * with_b_fit["pillar_fit"], 4),
        )

    def test_blueprint_aligned_titles_and_all_seeds_pass_without_tags(self) -> None:
        blueprint_titles = (
            ("Prompt Caching and Content-Addressed Deduplication", "pillar_a"),
            ("Optimistic Locking and Saga Pattern for Workflows", "pillar_b"),
            ("Offline Entitlement License Tokens With Revocation", "pillar_c"),
            ("Two-Phase Escrow Hold Capture Ledger Pattern", "pillar_c"),
            ("Largest-Remainder Tiered Revenue Split Algorithm", "pillar_c"),
            ("Canary Shadow Evaluation for Regression Detection", "pillar_a"),
            ("Minute-Bucket Telemetry Rollup With Bounded Disk Retention", "pillar_b"),
        )
        for title, expected_pillar in blueprint_titles:
            scored = score_trend_candidate({"title": title, "points": 120, "comments": 20})
            self.assertFalse(scored["is_zero_trend"], title)
            self.assertEqual(scored["pillar"], expected_pillar, title)
            self.assertTrue(270 <= scored["scaled_score"] <= 400, (title, scored["scaled_score"]))

        # All 30 DETERMINISTIC_PILLAR_SEEDS (including pillar_a_canary_shadow_scoring) & 9 OFFLINE_PILLAR_TREND_SEEDS pass without tags
        for seed in DETERMINISTIC_PILLAR_SEEDS:
            scored_seed = score_trend_candidate(
                {
                    "title": seed.title,
                    "summary": seed.summary,
                    "points": 120,
                    "comments": 20,
                }
            )
            self.assertFalse(scored_seed["is_zero_trend"], seed.blueprint_key)
            self.assertTrue(270 <= scored_seed["scaled_score"] <= 400, seed.blueprint_key)

        for offline_seed in OFFLINE_PILLAR_TREND_SEEDS:
            scored_offline = score_trend_candidate(
                {
                    "title": offline_seed["title"],
                    "summary": offline_seed["summary"],
                    "points": 120,
                    "comments": 20,
                }
            )
            self.assertFalse(scored_offline["is_zero_trend"], offline_seed["blueprint_key"])
            self.assertTrue(270 <= scored_offline["scaled_score"] <= 400, offline_seed["blueprint_key"])

    def test_single_weak_tech_word_and_devto_python_tag_bypass_rejected(self) -> None:
        weak_bypasses = (
            {"title": "Best RAG Doll Sewing Pattern With Hold Stitch", "points": 9000, "comments": 500},
            {"title": "How to Drain Pasta Water Using an API Timer", "points": 9000, "comments": 500},
            {"title": "Corporate Finance FX Billing Excel API", "points": 9000, "comments": 500},
            {"title": "Real Estate Lease Hold Python Script", "points": 9000, "comments": 500},
            {
                "title": "Corporate Finance FX Billing Strategy",
                "summary": "Includes Python API spreadsheet export",
                "points": 9000,
                "comments": 500,
            },
            {"title": "Best Sourdough Bread Recipe", "tags": ["python"], "points": 9000, "comments": 500},
        )
        for item in weak_bypasses:
            scored = score_trend_candidate(item)
            self.assertTrue(scored["is_zero_trend"], item["title"])
            self.assertEqual(scored["pillar_fit"], 0.0, item["title"])
            self.assertEqual(scored["scaled_score"], 0, item["title"])

        # DEV.to ?tag=python lifestyle/finance posts must not leak via author tag_list
        devto_payload = json.dumps(
            [
                {
                    "title": "My Morning Coffee Routine and Desk Setup",
                    "url": "https://dev.to/alice/coffee-setup",
                    "public_reactions_count": 900,
                    "comments_count": 120,
                    "description": "Brewing espresso",
                    "tag_list": ["python", "beginners"],
                    "user": {"username": "alice"},
                },
                {
                    "title": "Corporate Finance FX Billing and Payment Terms Guide",
                    "url": "https://dev.to/bob/fx-billing-terms",
                    "public_reactions_count": 900,
                    "comments_count": 120,
                    "description": "Payment terms",
                    "tag_list": ["python", "finance", "sql", "architecture"],
                    "user": {"username": "bob"},
                },
            ]
        ).encode("utf-8")

        def devto_only_mock(url: str, _timeout: float) -> bytes:
            if "dev.to/api/articles" in url:
                return devto_payload
            raise urllib.error.URLError("feed offline")

        res = research_market_trends(offline=False, http_get=devto_only_mock, sleeper=lambda _s: None)
        devto_leaks = [c for c in res["candidates"] if c["source"] == "devto_trending"]
        self.assertEqual(devto_leaks, [])
        self.assertGreaterEqual(res["filtered_zero_trend"], 2)

        # Genuine short/medium developer titles still score cleanly
        for dev_title in (
            "MCP stdio timeout guard",
            "HMAC webhook replay nonce",
            "Async Python LLM Circuit Breaker",
            "FastAPI SQLite WAL Backpressure",
            "Hybrid RAG Retrieval Pipeline With BM25 and Embeddings",
        ):
            scored_dev = score_trend_candidate({"title": dev_title, "points": 120, "comments": 20})
            self.assertFalse(scored_dev["is_zero_trend"], dev_title)
            self.assertTrue(270 <= scored_dev["scaled_score"] <= 400, (dev_title, scored_dev["scaled_score"]))

    def test_two_tier_disjoint_evidence_and_profile_coverage_invariant(self) -> None:
        self.assertTrue(
            _STRONG_DEV_ANCHORS.isdisjoint(_SUPPORTING_DEV_TERMS),
            f"Tier A and Tier B overlap: {_STRONG_DEV_ANCHORS & _SUPPORTING_DEV_TERMS}",
        )
        # Preserve pillar_b exclusion required by test_blueprint_override_without_pillar_syncs_pillar_fit
        for forbidden_b in ("circuit breaker", "llm", "failover"):
            self.assertNotIn(forbidden_b, PILLAR_TREND_PROFILES["pillar_b"]["keywords"])

        # Every Tier A anchor must clear admission and yield pillar_fit > 0.0
        for anchor in sorted(_STRONG_DEV_ANCHORS):
            title = f"Complete {anchor} overview and guide"
            scored = score_trend_candidate({"title": title, "points": 180, "comments": 30})
            self.assertFalse(scored["is_zero_trend"], f"Tier A anchor rejected: {anchor}")
            self.assertGreater(scored["pillar_fit"], 0.0, f"Tier A anchor uncovered in profiles: {anchor}")
            self.assertTrue(270 <= scored["scaled_score"] <= 400, (anchor, scored["scaled_score"]))

        # No standalone Tier B term may pass the admission gate alone
        for term in sorted(_SUPPORTING_DEV_TERMS):
            title = f"Complete {term} overview and guide"
            scored = score_trend_candidate({"title": title, "points": 9000, "comments": 500})
            self.assertTrue(scored["is_zero_trend"], f"Standalone Tier B term leaked: {term}")
            self.assertEqual(scored["pillar_fit"], 0.0, term)
            self.assertEqual(scored["scaled_score"], 0, term)

    def test_domain_applied_ai_python_posts_pass_and_homonym_traps_rejected(self) -> None:
        genuine_domain_applied_titles = (
            "Building an LLM Agent Tool Router for Excel Spreadsheet Extraction",
            "Building an LLM Agent for Payroll and Tax Return JSON Schema Validation",
            "Python FastAPI Microservice for Mortgage Rate Limiter",
            "Zero-Hallucination LLM Structured Output for Bookkeeping CSVs",
            "RAG Pipeline for Real Estate Property Vector Search",
            "OpenAI Tool Calling for Spreadsheet Formula Auditing",
            "Automating Bookkeeping Invoice Reconciliation with Double-Entry Ledgers",
            "Token Budget Failover for Multi-Provider Corporate Finance Agent",
            "Dual-Key Secret Rotation and Circuit Breakers for Excel Add-in APIs",
            "FastAPI and SQLite WAL Queue for Stripe Webhook Billing Reconciliation",
            "Python Asyncio Circuit Breaker for Financial Ledger Webhooks",
        )
        for title in genuine_domain_applied_titles:
            scored = score_trend_candidate({"title": title, "points": 150, "comments": 30})
            self.assertFalse(scored["is_zero_trend"], f"Genuine domain-applied title blocked: {title}")
            self.assertGreater(scored["pillar_fit"], 0.0, title)
            self.assertTrue(270 <= scored["scaled_score"] <= 400, (title, scored["scaled_score"]))

        homonym_and_offtopic_traps = (
            "Social Security Entitlement Benefits Guide",
            "Fruit Rollup Homemade Snack Recipe",
            "Canary Islands Vacation Travel Guide",
            "Backyard Sandbox Building Guide for Toddlers",
            "The Twilight Saga Movie Marathon Guide",
            "Passport Revocation and Renewal Process",
            "DUI Sobriety Checkpoint Locations Tonight",
            "Consumer Watchdog Group Annual Report",
            "Interstate 429 Toll Road AI Camera Controversy",
            "Marine Boat Bulkhead Waterproofing Guide",
            "Two-Phase Electric Motor Wiring Guide",
            "NYSE Stock Market Circuit Breaker Trading Halt Rules",
            "Wal-Mart Q4 Corporate Finance Earnings Report",
            "Claude Monet Water Lilies Exhibition",
            "Driver License Verification DMV Portal",
            "Best Multi-Currency Travel Card for Europe",
            "Eyebrow Threading Salon Booking Guide",
            "Flock of Sheep Grazing Management Guide",
            "Sleep Deprivation Hallucinations Study",
            "IRS Audit Log Retention Rules",
            "Marital Reconciliation Counseling Guide",
            "YouTube Revenue Split Creator Changes",
            "Electrical Breaker Panel Wiring Safety",
            "Cross-Border FX Settlement Rules for Corporates",
        )
        for trap in homonym_and_offtopic_traps:
            scored = score_trend_candidate({"title": trap, "points": 9000, "comments": 500})
            self.assertTrue(scored["is_zero_trend"], f"Homonym/off-topic trap leaked: {trap}")
            self.assertEqual(scored["pillar_fit"], 0.0, trap)
            self.assertEqual(scored["scaled_score"], 0, trap)

        # Confirm end-to-end live HN feed selects genuine AI/Excel posts and drops homonym traps
        hn_mixed = json.dumps(
            {
                "hits": [
                    {
                        "title": "Social Security Entitlement Benefits Guide",
                        "url": "https://example.org/benefits",
                        "points": 900,
                        "num_comments": 120,
                        "objectID": "401",
                    },
                    {
                        "title": "Fruit Rollup Homemade Snack Recipe",
                        "url": "https://example.org/rollup",
                        "points": 850,
                        "num_comments": 95,
                        "objectID": "402",
                    },
                    {
                        "title": "Building an LLM Agent Tool Router for Excel Spreadsheet Extraction",
                        "url": "https://engineering.example.org/excel-router",
                        "points": 320,
                        "num_comments": 64,
                        "objectID": "403",
                    },
                    {
                        "title": "Token Budget Failover for Multi-Provider Corporate Finance Agent",
                        "url": "https://engineering.example.org/corp-fin-agent",
                        "points": 280,
                        "num_comments": 48,
                        "objectID": "404",
                    },
                ]
            }
        ).encode("utf-8")

        def mixed_hn_mock(url: str, _timeout: float) -> bytes:
            if "hn.algolia.com" in url:
                return hn_mixed
            raise urllib.error.URLError("other feeds offline")

        res = research_market_trends(offline=False, limit=10, http_get=mixed_hn_mock, sleeper=lambda _s: None)
        live_titles = [c["title"] for c in res["candidates"] if c["source"] == "hn_algolia"]
        self.assertEqual(
            sorted(live_titles),
            [
                "Building an LLM Agent Tool Router for Excel Spreadsheet Extraction",
                "Token Budget Failover for Multi-Provider Corporate Finance Agent",
            ],
        )


if __name__ == "__main__":
    unittest.main()
