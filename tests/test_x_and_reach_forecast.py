"""Unit & integration tests for first-class X (x.com) channel support & 24h reach forecast engine."""

from __future__ import annotations

import contextlib
import http.client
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
from engine.growth_radar import RADAR_USER_AGENT, _parse_reddit_rss, discover_live_developer_threads, generate_daily_growth_radar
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
            self.assertEqual(len(radar_res["x_search_queries"]), 4)
            self.assertEqual(RADAR_USER_AGENT, "FaultlessAI-Radar/2.0 (+https://faultlessai.whop.site)")
            self.assertNotIn("kofi-devto-autopilot", RADAR_USER_AGENT)

            radar_html_path = Path(radar_res["radar_html"])
            radar_html = radar_html_path.read_text(encoding="utf-8")
            radar_md = Path(radar_res["radar_md"]).read_text(encoding="utf-8")
            self.assertLess(radar_html_path.stat().st_size, 110_000)
            radar_no_scripts = re.sub(r"<script.*?</script>", "", radar_html, flags=re.DOTALL)
            self.assertNotIn("`", radar_no_scripts, "Raw backtick outside <script> in radar.html")

            self.assertIn("https://x.com/compose/post", radar_html)
            self.assertIn("Copy X 2-Post Thread", radar_html)
            self.assertIn("24h Reach", radar_html)
            self.assertIn("1x/day flagship cadence", radar_html)
            self.assertIn("https://faultlessai.whop.site/", radar_md)
            self.assertIn("https://faultlessai.whop.site/", radar_html)
            for forbidden in ("3 new verified posts/day on autopilot", "$1 odds", "$1.00 hit probability", "hit probability"):
                self.assertNotIn(forbidden, radar_html.lower())
                self.assertNotIn(forbidden, radar_md.lower())

            for x_url in (
                "https://x.com/search?q=%22OpenAI%20bill%22&f=live",
                "https://x.com/search?q=%22MCP%20stdio%22&f=live",
                "https://x.com/search?q=%22HTTP%20429%22&f=live",
                "https://x.com/search?q=%22SQLite%20locked%22&f=live",
            ):
                self.assertIn(x_url.replace("&", "&amp;"), radar_html)
                self.assertIn(x_url, radar_md)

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

            # Validate sidecar prompts and zero-wildcard grants (when host sidecars exist)
            for sc_name in ("kofi-content-autopilot", "faultless-daily-1usd-target"):
                sc_path = Path.home() / ".gemini" / "config" / "sidecars" / sc_name / "sidecar.json"
                if not sc_path.is_file():
                    continue
                sc = json.loads(sc_path.read_text(encoding="utf-8"))
                self.assertIn("CRON_TZ=Asia/Colombo", sc["args"][0])
                self.assertTrue(all("*" not in g for g in sc["agent_permissions"]["access_grants"]))
                self.assertIn("reach_forecast", sc["args"][-1])
                self.assertIn("1-Click Copy X Thread", sc["args"][-1])

    def test_discover_live_developer_threads_multiplatform_balance_and_reddit_rss_fallback(self) -> None:
        atom_rss = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Securing local MCP stdio tool servers against runaway tool loops</title>
    <link href="https://www.reddit.com/r/LocalLLaMA/comments/abc123/mcp_stdio_guard/" />
  </entry>
