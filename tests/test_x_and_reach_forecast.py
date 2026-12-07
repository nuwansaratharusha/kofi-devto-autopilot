"""Unit & integration tests for first-class X (x.com) channel support & 24h reach forecast engine."""

from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import autopilot
from autopilot import main as autopilot_main
from engine.config import DEFAULT_X_PROFILE_URL, AppConfig
from engine.daily_budget import COLOMBO_TZ, compute_daily_budget_status, persist_daily_budget_checkpoint
from engine.dashboard import build_insights_payload, render_insights_dashboard_html, write_static_dashboard
from engine.db import PipelineDatabase
from engine.distribution_packets import build_article_distribution_packets
from engine.experiment import build_experiment_report, normalize_utm_channel
from engine.growth_radar import generate_daily_growth_radar
from engine.models import VALID_CHANNELS, ArticleRecord, StoreOrderRecord, TopicSignal
from engine.reach_forecast import compute_24h_reach_forecast
from engine.rich_syndicator import build_syndication_studio_html, build_x_thread_copy


def _seed_article(
    db: PipelineDatabase,
    cfg: AppConfig,
    day: int = 1,
    slug: str = "",
    *,
    devto_id: int | None = 1001,
    whop_id: str | None = "post_whop_1",
    patreon_id: str | None = "pt_1",
    substack_url: str | None = "https://faultlessai.substack.com/p/day-01",
    medium_url: str | None = "https://medium.com/@nuwansarat/day-01",
) -> ArticleRecord:
    art = _make_article(
        cfg,
        day,
        slug=slug,
        devto_id=devto_id,
        whop_id=whop_id,
        patreon_id=patreon_id,
        substack_url=substack_url,
        medium_url=medium_url,
    )
    sig = TopicSignal(
        pillar=art.pillar,
        title=art.title,
        source="hn_algolia",
        source_url="https://news.ycombinator.com/item?id=1",
        score=300,
        tags=list(art.tags),
        summary=art.subtitle,
        blueprint_key="pillar_a_circuit_breaker",
        fingerprint=art.signal_fingerprint,
        discovered_at="2026-11-18T08:00:00Z",
    )
    db.upsert_signals([sig])
    db.save_article(art)
    return art


def _make_article(
    cfg: AppConfig,
    day: int = 1,
    slug: str = "",
    *,
    devto_id: int | None = 1001,
    whop_id: str | None = "post_whop_1",
    patreon_id: str | None = "pt_1",
    substack_url: str | None = "https://faultlessai.substack.com/p/day-01",
    medium_url: str | None = "https://medium.com/@nuwansarat/day-01",
) -> ArticleRecord:
    eff_slug = slug or f"day-{day:02d}-zero-dependency-python-sqlite-wal-reliability-check"
    return ArticleRecord(
        slug=eff_slug,
        signal_fingerprint=f"fp_{day:02d}_{eff_slug[:12]}",
        pillar=("pillar_a", "pillar_b", "pillar_c")[(day - 1) % 3],
        scheduled_slot="Mon",
        title=f"Zero-Dependency Python Reliability Pattern #{day}",
        subtitle="Deterministic stdlib guardrails with zero pip dependencies and integer-cent accounting.",
        tags=["python", "sqlite", "ai", "reliability"],
        canonical_url=f"{cfg.canonical_base_url}/posts/{eff_slug}/",
        markdown_body="## Benchmark\n\n```python\nassert True\n```\n",
        word_count=920,
        status="published_live",
        verification={"code_blocks_tested": 3, "total_duration_ms": 14.5},
        devto_article_id=devto_id,
        devto_url=f"https://dev.to/tharushanuwansara/{eff_slug}" if devto_id else None,
        whop_post_id=whop_id,
        patreon_post_id=patreon_id,
        substack_url=substack_url,
        medium_url=medium_url,
        series_day=day,
        created_at="2026-11-18T09:00:00Z",
    )


