"""Comprehensive unit and 24-article retrofit tests for M2 SEO & GEO engine."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.models import ArticleRecord, TopicSignal, series_day_denominator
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


def _load_live_articles_readonly(db_path: Path) -> list[ArticleRecord]:
    """Load all published_live articles from pipeline.db strictly read-only (?mode=ro)."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT * FROM articles
            WHERE status = 'published_live'
            ORDER BY COALESCE(series_day, id) ASC, id ASC
            """
        ).fetchall()
        return [PipelineDatabase._row_to_article(row) for row in rows]
    finally:
        conn.close()


def _load_products_for_test(project_root: Path) -> list[dict[str, object]]:
    manifest = project_root / "products" / "dist" / "manifest.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        return list(data.get("products") or [])
    catalog = project_root / "products" / "catalog.json"
    if catalog.is_file():
        data = json.loads(catalog.read_text(encoding="utf-8"))
        return list(data.get("products") or [])
    return []


class TestSeoGeoEngine(unittest.TestCase):
    def test_author_person_entity_id_and_same_as_knowledge_graph(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art = ArticleRecord(
            slug="entity-graph-test",
            signal_fingerprint="fp_ent",
            pillar="pillar_a",
            scheduled_slot="monday",
            title="Entity Graph Verification",
            subtitle="Verifies Person @id and sameAs linkage.",
            tags=["python"],
            canonical_url=f"{base}/posts/entity-graph-test/",
            markdown_body="Testing Person JSON-LD knowledge graph.\n",
            word_count=120,
            status="published_live",
            series_day=1,
        )
        payload = build_article_seo_geo_payload(art, [art], base)
        tech_ld = payload["json_ld_blocks"][0]
        org_ld = payload["json_ld_blocks"][3]
        self.assertEqual(tech_ld["author"]["@id"], "https://nuwansaratharusha.github.io/#person")
        self.assertEqual(org_ld["founder"]["@id"], "https://nuwansaratharusha.github.io/#person")
        self.assertIn("https://www.linkedin.com/in/tharusha-n/", tech_ld["author"]["sameAs"])
        self.assertIn("https://github.com/nuwansaratharusha/faultless-guardrails", tech_ld["author"]["sameAs"])

    def test_robots_txt_allows_all_9_crawlers_and_preserves_subpath(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot/"
        robots = render_robots_txt(base)
        for crawler in AI_CRAWLERS:
            self.assertIn(f"User-agent: {crawler}\nAllow: /", robots)
        self.assertEqual(len(AI_CRAWLERS), 9)
        self.assertIn("User-agent: *\nAllow: /", robots)
        self.assertIn("Sitemap: https://nuwansaratharusha.github.io/kofi-devto-autopilot/sitemap.xml", robots)

    def test_llms_txt_and_full_txt_handle_empty_or_none_catalog_and_sort_ascending(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art_day2 = ArticleRecord(
            slug="day-02-sqlite-wal",
            signal_fingerprint="fp2",
            pillar="pillar_b",
            scheduled_slot="wednesday",
            title="[Day 02/30] SQLite WAL & `BEGIN IMMEDIATE` Leases",
            subtitle="Eliminating `database is locked` errors under concurrency.",
            tags=["python", "sqlite", "backend", "concurrency"],
            canonical_url=f"{base}/posts/day-02-sqlite-wal/",
            markdown_body="SQLite WAL mode keeps writers fast with `BEGIN IMMEDIATE`.\n",
            word_count=810,
            status="published_live",
            verification={"code_blocks_tested": 2, "total_duration_ms": 62.4},
            created_at="2026-11-19T09:00:00Z",
            updated_at="2026-11-19T09:30:00Z",
            series_day=2,
        )
        art_day1 = ArticleRecord(
            slug="day-01-circuit-breaker",
            signal_fingerprint="fp1",
            pillar="pillar_a",
            scheduled_slot="monday",
            title="[Day 01/30] Circuit Breakers & Retry-After Jitter",
            subtitle="Stopping cascading 429 outages cleanly.",
            tags=["python", "ai", "agents", "reliability"],
            canonical_url=f"{base}/posts/day-01-circuit-breaker/",
            markdown_body="Circuit breakers protect LLM routers from retry storms.\n",
            word_count=795,
            status="published_live",
            verification={"code_blocks_tested": 2, "total_duration_ms": 48.1},
            created_at="2026-11-18T09:00:00Z",
            updated_at="2026-11-18T09:15:00Z",
            series_day=1,
        )

        # Unsorted input [Day 2, Day 1] must be rendered ascending Day 01 -> Day 02
        for cat_arg in (None, {}, {"products": []}):
            llms = render_llms_txt([art_day2, art_day1], base, catalog=cat_arg)
            self.assertIn("pillar_a", llms)
            self.assertIn("pillar_b", llms)
            self.assertIn("pillar_c", llms)
            self.assertIn(f"{base}/llms-full.txt", llms)
            self.assertIn(f"{base}/sitemap.xml", llms)
            self.assertIn("Mini-Kit", llms)
            self.assertLess(llms.index("Day 01/30"), llms.index("Day 02/30"))
            self.assertNotIn("`SQLite`", llms)

            llms_full = render_llms_full_txt([art_day2, art_day1], base, catalog=cat_arg)
            self.assertLess(llms_full.index("### [Day 01/30]"), llms_full.index("### [Day 02/30]"))
            self.assertIn("FAQs:", llms_full)
            self.assertIn(f"{base}/posts/day-02-sqlite-wal/", llms_full)

    def test_sitemap_xml_includes_discovery_files_and_excludes_operational_pages(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art = ArticleRecord(
            slug="hmac-webhook-ledger",
            signal_fingerprint="fp3",
            pillar="pillar_c",
            scheduled_slot="friday",
            title="[Day 03/30] Constant-Time HMAC & Ledger",
            subtitle="Replay-safe webhooks.",
            tags=["python", "security"],
            canonical_url=f"{base}/posts/hmac-webhook-ledger/",
            markdown_body="Constant-time HMAC verification stops timing attacks.",
            word_count=800,
            status="published_live",
            created_at="2026-11-20T09:00:00Z",
            updated_at="2026-11-21T10:00:00Z",
            series_day=3,
        )
        sm_xml = render_sitemap_xml([art], base)
        root = ET.fromstring(sm_xml)
        locs = [
            el.text.strip()
            for el in root.iter()
            if el.tag.endswith("loc") and el.text
        ]
        for expected in (
            f"{base}/",
            f"{base}/posts/hmac-webhook-ledger/",
            f"{base}/llms.txt",
            f"{base}/llms-full.txt",
            f"{base}/feed.xml",
            f"{base}/substack_feed.xml",
            f"{base}/pinterest_feed.xml",
            f"{base}/articles.json",
        ):
            self.assertIn(expected, locs)
        lastmods = [el.text.strip() for el in root.iter() if el.tag.endswith("lastmod") and el.text]
        self.assertIn("2026-11-21", lastmods)
        self.assertNotIn("radar.html", sm_xml)
        self.assertNotIn("studio.html", sm_xml)
        self.assertNotIn("dashboard", sm_xml)

    def test_article_payload_strips_backticks_and_has_no_table_or_nested_article(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art = ArticleRecord(
            slug="day-19-test",
            signal_fingerprint="fp19",
            pillar="pillar_b",
            scheduled_slot="wednesday",
            title="[Day 19/30] Multi-Agent `WAL` & `BEGIN IMMEDIATE`",
            subtitle="Eliminating `OperationalError: database is locked` with `WAL` + `BEGIN IMMEDIATE` & retries.",
            tags=["python", "sqlite", "agents", "backend"],
            canonical_url=f"{base}/posts/day-19-test/",
            markdown_body="Ten agents contend on SQLite without `BEGIN IMMEDIATE`.\n",
            word_count=840,
            status="published_live",
            verification={"code_blocks_tested": 2, "total_duration_ms": 95.2},
            series_day=19,
        )
        sib = ArticleRecord(
            slug="day-02-wal-sib",
            signal_fingerprint="fp02",
            pillar="pillar_b",
            scheduled_slot="wednesday",
            title="[Day 02/30] SQLite WAL Leases",
            subtitle="Zero-lock cron coordination.",
            tags=["python", "sqlite"],
            canonical_url=f"{base}/posts/day-02-wal-sib/",
            markdown_body="WAL leases prevent overlapping cron runs.",
            word_count=790,
            status="published_live",
            series_day=2,
        )
        payload = build_article_seo_geo_payload(art, [sib, art], base)
        ld_types = {block["@type"] for block in payload["json_ld_blocks"]}
        self.assertEqual(ld_types, set(REQUIRED_JSONLD_TYPES))
        self.assertEqual(payload["cluster_slugs"], ["day-02-wal-sib"])
        for html_fragment in (
            payload["citation_summary_html"],
            payload["faq_html"],
            payload["cluster_links_html"],
        ):
            self.assertNotIn("`", html_fragment)
            self.assertNotIn("<table", html_fragment.lower())
            self.assertNotIn("<article", html_fragment.lower())
            self.assertNotIn("whop.com", html_fragment.lower())
            self.assertNotIn("ko-fi.com", html_fragment.lower())

    def test_submit_indexnow_offline_and_mocked_live_post(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        urls = [f"{base}/", f"{base}/posts/day-01/", f"{base}/posts/day-01/"]
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            called = False

            def _unexpected_post(*_args: object, **_kwargs: object) -> tuple[int, str]:
                nonlocal called
                called = True
                return 200, "ok"

            expected_key = hashlib.sha256(base.encode("utf-8")).hexdigest()[:32]
            with patch.dict(os.environ, {"INDEXNOW_KEY": ""}, clear=False):
                offline_res = submit_indexnow(
                    urls,
                    base,
                    offline=True,
                    site_dir=site_dir,
                    http_post=_unexpected_post,
                )
            self.assertFalse(called)
            self.assertTrue(offline_res["ok"])
            self.assertEqual(offline_res["status"], "skipped_offline")
            self.assertEqual(offline_res["submitted"], 0)
            self.assertEqual(offline_res["url_count"], 2)
            self.assertEqual(offline_res["key"], expected_key)
            self.assertEqual(offline_res["key_location"], f"{base}/{expected_key}.txt")
            key_file = site_dir / f"{expected_key}.txt"
            self.assertTrue(key_file.is_file())
            self.assertEqual(key_file.read_text(encoding="utf-8"), expected_key)

            captured: dict[str, object] = {}

            def _mock_post(endpoint: str, body: bytes, headers: dict[str, str]) -> tuple[int, str]:
                captured["endpoint"] = endpoint
                captured["payload"] = json.loads(body.decode("utf-8"))
                captured["headers"] = headers
                return 202, "Accepted"

            live_res = submit_indexnow(
                urls,
                base,
                key="custom_indexnow_key_1234",
                offline=False,
                site_dir=site_dir,
                http_post=_mock_post,
            )
            self.assertTrue(live_res["ok"])
            self.assertEqual(live_res["status"], "submitted")
            self.assertEqual(live_res["status_code"], 202)
            self.assertEqual(live_res["submitted"], 2)
            self.assertEqual(captured["endpoint"], "https://api.indexnow.org/indexnow")
            sent_payload = captured["payload"]
            assert isinstance(sent_payload, dict)
            self.assertEqual(sent_payload["host"], "nuwansaratharusha.github.io")
            self.assertEqual(sent_payload["key"], "custom_indexnow_key_1234")
            self.assertEqual(
                sent_payload["keyLocation"],
                f"{base}/custom_indexnow_key_1234.txt",
            )
            self.assertEqual(sent_payload["urlList"], [f"{base}/", f"{base}/posts/day-01/"])

    def test_retrofit_all_24_live_articles_in_temp_dir_and_negative_audit_detection(self) -> None:
        live_db = PROJECT_ROOT / "state" / "pipeline.db"
        self.assertTrue(live_db.is_file(), f"Missing {live_db}")
        live_articles = _load_live_articles_readonly(live_db)
        self.assertGreaterEqual(len(live_articles), 24)
        products = _load_products_for_test(PROJECT_ROOT)

        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", workspace / "products")
            with patch.dict(os.environ, {"INDEXNOW_KEY": "m2testindexnowkey9988"}, clear=False):
                cfg = AppConfig.load(
                    workspace,
                    environ={
                        "CANONICAL_BASE_URL": "https://nuwansaratharusha.github.io/kofi-devto-autopilot",
                        "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara/",
                        "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                    },
                )
                build_res = build_static_site(live_articles, products, cfg)

            for key in ("robots_txt", "llms_txt", "llms_full_txt", "sitemap_xml", "indexnow_key_file", "playground_html"):
                self.assertTrue(build_res.get(key), f"Missing return key {key}")
                self.assertTrue(Path(build_res[key]).is_file(), f"Missing built file for {key}")

            style_css = (cfg.site_dir / "style.css").read_text(encoding="utf-8")
            for css_cls in (".geo-citation-summary", ".geo-faq", ".geo-faq-list", ".geo-cluster-links", ".pg-hero", ".pg-split"):
                self.assertIn(css_cls, style_css)

            audit = audit_site_seo_geo(
                cfg.site_dir,
                articles=live_articles,
                base_url=cfg.canonical_base_url,
            )
            self.assertTrue(audit["passed"], f"SEO/GEO audit failed: {audit['errors']}")
            self.assertEqual(audit["checked_posts"], len(live_articles))
            self.assertEqual(audit["checks"]["posts_passed"], len(live_articles))

            sm_root = ET.fromstring((cfg.site_dir / "sitemap.xml").read_text(encoding="utf-8"))
            sm_locs = [el.text.strip() for el in sm_root.iter() if el.tag.endswith("loc") and el.text]
            self.assertEqual(len(sm_locs), 7 + len(live_articles))

            # Spot-check Day 19 (backticks in DB subtitle) & special characters across all live posts
            for art in live_articles:
                post_path = cfg.site_dir / "posts" / art.slug / "index.html"
                post_html = post_path.read_text(encoding="utf-8")
                self.assertEqual(post_html.count("<article"), 1)
                self.assertNotIn("<table", post_html.lower())
                no_scripts = re.sub(r"<script\b[^>]*>.*?</script>", "", post_html, flags=re.DOTALL | re.IGNORECASE)
                self.assertNotIn("`", no_scripts, f"Raw backtick found outside script in {art.slug}")
                self.assertIn('property="article:modified_time"', post_html)
                self.assertIn('property="article:section"', post_html)
                self.assertIn('href="../../playground.html"', post_html)

            index_html = (cfg.site_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="./playground.html"', index_html)

            # Verify articles.json contains playground_url + all 10 article fields
            catalog = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog.get("playground_url"), f"{cfg.canonical_base_url}/playground.html")
            self.assertEqual(len(catalog["articles"]), len(live_articles))
            required_catalog_keys = (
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
            )
            for item in catalog["articles"]:
                for ck in required_catalog_keys:
                    self.assertIn(ck, item, f"articles.json item {item.get('slug')} missing {ck}")
                self.assertEqual(item["whop_site_url"], f"https://faultlessai.whop.site/article/{item['slug']}")
                self.assertEqual(
                    item["series_denominator"],
                    series_day_denominator(int(item.get("series_day") or 1)),
                )

            # Negative audit checks: mutate temp copies and confirm audit_site_seo_geo catches every failure
            sm_path = cfg.site_dir / "sitemap.xml"
            orig_sm = sm_path.read_text(encoding="utf-8")
            sm_path.write_text(
                orig_sm.replace("</urlset>", "<url><loc>https://nuwansaratharusha.github.io/kofi-devto-autopilot/radar.html</loc></url></urlset>"),
                encoding="utf-8",
            )
            neg_sm = audit_site_seo_geo(cfg.site_dir, articles=live_articles, base_url=cfg.canonical_base_url)
            self.assertFalse(neg_sm["passed"])
            self.assertTrue(any("radar.html" in err for err in neg_sm["errors"]))
            sm_path.write_text(orig_sm, encoding="utf-8")

            sample_post = cfg.site_dir / "posts" / live_articles[0].slug / "index.html"
            orig_post = sample_post.read_text(encoding="utf-8")
            mutated_post = orig_post.replace("</article>", "<table><tr><td>bad</td></tr></table>`backtick`</article>", 1)
            self.assertNotEqual(mutated_post, orig_post)
            sample_post.write_text(
                mutated_post,
                encoding="utf-8",
            )
            neg_post = audit_site_seo_geo(cfg.site_dir, articles=live_articles, base_url=cfg.canonical_base_url)
            self.assertFalse(neg_post["passed"])
            self.assertTrue(any("<table>" in err for err in neg_post["errors"]))
            self.assertTrue(any("backtick" in err for err in neg_post["errors"]))
            sample_post.write_text(orig_post, encoding="utf-8")

            robots_path = cfg.site_dir / "robots.txt"
            robots_path.unlink()
            neg_robots = audit_site_seo_geo(cfg.site_dir, articles=live_articles, base_url=cfg.canonical_base_url)
            self.assertFalse(neg_robots["passed"])
            self.assertTrue(any("robots.txt" in err for err in neg_robots["errors"]))

    def test_backticks_in_prose_and_fenced_code_blocks_escaped_outside_scripts(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art = ArticleRecord(
            slug="backtick-regression",
            signal_fingerprint="fp-bt",
            pillar="pillar_a",
            scheduled_slot="monday",
            title="[Day 05/30] Backtick Escaping Regression",
            subtitle="Verifying stray prose backticks and fenced code literals.",
            tags=["python", "ai"],
            canonical_url=f"{base}/posts/backtick-regression/",
            markdown_body=(
                "Prose with an unpaired ` backtick here.\n\n"
                "Empty `` backticks and **bold ` span** in separate blocks.\n\n"
                "```python\n"
                "print('</script><table<article`backtick`')\n"
                "```\n\n"
                "[Starter Kit](https://whop.com/tharusha-nuwansara/) verified in `python3 -I`.\n"
            ),
            word_count=810,
            status="published_live",
            verification={"code_blocks_tested": 1, "total_duration_ms": 33.0},
            series_day=5,
        )
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp) / "ws",
                environ={"CANONICAL_BASE_URL": base},
            )
            build_static_site([art], [], cfg)
            post_html = (cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
            no_scripts = re.sub(r"<script\b[^>]*>.*?</script>", "", post_html, flags=re.DOTALL | re.IGNORECASE)
            self.assertNotIn("`", no_scripts)
            self.assertIn("&#96;backtick&#96;", no_scripts)
            self.assertIn("unpaired &#96; backtick", no_scripts)
            self.assertEqual(post_html.count("<article"), 1)
            self.assertNotIn("<table", post_html.lower())

            audit = audit_site_seo_geo(cfg.site_dir, articles=[art], base_url=base)
            self.assertTrue(audit["passed"], f"Expected audit pass, got {audit['errors']}")

    def test_sitemap_audit_allows_dashboard_article_slug_and_rejects_operational_pages(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art = ArticleRecord(
            slug="dashboard-queue-telemetry",
            signal_fingerprint="fp-dash-slug",
            pillar="pillar_b",
            scheduled_slot="wednesday",
            title="[Day 06/30] Dashboard Queue Telemetry in SQLite",
            subtitle="Monitoring WAL checkpoints cleanly.",
            tags=["python", "sqlite"],
            canonical_url=f"{base}/posts/dashboard-queue-telemetry/",
            markdown_body="WAL queue telemetry with [Kit](https://whop.com/tharusha-nuwansara/).\n",
            word_count=790,
            status="published_live",
            series_day=6,
        )
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(Path(tmp) / "ws", environ={"CANONICAL_BASE_URL": base})
            build_static_site([art], [], cfg)

            ok_audit = audit_site_seo_geo(cfg.site_dir, articles=[art], base_url=base)
            self.assertTrue(ok_audit["passed"], f"False positive on slug: {ok_audit['errors']}")

            sm_path = cfg.site_dir / "sitemap.xml"
            orig_sm = sm_path.read_text(encoding="utf-8")
            for forbidden_path in ("dashboard.html", "dashboard-curriculum.html", "radar.html"):
                sm_path.write_text(
                    orig_sm.replace("</urlset>", f"<url><loc>{base}/{forbidden_path}</loc></url></urlset>"),
                    encoding="utf-8",
                )
                bad_audit = audit_site_seo_geo(cfg.site_dir, articles=[art], base_url=base)
                self.assertFalse(bad_audit["passed"], f"Expected rejection for {forbidden_path}")
                self.assertTrue(
                    any(forbidden_path in err for err in bad_audit["errors"]),
                    f"Missing error mentioning {forbidden_path}: {bad_audit['errors']}",
                )
            sm_path.write_text(orig_sm, encoding="utf-8")

    def test_robots_audit_supports_grouped_headers_and_rejects_later_disallow_override(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art = ArticleRecord(
            slug="robots-check-post",
            signal_fingerprint="fp-rob",
            pillar="pillar_c",
            scheduled_slot="friday",
            title="[Day 07/30] Robots RFC 9309 Test",
            subtitle="Testing grouped User-agent headers.",
            tags=["python", "security"],
            canonical_url=f"{base}/posts/robots-check-post/",
            markdown_body="HMAC signature verification with [Kit](https://whop.com/tharusha-nuwansara/).\n",
            word_count=795,
            status="published_live",
            series_day=7,
        )
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(Path(tmp) / "ws", environ={"CANONICAL_BASE_URL": base})
            build_static_site([art], [], cfg)
            robots_path = cfg.site_dir / "robots.txt"

            # RFC 9309 grouped User-agent headers sharing Allow: /
            grouped_lines = [f"User-agent: {c}" for c in AI_CRAWLERS]
            grouped_lines.extend(["User-agent: *", "Allow: /", "", f"Sitemap: {base}/sitemap.xml", ""])
            robots_path.write_text("\n".join(grouped_lines), encoding="utf-8")
            grouped_audit = audit_site_seo_geo(cfg.site_dir, articles=[art], base_url=base)
            self.assertTrue(grouped_audit["passed"], f"Grouped headers should pass: {grouped_audit['errors']}")

            # Earlier Allow: / followed by later Disallow: / for GPTBot must fail
            override_robots = (
                "\n".join(f"User-agent: {c}\nAllow: /\n" for c in AI_CRAWLERS)
                + "\nUser-agent: *\nAllow: /\n\nUser-agent: GPTBot\nDisallow: /\n\n"
                + f"Sitemap: {base}/sitemap.xml\n"
            )
            robots_path.write_text(override_robots, encoding="utf-8")
            override_audit = audit_site_seo_geo(cfg.site_dir, articles=[art], base_url=base)
            self.assertFalse(override_audit["passed"])
            self.assertTrue(
                any("GPTBot" in err for err in override_audit["errors"]),
                f"Expected GPTBot rejection, got {override_audit['errors']}",
            )

    def test_submit_indexnow_rejects_unsafe_keys(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            for unsafe_key in ("../escape", "sub/dir_key", "short", "bad key!@#"):
                with self.assertRaises(ValueError):
                    submit_indexnow(
                        [f"{base}/"],
                        base,
                        key=unsafe_key,
                        offline=True,
                        site_dir=site_dir,
                    )
            self.assertFalse(site_dir.exists())

    def test_build_static_site_writes_root_seo_geo_before_dashboard_ready_status(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art1 = ArticleRecord(
            slug="day-01-greenfield-ready",
            signal_fingerprint="fp-gf-1",
            pillar="pillar_a",
            scheduled_slot="monday",
            title="[Day 01/30] Deterministic Circuit Breakers",
            subtitle="Stopping cascading LLM timeouts.",
            tags=["python", "ai"],
            canonical_url=f"{base}/posts/day-01-greenfield-ready/",
            markdown_body="Circuit breakers keep LLM routers deterministic with [Kit](https://whop.com/tharusha-nuwansara/).\n",
            word_count=805,
            status="published_live",
            verification={"code_blocks_tested": 2, "total_duration_ms": 42.5},
            created_at="2026-11-18T09:00:00Z",
            updated_at="2026-11-18T09:10:00Z",
            series_day=1,
        )
        art2 = ArticleRecord(
            slug="day-02-greenfield-ready",
            signal_fingerprint="fp-gf-2",
            pillar="pillar_b",
            scheduled_slot="wednesday",
            title="[Day 02/30] SQLite WAL Leases",
            subtitle="Eliminating database lock contention.",
            tags=["python", "sqlite"],
            canonical_url=f"{base}/posts/day-02-greenfield-ready/",
            markdown_body="WAL leases prevent overlapping cron runs with [Kit](https://whop.com/tharusha-nuwansara/).\n",
            word_count=815,
            status="published_live",
            verification={"code_blocks_tested": 2, "total_duration_ms": 51.0},
            created_at="2026-11-19T09:00:00Z",
            updated_at="2026-11-19T09:10:00Z",
            series_day=2,
        )
        art3 = ArticleRecord(
            slug="day-31-incremental-ready",
            signal_fingerprint="fp-gf-31",
            pillar="pillar_c",
            scheduled_slot="friday",
            title="[Day 31/60] Constant-Time HMAC Webhooks",
            subtitle="Replay-safe webhook ingestion at scale.",
            tags=["python", "security"],
            canonical_url=f"{base}/posts/day-31-incremental-ready/",
            markdown_body="Constant-time HMAC checks block timing side channels.\n",
            word_count=825,
            status="published_live",
            verification={"code_blocks_tested": 2, "total_duration_ms": 39.0},
            created_at="2026-12-06T09:00:00Z",
            updated_at="2026-12-06T09:10:00Z",
            series_day=31,
        )

        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(Path(tmp) / "ws", environ={"CANONICAL_BASE_URL": base})
            self.assertFalse(cfg.site_dir.exists())
            db = PipelineDatabase(cfg.db_path)
            db.upsert_signals(
                [
                    TopicSignal(
                        pillar="pillar_a",
                        title=art1.title,
                        source="deterministic_seed",
                        source_url=f"{base}/posts/{art1.slug}/",
                        score=300,
                        tags=art1.tags,
                        summary=art1.subtitle,
                        blueprint_key="pillar_a_circuit_breaker",
                        fingerprint="fp-gf-1",
                    ),
                    TopicSignal(
                        pillar="pillar_b",
                        title=art2.title,
                        source="deterministic_seed",
                        source_url=f"{base}/posts/{art2.slug}/",
                        score=300,
                        tags=art2.tags,
                        summary=art2.subtitle,
                        blueprint_key="pillar_b_sqlite_wal_queue",
                        fingerprint="fp-gf-2",
                    ),
                    TopicSignal(
                        pillar="pillar_c",
                        title=art3.title,
                        source="deterministic_seed",
                        source_url=f"{base}/posts/{art3.slug}/",
                        score=300,
                        tags=art3.tags,
                        summary=art3.subtitle,
                        blueprint_key="pillar_c_hmac_ledger",
                        fingerprint="fp-gf-31",
                    ),
                ]
            )
            db.save_article(art1)
            db.save_article(art2)

            # Greenfield empty site/: root SEO/GEO files must be written BEFORE dashboard.html
            build_static_site([art1, art2], [], cfg)
            dash_html = (cfg.site_dir / "dashboard.html").read_text(encoding="utf-8")
            self.assertIn("READY", dash_html)
            self.assertNotIn("NEEDS ATTENTION", dash_html)
            self.assertNotIn("ROOT FILES PENDING", dash_html)
            self.assertIn("Posts Ready: 2/2", dash_html)

            # Incremental rebuild adding Day 31/60: dashboard.html must evaluate fresh sitemap/llms and stay READY
            db.save_article(art3)
            build_static_site([art1, art2, art3], [], cfg)
            dash_inc_html = (cfg.site_dir / "dashboard.html").read_text(encoding="utf-8")
            self.assertIn("READY", dash_inc_html)
            self.assertNotIn("NEEDS ATTENTION", dash_inc_html)
            self.assertNotIn("ROOT FILES PENDING", dash_inc_html)
            self.assertIn("Posts Ready: 3/3", dash_inc_html)

            # Also verify _compute_telemetry_summary target_count scales cleanly past Day 30
            cat_json = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            self.assertEqual(cat_json["telemetry"]["target_count"], 60)

    def test_playground_page_renders_simulators_gateway_explorer_ctas_and_nav_modes(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        art = ArticleRecord(
            slug="day-01-playground-nav",
            signal_fingerprint="fp-pg-1",
            pillar="pillar_a",
            scheduled_slot="monday",
            title="[Day 01/30] Budget Firewall & AIMD",
            subtitle="Hard cent caps and 429 control.",
            tags=["python", "ai"],
            canonical_url=f"{base}/posts/day-01-playground-nav/",
            markdown_body="Atomic SQLite WAL budget caps with [Kit](https://whop.com/tharusha-nuwansara/).\n",
            word_count=805,
            status="published_live",
            verification={"code_blocks_tested": 2, "total_duration_ms": 40.0},
            created_at="2026-11-18T09:00:00Z",
            updated_at="2026-11-18T09:10:00Z",
            series_day=1,
        )
        products = _load_products_for_test(PROJECT_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp) / "ws",
                environ={"CANONICAL_BASE_URL": base},
            )
            build_res = build_static_site([art], products, cfg)
            pg_path = Path(build_res["playground_html"])
            self.assertTrue(pg_path.is_file())
            self.assertLess(pg_path.stat().st_size, 110_000)

            pg_html = pg_path.read_text(encoding="utf-8")
            no_scripts = re.sub(r"<script\b[^>]*>.*?</script>", "", pg_html, flags=re.DOTALL | re.IGNORECASE)
            self.assertNotIn("`", no_scripts)
            self.assertNotIn("`", pg_html)
            self.assertNotIn("<table", pg_html.lower())

            for font_name in ("Cinzel", "Gilda+Display", "Inter"):
                self.assertIn(font_name, pg_html)
            style_css = (cfg.site_dir / "style.css").read_text(encoding="utf-8")
            for font_name in ("Cinzel", "Gilda Display", "Inter"):
                self.assertIn(font_name, style_css)

            self.assertIn("plan_xZHuNiWiiXNuQ", pg_html)
            self.assertIn("https://zipsolutions.co", pg_html)
            self.assertIn('id="sim-budget"', pg_html)
            self.assertIn('id="sim-aimd"', pg_html)
            self.assertIn('id="sim-explorer"', pg_html)
            self.assertIn("402", pg_html)
            self.assertIn("budget_cap_exceeded", pg_html)

            # All 7 M2 endpoints, CLI flags, and 4 decorators
            for endpoint in (
                "/admin",
                "/api/metrics",
                "/v1/guard/check",
                "/v1/guard/commit",
                "/api/keys/cap",
                "/v1/webhooks/ingest",
                "/api/replay-dead-letter",
            ):
                self.assertIn(endpoint, pg_html)

            for marker in (
                "--port 8090",
                "--self-test",
                "@token_budget_guard",
                "@aimd_breaker",
                "@sqlite_cron_lease",
                "@hmac_webhook_guard",
            ):
                self.assertIn(marker, pg_html)

            # Exact $6 (6 files) and $14 (17 files) entries
            for fname in (
                "faultless_gateway.py",
                "faultless_18day_pack.py",
                "test_18day_code_pack.py",
                "CURRICULUM_INDEX_01_18.md",
                "LICENSE",
                "RECOMMENDED_STACK.md",
                "wal_queue.py",
                "llm_circuit_breaker.py",
                "webhook_hmac.py",
                "test_pro_kit.py",
                "agent_guardrails.mjs",
                "agent_guardrails.d.ts",
                "test_guardrails.mjs",
                "sql/idempotent_ledger.sql",
                "github_actions/01-scheduled-idempotent-cron.yml",
                "github_actions/02-sqlite-artifact-state-sync.yml",
                "github_actions/03-verified-syndication-pipeline.yml",
                "github_actions/04-canary-healthcheck-rollback.yml",
                "CHEATSHEET_ARCHITECTURE.md",
                "README.md",
            ):
                self.assertIn(fname, pg_html)

            # Playground nav mode checks
            self.assertIn('aria-current="page"', pg_html)
            self.assertIn("ed-desk-tab is-active", pg_html)
            self.assertIn('href="./logo.png"', pg_html)
            self.assertIn('href="./playground.html"', pg_html)
            self.assertNotIn('id="dispatch-search"', no_scripts)
            self.assertNotIn("data-desk-filter", no_scripts)

            # Hub & article nav checks
            hub_html = (cfg.site_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="./playground.html"', hub_html)
            self.assertIn('id="dispatch-search"', hub_html)
            post_html = (cfg.site_dir / "posts" / art.slug / "index.html").read_text(encoding="utf-8")
            post_no_scripts = re.sub(r"<script\b[^>]*>.*?</script>", "", post_html, flags=re.DOTALL | re.IGNORECASE)
            self.assertIn('href="../../playground.html"', post_html)
            self.assertIn('href="../../logo.png"', post_html)
            self.assertNotIn('id="dispatch-search"', post_no_scripts)
            self.assertNotIn("data-desk-filter", post_no_scripts)

            # articles.json & sitemap.xml invariants
            cat_json = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            self.assertEqual(cat_json.get("playground_url"), f"{base}/playground.html")
            sm_root = ET.fromstring((cfg.site_dir / "sitemap.xml").read_text(encoding="utf-8"))
            sm_locs = [el.text.strip() for el in sm_root.iter() if el.tag.endswith("loc") and el.text]
            self.assertEqual(len(sm_locs), 8)
            self.assertNotIn("playground.html", (cfg.site_dir / "sitemap.xml").read_text(encoding="utf-8"))

    def test_playground_tolerates_empty_articles_products_and_missing_dist_db(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp) / "empty_ws",
                environ={"CANONICAL_BASE_URL": base},
            )
            self.assertFalse(cfg.dist_dir.exists())
            self.assertFalse(cfg.db_path.exists())

            build_res = build_static_site([], [], cfg)
            pg_path = Path(build_res["playground_html"])
            self.assertTrue(pg_path.is_file())
            self.assertLess(pg_path.stat().st_size, 110_000)
            pg_html = pg_path.read_text(encoding="utf-8")
            self.assertNotIn("`", pg_html)
            self.assertNotIn("<table", pg_html.lower())
            self.assertIn("plan_xZHuNiWiiXNuQ", pg_html)
            self.assertIn("https://zipsolutions.co", pg_html)

            cat_json = json.loads((cfg.site_dir / "articles.json").read_text(encoding="utf-8"))
            self.assertEqual(cat_json.get("playground_url"), f"{base}/playground.html")
            self.assertEqual(cat_json["articles"], [])
            sm_root = ET.fromstring((cfg.site_dir / "sitemap.xml").read_text(encoding="utf-8"))
            sm_locs = [el.text.strip() for el in sm_root.iter() if el.tag.endswith("loc") and el.text]
            self.assertEqual(len(sm_locs), 7)

    def test_playground_aimd_simulator_js_handles_under_at_and_over_ceiling(self) -> None:
        base = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp) / "pg_js_ws",
                environ={"CANONICAL_BASE_URL": base},
            )
            build_res = build_static_site([], [], cfg)
            pg_html = Path(build_res["playground_html"]).read_text(encoding="utf-8")
            scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", pg_html, flags=re.DOTALL | re.IGNORECASE)
            self.assertTrue(scripts, "Expected inline script in playground.html")
            pg_script = max(scripts, key=len)

            start_idx = pg_script.index("function simulateStorm(")
            brace_idx = pg_script.index("{", start_idx)
            depth = 0
            end_idx = brace_idx
            for idx in range(brace_idx, len(pg_script)):
                ch = pg_script[idx]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end_idx = idx + 1
                        break
            sim_fn_src = pg_script[start_idx:end_idx]

            # Harness executes the rendered playground script with minimal DOM mocks
            # and exercises simulateStorm + updateAimd DOM bar width checks via Node.js.
            harness = """
