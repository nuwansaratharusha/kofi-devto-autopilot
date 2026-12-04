"""Tests for SQLite WAL state ledger deduplication and zero-key trend harvester."""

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

from engine.composer import compose_article
from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.experiment import compute_content_velocity_insights
from engine.harvester import (
    fetch_devto_trending_signals,
    fetch_github_trending_signals,
    fetch_hn_signals,
    fetch_pypi_rss_signals,
    harvest_signals,
)
from engine.models import ArticleRecord, TopicSignal
from engine.verifier import verify_article


class TestDatabaseAndHarvester(unittest.TestCase):
    def test_signal_deduplication_and_mon_wed_fri_pillar_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = PipelineDatabase(Path(tmp) / "pipeline.db")
            seeds = harvest_signals(offline=True)
            self.assertGreaterEqual(len(seeds), 9)

            inserted_first = db.upsert_signals(seeds)
            inserted_second = db.upsert_signals(seeds)
            self.assertEqual(inserted_first, len(seeds))
            self.assertEqual(inserted_second, 0, "Duplicate fingerprints must be ignored idempotently")

            batch = db.select_unused_signals(limit=3)
            self.assertEqual([s.pillar for s in batch], ["pillar_a", "pillar_b", "pillar_c"])

            # Mark first pillar_a signal used and ensure next pick rotates cleanly
            db.mark_signal_used(batch[0].fingerprint)
            next_pillar_a = db.select_unused_signals(limit=1, pillar_filter="pillar_a")
            self.assertEqual(len(next_pillar_a), 1)
            self.assertNotEqual(next_pillar_a[0].fingerprint, batch[0].fingerprint)

    def test_article_upsert_preserves_remote_devto_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = PipelineDatabase(Path(tmp) / "pipeline.db")
            sig = TopicSignal(
                pillar="pillar_a",
                blueprint_key="pillar_a_circuit_breaker_json",
                title="Test Signal",
                source="seed",
                source_url="https://docs.python.org/3/",
                score=100,
                tags=["python"],
                summary="summary",
            ).with_defaults("2026-01-01T00:00:00Z")
            db.upsert_signals([sig])

            art = ArticleRecord(
                slug="test-slug",
                signal_fingerprint=sig.fingerprint,
                pillar="pillar_a",
                scheduled_slot="Mon 18:30 Asia/Colombo",
                title="Initial Title",
                subtitle="Initial Subtitle",
                tags=["python"],
                canonical_url="https://tharushanuwansara.github.io/posts/test-slug/",
                markdown_body="body v1",
                word_count=800,
                status="staged_draft",
                devto_article_id=987654,
                devto_url="https://dev.to/tharusha/test-slug",
            )
            db.save_article(art)

            # Subsequent local re-save with devto_article_id=None must preserve 987654
            art_update = ArticleRecord(
                slug="test-slug",
                signal_fingerprint=sig.fingerprint,
                pillar="pillar_a",
                scheduled_slot="Mon 18:30 Asia/Colombo",
                title="Updated Title",
                subtitle="Initial Subtitle",
                tags=["python"],
                canonical_url="https://tharushanuwansara.github.io/posts/test-slug/",
                markdown_body="body v2",
                word_count=820,
                status="staged_draft",
            )
            saved = db.save_article(art_update)
            self.assertEqual(saved.devto_article_id, 987654)
            self.assertEqual(saved.title, "Updated Title")

    def test_harvester_parses_mock_feeds_and_survives_network_outage(self) -> None:
        hn_json = json.dumps(
            {
                "hits": [
                    {
                        "title": "Show HN: High-throughput SQLite WAL job queue in Python",
                        "url": "https://github.com/org/sqlite-wal-demo",
                        "points": 180,
                        "objectID": "4001",
                    }
                ]
            }
        ).encode("utf-8")
        gh_json = json.dumps(
            {
                "items": [
                    {
                        "full_name": "acme/webhook-hmac-guard",
                        "description": "Idempotent webhook replay protection",
                        "html_url": "https://github.com/acme/webhook-hmac-guard",
                        "stargazers_count": 95,
                    }
                ]
            }
        ).encode("utf-8")
        rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>sqlite-retry-helper 1.2.0</title>
            <link>https://pypi.org/project/sqlite-retry-helper/</link>
            <description>Lightweight sqlite retry queue utility</description>
          </item>
        </channel></rss>"""

        self.assertEqual(len(fetch_hn_signals(http_get=lambda _u, _t: hn_json, sleeper=lambda _s: None)), 1)
        self.assertEqual(
            len(fetch_github_trending_signals(http_get=lambda _u, _t: gh_json, sleeper=lambda _s: None)), 1
        )
        self.assertEqual(
            len(fetch_pypi_rss_signals(http_get=lambda _u, _t: rss_xml, sleeper=lambda _s: None)), 1
        )

        # Total network failure must fall back cleanly to deterministic pillar seeds
        def failing_get(_url: str, _timeout: float) -> bytes:
            raise urllib.error.URLError("offline")

        fallback = harvest_signals(offline=False, http_get=failing_get, sleeper=lambda _s: None)
        self.assertGreaterEqual(len(fallback), 9)

    def test_devto_trending_harvester_velocity_analytics_and_three_new_ai_blueprints(self) -> None:
        devto_mock = json.dumps(
            [
                {
                    "title": "What to do when users create multiple accounts to abuse your AI",
                    "description": "Stopping Sybil free-tier scripts against LLM APIs",
                    "url": "https://dev.to/otherdev/multi-account-ai-abuse-123",
                    "public_reactions_count": 77,
                    "comments_count": 112,
                    "tag_list": ["ai", "security", "webdev"],
                    "user": {"username": "otherdev"},
                },
                {
                    "title": "A Minimal WebMCP Demo: Typed, Tested, and Driven by an Agent",
                    "description": "JSON-RPC MCP tool sandboxing for coding agents",
                    "url": "https://dev.to/agentbuilder/minimal-webmcp-demo-456",
                    "public_reactions_count": 35,
                    "comments_count": 20,
                    "tag_list": ["ai", "mcp", "agents"],
                    "user": {"username": "agentbuilder"},
                },
                {
                    "title": "What SQLite does when two processes write at once",
                    "description": "Concurrent agent writes in SQLite WAL",
                    "url": "https://dev.to/dbeng/sqlite-two-processes-789",
                    "public_reactions_count": 18,
                    "comments_count": 9,
                    "tag_list": ["sqlite", "python"],
                    "user": {"username": "dbeng"},
                },
                {
                    "title": "Atomic Token-Bucket API Rate Limiting in SQLite WAL",
                    "description": "Self-authored article must be skipped",
                    "url": "https://dev.to/tharushanuwansara/atomic-token-bucket-4mgc",
                    "public_reactions_count": 20,
                    "comments_count": 0,
                    "tag_list": ["python"],
                    "user": {"username": "tharushanuwansara"},
                },
            ]
        ).encode("utf-8")

        live_trends = fetch_devto_trending_signals(http_get=lambda _u, _t: devto_mock, sleeper=lambda _s: None)
        self.assertEqual(len(live_trends), 3)
        self.assertTrue(all(s.score >= 272 for s in live_trends))
        bp_keys = {s.blueprint_key for s in live_trends}
        self.assertEqual(
            bp_keys,
            {"pillar_c_ai_api_abuse_guard", "pillar_a_mcp_stdio_guard", "pillar_b_multi_agent_sqlite_wal"},
        )

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            cfg = AppConfig.load(
                ws,
                environ={
                    "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
                    "CANONICAL_BASE_URL": "https://nuwansaratharusha.github.io/kofi-devto-autopilot",
                },
            )
            db = PipelineDatabase(cfg.db_path)
            seeds = harvest_signals(offline=True)
            db.upsert_signals(seeds)
            boost_res = db.boost_or_upsert_trending_signals(live_trends, demote_low_ctr_tags=("fintech",))
            self.assertEqual(boost_res["inserted"], 3)
            self.assertGreaterEqual(boost_res["demoted_static"], 1)

            picked = db.select_unused_signals(limit=3, prefer_trending=True)
            self.assertEqual(len(picked), 3)
            self.assertTrue(all(p.source == "devto_trending" for p in picked))

            # Verify all 3 new AI/MCP/Agent blueprints pass isolated python3 -I sandbox execution!
            for idx, sig in enumerate(picked, start=1):
                draft = compose_article(sig, cfg, series_day=idx)
                verified, rep = verify_article(draft, config=cfg)
                self.assertTrue(rep.passed, f"{sig.blueprint_key} failed: {rep.lint_errors}")
                saved = db.save_article(verified)
                db.mark_signal_used(sig.fingerprint)
                db.upsert_channel_metrics(slug=saved.slug, channel="devto", views=30 * idx, clicks=3 * idx)

            vel = compute_content_velocity_insights(db, as_of="2026-12-04")
            self.assertGreaterEqual(len(vel["top_performing_tags"]), 2)
            self.assertIn(vel["top_performing_tags"][0]["tag"], {"sqlite", "ai"})


if __name__ == "__main__":
    unittest.main()
