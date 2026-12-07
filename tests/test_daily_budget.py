"""Unit tests for the Daily $1.00 Net Revenue Budget Target (3:30 PM -> 3:30 PM Asia/Colombo)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from autopilot import main as autopilot_main
from engine.config import AppConfig
from engine.daily_budget import COLOMBO_TZ, compute_daily_budget_status, persist_daily_budget_checkpoint
from engine.db import PipelineDatabase
from engine.models import StoreOrderRecord
from engine.whop_client import parse_whop_webhook_payload


class DailyBudgetTargetTests(unittest.TestCase):
    def _make_config(self, tmp: str) -> AppConfig:
        root = Path(tmp)
        return AppConfig.load(
            root,
            environ={
                "BRAND_NAME": "Faultless AI",
                "AUTHOR_NAME": "Tharusha Nuwansara",
                "TIMEZONE": "Asia/Colombo",
                "WHOP_COMPANY_ID": "biz_Af4z3lgivbct7t",
                "WHOP_STORE_URL": "https://whop.com/tharusha-nuwansara",
                "WHOP_MICRO_CHECKOUT_URL": "https://whop.com/checkout/plan_CAcJaGu00Zr9N/",
                "WHOP_IMPULSE_CHECKOUT_URL": "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/",
                "DAILY_BUDGET_START_ISO": "2026-12-06T15:30:00+05:30",
                "DAILY_BUDGET_TARGET_CENTS": "100",
                "DAILY_BUDGET_CUTOFF_HOUR": "15",
                "DAILY_BUDGET_CUTOFF_MINUTE": "30",
            },
        )

    def test_exact_330pm_colombo_boundary_and_countdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_config(tmp)
            # 2026-12-06 15:36:00 +05:30 -> Cycle #1, 23h 54m 00s remaining until Dec 07 15:30 IST
            now_c1 = datetime(2026, 12, 6, 15, 36, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st1 = compute_daily_budget_status([], cfg, now_utc=now_c1)
            self.assertEqual(st1["target_usd"], 1.0)
            self.assertEqual(st1["active_cycle"]["cycle_num"], 1)
            self.assertEqual(st1["active_cycle"]["countdown_hms"], "23h 54m 00s")
            self.assertEqual(st1["active_cycle"]["remaining_usd"], 1.0)
            self.assertEqual(st1["active_cycle"]["verdict"], "IN PROGRESS")

            # 1 second before tomorrow 3:30 PM -> still Cycle #1 (00h 00m 01s remaining)
            just_before = datetime(2026, 12, 7, 15, 29, 59, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st_before = compute_daily_budget_status([], cfg, now_utc=just_before)
            self.assertEqual(st_before["active_cycle"]["cycle_num"], 1)
            self.assertEqual(st_before["active_cycle"]["countdown_hms"], "00h 00m 01s")

            # Exact 3:30 PM tomorrow -> rolls cleanly into Cycle #2!
            exact_rollover = datetime(2026, 12, 7, 15, 30, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st_c2 = compute_daily_budget_status([], cfg, now_utc=exact_rollover)
            self.assertEqual(st_c2["active_cycle"]["cycle_num"], 2)
            self.assertEqual(st_c2["active_cycle"]["countdown_hms"], "24h 00m 00s")
            self.assertEqual(st_c2["runway"]["completed_cycles"], 1)

    def test_2usd_supporter_tip_clears_daily_1usd_net_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_config(tmp)
            # Verify Whop $2.00 payment classification & net fee math ($2.00 gross -> $0.41 fee -> $1.59 net)
            parsed_tip = parse_whop_webhook_payload(
                {
                    "type": "payment.succeeded",
                    "data": {
                        "id": "pay_tip2_001",
                        "final_amount": 2.00,
                        "currency": "usd",
                        "status": "paid",
                        "created_at": "2026-12-06T11:00:00Z",  # 16:30 IST (inside Cycle #1)
                    },
                }
            )
            self.assertIsNotNone(parsed_tip)
            assert parsed_tip is not None
            self.assertEqual(parsed_tip.sku, "daily-dispatch-supporter-tip")
            self.assertEqual(parsed_tip.gross_cents, 200)
            self.assertEqual(parsed_tip.net_cents, 159)

            now_c1 = datetime(2026, 12, 6, 18, 0, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st = compute_daily_budget_status([parsed_tip], cfg, now_utc=now_c1)
            self.assertTrue(st["active_cycle"]["met_directly"])
            self.assertEqual(st["active_cycle"]["verdict"], "MET DIRECTLY")
            self.assertEqual(st["active_cycle"]["net_usd"], 1.59)
            self.assertEqual(st["active_cycle"]["remaining_usd"], 0.0)
            self.assertEqual(st["runway"]["days_funded"], 1.59)
            self.assertEqual(st["runway"]["surplus_usd"], 0.59)
            self.assertEqual(st["runway"]["streak_days"], 1)

    def test_6usd_pack_funds_5_days_runway_and_excludes_refunds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_config(tmp)
            pack_order = StoreOrderRecord(
                storefront="whop",
                order_id="pay_6pack_c1",
                sku="complete-18day-python-reliability-code-pack",
                product_name="Complete 21-Day Python Reliability Code Pack",
                gross_cents=600,
                fee_cents=64,
                net_cents=536,
                created_at="2026-12-06T12:00:00Z",  # 17:30 IST -> Cycle #1
            )
            refunded_order = StoreOrderRecord(
                storefront="whop",
                order_id="pay_refunded",
                sku="production-agent-automation-kit",
                gross_cents=1400,
                fee_cents=110,
                net_cents=1290,
                refunded=True,
                created_at="2026-12-07T12:00:00Z",
            )
            # Check on Cycle #5 (2026-12-10 16:00 IST -> 4 completed cycles + Cycle #5 active = $5.00 required)
            now_c5 = datetime(2026, 12, 10, 16, 0, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st5 = compute_daily_budget_status([pack_order, refunded_order], cfg, now_utc=now_c5)
            self.assertEqual(st5["active_cycle"]["cycle_num"], 5)
            self.assertEqual(st5["active_cycle"]["net_usd"], 0.0)
            self.assertEqual(st5["active_cycle"]["verdict"], "COVERED BY RUNWAY")
            self.assertEqual(st5["runway"]["days_funded"], 5.36)
            self.assertEqual(st5["runway"]["surplus_usd"], 0.36)
            self.assertEqual(st5["runway"]["streak_days"], 5)

            # On Cycle #6 ($6.00 required vs $5.36 banked), runway needs $0.64 more
            now_c6 = datetime(2026, 12, 11, 16, 0, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            st6 = compute_daily_budget_status([pack_order, refunded_order], cfg, now_utc=now_c6)
            self.assertEqual(st6["active_cycle"]["cycle_num"], 6)
            self.assertEqual(st6["active_cycle"]["verdict"], "IN PROGRESS")
            self.assertEqual(st6["runway"]["surplus_usd"], -0.64)
            self.assertEqual(st6["runway"]["streak_days"], 5)

    def test_persist_checkpoint_and_cli_check_daily_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_config(tmp)
            db = PipelineDatabase(cfg.db_path)
            res = persist_daily_budget_checkpoint(db, cfg)
            self.assertTrue(Path(res["state_path"]).is_file())
            self.assertTrue(Path(res["export_path"]).is_file())
            saved = json.loads(Path(res["state_path"]).read_text(encoding="utf-8"))
            self.assertEqual(saved["target_usd"], 1.0)
            self.assertEqual(saved["cutoff_label"], "3:30 PM Asia/Colombo")
            self.assertEqual(saved["views_target"]["target_views"], 1000)

    def test_2usd_daily_revenue_and_1000_daily_views_dual_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.load(
                Path(tmp),
                environ={
                    "BRAND_NAME": "Faultless AI",
                    "TIMEZONE": "Asia/Colombo",
                    "DAILY_BUDGET_START_ISO": "2026-12-06T15:30:00+05:30",
                    "DAILY_BUDGET_TARGET_CENTS": "200",
                    "DAILY_VIEWS_TARGET": "1000",
                },
            )
            self.assertEqual(cfg.daily_budget_target_cents, 200)
            self.assertEqual(cfg.daily_views_target, 1000)

            db = PipelineDatabase(cfg.db_path)
            db.upsert_channel_metrics(slug="s1", channel="devto", views=361, clicks=6)

            # Rollover into Cycle #2 records 361 as Cycle #2 baseline
            now_c2_start = datetime(2026, 12, 7, 15, 45, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
            chk_start = persist_daily_budget_checkpoint(db, cfg, now_utc=now_c2_start)
            self.assertEqual(chk_start["target_usd"], 2.0)
            self.assertEqual(chk_start["views_target"]["cycle_num"], 2)
            self.assertEqual(chk_start["views_target"]["cycle_baseline_views"], 361)
            self.assertEqual(chk_start["views_target"]["cycle_views_gained"], 0)
            self.assertFalse(chk_start["views_target"]["met_directly"])

            # Add +1,050 new views and 1 x $6 Code Pack ($5.36 net -> funds 2.68 days at $2/day)
            db.upsert_channel_metrics(slug="s1", channel="devto", views=1411, clicks=22)
            db.upsert_store_orders(
                [
                    StoreOrderRecord(
                        storefront="whop",
                        order_id="pay_6pack_c2",
                        sku="complete-18day-python-reliability-code-pack",
                        gross_cents=600,
                        fee_cents=64,
                        net_cents=536,
                        created_at="2026-12-07T11:00:00Z",  # 16:30 IST -> Cycle #2
                    )
                ]
            )
            chk_after = persist_daily_budget_checkpoint(db, cfg, now_utc=now_c2_start)
            self.assertTrue(chk_after["active_cycle"]["met_directly"])
            self.assertEqual(chk_after["runway"]["days_funded"], 2.68)
            self.assertEqual(chk_after["views_target"]["cycle_views_gained"], 1050)
            self.assertTrue(chk_after["views_target"]["met_directly"])
            self.assertEqual(chk_after["views_target"]["verdict"], "MET DIRECTLY")


if __name__ == "__main__":
    unittest.main()