const elements = {};
function makeEl(id, initialValue) {
  return {
    id,
    value: initialValue || '',
    textContent: '',
    className: '',
    style: { width: '' },
    attrs: {},
    listeners: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    addEventListener(ev, fn) { this.listeners[ev] = fn; },
    appendChild() {},
  };
}
const defaults = {
  'pg-budget-calls': '2100',
  'pg-budget-cost': '20',
  'pg-budget-cap': '200',
  'pg-aimd-workers': '60',
  'pg-aimd-ceiling': '12',
  'pg-aimd-ticks': '24',
};
global.document = {
  getElementById(id) {
    if (!elements[id]) elements[id] = makeEl(id, defaults[id] || '');
    return elements[id];
  },
  querySelectorAll() { return []; },
  createElement(tag) { return makeEl(tag, ''); },
};
""" + pg_script + "\n" + sim_fn_src + """
const w10 = simulateStorm(10, 12, 24);
const w12 = simulateStorm(12, 12, 24);
const w60 = simulateStorm(60, 12, 24);

function runDom(workers, ceiling, ticks) {
  elements['pg-aimd-workers'].value = String(workers);
  elements['pg-aimd-ceiling'].value = String(ceiling);
  elements['pg-aimd-ticks'].value = String(ticks);
  elements['pg-aimd-run'].listeners.click();
  return {
    naive429: elements['pg-aimd-naive-429'].textContent,
    aimd429: elements['pg-aimd-smart-429'].textContent,
    naiveWidth: elements['pg-bar-naive'].style.width,
    smartWidth: elements['pg-bar-smart'].style.width,
    status: elements['pg-aimd-status'].textContent,
  };
}
const dom10 = runDom(10, 12, 24);
const dom12 = runDom(12, 12, 24);
const dom60 = runDom(60, 12, 24);
console.log(JSON.stringify({ w10, w12, w60, dom10, dom12, dom60 }));
"""
            proc = subprocess.run(
                ["node", "-e", harness],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            out = json.loads(proc.stdout)
            self.assertEqual(out["w10"]["naive429"], 0)
            self.assertEqual(out["w10"]["aimd429"], 0)
            self.assertEqual(out["w12"]["naive429"], 0)
            self.assertEqual(out["w12"]["aimd429"], 0)
            self.assertGreater(out["w60"]["naive429"], 0)
            self.assertLess(out["w60"]["aimd429"], out["w60"]["naive429"])
            self.assertGreater(out["w60"]["reduction"], 90.0)

            self.assertEqual(out["dom10"]["naiveWidth"], "0%")
            self.assertEqual(out["dom10"]["smartWidth"], "0%")
            self.assertEqual(out["dom12"]["naiveWidth"], "0%")
            self.assertEqual(out["dom12"]["smartWidth"], "0%")
            self.assertEqual(out["dom60"]["naiveWidth"], "100%")
            self.assertEqual(out["dom60"]["smartWidth"], "3%")


if __name__ == "__main__":
    unittest.main()
