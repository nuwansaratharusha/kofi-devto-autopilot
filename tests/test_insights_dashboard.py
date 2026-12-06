"""End-to-end unit & HTTP integration tests for the Faultless AI × Cloudflare Insights Dashboard."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from autopilot import cmd_run_daily, create_dashboard_handler
from engine.blogger_client import (
    build_blogger_payload,
    build_blogger_series_html,
    format_blogger_series_title,
)
from engine.config import AppConfig
from engine.dashboard import build_insights_payload, write_static_dashboard
from engine.db import PipelineDatabase
from engine.models import ArticleRecord, TopicSignal, compute_topic_fingerprint
from engine.pinterest_client import build_pinterest_pin_copy
from engine.rich_syndicator import build_substack_rss_xml
from engine.seo_geo import (
    build_article_seo_geo_payload,
    render_llms_full_txt,
    render_llms_txt,
    render_robots_txt,
    render_sitemap_xml,
)


def _request_json(
    url: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    raw = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = dict(headers or {})
    if raw is not None and "Content-Type" not in hdrs:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url=url, data=raw, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        try:
            payload = json.loads(err.read().decode("utf-8") or "{}")
        finally:
            err.close()
        return int(err.code), payload


class TestInsightsDashboardEndToEnd(unittest.TestCase):
    def test_insights_payload_static_mirror_csrf_and_live_action_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", ws / "products")
            cfg = AppConfig.load(
                ws,
                environ={
                    "BRAND_NAME": "Faultless AI",
                    "AUTHOR_NAME": "Tharusha Nuwansara",
                    "WHOP_COMPANY_ID": "biz_Af4z3lgivbct7t",
                    "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
                    "WHOP_IMPULSE_CHECKOUT_URL": "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/",
                    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                    "DEVTO_API_KEY": "",
                    "WHOP_API_KEY": "",
                    "PATREON_CREATOR_ACCESS_TOKEN": "",
                },
            )

            daily1 = cmd_run_daily(cfg, date_str="2026-11-18", offline=True, as_json=False)
            daily2 = cmd_run_daily(cfg, date_str="2026-11-19", offline=True, as_json=False)
            slug1 = daily1["article"]["slug"]
            slug2 = daily2["article"]["slug"]
            self.assertNotEqual(slug1, slug2)

            # Verify all 5 page-wise static mirrors were written by build_static_site
            static_dash = cfg.site_dir / "dashboard.html"
            self.assertTrue(static_dash.is_file())
            self.assertLess(static_dash.stat().st_size, 110_000)
            static_text = static_dash.read_text(encoding="utf-8")
            static_no_scripts = re.sub(r"<script.*?</script>", "", static_text, flags=re.DOTALL)
            self.assertNotIn("`", static_no_scripts)
            self.assertNotIn("ko-fi.com", static_no_scripts.lower())
            self.assertNotIn("Nas.io", static_no_scripts)
            self.assertIn("Cinzel", static_text)
            self.assertIn("Gilda+Display", static_text)
            self.assertIn('id="cf-main-svg"', static_text)
            self.assertIn('content="noindex, nofollow"', static_text)
            self.assertIn('href="./style.css"', static_text)
            self.assertTrue((cfg.site_dir / "style.css").is_file())
            # Overview static file must ONLY contain page-overview (not page-curriculum)
            self.assertIn('id="page-overview"', static_text)
            self.assertNotIn('id="page-curriculum"', static_text)

            for p_key, p_file in (
                ("platforms", "dashboard-platforms.html"),
                ("actions", "dashboard-actions.html"),
                ("revenue", "dashboard-revenue.html"),
                ("curriculum", "dashboard-curriculum.html"),
            ):
                sp = cfg.site_dir / p_file
                self.assertTrue(sp.is_file(), f"Missing static page {p_file}")
                self.assertLess(sp.stat().st_size, 110_000)
                stxt = sp.read_text(encoding="utf-8")
                self.assertIn('content="noindex, nofollow"', stxt)
                self.assertIn(f'id="page-{p_key}"', stxt)
                self.assertIn(f'data-nav-page="{p_key}" aria-current="page"', stxt)
                self.assertNotIn("`", re.sub(r"<script.*?</script>", "", stxt, flags=re.DOTALL))

            # Boot localhost dashboard server and test all 5 page routes, /api/insights, CSRF & /api/actions/*
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for route_path, expected_page in (
                    ("/", "overview"),
                    ("/platforms", "platforms"),
                    ("/actions", "actions"),
                    ("/revenue", "revenue"),
                    ("/curriculum", "curriculum"),
                ):
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}{route_path}", timeout=5) as r_html:
                        live_html = r_html.read().decode("utf-8")
                    self.assertIn("Sync All Platforms", live_html)
                    self.assertIn("LIVE TELEMETRY", live_html)
                    self.assertIn(f'data-active-page="{expected_page}"', live_html)
                    self.assertIn(f'data-nav-page="{expected_page}" aria-current="page"', live_html)
                    self.assertIn(f'id="page-{expected_page}" class="cf-page-view" data-page-view="{expected_page}">', live_html)

                st_ins, ins0 = _request_json(f"http://127.0.0.1:{port}/api/insights")
                self.assertEqual(st_ins, 200)
                self.assertEqual(ins0["kpis"]["verified_articles"], 2)
                days_seq = [c["series_day"] for c in ins0["timeseries"]["curriculum"]]
                self.assertEqual(days_seq, [1, 2])

                # CSRF checks: missing X-Autopilot-Client or cross-origin Origin must return 403
                st_no_hdr, _ = _request_json(
                    f"http://127.0.0.1:{port}/api/actions/sync",
                    method="POST",
                    body={},
                )
                self.assertEqual(st_no_hdr, 403)

                st_bad_origin, _ = _request_json(
                    f"http://127.0.0.1:{port}/api/actions/sync",
                    method="POST",
                    body={},
                    headers={
                        "X-Autopilot-Client": "dashboard",
                        "Origin": "https://attacker.example",
                    },
                )
                self.assertEqual(st_bad_origin, 403)

                # Reject boolean-as-int (`isinstance(True, int)`) on /api/actions/log-metric
                st_bool, err_bool = _request_json(
                    f"http://127.0.0.1:{port}/api/actions/log-metric",
                    method="POST",
                    body={"slug": slug1, "channel": "medium", "views": True},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(st_bool, 400)
                self.assertFalse(err_bool["ok"])

                # Log Medium views, claps & publication (`The Repo`) via /api/actions/log-metric
                st_med, res_med = _request_json(
                    f"http://127.0.0.1:{port}/api/actions/log-metric",
                    method="POST",
                    body={
                        "slug": slug1,
                        "channel": "medium",
                        "views": 185,
                        "clicks": 24,
                        "medium_url": "https://medium.com/the-repo/day-01-test",
                        "medium_publication": "The Repo",
                        "medium_status": "published_live",
                    },
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(st_med, 200)
                self.assertTrue(res_med["ok"])
                self.assertEqual(res_med["insights"]["kpis"]["total_views"], 185)
                self.assertEqual(res_med["insights"]["kpis"]["medium_live"], 1)

                # Log a $6.00 Code Pack order via /api/actions/log-order
                st_ord, res_ord = _request_json(
                    f"http://127.0.0.1:{port}/api/actions/log-order",
                    method="POST",
                    body={
                        "storefront": "whop",
                        "order_id": "pay_impulse_test_01",
                        "gross_usd": "6.00",
                        "utm_source": "medium",
                        "sku": "complete-18day-python-reliability-code-pack",
                        "slug": slug1,
                    },
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(st_ord, 200)
                self.assertTrue(res_ord["ok"])
                self.assertGreater(res_ord["insights"]["kpis"]["net_usd"], 5.0)
                self.assertEqual(res_ord["insights"]["kpis"]["paid_orders"], 1)
                self.assertEqual(res_ord["insights"]["kpis"]["daily_target_usd"], 1.0)
                self.assertGreater(res_ord["insights"]["daily_budget"]["runway"]["days_funded"], 5.0)

                # Verify /api/daily-target JSON endpoint
                st_dt, res_dt = _request_json(f"http://127.0.0.1:{port}/api/daily-target")
                self.assertEqual(st_dt, 200)
                self.assertEqual(res_dt["target_usd"], 1.0)
                self.assertEqual(res_dt["cutoff_label"], "3:30 PM Asia/Colombo")

                # Trigger /api/actions/sync and confirm snapshot & articles stay intact
                st_sync, res_sync = _request_json(
                    f"http://127.0.0.1:{port}/api/actions/sync",
                    method="POST",
                    body={},
                    headers={"X-Autopilot-Client": "dashboard"},
                )
                self.assertEqual(st_sync, 200)
                self.assertTrue(res_sync["ok"])
                db_check = PipelineDatabase(cfg.db_path)
                snaps = db_check.list_metric_snapshots(limit_days=7)
                self.assertTrue(any(s["channel"] == "all" and s["views"] >= 185 for s in snaps))

                # Re-saving article with medium_url=None must preserve stored medium_url & medium_publication
                art1 = db_check.get_article(slug1)
                assert art1 is not None
                self.assertEqual(art1.medium_publication, "The Repo")
                art1.medium_url = None
                art1.medium_publication = None
                preserved = db_check.save_article(art1)
                self.assertEqual(preserved.medium_publication, "The Repo")
                self.assertEqual(preserved.medium_url, "https://medium.com/the-repo/day-01-test")
            finally:
                server.shutdown()
                server.server_close()

    def test_static_dashboard_scaling_at_65_articles_under_110kb_and_ledger_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws65"
            shutil.copytree(PROJECT_ROOT / "products", ws / "products")
            cfg = AppConfig.load(
                ws,
                environ={
                    "BRAND_NAME": "Faultless AI",
                    "AUTHOR_NAME": "Tharusha Nuwansara",
                    "WHOP_COMPANY_ID": "biz_Af4z3lgivbct7t",
                    "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
                    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                },
            )
            db = PipelineDatabase(cfg.db_path)
            pillars = ("pillar_a", "pillar_b", "pillar_c")
            signals: list[TopicSignal] = []
            articles: list[ArticleRecord] = []
            for day in range(1, 66):
                p = pillars[(day - 1) % 3]
                slug = f"reliability-pattern-day-{day:02d}"
                fp = compute_topic_fingerprint(p, slug)
                signals.append(
                    TopicSignal(
                        pillar=p,
                        title=f"Pattern {day:02d} Reliability",
                        source="offline_trend_seed",
                        source_url=f"https://example.org/{slug}",
                        score=280,
                        tags=["python", "reliability"],
                        summary="Deterministic reliability pattern.",
                        blueprint_key="pillar_a_circuit_breaker",
                        fingerprint=fp,
                        discovered_at="2026-12-01T00:00:00Z",
                    )
                )
                title_txt = (
                    f"Zero-Dependency `Retry` Guardrail Day {day:02d}"
                    if day == 65
                    else f"Zero-Dependency Guardrail Pattern Day {day:02d}"
                )
                articles.append(
                    ArticleRecord(
                        slug=slug,
                        signal_fingerprint=fp,
                        pillar=p,
                        scheduled_slot="2026-12-01T13:00:00Z",
                        title=title_txt,
                        subtitle=f"Stdlib `python3 -I` benchmark for day {day:02d}",
                        tags=["python", "ai", "reliability"],
                        canonical_url=f"{cfg.canonical_base_url}/posts/{slug}/",
                        markdown_body="## Pattern\n\nDeterministic benchmark details.\n",
                        word_count=810,
                        status="published_live",
                        verification={"code_blocks_tested": 2, "total_duration_ms": 42.5},
                        devto_article_id=1000 + day if day % 2 == 0 else None,
                        devto_url=f"https://dev.to/tharushanuwansara/{slug}" if day % 2 == 0 else None,
                        published_mode="live",
                        created_at="2026-12-01T00:00:00Z",
                        updated_at="2026-12-01T00:00:00Z",
                        series_day=day,
                        whop_post_id=f"whop_{day}" if day % 3 == 0 else None,
                        patreon_post_id=f"pat_{day}" if day % 4 == 0 else None,
                        patreon_url=f"https://www.patreon.com/posts/{day}" if day % 4 == 0 else None,
                        medium_url=f"https://medium.com/@nuwansarat/{slug}" if day % 5 == 0 else None,
                        medium_publication="The Repo" if day % 5 == 0 else None,
                        substack_url=f"https://faultlessai.substack.com/p/{slug}" if day % 2 == 1 else None,
                    )
                )
            db.upsert_signals(signals)
            for art in articles:
                db.save_article(art)

            # Mid-build ordering check: root files missing yet -> ROOT FILES PENDING (no crash/false error)
            pre_insights = build_insights_payload(cfg, db=db)
            self.assertIsNone(pre_insights["seo_geo"]["audit_passed"])
            self.assertEqual(pre_insights["seo_geo"]["status_label"], "ROOT FILES PENDING")

            # Write root SEO/GEO files & run write_static_dashboard
            cfg.site_dir.mkdir(parents=True, exist_ok=True)
            (cfg.site_dir / "robots.txt").write_text(render_robots_txt(cfg.canonical_base_url), encoding="utf-8")
            (cfg.site_dir / "llms.txt").write_text(render_llms_txt(articles, cfg.canonical_base_url), encoding="utf-8")
            (cfg.site_dir / "llms-full.txt").write_text(render_llms_full_txt(articles, cfg.canonical_base_url), encoding="utf-8")
            (cfg.site_dir / "sitemap.xml").write_text(render_sitemap_xml(articles, cfg.canonical_base_url), encoding="utf-8")
            (cfg.site_dir / "articles.json").write_text(
                json.dumps({"canonical_base_url": cfg.canonical_base_url, "count": 65}),
                encoding="utf-8",
            )

            write_static_dashboard(cfg, db=db)

            for fname in (
                "dashboard.html",
                "dashboard-platforms.html",
                "dashboard-actions.html",
                "dashboard-revenue.html",
                "dashboard-curriculum.html",
            ):
                fp_html = cfg.site_dir / fname
                self.assertTrue(fp_html.is_file(), f"Missing {fname}")
                sz = fp_html.stat().st_size
                self.assertLess(sz, 110_000, f"{fname} exceeded 110 KB ({sz} bytes)")
                raw_txt = fp_html.read_text(encoding="utf-8")
                no_scripts = re.sub(r"<script.*?</script>", "", raw_txt, flags=re.DOTALL)
                self.assertNotIn("`", no_scripts, f"Raw backtick leaked outside <script> in {fname}")

            ov_html = (cfg.site_dir / "dashboard.html").read_text(encoding="utf-8")
            self.assertIn("SEO &amp; GEO Health", ov_html)
            self.assertIn("Dev/AI Trend &amp; Listing Readiness", ov_html)
            self.assertIn("AI Crawlers: 9/9", ov_html)
            self.assertIn("JSON-LD Schemas: 4/4", ov_html)
            self.assertIn("Fault-Tolerant AI &amp; API Guardrails", ov_html)
            self.assertIn("Zero-Cost Backend, SQLite WAL Queues &amp; Cron Automation", ov_html)
            self.assertIn("Idempotent Webhooks &amp; Double-Entry Ledger Teardowns", ov_html)
            for drift_term in ("AI Business", "AI Finance", "AI Marketing", "AI Economics"):
                self.assertNotIn(drift_term, ov_html)

            cur_html = (cfg.site_dir / "dashboard-curriculum.html").read_text(encoding="utf-8")
            ssr_cards = re.findall(r'data-ledger-card="1"', cur_html)
            self.assertEqual(len(ssr_cards), 16)
            self.assertIn('id="cf-ledger-list"', cur_html)
            self.assertIn('data-total-count="65"', cur_html)
            self.assertIn("65 Verified Total", cur_html)
            for flt in ("pillar_a", "pillar_b", "pillar_c", "missing_substack", "missing_medium", "missing_patreon"):
                self.assertIn(f'data-ledger-filter="{flt}"', cur_html)

            ledger_path = cfg.site_dir / "curriculum_ledger.json"
            self.assertTrue(ledger_path.is_file())
            ledger_obj = json.loads(ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(ledger_obj["count"], 65)
            self.assertEqual(len(ledger_obj["articles"]), 65)
            self.assertEqual([a["series_day"] for a in ledger_obj["articles"]], list(range(1, 66)))
            self.assertEqual(ledger_obj["articles"][0]["series_denominator"], 30)
            self.assertEqual(ledger_obj["articles"][30]["series_denominator"], 60)
            self.assertEqual(ledger_obj["articles"][60]["series_denominator"], 90)
            self.assertNotIn("html_body", ledger_obj["articles"][0])
            self.assertNotIn("`", ledger_obj["articles"][64]["title"])

            server = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                st_l, res_l = _request_json(f"http://127.0.0.1:{port}/site/curriculum_ledger.json")
                self.assertEqual(st_l, 200)
                self.assertEqual(res_l["count"], 65)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/site/dashboard.js", timeout=5) as js_resp:
                    js_txt = js_resp.read().decode("utf-8")
                self.assertIn("curriculum_ledger.json", js_txt)
                self.assertIn("hydrateFromCurriculumLedgerJson", js_txt)
            finally:
                server.shutdown()
                server.server_close()

    def test_m4_day31_edge_cleanups_across_seo_rss_pinterest_and_blogger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws_d31"
            cfg = AppConfig.load(ws, environ={"BRAND_NAME": "Faultless AI"})
            art2 = ArticleRecord(
                slug="day-02-sqlite-wal",
                signal_fingerprint="fp02",
                pillar="pillar_b",
                scheduled_slot="2026-11-19T13:00:00Z",
                title="SQLite WAL Queues",
                subtitle="Deterministic SQLite WAL dispatch",
                tags=["python", "sqlite"],
                canonical_url=f"{cfg.canonical_base_url}/posts/day-02-sqlite-wal/",
                markdown_body="## SQLite WAL\n\nBody copy.\n",
                word_count=800,
                status="published_live",
                verification={"code_blocks_tested": 2, "total_duration_ms": 30.0},
                series_day=2,
            )
            art31 = ArticleRecord(
                slug="day-31-mcp-guardrails",
                signal_fingerprint="fp31",
                pillar="pillar_a",
                scheduled_slot="2026-12-18T13:00:00Z",
                title="MCP JSON-RPC Guardrails",
                subtitle="Deterministic MCP stdio sandboxing",
                tags=["python", "ai", "mcp"],
                canonical_url=f"{cfg.canonical_base_url}/posts/day-31-mcp-guardrails/",
                markdown_body="## MCP Guardrails\n\nBody copy.\n",
                word_count=850,
                status="published_live",
                verification={"code_blocks_tested": 2, "total_duration_ms": 35.0},
                series_day=31,
            )

            seo2 = build_article_seo_geo_payload(art2, [art2, art31], cfg.canonical_base_url, cover_url="")
            seo31 = build_article_seo_geo_payload(art31, [art2, art31], cfg.canonical_base_url, cover_url="")
            self.assertTrue(str(seo2["json_ld_blocks"][0]["image"]).endswith("/art_plates/day02.jpg"))
            self.assertTrue(str(seo31["json_ld_blocks"][0]["image"]).endswith("/art_plates/day31.svg"))

            rss_xml = build_substack_rss_xml([art2, art31], cfg)
            self.assertIn('art_plates/day02.jpg" type="image/jpeg"', rss_xml)
            self.assertIn('art_plates/day31.svg" type="image/svg+xml"', rss_xml)

            pin2 = build_pinterest_pin_copy(art2, cfg)
            pin31 = build_pinterest_pin_copy(art31, cfg)
            self.assertIn("Day 2 of 30", pin2["alt_text"])
            self.assertIn("Day 31 of 60", pin31["alt_text"])

            blg_payload31, blg_html31 = build_blogger_payload(art31, cfg, series_articles=[art2, art31])
            self.assertTrue(blg_payload31["title"].startswith("[Day 31/60] "))
            self.assertIn("Day 31/60:", blg_html31)
            self.assertIn("Day 31 of 60", blg_html31)
            self.assertIn("Browse All 60 Days", blg_html31)
            self.assertNotIn("/30", blg_html31)
            self.assertNotIn("of 30", blg_html31)

            blg_payload2, blg_html2 = build_blogger_payload(art2, cfg, series_articles=[art2])
            self.assertTrue(blg_payload2["title"].startswith("[Day 2/30] "))
            self.assertIn("Day 2 of 30", blg_html2)
            self.assertEqual(format_blogger_series_title(art31, total_days=30), "[Day 31/30] MCP JSON-RPC Guardrails")
            explicit_html = build_blogger_series_html(art31, cfg, total_days=30)
            self.assertIn("Day 31 of 30", explicit_html)


if __name__ == "__main__":
    unittest.main()
