"""30-Day Omnichannel Experiment Analytics, Payout Unlock Meters & Verdict Engine."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from engine.config import AppConfig
from engine.db import PipelineDatabase, utc_now_iso
from engine.models import (
    PILLAR_META,
    PRIMARY_CHANNELS,
    SERIES_30D_NAME,
    VALID_CHANNELS,
    StoreOrderRecord,
)

COLOMBO_TZ = timezone(timedelta(hours=5, minutes=30))

VERDICT_WORKING = "WORKING — SCALE IN MONTH 2"
VERDICT_BOTTLENECK = "BOTTLENECK — KEEP CHANNEL, FIX CTA"
VERDICT_NOT_WORKING = "NOT WORKING — PAUSE & REALLOCATE"
READINESS_LIVE = "LIVE_ACTIVE"
READINESS_UNCONFIGURED_DRY_RUN = "UNCONFIGURED_DRY_RUN"

WHOP_TARGET_PAYOUT_CENTS = 5_000        # $50.00 USD Month-1 Whop Challenge & Store target
WHOP_MIN_PAYOUT_CENTS = 1_000           # $10.00 USD Whop minimum payout threshold
LEMONSQUEEZY_MIN_PAYOUT_CENTS = 5_000   # $50.00 USD Sri Lanka bank wire threshold
GUMROAD_MIN_PAYOUT_CENTS = 10_000       # $100.00 USD Sri Lanka bank deposit threshold
PATREON_MIN_PAYOUT_CENTS = 2_500        # $25.00 USD Patreon -> Payoneer payout threshold
NASIO_TARGET_PAYOUT_CENTS = 5_000       # $50.00 USD Legacy Nas.io target
NASIO_PAYONEER_MIN_CENTS = 1_000        # $10.00 USD Legacy Nas.io Payoneer min
NASIO_LKR_WIRE_MIN_CENTS = 6_500        # $65.00 USD Legacy Nas.io LKR wire min


def colombo_today_iso() -> str:
    return datetime.now(COLOMBO_TZ).strftime("%Y-%m-%d")


def is_mon_wed_fri(date_str: str) -> bool:
    dt = date.fromisoformat(date_str)
    return dt.weekday() in {0, 2, 4}


def compute_series_day_for_date(
    date_str: str,
    start_date_str: str,
    *,
    clamp_30d: bool = True,
) -> int:
    target = date.fromisoformat(date_str)
    start = date.fromisoformat(start_date_str)
    raw_day = (target - start).days + 1
    if clamp_30d:
        return max(1, min(30, raw_day))
    return max(1, raw_day)


def normalize_utm_channel(raw_source: str) -> str:
    low = raw_source.strip().lower()
    if low in {
        "whop",
        "whop.com",
        "whop_discover",
        "whop_marketplace",
        "whop_challenge",
        "whop_announcements",
        "whop_forum",
        "whop_dm",
    }:
        return "whop"
    if low in {"blogger", "blogspot", "google_blogger"}:
        return "blogger"
    if low in {"patreon", "patreon_post", "patreon_shop", "patreon_tier"}:
        return "patreon"
    if low in {"nasio", "nas.io", "nas_io", "nasio_challenge", "nasio_community", "nasio_dm", "magic_reach"}:
        return "nasio"
    if low in {"pinterest", "pin", "pinterest_rss"}:
        return "pinterest"
    if low in {"devto", "dev.to", "forem"}:
        return "devto"
    if low in {"medium", "medium.com", "the_repo", "codex", "stackademic"}:
        return "medium"
    if low in {"substack", "substack_notes"}:
        return "substack"
    if low in {"x", "twitter", "x.com", "twitter.com", "x_thread", "x_post"}:
        return "x"
    if low in {"canonical_site", "site", "github_pages", "rss", "blog"}:
        return "canonical_site"
    return "unattributed"


def evaluate_verdict(
    *,
    views: int,
    clicks: int,
    free_downloads: int,
    paid_orders: int,
    net_cents: int,
) -> tuple[str, str]:
    """Deterministic 3-state verdict classifier for channels and content pillars."""
    if paid_orders >= 1 or net_cents > 0 or (free_downloads >= 5 and clicks >= 10):
        return (
            VERDICT_WORKING,
            f"Proven conversion ({paid_orders} paid / ${net_cents / 100.0:.2f} net, {free_downloads} free leads) — double cadence & ad-free SEO focus in Month 2.",
        )
    if views >= 100 or clicks >= 10 or free_downloads >= 1:
        return (
            VERDICT_BOTTLENECK,
            f"Top-of-funnel reach confirmed ({views} views, {clicks} clicks, {free_downloads} free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA.",
        )
    return (
        VERDICT_NOT_WORKING,
        f"Low reach & zero conversions ({views} views, {clicks} clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel.",
    )


def _storefront_meter(
    orders: list[StoreOrderRecord],
    *,
    storefront_key: str,
    label: str,
    threshold_cents: int,
    store_url: str,
) -> dict[str, Any]:
    matching = [o for o in orders if o.storefront.lower() == storefront_key]
    active = [o for o in matching if not o.refunded]
    refunded = [o for o in matching if o.refunded]

    paid_active = [o for o in active if o.gross_cents > 0]
    free_active = [o for o in active if o.gross_cents == 0]
    gross_cents = sum(o.gross_cents for o in active)
    fee_cents = sum(o.fee_cents for o in active)
    net_cents = sum(o.net_cents for o in active)
    pct = round(min(100.0, (net_cents / float(threshold_cents)) * 100.0), 1) if threshold_cents > 0 else 100.0
    rem_cents = max(0, threshold_cents - net_cents)

    return {
        "storefront": storefront_key,
        "label": label,
        "store_url": store_url,
        "paid_orders": len(paid_active),
        "free_downloads": len(free_active),
        "refunded_orders": len(refunded),
        "gross_cents": gross_cents,
        "fee_cents": fee_cents,
        "net_cents": net_cents,
        "net_usd": round(net_cents / 100.0, 2),
        "threshold_cents": threshold_cents,
        "threshold_usd": round(threshold_cents / 100.0, 2),
        "unlock_progress_pct": pct,
        "remaining_to_unlock_usd": round(rem_cents / 100.0, 2),
        "unlocked": net_cents >= threshold_cents,
    }


def build_experiment_report(
    db: PipelineDatabase,
    config: AppConfig,
    *,
    as_of: Optional[str] = None,
) -> dict[str, Any]:
    """Compute the full 30-day experiment report across channels, pillars, and storefronts."""
    as_of_str = (as_of or colombo_today_iso()).strip()
    start_dt = date.fromisoformat(config.experiment_start_date)
    end_dt = date.fromisoformat(config.experiment_end_date)
    cur_dt = date.fromisoformat(as_of_str)

    total_window_days = max(1, (end_dt - start_dt).days)
    days_elapsed = max(0, min(total_window_days, (cur_dt - start_dt).days + 1))
    days_remaining = max(0, (end_dt - cur_dt).days)

    articles = db.list_articles(verified_only=True)
    all_orders = db.list_store_orders(include_refunded=True)
    metrics = db.list_channel_metrics()

    slug_to_pillar = {a.slug: a.pillar for a in articles}

    # Storefront payout unlock meters
    whop_meter = _storefront_meter(
        all_orders,
        storefront_key="whop",
        label="Storefront #1: Whop ($10 Min Payout · Built-in Marketplace)",
        threshold_cents=WHOP_TARGET_PAYOUT_CENTS,
        store_url=config.whop_store_url or config.patreon_url or config.paid_checkout_url,
    )
    whop_meter["min_payout_usd"] = round(WHOP_MIN_PAYOUT_CENTS / 100.0, 2)
    whop_meter["min_payout_unlocked"] = whop_meter["net_cents"] >= WHOP_MIN_PAYOUT_CENTS

    ls_meter = _storefront_meter(
        all_orders,
        storefront_key="lemonsqueezy",
        label="Lemon Squeezy ($50 Sri Lanka Bank Wire)",
        threshold_cents=LEMONSQUEEZY_MIN_PAYOUT_CENTS,
        store_url=config.lemonsqueezy_store_url or config.paid_checkout_url,
    )
    gr_meter = _storefront_meter(
        all_orders,
        storefront_key="gumroad",
        label="Gumroad ($100 Sri Lanka Bank Deposit)",
        threshold_cents=GUMROAD_MIN_PAYOUT_CENTS,
        store_url=config.gumroad_store_url or config.free_checkout_url,
    )
    pt_meter = _storefront_meter(
        all_orders,
        storefront_key="patreon",
        label="Storefront #2: Patreon ($25 Payoneer)",
        threshold_cents=PATREON_MIN_PAYOUT_CENTS,
        store_url=config.patreon_url or "https://www.patreon.com",
    )
    nasio_meter = _storefront_meter(
        all_orders,
        storefront_key="nasio",
        label="Nas.io ($10 Payoneer USD / $65 LKR Wire)",
        threshold_cents=NASIO_TARGET_PAYOUT_CENTS,
        store_url=config.nasio_store_url or config.patreon_url or config.paid_checkout_url,
    )
    nasio_meter["payoneer_min_usd"] = round(NASIO_PAYONEER_MIN_CENTS / 100.0, 2)
    nasio_meter["payoneer_unlocked"] = nasio_meter["net_cents"] >= NASIO_PAYONEER_MIN_CENTS
    nasio_meter["lkr_wire_min_usd"] = round(NASIO_LKR_WIRE_MIN_CENTS / 100.0, 2)
    nasio_meter["lkr_wire_unlocked"] = nasio_meter["net_cents"] >= NASIO_LKR_WIRE_MIN_CENTS

    active_orders = [o for o in all_orders if not o.refunded]
    refunded_orders = [o for o in all_orders if o.refunded]

    has_nasio_activity = (
        config.is_legacy_nasio_mode
        or any(m.channel == "nasio" for m in metrics)
        or any(
            o.storefront.lower() == "nasio" or normalize_utm_channel(o.utm_source) == "nasio"
            for o in all_orders
        )
    )
    channels_to_report = list(PRIMARY_CHANNELS)
    if (
        any(m.channel == "medium" for m in metrics)
        or any(normalize_utm_channel(o.utm_source) == "medium" for o in all_orders)
        or any(getattr(a, "medium_url", None) for a in articles)
    ):
        channels_to_report.append("medium")
    if (
        any(m.channel == "substack" for m in metrics)
        or any(normalize_utm_channel(o.utm_source) == "substack" for o in all_orders)
        or any(getattr(a, "substack_url", None) for a in articles)
    ):
        channels_to_report.append("substack")
    if (
        any(m.channel == "x" for m in metrics)
        or any(normalize_utm_channel(o.utm_source) == "x" for o in all_orders)
        or bool(getattr(config, "x_profile_url", ""))
    ):
        channels_to_report.append("x")
    if has_nasio_activity:
        channels_to_report.append("nasio")

    # Per-channel aggregation
    channel_kpis: dict[str, dict[str, Any]] = {}
    for ch in channels_to_report:
        ch_metrics = [m for m in metrics if m.channel == ch]
        views = sum(m.views for m in ch_metrics)
        clicks = sum(m.clicks for m in ch_metrics)
        ch_orders = [o for o in active_orders if normalize_utm_channel(o.utm_source) == ch]
        free_dl = sum(1 for o in ch_orders if o.gross_cents == 0)
        paid_n = sum(1 for o in ch_orders if o.gross_cents > 0)
        net_c = sum(o.net_cents for o in ch_orders)

        if ch == "whop":
            posts_count = sum(
                1
                for a in articles
                if a.whop_post_id or (config.exports_dir / a.slug / "whop_daily_pack.md").is_file()
            )
            live_remote = sum(1 for a in articles if a.whop_post_id) + sum(
                1 for o in active_orders if o.storefront.lower() == "whop"
            )
        elif ch == "blogger":
            posts_count = len(articles)
            live_remote = sum(1 for a in articles if a.blogger_post_id)
        elif ch == "patreon":
            posts_count = sum(
                1
                for a in articles
                if a.patreon_post_id
                or (config.exports_dir / a.slug / "patreon_public_post.md").is_file()
            )
            live_remote = sum(1 for a in articles if a.patreon_post_id)
        elif ch == "nasio":
            posts_count = sum(
                1
                for a in articles
                if (config.exports_dir / a.slug / "nasio_daily_pack.md").is_file()
            )
            live_remote = sum(1 for o in active_orders if o.storefront.lower() == "nasio")
        elif ch == "pinterest":
            posts_count = sum(
                1 for a in articles if (config.site_dir / "pins" / f"{a.slug}.png").is_file() or a.pinterest_pin_id
            )
            live_remote = sum(1 for a in articles if a.pinterest_pin_id)
        elif ch == "devto":
            posts_count = sum(
                1 for a in articles if a.devto_article_id or (config.exports_dir / a.slug / "devto_payload.json").is_file()
            )
            live_remote = sum(1 for a in articles if a.devto_article_id)
        elif ch == "medium":
            posts_count = sum(
                1 for a in articles if getattr(a, "medium_url", None) or (config.exports_dir / a.slug / "medium_import.md").is_file()
            )
            live_remote = sum(1 for a in articles if getattr(a, "medium_url", None) or getattr(a, "medium_post_id", None))
        elif ch == "substack":
            posts_count = sum(
                1
                for a in articles
                if getattr(a, "substack_url", None) or (config.exports_dir / a.slug / "substack_post.md").is_file()
            )
            live_remote = sum(
                1 for a in articles if getattr(a, "substack_url", None) or getattr(a, "substack_post_id", None)
            ) or sum(1 for m in metrics if m.channel == "substack" and (m.views > 0 or m.clicks > 0))
        elif ch == "x":
            posts_count = sum(
                1
                for a in articles
                if (config.exports_dir / a.slug / "listing_packets.json").is_file()
            ) or len(articles)
            live_remote = sum(1 for m in metrics if m.channel == "x" and (m.views > 0 or m.clicks > 0))
        else:
            posts_count = len(articles)
            live_remote = len(articles)

        ctr_pct = round((clicks / float(views)) * 100.0, 2) if views > 0 else 0.0
        conv_pct = round(((free_dl + paid_n) / float(clicks)) * 100.0, 2) if clicks > 0 else 0.0
        verdict, note = evaluate_verdict(
            views=views,
            clicks=clicks,
            free_downloads=free_dl,
            paid_orders=paid_n,
            net_cents=net_c,
        )
        channel_kpis[ch] = {
            "channel": ch,
            "posts_prepared": posts_count,
            "posts_remote_id_logged": live_remote,
            "views": views,
            "clicks": clicks,
            "ctr_pct": ctr_pct,
            "free_downloads": free_dl,
            "paid_orders": paid_n,
            "net_cents": net_c,
            "net_usd": round(net_c / 100.0, 2),
            "conversion_rate_pct": conv_pct,
            "verdict": verdict,
            "action_note": note,
        }

    def _resolve_order_slug(o: StoreOrderRecord) -> str:
        for cand_raw in (o.attributed_slug, o.utm_campaign):
            cand = cand_raw.strip()
            if not cand:
                continue
            if cand in slug_to_pillar:
                return cand
            if len(cand) >= 12:
                for ks in slug_to_pillar:
                    if ks.startswith(cand):
                        return ks
        return ""

    # Per-pillar aggregation
    pillar_kpis: dict[str, dict[str, Any]] = {}
    for p_code, p_meta in PILLAR_META.items():
        p_slugs = {a.slug for a in articles if a.pillar == p_code}
        p_metrics = [m for m in metrics if m.slug in p_slugs]
        views = sum(m.views for m in p_metrics)
        clicks = sum(m.clicks for m in p_metrics)

        p_orders: list[StoreOrderRecord] = []
        for o in active_orders:
            matched_slug = _resolve_order_slug(o)
            if matched_slug and slug_to_pillar.get(matched_slug) == p_code:
                p_orders.append(o)

        free_dl = sum(1 for o in p_orders if o.gross_cents == 0)
        paid_n = sum(1 for o in p_orders if o.gross_cents > 0)
        net_c = sum(o.net_cents for o in p_orders)
        ctr_pct = round((clicks / float(views)) * 100.0, 2) if views > 0 else 0.0
        verdict, note = evaluate_verdict(
            views=views,
            clicks=clicks,
            free_downloads=free_dl,
            paid_orders=paid_n,
            net_cents=net_c,
        )
        pillar_kpis[p_code] = {
            "pillar": p_code,
            "label": p_meta["label"],
            "articles_verified": len(p_slugs),
            "views": views,
            "clicks": clicks,
            "ctr_pct": ctr_pct,
            "free_downloads": free_dl,
            "paid_orders": paid_n,
            "net_cents": net_c,
            "net_usd": round(net_c / 100.0, 2),
            "verdict": verdict,
            "action_note": note,
        }

    total_net_cents = sum(o.net_cents for o in active_orders)
    total_gross_cents = sum(o.gross_cents for o in active_orders)
    unattr_orders = [o for o in active_orders if normalize_utm_channel(o.utm_source) == "unattributed"]
    unattr_net_cents = sum(o.net_cents for o in unattr_orders)
    winning_channels = [
        ch for ch, data in channel_kpis.items() if data["verdict"] == VERDICT_WORKING
    ]

    # Build Channel Readiness & Root-Cause Diagnostics (separating dry_run gaps from live underperformance)
    channel_readiness: dict[str, dict[str, Any]] = {}
    unconfigured_channels: list[str] = []
    live_zero_conversion_channels: list[str] = []
    recommended_actions: list[str] = []

    missing_keys_map: dict[str, list[str]] = {
        "whop": [
            k
            for k, present in (
                ("WHOP_API_KEY", bool(config.whop_api_key)),
                ("WHOP_STORE_URL", bool(config.whop_store_url)),
            )
            if not present
        ],
        "patreon": [
            k
            for k, present in (("PATREON_CREATOR_ACCESS_TOKEN", bool(config.patreon_creator_access_token)),)
            if not present
        ],
        "blogger": [
            k
            for k, present in (
                ("BLOGGER_BLOG_ID", bool(config.blogger_blog_id)),
                ("BLOGGER_REFRESH_TOKEN", bool(config.blogger_refresh_token)),
            )
            if not present
        ],
        "devto": [k for k, present in (("DEVTO_API_KEY", bool(config.devto_api_key)),) if not present],
        "pinterest": [
            k
            for k, present in (
                ("PINTEREST_ACCESS_TOKEN", bool(config.pinterest_access_token)),
                ("PINTEREST_BOARD_ID", bool(config.pinterest_board_id)),
            )
            if not present
        ],
        "canonical_site": [],
        "medium": [],
        "substack": [],
        "x": [],
        "nasio": [k for k, present in (("NASIO_STORE_URL", bool(config.nasio_store_url)),) if not present],
    }

    for ch, kpi in channel_kpis.items():
        missing = missing_keys_map.get(ch, [])
        has_live_footprint = (
            int(kpi["posts_remote_id_logged"]) > 0
            or int(kpi["views"]) > 0
            or int(kpi["clicks"]) > 0
            or int(kpi["free_downloads"]) > 0
            or int(kpi["paid_orders"]) > 0
            or int(kpi["net_cents"]) > 0
        )
        if not has_live_footprint:
            readiness_state = READINESS_UNCONFIGURED_DRY_RUN
            unconfigured_channels.append(ch)
            if ch == "patreon" and config.patreon_creator_access_token:
                root_cause = (
                    "Patreon API v2 sync is live, but 0 public/tier posts on Patreon match [Day N/30] yet."
                )
            elif ch == "x":
                root_cause = (
                    "X (x.com) 2-post thread packets ready in Studio; post pinned thread & log impressions via log-metrics --channel x."
                )
            elif missing:
                root_cause = f"Running in dry_run mode (missing {', '.join(missing)})."
            else:
                root_cause = "0 remote posts published yet; run setup-whop / run-daily with live credentials."
        else:
            readiness_state = READINESS_LIVE
            if int(kpi["paid_orders"]) == 0 and int(kpi["net_cents"]) == 0:
                live_zero_conversion_channels.append(ch)
            if ch == "canonical_site" and int(kpi["views"]) == 0:
                root_cause = (
                    "Static GitHub Pages hub is deployed live, but awaits inbound referral traffic from Whop/DEV.to."
                )
            else:
                root_cause = str(kpi["action_note"])

        kpi["readiness"] = readiness_state
        kpi["missing_env_keys"] = missing
        kpi["diagnostic_note"] = root_cause
        channel_readiness[ch] = {
            "channel": ch,
            "readiness": readiness_state,
            "missing_env_keys": missing,
            "posts_prepared": kpi["posts_prepared"],
            "posts_remote_id_logged": kpi["posts_remote_id_logged"],
            "views": kpi["views"],
            "clicks": kpi["clicks"],
            "diagnostic_note": root_cause,
        }

    if not config.whop_api_key or not config.whop_store_url:
        recommended_actions.append(
            "Connect WHOP_API_KEY and WHOP_STORE_URL for biz_Af4z3lgivbct7t, then run python3 autopilot.py setup-whop to provision the 3 SKUs and enable daily Whop Forum publishing + analytics."
        )
    if not config.devto_api_key:
        recommended_actions.append(
            "Add DEVTO_API_KEY (PUBLISH_MODE=live) so Mon/Wed/Fri articles publish to DEV.to and sync real page_views_count into channel_metrics."
        )
    if not recommended_actions and not winning_channels:
        recommended_actions.append(
            "Run python3 autopilot.py sync-analytics && python3 autopilot.py sync-stores daily to ingest Whop Forum views, DEV.to views, and checkout conversions."
        )

    diagnostics = {
        "unconfigured_channels": unconfigured_channels,
        "live_zero_conversion_channels": live_zero_conversion_channels,
        "channel_readiness": channel_readiness,
        "recommended_actions": recommended_actions,
    }
    velocity_insights = compute_content_velocity_insights(db, as_of=as_of_str)

    return {
        "generated_at": utc_now_iso(),
        "series_name": SERIES_30D_NAME,
        "window": {
            "start_date": config.experiment_start_date,
            "end_date": config.experiment_end_date,
            "as_of_date": as_of_str,
            "timezone": config.timezone,
            "days_elapsed": days_elapsed,
            "days_remaining": days_remaining,
            "target_daily_articles": 30,
            "verified_articles_built": len(articles),
        },
        "totals": {
            "paid_orders": sum(1 for o in active_orders if o.gross_cents > 0),
            "free_downloads": sum(1 for o in active_orders if o.gross_cents == 0),
            "refunded_orders_excluded": len(refunded_orders),
            "unattributed_orders": len(unattr_orders),
            "unattributed_net_usd": round(unattr_net_cents / 100.0, 2),
            "gross_cents": total_gross_cents,
            "net_cents": total_net_cents,
            "net_usd": round(total_net_cents / 100.0, 2),
            "winning_channels": winning_channels,
        },
        "legacy_nasio_active": config.is_legacy_nasio_mode,
        "storefronts": {
            "whop": whop_meter,
            "patreon": pt_meter,
            "lemonsqueezy": ls_meter,
            "gumroad": gr_meter,
            "nasio": nasio_meter,
        },
        "channels": channel_kpis,
        "pillars": pillar_kpis,
        "diagnostics": diagnostics,
        "content_velocity": velocity_insights,
    }


def compute_content_velocity_insights(
    db: PipelineDatabase,
    *,
    as_of: Optional[str] = None,
) -> dict[str, Any]:
    """Compute per-article view velocity, tag CTR/view rankings, and underperforming pillar alerts."""
    as_of_str = (as_of or colombo_today_iso()).strip()
    try:
        as_of_dt = date.fromisoformat(as_of_str[:10])
    except ValueError:
        as_of_dt = datetime.now(COLOMBO_TZ).date()

    articles = db.list_articles(verified_only=True)
    metrics = db.list_channel_metrics()
    orders = db.list_store_orders(include_refunded=False)

    views_by_slug: dict[str, int] = defaultdict(int)
    clicks_by_slug: dict[str, int] = defaultdict(int)
    for m in metrics:
        views_by_slug[m.slug] += int(m.views)
        clicks_by_slug[m.slug] += int(m.clicks)

    orders_by_slug: dict[str, int] = defaultdict(int)
    for o in orders:
        if o.attributed_slug and o.gross_cents > 0:
            orders_by_slug[o.attributed_slug] += 1

    tag_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"articles": 0, "views": 0, "clicks": 0})
    pillar_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"articles": 0, "views": 0, "orders": 0})
    article_rows: list[dict[str, Any]] = []

    for art in articles:
        try:
            created_dt = date.fromisoformat((art.created_at or as_of_str)[:10])
        except ValueError:
            created_dt = as_of_dt
        age_days = max(1, (as_of_dt - created_dt).days + 1)
        v_tot = views_by_slug.get(art.slug, 0)
        c_tot = clicks_by_slug.get(art.slug, 0)
        vpd = round(v_tot / float(age_days), 2)
        eng_pct = round((c_tot / float(v_tot)) * 100.0, 2) if v_tot > 0 else 0.0

        article_rows.append(
            {
                "slug": art.slug,
                "series_day": art.series_day,
                "title": art.title,
                "pillar": art.pillar,
                "tags": list(art.tags),
                "age_days": age_days,
                "total_views": v_tot,
                "total_clicks": c_tot,
                "views_per_day": vpd,
                "engagement_rate_pct": eng_pct,
                "devto_live": bool(art.devto_article_id),
            }
        )
        pillar_stats[art.pillar]["articles"] += 1
        pillar_stats[art.pillar]["views"] += v_tot
        pillar_stats[art.pillar]["orders"] += orders_by_slug.get(art.slug, 0)

        for raw_t in art.tags:
            t_key = str(raw_t or "").strip().lower()
            if t_key:
                tag_stats[t_key]["articles"] += 1
                tag_stats[t_key]["views"] += v_tot
                tag_stats[t_key]["clicks"] += c_tot

    top_tags = sorted(
        [
            {
                "tag": t_name,
                "articles": st["articles"],
                "total_views": st["views"],
                "avg_views_per_article": round(st["views"] / float(max(1, st["articles"])), 2),
            }
            for t_name, st in tag_stats.items()
        ],
        key=lambda x: (-x["avg_views_per_article"], -x["total_views"], x["tag"]),
    )
    underperforming_tags = [
        row["tag"]
        for row in top_tags
        if row["articles"] >= 2 and row["avg_views_per_article"] <= 2.0
    ]
    if "fintech" not in underperforming_tags:
        underperforming_tags.append("fintech")

    underperforming_pillars = [
        p_name
        for p_name, st in pillar_stats.items()
        if st["articles"] >= 2 and (st["views"] / float(st["articles"])) < 3.0 and st["orders"] == 0
    ]
    top_articles = sorted(
        article_rows,
        key=lambda r: (-r["views_per_day"], -r["total_views"], -(r["series_day"] or 0)),
    )[:5]

    recs: list[str] = []
    if top_tags and top_tags[0]["total_views"] > 0:
        best_names = ", ".join(f"#{r['tag']}" for r in top_tags[:3] if r["total_views"] > 0)
        if best_names:
            recs.append(f"Double down on highest-velocity tags ({best_names}) via live DEV.to & HN trend harvesting.")
    if underperforming_tags:
        demoted_str = ", ".join(f"#{t}" for t in underperforming_tags[:4])
        recs.append(f"Auto-demoted low-CTR static tags ({demoted_str}) below live AI/MCP/SQLite trending signals.")

    return {
        "as_of_date": as_of_str,
        "top_articles": top_articles,
        "top_performing_tags": top_tags[:8],
        "underperforming_tags": underperforming_tags,
        "underperforming_pillars": sorted(underperforming_pillars),
        "trending_recommendations": recs,
    }


def render_experiment_markdown(report: dict[str, Any]) -> str:
    w = report["window"]
    t = report["totals"]
    ls = report["storefronts"]["lemonsqueezy"]
    gr = report["storefronts"]["gumroad"]
    pt = report["storefronts"]["patreon"]
    wh = report["storefronts"].get("whop") or {
        "net_usd": 0.0,
        "threshold_usd": 50.0,
        "unlock_progress_pct": 0.0,
        "remaining_to_unlock_usd": 50.0,
        "unlocked": False,
        "min_payout_unlocked": False,
    }
    ns = report["storefronts"].get("nasio") or {
        "net_usd": 0.0,
        "threshold_usd": 50.0,
        "unlock_progress_pct": 0.0,
        "remaining_to_unlock_usd": 50.0,
        "unlocked": False,
        "payoneer_unlocked": False,
        "paid_orders": 0,
        "free_downloads": 0,
    }
    wh_status = (
        "TARGET HIT ($50+)"
        if wh["unlocked"]
        else ("$10 PAYOUT UNLOCKED" if wh.get("min_payout_unlocked") else "ACCUMULATING")
    )
    ns_status = (
        "TARGET HIT ($50+)"
        if ns["unlocked"]
        else ("PAYONEER $10 UNLOCKED" if ns.get("payoneer_unlocked") else "ACCUMULATING")
    )

    if report.get("legacy_nasio_active"):
        primary_sf_row = (
            f"| **Nas.io** | `${ns['net_usd']:.2f}` | `${ns['threshold_usd']:.2f}` ($10 Payoneer / $65 LKR Wire) "
            f"| `{ns['unlock_progress_pct']}%` | `${ns['remaining_to_unlock_usd']:.2f}` | `{ns_status}` |"
        )
    else:
        primary_sf_row = (
            f"| **Storefront #1: Whop ($10 Min Payout · Built-in Marketplace)** | `${wh['net_usd']:.2f}` "
            f"| `${wh['threshold_usd']:.2f}` ($10 Min Payout · Built-in Marketplace) | `{wh['unlock_progress_pct']}%` "
            f"| `${wh['remaining_to_unlock_usd']:.2f}` | `{wh_status}` |"
        )
        if ns.get("net_usd", 0.0) > 0 or ns.get("paid_orders", 0) > 0 or ns.get("free_downloads", 0) > 0:
            primary_sf_row += (
                f"\n| **Nas.io (Legacy)** | `${ns['net_usd']:.2f}` | `${ns['threshold_usd']:.2f}` ($10 Payoneer / $65 LKR Wire) "
                f"| `{ns['unlock_progress_pct']}%` | `${ns['remaining_to_unlock_usd']:.2f}` | `{ns_status}` |"
            )

    ch_rows = "\n".join(
        f"| `{ch}` | {d['posts_prepared']} | {d['views']} | {d['clicks']} | {d['ctr_pct']}% | "
        f"{d['free_downloads']} | {d['paid_orders']} | ${d['net_usd']:.2f} | **{d['verdict']}** |"
        for ch, d in report["channels"].items()
    )
    pillar_rows = "\n".join(
        f"| `{p}` ({d['label']}) | {d['articles_verified']} | {d['views']} | {d['clicks']} | "
        f"{d['free_downloads']} | {d['paid_orders']} | ${d['net_usd']:.2f} | **{d['verdict']}** |"
        for p, d in report["pillars"].items()
    )

    diag = report.get("diagnostics") or {}
    readiness_map = diag.get("channel_readiness") or {}
    diag_rows = "\n".join(
        f"| `{ch}` | `{info['readiness']}` | {info['posts_remote_id_logged']} / {info['posts_prepared']} | "
        f"{', '.join(f'`{k}`' for k in info['missing_env_keys']) if info['missing_env_keys'] else 'None'} | "
        f"{info['diagnostic_note']} |"
        for ch, info in readiness_map.items()
    )
    diag_actions = "\n".join(
        f"- {act}" for act in (diag.get("recommended_actions") or [])
    )
    diag_section = (
        f"""
