"""Milestone 4 tests: Day 31+ generalization, distribution packets, <= 2 link cap & new CLI commands."""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import autopilot
from autopilot import (
    cmd_audit_seo_geo,
    cmd_list_articles,
    cmd_research_trends,
    cmd_run_daily,
    main as autopilot_main,
)
from engine.art_catalog import DAY_CAPTIONS, get_article_art_metadata, resolve_cover_plate
from engine.composer import compose_article
from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.distribution_packets import (
    MAX_STOREFRONT_LINKS_PER_ARTICLE,
    assert_packet_link_cap,
    build_article_distribution_packets,
    collect_storefront_hosts,
    is_storefront_url,
    write_distribution_packets,
)
from engine.experiment import compute_series_day_for_date
from engine.exporter import export_article_bundle, load_bundle_texts
from engine.harvester import DETERMINISTIC_PILLAR_SEEDS
from engine.models import ArticleRecord, series_day_denominator
from engine.nasio_client import export_nasio_daily_pack
from engine.patreon_client import export_patreon_bundle, generate_patreon_weekly_batch
from engine.pin_renderer import PNG_SIGNATURE, render_pin_png_bytes, render_pin_svg
from engine.site_builder import build_static_site
from engine.verifier import verify_article
from engine.whop_client import export_whop_daily_pack
from products.builder import build_all_products

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _make_sample_article(day_num: int = 31, pillar: str = "pillar_a") -> ArticleRecord:
    slug = f"day-{day_num:02d}-sample-reliability-lab"
    return ArticleRecord(
        slug=slug,
        signal_fingerprint=f"fp_day_{day_num:02d}",
        pillar=pillar,
        scheduled_slot="Mon 18:30 Asia/Colombo",
        title=f"Circuit Breaker & Jitter Budgets for Python Agents (Part {day_num})",
        subtitle="Bounded retries, strict timeout envelopes, and zero-dependency stdlib verification.",
        tags=["python", "ai", "backend", "reliability"],
        canonical_url=f"https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/{slug}/",
        markdown_body=(
            "## Problem Statement\n\n"
            "Unbounded LLM retry loops amplify upstream 429 failures.\n\n"
            "```python\n"
            "def compute_backoff(attempt: int) -> float:\n"
            "    return min(8.0, 0.25 * (2 ** attempt))\n"
            "assert compute_backoff(2) == 1.0\n"
            "```\n\n"
            "1. Free Starter Kit ($0): https://whop.com/faultless-ai/free-kit\n"
            "2. Pro Reliability Starter Kit ($14): https://whop.com/faultless-ai/pro-kit\n"
        ),
        word_count=840,
        status="code_verified",
        verification={"code_blocks_tested": 2, "total_duration_ms": 14.5},
        series_day=day_num,
    )


