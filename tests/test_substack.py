"""Unit tests for zero-Stripe SubstackClient archive JSON sync, RSS fallback, and dashboard wiring."""

from __future__ import annotations

import html
import json
import shutil
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from autopilot import cmd_run_daily
from engine.analytics import sync_all_analytics
from engine.config import AppConfig
from engine.dashboard import build_insights_payload
from engine.db import PipelineDatabase
from engine.devto_client import HttpResult
from engine.substack_client import SubstackClient


class TestSubstackZeroStripeIntegration(unittest.TestCase):
    def test_substack_archive_json_canonical_echo_normalization_and_rss_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            shutil.copytree(PROJECT_ROOT / "products", ws / "products")
            cfg = AppConfig.load(
                ws,
                environ={
                    "BRAND_NAME": "Faultless AI",
                    "SUBSTACK_PUBLICATION_URL": "https://faultlessai.substack.com",
                    "DEVTO_API_KEY": "",
                    "WHOP_API_KEY": "",
                    "PATREON_CREATOR_ACCESS_TOKEN": "",
                },
            )
            daily1 = cmd_run_daily(cfg, date_str="2026-11-18", offline=True, as_json=False)
            daily2 = cmd_run_daily(cfg, date_str="2026-11-19", offline=True, as_json=False)
            slug1 = daily1["article"]["slug"]
            slug2 = daily2["article"]["slug"]

            db = PipelineDatabase(cfg.db_path)

            # 1. Primary /api/v1/archive JSON sync — even when Substack echoes github.io canonical_url!
            def mock_json_sender(req: urllib.request.Request, _timeout: float) -> HttpResult:
                if "offset=" not in req.full_url:
                    payload = [
                        {
                            "id": 99001,
                            "slug": slug1,
                            "title": f"[Day 01/30] {daily1['article']['title']}",
                            "canonical_url": f"https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/{slug1}/",
                            "post_date": "2026-11-18T09:00:00.000Z",
                            "reaction_count": 7,
                            "comment_count": 2,
                        },
                        {
                            "id": 99002,
                            "slug": slug2,
                            "title": f"[Day 02/30] {daily2['article']['title']}",
                            "canonical_url": f"https://faultlessai.substack.com/p/{slug2}",
                            "post_date": "2026-11-18T17:00:00.000Z",
                            "reaction_count": 3,
                            "comment_count": 1,
                        },
                    ]
                    return HttpResult(status=200, headers={}, body=json.dumps(payload).encode("utf-8"))
                return HttpResult(status=200, headers={}, body=b"[]")

            sync_res = sync_all_analytics(cfg, db, substack_sender=mock_json_sender)
            self.assertEqual(sync_res["substack"]["status"], "synced")
            self.assertEqual(sync_res["substack"]["source_mode"], "archive_api_v1")
            self.assertEqual(sync_res["substack"]["posts_matched"], 2)
            self.assertEqual(sync_res["substack"]["reactions_total"], 10)
            self.assertEqual(sync_res["substack"]["comments_total"], 3)

            art1 = db.get_article(slug1)
            self.assertIsNotNone(art1)
            assert art1 is not None
            # Must normalize github.io echo to https://faultlessai.substack.com/p/<slug>!
            self.assertEqual(art1.substack_url, f"https://faultlessai.substack.com/p/{slug1}")
            self.assertEqual(art1.substack_post_id, "99001")

            ins = build_insights_payload(cfg, db=db)
            self.assertEqual(ins["kpis"]["substack_live"], 2)
            sub_plat = next(p for p in ins["platforms"] if p["key"] == "substack")
            self.assertEqual(sub_plat["mode"], "LIVE ARCHIVE SYNC")
            self.assertEqual(sub_plat["live_count"], 2)
            self.assertEqual(sub_plat["reactions"], 10)
            self.assertEqual(sub_plat["comments"], 3)

            # 2. RSS XML fallback when /api/v1/archive returns 403
            def mock_rss_sender(req: urllib.request.Request, _timeout: float) -> HttpResult:
                if "/api/v1/archive" in req.full_url:
                    return HttpResult(status=403, headers={}, body=b"Blocked")
                rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>[Day 01/30] {html.escape(daily1['article']['title'])}</title>
    <link>https://faultlessai.substack.com/p/{slug1}</link>
    <guid>https://faultlessai.substack.com/p/{slug1}</guid>
    <pubDate>Wed, 18 Nov 2026 09:00:00 +0000</pubDate>
  </item>
</channel></rss>"""
                return HttpResult(status=200, headers={}, body=rss_xml.encode("utf-8"))

            fb_client = SubstackClient(cfg, sender=mock_rss_sender, sleeper=lambda _s: None)
            mode, fb_posts = fb_client.list_archive_posts()
            self.assertEqual(mode, "rss_feed_fallback")
            self.assertEqual(len(fb_posts), 1)
            self.assertEqual(fb_posts[0]["url"], f"https://faultlessai.substack.com/p/{slug1}")


if __name__ == "__main__":
    unittest.main()
