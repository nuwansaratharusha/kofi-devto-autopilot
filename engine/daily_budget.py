"""Daily $1.00 Net Revenue Budget Target Engine (3:30 PM -> 3:30 PM Asia/Colombo)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

from engine.config import AppConfig
from engine.db import PipelineDatabase, utc_now_iso
from engine.models import StoreOrderRecord

COLOMBO_TZ = timezone(timedelta(hours=5, minutes=30))
DEFAULT_DAILY_BUDGET_START_ISO = "2026-12-06T15:30:00+05:30"
DEFAULT_DAILY_BUDGET_TARGET_CENTS = 100  # configurable via DAILY_BUDGET_TARGET_CENTS (e.g. 200 = $2.00/day)
DEFAULT_DAILY_VIEWS_TARGET = 1000  # configurable via DAILY_VIEWS_TARGET (1,000+ views/day)


def _parse_iso_dt(raw: str) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime."""
    val = str(raw or "").strip()
    if not val:
        return None
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(val)
    except ValueError:
        if len(val) >= 10:
            try:
                dt = datetime.fromisoformat(val[:10] + "T00:00:00+00:00")
            except ValueError:
                return None
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def resolve_anchor_colombo(config: AppConfig) -> datetime:
    """Resolve the 3:30 PM Asia/Colombo anchor epoch for Cycle #1."""
    raw_start = getattr(config, "daily_budget_start_iso", "") or DEFAULT_DAILY_BUDGET_START_ISO
    parsed = _parse_iso_dt(raw_start)
    cutoff_hr = int(getattr(config, "daily_budget_cutoff_hour", 15))
    cutoff_min = int(getattr(config, "daily_budget_cutoff_minute", 30))
    if parsed is None:
        parsed = datetime(2026, 12, 6, cutoff_hr, cutoff_min, 0, tzinfo=COLOMBO_TZ).astimezone(timezone.utc)
    ist = parsed.astimezone(COLOMBO_TZ)
    return ist.replace(hour=cutoff_hr, minute=cutoff_min, second=0, microsecond=0)


def _format_ist_window(start_ist: datetime, end_ist: datetime) -> str:
    s_lbl = start_ist.strftime("%b %d · %I:%M %p").replace(" 0", " ")
    e_lbl = end_ist.strftime("%b %d · %I:%M %p IST").replace(" 0", " ")
    return f"{s_lbl} → {e_lbl}"


