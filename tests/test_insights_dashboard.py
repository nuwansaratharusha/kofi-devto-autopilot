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
from engine.config import AppConfig
from engine.dashboard import build_insights_payload, write_static_dashboard
from engine.db import PipelineDatabase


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


if __name__ == "__main__":
    unittest.main()