</feed>"""

        def fake_fetcher(url: str, _timeout: float) -> object:
            if "hn.algolia.com" in url:
                return {
                    "hits": [
                        {"objectID": "9001", "title": "SQLite WAL BEGIN IMMEDIATE in Python workers", "points": 18, "num_comments": 4},
                        {"objectID": "9002", "title": "Handling HTTP 429 backoff without lockstep", "points": 12, "num_comments": 2},
                    ]
                }
            if "dev.to/api/articles" in url:
                return [
                    {
                        "url": "https://dev.to/other/high-score-1",
                        "title": "High reaction DEV.to post #1",
                        "public_reactions_count": 200,
                        "comments_count": 40,
                        "tag_list": ["python"],
                        "user": {"username": "someone_else"},
                        "organization": {},
                    },
                    {
                        "url": "https://dev.to/other/high-score-2",
                        "title": "High reaction DEV.to post #2",
                        "public_reactions_count": 150,
                        "comments_count": 30,
                        "tag_list": ["ai"],
                        "user": {"username": "another_dev"},
                        "organization": {},
                    },
                    {
                        "url": "https://dev.to/tharushanuwansara/own-post",
                        "title": "Own post must be filtered out",
                        "public_reactions_count": 999,
                        "comments_count": 99,
                        "tag_list": ["python"],
                        "user": {"username": "tharushanuwansara"},
                        "organization": {"slug": "faultlessai"},
                    },
                ]
            if "r/LocalLLaMA/hot.json" in url:
                raise OSError("403 Blocked")
            if "r/LocalLLaMA/hot.rss" in url:
                return atom_rss
            if "r/Python/hot.json" in url or "r/LLMDevs/hot.json" in url:
                return {"data": {"children": []}}
            if ".rss" in url:
                return ""
            return {}

        threads = discover_live_developer_threads(offline=False, fetcher=fake_fetcher, max_items=5)
        self.assertEqual(len(threads), 5)
        platforms = [t["platform"] for t in threads]
        self.assertTrue(any(p == "Hacker News" for p in platforms))
        self.assertTrue(any(p.startswith("DEV.to") for p in platforms))
        self.assertTrue(any(p == "Reddit r/LocalLLaMA" for p in platforms))
        urls = {t["url"] for t in threads}
        self.assertNotIn("https://dev.to/tharushanuwansara/own-post", urls)
        self.assertIn("https://www.reddit.com/r/LocalLLaMA/comments/abc123/mcp_stdio_guard/", urls)

    def test_discover_live_developer_threads_rejects_unsafe_url_schemes_and_sanitizes_outputs(self) -> None:
        unsafe_rss = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Unsafe RSS Link</title>
    <link href="javascript:alert(2)" />
  </entry>
  <entry>
    <title>Safe RSS Link</title>
    <link href="https://www.reddit.com/r/Python/comments/safe123/wal_locks/" />
  </entry>
</feed>"""

        def mixed_unsafe_fetcher(url: str, _timeout: float) -> object:
            if "hn.algolia.com" in url:
                return {"hits": [{"objectID": "12345", "title": "Valid HN story", "points": 10, "num_comments": 2}]}
            if "dev.to/api/articles" in url:
                return [
                    {
                        "url": "javascript:alert(document.domain)",
                        "title": "XSS DEV.to payload",
                        "public_reactions_count": 999,
                        "comments_count": 99,
                        "tag_list": ["python"],
                        "user": {"username": "attacker"},
                    },
                    {
                        "url": "data:text/html,<script>alert(1)</script>",
                        "title": "Data URI payload",
                        "public_reactions_count": 500,
                        "comments_count": 50,
                        "tag_list": ["ai"],
                        "user": {"username": "attacker2"},
                    },
                    {
                        "url": "vbscript:msgbox(1)",
                        "title": "VBScript URI payload",
                        "public_reactions_count": 400,
                        "comments_count": 40,
                        "tag_list": ["ai"],
                        "user": {"username": "attacker3"},
                    },
                    {
                        "url": "https://dev.to/valid_user/safe-stdlib-post",
                        "title": "Safe DEV.to post",
                        "public_reactions_count": 25,
                        "comments_count": 5,
                        "tag_list": ["python"],
                        "user": {"username": "valid_user"},
                    },
                ]
            if "r/Python/hot.json" in url:
                return {
                    "data": {
                        "children": [
                            {"data": {"permalink": "javascript:alert(9)", "title": "Unsafe Reddit JSON", "score": 100, "num_comments": 20}},
                            {"data": {"permalink": "//evil.com/phish", "title": "Protocol-relative phish", "score": 100, "num_comments": 20}},
                            {"data": {"permalink": "/r/Python/comments/ok1/valid/", "title": "Safe Reddit JSON", "score": 15, "num_comments": 3}},
                        ]
                    }
                }
            if "r/LocalLLaMA/hot.json" in url:
                raise OSError("403")
            if "r/LocalLLaMA/hot.rss" in url:
                return unsafe_rss
            if "r/LLMDevs/hot.json" in url:
                return {"data": {"children": []}}
            return {}

        threads = discover_live_developer_threads(offline=False, fetcher=mixed_unsafe_fetcher, max_items=8)
        self.assertGreaterEqual(len(threads), 3)
        for th in threads:
            self.assertTrue(th["url"].startswith(("https://", "http://")), f"Unsafe URL leaked: {th['url']}")
            self.assertNotIn("javascript:", th["url"].lower())
            self.assertNotIn("data:", th["url"].lower())
            self.assertNotIn("vbscript:", th["url"].lower())

        # All-unsafe feeds must fall back cleanly to offline defaults
        def only_unsafe_fetcher(url: str, _timeout: float) -> object:
            if "dev.to/api/articles" in url:
                return [{"url": "javascript:alert(1)", "title": "Bad", "user": {"username": "x"}}]
            if ".rss" in url:
                return '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Bad</title><link href="javascript:alert(2)"/></entry></feed>'
            return {}

        fallback = discover_live_developer_threads(offline=False, fetcher=only_unsafe_fetcher, max_items=5)
        self.assertEqual(len(fallback), 5)
        self.assertTrue(all(t["url"].startswith("https://") for t in fallback))

        # Render-time defense-in-depth if an upstream caller injects an unsafe URL
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_cfg(tmp)
            db = PipelineDatabase(cfg.db_path)
            _seed_article(db, cfg, 1)
            poisoned = [
                {
                    "platform": "DEV.to #python",
                    "title": "Injected thread",
                    "url": "javascript:alert(1)",
                    "points": 10,
                    "comments": 2,
                    "pillar": "pillar_a",
                }
            ]
            with mock.patch("engine.growth_radar.discover_live_developer_threads", return_value=poisoned):
                res = generate_daily_growth_radar(db, cfg, as_of_date="2026-12-08", offline=False)
            r_html = Path(res["radar_html"]).read_text(encoding="utf-8")
            r_md = Path(res["radar_md"]).read_text(encoding="utf-8")
            self.assertNotIn("javascript:", r_html.lower())
            self.assertNotIn("javascript:", r_md.lower())
            self.assertIn("Thread Link Unavailable", r_html)
            self.assertIn("(omitted: unsafe URL)", r_md)

    def test_discover_live_developer_threads_resilient_to_http_exceptions_and_malformed_json(self) -> None:
        # 1. http.client.IncompleteRead & BadStatusLine fall back cleanly to 5 defaults
        def incomplete_fetcher(url: str, _timeout: float) -> object:
            if "hn.algolia.com" in url:
                raise http.client.IncompleteRead(b"partial")
            raise http.client.BadStatusLine("HTTP/1.1 ???")

        threads_err = discover_live_developer_threads(offline=False, fetcher=incomplete_fetcher, max_items=5)
        self.assertEqual(len(threads_err), 5)
        self.assertTrue(all(t["url"].startswith("https://") for t in threads_err))

        # 2. Unexpected JSON container shapes and per-item bad types never raise AttributeError/TypeError/ValueError
        def malformed_shape_fetcher(url: str, _timeout: float) -> object:
            if "hn.algolia.com" in url:
                return {"hits": "not-a-list"}
            if "dev.to/api/articles" in url:
                return [
                    None,
                    "bad-str",
                    {
                        "url": "https://dev.to/ok/valid-post",
                        "title": "Valid DEV.to post after malformed entries",
                        "user": "str-user",
                        "organization": None,
                        "tag_list": "python",
                        "public_reactions_count": "NaN",
                        "comments_count": True,
                    },
                ]
            if "r/Python/hot.json" in url:
                return {"data": []}
            if "r/LocalLLaMA/hot.json" in url:
                return {"data": {"children": "bad-children"}}
            if "r/LLMDevs/hot.json" in url:
                return {"data": {"children": [None, {"data": "not-a-dict"}]}}
            return ""

        threads_shape = discover_live_developer_threads(offline=False, fetcher=malformed_shape_fetcher, max_items=5)
        self.assertGreaterEqual(len(threads_shape), 1)
        self.assertTrue(any(t["url"] == "https://dev.to/ok/valid-post" for t in threads_shape))
        valid_item = next(t for t in threads_shape if t["url"] == "https://dev.to/ok/valid-post")
        self.assertEqual(valid_item["points"], 0)
        self.assertEqual(valid_item["comments"], 0)

    def test_discover_live_threads_handles_json_infinity_and_multi_link_atom_entries(self) -> None:
        multi_link_atom = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Multi-link entry with unsafe self before safe alternate</title>
    <link rel="self" href="javascript:alert(1)" />
    <link rel="alternate" href="https://www.reddit.com/r/Python/comments/xyz/ok/" />
  </entry>
  <entry>
    <title>Multi-link entry preferring alternate over safe self</title>
    <link rel="self" href="https://www.reddit.com/r/Python/self.rss" />
    <link rel="alternate" href="https://www.reddit.com/r/Python/comments/alt123/preferred/" />
  </entry>