class DistributionAndDay31Tests(unittest.TestCase):
    def test_day31_cover_plate_no_modulo_collision_and_valid_svg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            site_dir = Path(tmp) / "site"
            for day in range(1, 31):
                plate = resolve_cover_plate(day, site_dir=site_dir)
                self.assertEqual(plate["plate_id"], f"day{day:02d}")
                self.assertEqual(plate["rel_file"], f"art_plates/day{day:02d}.jpg")
                self.assertEqual(plate["plate_caption"], DAY_CAPTIONS[day])
                self.assertFalse(plate["is_svg"])

            seen_paths: set[str] = set()
            seen_svgs: set[str] = set()
            for day in range(31, 37):
                plate = resolve_cover_plate(day, site_dir=site_dir)
                self.assertEqual(plate["plate_id"], f"day{day:02d}")
                self.assertEqual(plate["rel_file"], f"art_plates/day{day:02d}.svg")
                self.assertTrue(plate["is_svg"])
                self.assertNotIn(plate["rel_file"], seen_paths)
                seen_paths.add(str(plate["rel_file"]))

                svg_path = site_dir / plate["rel_file"]
                self.assertTrue(svg_path.is_file())
                svg_raw = svg_path.read_text(encoding="utf-8")
                self.assertIn('viewBox="0 0 1200 675"', svg_raw)
                self.assertIn('width="1200"', svg_raw)
                self.assertIn('height="675"', svg_raw)
                self.assertNotIn("<script", svg_raw.lower())
                self.assertNotIn("`", svg_raw)
                ET.fromstring(svg_raw)  # valid XML
                self.assertNotIn(svg_raw, seen_svgs)
                seen_svgs.add(svg_raw)

            cfg = AppConfig.load(Path(tmp))
            art31 = _make_sample_article(31)
            meta31 = get_article_art_metadata(art31, cfg)
            self.assertEqual(meta31["plate_id"], "day31")
            self.assertTrue(meta31["cover_url"].endswith("/art_plates/day31.svg"))
            self.assertTrue((cfg.site_dir / "art_plates" / "day31.svg").is_file())

    def test_compute_series_day_clamp_30d_default_vs_unclamped(self) -> None:
        self.assertEqual(compute_series_day_for_date("2026-12-25", "2026-11-18"), 30)
        self.assertEqual(compute_series_day_for_date("2026-12-25", "2026-11-18", clamp_30d=True), 30)
        self.assertEqual(compute_series_day_for_date("2026-12-25", "2026-11-18", clamp_30d=False), 38)
        self.assertEqual(compute_series_day_for_date("2026-11-10", "2026-11-18", clamp_30d=False), 1)

    def test_dynamic_denominators_across_pins_clients_and_exporter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", ws / "products")
            cfg = AppConfig.load(
                ws,
                environ={
                    "WHOP_STORE_URL": "https://whop.com/faultless-ai",
                    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                    "NASIO_STORE_URL": "https://nas.io/nuwansarat",
                },
            )
            art31 = _make_sample_article(31, pillar="pillar_b")
            art101 = _make_sample_article(101, pillar="pillar_c")
            self.assertEqual(series_day_denominator(31), 60)
            self.assertEqual(series_day_denominator(101), 120)

            # Pin renderer (PNG + SVG)
            png31 = render_pin_png_bytes(art31, cfg)
            self.assertTrue(png31.startswith(PNG_SIGNATURE))
            svg31 = render_pin_svg(art31, cfg)
            self.assertIn("DAY 31/60 SERIES", svg31)
            self.assertNotIn("/30", svg31)
            svg101 = render_pin_svg(art101, cfg)
            self.assertIn("DAY 101/120 SERIES", svg101)

            # Whop daily pack
            whop_paths = export_whop_daily_pack(art31, cfg, series_articles=[art31])
            whop_md = Path(whop_paths["whop_daily_pack"]).read_text(encoding="utf-8")
            self.assertIn("Day 31/60", whop_md)
            self.assertNotIn("/30", whop_md)
            block2_w = whop_md.split("## Block 2")[1].split("## Block 3")[0]
            fenced_w = re.search(r"```text\n(.*?)```", block2_w, re.DOTALL)
            assert fenced_w is not None
            self.assertEqual(len(re.findall(r"https://\S+", fenced_w.group(1))), 2)

            # Nasio daily pack
            nasio_paths = export_nasio_daily_pack(art31, cfg, series_articles=[art31])
            nasio_md = Path(nasio_paths["nasio_daily_pack"]).read_text(encoding="utf-8")
            self.assertIn("Day 31/60", nasio_md)
            self.assertNotIn("/30", nasio_md)
            block2_n = nasio_md.split("## Block 2")[1].split("## Block 3")[0]
            fenced_n = re.search(r"```text\n(.*?)```", block2_n, re.DOTALL)
            assert fenced_n is not None
            self.assertEqual(len(re.findall(r"https://\S+", fenced_n.group(1))), 2)

            # Patreon bundle
            pt_paths = export_patreon_bundle(art31, cfg, series_articles=[art31])
            pt_pub = Path(pt_paths["patreon_public_md"]).read_text(encoding="utf-8")
            self.assertIn("[Day 31/60]", pt_pub)
            self.assertIn("Day 31 of 60", pt_pub)
            self.assertNotIn("/30", pt_pub)

            # Exporter bundle + Medium comment + listing packets
            exp_paths = export_article_bundle(art31, cfg, series_articles=[art31])
            med_md = Path(exp_paths["medium_import"]).read_text(encoding="utf-8")
            self.assertIn("[Day NN/60]", med_md)
            self.assertIn("[Day 31/60]", med_md)
            self.assertNotIn("/30", med_md)
            self.assertTrue(Path(exp_paths["listing_packets_json"]).is_file())
            self.assertTrue(Path(exp_paths["listing_packets_md"]).is_file())

            loaded = load_bundle_texts(cfg.exports_dir, art31.slug)
            self.assertTrue(loaded["listing_packets_json"])
            self.assertTrue(loaded["listing_packets_md"])

    def test_patreon_weekly_batch_clamp_false_advances_past_day30(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", ws / "products")
            cfg = AppConfig.load(
                ws,
                environ={
                    "EXPERIMENT_START_DATE": "2026-11-18",
                    "WHOP_STORE_URL": "https://whop.com/faultless-ai",
                    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                },
            )
            batch = generate_patreon_weekly_batch(
                cfg,
                start_date="2026-12-15",
                days=7,
                offline=True,
                clamp_30d=False,
            )
            self.assertEqual([it["series_day"] for it in batch["items"]], [28, 29, 30, 31, 32, 33, 34])
            self.assertEqual(batch["days"], 7)

            day31_item = [it for it in batch["items"] if it["series_day"] == 31][0]
            self.assertEqual(day31_item["series_denominator"], 60)
            self.assertIn("[Day 31/60]", day31_item["public_title"])
            self.assertIn("Day 31/60", day31_item["paid_title"])
            pub_text = Path(day31_item["public_markdown_path"]).read_text(encoding="utf-8")
            self.assertIn("DAY 31/60", pub_text)
            self.assertNotIn("DAY 31/30", pub_text)
            readme_text = Path(batch["readme_path"]).read_text(encoding="utf-8")
            self.assertIn("Day `31/60`", readme_text)

    def test_storefront_host_matching_cap_and_distribution_packets(self) -> None:
        self.assertEqual(MAX_STOREFRONT_LINKS_PER_ARTICLE, 2)
        with tempfile.TemporaryDirectory() as tmp:
            ws_unconfigured = Path(tmp) / "unconf"
            cfg_unconf = AppConfig.load(ws_unconfigured)
            # In unconfigured mode primary_store_url/kofi_profile_url fall back to canonical_base_url;
            # canonical_base_url host must NOT be misclassified as a storefront host.
            hosts_unconf = collect_storefront_hosts(cfg_unconf, cfg_unconf.canonical_base_url)
            self.assertNotIn("nuwansaratharusha.github.io", hosts_unconf)
            self.assertFalse(
                is_storefront_url(
                    f"{cfg_unconf.canonical_base_url}/posts/day-01/",
                    hosts_unconf,
                )
            )

            # Deceptive URL traps must NEVER match storefront hosts
            self.assertFalse(is_storefront_url("https://github.com/org/repo?ref=whop.com", hosts_unconf))
            self.assertFalse(is_storefront_url("https://example.org/whop.com/pack", hosts_unconf))
            self.assertFalse(is_storefront_url("https://whop.com.evil.example/checkout", hosts_unconf))
            self.assertTrue(is_storefront_url("https://whop.com/faultless-ai", hosts_unconf))
            self.assertTrue(is_storefront_url("https://myshop.gumroad.com/l/kit", hosts_unconf))
            self.assertTrue(is_storefront_url("https://user@whop.com:443/kit", hosts_unconf))

            # Exceeding 2 storefront links must raise ValueError
            with self.assertRaises(ValueError):
                assert_packet_link_cap(
                    "trap_3_links",
                    [
                        "https://whop.com/a https://whop.com/b https://gumroad.com/l/c",
                    ],
                    [],
                    hosts_unconf,
                )

            cfg_live = AppConfig.load(
                Path(tmp) / "live",
                environ={
                    "WHOP_STORE_URL": "https://whop.com/faultless-ai",
                    "WHOP_FREE_CHECKOUT_URL": "https://whop.com/checkout/free-kit",
                    "WHOP_IMPULSE_CHECKOUT_URL": "https://whop.com/checkout/code-pack",
                    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                },
            )
            for day in (1, 25, 31, 35):
                art = _make_sample_article(day, pillar="pillar_a")
                packets = build_article_distribution_packets(
                    art,
                    cfg_live,
                    cfg_live.canonical_base_url,
                )
                self.assertEqual(packets["series_day"], day)
                self.assertEqual(packets["series_denominator"], series_day_denominator(day))
                self.assertLessEqual(packets["max_storefront_links_observed"], 2)

                self.assertEqual(
                    set(packets["channels"].keys()),
                    {"canonical_web_hub", "whop_forum", "devto", "substack", "patreon", "medium", "x"},
                )
                for ch in packets["channels"].values():
                    self.assertLessEqual(ch["storefront_links"], 2)

                self.assertEqual(
                    set(packets["discovery_signals"].keys()),
                    {"sitemap", "rss", "indexnow", "llms", "llms_full"},
                )

                pubs = packets["publications_and_radar"]["publications"]
                self.assertEqual(
                    [p["publication"] for p in pubs],
                    ["The Repo", "Stackademic", "Towards AI", "Level Up Coding", "Python in Plain English"],
                )
                for p in pubs:
                    self.assertLessEqual(p["storefront_links"], 2)

                radars = packets["publications_and_radar"]["radar_threads"]
                self.assertEqual(
                    [r["community"] for r in radars],
                    ["Hacker News", "r/Python", "r/LocalLLaMA", "r/MachineLearning", "r/backend", "r/programming"],
                )
                for r in radars:
                    self.assertEqual(r["storefront_links"], 0)

                written = write_distribution_packets(cfg_live.exports_dir / art.slug, packets)
                self.assertTrue(written["json_path"].is_file())
                self.assertTrue(written["markdown_path"].is_file())
                parsed = json.loads(written["json_path"].read_text(encoding="utf-8"))
                self.assertEqual(parsed["slug"], art.slug)

    def test_run_daily_advance_past_day30_and_cli_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws_cli"
            shutil.copytree(PROJECT_ROOT / "products", ws / "products")
            cfg = AppConfig.load(
                ws,
                environ={
                    "EXPERIMENT_START_DATE": "2026-11-18",
                    "WHOP_STORE_URL": "https://whop.com/faultless-ai",
                    "PATREON_URL": "https://www.patreon.com/NuwansaraT",
                },
            )
            db = PipelineDatabase(cfg.db_path)
            # Seed Days 1..30 verified articles in isolated temp DB
            for idx, seed in enumerate(DETERMINISTIC_PILLAR_SEEDS, start=1):
                sig = seed.with_defaults("2026-11-18T12:00:00Z")
                db.upsert_signals([sig])
                draft = compose_article(sig, cfg, series_day=idx)
                verified, rep = verify_article(draft, config=cfg)
                self.assertTrue(rep.passed)
                db.save_article(verified)
                db.mark_signal_used(sig.fingerprint)

            # Add one unused valid signal via research-trends --persist
            with mock.patch.object(autopilot.AppConfig, "load", return_value=cfg):
                buf_rt = io.StringIO()
                with contextlib.redirect_stdout(buf_rt):
                    rc_rt = autopilot_main(
                        ["research-trends", "--offline", "--persist", "--limit", "3", "--json"]
                    )
                self.assertEqual(rc_rt, 0)
                rt_json = json.loads(buf_rt.getvalue())
                self.assertTrue(rt_json["ok"])
                self.assertGreaterEqual(rt_json["persisted_count"], 1)
                self.assertTrue(all(c["pillar"] in {"pillar_a", "pillar_b", "pillar_c"} for c in rt_json["candidates"]))

            # Advance series past Day 30 into Day 31
            daily_31 = cmd_run_daily(
                cfg,
                date_str="2026-12-18",
                offline=True,
                advance_series=True,
                max_new_articles=1,
                slot_cooldown_minutes=0,
                as_json=False,
            )
            self.assertEqual(daily_31["series_day"], 31)
            self.assertEqual(daily_31["series_denominator"], 60)
            self.assertTrue(daily_31["composed_fresh"])
            self.assertIn("indexnow", daily_31)
            self.assertEqual(daily_31["indexnow"]["status"], "skipped_offline")
            self.assertIn("daily_budget", daily_31)
            self.assertEqual(daily_31["daily_budget"]["target_usd"], 1.0)
            self.assertIn("trend_signals_count", daily_31)
            self.assertTrue((cfg.site_dir / "art_plates" / "day31.svg").is_file())
            self.assertTrue(Path(daily_31["articles_batch"][0]["listing_packets_json"]).is_file())
            self.assertTrue(Path(daily_31["articles_batch"][0]["listing_packets_md"]).is_file())

            # Test list-articles CLI
            with mock.patch.object(autopilot.AppConfig, "load", return_value=cfg):
                buf_la = io.StringIO()
                with contextlib.redirect_stdout(buf_la):
                    rc_la = autopilot_main(["list-articles", "--day-min", "30", "--json"])
                self.assertEqual(rc_la, 0)
                la_json = json.loads(buf_la.getvalue())
                self.assertEqual([a["series_day"] for a in la_json["articles"]], [30, 31])
                self.assertEqual(la_json["articles"][1]["day_badge"], "Day 31/60")
                self.assertEqual(la_json["articles"][1]["series_denominator"], 60)

                # Test audit-seo-geo CLI (pass=0, missing robots.txt=1)
                buf_aud = io.StringIO()
                with contextlib.redirect_stdout(buf_aud):
                    rc_aud = autopilot_main(["audit-seo-geo", "--json"])
                self.assertEqual(rc_aud, 0)
                aud_json = json.loads(buf_aud.getvalue())
                self.assertTrue(aud_json["passed"], aud_json.get("errors"))

                # Test --site-dir override passing articles=None cleanly
                alt_site = Path(tmp) / "alt_site"
                prod_res = build_all_products(ws)
                build_static_site(db.list_articles(verified_only=True)[:2], prod_res["products"], AppConfig(
                    **{**cfg.__dict__, "site_dir": alt_site}
                ))
                buf_alt = io.StringIO()
                with contextlib.redirect_stdout(buf_alt):
                    rc_alt = autopilot_main(["audit-seo-geo", "--site-dir", str(alt_site), "--json"])
                self.assertEqual(rc_alt, 0)

                # Break alt_site robots.txt and assert exit code 1
                (alt_site / "robots.txt").unlink()
                buf_fail = io.StringIO()
                with contextlib.redirect_stdout(buf_fail):
                    rc_fail = autopilot_main(["audit-seo-geo", "--site-dir", str(alt_site), "--json"])
                self.assertEqual(rc_fail, 1)
                fail_json = json.loads(buf_fail.getvalue())
                self.assertFalse(fail_json["passed"])

            # Direct helper sanity check
            list_res = cmd_list_articles(cfg, pillar="pillar_a", as_json=False)
            self.assertTrue(all(r["pillar"] == "pillar_a" for r in list_res["articles"]))
            rt_res = cmd_research_trends(cfg, pillar="pillar_b", offline=True, as_json=False)
            self.assertTrue(all(c["pillar"] == "pillar_b" for c in rt_res["candidates"]))
            aud_res = cmd_audit_seo_geo(cfg, as_json=False)
            self.assertTrue(aud_res["passed"])


if __name__ == "__main__":
    unittest.main()
