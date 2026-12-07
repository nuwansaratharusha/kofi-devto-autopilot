"""Unit & CLI tests for the always-on Market Analysis, Trend Research & SEO/GEO pulse engine."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from autopilot import cmd_build_site, main as autopilot_main
from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.market_pulse import run_market_seo_pulse
from engine.models import ArticleRecord, StoreOrderRecord, TopicSignal


def _seed_verified_article(db: PipelineDatabase, cfg: AppConfig, day: int, pillar: str) -> ArticleRecord:
    slug = f"day-{day:02d}-{pillar}-sqlite-wal-reliability-benchmark"
    sig = TopicSignal(
        pillar=pillar,
        title=f"Zero-Dep Reliability Pattern {day}",
        source="hn_algolia",
        source_url="https://news.ycombinator.com/item?id=100",
        score=280,
        tags=["python", "sqlite", "ai", "reliability"],
        summary="Deterministic stdlib guardrails.",
        blueprint_key="pillar_a_circuit_breaker_json",
        fingerprint=f"fp_pulse_{day:02d}",
        discovered_at="2026-11-18T08:00:00Z",
    )
    db.upsert_signals([sig])
    art = ArticleRecord(
        slug=slug,
        signal_fingerprint=sig.fingerprint,
        pillar=pillar,
        scheduled_slot="Mon",
        title=f"Zero-Dep Reliability Pattern {day}",
        subtitle="Deterministic Python 3.11+ benchmark with zero pip packages.",
        tags=["python", "sqlite", "ai", "reliability"],
        canonical_url=f"{cfg.canonical_base_url}/posts/{slug}/",
        markdown_body="## Benchmark\n\nVerified stdlib benchmark prose for production systems.\n\n```python\nassert 1 + 1 == 2\n```\n",
        word_count=850,
        status="published_live",
        verification={"code_blocks_tested": 2, "total_duration_ms": 11.2},
        devto_article_id=5000 + day,
        devto_url=f"https://dev.to/faultlessai/{slug}",
        whop_post_id=f"post_{day}",
        patreon_post_id=f"pt_{day}",
        substack_url=f"https://faultlessai.substack.com/p/{slug}",
        series_day=day,
        created_at="2026-11-18T09:00:00Z",
    )
    return db.save_article(art)


class MarketPulseTests(unittest.TestCase):
    def _make_cfg(self, tmp: str) -> AppConfig:
        tmp_path = Path(tmp)
        tmp_path.mkdir(parents=True, exist_ok=True)
        real_products = Path(__file__).resolve().parent.parent / "products"
        target_products = tmp_path / "products"
        if not target_products.exists():
            target_products.symlink_to(real_products)
        return AppConfig.load(
            tmp_path,
            environ={
                "BRAND_NAME": "Faultless AI",
                "AUTHOR_NAME": "Tharusha Nuwansara",
                "TIMEZONE": "Asia/Colombo",
                "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
                "WHOP_IMPULSE_CHECKOUT_URL": "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/",
                "WHOP_MICRO_CHECKOUT_URL": "https://whop.com/checkout/plan_CAcJaGu00Zr9N/",
                "WHOP_FREE_CHECKOUT_URL": "https://whop.com/checkout/plan_rNDWoO6bujfMk/",
                "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                "DAILY_BUDGET_START_ISO": "2026-12-06T15:30:00+05:30",
            },
        )

    def test_market_seo_pulse_offline_self_heal_bottleneck_and_indexnow_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_cfg(tmp)
            db = PipelineDatabase(cfg.db_path)
            a1 = _seed_verified_article(db, cfg, 1, "pillar_a")
            a2 = _seed_verified_article(db, cfg, 2, "pillar_b")
            db.upsert_channel_metrics(slug=a1.slug, channel="devto", views=42, clicks=3, reactions=2, comments=1)
            db.upsert_channel_metrics(slug=a2.slug, channel="canonical_site", views=24, clicks=0)
            db.upsert_store_orders(
                [
                    StoreOrderRecord(
                        storefront="whop",
                        order_id="ord_pulse_1",
                        sku="whop-2usd-supporter-tip",
                        gross_cents=200,
                        fee_cents=41,
                        net_cents=159,
                        attributed_slug=a1.slug,
                        created_at="2026-12-07T01:00:00Z",
                    )
                ]
            )

            # First offline pulse triggers self-healing site build & generates reports
            res1 = run_market_seo_pulse(
                cfg,
                offline=True,
                rebuild_site_fn=lambda c: cmd_build_site(c, as_json=False),
            )
            self.assertTrue(res1["rebuilt_site"])
            self.assertTrue(res1["seo_geo"]["passed"])
            self.assertEqual(res1["verified_articles"], 2)
            self.assertIn(res1["market_analysis"]["winning_market_pillar"], {"pillar_a", "pillar_b", "pillar_c"})
            self.assertEqual(len(res1["market_analysis"]["high_view_zero_click_articles"]), 1)
            self.assertEqual(res1["market_analysis"]["high_view_zero_click_articles"][0]["slug"], a2.slug)
            self.assertEqual(len(res1["market_analysis"]["high_intent_clicked_articles"]), 1)
            self.assertTrue(Path(res1["report_json"]).is_file())
            self.assertTrue(Path(res1["report_md"]).is_file())

            # Mocked live IndexNow deduplication: 1st call submits, 2nd identical call hits unchanged_cached
            with (
                mock.patch("engine.market_pulse.research_market_trends") as m_trends,
                mock.patch("engine.market_pulse.generate_daily_growth_radar") as m_radar,
                mock.patch("engine.market_pulse.SubstackClient.sync_archive_metrics", return_value={"status": "synced"}),
                mock.patch("engine.market_pulse.submit_indexnow") as m_idx,
            ):
                m_trends.return_value = {"raw_count": 3, "candidates": [], "signals": []}
                m_radar.return_value = {"date": "2026-12-07", "radar_html": str(cfg.site_dir / "radar.html"), "live_threads": []}
                m_idx.return_value = {
                    "ok": True,
                    "status": "submitted",
                    "status_code": 200,
                    "submitted": 6,
                    "url_count": 6,
                    "key_location": f"{cfg.canonical_base_url}/key.txt",
                }
                live1 = run_market_seo_pulse(cfg, offline=False)
                self.assertEqual(live1["indexnow"]["status"], "submitted")
                self.assertEqual(m_idx.call_count, 1)

                live2 = run_market_seo_pulse(cfg, offline=False)
                self.assertEqual(live2["indexnow"]["status"], "unchanged_cached")

    def test_cli_pulse_market_seo_offline_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_cfg(tmp)
            db = PipelineDatabase(cfg.db_path)
            _seed_verified_article(db, cfg, 1, "pillar_a")
            cmd_build_site(cfg, as_json=False)
            buf = io.StringIO()
            with (
                mock.patch("autopilot.AppConfig.load", return_value=cfg),
                contextlib.redirect_stdout(buf),
            ):
                rc = autopilot_main(["pulse-market-seo", "--offline", "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertTrue(parsed["seo_geo"]["passed"])
            self.assertEqual(parsed["verified_articles"], 1)


if __name__ == "__main__":
    unittest.main()