</feed>"""

        parsed_rss = _parse_reddit_rss(multi_link_atom, "Python")
        self.assertEqual(len(parsed_rss), 2)
        self.assertEqual(parsed_rss[0]["url"], "https://www.reddit.com/r/Python/comments/xyz/ok/")
        self.assertEqual(parsed_rss[1]["url"], "https://www.reddit.com/r/Python/comments/alt123/preferred/")

        def inf_and_rss_fetcher(url: str, _timeout: float) -> object:
            if "hn.algolia.com" in url:
                return json.loads(
                    '{"hits": [{"objectID": "777", "title": "JSON Infinity points test", "points": Infinity, "num_comments": -Infinity}]}'
                )
            if "dev.to/api/articles" in url:
                return [
                    {
                        "url": "https://dev.to/ok/nan-inf-post",
                        "title": "DEV.to float NaN and Inf metrics",
                        "public_reactions_count": float("inf"),
                        "comments_count": float("nan"),
                        "tag_list": ["python"],
                        "user": {"username": "other_dev"},
                    }
                ]
            if "r/Python/hot.json" in url:
                raise OSError("403 Blocked")
            if "r/Python/hot.rss" in url:
                return multi_link_atom
            return {}

        threads = discover_live_developer_threads(offline=False, fetcher=inf_and_rss_fetcher, max_items=8)
        urls = {t["url"]: t for t in threads}
        self.assertIn("https://news.ycombinator.com/item?id=777", urls)
        self.assertEqual(urls["https://news.ycombinator.com/item?id=777"]["points"], 0)
        self.assertEqual(urls["https://news.ycombinator.com/item?id=777"]["comments"], 0)
        self.assertIn("https://dev.to/ok/nan-inf-post", urls)
        self.assertEqual(urls["https://dev.to/ok/nan-inf-post"]["points"], 0)
        self.assertEqual(urls["https://dev.to/ok/nan-inf-post"]["comments"], 0)
        self.assertIn("https://www.reddit.com/r/Python/comments/xyz/ok/", urls)
        self.assertIn("https://www.reddit.com/r/Python/comments/alt123/preferred/", urls)


if __name__ == "__main__":
    unittest.main()
