"""Deterministic 24-Hour Reach, Follower & $1.00 Conversion Forecast Engine (100% Python stdlib)."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any, Optional

from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.models import ArticleRecord, ChannelMetricRecord, StoreOrderRecord


def _bounds(conservative: int | float, base: int | float, upside: int | float) -> dict[str, int]:
    """Clamp integer forecast triplet so `0 <= conservative <= base <= upside` always holds."""
    c = max(0, int(round(conservative)))
    b = max(c, int(round(base)))
    u = max(b, int(round(upside)))
    return {"conservative": c, "base": b, "upside": u}


def _float_bounds(conservative: float, base: float, upside: float, *, ndigits: int = 2, cap: Optional[float] = None) -> dict[str, float]:
    c = max(0.0, round(float(conservative), ndigits))
    b = max(c, round(float(base), ndigits))
    u = max(b, round(float(upside), ndigits))
    if cap is not None:
        c = min(cap, c)
        b = min(cap, max(c, b))
        u = min(cap, max(b, u))
    return {"conservative": c, "base": b, "upside": u}


def _days_since_start(config: AppConfig, articles: list[ArticleRecord], now_utc: datetime) -> float:
    candidates: list[date] = []
    raw_start = str(getattr(config, "experiment_start_date", "") or "").strip()[:10]
    if raw_start:
        try:
            candidates.append(date.fromisoformat(raw_start))
        except ValueError:
            pass
    for art in articles:
        raw_c = str(getattr(art, "created_at", "") or "").strip()[:10]
        if raw_c:
            try:
                candidates.append(date.fromisoformat(raw_c))
            except ValueError:
                pass
    if not candidates:
        return 7.0
    earliest = min(candidates)
    today = now_utc.date()
    return float(max(3, (today - earliest).days + 1))


def compute_24h_reach_forecast(
    db: PipelineDatabase,
    config: AppConfig,
    *,
    now_utc: Optional[datetime] = None,
    daily_budget: Optional[dict[str, Any]] = None,
    x_active: Optional[bool] = None,
    patreon_followers: int = 29,
) -> dict[str, Any]:
    """Compute realistic deterministic reach, new follower & $1.00 conversion odds until next 3:30 PM IST."""
    from engine.daily_budget import compute_daily_budget_status

    eff_now_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    articles = db.list_articles(verified_only=True)
    metrics = db.list_channel_metrics()
    orders = db.list_store_orders(include_refunded=False)

    budget = daily_budget or compute_daily_budget_status(orders, config, now_utc=eff_now_utc)
    active_cyc = budget.get("active_cycle") or {}
    seconds_remaining = max(0, int(active_cyc.get("seconds_remaining", 86400)))
    hours_remaining = round(seconds_remaining / 3600.0, 2)
    window_scale = max(0.0, min(1.0, hours_remaining / 24.0))

    ch_obs: dict[str, dict[str, int]] = defaultdict(
        lambda: {"views": 0, "clicks": 0, "reactions": 0, "comments": 0}
    )
    for m in metrics:
        slot = ch_obs[m.channel]
        slot["views"] += max(0, int(m.views))
        slot["clicks"] += max(0, int(m.clicks))
        slot["reactions"] += max(0, int(m.reactions))
        slot["comments"] += max(0, int(m.comments))

    total_obs_views = sum(v["views"] for v in ch_obs.values())
    total_obs_clicks = sum(v["clicks"] for v in ch_obs.values())
    total_obs_reactions = sum(v["reactions"] for v in ch_obs.values())
    total_obs_comments = sum(v["comments"] for v in ch_obs.values())
    observed_ctr_pct = round((total_obs_clicks / float(total_obs_views)) * 100.0, 2) if total_obs_views > 0 else 0.0

    free_orders = sum(1 for o in orders if int(o.gross_cents) == 0)
    paid_orders = sum(1 for o in orders if int(o.gross_cents) > 0)

    n_articles = len(articles)
    devto_assets = sum(1 for a in articles if a.devto_article_id is not None)
    whop_assets = sum(1 for a in articles if a.whop_post_id)
    patreon_assets = sum(1 for a in articles if a.patreon_post_id)
    substack_assets = sum(
        1 for a in articles if getattr(a, "substack_url", None) or getattr(a, "substack_post_id", None)
    )
    medium_assets = sum(
        1 for a in articles if getattr(a, "medium_url", None) or getattr(a, "medium_post_id", None)
    )
    canonical_assets = n_articles
    x_packet_assets = sum(
        1 for a in articles if (config.exports_dir / a.slug / "listing_packets.json").is_file()
    )
    x_assets = x_packet_assets or n_articles

    eff_patreon_followers = max(0, int(patreon_followers)) if (patreon_assets > 0 or ch_obs["patreon"]["views"] > 0) else 0
    x_obs_active = ch_obs["x"]["views"] > 0 or ch_obs["x"]["clicks"] > 0
    is_x_active = (
        bool(x_active)
        if x_active is not None
        else (n_articles > 0 and (bool(getattr(config, "x_profile_url", "")) or x_obs_active))
    )

    days_span = _days_since_start(config, articles, eff_now_utc)
    channels_out: list[dict[str, Any]] = []

    if n_articles == 0 and total_obs_views == 0:
        empty_defs = (
            ("devto", "DEV.to (@tharushanuwansara)", 0),
            ("whop", "Whop Storefront & Forum", 0),
            ("patreon", "Patreon (Warm Followers)", 0),
            ("substack", "Substack (Archive & Notes)", 0),
            ("medium", "Medium (Canonical Imports)", 0),
            ("canonical_site", "Canonical Web Hub (SEO & GEO)", 0),
            ("x", "X (x.com · Thread & Replies)", 0),
        )
        for ch_key, ch_lbl, assets_n in empty_defs:
            channels_out.append(
                {
                    "channel": ch_key,
                    "label": ch_lbl,
                    "assets_live": assets_n,
                    "status": "idle",
                    "observed_views": 0,
                    "observed_clicks": 0,
                    "impressions": _bounds(0, 0, 0),
                    "clicks": _bounds(0, 0, 0),
                    "new_followers": _bounds(0, 0, 0),
                    "expected_paid_orders_base": 0.0,
                    "rationale": "No verified articles or channel telemetry yet.",
                }
            )
    else:
        # 1. DEV.to
        d_views = ch_obs["devto"]["views"]
        d_clicks = ch_obs["devto"]["clicks"]
        d_vpd = d_views / days_span if d_views > 0 else 0.0
        d_eff_assets = max(devto_assets, 1 if d_views > 0 else 0)
        if d_eff_assets > 0:
            d_base_rate = max(d_vpd + 1.5, 0.95 * d_eff_assets + 4.0)
            d_imp = _bounds(0.50 * d_base_rate * window_scale, d_base_rate * window_scale, 2.20 * d_base_rate * window_scale)
            d_ctr = min(0.06, max(0.015, (d_clicks / float(d_views)) if d_views > 0 and d_clicks > 0 else 0.025))
            d_clk = _bounds(d_imp["conservative"] * (d_ctr * 0.6), d_imp["base"] * d_ctr, d_imp["upside"] * max(d_ctr, 0.045))
            d_fol = _bounds(0, max(1 if d_eff_assets >= 8 else 0, round(0.04 * d_imp["base"])), max(1, round(0.04 * d_imp["upside"])))
        else:
            d_imp = _bounds(0, 0, 0)
            d_clk = _bounds(0, 0, 0)
            d_fol = _bounds(0, 0, 0)
        channels_out.append(
            {
                "channel": "devto",
                "label": "DEV.to (@tharushanuwansara)",
                "assets_live": devto_assets,
                "status": "active" if devto_assets > 0 else "idle",
                "observed_views": d_views,
                "observed_clicks": d_clicks,
                "impressions": d_imp,
                "clicks": d_clk,
                "new_followers": d_fol,
                "expected_paid_orders_base": round(d_clk["base"] * 0.018, 3),
                "rationale": f"{devto_assets} live posts ({d_views} cumulative views, {d_clicks} clicks); 1x/day flagship tag feed discovery.",
            }
        )

        # 2. Whop Storefront & Forum
        w_views = ch_obs["whop"]["views"]
        w_clicks = ch_obs["whop"]["clicks"]
        w_eff_assets = max(whop_assets, 1 if w_views > 0 else 0)
        if w_eff_assets > 0:
            w_base_rate = max((w_views / days_span) * 1.4 + 2.0, 0.56 * w_eff_assets)
            w_imp = _bounds(0.36 * w_base_rate * window_scale, w_base_rate * window_scale, 2.50 * w_base_rate * window_scale)
            w_clk = _bounds(max(1 if w_imp["conservative"] >= 3 else 0, 0.10 * w_imp["conservative"]), max(1 if w_imp["base"] >= 5 else 0, 0.14 * w_imp["base"]), max(2 if w_imp["upside"] >= 10 else 0, 0.15 * w_imp["upside"]))
            w_fol = _bounds(0, 1 if (w_eff_assets >= 5 and window_scale >= 0.4) else 0, max(1, round(0.06 * w_imp["upside"])))
        else:
            w_imp = _bounds(0, 0, 0)
            w_clk = _bounds(0, 0, 0)
            w_fol = _bounds(0, 0, 0)
        channels_out.append(
            {
                "channel": "whop",
                "label": "Whop Storefront & Forum",
                "assets_live": whop_assets,
                "status": "active" if whop_assets > 0 else "idle",
                "observed_views": w_views,
                "observed_clicks": w_clicks,
                "impressions": w_imp,
                "clicks": w_clk,
                "new_followers": w_fol,
                "expected_paid_orders_base": round(w_clk["base"] * 0.045 + (0.04 if free_orders > 0 else 0.0), 3),
                "rationale": f"{whop_assets} forum dispatches + 4 catalog SKUs ({free_orders} free lead); high buyer-intent clicks.",
            }
        )

        # 3. Patreon (Warm Follower Base)
        p_views = ch_obs["patreon"]["views"]
        p_clicks = ch_obs["patreon"]["clicks"]
        if patreon_assets > 0 or eff_patreon_followers > 0:
            p_base_rate = max(6.0, 0.62 * max(eff_patreon_followers, 10))
            p_imp = _bounds(0.44 * p_base_rate * window_scale, p_base_rate * window_scale, 1.95 * p_base_rate * window_scale)
            p_clk = _bounds(max(1 if p_imp["conservative"] >= 5 else 0, 0.10 * p_imp["conservative"]), max(1 if p_imp["base"] >= 8 else 0, 0.12 * p_imp["base"]), max(2 if p_imp["upside"] >= 15 else 0, 0.13 * p_imp["upside"]))
            p_fol = _bounds(0, 1 if window_scale >= 0.5 else 0, 2 if window_scale >= 0.4 else 1)
        else:
            p_imp = _bounds(0, 0, 0)
            p_clk = _bounds(0, 0, 0)
            p_fol = _bounds(0, 0, 0)
        channels_out.append(
            {
                "channel": "patreon",
                "label": f"Patreon ({eff_patreon_followers} Warm Followers)",
                "assets_live": patreon_assets,
                "status": "active" if patreon_assets > 0 else "ready",
                "observed_views": p_views,
                "observed_clicks": p_clicks,
                "impressions": p_imp,
                "clicks": p_clk,
                "new_followers": p_fol,
                "expected_paid_orders_base": round(p_clk["base"] * 0.065, 3),
                "rationale": f"{patreon_assets} posts + {eff_patreon_followers} warm followers; highest 24h conversion leverage via flagship post.",
            }
        )

        # 4. Substack (Archive + Notes)
        s_views = ch_obs["substack"]["views"]
        s_clicks = ch_obs["substack"]["clicks"]
        if substack_assets > 0 or s_views > 0:
            s_base_rate = max(6.0, 0.68 * max(substack_assets, 5))
            s_imp = _bounds(0.40 * s_base_rate * window_scale, s_base_rate * window_scale, 2.60 * s_base_rate * window_scale)
            s_clk = _bounds(0, max(1 if s_imp["base"] >= 8 else 0, 0.07 * s_imp["base"]), max(1, 0.08 * s_imp["upside"]))
            s_fol = _bounds(0, 1 if s_imp["base"] >= 8 else 0, max(1, round(0.06 * s_imp["upside"])))
        else:
            s_imp = _bounds(0, 0, 0)
            s_clk = _bounds(0, 0, 0)
            s_fol = _bounds(0, 0, 0)
        channels_out.append(
            {
                "channel": "substack",
                "label": "Substack (Archive & Notes)",
                "assets_live": substack_assets,
                "status": "active" if substack_assets > 0 else "ready",
                "observed_views": s_views,
                "observed_clicks": s_clicks,
                "impressions": s_imp,
                "clicks": s_clk,
                "new_followers": s_fol,
                "expected_paid_orders_base": round(s_clk["base"] * 0.025, 3),
                "rationale": f"{substack_assets} archive issues; 1 daily Substack Note drives non-follower profile visits.",
            }
        )

        # 5. Medium (Unmetered Canonical Imports)
        m_views = ch_obs["medium"]["views"]
        m_clicks = ch_obs["medium"]["clicks"]
        if medium_assets > 0 or m_views > 0:
            m_base_rate = max(5.0, 1.0 * max(medium_assets, 4))
            m_imp = _bounds(0.35 * m_base_rate * window_scale, m_base_rate * window_scale, 2.80 * m_base_rate * window_scale)
            m_clk = _bounds(0, max(1 if m_imp["base"] >= 8 else 0, 0.06 * m_imp["base"]), max(1, 0.07 * m_imp["upside"]))
            m_fol = _bounds(0, 1 if m_imp["base"] >= 10 else 0, max(1, round(0.05 * m_imp["upside"])))
        else:
            m_imp = _bounds(0, 0, 0)
            m_clk = _bounds(0, 0, 0)
            m_fol = _bounds(0, 0, 0)
        channels_out.append(
            {
                "channel": "medium",
                "label": "Medium (@nuwansarat · Publications)",
                "assets_live": medium_assets,
                "status": "active" if medium_assets > 0 else "ready",
                "observed_views": m_views,
                "observed_clicks": m_clicks,
                "impressions": m_imp,
                "clicks": m_clk,
                "new_followers": m_fol,
                "expected_paid_orders_base": round(m_clk["base"] * 0.015, 3),
                "rationale": f"{medium_assets} canonical imports; publication queue boosts long-tail views.",
            }
        )

        # 6. Canonical Web Hub (SEO & GEO)
        c_views = ch_obs["canonical_site"]["views"]
        c_clicks = ch_obs["canonical_site"]["clicks"]
        c_base_rate = max(3.0, 0.32 * canonical_assets)
        c_imp = _bounds(0.35 * c_base_rate * window_scale, c_base_rate * window_scale, 2.75 * c_base_rate * window_scale)
        c_clk = _bounds(0, 1 if c_imp["base"] >= 7 else 0, max(1, 0.08 * c_imp["upside"]))
        c_fol = _bounds(0, 0, 1 if c_imp["upside"] >= 12 else 0)
        channels_out.append(
            {
                "channel": "canonical_site",
                "label": "Canonical Web Hub (SEO & GEO)",
                "assets_live": canonical_assets,
                "status": "active",
                "observed_views": c_views,
                "observed_clicks": c_clicks,
                "impressions": c_imp,
                "clicks": c_clk,
                "new_followers": c_fol,
                "expected_paid_orders_base": round(c_clk["base"] * 0.02, 3),
                "rationale": f"{canonical_assets} pages + llms.txt + sitemap.xml + IndexNow search/AI citations.",
            }
        )

        # 7. X (x.com · Thread + Zero-Link Dev Replies)
        x_views = ch_obs["x"]["views"]
        x_clicks = ch_obs["x"]["clicks"]
        if is_x_active:
            x_base_rate = max((x_views / days_span) + 20.0 if x_views > 0 else 45.0, min(60.0, 1.8 * x_assets))
            x_imp = _bounds(0.34 * x_base_rate * window_scale, x_base_rate * window_scale, 2.65 * x_base_rate * window_scale)
            x_clk = _bounds(max(1 if x_imp["conservative"] >= 10 else 0, 0.04 * x_imp["conservative"]), max(1 if x_imp["base"] >= 15 else 0, 0.045 * x_imp["base"]), max(2 if x_imp["upside"] >= 35 else 0, 0.045 * x_imp["upside"]))
            x_fol = _bounds(0, max(1 if x_imp["base"] >= 25 else 0, round(0.025 * x_imp["base"])), max(1, round(0.025 * x_imp["upside"])))
        else:
            x_imp = _bounds(0, 0, 0)
            x_clk = _bounds(0, 0, 0)
            x_fol = _bounds(0, 0, 0)
        channels_out.append(
            {
                "channel": "x",
                "label": "X (x.com · Pinned Thread & Replies)",
                "assets_live": x_assets if is_x_active else 0,
                "status": "active" if is_x_active else "idle",
                "observed_views": x_views,
                "observed_clicks": x_clicks,
                "impressions": x_imp,
                "clicks": x_clk,
                "new_followers": x_fol,
                "expected_paid_orders_base": round(x_clk["base"] * 0.025, 3),
                "rationale": (
                    "Fresh X sign-in + pinned 2-post zero-hashtag thread + 2-3 stdlib replies; cold-start discovery."
                    if is_x_active
                    else "X channel inactive."
                ),
            }
        )

    tot_imp = _bounds(
        sum(c["impressions"]["conservative"] for c in channels_out),
        sum(c["impressions"]["base"] for c in channels_out),
        sum(c["impressions"]["upside"] for c in channels_out),
    )
    tot_clk = _bounds(
        sum(c["clicks"]["conservative"] for c in channels_out),
        sum(c["clicks"]["base"] for c in channels_out),
        sum(c["clicks"]["upside"] for c in channels_out),
    )
    tot_fol = _bounds(
        sum(c["new_followers"]["conservative"] for c in channels_out),
        sum(c["new_followers"]["base"] for c in channels_out),
        sum(c["new_followers"]["upside"] for c in channels_out),
    )

    eff_ctr = (total_obs_clicks / float(total_obs_views)) if (total_obs_views > 0 and total_obs_clicks > 0) else 0.025
    eff_ctr = min(0.08, max(0.01, eff_ctr))

    req_clicks = {"conservative": 100, "base": 50, "upside": 29}
    req_views = {
        "conservative": int(math.ceil(req_clicks["conservative"] / eff_ctr)),
        "base": int(math.ceil(req_clicks["base"] / eff_ctr)),
        "upside": int(math.ceil(req_clicks["upside"] / eff_ctr)),
    }

    if tot_clk["base"] == 0 and tot_imp["base"] == 0:
        lam_cons, lam_base, lam_up = 0.0, 0.0, 0.0
    else:
        sum_base_orders = sum(float(c["expected_paid_orders_base"]) for c in channels_out)
        lam_base = max(0.02, sum_base_orders)
        lam_cons = max(0.01, lam_base * 0.32)
        lam_up = max(lam_base, lam_base * 2.55)

    exp_paid = _float_bounds(lam_cons, lam_base, lam_up, ndigits=3)
    hit_prob = _float_bounds(
        (1.0 - math.exp(-lam_cons)) * 100.0,
        (1.0 - math.exp(-lam_base)) * 100.0,
        (1.0 - math.exp(-lam_up)) * 100.0,
        ndigits=1,
        cap=99.9,
    )

    target_net_usd = round(int(getattr(config, "daily_budget_target_cents", 100)) / 100.0, 2)
    clear_via_clause = (
        "via 1 x $6 Code Pack ($5.36 net), 1 x $5 Patreon tier ($4.35 net), or 2 x $2 Tips ($3.18 net)"
        if target_net_usd > 1.59
        else "via 1 x $2 Tip ($1.59 net) or 1 x $6 Code Pack ($5.36 net)"
    )
    honest_assessment = (
        f"With {n_articles} verified posts ({total_obs_views} tracked views, {observed_ctr_pct:.2f}% CTR) and "
        f"{eff_patreon_followers} warm Patreon followers over the next {hours_remaining:.1f}h until 3:30 PM IST, "
        f"projected reach is {tot_imp['conservative']}-{tot_imp['upside']} impressions (base {tot_imp['base']}), "
        f"{tot_clk['conservative']}-{tot_clk['upside']} clicks (base {tot_clk['base']}), and "
        f"{tot_fol['conservative']}-{tot_fol['upside']} new followers (base {tot_fol['base']}); "
        f"clearing ${target_net_usd:.2f} net works {clear_via_clause}, whereas cold views alone need ~{req_views['base']:,} views for 1 sale."
        if n_articles > 0
        else "No verified articles in SQLite yet; publish and distribute verified tutorials to activate 24h reach forecasting."
    )

    return {
        "evaluated_at_utc": eff_now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cutoff_label": str(budget.get("cutoff_label") or "3:30 PM Asia/Colombo"),
        "window_end_label": str(active_cyc.get("window_end_label") or ""),
        "hours_remaining": hours_remaining,
        "window_scale": round(window_scale, 4),
        "observed_baseline": {
            "verified_articles": n_articles,
            "total_views": total_obs_views,
            "total_clicks": total_obs_clicks,
            "total_reactions": total_obs_reactions,
            "total_comments": total_obs_comments,
            "observed_ctr_pct": observed_ctr_pct,
            "free_orders": free_orders,
            "paid_orders": paid_orders,
            "patreon_followers_baseline": eff_patreon_followers,
            "channel_assets": {
                "devto": devto_assets,
                "whop": whop_assets,
                "patreon": patreon_assets,
                "substack": substack_assets,
                "medium": medium_assets,
                "canonical_site": canonical_assets,
                "x": x_assets if is_x_active else 0,
            },
        },
        "channels": channels_out,
        "totals": {
            "impressions": tot_imp,
            "clicks": tot_clk,
            "new_followers": tot_fol,
        },
        "conversion_math": {
            "target_net_usd": target_net_usd,
            "primary_pack_net_usd": 5.36,
            "tip_net_usd": 1.59,
            "observed_ctr_pct": observed_ctr_pct,
            "assumed_cold_checkout_cvr_pct": {"conservative": 1.0, "base": 2.0, "upside": 3.5},
            "required_clicks_for_1_sale": req_clicks,
            "required_views_at_observed_ctr": req_views,
            "expected_paid_orders": exp_paid,
            "hit_1usd_probability_pct": hit_prob,
            "warm_conversion_paths": [
                f"1 flagship post to {eff_patreon_followers} warm Patreon followers (1 x $5 tier = $4.35 net)",
                f"1 personal Whop welcome DM to free-kit lead(s) ({free_orders} lead -> $2 Tip = $1.59 net or $6 Pack = $5.36 net)",
                "Pinned 2-post zero-hashtag X thread + 2-3 helpful Python/SQLite replies/day",
            ],
            "honest_assessment": honest_assessment,
        },
    }