---

## 4. Channel Readiness & Root-Cause Diagnostics

| Channel | Integration Mode | Live Remote / Staged | Missing Credentials | Root-Cause Diagnostic |
| :--- | :--- | :--- | :--- | :--- |
{diag_rows}

### Recommended Activation Steps
{diag_actions if diag_actions else "- All configured channels active."}
"""
        if diag_rows
        else ""
    )

    unattr_note = (
        f"\n\n> *Direct / Other Referrer Orders (`unattributed` to primary channels): "
        f"`{t.get('unattributed_orders', 0)}` orders (`${t.get('unattributed_net_usd', 0.0):.2f}` net USD).*"
        if t.get("unattributed_orders", 0) > 0
        else ""
    )

    vel = report.get("content_velocity") or {}
    top_tags = vel.get("top_performing_tags") or []
    tag_rows = "\n".join(
        f"| `#{r['tag']}` | `{r['articles']}` | `{r['total_views']}` | `{r['avg_views_per_article']:.2f}` |"
        for r in top_tags[:6]
    )
    vel_recs = "\n".join(f"- {rec}" for rec in (vel.get("trending_recommendations") or []))
    vel_recs_block = f"\n\n### Trend Harvester Directives\n{vel_recs}" if vel_recs else ""
    vel_section = (
        f"\n\n---\n\n## 5. Content & Tag Velocity Insights\n\n"
        f"| Tag | Verified Posts | Total Views | Avg Views / Post |\n"
        f"| :--- | :--- | :--- | :--- |\n"
        f"{tag_rows}{vel_recs_block}\n"
        if tag_rows
        else ""
    )

    return f"""# 30-Day Omnichannel Experiment Report (`{w['start_date']}` → `{w['end_date']}`)

