"""Tests for Forem DEV.to client, static canonical HTML/RSS builder, exporters & localhost server."""

from __future__ import annotations

import io
import json
import os
import shutil

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
import urllib.error
import urllib.request

urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer
from pathlib import Path

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from autopilot import cmd_run_daily, cmd_run_pipeline, create_dashboard_handler, main as autopilot_main
from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.devto_client import DevtoClient, DevtoPublishError, HttpResult, sanitize_devto_tags
from engine.models import ArticleRecord, TopicSignal

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestPublishersAndCli(unittest.TestCase):
    def test_tag_sanitizer_enforces_forem_alphanumeric_and_four_tag_limit(self) -> None:
        tags = sanitize_devto_tags(["Python 3.14!", "Node.js", "C++", "SQL-WAL", "ExtraTagIgnored"])
        self.assertEqual(tags, ["python314", "nodejs", "cpp", "sqlwal"])

    def test_devto_client_refuses_unverified_and_handles_422_fallback_and_idempotent_put(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp),
                environ={"DEVTO_API_KEY": "forem_test_key", "PUBLISH_MODE": "draft"},
            )
            unverified = ArticleRecord(
                slug="unverified-post",
                signal_fingerprint="fp",
                pillar="pillar_a",
                scheduled_slot="Mon",
                title="Draft",
                subtitle="Sub",
                tags=["python"],
                canonical_url="https://tharushanuwansara.github.io/posts/unverified-post/",
                markdown_body="body",
                status="composed",
            )
            client_guard = DevtoClient(cfg)
            with self.assertRaises(DevtoPublishError):
                client_guard.stage_or_publish(unverified)

            # Verify 422 fallback -> POST 201 -> subsequent call uses PUT /api/articles/445566
            recorded_requests: list[tuple[str, str, dict]] = []
            responses = [
                HttpResult(status=422, headers={}, body=b'{"error":"unknown attribute ai_disclosure_level"}'),
                HttpResult(
                    status=201,
                    headers={},
                    body=b'{"id":445566,"url":"https://dev.to/tharusha/draft-445566","published":false}',
                ),
                HttpResult(
                    status=200,
                    headers={},
                    body=b'{"id":445566,"url":"https://dev.to/tharusha/draft-445566","published":false}',
                ),
            ]

            def fake_sender(req: urllib.request.Request, _timeout: float) -> HttpResult:
                body_dict = json.loads((req.data or b"{}").decode("utf-8"))
                recorded_requests.append((req.get_method(), req.full_url, body_dict))
                return responses.pop(0)

            verified = ArticleRecord(
                slug="verified-post",
                signal_fingerprint="fp",
                pillar="pillar_a",
                scheduled_slot="Mon",
                title="Verified Engineering Post",
                subtitle="Subtitle",
                tags=["python", "node.js"],
                canonical_url="https://tharushanuwansara.github.io/posts/verified-post/",
                markdown_body="Verified content",
                status="code_verified",
            )
            client = DevtoClient(cfg, sender=fake_sender, sleeper=lambda _s: None)
            res1 = client.stage_or_publish(verified)
            self.assertEqual(res1["status"], "staged_draft")
            self.assertEqual(res1["operation"], "created")
            self.assertTrue(res1["used_422_fallback"])
            self.assertEqual(verified.devto_article_id, 445566)
            self.assertFalse(recorded_requests[0][2]["article"]["published"])
            self.assertIn("ai_disclosure_level", recorded_requests[0][2]["article"])
            self.assertIn("main_image", recorded_requests[0][2]["article"])
            self.assertIn("/art_plates/day", recorded_requests[0][2]["article"]["main_image"])
            self.assertNotIn("ai_disclosure_level", recorded_requests[1][2]["article"])

            # Second push must perform idempotent PUT update rather than creating duplicate draft
            res2 = client.stage_or_publish(verified)
            self.assertEqual(res2["operation"], "updated")
            self.assertEqual(recorded_requests[2][0], "PUT")
            self.assertTrue(recorded_requests[2][1].endswith("/445566"))

            # Ordered curriculum articles must zero-pad `[Day NN/30]`, clear scrambled `series`, and embed ordered nav
            from engine.devto_client import build_devto_payload

            art_day1 = ArticleRecord(
                slug="day-01-breaker",
                signal_fingerprint="fp1",
                pillar="pillar_a",
                scheduled_slot="Mon",
                title="Circuit Breakers",
                subtitle="Sub 1",
                tags=["python"],
                canonical_url="https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/day-01-breaker/",
                markdown_body="Body 1",
                status="published_live",
                published_mode="live",
                devto_url="https://dev.to/tharushanuwansara/day-01-breaker",
                series_day=1,
            )
            art_day2 = ArticleRecord(
                slug="day-02-sqlite",
                signal_fingerprint="fp2",
                pillar="pillar_b",
                scheduled_slot="Wed",
                title="SQLite WAL Leases",
                subtitle="Sub 2",
                tags=["python", "sqlite"],
                canonical_url="https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/day-02-sqlite/",
                markdown_body="Body 2",
                status="code_verified",
                series_day=2,
            )
            ordered_payload = build_devto_payload(
                art_day2,
                publish_mode="live",
                series_articles=[art_day2, art_day1],
                impulse_checkout_url="https://whop.com/checkout/plan_impulse6/",
            )
            self.assertEqual(ordered_payload["article"]["title"], "SQLite WAL Leases")
            self.assertIsNone(ordered_payload["article"]["series"])
            body_out = ordered_payload["article"]["body_markdown"]
            self.assertTrue(body_out.startswith("Body 2"))
            self.assertLess(body_out.index("Day 01 — Circuit Breakers"), body_out.index("Day 02 — SQLite WAL Leases"))
            self.assertIn("plan_impulse6", body_out)

    def test_end_to_end_pipeline_site_rss_exports_and_localhost_dashboard_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", workspace / "products")
            cfg = AppConfig.load(
                workspace,
                environ={
                    "DEVTO_API_KEY": "",  # dry-run mode
                    "KOFI_PROFILE_URL": "https://ko-fi.com/tharushanuwansara",
                    "PRIMARY_STORE_URL": "https://ko-fi.com/tharushanuwansara/shop",
                    "MIRROR_STORE_URL": "https://polar.sh/tharushanuwansara",
                    "CANONICAL_BASE_URL": "https://tharushanuwansara.github.io/kofi-devto-autopilot",
                },
            )

            summary = cmd_run_pipeline(cfg, limit=2, push_draft=True, offline=True, as_json=False)
            self.assertEqual(summary["articles_verified_this_run"], 2)

            # Validate RSS 2.0 & Sitemap XML syntax
            rss_tree = ET.parse(cfg.site_dir / "feed.xml")
            self.assertEqual(len(rss_tree.findall("./channel/item")), 2)
            sitemap_tree = ET.parse(cfg.site_dir / "sitemap.xml")
            self.assertGreaterEqual(len(sitemap_tree.getroot()), 3)

            # Validate Microformats2 h-entry, Medium-clean <article> isolation, Bloomberg layout & JSON catalog
            slug = summary["articles_processed"][0]["slug"]
            post_html = (cfg.site_dir / "posts" / slug / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="h-entry"', post_html)
            self.assertEqual(post_html.count("<article"), 1)
            self.assertIn('class="language-python"', post_html)
            self.assertIn('"@type": "TechArticle"', post_html)
            self.assertIn('rel="canonical"', post_html)
            self.assertIn("https://polar.sh/tharushanuwansara", post_html)

            hub_html = (cfg.site_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="ed-front-grid"', hub_html)
            self.assertIn('class="featured-story"', hub_html)
            self.assertIn('id="dispatch-search"', hub_html)
            self.assertTrue((cfg.site_dir / ".nojekyll").is_file())
            self.assertIn('class="article-lead-art"', post_html)
            self.assertIn('class="stream-thumb"', hub_html)
            catalog = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            self.assertEqual(len(catalog["articles"]), 2)
            self.assertIn("html_body", catalog["articles"][0])
            self.assertIn("thumb_url", catalog["articles"][0])
            self.assertIn("cover_url", catalog["articles"][0])
            self.assertEqual(
                len({a["thumb_url"] for a in catalog["articles"]}),
                len(catalog["articles"]),
            )
            self.assertNotIn("<table", post_html)
            substack_xml_raw = (cfg.site_dir / "substack_feed.xml").read_text(encoding="utf-8")
            substack_tree = ET.fromstring(substack_xml_raw)
            sub_items = substack_tree.findall("./channel/item")
            self.assertEqual(len(sub_items), 2)
            encoded_el = sub_items[0].find("{http://purl.org/rss/1.0/modules/content/}encoded")
            self.assertIsNotNone(encoded_el)
            assert encoded_el is not None and encoded_el.text is not None
            self.assertNotIn("<table", encoded_el.text)
            self.assertIn("<pre><code>", encoded_el.text)
            studio_html = (cfg.site_dir / "studio.html").read_text(encoding="utf-8")
            self.assertIn("Copy Rich Patreon Body", studio_html)
            self.assertIn("substack_feed.xml", studio_html)

            # Boot localhost review server on ephemeral port and verify HTTP endpoints + traversal block
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_dashboard_handler(cfg))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r_dash:
                    dash_html = r_dash.read().decode("utf-8")
                self.assertIn('aria-live="polite"', dash_html)
                self.assertIn("Copy Patreon Public MD", dash_html)
                self.assertIn("Copy Pinterest Pin JSON", dash_html)
                self.assertNotIn("Copy Ko-fi Post", dash_html)

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=5) as r_api:
                    api_json = json.loads(r_api.read().decode("utf-8"))
                self.assertEqual(api_json["counts"]["articles_verified"], 2)

                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/dist/free-idempotent-cron-mini-kit.zip", timeout=5
                ) as zip_resp:
                    self.assertEqual(zip_resp.status, 200)
                    self.assertEqual(zip_resp.headers["Content-Type"], "application/zip")

                # Path traversal attempt must return 404
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/dist/../../pyproject.toml", timeout=5)
                try:
                    self.assertEqual(ctx.exception.code, 404)
                finally:
                    ctx.exception.close()
            finally:
                server.shutdown()
                server.server_close()

    def test_run_daily_once_per_day_skips_when_colombo_article_exists_today(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", workspace / "products")
            cfg = AppConfig.load(workspace, environ={"DEVTO_API_KEY": ""})

            first = cmd_run_daily(
                cfg,
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
            )
            self.assertTrue(first["composed_fresh"])
            self.assertFalse(first["once_per_day_skipped"])
            first_slug = first["article"]["slug"]

            skipped = cmd_run_daily(
                cfg,
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertTrue(skipped["once_per_day_skipped"])
            self.assertFalse(skipped["composed_fresh"])
            self.assertFalse(skipped["slot_dedup_reused"])
            self.assertEqual(skipped["existing_article_slug"], first_slug)
            self.assertEqual(skipped["articles_batch"], [])
            self.assertIsNone(skipped["article"])
            for ch in ("blogger", "patreon", "whop", "nasio", "pinterest", "devto"):
                self.assertEqual(skipped[ch]["status"], "skipped_once_per_day")

            buf = io.StringIO()
            with patch("autopilot.AppConfig.load", return_value=cfg), redirect_stdout(buf):
                rc = autopilot_main(["run-daily", "--advance-series", "--offline", "--once-per-day", "--json"])
            self.assertEqual(rc, 0)
            cli_out = json.loads(buf.getvalue())
            self.assertTrue(cli_out["once_per_day_skipped"])
            self.assertFalse(cli_out["composed_fresh"])
            self.assertEqual(cli_out["existing_article_slug"], first_slug)
            self.assertIsNone(cli_out["article"])
            for ch in ("blogger", "patreon", "whop", "nasio", "pinterest", "devto"):
                self.assertEqual(cli_out[ch]["status"], "skipped_once_per_day")

            db = PipelineDatabase(cfg.db_path)
            self.assertEqual(len(db.list_articles(verified_only=False)), 1)
            runs = db.list_publish_runs(limit=5)
            self.assertTrue(any(":once_per_day_skip" in r["mode"] for r in runs))

    def test_run_daily_once_per_day_colombo_utc_boundary_and_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", workspace / "products")
            cfg = AppConfig.load(workspace, environ={"DEVTO_API_KEY": ""})
            db = PipelineDatabase(cfg.db_path)

            sigs = [
                TopicSignal(
                    pillar="pillar_a",
                    title="Boundary Before Midnight IST",
                    source="test",
                    source_url="https://example.com/1",
                    score=90,
                    tags=["python"],
                    summary="s1",
                    blueprint_key="bp1",
                    fingerprint="fp_ist_prev",
                ),
                TopicSignal(
                    pillar="pillar_b",
                    title="Malformed Timestamp Article",
                    source="test",
                    source_url="https://example.com/2",
                    score=90,
                    tags=["python"],
                    summary="s2",
                    blueprint_key="bp2",
                    fingerprint="fp_ist_bad",
                ),
                TopicSignal(
                    pillar="pillar_c",
                    title="Failed Verification Across Midnight IST",
                    source="test",
                    source_url="https://example.com/3",
                    score=90,
                    tags=["python"],
                    summary="s3",
                    blueprint_key="bp3",
                    fingerprint="fp_ist_fail",
                ),
                TopicSignal(
                    pillar="pillar_a",
                    title="Explicit Offset Across Midnight IST",
                    source="test",
                    source_url="https://example.com/4",
                    score=90,
                    tags=["python"],
                    summary="s4",
                    blueprint_key="bp4",
                    fingerprint="fp_ist_offset",
                ),
                TopicSignal(
                    pillar="pillar_b",
                    title="Naive UTC Across Midnight IST",
                    source="test",
                    source_url="https://example.com/5",
                    score=90,
                    tags=["python"],
                    summary="s5",
                    blueprint_key="bp5",
                    fingerprint="fp_ist_naive",
                ),
            ]
            db.upsert_signals(sigs)

            # 18:29:59Z == 23:59:59+05:30 on 2026-12-07 (should NOT match 2026-12-08)
            db.save_article(
                ArticleRecord(
                    slug="prev-colombo-day",
                    signal_fingerprint="fp_ist_prev",
                    pillar="pillar_a",
                    scheduled_slot="Mon",
                    title="Prev Day",
                    subtitle="Sub",
                    tags=["python"],
                    canonical_url="https://example.com/posts/prev-colombo-day/",
                    markdown_body="Body",
                    status="code_verified",
                    created_at="2026-12-07T18:29:59Z",
                    series_day=1,
                )
            )
            # Malformed timestamp must be safely ignored without raising
            db.save_article(
                ArticleRecord(
                    slug="malformed-created-at",
                    signal_fingerprint="fp_ist_bad",
                    pillar="pillar_b",
                    scheduled_slot="Wed",
                    title="Malformed",
                    subtitle="Sub",
                    tags=["python"],
                    canonical_url="https://example.com/posts/malformed-created-at/",
                    markdown_body="Body",
                    status="code_verified",
                    created_at="not-a-valid-timestamp",
                    series_day=2,
                )
            )

            res_dec08 = cmd_run_daily(
                cfg,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                slot_cooldown_minutes=0,
                once_per_day=True,
            )
            self.assertFalse(res_dec08["once_per_day_skipped"])
            self.assertTrue(res_dec08["composed_fresh"])

            # 19:00:00Z on Dec 8 == 00:30:00+05:30 on Dec 9; even verification_failed must skip
            db.save_article(
                ArticleRecord(
                    slug="failed-crossed-midnight",
                    signal_fingerprint="fp_ist_fail",
                    pillar="pillar_c",
                    scheduled_slot="Fri",
                    title="Failed Midnight",
                    subtitle="Sub",
                    tags=["python"],
                    canonical_url="https://example.com/posts/failed-crossed-midnight/",
                    markdown_body="Body",
                    status="verification_failed",
                    created_at="2026-12-08T19:00:00Z",
                    series_day=4,
                )
            )
            res_dec09 = cmd_run_daily(
                cfg,
                date_str="2026-12-09",
                offline=True,
                advance_series=True,
                once_per_day=True,
            )
            self.assertTrue(res_dec09["once_per_day_skipped"])
            self.assertFalse(res_dec09["composed_fresh"])
            self.assertEqual(res_dec09["existing_article_slug"], "failed-crossed-midnight")

            # +00:00 offset crossing midnight -> Colombo 2026-12-10
            db.save_article(
                ArticleRecord(
                    slug="offset-crossed-midnight",
                    signal_fingerprint="fp_ist_offset",
                    pillar="pillar_a",
                    scheduled_slot="Mon",
                    title="Offset Midnight",
                    subtitle="Sub",
                    tags=["python"],
                    canonical_url="https://example.com/posts/offset-crossed-midnight/",
                    markdown_body="Body",
                    status="code_verified",
                    created_at="2026-12-09T19:00:00+00:00",
                    series_day=5,
                )
            )
            res_dec10 = cmd_run_daily(
                cfg,
                date_str="2026-12-10",
                offline=True,
                once_per_day=True,
            )
            self.assertTrue(res_dec10["once_per_day_skipped"])
            self.assertEqual(res_dec10["existing_article_slug"], "offset-crossed-midnight")

            # Naive timestamp treated as UTC -> Colombo 2026-12-11
            db.save_article(
                ArticleRecord(
                    slug="naive-crossed-midnight",
                    signal_fingerprint="fp_ist_naive",
                    pillar="pillar_b",
                    scheduled_slot="Wed",
                    title="Naive Midnight",
                    subtitle="Sub",
                    tags=["python"],
                    canonical_url="https://example.com/posts/naive-crossed-midnight/",
                    markdown_body="Body",
                    status="code_verified",
                    created_at="2026-12-10T19:00:00",
                    series_day=6,
                )
            )
            res_dec11 = cmd_run_daily(
                cfg,
                date_str="2026-12-11",
                offline=True,
                once_per_day=True,
            )
            self.assertTrue(res_dec11["once_per_day_skipped"])
            self.assertEqual(res_dec11["existing_article_slug"], "naive-crossed-midnight")

    def test_run_daily_default_once_per_day_false_preserves_multislot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", workspace / "products")
            cfg = AppConfig.load(workspace, environ={"DEVTO_API_KEY": ""})

            slot1 = cmd_run_daily(
                cfg,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                max_new_articles=1,
                slot_cooldown_minutes=0,
            )
            slot2 = cmd_run_daily(
                cfg,
                date_str="2026-12-08",
                offline=True,
                advance_series=True,
                max_new_articles=1,
                slot_cooldown_minutes=0,
            )
            self.assertTrue(slot1["composed_fresh"])
            self.assertTrue(slot2["composed_fresh"])
            self.assertFalse(slot1["once_per_day_skipped"])
            self.assertFalse(slot2["once_per_day_skipped"])
            self.assertEqual(slot1["series_day"], 1)
            self.assertEqual(slot2["series_day"], 2)
            db = PipelineDatabase(cfg.db_path)
            self.assertEqual(len(db.list_articles(verified_only=False)), 2)


if __name__ == "__main__":
    unittest.main()