class XChannelAndReachForecastTests(unittest.TestCase):
    def _make_cfg(self, tmp: str, extra_env: dict[str, str] | None = None) -> AppConfig:
        env = {
            "BRAND_NAME": "Faultless AI",
            "AUTHOR_NAME": "Tharusha Nuwansara",
            "TIMEZONE": "Asia/Colombo",
            "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
            "WHOP_IMPULSE_CHECKOUT_URL": "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/",
            "WHOP_MICRO_CHECKOUT_URL": "https://whop.com/checkout/plan_CAcJaGu00Zr9N/",
            "WHOP_FREE_CHECKOUT_URL": "https://whop.com/checkout/plan_rNDWoO6bujfMk/",
            "PATREON_URL": "https://www.patreon.com/NuwansaraT",
            "DAILY_BUDGET_START_ISO": "2026-12-06T15:30:00+05:30",
        }
        if extra_env:
            env.update(extra_env)
        return AppConfig.load(Path(tmp), environ=env)

    def test_x_channel_models_config_utm_and_experiment_report(self) -> None:
        self.assertIn("x", VALID_CHANNELS)
        for alias in ("x", "twitter", "x.com", "twitter.com", "x_thread", "x_post", " X.COM "):
            self.assertEqual(normalize_utm_channel(alias), "x")

        with tempfile.TemporaryDirectory() as tmp:
            cfg_default = self._make_cfg(tmp + "/def")
            self.assertEqual(cfg_default.x_profile_url, DEFAULT_X_PROFILE_URL)

            cfg_handle = self._make_cfg(tmp + "/h", {"X_PROFILE_URL": "@faultlessai"})
            self.assertEqual(cfg_handle.x_profile_url, "https://x.com/faultlessai")

            db = PipelineDatabase(cfg_handle.db_path)
            art = _seed_article(db, cfg_handle, 1)
            rec = db.upsert_channel_metrics(slug=art.slug, channel="x", views=64, clicks=3, reactions=5, comments=1)
            self.assertEqual(rec.channel, "x")
            self.assertEqual(rec.views, 64)

            db.upsert_store_orders(
                [
                    StoreOrderRecord(
                        storefront="whop",
                        order_id="pay_x_attr_1",
                        sku="daily-dispatch-supporter-tip",
                        gross_cents=200,
                        fee_cents=41,
                        net_cents=159,
                        utm_source="x_thread",
                        utm_medium="x_thread",
                        utm_campaign="day01",
                        attributed_slug=art.slug[:24],
                        created_at="2026-12-06T16:00:00+05:30",
                    )
                ]
            )
            rep = build_experiment_report(db, cfg_handle, as_of="2026-12-06")
            self.assertIn("x", rep["channels"])
            x_rep = rep["channels"]["x"]
            self.assertEqual(x_rep["views"], 64)
            self.assertEqual(x_rep["clicks"], 3)
            self.assertEqual(x_rep["paid_orders"], 1)
            self.assertEqual(x_rep["net_usd"], 1.59)
            self.assertEqual(rep["diagnostics"]["channel_readiness"]["x"]["missing_env_keys"], [])

    def test_x_thread_copy_long_slug_zero_hashtags_and_studio_buttons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_cfg(tmp)
            long_slug = "content-addressed-sqlite-wal-caching-for-deterministic-tool-embedding-deduplication-17c709"
            art = _make_article(cfg, 25, slug=long_slug)
            art.title = "Hash #Python #AI Guardrails `with backticks`"
            art.subtitle = "Zero #pip deps & `SQLite WAL` concurrency with deterministic tests."

            x_pkt = build_x_thread_copy(art, cfg)
            for key in ("single_post", "thread_post_1", "thread_post_2"):
                txt = x_pkt[key]
                self.assertLessEqual(len(txt), 280, f"{key} len={len(txt)}")
                self.assertNotIn("#", txt, f"{key} had hashtag")
                self.assertNotIn("`", txt, f"{key} had raw backtick")
            self.assertIn("utm_source=x", x_pkt["thread_post_2"])
            self.assertIn(art.canonical_url, x_pkt["thread_post_1"])
            self.assertIn("https://faultlessai.whop.site/article/", x_pkt["whop_thread_post_1"])
            self.assertLessEqual(len(x_pkt["whop_thread_post_1"]), 280)
            self.assertLessEqual(len(x_pkt["whop_single_post"]), 280)
            self.assertNotIn("#", x_pkt["whop_thread"])
            self.assertNotIn("`", x_pkt["whop_thread"])

            packets = build_article_distribution_packets(art, cfg, cfg.canonical_base_url)
            self.assertEqual(
                set(packets["channels"].keys()),
                {"canonical_web_hub", "whop_forum", "devto", "substack", "patreon", "medium", "x"},
            )
            self.assertLessEqual(packets["channels"]["x"]["storefront_links"], 2)
            self.assertEqual(packets["channels"]["x"]["hashtag_count"], 0)

            studio_html = build_syndication_studio_html([art], cfg)
            self.assertIn("Copy X Thread (whop.site)", studio_html)
            self.assertIn("1-Click Copy X Thread", studio_html)
            self.assertIn("Copy X Single Post", studio_html)
            self.assertIn("Copy Rich Patreon Body", studio_html)
            self.assertIn("substack_feed.xml", studio_html)
            self.assertIn('"x_thread"', studio_html)
            self.assertIn('"x_whop_thread"', studio_html)

    def test_reach_forecast_empty_db_bounds_and_scaling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_cfg(tmp + "/empty")
            db = PipelineDatabase(cfg.db_path)
            now_c1 = datetime(2026, 12, 6, 18, 0, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            rf_empty = compute_24h_reach_forecast(db, cfg, now_utc=now_c1)
            self.assertEqual(rf_empty["observed_baseline"]["verified_articles"], 0)
            self.assertEqual(rf_empty["totals"]["impressions"], {"conservative": 0, "base": 0, "upside": 0})
            self.assertEqual(rf_empty["totals"]["clicks"], {"conservative": 0, "base": 0, "upside": 0})
            self.assertEqual(rf_empty["totals"]["new_followers"], {"conservative": 0, "base": 0, "upside": 0})
            self.assertEqual(rf_empty["conversion_math"]["hit_1usd_probability_pct"]["base"], 0.0)

            # Populate articles + metrics and verify monotonic scaling & bounds
            for d in range(1, 6):
                art = _seed_article(db, cfg, d)
                db.upsert_channel_metrics(slug=art.slug, channel="devto", views=20, clicks=1)
            rf_full_21h = compute_24h_reach_forecast(db, cfg, now_utc=now_c1)
            late_c1 = datetime(2026, 12, 7, 13, 30, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)  # 2h remaining
            rf_2h = compute_24h_reach_forecast(db, cfg, now_utc=late_c1)

            for rf in (rf_full_21h, rf_2h):
                for ch in rf["channels"]:
                    for metric_key in ("impressions", "clicks", "new_followers"):
                        b = ch[metric_key]
                        self.assertLessEqual(0, b["conservative"])
                        self.assertLessEqual(b["conservative"], b["base"])
                        self.assertLessEqual(b["base"], b["upside"])
                for metric_key in ("impressions", "clicks", "new_followers"):
                    tot = rf["totals"][metric_key]
                    self.assertLessEqual(tot["conservative"], tot["base"])
                    self.assertLessEqual(tot["base"], tot["upside"])
                prob = rf["conversion_math"]["hit_1usd_probability_pct"]
                self.assertLessEqual(prob["conservative"], prob["base"])
                self.assertLessEqual(prob["base"], prob["upside"])

            self.assertGreater(rf_full_21h["totals"]["impressions"]["base"], rf_2h["totals"]["impressions"]["base"])
            self.assertGreater(rf_full_21h["hours_remaining"], rf_2h["hours_remaining"])

            # Pure 2-arg compute_daily_budget_status signature remains intact
            st_2arg = compute_daily_budget_status([], cfg, now_utc=now_c1)
            self.assertEqual(st_2arg["active_cycle"]["cycle_num"], 1)

            # persist_daily_budget_checkpoint attaches reach_forecast
            chk = persist_daily_budget_checkpoint(db, cfg, now_utc=now_c1)
            self.assertIn("reach_forecast", chk)
            saved = json.loads(Path(chk["state_path"]).read_text(encoding="utf-8"))
            self.assertIn("reach_forecast", saved)

    def test_cli_check_daily_target_dashboard_and_radar_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_cfg(tmp)
            db = PipelineDatabase(cfg.db_path)
            for d in range(1, 5):
                art = _seed_article(db, cfg, d)
                db.upsert_channel_metrics(slug=art.slug, channel="devto", views=25, clicks=1)

            with mock.patch.object(autopilot.AppConfig, "load", return_value=cfg):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = autopilot_main(["check-daily-target", "--json"])
                self.assertEqual(rc, 0)
                parsed = json.loads(buf.getvalue())
                self.assertIn("reach_forecast", parsed)
                self.assertEqual(len(parsed["reach_forecast"]["channels"]), 7)

            radar_res = generate_daily_growth_radar(db, cfg, as_of_date="2026-12-06", offline=True)
            self.assertIn("reach_forecast", radar_res)
            radar_html = Path(radar_res["radar_html"]).read_text(encoding="utf-8")
            self.assertIn("https://x.com/compose/post", radar_html)
            self.assertIn("Copy X 2-Post Thread", radar_html)
            self.assertIn("24h Reach", radar_html)

            insights = build_insights_payload(cfg, db=db)
            self.assertIn("reach_forecast", insights)
            self.assertEqual(insights["trends_and_listing"]["listing_readiness"]["configured_channels"], 7)
            self.assertIn("x", [p["key"] for p in insights["platforms"]])

            write_static_dashboard(cfg, db=db)
            for fn in (
                "dashboard.html",
                "dashboard-platforms.html",
                "dashboard-actions.html",
                "dashboard-revenue.html",
                "dashboard-curriculum.html",
            ):
                p = cfg.site_dir / fn
                self.assertTrue(p.is_file())
                self.assertLess(p.stat().st_size, 110_000)
                no_scripts = re.sub(r"<script.*?</script>", "", p.read_text(encoding="utf-8"), flags=re.DOTALL)
                self.assertNotIn("`", no_scripts, f"Raw backtick in {fn}")

            self.assertIn("reach-forecast-band", (cfg.site_dir / "dashboard.html").read_text(encoding="utf-8"))
            self.assertIn("platforms-reach-forecast", (cfg.site_dir / "dashboard-platforms.html").read_text(encoding="utf-8"))
            self.assertIn('<option value="x">', (cfg.site_dir / "dashboard-actions.html").read_text(encoding="utf-8"))
            self.assertIn("revenue-reach-forecast", (cfg.site_dir / "dashboard-revenue.html").read_text(encoding="utf-8"))

            # Validate sidecar prompts and zero-wildcard grants
            for sc_name in ("kofi-content-autopilot", "faultless-daily-1usd-target"):
                sc_path = Path.home() / ".gemini" / "config" / "sidecars" / sc_name / "sidecar.json"
                sc = json.loads(sc_path.read_text(encoding="utf-8"))
                self.assertIn("CRON_TZ=Asia/Colombo", sc["args"][0])
                self.assertTrue(all("*" not in g for g in sc["agent_permissions"]["access_grants"]))
                self.assertIn("reach_forecast", sc["args"][-1])
                self.assertIn("1-Click Copy X Thread", sc["args"][-1])


if __name__ == "__main__":
    unittest.main()