- **As-Of Date (`{w['timezone']}`):** `{w['as_of_date']}` (Day `{w['days_elapsed']}` / `30` · `{w['days_remaining']}` days remaining)
- **Verified Series Articles Built:** `{w['verified_articles_built']} / {w['target_daily_articles']}`
- **Total Net Revenue (Refunds Excluded):** `${t['net_usd']:.2f} USD` (`{t['paid_orders']}` paid orders, `{t['free_downloads']}` free leads, `{t['refunded_orders_excluded']}` refunded excluded)

---

## 1. Sri Lanka Storefront & Payout Unlock Meters

| Storefront | Net Settled | Payout Unlock Minimum | Progress | Remaining | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
{primary_sf_row}
| **Storefront #2: Patreon ($25 Payoneer)** | `${pt['net_usd']:.2f}` | `${pt['threshold_usd']:.2f}` (Payoneer) | `{pt['unlock_progress_pct']}%` | `${pt['remaining_to_unlock_usd']:.2f}` | `{"UNLOCKED" if pt["unlocked"] else "ACCUMULATING"}` |
| **Lemon Squeezy** | `${ls['net_usd']:.2f}` | `${ls['threshold_usd']:.2f}` (Bank Wire) | `{ls['unlock_progress_pct']}%` | `${ls['remaining_to_unlock_usd']:.2f}` | `{"UNLOCKED" if ls["unlocked"] else "ACCUMULATING"}` |
| **Gumroad** | `${gr['net_usd']:.2f}` | `${gr['threshold_usd']:.2f}` (Local Bank) | `{gr['unlock_progress_pct']}%` | `${gr['remaining_to_unlock_usd']:.2f}` | `{"UNLOCKED" if gr["unlocked"] else "ACCUMULATING"}` |

---

## 2. Channel Attribution & Deterministic Month-2 Verdicts

| Channel | Assets Ready | Views | Clicks | CTR | Free Kits | Paid Orders | Net USD | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
{ch_rows}{unattr_note}

---

## 3. Content Pillar Performance Breakdown

| Pillar Track | Verified Posts | Views | Clicks | Free Kits | Paid Orders | Net USD | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
{pillar_rows}
{diag_section}{vel_section}"""


def write_experiment_artifacts(
    db: PipelineDatabase,
    config: AppConfig,
    *,
    as_of: Optional[str] = None,
) -> dict[str, Any]:
    """Compute experiment report and persist `exports/experiment_30d_report.{json,md}`."""
    report = build_experiment_report(db, config, as_of=as_of)
    config.exports_dir.mkdir(parents=True, exist_ok=True)
    json_path = config.exports_dir / "experiment_30d_report.json"
    md_path = config.exports_dir / "experiment_30d_report.md"

    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_experiment_markdown(report), encoding="utf-8")
    return {
        "report": report,
        "json_path": str(json_path),
        "markdown_path": str(md_path),
    }