def compute_daily_budget_status(
    orders: Sequence[StoreOrderRecord],
    config: AppConfig,
    *,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Compute strict 24h (3:30 PM -> 3:30 PM IST) and cumulative $1/day runway telemetry."""
    eff_now_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_ist = eff_now_utc.astimezone(COLOMBO_TZ)
    anchor_ist = resolve_anchor_colombo(config)
    target_cents = max(1, int(getattr(config, "daily_budget_target_cents", DEFAULT_DAILY_BUDGET_TARGET_CENTS)))
    target_usd = round(target_cents / 100.0, 2)

    if now_ist < anchor_ist:
        completed_cycles = 0
        active_cycle_num = 1
        active_start_ist = anchor_ist
    else:
        elapsed_sec = (now_ist - anchor_ist).total_seconds()
        completed_cycles = max(0, int(elapsed_sec // 86400))
        active_cycle_num = completed_cycles + 1
        active_start_ist = anchor_ist + timedelta(days=completed_cycles)

    active_end_ist = active_start_ist + timedelta(days=1)
    seconds_remaining = max(0, int((active_end_ist - now_ist).total_seconds()))
    hrs_rem, rem = divmod(seconds_remaining, 3600)
    mins_rem, secs_rem = divmod(rem, 60)
    countdown_hms = f"{hrs_rem:02d}h {mins_rem:02d}m {secs_rem:02d}s"
    countdown_short = f"{hrs_rem}h {mins_rem:02d}m"

    # Bucket non-refunded orders by cycle index (1-based from anchor_ist)
    anchor_utc = anchor_ist.astimezone(timezone.utc)
    cycle_buckets: dict[int, dict[str, int]] = {}
    pre_anchor_net_cents = 0

    for order in orders:
        if order.refunded:
            continue
        ord_dt = _parse_iso_dt(order.created_at) or _parse_iso_dt(order.synced_at)
        gc = max(0, int(order.gross_cents or 0))
        fc = max(0, int(order.fee_cents or 0))
        nc = max(0, int(order.net_cents or 0))
        if ord_dt is None or ord_dt < anchor_utc:
            pre_anchor_net_cents += nc
            continue
        c_idx = int((ord_dt - anchor_utc).total_seconds() // 86400) + 1
        if c_idx < 1:
            pre_anchor_net_cents += nc
            continue
        bucket = cycle_buckets.setdefault(
            c_idx,
            {
                "paid_orders": 0,
                "free_orders": 0,
                "gross_cents": 0,
                "fee_cents": 0,
                "net_cents": 0,
            },
        )
        if gc > 0:
            bucket["paid_orders"] += 1
        else:
            bucket["free_orders"] += 1
        bucket["gross_cents"] += gc
        bucket["fee_cents"] += fc
        bucket["net_cents"] += nc

    max_cycle = max([active_cycle_num] + list(cycle_buckets.keys()))
    running_cum_net = 0
    running_cum_gross = 0
    running_cum_fees = 0
    running_paid_orders = 0
    running_free_orders = 0
    streak_days = 0
    cycles_asc: list[dict[str, Any]] = []

    for c_num in range(1, max_cycle + 1):
        c_start_ist = anchor_ist + timedelta(days=c_num - 1)
        c_end_ist = c_start_ist + timedelta(days=1)
        b = cycle_buckets.get(
            c_num,
            {
                "paid_orders": 0,
                "free_orders": 0,
                "gross_cents": 0,
                "fee_cents": 0,
                "net_cents": 0,
            },
        )
        c_net = int(b["net_cents"])
        c_gross = int(b["gross_cents"])
        c_fee = int(b["fee_cents"])
        c_paid = int(b["paid_orders"])
        c_free = int(b["free_orders"])

        running_cum_net += c_net
        running_cum_gross += c_gross
        running_cum_fees += c_fee
        running_paid_orders += c_paid
        running_free_orders += c_free

        req_by_end = c_num * target_cents
        ending_balance_cents = running_cum_net - req_by_end
        is_active = c_num == active_cycle_num
        is_future = c_num > active_cycle_num

        if c_net >= target_cents:
            verdict = "MET DIRECTLY"
            badge_class = "badge-verified"
            covered = True
        elif running_cum_net >= req_by_end:
            verdict = "COVERED BY RUNWAY"
            badge_class = "badge-verified"
            covered = True
        elif is_active or is_future:
            verdict = "IN PROGRESS"
            badge_class = "badge-warn"
            covered = False
        else:
            verdict = "SHORTFALL"
            badge_class = "badge-warn"
            covered = False

        if c_num < active_cycle_num:
            if covered:
                streak_days += 1
            else:
                streak_days = 0
        elif c_num == active_cycle_num and covered:
            streak_days += 1

        cycles_asc.append(
            {
                "cycle_num": c_num,
                "is_active": is_active,
                "window_start_iso": c_start_ist.isoformat(),
                "window_end_iso": c_end_ist.isoformat(),
                "window_label": _format_ist_window(c_start_ist, c_end_ist),
                "paid_orders": c_paid,
                "free_orders": c_free,
                "gross_cents": c_gross,
                "fee_cents": c_fee,
                "net_cents": c_net,
                "gross_usd": round(c_gross / 100.0, 2),
                "fee_usd": round(c_fee / 100.0, 2),
                "net_usd": round(c_net / 100.0, 2),
                "target_usd": target_usd,
                "progress_pct": round(min(100.0, (c_net / float(target_cents)) * 100.0), 1),
                "ending_balance_cents": ending_balance_cents,
                "ending_balance_usd": round(ending_balance_cents / 100.0, 2),
                "verdict": verdict,
                "badge_class": badge_class,
            }
        )

    active_row = next((r for r in cycles_asc if r["cycle_num"] == active_cycle_num), cycles_asc[-1])
    active_net_cents = int(active_row["net_cents"])
    active_remaining_cents = max(0, target_cents - active_net_cents)
    required_through_today_cents = active_cycle_num * target_cents
    surplus_cents = running_cum_net - required_through_today_cents
    days_funded = round(running_cum_net / float(target_cents), 2)
    runway_progress_pct = round(
        min(100.0, (running_cum_net / float(max(1, required_through_today_cents))) * 100.0),
        1,
    )

    # Whop $10.00 Payoneer cashout bridge (10 days x $1.00 net = $10.00 min withdrawal)
    total_banked_net_cents = pre_anchor_net_cents + running_cum_net
    whop_10d_target_cents = 1_000
    whop_10d_progress_pct = round(min(100.0, (total_banked_net_cents / float(whop_10d_target_cents)) * 100.0), 1)
    whop_10d_remaining_usd = round(max(0, whop_10d_target_cents - total_banked_net_cents) / 100.0, 2)

    micro_url = getattr(config, "micro_checkout_url", "") or config.impulse_checkout_url
    sku_multipliers = [
        {
            "label": "$2 Supporter Tip",
            "sku": "daily-dispatch-supporter-tip",
            "gross_usd": 2.0,
            "est_net_usd": 1.59,
            "days_funded": round(159 / float(target_cents), 2),
            "checkout_url": micro_url,
        },
        {
            "label": "$5/mo Patreon Tier",
            "sku": "patreon-supporter-tier",
            "gross_usd": 5.0,
            "est_net_usd": 4.35,
            "days_funded": round(435 / float(target_cents), 2),
            "checkout_url": config.patreon_url or "https://www.patreon.com/NuwansaraT",
        },
        {
            "label": "$6 Complete 21-Day Code Pack",
            "sku": "complete-18day-python-reliability-code-pack",
            "gross_usd": 6.0,
            "est_net_usd": 5.36,
            "days_funded": round(536 / float(target_cents), 2),
            "checkout_url": config.impulse_checkout_url,
        },
        {
            "label": "$14 Pro Starter Kit",
            "sku": "production-agent-automation-kit",
            "gross_usd": 14.0,
            "est_net_usd": 12.90,
            "days_funded": round(1290 / float(target_cents), 2),
            "checkout_url": config.paid_checkout_url,
        },
        {
            "label": "$15 7-Day Challenge",
            "sku": "nasio-7day-ai-automation-challenge-pack",
            "gross_usd": 15.0,
            "est_net_usd": 13.85,
            "days_funded": round(1385 / float(target_cents), 2),
            "checkout_url": config.challenge_checkout_url,
        },
    ]

    return {
        "evaluated_at_utc": eff_now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evaluated_at_colombo": now_ist.strftime("%b %d, %Y · %I:%M %p IST").replace(" 0", " "),
        "timezone": "Asia/Colombo",
        "cutoff_label": "3:30 PM Asia/Colombo",
        "anchor_start_iso": anchor_ist.isoformat(),
        "target_cents": target_cents,
        "target_usd": target_usd,
        "daily_views_target": max(1, int(getattr(config, "daily_views_target", DEFAULT_DAILY_VIEWS_TARGET))),
        "active_cycle": {
            "cycle_num": active_cycle_num,
            "window_start_iso": active_start_ist.isoformat(),
            "window_end_iso": active_end_ist.isoformat(),
            "window_end_label": active_end_ist.strftime("%b %d, %Y · %I:%M %p IST").replace(" 0", " "),
            "window_label": active_row["window_label"],
            "cutoff_epoch_ms": int(active_end_ist.timestamp() * 1000),
            "seconds_remaining": seconds_remaining,
            "countdown_hms": countdown_hms,
            "countdown_short": countdown_short,
            "paid_orders": int(active_row["paid_orders"]),
            "free_orders": int(active_row["free_orders"]),
            "gross_usd": float(active_row["gross_usd"]),
            "fee_usd": float(active_row["fee_usd"]),
            "net_cents": active_net_cents,
            "net_usd": float(active_row["net_usd"]),
            "remaining_cents": active_remaining_cents,
            "remaining_usd": round(active_remaining_cents / 100.0, 2),
            "progress_pct": float(active_row["progress_pct"]),
            "met_directly": active_net_cents >= target_cents,
            "verdict": str(active_row["verdict"]),
            "badge_class": str(active_row["badge_class"]),
        },
        "runway": {
            "completed_cycles": completed_cycles,
            "active_cycle_num": active_cycle_num,
            "cumulative_gross_usd": round(running_cum_gross / 100.0, 2),
            "cumulative_fee_usd": round(running_cum_fees / 100.0, 2),
            "cumulative_net_cents": running_cum_net,
            "cumulative_net_usd": round(running_cum_net / 100.0, 2),
            "paid_orders": running_paid_orders,
            "free_orders": running_free_orders,
            "required_through_today_usd": round(required_through_today_cents / 100.0, 2),
            "days_funded": days_funded,
            "surplus_cents": surplus_cents,
            "surplus_usd": round(surplus_cents / 100.0, 2),
            "progress_pct": runway_progress_pct,
            "streak_days": streak_days,
            "covered_through_today": running_cum_net >= required_through_today_cents,
        },
        "whop_10d_bridge": {
            "target_usd": 10.0,
            "banked_net_usd": round(total_banked_net_cents / 100.0, 2),
            "remaining_usd": whop_10d_remaining_usd,
            "progress_pct": whop_10d_progress_pct,
        },
        "sku_multipliers": sku_multipliers,
        "cycles": list(reversed(cycles_asc[-30:])),
    }


def compute_daily_views_status(
    db: PipelineDatabase,
    config: AppConfig,
    *,
    active_cycle_num: int,
) -> dict[str, Any]:
    """Track 24h (3:30 PM -> 3:30 PM IST) new cross-platform views against `daily_views_target` (default 1,000)."""
    target_views = max(1, int(getattr(config, "daily_views_target", DEFAULT_DAILY_VIEWS_TARGET)))
    current_total_views = sum(max(0, int(m.views or 0)) for m in db.list_channel_metrics())

    ledger_path = config.project_root / "state" / "daily_views_ledger.json"
    baselines: dict[str, int] = {}
    if ledger_path.is_file():
        try:
            raw = json.loads(ledger_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("cycle_baselines"), dict):
                baselines = {str(k): max(0, int(v)) for k, v in raw["cycle_baselines"].items()}
        except (OSError, ValueError, TypeError):
            baselines = {}

    c_key = str(max(1, int(active_cycle_num)))
    if c_key not in baselines:
        baselines[c_key] = 0 if int(active_cycle_num) <= 1 else current_total_views
        try:
            ledger_path.parent.mkdir(parents=True, exist_ok=True)
            ledger_path.write_text(
                json.dumps({"cycle_baselines": baselines, "updated_at": utc_now_iso()}, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    baseline_views = min(baselines.get(c_key, 0), current_total_views)
    gained_views = max(0, current_total_views - baseline_views)
    remaining_views = max(0, target_views - gained_views)
    progress_pct = round(min(100.0, (gained_views / float(target_views)) * 100.0), 1)
    met_directly = gained_views >= target_views

    return {
        "target_views": target_views,
        "cycle_num": max(1, int(active_cycle_num)),
        "cycle_baseline_views": baseline_views,
        "current_total_views": current_total_views,
        "cycle_views_gained": gained_views,
        "remaining_views": remaining_views,
        "progress_pct": progress_pct,
        "met_directly": met_directly,
        "verdict": "MET DIRECTLY" if met_directly else "IN PROGRESS",
        "badge_class": "badge-verified" if met_directly else "badge-warn",
    }


def persist_daily_budget_checkpoint(
    db: PipelineDatabase,
    config: AppConfig,
    *,
    now_utc: Optional[datetime] = None,
) -> dict[str, Any]:
    """Compute and persist the Daily Revenue & Views Target ledger + 24h reach forecast to state/ and exports/."""
    from engine.reach_forecast import compute_24h_reach_forecast

    orders = db.list_store_orders()
    status = compute_daily_budget_status(orders, config, now_utc=now_utc)
    views_status = compute_daily_views_status(
        db,
        config,
        active_cycle_num=int(status["active_cycle"]["cycle_num"]),
    )
    reach_forecast = compute_24h_reach_forecast(db, config, now_utc=now_utc, daily_budget=status)
    state_path = config.project_root / "state" / "daily_budget_target.json"
    export_path = config.exports_dir / "reports" / "daily_budget_target.json"
    payload = {
        "updated_at": utc_now_iso(),
        **status,
        "views_target": views_status,
        "reach_forecast": reach_forecast,
    }
    for path in (state_path, export_path):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass
    return {
        **payload,
        "state_path": str(state_path),
        "export_path": str(export_path),
    }
