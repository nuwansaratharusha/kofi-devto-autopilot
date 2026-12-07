"""Always-on live market analysis, 3-pillar trend velocity, conversion radar & SEO/GEO pulse engine."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Optional

from engine.config import AppConfig
from engine.daily_budget import persist_daily_budget_checkpoint
from engine.db import PipelineDatabase, utc_now_iso
from engine.devto_client import DevtoClient
from engine.experiment import colombo_today_iso, compute_content_velocity_insights
from engine.growth_radar import generate_daily_growth_radar
from engine.models import PILLAR_META, ArticleRecord
from engine.seo_geo import audit_site_seo_geo, submit_indexnow
from engine.substack_client import SubstackClient
from engine.trend_research import research_market_trends
from engine.whop_client import WhopClient


def _compute_url_set_digest(urls: list[str], article_count: int) -> str:
    norm = "\n".join(sorted({u.strip() for u in urls if u.strip()}))
    raw = f"count={article_count}\n{norm}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _analyze_pillar_and_funnel_performance(
    articles: list[ArticleRecord],
    db: PipelineDatabase,
    trend_result: dict[str, Any],
) -> dict[str, Any]:
    metrics_rows = db.list_channel_metrics()
    orders = [o for o in db.list_store_orders() if not o.refunded]

    by_slug_views: dict[str, int] = {}
    by_slug_clicks: dict[str, int] = {}
    by_slug_eng: dict[str, int] = {}
    channel_totals: dict[str, dict[str, int]] = {}

    for m in metrics_rows:
        by_slug_views[m.slug] = by_slug_views.get(m.slug, 0) + int(m.views or 0)
        by_slug_clicks[m.slug] = by_slug_clicks.get(m.slug, 0) + int(m.clicks or 0)
        eng = int(m.reactions or 0) + int(m.comments or 0)
        by_slug_eng[m.slug] = by_slug_eng.get(m.slug, 0) + eng
        ch_bucket = channel_totals.setdefault(
            m.channel,
            {"views": 0, "clicks": 0, "reactions": 0, "comments": 0},
        )
        ch_bucket["views"] += int(m.views or 0)
        ch_bucket["clicks"] += int(m.clicks or 0)
        ch_bucket["reactions"] += int(m.reactions or 0)
        ch_bucket["comments"] += int(m.comments or 0)

    scored_candidates = list(trend_result.get("candidates") or [])
    trend_score_by_pillar: dict[str, float] = {"pillar_a": 0.0, "pillar_b": 0.0, "pillar_c": 0.0}
    trend_count_by_pillar: dict[str, int] = {"pillar_a": 0, "pillar_b": 0, "pillar_c": 0}
    for cand in scored_candidates:
        p_key = str(cand.get("pillar") or "pillar_a")
        if p_key in trend_score_by_pillar:
            trend_score_by_pillar[p_key] += float(cand.get("composite_score") or cand.get("score") or 0.0)
            trend_count_by_pillar[p_key] += 1

    total_trend_score = sum(trend_score_by_pillar.values())

    pillar_summary: dict[str, dict[str, Any]] = {}
    for p_key in ("pillar_a", "pillar_b", "pillar_c"):
        p_arts = [a for a in articles if a.pillar == p_key]
        p_views = sum(by_slug_views.get(a.slug, 0) for a in p_arts)
        p_clicks = sum(by_slug_clicks.get(a.slug, 0) for a in p_arts)
        p_eng = sum(by_slug_eng.get(a.slug, 0) for a in p_arts)
        p_slugs = {a.slug for a in p_arts}
        p_net_cents = sum(int(o.net_cents or 0) for o in orders if o.attributed_slug in p_slugs)
        demand_share_pct = (
            round((trend_score_by_pillar[p_key] / total_trend_score) * 100.0, 1)
            if total_trend_score > 0
            else round(100.0 / 3.0, 1)
        )
        pillar_summary[p_key] = {
            "pillar": p_key,
            "label": PILLAR_META[p_key]["label"],
            "articles_count": len(p_arts),
            "views": p_views,
            "clicks": p_clicks,
            "engagement": p_eng,
            "ctr_pct": round((p_clicks / float(p_views)) * 100.0, 2) if p_views > 0 else 0.0,
            "net_usd": round(p_net_cents / 100.0, 2),
            "live_trend_candidates": trend_count_by_pillar[p_key],
            "market_demand_share_pct": demand_share_pct,
        }

    winning_market_pillar = max(
        ("pillar_a", "pillar_b", "pillar_c"),
        key=lambda k: (
            pillar_summary[k]["market_demand_share_pct"],
            pillar_summary[k]["views"],
        ),
    )

    high_view_zero_click: list[dict[str, Any]] = []
    high_intent_clicked: list[dict[str, Any]] = []
    for art in articles:
        v = by_slug_views.get(art.slug, 0)
        c = by_slug_clicks.get(art.slug, 0)
        if v >= 15 and c == 0:
            high_view_zero_click.append(
                {
                    "slug": art.slug,
                    "series_day": art.series_day,
                    "title": art.title,
                    "views": v,
                    "clicks": c,
                }
            )
        if c >= 1:
            high_intent_clicked.append(
                {
                    "slug": art.slug,
                    "series_day": art.series_day,
                    "title": art.title,
                    "views": v,
                    "clicks": c,
                    "ctr_pct": round((c / float(v)) * 100.0, 2) if v > 0 else 0.0,
                }
            )

    high_view_zero_click.sort(key=lambda r: (-int(r["views"]), r["slug"]))
    high_intent_clicked.sort(key=lambda r: (-int(r["clicks"]), -int(r["views"]), r["slug"]))

    top_channel = (
        max(channel_totals.items(), key=lambda kv: (kv[1]["views"], kv[1]["clicks"]))[0]
        if channel_totals
        else "devto"
    )

    recommendations: list[str] = []
    win_label = PILLAR_META[winning_market_pillar]["label"]
    recommendations.append(
        f"Prioritize {winning_market_pillar} ({win_label}) on next publish slot "
        f"({pillar_summary[winning_market_pillar]['market_demand_share_pct']}% live developer demand share)."
    )
    if high_view_zero_click:
        top_leak = high_view_zero_click[0]
        recommendations.append(
            f"Tighten above-the-fold whop.site/$2 Tip CTA on Day {int(top_leak['series_day'] or 1):02d} "
            f"('{top_leak['title']}', {top_leak['views']} views with 0 clicks)."
        )
    if high_intent_clicked:
        top_conv = high_intent_clicked[0]
        recommendations.append(
            f"Amplify Day {int(top_conv['series_day'] or 1):02d} ('{top_conv['title']}', "
            f"{top_conv['clicks']} clicks / {top_conv['views']} views) on X and Substack Notes."
        )

    return {
        "winning_market_pillar": winning_market_pillar,
        "winning_market_pillar_label": win_label,
        "pillars": pillar_summary,
        "top_channel": top_channel,
        "channel_totals": channel_totals,
        "high_view_zero_click_articles": high_view_zero_click[:5],
        "high_intent_clicked_articles": high_intent_clicked[:5],
        "recommendations": recommendations,
    }


def _render_market_pulse_markdown(report: dict[str, Any]) -> str:
    ma = report["market_analysis"]
    seo = report["seo_geo"]
    idx = report["indexnow"]
    lines = [
        "# Faultless AI — Always-On Market Analysis, Trend Research & SEO/GEO Pulse",
        "",
        f"- **Generated At (UTC):** `{report['generated_at']}`",
        f"- **Mode:** `{'offline' if report['offline'] else 'live'}`",
        f"- **Verified Curriculum Articles:** `{report['verified_articles']}`",
        f"- **Winning Market Pillar:** `{ma['winning_market_pillar']}` ({ma['winning_market_pillar_label']})",
        f"- **SEO/GEO Audit:** `{'PASS' if seo['passed'] else 'NEEDS_ATTENTION'}` "
        f"(`{seo['checks']['posts_passed']}/{seo['checks']['posts_total']}` posts, "
        f"`llms.txt={seo['checks']['llms_txt']}`, `sitemap.xml={seo['checks']['sitemap_xml']}`)",
        f"- **IndexNow Status:** `{idx['status']}` (`submitted={idx['submitted']}`, `url_count={idx['url_count']}`)",
        "",
        "## 1. 3-Pillar Market Demand & Funnel Split",
        "",
    ]
    for p_key in ("pillar_a", "pillar_b", "pillar_c"):
        p = ma["pillars"][p_key]
        lines.append(
            f"- **{p['label']} (`{p_key}`):** Demand Share `{p['market_demand_share_pct']}%` · "
            f"`{p['live_trend_candidates']}` live signals · `{p['articles_count']}` articles · "
            f"`{p['views']}` views · `{p['clicks']}` clicks (`{p['ctr_pct']}%` CTR) · `${p['net_usd']:.2f}` net"
        )

    lines.extend(["", "## 2. Top Scored Developer & AI Trend Signals", ""])
    top_trends = report["trend_research"]["top_signals"]
    if not top_trends:
        lines.append("- No trend candidates returned in this window.")
    else:
        for sig in top_trends:
            lines.append(
                f"- **[{sig['pillar']} -> `{sig['blueprint_key']}` | score `{sig['score']}`]** "
                f"{sig['title']} *(source: `{sig['source']}`)*"
            )

    lines.extend(["", "## 3. Actionable Funnel & Conversion Recommendations", ""])
    for rec in ma["recommendations"]:
        lines.append(f"- {rec}")

    return "\n".join(lines) + "\n"


def run_market_seo_pulse(
    config: AppConfig,
    *,
    offline: bool = False,
    force_indexnow: bool = False,
    trend_limit: int = 15,
    rebuild_site_fn: Optional[Callable[[AppConfig], dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Run live 9-source trend research, 3-pillar market analysis, radar refresh, SEO/GEO guard & IndexNow."""
    now_iso = utc_now_iso()
    today_colombo = colombo_today_iso()
    db = PipelineDatabase(config.db_path)

    # 1. Optional live channel metrics refresh (non-fatal on transient network blips)
    analytics_sync: dict[str, Any] = {"mode": "offline" if offline else "live"}
    if not offline:
        try:
            if config.devto_api_key:
                analytics_sync["devto"] = DevtoClient(config).sync_analytics(db)
        except Exception as exc:  # noqa: BLE001
            analytics_sync["devto_error"] = str(exc)
        try:
            whop_client = WhopClient.from_config(config)
            if whop_client.has_live_credentials():
                analytics_sync["whop"] = whop_client.sync_forum_metrics(db)
        except Exception as exc:  # noqa: BLE001
            analytics_sync["whop_error"] = str(exc)
        try:
            analytics_sync["substack"] = SubstackClient(config).sync_archive_metrics(db)
        except Exception as exc:  # noqa: BLE001
            analytics_sync["substack_error"] = str(exc)

    # 2. Live 9-source developer & AI reliability trend research + DB persistence
    trend_res = research_market_trends(offline=offline, limit=max(3, int(trend_limit)))
    discovered_signals = list(trend_res.get("signals") or [])
    persisted_count = 0
    if discovered_signals:
        vel_pre = compute_content_velocity_insights(db, as_of=today_colombo)
        low_tags = tuple(vel_pre.get("underperforming_tags") or ("fintech",))
        persisted_count = db.boost_or_upsert_trending_signals(
            discovered_signals,
            demote_low_ctr_tags=low_tags,
        )

    # 3. 3-Pillar Market Demand & Funnel Bottleneck Analysis
    verified_articles = db.list_articles(verified_only=True)
    market_analysis = _analyze_pillar_and_funnel_performance(verified_articles, db, trend_res)

    # 4. Refresh Daily Developer Conversion Radar (HN + Reddit + DEV.to) & Daily Budget Forecast
    radar_res = generate_daily_growth_radar(db, config, as_of_date=today_colombo, offline=offline)
    budget_res = persist_daily_budget_checkpoint(db, config)

    # 5. Continuous SEO/GEO Audit + Self-Healing Static Hub Rebuild
    rebuilt_site = False
    articles_json_path = config.site_dir / "articles.json"
    catalog_count_mismatch = True
    if articles_json_path.is_file():
        try:
            cat_data = json.loads(articles_json_path.read_text(encoding="utf-8"))
            catalog_count_mismatch = len(cat_data.get("articles") or []) != len(verified_articles)
        except (OSError, ValueError):
            catalog_count_mismatch = True

    seo_audit = (
        audit_site_seo_geo(config.site_dir, articles=verified_articles, base_url=config.canonical_base_url)
        if verified_articles
        else {
            "passed": True,
            "site_dir": str(config.site_dir),
            "base_url": config.canonical_base_url,
            "checked_posts": 0,
            "errors": [],
            "warnings": [],
            "checks": {
                "robots_txt": (config.site_dir / "robots.txt").is_file(),
                "llms_txt": (config.site_dir / "llms.txt").is_file(),
                "llms_full_txt": (config.site_dir / "llms-full.txt").is_file(),
                "sitemap_xml": (config.site_dir / "sitemap.xml").is_file(),
                "posts_passed": 0,
                "posts_total": 0,
            },
        }
    )

    if rebuild_site_fn is not None and ((verified_articles and not seo_audit.get("passed")) or catalog_count_mismatch):
        rebuild_site_fn(config)
        rebuilt_site = True
        if verified_articles:
            seo_audit = audit_site_seo_geo(
                config.site_dir,
                articles=verified_articles,
                base_url=config.canonical_base_url,
            )

    # 6. Deduplicated IndexNow Submission (only ping live when canonical URL set changes or forced)
    canonical_urls = (
        [f"{config.canonical_base_url}/"]
        + [a.canonical_url for a in verified_articles if a.canonical_url]
        + [
            f"{config.canonical_base_url}/llms.txt",
            f"{config.canonical_base_url}/llms-full.txt",
            f"{config.canonical_base_url}/articles.json",
        ]
    )
    digest = _compute_url_set_digest(canonical_urls, len(verified_articles))
    state_file = config.db_path.parent / "indexnow_pulse_state.json"
    prev_digest = ""
    if state_file.is_file():
        try:
            prev_digest = str(json.loads(state_file.read_text(encoding="utf-8")).get("digest") or "")
        except (OSError, ValueError):
            prev_digest = ""

    urls_changed = (digest != prev_digest) or bool(force_indexnow)
    if not verified_articles:
        indexnow_res: dict[str, Any] = {
            "ok": True,
            "status": "skipped_no_articles",
            "status_code": 0,
            "submitted": 0,
            "url_count": 0,
            "digest": digest,
        }
    elif not urls_changed and not offline:
        # Ensure key file still exists on disk without spamming IndexNow API on unchanged URLs
        dry_idx = submit_indexnow(
            canonical_urls,
            config.canonical_base_url,
            offline=True,
            site_dir=config.site_dir,
        )
        indexnow_res = {
            **dry_idx,
            "status": "unchanged_cached",
            "digest": digest,
        }
    else:
        indexnow_res = submit_indexnow(
            canonical_urls,
            config.canonical_base_url,
            offline=offline,
            site_dir=config.site_dir,
        )
        indexnow_res["digest"] = digest
        if indexnow_res.get("ok") and not offline:
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(
                json.dumps(
                    {
                        "digest": digest,
                        "url_count": len(canonical_urls),
                        "updated_at": now_iso,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

    top_signals_summary = [
        {
            "pillar": str(c.get("pillar") or ""),
            "blueprint_key": str(c.get("blueprint_key") or ""),
            "title": str(c.get("title") or ""),
            "source": str(c.get("source") or ""),
            "source_url": str(c.get("source_url") or ""),
            "score": int(c.get("score") or 0),
            "composite_score": round(float(c.get("composite_score") or 0.0), 4),
        }
        for c in (trend_res.get("candidates") or [])[:5]
    ]

    reports_dir = config.exports_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_json_path = reports_dir / "market_seo_pulse.json"
    report_md_path = reports_dir / "market_seo_pulse.md"

    payload: dict[str, Any] = {
        "generated_at": now_iso,
        "date_colombo": today_colombo,
        "offline": offline,
        "verified_articles": len(verified_articles),
        "rebuilt_site": rebuilt_site,
        "analytics_sync": analytics_sync,
        "trend_research": {
            "raw_count": int(trend_res.get("raw_count") or 0),
            "scored_count": len(trend_res.get("candidates") or []),
            "persisted_count": persisted_count,
            "top_signals": top_signals_summary,
        },
        "market_analysis": market_analysis,
        "radar": {
            "date": radar_res.get("date"),
            "radar_html": radar_res.get("radar_html"),
            "live_threads_count": len(radar_res.get("live_threads") or []),
        },
        "seo_geo": {
            "passed": bool(seo_audit.get("passed")),
            "checked_posts": int(seo_audit.get("checked_posts") or 0),
            "errors": list(seo_audit.get("errors") or []),
            "checks": dict(seo_audit.get("checks") or {}),
        },
        "indexnow": {
            "ok": bool(indexnow_res.get("ok")),
            "status": str(indexnow_res.get("status") or ""),
            "status_code": int(indexnow_res.get("status_code") or 0),
            "submitted": int(indexnow_res.get("submitted") or 0),
            "url_count": int(indexnow_res.get("url_count") or 0),
            "key_location": str(indexnow_res.get("key_location") or ""),
        },
        "daily_target": {
            "cycle_num": budget_res["active_cycle"]["cycle_num"],
            "net_usd": budget_res["active_cycle"]["net_usd"],
            "target_usd": budget_res["target_usd"],
            "countdown_short": budget_res["active_cycle"]["countdown_short"],
            "verdict": budget_res["active_cycle"]["verdict"],
        },
        "report_json": str(report_json_path),
        "report_md": str(report_md_path),
    }

    report_json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    report_md_path.write_text(_render_market_pulse_markdown(payload), encoding="utf-8")
    return payload
