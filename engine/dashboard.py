"""Faultless AI Day-to-Day Analytics & Operations Command Center (Cloudflare-Style Telemetry + SVG Charts).

Aligns 100% with the Faultless AI web design system (`Cinzel` `--font-main` + `Gilda Display` `--font-secondary`
+ `Inter` `--font-sans` + `SFMono-Regular` `--font-mono`, cool alabaster `#f9f9fb`/`#ffffff` light & `#0e0f14`/`#151720`
dark tokens, pure `Faultless AI` wordmark without `[F]` icon) while unifying live API telemetry across DEV.to,
Whop Store & Forum, Patreon, Medium Reading List & Publications, Substack RSS, Pinterest, Blogger, Storefront
Checkout Meters, Scheduled Automation Runs, and APFS Disk Health.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import html
import json
from pathlib import Path
import re
import shutil
from typing import Any, Mapping, Optional

from engine.config import AppConfig
from engine.daily_budget import persist_daily_budget_checkpoint
from engine.db import PipelineDatabase, utc_now_iso
from engine.distribution_packets import (
    MAX_STOREFRONT_LINKS_PER_ARTICLE,
    PUBLICATIONS,
    RADAR_COMMUNITIES,
)
from engine.experiment import COLOMBO_TZ, build_experiment_report, colombo_today_iso
from engine.exporter import load_bundle_texts
from engine.models import PILLAR_META, SERIES_30D_NAME, series_day_denominator
from engine.nasio_client import write_nasio_setup_guide
from engine.patreon_client import write_patreon_setup_guide
from engine.reach_forecast import compute_24h_reach_forecast
from engine.seo_geo import AI_CRAWLERS, REQUIRED_JSONLD_TYPES, audit_site_seo_geo
from engine.site_builder import SITE_STYLESHEET
from engine.trend_research import research_market_trends
from engine.whop_client import DEFAULT_WHOP_COMPANY_ID, export_whop_daily_pack, write_whop_setup_guide

_SCRIPT_TAG_SPLIT_RE = re.compile(r"(<script\b[^>]*>.*?</script>)", re.DOTALL | re.IGNORECASE)

VALID_DASHBOARD_PAGES: tuple[str, ...] = (
    "overview",
    "platforms",
    "actions",
    "revenue",
    "curriculum",
)

DASHBOARD_ROUTE_MAP: dict[str, str] = {
    "/": "overview",
    "/index.html": "overview",
    "/overview": "overview",
    "/dashboard": "overview",
    "/dashboard.html": "overview",
    "/dashboard/overview": "overview",
    "/platforms": "platforms",
    "/dashboard/platforms": "platforms",
    "/actions": "actions",
    "/dashboard/actions": "actions",
    "/revenue": "revenue",
    "/dashboard/revenue": "revenue",
    "/curriculum": "curriculum",
    "/dashboard/curriculum": "curriculum",
}

STATIC_DASHBOARD_FILES: dict[str, str] = {
    "overview": "dashboard.html",
    "platforms": "dashboard-platforms.html",
    "actions": "dashboard-actions.html",
    "revenue": "dashboard-revenue.html",
    "curriculum": "dashboard-curriculum.html",
}

DASHBOARD_PAGE_META: dict[str, dict[str, str]] = {
    "overview": {
        "nav_label": "Overview",
        "live_href": "/",
        "static_href": "./dashboard.html",
        "breadcrumb": "Overview",
        "heading": "Executive Telemetry & Reach Velocity",
        "subtitle": "Cross-platform views, engagement curves, sandbox verification health, and quick navigation across every workspace.",
    },
    "platforms": {
        "nav_label": "Platforms",
        "live_href": "/platforms",
        "static_href": "./dashboard-platforms.html",
        "breadcrumb": "Platforms",
        "heading": "Platform Insights, Top Articles & Channel Verdicts",
        "subtitle": "Live distribution across DEV.to, Whop, Medium (@nuwansarat), Patreon, Web Hub, Substack, X (x.com), Pinterest, and Blogger.",
    },
    "actions": {
        "nav_label": "Action Desk",
        "live_href": "/actions",
        "static_href": "./dashboard-actions.html",
        "breadcrumb": "Action Desk",
        "heading": "Telemetry Loggers, 60-Min Growth Radar & Cron Runs",
        "subtitle": "Record Medium publication views or manual storefront orders, copy setup guides, and inspect automated run logs.",
    },
    "revenue": {
        "nav_label": "Revenue",
        "live_href": "/revenue",
        "static_href": "./dashboard-revenue.html",
        "breadcrumb": "Revenue & SKUs",
        "heading": "Storefront Payout Unlock Meters & Verified SKUs",
        "subtitle": "Track net USD settlement toward Sri Lanka payout minimums alongside verified .zip digital toolkits and order history.",
    },
    "curriculum": {
        "nav_label": "Curriculum",
        "live_href": "/curriculum",
        "static_href": "./dashboard-curriculum.html",
        "breadcrumb": "Curriculum",
        "heading": "Ordered Omnichannel Curriculum & 1-Click Syndication",
        "subtitle": "Browse verified Day 01 → Day N dispatches in strict ascending order, filter pending imports, and copy channel packs.",
    },
}


def resolve_dashboard_page(route: str, query_page: str = "") -> Optional[str]:
    """Resolve an HTTP route or optional `?page=` query string to a canonical dashboard page key."""
    q = (query_page or "").strip().lower()
    norm = (route or "/").strip()
    if norm != "/" and norm.endswith("/"):
        norm = norm.rstrip("/")
    mapped = DASHBOARD_ROUTE_MAP.get(norm)
    if mapped is None:
        return None
    if q in VALID_DASHBOARD_PAGES:
        return q
    return mapped


def _safe_json_for_script(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def _strip_backticks_outside_scripts(raw_html: str) -> str:
    """Guarantee zero raw backticks outside `<script>...</script>` blocks."""
    parts = _SCRIPT_TAG_SPLIT_RE.split(raw_html)
    cleaned: list[str] = []
    for idx, seg in enumerate(parts):
        if idx % 2 == 0:
            cleaned.append(seg.replace("`", ""))
        else:
            cleaned.append(seg)
    return "".join(cleaned)


def hydrate_medium_state(config: AppConfig, db: PipelineDatabase) -> dict[str, Any]:
    """Idempotently hydrate `state/medium_state.json` (when present) into SQLite `articles`."""
    state_file = config.project_root / "state" / "medium_state.json"
    default_meta = {
        "reading_list_url": "https://medium.com/@nuwansarat/list/python-ai-reliability-curriculum-days-01-18-2ee31b38b4b4",
        "reading_list_title": "Python & AI Reliability Curriculum (Days 01 -> 18)",
        "profile_url": "https://medium.com/@nuwansarat",
        "articles": {},
    }
    if not state_file.is_file():
        return default_meta
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default_meta
    if not isinstance(data, Mapping):
        return default_meta

    art_map = data.get("articles")
    if isinstance(art_map, Mapping):
        for slug, info in art_map.items():
            if not isinstance(info, Mapping):
                continue
            art = db.get_article(str(slug))
            if art is None:
                continue
            m_id = str(info.get("medium_post_id") or "").strip() or None
            m_url = str(info.get("medium_url") or "").strip() or None
            m_pub = str(info.get("medium_publication") or "").strip() or None
            m_st = str(info.get("medium_status") or "").strip() or None
            changed = False
            if m_id and art.medium_post_id != m_id:
                art.medium_post_id = m_id
                changed = True
            if m_url and art.medium_url != m_url:
                art.medium_url = m_url
                changed = True
            if m_pub and art.medium_publication != m_pub:
                art.medium_publication = m_pub
                changed = True
            if m_st and art.medium_status != m_st:
                art.medium_status = m_st
                changed = True
            if changed:
                db.save_article(art)
            v_val = info.get("views")
            c_val = info.get("claps") or info.get("clicks")
            if isinstance(v_val, int) and not isinstance(v_val, bool) and v_val > 0:
                db.upsert_channel_metrics_monotonic(
                    slug=art.slug,
                    channel="medium",
                    min_views=v_val,
                    min_clicks=int(c_val) if isinstance(c_val, int) and not isinstance(c_val, bool) else 0,
                    min_reactions=int(c_val) if isinstance(c_val, int) and not isinstance(c_val, bool) else 0,
                )

    return {
        "reading_list_url": str(data.get("reading_list_url") or default_meta["reading_list_url"]),
        "reading_list_title": str(data.get("reading_list_title") or default_meta["reading_list_title"]),
        "profile_url": str(data.get("profile_url") or default_meta["profile_url"]),
        "articles": dict(art_map) if isinstance(art_map, Mapping) else {},
    }


def persist_medium_article_state(
    config: AppConfig,
    *,
    slug: str,
    medium_url: str = "",
    medium_publication: str = "",
    medium_status: str = "",
    views: Optional[int] = None,
    clicks: Optional[int] = None,
) -> None:
    """Update `state/medium_state.json` when logging Medium URLs/publication status in the live workspace."""
    state_file = config.project_root / "state" / "medium_state.json"
    if not state_file.parent.is_dir():
        return
    existing: dict[str, Any] = {
        "reading_list_url": "https://medium.com/@nuwansarat/list/python-ai-reliability-curriculum-days-01-18-2ee31b38b4b4",
        "reading_list_title": "Python & AI Reliability Curriculum (Days 01 -> 18)",
        "profile_url": "https://medium.com/@nuwansarat",
        "articles": {},
    }
    if state_file.is_file():
        try:
            loaded = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing.update(loaded)
        except (OSError, ValueError):
            pass
    arts = dict(existing.get("articles") or {})
    cur = dict(arts.get(slug) or {})
    if medium_url.strip():
        cur["medium_url"] = medium_url.strip()
    if medium_publication.strip():
        cur["medium_publication"] = medium_publication.strip()
    if medium_status.strip():
        cur["medium_status"] = medium_status.strip()
    if views is not None:
        cur["views"] = int(views)
    if clicks is not None:
        cur["claps"] = int(clicks)
    arts[slug] = cur
    existing["articles"] = arts
    try:
        state_file.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def _next_colombo_slot_info() -> dict[str, str]:
    now_ist = datetime.now(COLOMBO_TZ)
    slot_times = ((8, 30), (14, 30), (20, 30))
    next_dt: Optional[datetime] = None
    for hr, mn in slot_times:
        cand = now_ist.replace(hour=hr, minute=mn, second=0, microsecond=0)
        if cand > now_ist:
            next_dt = cand
            break
    if next_dt is None:
        next_dt = (now_ist + timedelta(days=1)).replace(
            hour=slot_times[0][0],
            minute=slot_times[0][1],
            second=0,
            microsecond=0,
        )
    delta_min = max(1, int((next_dt - now_ist).total_seconds() // 60))
    hrs, mins = divmod(delta_min, 60)
    countdown = f"{hrs}h {mins:02d}m" if hrs > 0 else f"{mins}m"
    return {
        "now_colombo": now_ist.strftime("%b %d, %Y · %H:%M IST"),
        "next_slot_label": next_dt.strftime("%H:%M Asia/Colombo"),
        "countdown": countdown,
    }


def _disk_health_info(path: Path) -> dict[str, Any]:
    try:
        target = path if path.exists() else path.parent
        usage = shutil.disk_usage(str(target))
        free_gib = round(usage.free / float(1024**3), 2)
        total_gib = round(usage.total / float(1024**3), 2)
        return {
            "free_gib": free_gib,
            "total_gib": total_gib,
            "healthy": free_gib >= 4.0,
            "status_label": f"{free_gib:.2f} GiB Free",
        }
    except OSError:
        return {"free_gib": 0.0, "total_gib": 0.0, "healthy": True, "status_label": "Healthy"}


def _build_seo_geo_health(
    config: AppConfig,
    verified_articles: list[Any],
) -> dict[str, Any]:
    """Inspect site SEO/GEO files & post-level schema/GEO blocks without mid-build false negatives."""
    posts_total = len(verified_articles)
    posts_seo_geo_ready = 0
    required_post_markers = (
        "application/ld+json",
        "geo-citation-summary",
        "geo-faq",
        "geo-cluster-links",
        "og:title",
    )
    for art in verified_articles:
        post_html_path = config.site_dir / "posts" / str(art.slug) / "index.html"
        if not post_html_path.is_file():
            continue
        try:
            post_txt = post_html_path.read_text(encoding="utf-8")
        except OSError:
            continue
        if all(marker in post_txt for marker in required_post_markers):
            posts_seo_geo_ready += 1

    files_status = {
        "robots_txt": (config.site_dir / "robots.txt").is_file(),
        "llms_txt": (config.site_dir / "llms.txt").is_file(),
        "llms_full_txt": (config.site_dir / "llms-full.txt").is_file(),
        "sitemap_xml": (config.site_dir / "sitemap.xml").is_file(),
        "articles_json": (config.site_dir / "articles.json").is_file(),
        "curriculum_ledger_json": (config.site_dir / "curriculum_ledger.json").is_file(),
    }
    core_roots_present = all(
        files_status[k] for k in ("robots_txt", "llms_txt", "llms_full_txt", "sitemap_xml")
    )
    audit_passed: Optional[bool] = None
    errors_count = 0
    if core_roots_present:
        audit_res = audit_site_seo_geo(
            config.site_dir,
            articles=verified_articles,
            base_url=config.canonical_base_url,
        )
        audit_passed = bool(audit_res.get("passed"))
        errors_count = len(audit_res.get("errors") or [])
        status_label = "READY" if audit_passed else "NEEDS ATTENTION"
    else:
        status_label = "ROOT FILES PENDING"

    return {
        "ai_crawlers_count": len(AI_CRAWLERS),
        "ai_crawlers": list(AI_CRAWLERS),
        "required_schemas": list(REQUIRED_JSONLD_TYPES),
        "required_schemas_count": len(REQUIRED_JSONLD_TYPES),
        "posts_total": posts_total,
        "posts_seo_geo_ready": posts_seo_geo_ready,
        "files": files_status,
        "audit_passed": audit_passed,
        "status_label": status_label,
        "errors_count": errors_count,
    }


def _build_trends_and_listing_readiness(
    config: AppConfig,
    eff_db: PipelineDatabase,
    verified_articles: list[Any],
    curriculum_series: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble strictly 3-pillar reliability trend counts & subagent listing packet readiness (no live network)."""
    pillar_keys = ("pillar_a", "pillar_b", "pillar_c")
    article_counts: dict[str, int] = {p: 0 for p in pillar_keys}
    view_counts: dict[str, int] = {p: 0 for p in pillar_keys}
    for item in curriculum_series:
        p = str(item.get("pillar") or "")
        if p in article_counts:
            article_counts[p] += 1
            view_counts[p] += int(item.get("views") or 0)

    live_signals: dict[str, int] = {p: 0 for p in pillar_keys}
    unused_trending: dict[str, int] = {p: 0 for p in pillar_keys}
    top_db_signal: dict[str, tuple[str, float]] = {}
    with eff_db._connect() as conn:
        for row in conn.execute(
            """
            SELECT pillar,
                   COUNT(*) AS live_cnt,
                   SUM(CASE WHEN used_at IS NULL AND score >= 265 THEN 1 ELSE 0 END) AS unused_cnt
              FROM signals
             WHERE source != 'deterministic_seed'
             GROUP BY pillar
            """
        ).fetchall():
            p = str(row["pillar"] or "")
            if p in live_signals:
                live_signals[p] = int(row["live_cnt"] or 0)
                unused_trending[p] = int(row["unused_cnt"] or 0)

        for p in pillar_keys:
            top_row = conn.execute(
                """
                SELECT title, score
                  FROM signals
                 WHERE pillar = ?
                   AND used_at IS NULL
                 ORDER BY CASE WHEN source != 'deterministic_seed' THEN 0 ELSE 1 END ASC,
                          score DESC,
                          id ASC
                 LIMIT 1
                """,
                (p,),
            ).fetchone()
            if top_row is not None:
                top_db_signal[p] = (
                    str(top_row["title"] or "").replace("`", ""),
                    float(top_row["score"] or 0),
                )

    offline_top: dict[str, tuple[str, float]] = {}
    try:
        off_res = research_market_trends(offline=True, limit=12)
        for cand in off_res.get("candidates") or []:
            p = str(cand.get("pillar") or "")
            if p in pillar_keys and p not in offline_top:
                offline_top[p] = (
                    str(cand.get("hook_title") or "").replace("`", ""),
                    float(cand.get("composite_score") or 0.0),
                )
    except Exception:
        offline_top = {}

    pillars_out: list[dict[str, Any]] = []
    for p_key in pillar_keys:
        meta = PILLAR_META[p_key]
        sig_title, sig_score = top_db_signal.get(p_key) or offline_top.get(p_key) or (meta["label"], 0.0)
        pillars_out.append(
            {
                "pillar": p_key,
                "label": meta["label"],
                "articles_count": article_counts[p_key],
                "total_views": view_counts[p_key],
                "live_signals_total": live_signals[p_key],
                "unused_trending_count": unused_trending[p_key],
                "top_signal_title": sig_title.replace("`", ""),
                "top_signal_score": round(sig_score, 1),
            }
        )

    packets_exported = sum(
        1
        for a in verified_articles
        if (config.exports_dir / str(a.slug) / "listing_packets.json").is_file()
    )
    return {
        "pillars": pillars_out,
        "listing_readiness": {
            "configured_channels": 7,
            "publications_count": len(PUBLICATIONS),
            "radar_communities_count": len(RADAR_COMMUNITIES),
            "max_storefront_links": MAX_STOREFRONT_LINKS_PER_ARTICLE,
            "packets_exported": packets_exported,
            "articles_total": len(verified_articles),
        },
    }


def _build_daily_timeseries(
    *,
    articles: list[Any],
    snapshots: list[dict[str, Any]],
    publish_runs: list[dict[str, Any]],
    orders: list[Any],
    total_views_now: int,
    total_eng_now: int,
    total_clicks_now: int,
    today_iso: str,
) -> list[dict[str, Any]]:
    """Construct a continuous 14-day Cloudflare calendar time-series combining live snapshots & run history."""
    try:
        end_d = date.fromisoformat(today_iso[:10])
    except ValueError:
        end_d = datetime.now(COLOMBO_TZ).date()

    snap_by_date_ch: dict[tuple[str, str], dict[str, Any]] = {}
    distinct_snap_dates: set[str] = set()
    for s in snapshots:
        sd = str(s.get("snapshot_date") or "")[:10]
        ch = str(s.get("channel") or "")
        if sd and ch:
            snap_by_date_ch[(sd, ch)] = s
            distinct_snap_dates.add(sd)

    runs_by_date: dict[str, int] = defaultdict(int)
    for r in publish_runs:
        rd = str(r.get("started_at") or "")[:10]
        if rd:
            runs_by_date[rd] += 1

    active_orders = [o for o in orders if not o.refunded]
    days_window = 14
    start_d = end_d - timedelta(days=days_window - 1)

    series: list[dict[str, Any]] = []
    for idx in range(days_window):
        cur_d = start_d + timedelta(days=idx)
        d_iso = cur_d.isoformat()
        human_short = cur_d.strftime("%b %d")

        if (d_iso, "all") in snap_by_date_ch:
            all_s = snap_by_date_ch[(d_iso, "all")]
            dev_s = snap_by_date_ch.get((d_iso, "devto"), {})
            wh_s = snap_by_date_ch.get((d_iso, "whop"), {})
            med_s = snap_by_date_ch.get((d_iso, "medium"), {})
            pt_s = snap_by_date_ch.get((d_iso, "patreon"), {})
            series.append(
                {
                    "date": d_iso,
                    "label": human_short,
                    "views": int(all_s.get("views") or 0),
                    "devto_views": int(dev_s.get("views") or 0),
                    "whop_views": int(wh_s.get("views") or 0),
                    "medium_views": int(med_s.get("views") or 0),
                    "patreon_views": int(pt_s.get("views") or 0),
                    "engagement": int(all_s.get("engagement") or 0),
                    "clicks": int(all_s.get("clicks") or 0),
                    "articles_live": int(all_s.get("articles_live") or 0),
                    "runs": runs_by_date.get(d_iso, 0),
                    "net_usd": round(int(all_s.get("net_cents") or 0) / 100.0, 2),
                    "synthetic_backfill": False,
                }
            )
        else:
            arts_up_to = [
                a for a in articles if (str(a.created_at or d_iso)[:10] <= d_iso)
            ]
            live_n = len(arts_up_to)
            total_arts = max(1, len(articles))
            ratio = min(1.0, live_n / float(total_arts))
            prog = (idx + 1) / float(days_window)
            weight = round((0.35 * ratio) + (0.65 * (prog**1.6)), 4) if d_iso < end_d.isoformat() else 1.0
            ords_up_to = [o for o in active_orders if str(o.created_at or "")[:10] <= d_iso]
            net_c = sum(int(o.net_cents) for o in ords_up_to)
            est_views = total_views_now if d_iso == end_d.isoformat() else int(round(total_views_now * weight))
            est_clicks = total_clicks_now if d_iso == end_d.isoformat() else int(round(total_clicks_now * weight))
            est_eng = total_eng_now if d_iso == end_d.isoformat() else int(round(total_eng_now * weight))
            series.append(
                {
                    "date": d_iso,
                    "label": human_short,
                    "views": est_views,
                    "devto_views": est_views,
                    "whop_views": 0,
                    "medium_views": 0,
                    "patreon_views": 0,
                    "engagement": est_eng,
                    "clicks": est_clicks,
                    "articles_live": live_n,
                    "runs": runs_by_date.get(d_iso, 0),
                    "net_usd": round(net_c / 100.0, 2),
                    "synthetic_backfill": d_iso != end_d.isoformat(),
                }
            )
    return series


def build_insights_payload(
    config: AppConfig,
    *,
    db: Optional[PipelineDatabase] = None,
) -> dict[str, Any]:
    """Assemble the complete multi-platform telemetry payload for `/api/insights` and SSR."""
    eff_db = db or PipelineDatabase(config.db_path)
    medium_meta = hydrate_medium_state(config, eff_db)
    counts = eff_db.summary_counts()
    articles = sorted(
        eff_db.list_articles(verified_only=False),
        key=lambda a: (int(a.series_day or 999), a.slug),
    )
    verified_articles = [
        a for a in articles if a.status in {"code_verified", "staged_draft", "published_live"}
    ]
    metrics = eff_db.list_channel_metrics()
    orders = eff_db.list_store_orders(include_refunded=True)
    publish_runs = eff_db.list_publish_runs(limit=16)
    exp_report = build_experiment_report(eff_db, config)

    today_iso = colombo_today_iso()
    snapshots = eff_db.list_metric_snapshots(limit_days=30)
    if not snapshots and verified_articles:
        eff_db.record_metric_snapshot(snapshot_date=today_iso)
        snapshots = eff_db.list_metric_snapshots(limit_days=30)

    metrics_by_slug_ch: dict[tuple[str, str], Any] = {(m.slug, m.channel): m for m in metrics}
    ch_rollups: dict[str, dict[str, int]] = defaultdict(
        lambda: {"views": 0, "clicks": 0, "reactions": 0, "comments": 0}
    )
    for m in metrics:
        slot = ch_rollups[m.channel]
        slot["views"] += int(m.views)
        slot["clicks"] += int(m.clicks)
        slot["reactions"] += int(m.reactions)
        slot["comments"] += int(m.comments)

    manifest_path = config.dist_dir / "manifest.json"
    products: list[dict[str, Any]] = []
    if manifest_path.is_file():
        try:
            products = json.loads(manifest_path.read_text(encoding="utf-8")).get("products", [])
        except ValueError:
            products = []

    curriculum_series: list[dict[str, Any]] = []
    for idx, art in enumerate(verified_articles, start=1):
        d_num = int(art.series_day or idx)
        denom = series_day_denominator(d_num)
        dev_m = metrics_by_slug_ch.get((art.slug, "devto"))
        wh_m = metrics_by_slug_ch.get((art.slug, "whop"))
        pt_m = metrics_by_slug_ch.get((art.slug, "patreon"))
        med_m = metrics_by_slug_ch.get((art.slug, "medium"))
        sub_m = metrics_by_slug_ch.get((art.slug, "substack"))
        web_m = metrics_by_slug_ch.get((art.slug, "canonical_site"))
        pin_m = metrics_by_slug_ch.get((art.slug, "pinterest"))
        blg_m = metrics_by_slug_ch.get((art.slug, "blogger"))
        x_m = metrics_by_slug_ch.get((art.slug, "x"))

        dev_v = int(dev_m.views) if dev_m else 0
        dev_r = int(dev_m.reactions) if dev_m else 0
        dev_c = int(dev_m.comments) if dev_m else 0
        wh_v = int(wh_m.views) if wh_m else 0
        wh_r = int(wh_m.reactions) if wh_m else 0
        wh_c = int(wh_m.comments) if wh_m else 0
        pt_v = int(pt_m.views) if pt_m else 0
        med_v = int(med_m.views) if med_m else 0
        sub_v = int(sub_m.views) if sub_m else 0
        sub_r = int(sub_m.reactions) if sub_m else 0
        sub_c = int(sub_m.comments) if sub_m else 0
        web_v = int(web_m.views) if web_m else 0
        pin_v = int(pin_m.views) if pin_m else 0
        blg_v = int(blg_m.views) if blg_m else 0
        x_v = int(x_m.views) if x_m else 0
        x_r = int(x_m.reactions) if x_m else 0
        x_c = int(x_m.comments) if x_m else 0

        tot_v = dev_v + wh_v + pt_v + med_v + sub_v + web_v + pin_v + blg_v + x_v
        tot_clicks = sum(
            int(x.clicks)
            for x in (dev_m, wh_m, pt_m, med_m, sub_m, web_m, pin_m, blg_m, x_m)
            if x is not None
        )
        tot_eng = (
            dev_r
            + dev_c
            + wh_r
            + wh_c
            + sub_r
            + sub_c
            + x_r
            + x_c
            + (int(pt_m.reactions + pt_m.comments) if pt_m else 0)
        )
        dur_ms = float(art.verification.get("total_duration_ms", 0.0) or 0.0)

        curriculum_series.append(
            {
                "slug": art.slug,
                "series_day": d_num,
                "day_label": f"Day {d_num:02d}",
                "day_badge": f"Day {d_num:02d}/{denom}",
                "pillar": art.pillar,
                "pillar_label": PILLAR_META.get(art.pillar, PILLAR_META["pillar_a"])["label"],
                "weekday": PILLAR_META.get(art.pillar, PILLAR_META["pillar_a"])["weekday"],
                "title": art.title.replace("`", ""),
                "subtitle": art.subtitle.replace("`", ""),
                "word_count": int(art.word_count),
                "code_blocks_tested": int(art.verification.get("code_blocks_tested", 0) or 0),
                "verify_ms": round(dur_ms, 1),
                "status": art.status,
                "created_date": (art.created_at or today_iso)[:10],
                "canonical_url": art.canonical_url,
                "whop_site_url": f"https://faultlessai.whop.site/article/{art.slug}",
                "devto_article_id": art.devto_article_id,
                "devto_url": art.devto_url or "",
                "whop_post_id": art.whop_post_id or "",
                "whop_url": art.whop_url or "",
                "patreon_post_id": art.patreon_post_id or "",
                "patreon_url": art.patreon_url or "",
                "medium_post_id": art.medium_post_id or "",
                "medium_url": art.medium_url or "",
                "medium_publication": art.medium_publication or "",
                "medium_status": art.medium_status or "",
                "substack_post_id": art.substack_post_id or "",
                "substack_url": art.substack_url or "",
                "blogger_post_id": art.blogger_post_id or "",
                "blogger_url": art.blogger_url or "",
                "pinterest_pin_id": art.pinterest_pin_id or "",
                "pinterest_url": art.pinterest_url or "",
                "views": tot_v,
                "devto_views": dev_v,
                "devto_reactions": dev_r,
                "devto_comments": dev_c,
                "whop_views": wh_v,
                "whop_likes": wh_r,
                "patreon_views": pt_v,
                "medium_views": med_v,
                "substack_views": sub_v,
                "substack_reactions": sub_r,
                "substack_comments": sub_c,
                "x_views": x_v,
                "clicks": tot_clicks,
                "engagement": max(tot_eng, tot_clicks),
            }
        )

    total_views = max(
        sum(item["views"] for item in curriculum_series),
        sum(r["views"] for r in ch_rollups.values()),
    )
    total_clicks = max(
        sum(item["clicks"] for item in curriculum_series),
        sum(r["clicks"] for r in ch_rollups.values()),
    )
    total_reactions = sum(r["reactions"] for r in ch_rollups.values())
    total_comments = sum(r["comments"] for r in ch_rollups.values())
    total_eng = max(total_reactions + total_comments, total_clicks)
    overall_ctr = round((total_clicks / float(total_views)) * 100.0, 2) if total_views > 0 else 0.0

    daily_series = _build_daily_timeseries(
        articles=verified_articles,
        snapshots=snapshots,
        publish_runs=publish_runs,
        orders=orders,
        total_views_now=total_views,
        total_eng_now=total_eng,
        total_clicks_now=total_clicks,
        today_iso=today_iso,
    )

    total_verified_n = len(verified_articles)
    devto_live_n = sum(1 for a in verified_articles if a.devto_article_id is not None)
    whop_live_n = sum(1 for a in verified_articles if a.whop_post_id)
    patreon_live_n = sum(1 for a in verified_articles if a.patreon_post_id)
    medium_live_n = sum(1 for a in verified_articles if a.medium_url or a.medium_post_id)
    substack_live_n = sum(1 for a in verified_articles if a.substack_url or a.substack_post_id)
    blogger_live_n = sum(1 for a in verified_articles if a.blogger_post_id)
    pins_ready_n = sum(
        1 for a in verified_articles if (config.site_dir / "pins" / f"{a.slug}.png").is_file() or a.pinterest_pin_id
    )
    x_live_n = sum(1 for m in metrics if m.channel == "x" and (m.views > 0 or m.clicks > 0))

    platforms_list: list[dict[str, Any]] = [
        {
            "key": "devto",
            "name": "DEV.to (@tharushanuwansara · Faultless AI)",
            "mode": "LIVE API v1" if config.devto_api_key else "DRY RUN",
            "connected": bool(config.devto_api_key),
            "live_count": devto_live_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["devto"]["views"],
            "reactions": ch_rollups["devto"]["reactions"],
            "comments": ch_rollups["devto"]["comments"],
            "clicks": ch_rollups["devto"]["clicks"],
            "net_usd": float((exp_report["channels"].get("devto") or {}).get("net_usd", 0.0)),
            "external_url": "https://dev.to/tharushanuwansara",
            "accent": "#364fc7",
        },
        {
            "key": "whop",
            "name": "Whop Storefront & Forum",
            "mode": "LIVE API v1" if config.whop_api_key else "PACK READY",
            "connected": bool(config.whop_api_key),
            "live_count": whop_live_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["whop"]["views"],
            "reactions": ch_rollups["whop"]["reactions"],
            "comments": ch_rollups["whop"]["comments"],
            "clicks": ch_rollups["whop"]["clicks"],
            "net_usd": float((exp_report["storefronts"].get("whop") or {}).get("net_usd", 0.0)),
            "external_url": config.whop_store_url or "https://whop.com/tharusha-nuwansara",
            "accent": "#0d9488",
        },
        {
            "key": "medium",
            "name": "Medium (@nuwansarat · The Repo & Stackademic)",
            "mode": "ORDERED LIST + PUBS" if medium_live_n > 0 else "IMPORT READY",
            "connected": medium_live_n > 0,
            "live_count": medium_live_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["medium"]["views"],
            "reactions": ch_rollups["medium"]["reactions"],
            "comments": ch_rollups["medium"]["comments"],
            "clicks": ch_rollups["medium"]["clicks"],
            "net_usd": float((exp_report["channels"].get("medium") or {}).get("net_usd", 0.0)),
            "external_url": medium_meta["reading_list_url"],
            "accent": "#d97706",
        },
        {
            "key": "patreon",
            "name": "Patreon (NuwansaraT · Ordered Collection)",
            "mode": "LIVE API v2" if config.patreon_creator_access_token else "PACK READY",
            "connected": bool(config.patreon_creator_access_token),
            "live_count": patreon_live_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["patreon"]["views"],
            "reactions": ch_rollups["patreon"]["reactions"],
            "comments": ch_rollups["patreon"]["comments"],
            "clicks": ch_rollups["patreon"]["clicks"],
            "net_usd": float((exp_report["storefronts"].get("patreon") or {}).get("net_usd", 0.0)),
            "external_url": config.patreon_url or "https://www.patreon.com/NuwansaraT",
            "accent": "#e8590c",
        },
        {
            "key": "canonical_site",
            "name": "Faultless AI Web Hub (whop.site + GitHub Pages)",
            "mode": "LIVE JSON + RSS",
            "connected": True,
            "live_count": total_verified_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["canonical_site"]["views"],
            "reactions": ch_rollups["canonical_site"]["reactions"],
            "comments": ch_rollups["canonical_site"]["comments"],
            "clicks": ch_rollups["canonical_site"]["clicks"],
            "net_usd": float((exp_report["channels"].get("canonical_site") or {}).get("net_usd", 0.0)),
            "external_url": "https://faultlessai.whop.site/",
            "accent": "#495057",
        },
        {
            "key": "substack",
            "name": "Substack (faultlessai.substack.com · Free Archive & Notes)",
            "mode": "LIVE ARCHIVE SYNC" if substack_live_n > 0 else "RSS + STUDIO READY",
            "connected": substack_live_n > 0 or (config.site_dir / "substack_feed.xml").is_file(),
            "live_count": substack_live_n if substack_live_n > 0 else (total_verified_n if (config.site_dir / "substack_feed.xml").is_file() else 0),
            "prepared_count": total_verified_n,
            "views": ch_rollups["substack"]["views"],
            "reactions": ch_rollups["substack"]["reactions"],
            "comments": ch_rollups["substack"]["comments"],
            "clicks": ch_rollups["substack"]["clicks"],
            "net_usd": float((exp_report["channels"].get("substack") or {}).get("net_usd", 0.0)),
            "external_url": config.substack_publication_url or f"{config.canonical_base_url}/substack_feed.xml",
            "accent": "#ea580c",
        },
        {
            "key": "pinterest",
            "name": "Pinterest Visual Feed (1000x1500 Pins)",
            "mode": "LIVE API v5" if config.pinterest_access_token else "RSS AUTO-FEED",
            "connected": pins_ready_n > 0,
            "live_count": pins_ready_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["pinterest"]["views"],
            "reactions": ch_rollups["pinterest"]["reactions"],
            "comments": ch_rollups["pinterest"]["comments"],
            "clicks": ch_rollups["pinterest"]["clicks"],
            "net_usd": float((exp_report["channels"].get("pinterest") or {}).get("net_usd", 0.0)),
            "external_url": f"{config.canonical_base_url}/pinterest_feed.xml",
            "accent": "#be123c",
        },
        {
            "key": "blogger",
            "name": "Google Blogger Series Mirror",
            "mode": "LIVE API v3" if (config.blogger_blog_id and config.blogger_refresh_token) else "HTML EXPORT",
            "connected": bool(config.blogger_blog_id and config.blogger_refresh_token),
            "live_count": blogger_live_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["blogger"]["views"],
            "reactions": ch_rollups["blogger"]["reactions"],
            "comments": ch_rollups["blogger"]["comments"],
            "clicks": ch_rollups["blogger"]["clicks"],
            "net_usd": float((exp_report["channels"].get("blogger") or {}).get("net_usd", 0.0)),
            "external_url": f"{config.canonical_base_url}/",
            "accent": "#64748b",
        },
        {
            "key": "x",
            "name": "X (x.com · 2-Post Technical Threads)",
            "mode": "LIVE THREADS" if x_live_n > 0 else "THREAD PACK READY",
            "connected": bool(getattr(config, "x_profile_url", "")),
            "live_count": x_live_n,
            "prepared_count": total_verified_n,
            "views": ch_rollups["x"]["views"],
            "reactions": ch_rollups["x"]["reactions"],
            "comments": ch_rollups["x"]["comments"],
            "clicks": ch_rollups["x"]["clicks"],
            "net_usd": float((exp_report["channels"].get("x") or {}).get("net_usd", 0.0)),
            "external_url": getattr(config, "x_profile_url", "") or "https://x.com",
            "accent": "#171717",
        },
    ]

    max_plat_views = max([p["views"] for p in platforms_list] + [1])
    for p in platforms_list:
        p["share_of_max_pct"] = round((p["views"] / float(max_plat_views)) * 100.0, 1) if p["views"] > 0 else 0.0
        p["ctr_pct"] = round((p["clicks"] / float(p["views"])) * 100.0, 2) if p["views"] > 0 else 0.0

    radar_json_path = config.exports_dir / "daily_1hr_radar.json"
    radar_preview: list[dict[str, Any]] = []
    if radar_json_path.is_file():
        try:
            rad_obj = json.loads(radar_json_path.read_text(encoding="utf-8"))
            for t in (rad_obj.get("threads") or [])[:4]:
                if isinstance(t, Mapping):
                    radar_preview.append(
                        {
                            "platform": str(t.get("platform") or "Dev Thread"),
                            "title": str(t.get("title") or "").replace("`", ""),
                            "url": str(t.get("url") or ""),
                            "topic_badge": str(t.get("topic_badge") or "Python Stdlib"),
                        }
                    )
        except (OSError, ValueError):
            radar_preview = []

    slot_info = _next_colombo_slot_info()
    disk_info = _disk_health_info(config.project_root)
    daily_budget = persist_daily_budget_checkpoint(eff_db, config)
    reach_forecast = daily_budget.get("reach_forecast") or compute_24h_reach_forecast(
        eff_db,
        config,
        daily_budget=daily_budget,
    )
    active_cyc = daily_budget["active_cycle"]
    runway_stat = daily_budget["runway"]
    seo_geo_health = _build_seo_geo_health(config, verified_articles)
    trends_and_listing = _build_trends_and_listing_readiness(
        config,
        eff_db,
        verified_articles,
        curriculum_series,
    )

    return {
        "generated_at": utc_now_iso(),
        "brand_name": config.brand_name or "Faultless AI",
        "author_name": config.author_name,
        "timezone": config.timezone,
        "legacy_nasio_mode": config.is_legacy_nasio_mode,
        "kpis": {
            "total_views": total_views,
            "total_clicks": total_clicks,
            "total_reactions": total_reactions,
            "total_comments": total_comments,
            "total_engagement": total_eng,
            "ctr_pct": overall_ctr,
            "net_usd": float(exp_report["totals"]["net_usd"]),
            "gross_usd": round(int(exp_report["totals"]["gross_cents"]) / 100.0, 2),
            "paid_orders": int(exp_report["totals"]["paid_orders"]),
            "free_downloads": int(exp_report["totals"]["free_downloads"]),
            "daily_target_usd": float(daily_budget["target_usd"]),
            "daily_active_net_usd": float(active_cyc["net_usd"]),
            "daily_remaining_usd": float(active_cyc["remaining_usd"]),
            "daily_days_funded": float(runway_stat["days_funded"]),
            "daily_streak_days": int(runway_stat["streak_days"]),
            "daily_countdown": str(active_cyc["countdown_hms"]),
            "verified_articles": total_verified_n,
            "target_articles": max(30, series_day_denominator(total_verified_n or 1)),
            "devto_live": devto_live_n,
            "whop_live": whop_live_n,
            "medium_live": medium_live_n,
            "substack_live": substack_live_n,
            "patreon_live": patreon_live_n,
            "signals_unused": int(counts["signals_unused"]),
            "connected_platforms": sum(1 for p in platforms_list if p["connected"]),
            "total_platforms": len(platforms_list),
        },
        "daily_budget": daily_budget,
        "reach_forecast": reach_forecast,
        "seo_geo": seo_geo_health,
        "trends_and_listing": trends_and_listing,
        "platforms": platforms_list,
        "medium": medium_meta,
        "timeseries": {
            "daily": daily_series,
            "curriculum": curriculum_series,
        },
        "products": products,
        "checkout_urls": {
            "free": config.free_checkout_url,
            "micro": config.micro_checkout_url,
            "impulse": config.impulse_checkout_url,
            "paid": config.paid_checkout_url,
            "challenge": config.challenge_checkout_url,
            "whop_store": config.whop_store_url,
            "patreon": config.patreon_url,
        },
        "orders": [o.to_dict() for o in reversed(orders[-20:])],
        "automation": {
            **slot_info,
            "cron_schedule": "08:30, 14:30, 20:30 IST (Content) + 15:30 IST ($1.00 Daily Target Checkpoint)",
            "recent_runs": publish_runs[:8],
            "disk": disk_info,
        },
        "radar_threads": radar_preview,
        "experiment": exp_report,
    }


DASHBOARD_EXTRA_CSS = """
  /* Faultless AI × Cloudflare Precision Analytics Layer */
  .cf-container {
    width: 100%;
    max-width: 1360px;
    margin: 0 auto;
    padding: 0 1.5rem;
  }
  @media (min-width: 1180px) {
    .site-header .header-inner {
      flex-wrap: nowrap;
      gap: 0.85rem;
    }
    .site-header .ed-desk-list {
      flex-wrap: nowrap;
      gap: 0.1rem;
    }
    .site-header .ed-desk-tab {
      padding: 0.45rem 0.55rem;
      font-size: 0.74rem;
      white-space: nowrap;
    }
    .site-header .ed-header-controls {
      flex-wrap: nowrap;
      flex-shrink: 0;
      gap: 0.5rem;
    }
    .site-header .btn {
      padding: 0.48rem 0.92rem;
      font-size: 0.84rem;
      white-space: nowrap;
    }
  }
  @media (max-width: 640px) {
    .cf-container { padding: 0 1rem; }
  }
  .cf-header-left {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.65rem;
  }
  .cf-divider {
    width: 1px;
    height: 20px;
    background: var(--border);
  }
  .cf-subbrand {
    font-family: var(--font-sans);
    font-size: 0.86rem;
    font-weight: 500;
    color: var(--text-muted);
  }
  .cf-status-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.22rem 0.6rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    background: var(--badge-ok-bg);
    color: var(--badge-ok-fg);
    border: 1px solid transparent;
  }
  .cf-status-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
  }
  .btn, .nav-link, .ed-desk-tab {
    transition: transform 140ms cubic-bezier(0.23, 1, 0.32, 1), background-color 140ms ease, border-color 140ms ease;
  }
  a.badge {
    display: inline-flex;
    align-items: center;
    min-height: 44px;
    padding: 0.35rem 0.65rem;
    text-decoration: none;
  }
  .cf-page-view[hidden] {
    display: none !important;
  }
  .cf-dispatch-card[data-page-hidden="1"] {
    display: none !important;
  }
  .ed-desk-tab.is-active,
  .ed-desk-tab[aria-current="page"] {
    color: var(--text);
    font-weight: 700;
    background: var(--surface);
    border-radius: 6px 6px 0 0;
    box-shadow: inset 0 -2px 0 var(--accent);
  }
  .cf-page-head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 0.65rem 1.25rem;
    padding: 1.35rem 0 0.25rem;
  }
  .cf-breadcrumb {
    font-family: var(--font-main);
    font-size: 0.74rem;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--accent);
    margin-bottom: 0.2rem;
  }
  .cf-page-title {
    margin: 0;
    font-family: var(--font-secondary);
    font-size: 1.65rem;
    font-weight: 400;
    letter-spacing: -0.018em;
    color: var(--text);
  }
  .cf-page-subtitle {
    margin: 0.22rem 0 0;
    font-size: 0.86rem;
    color: var(--text-muted);
  }
  .cf-jump-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.9rem;
  }
  @media (max-width: 980px) {
    .cf-jump-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 560px) {
    .cf-jump-grid { grid-template-columns: minmax(0, 1fr); }
  }
  a.cf-jump-card {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 0.35rem;
    min-height: 44px;
    padding: 1rem 1.15rem;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    text-decoration: none;
    color: var(--text);
    transition: border-color 140ms ease, background-color 140ms ease, transform 140ms cubic-bezier(0.23, 1, 0.32, 1);
  }
  a.cf-jump-card:hover {
    border-color: var(--accent);
    background: var(--surface-subtle);
  }
  a.cf-jump-card:active {
    transform: scale(0.99);
  }
  .cf-jump-kicker {
    font-family: var(--font-main);
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: var(--accent);
  }
  .cf-jump-title {
    font-family: var(--font-secondary);
    font-size: 1.15rem;
    color: var(--text);
  }
  .cf-jump-sub {
    font-size: 0.8rem;
    color: var(--text-muted);
    font-variant-numeric: tabular-nums;
  }
  .cf-pager-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    margin-top: 1.1rem;
    padding-top: 0.9rem;
    border-top: 1px solid var(--border);
  }
  .cf-pager-btns {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }
  .cf-page-btn {
    min-height: 44px;
    min-width: 44px;
    padding: 0.35rem 0.75rem;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text);
    font-family: var(--font-sans);
    font-size: 0.82rem;
    font-weight: 500;
    font-variant-numeric: tabular-nums;
    cursor: pointer;
  }
  .cf-page-btn[aria-current="page"],
  .cf-page-btn.is-active {
    background: var(--text);
    color: var(--bg);
    border-color: var(--text);
    font-weight: 600;
  }
  .cf-page-btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
  .btn:active, .nav-link:active, .ed-desk-tab:active {
    transform: scale(0.98);
  }
  @media (prefers-reduced-motion: reduce) {
    .btn, .nav-link, .ed-desk-tab { transition: none; }
    .btn:active, .nav-link:active, .ed-desk-tab:active { transform: none; }
  }

  /* Band 1: Cloudflare Seamless Hairline KPI Strip */
  .cf-band {
    padding: 1.5rem 0 0;
  }
  .cf-kpi-panel {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
  }
  @media (max-width: 1100px) {
    .cf-kpi-panel { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  }
  @media (max-width: 640px) {
    .cf-kpi-panel { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 400px) {
    .cf-kpi-panel { grid-template-columns: minmax(0, 1fr); }
  }
  .cf-kpi-cell {
    padding: 1.05rem 1.15rem;
    border-right: 1px solid var(--border);
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 0.35rem;
  }
  .cf-kpi-kicker {
    font-family: var(--font-main);
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    color: var(--text-muted);
    text-transform: uppercase;
  }
  .cf-kpi-number {
    font-family: var(--font-secondary);
    font-size: 1.75rem;
    line-height: 1.12;
    color: var(--text);
    font-variant-numeric: tabular-nums;
  }
  .cf-kpi-sub {
    font-size: 0.78rem;
    color: var(--text-caption);
    font-variant-numeric: tabular-nums;
  }

  /* Band 2: Cloudflare Primary Interactive Chart Card */
  .cf-panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 1.25rem 1.35rem;
  }
  .cf-panel-head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.85rem 1.25rem;
    padding-bottom: 1rem;
    border-bottom: 1px solid var(--border);
  }
  .cf-panel-title {
    margin: 0;
    font-family: var(--font-secondary);
    font-size: 1.35rem;
    font-weight: 400;
    letter-spacing: -0.015em;
    color: var(--text);
  }
  .cf-panel-subtitle {
    margin: 0.2rem 0 0;
    font-size: 0.84rem;
    color: var(--text-muted);
  }
  .cf-seg-group {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 0.25rem;
    background: var(--surface-subtle);
    padding: 0.2rem;
    border-radius: 8px;
    border: 1px solid var(--border);
  }
  .cf-seg-btn {
    min-height: 44px;
    min-width: 44px;
    padding: 0.35rem 0.75rem;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--text-muted);
    font-family: var(--font-sans);
    font-size: 0.8rem;
    font-weight: 500;
    cursor: pointer;
  }
  .cf-seg-btn[aria-pressed="true"], .cf-seg-btn.is-active {
    background: var(--surface);
    color: var(--text);
    font-weight: 600;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
  }
  .cf-legend-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.85rem 0 0.5rem;
  }
  .cf-legend-items {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
  }
  .cf-legend-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    min-height: 44px;
    padding: 0.3rem 0.7rem;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.8rem;
    font-weight: 500;
    cursor: pointer;
  }
  .cf-legend-chip[aria-pressed="false"] {
    opacity: 0.48;
    background: var(--surface-subtle);
  }
  .cf-swatch {
    width: 10px;
    height: 10px;
    border-radius: 2px;
    flex-shrink: 0;
  }
  .cf-chart-stage {
    position: relative;
    width: 100%;
    margin-top: 0.35rem;
  }
  .cf-svg {
    display: block;
    width: 100%;
    height: auto;
    min-height: 240px;
    overflow: visible;
    user-select: none;
  }
  .cf-tooltip {
    position: absolute;
    top: 0.5rem;
    left: 0.75rem;
    z-index: 30;
    min-width: 240px;
    max-width: min(330px, 92vw);
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.75rem 0.9rem;
    box-shadow: 0 10px 28px rgba(15, 17, 24, 0.12);
    pointer-events: none;
    font-size: 0.8rem;
  }
  .cf-tooltip[hidden] { display: none; }
  .cf-tooltip-kicker {
    font-family: var(--font-main);
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    color: var(--accent);
  }
  .cf-tooltip-title {
    font-family: var(--font-secondary);
    font-size: 0.96rem;
    color: var(--text);
    margin: 0.15rem 0 0.45rem;
    line-height: 1.25;
  }
  .cf-tooltip-row {
    display: flex;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.14rem 0;
    color: var(--text-muted);
    font-variant-numeric: tabular-nums;
  }
  .cf-tooltip-row strong { color: var(--text); }

  /* Band 3: Cloudflare 2-Column Proportional Horizontal Bar Breakdown */
  .cf-two-col {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 1.25rem;
  }
  @media (max-width: 920px) {
    .cf-two-col { grid-template-columns: minmax(0, 1fr); }
  }
  .cf-bar-list {
    list-style: none;
    margin: 0.85rem 0 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }
  .cf-bar-row {
    position: relative;
    border: 1px solid var(--border);
    border-radius: 7px;
    overflow: hidden;
    background: var(--surface);
  }
  .cf-bar-fill {
    position: absolute;
    inset: 0 auto 0 0;
    background: var(--accent-soft);
    pointer-events: none;
    z-index: 0;
  }
  .cf-bar-content {
    position: relative;
    z-index: 1;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem 0.85rem;
    padding: 0.6rem 0.85rem;
    min-height: 46px;
  }
  .cf-bar-name {
    font-weight: 500;
    font-size: 0.88rem;
    color: var(--text);
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    min-height: 44px;
    gap: 0.45rem;
  }
  .cf-bar-name:hover { color: var(--accent); }
  .cf-bar-metrics {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.65rem;
    font-size: 0.8rem;
    color: var(--text-muted);
    font-variant-numeric: tabular-nums;
  }

  /* Band 4: Inline Telemetry Logger & Storefront Unlock Grid */
  .cf-form-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 165px), 1fr));
    gap: 0.75rem;
    margin-top: 0.85rem;
    align-items: end;
  }
  .cf-field {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }
  .cf-field label {
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--text-muted);
  }
  .cf-input, .cf-select {
    width: 100%;
    min-height: 44px;
    padding: 0.45rem 0.7rem;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface-subtle);
    color: var(--text);
    font-family: var(--font-sans);
    font-size: 0.86rem;
  }
  .cf-meter-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
    gap: 1rem;
    margin-top: 1rem;
  }
  .meter-track {
    width: 100%;
    height: 8px;
    background: var(--surface-subtle);
    border-radius: 999px;
    overflow: hidden;
    margin: 0.55rem 0;
    border: 1px solid var(--border);
  }
  .meter-fill {
    height: 100%;
    background: var(--accent);
    border-radius: 999px;
  }
  .grid-cards {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 265px), 1fr));
    gap: 1rem;
    margin-top: 1rem;
  }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 1.1rem 1.2rem;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 0.85rem;
  }
  .card h3 {
    margin: 0.4rem 0 0.35rem;
    font-family: var(--font-secondary);
    font-size: 1.14rem;
    font-weight: 400;
    line-height: 1.3;
  }
  .meta-row, .cta-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.45rem;
  }

  /* Band 5: Curriculum Ledger & Clean Syndication Drawers */
  .cf-ledger-controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    margin: 0.85rem 0 1rem;
  }
  .cf-dispatch-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 0.95rem 1.15rem;
    margin-bottom: 0.75rem;
  }
  .cf-dispatch-top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem 1rem;
  }
  .cf-dispatch-title {
    margin: 0.35rem 0;
    font-family: var(--font-secondary);
    font-size: 1.18rem;
    font-weight: 400;
    line-height: 1.3;
  }
  .cf-dispatch-title a {
    color: var(--text);
    text-decoration: none;
    display: inline-block;
    min-height: 44px;
    padding: 0.2rem 0;
  }
  .cf-dispatch-title a:hover { color: var(--accent); }
  .cf-drawer {
    margin-top: 0.55rem;
    border-top: 1px solid var(--border);
    padding-top: 0.45rem;
  }
  .cf-drawer summary {
    cursor: pointer;
    min-height: 44px;
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.82rem;
    font-weight: 600;
    color: var(--text-muted);
  }
  .cf-drawer summary:hover { color: var(--text); }
  .copy-pack-btn[data-copied="true"] {
    background: var(--badge-ok-bg);
    color: var(--badge-ok-fg);
    border-color: var(--accent);
  }
  .cf-toast-status {
    font-size: 0.82rem;
    font-weight: 500;
    color: var(--badge-ok-fg);
    min-height: 1.25rem;
  }
"""


DASHBOARD_INTERACTIVE_JS = r"""
(function () {
  var root = document.documentElement;
  var savedTheme = null;
  try { savedTheme = localStorage.getItem('faultless_theme') || localStorage.getItem('autopilot_theme'); } catch (e) {}
  if (savedTheme === 'dark' || savedTheme === 'light') {
    root.setAttribute('data-theme', savedTheme);
  }
  var themeBtn = document.getElementById('theme-toggle');
  function syncThemeLabel() {
    if (!themeBtn) return;
    var isDark = root.getAttribute('data-theme') === 'dark';
    themeBtn.setAttribute('aria-pressed', isDark ? 'true' : 'false');
    themeBtn.textContent = isDark ? 'Light' : 'Dark';
  }
  syncThemeLabel();
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try {
        localStorage.setItem('faultless_theme', next);
        localStorage.setItem('autopilot_theme', next);
      } catch (e) {}
      syncThemeLabel();
      renderChart();
    });
  }

  var announcer = document.getElementById('copy-announcer');
  function announce(msg) {
    if (announcer) announcer.textContent = msg;
  }

  // 1-Click Copy Bundles
  var copyEl = document.getElementById('copy-bundle-data');
  var copyMap = {};
  if (copyEl) {
    try { copyMap = JSON.parse(copyEl.textContent || '{}'); } catch (e) { copyMap = {}; }
  }
  document.addEventListener('click', function (ev) {
    var btn = ev.target.closest('.copy-pack-btn');
    if (!btn) return;
    var key = btn.getAttribute('data-copy-key') || '';
    var directText = btn.getAttribute('data-copy-text') || '';
    var payload = directText || copyMap[key] || '';
    var orig = btn.getAttribute('data-label') || btn.textContent;
    function done() {
      btn.textContent = 'Copied ✓';
      btn.setAttribute('data-copied', 'true');
      announce(orig + ' copied to clipboard.');
      setTimeout(function () {
        btn.textContent = orig;
        btn.removeAttribute('data-copied');
      }, 1800);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(payload).then(done).catch(done);
    } else {
      done();
    }
  });

  // Load Insights State
  var insightsEl = document.getElementById('insights-data');
  var STATE = {};
  if (insightsEl) {
    try { STATE = JSON.parse(insightsEl.textContent || '{}'); } catch (e) { STATE = {}; }
  }

  var isLocalApi = (
    (location.hostname === '127.0.0.1' || location.hostname === 'localhost' || location.hostname === '[::1]') &&
    location.protocol.indexOf('http') === 0
  );

  var chartState = {
    mode: 'curriculum',     // 'curriculum' | 'daily'
    window: 'all',          // 'all' | '7' | '14' | 'pillar_a' | 'pillar_b' | 'pillar_c'
    series: {
      views: true,
      devto: true,
      whop: true,
      engagement: true,
      latency: false
    },
    activeIndex: -1
  };

  function getActivePoints() {
    var ts = (STATE && STATE.timeseries) || {};
    var raw = chartState.mode === 'daily' ? (ts.daily || []) : (ts.curriculum || []);
    var filtered = raw.slice();
    if (chartState.window === '7') {
      filtered = filtered.slice(-7);
    } else if (chartState.window === '14') {
      filtered = filtered.slice(-14);
    } else if (chartState.window.indexOf('pillar_') === 0 && chartState.mode === 'curriculum') {
      filtered = filtered.filter(function (p) { return p.pillar === chartState.window; });
    }
    return filtered;
  }

  function svgEl(tag, attrs) {
    var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (var k in attrs) {
      if (Object.prototype.hasOwnProperty.call(attrs, k)) {
        el.setAttribute(k, String(attrs[k]));
      }
    }
    return el;
  }

  function renderChart() {
    var svg = document.getElementById('cf-main-svg');
    var tooltip = document.getElementById('cf-chart-tooltip');
    if (!svg) return;
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    var pts = getActivePoints();
    var W = 1060, H = 290;
    var padL = 46, padR = 24, padT = 18, padB = 36;
    var plotW = W - padL - padR;
    var plotH = H - padT - padB;
    var isDark = root.getAttribute('data-theme') === 'dark';

    var colPrimary = isDark ? '#748ffc' : '#364fc7';
    var colDevto = isDark ? '#91a7ff' : '#4c6ef5';
    var colWhop = isDark ? '#2dd4bf' : '#0d9488';
    var colEng = isDark ? '#fbbf24' : '#d97706';
    var colLat = isDark ? '#c084fc' : '#7c3aed';
    var colGrid = isDark ? '#2a2e3d' : '#e3e3ec';
    var colText = isDark ? '#9396a8' : '#62627a';

    if (!pts.length) {
      var emptyTxt = svgEl('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle', fill: colText, 'font-size': '14' });
      emptyTxt.textContent = 'No telemetry points match the selected filter.';
      svg.appendChild(emptyTxt);
      if (tooltip) tooltip.hidden = true;
      return;
    }

    var maxY = 4;
    pts.forEach(function (p) {
      if (chartState.series.views) maxY = Math.max(maxY, Number(p.views || 0));
      if (chartState.series.devto) maxY = Math.max(maxY, Number(p.devto_views || 0));
      if (chartState.series.whop) maxY = Math.max(maxY, Number(p.whop_views || 0));
      if (chartState.series.engagement) maxY = Math.max(maxY, Number(p.engagement || p.clicks || 0));
      if (chartState.series.latency) maxY = Math.max(maxY, Number(p.verify_ms || 0));
    });
    maxY = Math.ceil(maxY * 1.15);

    var defs = svgEl('defs', {});
    var grad = svgEl('linearGradient', { id: 'cfAreaGrad', x1: '0', y1: '0', x2: '0', y2: '1' });
    grad.appendChild(svgEl('stop', { offset: '0%', 'stop-color': colPrimary, 'stop-opacity': isDark ? '0.26' : '0.16' }));
    grad.appendChild(svgEl('stop', { offset: '100%', 'stop-color': colPrimary, 'stop-opacity': '0.0' }));
    defs.appendChild(grad);
    svg.appendChild(defs);

    function xAt(i) {
      if (pts.length === 1) return padL + plotW / 2;
      return padL + (i / (pts.length - 1)) * plotW;
    }
    function yAt(val) {
      return padT + plotH - (Math.max(0, Number(val || 0)) / maxY) * plotH;
    }

    // 4 Cloudflare horizontal dashed gridlines + Y labels
    for (var g = 0; g <= 3; g++) {
      var frac = g / 3;
      var gy = padT + plotH - frac * plotH;
      var gVal = Math.round(maxY * frac);
      svg.appendChild(svgEl('line', {
        x1: padL, y1: gy.toFixed(1), x2: W - padR, y2: gy.toFixed(1),
        stroke: colGrid, 'stroke-width': '1', 'stroke-dasharray': g === 0 ? 'none' : '3 3'
      }));
      var yLbl = svgEl('text', {
        x: padL - 8, y: (gy + 4).toFixed(1),
        'text-anchor': 'end', fill: colText, 'font-size': '11', 'font-family': 'Inter, sans-serif'
      });
      yLbl.textContent = String(gVal);
      svg.appendChild(yLbl);
    }

    // Engagement vertical subtle bars (Cloudflare secondary histogram style)
    if (chartState.series.engagement) {
      var barW = Math.max(4, Math.min(18, (plotW / Math.max(pts.length, 2)) * 0.42));
      pts.forEach(function (p, idx) {
        var ev = Number(p.engagement || p.clicks || 0);
        if (ev <= 0) return;
        var bx = xAt(idx) - barW / 2;
        var by = yAt(ev);
        var bh = Math.max(2, padT + plotH - by);
        svg.appendChild(svgEl('rect', {
          x: bx.toFixed(1), y: by.toFixed(1), width: barW.toFixed(1), height: bh.toFixed(1),
          rx: '2', fill: colEng, opacity: isDark ? '0.38' : '0.28'
        }));
      });
    }

    function drawSeriesLine(getter, color, width, withArea, dashed) {
      var coords = pts.map(function (p, i) { return [xAt(i), yAt(getter(p))]; });
      var dPath = coords.map(function (c, i) {
        return (i === 0 ? 'M ' : 'L ') + c[0].toFixed(1) + ' ' + c[1].toFixed(1);
      }).join(' ');
      if (withArea && coords.length > 1) {
        var areaD = dPath +
          ' L ' + coords[coords.length - 1][0].toFixed(1) + ' ' + (padT + plotH).toFixed(1) +
          ' L ' + coords[0][0].toFixed(1) + ' ' + (padT + plotH).toFixed(1) + ' Z';
        svg.appendChild(svgEl('path', { d: areaD, fill: 'url(#cfAreaGrad)' }));
      }
      var pathAttrs = {
        d: dPath, fill: 'none', stroke: color, 'stroke-width': String(width),
        'stroke-linecap': 'round', 'stroke-linejoin': 'round'
      };
      if (dashed) pathAttrs['stroke-dasharray'] = dashed;
      svg.appendChild(svgEl('path', pathAttrs));
      coords.forEach(function (c) {
        svg.appendChild(svgEl('circle', {
          cx: c[0].toFixed(1), cy: c[1].toFixed(1), r: '2.6',
          fill: isDark ? '#151720' : '#ffffff', stroke: color, 'stroke-width': '1.6'
        }));
      });
    }

    if (chartState.series.whop) {
      drawSeriesLine(function (p) { return p.whop_views || 0; }, colWhop, 1.75, false, '');
    }
    if (chartState.series.devto && !chartState.series.views) {
      drawSeriesLine(function (p) { return p.devto_views || 0; }, colDevto, 1.9, true, '');
    } else if (chartState.series.devto) {
      drawSeriesLine(function (p) { return p.devto_views || 0; }, colDevto, 1.4, false, '4 3');
    }
    if (chartState.series.latency && chartState.mode === 'curriculum') {
      drawSeriesLine(function (p) { return p.verify_ms || 0; }, colLat, 1.6, false, '2 2');
    }
    if (chartState.series.views) {
      drawSeriesLine(function (p) { return p.views || 0; }, colPrimary, 2.25, true, '');
    }

    // X-axis sparse ticks
    var stride = Math.max(1, Math.ceil(pts.length / 9));
    pts.forEach(function (p, idx) {
      if (idx !== 0 && idx !== pts.length - 1 && idx % stride !== 0) return;
      var tx = xAt(idx);
      var tEl = svgEl('text', {
        x: tx.toFixed(1), y: H - 10,
        'text-anchor': idx === 0 ? 'start' : (idx === pts.length - 1 ? 'end' : 'middle'),
        fill: colText, 'font-size': '11', 'font-family': 'Inter, sans-serif'
      });
      tEl.textContent = p.day_label || p.label || '';
      svg.appendChild(tEl);
    });

    // Crosshair group + invisible pointer overlay
    var crossG = svgEl('g', { id: 'cf-crosshair-g', visibility: 'hidden' });
    var crossLine = svgEl('line', {
      x1: padL, y1: padT, x2: padL, y2: padT + plotH,
      stroke: colPrimary, 'stroke-width': '1', 'stroke-dasharray': '3 2'
    });
    var crossDot = svgEl('circle', {
      cx: padL, cy: padT, r: '4.5',
      fill: colPrimary, stroke: isDark ? '#151720' : '#ffffff', 'stroke-width': '2'
    });
    crossG.appendChild(crossLine);
    crossG.appendChild(crossDot);
    svg.appendChild(crossG);

    function showPoint(idx) {
      if (idx < 0 || idx >= pts.length) return;
      chartState.activeIndex = idx;
      var p = pts[idx];
      var cx = xAt(idx);
      var cy = yAt(chartState.series.views ? (p.views || 0) : (p.devto_views || 0));
      crossLine.setAttribute('x1', cx.toFixed(1));
      crossLine.setAttribute('x2', cx.toFixed(1));
      crossDot.setAttribute('cx', cx.toFixed(1));
      crossDot.setAttribute('cy', cy.toFixed(1));
      crossG.setAttribute('visibility', 'visible');

      if (tooltip) {
        tooltip.hidden = false;
        var kicker = p.day_badge ? (p.day_badge + ' · ' + (p.created_date || '')) : ('Date · ' + (p.date || p.label));
        var title = p.title || (p.articles_live + ' Verified Articles Live');
        var rowsHtml =
          '<div class="cf-tooltip-row"><span>Total Views</span><strong>' + Number(p.views || 0) + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>DEV.to Views / Reacts</span><strong>' + Number(p.devto_views || 0) + (p.devto_reactions !== undefined ? (' · ' + (Number(p.devto_reactions || 0) + Number(p.devto_comments || 0)) + ' eng') : '') + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>Whop Forum Views</span><strong>' + Number(p.whop_views || 0) + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>Medium Views / Status</span><strong>' + Number(p.medium_views || 0) + (p.medium_publication ? (' · ' + p.medium_publication) : '') + '</strong></div>' +
          '<div class="cf-tooltip-row"><span>Engagements &amp; Clicks</span><strong>' + Number(p.engagement || p.clicks || 0) + '</strong></div>';
        if (p.verify_ms !== undefined) {
          rowsHtml += '<div class="cf-tooltip-row"><span>Sandbox Runtime</span><strong>' + p.verify_ms + ' ms</strong></div>';
        }
        tooltip.innerHTML =
          '<div class="cf-tooltip-kicker">' + kicker.replace(/</g, '&lt;') + '</div>' +
          '<div class="cf-tooltip-title">' + title.replace(/</g, '&lt;') + '</div>' +
          rowsHtml;
        var pctX = cx / W;
        if (pctX > 0.62) {
          tooltip.style.left = 'auto';
          tooltip.style.right = '0.85rem';
        } else {
          tooltip.style.right = 'auto';
          tooltip.style.left = '3.25rem';
        }
      }
    }

    var hitRect = svgEl('rect', {
      x: padL, y: padT, width: plotW, height: plotH,
      fill: 'transparent', style: 'cursor: crosshair;'
    });
    hitRect.addEventListener('pointermove', function (ev) {
      var box = svg.getBoundingClientRect();
      if (!box.width) return;
      var relX = ((ev.clientX - box.left) / box.width) * W;
      var clamped = Math.max(padL, Math.min(padL + plotW, relX));
      var idx = pts.length === 1 ? 0 : Math.round(((clamped - padL) / plotW) * (pts.length - 1));
      showPoint(idx);
    });
    hitRect.addEventListener('pointerleave', function () {
      chartState.activeIndex = -1;
      crossG.setAttribute('visibility', 'hidden');
      if (tooltip) tooltip.hidden = true;
    });
    svg.appendChild(hitRect);
    if (chartState.activeIndex >= 0 && chartState.activeIndex < pts.length) {
      showPoint(chartState.activeIndex);
    } else if (tooltip) {
      tooltip.hidden = true;
    }
  }

  // Keyboard accessible chart scrubbing
  var stageEl = document.getElementById('cf-chart-region');
  if (stageEl) {
    stageEl.addEventListener('keydown', function (ev) {
      var pts = getActivePoints();
      if (!pts.length) return;
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') {
        ev.preventDefault();
        var next = chartState.activeIndex;
        if (next < 0) next = pts.length - 1;
        else next = ev.key === 'ArrowRight' ? Math.min(pts.length - 1, next + 1) : Math.max(0, next - 1);
        chartState.activeIndex = next;
        renderChart();
        var p = pts[next];
        announce((p.day_badge || p.date || '') + ': ' + (p.views || 0) + ' views, ' + (p.clicks || 0) + ' clicks.');
      } else if (ev.key === 'Escape') {
        chartState.activeIndex = -1;
        renderChart();
      }
    });
    stageEl.addEventListener('blur', function () {
      chartState.activeIndex = -1;
      renderChart();
    });
  }

  // Mode, Window & Legend Toggle Listeners
  document.querySelectorAll('[data-chart-mode]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      chartState.mode = btn.getAttribute('data-chart-mode') || 'curriculum';
      chartState.activeIndex = -1;
      document.querySelectorAll('[data-chart-mode]').forEach(function (b) {
        var on = b === btn;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      renderChart();
    });
  });

  document.querySelectorAll('[data-chart-window]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      chartState.window = btn.getAttribute('data-chart-window') || 'all';
      chartState.activeIndex = -1;
      document.querySelectorAll('[data-chart-window]').forEach(function (b) {
        var on = b === btn;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      renderChart();
    });
  });

  document.querySelectorAll('[data-series-toggle]').forEach(function (chip) {
    chip.addEventListener('click', function () {
      var key = chip.getAttribute('data-series-toggle') || '';
      if (!key) return;
      chartState.series[key] = !chartState.series[key];
      chip.setAttribute('aria-pressed', chartState.series[key] ? 'true' : 'false');
      renderChart();
    });
  });

  // Page-Wise SPA/SSR Router (zero-reload on localhost, real multi-file HTML on static mirror)
  var routerMode = document.body.getAttribute('data-router-mode') || 'multipage';
  var brandTitlePrefix = document.body.getAttribute('data-brand-title') || 'Faultless AI';
  var pageHrefMap = {
    overview: '/',
    platforms: '/platforms',
    actions: '/actions',
    revenue: '/revenue',
    curriculum: '/curriculum'
  };
  var pageLabelMap = {
    overview: 'Overview',
    platforms: 'Platforms',
    actions: 'Action Desk',
    revenue: 'Revenue & SKUs',
    curriculum: 'Curriculum'
  };

  function pageFromPathname(pathname, searchStr) {
    var qMatch = /[?&]page=([a-z]+)/i.exec(searchStr || '');
    if (qMatch && pageLabelMap[qMatch[1].toLowerCase()]) return qMatch[1].toLowerCase();
    var clean = (pathname || '/').replace(/\/+$/, '') || '/';
    if (clean === '/platforms' || clean === '/dashboard/platforms') return 'platforms';
    if (clean === '/actions' || clean === '/dashboard/actions') return 'actions';
    if (clean === '/revenue' || clean === '/dashboard/revenue') return 'revenue';
    if (clean === '/curriculum' || clean === '/dashboard/curriculum') return 'curriculum';
    return 'overview';
  }

  function activatePage(pageKey, opts) {
    var options = opts || {};
    var target = pageLabelMap[pageKey] ? pageKey : 'overview';
    document.querySelectorAll('.cf-page-view').forEach(function (sec) {
      var match = sec.getAttribute('data-page-view') === target;
      sec.hidden = !match;
    });
    document.querySelectorAll('.ed-desk-tab[data-nav-page]').forEach(function (tab) {
      var isCur = tab.getAttribute('data-nav-page') === target;
      tab.classList.toggle('is-active', isCur);
      if (isCur) tab.setAttribute('aria-current', 'page');
      else tab.removeAttribute('aria-current');
    });
    document.body.setAttribute('data-active-page', target);
    document.title = brandTitlePrefix + ' — ' + pageLabelMap[target] + ' · Analytics & Ops';
    if (options.push && window.history && window.history.pushState) {
      window.history.pushState({ page: target }, '', pageHrefMap[target] || '/');
    }
    if (options.scroll !== false) {
      window.scrollTo(0, 0);
    }
    if (options.announce !== false) {
      announce('Viewing ' + pageLabelMap[target] + ' page.');
    }
    if (target === 'overview') {
      renderChart();
    }
  }

  if (routerMode === 'spa-ssr') {
    document.addEventListener('click', function (ev) {
      if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
      var link = ev.target.closest('[data-nav-page]');
      if (!link) return;
      var targetPage = link.getAttribute('data-nav-page') || '';
      if (!pageLabelMap[targetPage]) return;
      ev.preventDefault();
      activatePage(targetPage, { push: true, scroll: true, announce: true });
    });
    window.addEventListener('popstate', function () {
      var resolved = pageFromPathname(window.location.pathname, window.location.search);
      activatePage(resolved, { push: false, scroll: true, announce: true });
    });
  } else {
    var initQ = /[?&]page=([a-z]+)/i.exec(window.location.search || '');
    if (initQ && initQ[1]) {
      var qKey = initQ[1].toLowerCase();
      var staticFiles = {
        overview: './dashboard.html',
        platforms: './dashboard-platforms.html',
        actions: './dashboard-actions.html',
        revenue: './dashboard-revenue.html',
        curriculum: './dashboard-curriculum.html'
      };
      var curPage = document.body.getAttribute('data-active-page') || 'overview';
      if (staticFiles[qKey] && qKey !== curPage) {
        window.location.replace(staticFiles[qKey]);
      }
    }
  }

  // Live Curriculum Search, Filter & 8-Per-Page Focused Pagination
  var searchInput = document.getElementById('cf-ledger-search');
  var pagerInfo = document.getElementById('cf-pager-info');
  var pagerBtns = document.getElementById('cf-pager-btns');
  var ledgerFilter = 'all';
  var ledgerPage = 1;
  var ledgerPageSize = 8;
  var ledgerShowAll = false;

  function applyLedgerFilter() {
    var q = (searchInput ? searchInput.value : '').trim().toLowerCase();
    var allCards = Array.prototype.slice.call(document.querySelectorAll('[data-ledger-card]'));
    var matched = [];
    allCards.forEach(function (card) {
      var hay = (card.getAttribute('data-search') || '').toLowerCase();
      var missMed = card.getAttribute('data-missing-medium') === '1';
      var missSub = card.getAttribute('data-missing-substack') === '1';
      var missPat = card.getAttribute('data-missing-patreon') === '1';
      var cardPillar = card.getAttribute('data-pillar') || '';
      var matchQ = !q || hay.indexOf(q) !== -1;
      var matchF = true;
      if (ledgerFilter === 'missing_medium') matchF = missMed;
      else if (ledgerFilter === 'missing_substack') matchF = missSub;
      else if (ledgerFilter === 'missing_patreon') matchF = missPat;
      else if (ledgerFilter.indexOf('pillar_') === 0) matchF = cardPillar === ledgerFilter;
      var ok = matchQ && matchF;
      card.hidden = !ok;
      if (ok) matched.push(card);
      else card.removeAttribute('data-page-hidden');
    });

    var totalMatched = matched.length;
    var totalPages = ledgerShowAll ? 1 : Math.max(1, Math.ceil(totalMatched / ledgerPageSize));
    if (ledgerPage > totalPages) ledgerPage = totalPages;
    if (ledgerPage < 1) ledgerPage = 1;

    var startIdx = ledgerShowAll ? 0 : (ledgerPage - 1) * ledgerPageSize;
    var endIdx = ledgerShowAll ? totalMatched : Math.min(totalMatched, startIdx + ledgerPageSize);

    matched.forEach(function (card, idx) {
      if (idx >= startIdx && idx < endIdx) {
        card.removeAttribute('data-page-hidden');
      } else {
        card.setAttribute('data-page-hidden', '1');
      }
    });

    var countBadge = document.getElementById('cf-ledger-count');
    if (countBadge) {
      countBadge.textContent = totalMatched === 0
        ? '0 dispatches'
        : ('Showing ' + (startIdx + 1) + '–' + endIdx + ' of ' + totalMatched);
    }
    if (pagerInfo) {
      pagerInfo.textContent = totalMatched === 0
        ? 'No matching curriculum dispatches.'
        : ('Showing ' + (startIdx + 1) + '–' + endIdx + ' of ' + totalMatched + ' ordered dispatches');
    }
    if (pagerBtns) {
      pagerBtns.innerHTML = '';
      if (totalMatched > ledgerPageSize) {
        if (!ledgerShowAll) {
          var prevBtn = document.createElement('button');
          prevBtn.type = 'button';
          prevBtn.className = 'cf-page-btn';
          prevBtn.textContent = '← Prev';
          prevBtn.disabled = ledgerPage <= 1;
          prevBtn.addEventListener('click', function () {
            if (ledgerPage > 1) { ledgerPage--; applyLedgerFilter(); }
          });
          pagerBtns.appendChild(prevBtn);

          for (var pIdx = 1; pIdx <= totalPages; pIdx++) {
            (function (pageNum) {
              var numBtn = document.createElement('button');
              numBtn.type = 'button';
              numBtn.className = 'cf-page-btn' + (pageNum === ledgerPage ? ' is-active' : '');
              if (pageNum === ledgerPage) numBtn.setAttribute('aria-current', 'page');
              numBtn.setAttribute('aria-label', 'Curriculum page ' + pageNum);
              numBtn.textContent = String(pageNum);
              numBtn.addEventListener('click', function () {
                ledgerPage = pageNum;
                applyLedgerFilter();
              });
              pagerBtns.appendChild(numBtn);
            })(pIdx);
          }

          var nextBtn = document.createElement('button');
          nextBtn.type = 'button';
          nextBtn.className = 'cf-page-btn';
          nextBtn.textContent = 'Next →';
          nextBtn.disabled = ledgerPage >= totalPages;
          nextBtn.addEventListener('click', function () {
            if (ledgerPage < totalPages) { ledgerPage++; applyLedgerFilter(); }
          });
          pagerBtns.appendChild(nextBtn);
        }

        var toggleAllBtn = document.createElement('button');
        toggleAllBtn.type = 'button';
        toggleAllBtn.className = 'cf-page-btn';
        toggleAllBtn.textContent = ledgerShowAll ? 'Paginate (8 / page)' : ('Show All (' + totalMatched + ')');
        toggleAllBtn.addEventListener('click', function () {
          ledgerShowAll = !ledgerShowAll;
          ledgerPage = 1;
          applyLedgerFilter();
        });
        pagerBtns.appendChild(toggleAllBtn);
      }
    }
  }
  if (searchInput) {
    searchInput.addEventListener('input', function () {
      ledgerPage = 1;
      applyLedgerFilter();
    });
  }
  document.querySelectorAll('[data-ledger-filter]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      ledgerFilter = btn.getAttribute('data-ledger-filter') || 'all';
      ledgerPage = 1;
      document.querySelectorAll('[data-ledger-filter]').forEach(function (b) {
        var on = b === btn;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      applyLedgerFilter();
    });
  });
  applyLedgerFilter();

  function makeBadgeLink(href, label) {
    var a = document.createElement('a');
    a.className = 'badge badge-verified';
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener';
    a.textContent = label;
    return a;
  }

  function makeBadgeSpan(label, verified) {
    var s = document.createElement('span');
    s.className = verified ? 'badge badge-verified' : 'badge';
    s.textContent = label;
    return s;
  }

  function buildHydratedLedgerCard(item, idx) {
    var card = document.createElement('article');
    card.className = 'cf-dispatch-card';
    card.setAttribute('data-ledger-card', '1');
    if (idx >= ledgerPageSize) card.setAttribute('data-page-hidden', '1');
    card.setAttribute('data-pillar', String(item.pillar || ''));
    card.setAttribute('data-missing-medium', item.medium_url ? '0' : '1');
    card.setAttribute('data-missing-substack', item.substack_url ? '0' : '1');
    card.setAttribute('data-missing-patreon', item.patreon_post_id ? '0' : '1');
    card.setAttribute(
      'data-search',
      [item.day_badge || '', item.title || '', item.pillar_label || '', item.pillar || '', item.medium_publication || ''].join(' ')
    );

    var top = document.createElement('div');
    top.className = 'cf-dispatch-top';
    var metaRow = document.createElement('div');
    metaRow.className = 'meta-row';
    var dayBadge = makeBadgeSpan((item.day_badge || '') + ' · ' + Number(item.verify_ms || 0) + ' ms', true);
    dayBadge.className += ' tabular';
    metaRow.appendChild(dayBadge);

    if (item.devto_article_id && item.devto_url) {
      metaRow.appendChild(makeBadgeLink(item.devto_url, 'DEV.to LIVE · ' + Number(item.devto_views || 0) + 'v / ' + (Number(item.devto_reactions || 0) + Number(item.devto_comments || 0)) + 'e ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('DEV.to Queued', false));
    }

    if (item.whop_post_id) {
      metaRow.appendChild(makeBadgeSpan('Whop: LIVE FORUM SYNCED · ' + Number(item.whop_views || 0) + 'v', true));
    } else {
      metaRow.appendChild(makeBadgeSpan('Whop: 1-HR PACK READY · ' + Number(item.whop_views || 0) + 'v', false));
    }

    if (item.substack_url) {
      metaRow.appendChild(makeBadgeLink(item.substack_url, 'Substack LIVE ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('Substack RSS Ready', false));
    }

    if (item.medium_url) {
      metaRow.appendChild(makeBadgeLink(item.medium_url, 'Medium · ' + (item.medium_publication || 'Live') + ' ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('Medium Ready', false));
    }

    if (item.patreon_post_id && item.patreon_url) {
      metaRow.appendChild(makeBadgeLink(item.patreon_url, 'Patreon LIVE ↗'));
    } else {
      metaRow.appendChild(makeBadgeSpan('Patreon MD Ready', false));
    }
    top.appendChild(metaRow);

    var postHref = './posts/' + encodeURIComponent(String(item.slug || '')) + '/index.html';
    var metrics = document.createElement('div');
    metrics.className = 'cf-bar-metrics';
    var viewsSpan = document.createElement('span');
    var viewsStrong = document.createElement('strong');
    viewsStrong.textContent = String(Number(item.views || 0));
    viewsSpan.appendChild(viewsStrong);
    viewsSpan.appendChild(document.createTextNode(' total views'));
    metrics.appendChild(viewsSpan);
    var dotSpan = document.createElement('span');
    dotSpan.textContent = '·';
    metrics.appendChild(dotSpan);
    var wordsSpan = document.createElement('span');
    wordsSpan.textContent = String(Number(item.word_count || 0)) + ' words';
    metrics.appendChild(wordsSpan);
    var prevLink = document.createElement('a');
    prevLink.className = 'quiet-link';
    prevLink.href = postHref;
    prevLink.textContent = 'Preview →';
    metrics.appendChild(prevLink);
    top.appendChild(metrics);
    card.appendChild(top);

    var h3 = document.createElement('h3');
    h3.className = 'cf-dispatch-title';
    var titleLink = document.createElement('a');
    titleLink.href = postHref;
    titleLink.textContent = String(item.title || '');
    h3.appendChild(titleLink);
    card.appendChild(h3);

    var details = document.createElement('details');
    details.className = 'cf-drawer';
    var summary = document.createElement('summary');
    summary.textContent = 'Syndication & 1-Click Copy Packs (' + String(item.day_label || '') + ')';
    details.appendChild(summary);
    var ctaRow = document.createElement('div');
    ctaRow.className = 'cta-row';
    ctaRow.style.paddingTop = '0.5rem';
    ctaRow.setAttribute('role', 'group');
    ctaRow.setAttribute('aria-label', 'Syndication actions for ' + String(item.title || ''));

    var whopBtn = document.createElement('a');
    whopBtn.className = 'btn btn-primary';
    whopBtn.href = String(item.whop_site_url || item.canonical_url || '#');
    whopBtn.target = '_blank';
    whopBtn.rel = 'noopener';
    whopBtn.textContent = 'Open on faultlessai.whop.site ↗';
    ctaRow.appendChild(whopBtn);

    var studioBtn = document.createElement('a');
    studioBtn.className = 'btn';
    studioBtn.href = './studio.html';
    studioBtn.textContent = 'Open Rich Copy Studio →';
    ctaRow.appendChild(studioBtn);

    var copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'btn copy-pack-btn';
    copyBtn.setAttribute('data-copy-text', String(item.canonical_url || ''));
    copyBtn.setAttribute('data-label', 'Copy Canonical URL');
    copyBtn.textContent = 'Copy Canonical URL';
    ctaRow.appendChild(copyBtn);

    details.appendChild(ctaRow);
    card.appendChild(details);
    return card;
  }

  function hydrateFromCurriculumLedgerJson() {
    if (routerMode !== 'multipage') return;
    if (typeof fetch !== 'function' || !location.protocol || location.protocol.indexOf('http') !== 0) return;
    fetch('./curriculum_ledger.json')
      .then(function (r) {
        if (!r || !r.ok) throw new Error('ledger_unavailable');
        return r.json();
      })
      .then(function (payload) {
        if (!payload || !Array.isArray(payload.articles) || !payload.articles.length) return;
        var list = payload.articles;
        if (STATE && STATE.timeseries && list.length > (STATE.timeseries.curriculum || []).length) {
          STATE.timeseries.curriculum = list;
          renderChart();
        }
        var ledgerHost = document.getElementById('cf-ledger-list');
        if (ledgerHost) {
          while (ledgerHost.firstChild) ledgerHost.removeChild(ledgerHost.firstChild);
          list.forEach(function (item, idx) {
            ledgerHost.appendChild(buildHydratedLedgerCard(item, idx));
          });
          var totalBadge = document.getElementById('cf-ledger-total-badge');
          if (totalBadge) totalBadge.textContent = list.length + ' Verified Total';
          applyLedgerFilter();
        }
        var slugSelect = document.getElementById('m-slug');
        if (slugSelect && list.length > slugSelect.options.length) {
          while (slugSelect.firstChild) slugSelect.removeChild(slugSelect.firstChild);
          list.forEach(function (item) {
            var opt = document.createElement('option');
            opt.value = String(item.slug || '');
            opt.textContent = String(item.day_badge || '') + ' — ' + String(item.title || '').slice(0, 58);
            slugSelect.appendChild(opt);
          });
        }
      })
      .catch(function () {});
  }
  hydrateFromCurriculumLedgerJson();

  // Hot-update KPIs & Platform Bars when /api/actions/* returns fresh insights
  function applyFreshInsights(nextInsights) {
    if (!nextInsights || !nextInsights.kpis) return;
    STATE = nextInsights;
    var k = nextInsights.kpis;
    var mapIds = {
      'kpi-total-views': k.total_views,
      'kpi-total-clicks': k.total_clicks,
      'kpi-ctr-sub': k.ctr_pct + '% CTR · ' + k.total_reactions + ' reacts · ' + k.total_comments + ' comments',
      'kpi-net-usd': '$' + Number(k.net_usd || 0).toFixed(2),
      'kpi-curriculum': k.verified_articles + ' / ' + k.target_articles
    };
    if (nextInsights.daily_budget) {
      var db = nextInsights.daily_budget;
      var ac = db.active_cycle || {};
      var rw = db.runway || {};
      var vt = db.views_target || {};
      var tUsd = Number(db.target_usd || 2).toFixed(2);
      mapIds['kpi-net-sub'] = 'Today 3:30p: $' + Number(ac.net_usd || 0).toFixed(2) + '/$' + tUsd + ' · Runway: ' + Number(rw.days_funded || 0).toFixed(2) + 'd';
      mapIds['daily-active-net'] = '$' + Number(ac.net_usd || 0).toFixed(2) + ' / $' + tUsd;
      mapIds['daily-active-views'] = Number(vt.cycle_views_gained || 0).toLocaleString() + ' / ' + Number(vt.target_views || db.daily_views_target || 1000).toLocaleString();
      mapIds['daily-runway-days'] = Number(rw.days_funded || 0).toFixed(2) + ' Days Funded ($' + Number(rw.cumulative_net_usd || 0).toFixed(2) + ' net)';
      var acPct = Math.min(100, Math.max(0, Number(ac.progress_pct || 0)));
      var vtPct = Math.min(100, Math.max(0, Number(vt.progress_pct || 0)));
      var rwPct = Math.min(100, Math.max(0, Number(rw.progress_pct || 0)));
      var af = document.getElementById('daily-active-fill');
      if (af) {
        af.style.width = acPct.toFixed(1) + '%';
        if (af.parentElement) af.parentElement.setAttribute('aria-valuenow', String(Math.round(acPct)));
      }
      var vf = document.getElementById('daily-views-fill');
      if (vf) {
        vf.style.width = vtPct.toFixed(1) + '%';
        if (vf.parentElement) vf.parentElement.setAttribute('aria-valuenow', String(Math.round(vtPct)));
      }
      var rf = document.getElementById('daily-runway-fill');
      if (rf) {
        rf.style.width = rwPct.toFixed(1) + '%';
        if (rf.parentElement) rf.parentElement.setAttribute('aria-valuenow', String(Math.round(rwPct)));
      }
    }
    for (var id in mapIds) {
      var el = document.getElementById(id);
      if (el) el.textContent = String(mapIds[id]);
    }
    renderChart();
  }

  // Live 1-second ticking countdown to daily 3:30 PM Asia/Colombo cutoff
  function updateDailyCutoffCountdown() {
    var nodes = document.querySelectorAll('[data-cutoff-epoch-ms]');
    if (!nodes.length) return;
    var nowMs = Date.now();
    nodes.forEach(function (node) {
      var targetMs = Number(node.getAttribute('data-cutoff-epoch-ms') || 0);
      if (!targetMs) return;
      while (nowMs >= targetMs) {
        targetMs += 86400000;
        node.setAttribute('data-cutoff-epoch-ms', String(targetMs));
      }
      var diffSec = Math.max(0, Math.floor((targetMs - nowMs) / 1000));
      var hrs = Math.floor(diffSec / 3600);
      var mins = Math.floor((diffSec % 3600) / 60);
      var secs = diffSec % 60;
      var pad = function (n) { return n < 10 ? '0' + n : String(n); };
      var prefix = node.getAttribute('data-countdown-prefix') || 'Closes in ';
      var suffix = node.getAttribute('data-countdown-suffix') || ' (3:30 PM IST)';
      node.textContent = prefix + pad(hrs) + 'h ' + pad(mins) + 'm ' + pad(secs) + 's' + suffix;
    });
  }
  updateDailyCutoffCountdown();
  setInterval(updateDailyCutoffCountdown, 1000);

  // Live Sync All Platforms Button
  var syncBtn = document.getElementById('sync-all-btn');
  var syncStatus = document.getElementById('cf-action-status');
  if (syncBtn) {
    syncBtn.addEventListener('click', function () {
      if (!isLocalApi) {
        if (syncStatus) syncStatus.textContent = 'Static snapshot mode — run python3 autopilot.py serve --port 8787 locally for live API sync.';
        announce('Static snapshot mode.');
        return;
      }
      var origTxt = syncBtn.textContent;
      syncBtn.disabled = true;
      syncBtn.textContent = 'Syncing APIs…';
      if (syncStatus) syncStatus.textContent = 'Querying DEV.to v1, Whop v1, and Patreon v2…';
      fetch('/api/actions/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Autopilot-Client': 'dashboard' },
        body: '{}'
      })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          syncBtn.disabled = false;
          if (res && res.ok) {
            syncBtn.textContent = 'Synced ✓';
            applyFreshInsights(res.insights);
            if (syncStatus) syncStatus.textContent = 'Live sync complete (' + (res.insights.kpis.total_views) + ' total views across platforms).';
            announce('All platforms synced successfully.');
            setTimeout(function () { syncBtn.textContent = origTxt; }, 2200);
          } else {
            syncBtn.textContent = origTxt;
            if (syncStatus) syncStatus.textContent = 'Sync error: ' + ((res && res.error) || 'unknown');
          }
        })
        .catch(function (err) {
          syncBtn.disabled = false;
          syncBtn.textContent = origTxt;
          if (syncStatus) syncStatus.textContent = 'Network error reaching localhost server: ' + err;
        });
    });
  }

  // Inline Quick Metric Logger Form
  var metricForm = document.getElementById('cf-metric-form');
  if (metricForm) {
    metricForm.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var fd = new FormData(metricForm);
      var payload = {
        slug: String(fd.get('slug') || ''),
        channel: String(fd.get('channel') || 'medium'),
        views: fd.get('views') !== '' ? Number(fd.get('views')) : null,
        clicks: fd.get('clicks') !== '' ? Number(fd.get('clicks')) : null,
        medium_publication: String(fd.get('medium_publication') || ''),
        medium_url: String(fd.get('medium_url') || '')
      };
      if (!isLocalApi) {
        var cmd = 'python3 autopilot.py log-metrics --slug ' + payload.slug + ' --channel ' + payload.channel +
          (payload.views !== null ? (' --views ' + payload.views) : '') +
          (payload.clicks !== null ? (' --clicks ' + payload.clicks) : '');
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(cmd);
        if (syncStatus) syncStatus.textContent = 'Static mode: CLI log-metrics command copied to clipboard.';
        return;
      }
      fetch('/api/actions/log-metric', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Autopilot-Client': 'dashboard' },
        body: JSON.stringify(payload)
      })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          if (res && res.ok) {
            applyFreshInsights(res.insights);
            if (syncStatus) syncStatus.textContent = 'Saved ' + payload.channel + ' metrics for ' + payload.slug + '.';
            announce('Metrics saved and chart updated.');
          } else if (syncStatus) {
            syncStatus.textContent = 'Validation error: ' + ((res && res.error) || 'invalid input');
          }
        });
    });
  }

  // Inline Order Logger Form
  var orderForm = document.getElementById('cf-order-form');
  if (orderForm) {
    orderForm.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var fd = new FormData(orderForm);
      var payload = {
        storefront: String(fd.get('storefront') || 'whop'),
        order_id: String(fd.get('order_id') || ''),
        gross_usd: String(fd.get('gross_usd') || '6.00'),
        utm_source: String(fd.get('utm_source') || 'devto'),
        sku: String(fd.get('sku') || 'complete-18day-python-reliability-code-pack'),
        slug: String(fd.get('slug') || '')
      };
      if (!isLocalApi) {
        if (syncStatus) syncStatus.textContent = 'Run python3 autopilot.py serve locally to log live orders.';
        return;
      }
      fetch('/api/actions/log-order', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Autopilot-Client': 'dashboard' },
        body: JSON.stringify(payload)
      })
        .then(function (r) { return r.json(); })
        .then(function (res) {
          if (res && res.ok) {
            applyFreshInsights(res.insights);
            if (syncStatus) syncStatus.textContent = 'Logged order ' + payload.order_id + ' ($' + payload.gross_usd + ' gross) — revenue meters updated.';
            announce('Order recorded.');
            orderForm.reset();
          } else if (syncStatus) {
            syncStatus.textContent = 'Order error: ' + ((res && res.error) || 'invalid order');
          }
        });
    });
  }

  renderChart();
})();
"""


def render_insights_dashboard_html(
    config: AppConfig,
    insights: Optional[dict[str, Any]] = None,
    *,
    active_page: str = "overview",
    single_page_ssr: bool = False,
    include_copy_bundles: bool = True,
    static_mode: bool = False,
) -> str:
    """Render the page-wise Faultless AI × Cloudflare Day-to-Day Analytics & Operations Dashboard."""
    db = PipelineDatabase(config.db_path)
    data = insights or build_insights_payload(config, db=db)
    exp = data["experiment"]
    kpis = data["kpis"]
    legacy_nasio = config.is_legacy_nasio_mode

    wh_meter = exp["storefronts"]["whop"]
    ns_meter = exp["storefronts"]["nasio"]
    ls_meter = exp["storefronts"]["lemonsqueezy"]
    gr_meter = exp["storefronts"]["gumroad"]
    pt_meter = exp["storefronts"]["patreon"]

    copy_map: dict[str, str] = {}
    if include_copy_bundles:
        whop_guide_path = write_whop_setup_guide(config)
        copy_map["whop_guide"] = whop_guide_path.read_text(encoding="utf-8")
        if legacy_nasio:
            nasio_guide_path = write_nasio_setup_guide(config)
            copy_map["nasio_guide"] = nasio_guide_path.read_text(encoding="utf-8")
        patreon_guide_path = write_patreon_setup_guide(config)
        copy_map["patreon_guide"] = patreon_guide_path.read_text(encoding="utf-8")
        dual_md_path = config.exports_dir / "storefront" / "lemonsqueezy_and_gumroad_setup.md"
        copy_map["dual_storefront_guide"] = (
            dual_md_path.read_text(encoding="utf-8")
            if dual_md_path.is_file()
            else "Run python3 autopilot.py build-products to generate Lemon Squeezy & Gumroad setup copy."
        )

    site_prefix = "." if static_mode else "/site"
    dist_prefix = "./downloads" if static_mode else "/dist"

    # Platform Horizontal Bar Rows (Band 3 Left)
    platform_rows_html: list[str] = []
    for p in data["platforms"]:
        if p["key"] == "nasio" and not legacy_nasio:
            continue
        p_cls = "badge badge-verified" if p["connected"] else "badge"
        platform_rows_html.append(
            f"""            <li class="cf-bar-row">
              <div class="cf-bar-fill" style="width:{p['share_of_max_pct']:.1f}%;"></div>
              <div class="cf-bar-content">
                <div>
                  <a class="cf-bar-name" href="{html.escape(str(p['external_url']), quote=True)}" target="_blank" rel="noopener">
                    <span>{html.escape(str(p['name']))}</span>
                  </a>
                </div>
                <div class="cf-bar-metrics">
                  <span class="{p_cls}">{html.escape(str(p['mode']))}</span>
                  <span><strong>{p['live_count']}</strong>/{p['prepared_count']} live</span>
                  <span><strong>{p['views']}</strong> views</span>
                  <span><strong>{p['reactions'] + p['comments']}</strong> eng</span>
                  <span><strong>{p['ctr_pct']}%</strong> CTR</span>
                </div>
              </div>
            </li>"""
        )

    # Top Performing Articles & Tags (Band 3 Right)
    curriculum_items = list(data["timeseries"]["curriculum"])
    ranked_articles = sorted(
        curriculum_items,
        key=lambda x: (-int(x["views"]), -int(x["engagement"]), int(x["series_day"])),
    )[:7]
    max_art_views = max([int(a["views"]) for a in ranked_articles] + [1])
    top_article_rows_html: list[str] = []
    for a in ranked_articles:
        pct_w = round((int(a["views"]) / float(max_art_views)) * 100.0, 1) if int(a["views"]) > 0 else 0.0
        post_href = f"{site_prefix}/posts/{html.escape(str(a['slug']), quote=True)}/index.html"
        top_article_rows_html.append(
            f"""            <li class="cf-bar-row">
              <div class="cf-bar-fill" style="width:{pct_w:.1f}%;"></div>
              <div class="cf-bar-content">
                <a class="cf-bar-name" href="{post_href}">
                  <span class="badge tabular">{html.escape(str(a['day_label']))}</span>
                  <span>{html.escape(str(a['title'])[:64])}</span>
                </a>
                <div class="cf-bar-metrics">
                  <span><strong>{a['views']}</strong> views</span>
                  <span>DEV.to <strong>{a['devto_views']}</strong></span>
                  <span>Whop <strong>{a['whop_views']}</strong></span>
                  <span><strong>{a['engagement']}</strong> eng</span>
                </div>
              </div>
            </li>"""
        )

    top_tags = (exp.get("content_velocity") or {}).get("top_performing_tags") or []
    tag_pills = "".join(
        f'<span class="badge tabular">#{html.escape(str(t["tag"]))} · {t["total_views"]} views ({t["avg_views_per_article"]}/post)</span>'
        for t in top_tags[:6]
    )

    # Storefront Meter Cards (Band 4 — preserving exact unit-test titles!)
    if legacy_nasio:
        sf1_card_html = f"""          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #1 · NAS.IO</span>
                <span class="badge tabular">${ns_meter["net_usd"]:.2f} / $50.00</span>
              </div>
              <h3>Nas.io ($10 Payoneer USD / $65 LKR Wire)</h3>
              <div class="meter-track" role="progressbar" aria-label="Nas.io $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(ns_meter['unlock_progress_pct']))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ns_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Free leads: <strong>{ns_meter["free_downloads"]}</strong> · Paid orders: <strong>{ns_meter["paid_orders"]}</strong> · Remaining: <strong>${ns_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
            </div>
          </div>"""
        hero_guide_btn = '<button type="button" class="btn copy-pack-btn" data-copy-key="nasio_guide" data-label="Copy Nas.io Challenge &amp; Payout Guide">Copy Nas.io Challenge &amp; Payout Guide</button>'
    else:
        sf1_card_html = f"""          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #1 · WHOP ($6 PACK &amp; $15 CHALLENGE)</span>
                <span class="badge tabular">${wh_meter["net_usd"]:.2f} / $50.00</span>
              </div>
              <h3>Storefront #1: Whop ($10 Min Payout · Built-in Marketplace)</h3>
              <div class="meter-track" role="progressbar" aria-label="Whop $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(wh_meter['unlock_progress_pct']))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(wh_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Free members: <strong>{wh_meter["free_downloads"]}</strong> · Paid orders: <strong>{wh_meter["paid_orders"]}</strong> · 1 sale of $6 Pack nets ~$5.36 USD</p>
            </div>
            <div class="cta-row">
              <a class="btn btn-primary" href="{html.escape(config.impulse_checkout_url, quote=True)}" target="_blank" rel="noopener">$6 Code Pack Checkout ↗</a>
              <a class="btn" href="{html.escape(config.micro_checkout_url, quote=True)}" target="_blank" rel="noopener">$2 Supporter Tip ↗</a>
              <a class="btn" href="{html.escape(config.whop_store_url or config.paid_checkout_url, quote=True)}" target="_blank" rel="noopener">Whop Hub ↗</a>
            </div>
          </div>"""
        hero_guide_btn = '<button type="button" class="btn copy-pack-btn" data-copy-key="whop_guide" data-label="Copy Whop Challenge &amp; Marketplace Guide">Copy Whop Challenge &amp; Marketplace Guide</button>'

    # Product SKU Cards
    prod_cards_html: list[str] = []
    for p in data["products"]:
        p_slug = str(p.get("slug", ""))
        price_u = int(p.get("price_usd", 0))
        fname = str(p.get("zip_filename", ""))
        if p_slug == "complete-18day-python-reliability-code-pack":
            tier_badge = f"${price_u} USD · 24h Impulse Code Pack"
        elif p_slug == "nasio-7day-ai-automation-challenge-pack":
            tier_badge = f"${price_u} USD · 7-Day Challenge"
        elif price_u == 0:
            tier_badge = "$0 Free Lead Magnet"
        else:
            tier_badge = f"${price_u} USD · Pro Starter Suite"
        dl_href = (
            f"{site_prefix}/downloads/pack-5ba1b48f49b1137b/{html.escape(fname, quote=True)}"
            if (static_mode and p_slug == "complete-18day-python-reliability-code-pack")
            else (f"/dist/{html.escape(fname, quote=True)}" if not static_mode else html.escape(config.paid_checkout_url, quote=True))
        )
        prod_cards_html.append(
            f"""          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">TESTS PASSED</span>
                <span class="badge tabular">{html.escape(tier_badge)}</span>
              </div>
              <h3>{html.escape(str(p.get("title", "")))}</h3>
              <p class="tabular" style="margin:0;font-size:0.82rem;color:var(--text-muted);">Size: <strong>{int(p.get("size_bytes", 0)):,} B</strong> · Files: <strong>{int(p.get("file_count", 0))}</strong> · SHA-256: <code>{html.escape(str(p.get("sha256", ""))[:12])}…</code></p>
            </div>
            <div class="cta-row">
              <a class="btn" href="{dl_href}">Download {html.escape(fname)}</a>
            </div>
          </div>"""
        )

    # Channel Diagnostic Verdict Rows
    channel_verdict_rows: list[str] = []
    for ch_key, ch_data in exp["channels"].items():
        if ch_key == "nasio" and not legacy_nasio:
            continue
        v_txt = str(ch_data["verdict"])
        r_txt = str(ch_data.get("readiness", ""))
        v_cls = (
            "badge badge-verified"
            if v_txt.startswith("WORKING")
            else ("badge badge-warn" if v_txt.startswith("BOTTLENECK") else "badge")
        )
        r_badge = (
            f' <span class="badge badge-warn">{html.escape(r_txt)}</span>'
            if r_txt == "UNCONFIGURED_DRY_RUN"
            else (f' <span class="badge badge-verified">{html.escape(r_txt)}</span>' if r_txt else "")
        )
        diag_note = str(ch_data.get("diagnostic_note") or "").replace("`", "")
        channel_verdict_rows.append(
            f"<tr>"
            f"<td><code>{html.escape(ch_key)}</code>{r_badge}</td>"
            f'<td class="tabular">{ch_data["posts_remote_id_logged"]} / {ch_data["posts_prepared"]}</td>'
            f'<td class="tabular">{ch_data["views"]}</td>'
            f'<td class="tabular">{ch_data["clicks"]}</td>'
            f'<td class="tabular">{ch_data["ctr_pct"]}%</td>'
            f'<td class="tabular">{ch_data["free_downloads"]}</td>'
            f'<td class="tabular">{ch_data["paid_orders"]}</td>'
            f'<td class="tabular">${ch_data["net_usd"]:.2f}</td>'
            f'<td><span class="{v_cls}">{html.escape(v_txt)}</span>'
            f'<div style="font-size:0.78rem;color:var(--text-muted);margin-top:0.2rem;">{html.escape(diag_note)}</div></td>'
            f"</tr>"
        )

    # Ordered Curriculum Matrix & Syndication Drawers (Band 5 — Strict Ascending 01 -> N!)
    ssr_option_items = curriculum_items[-60:] if static_mode else curriculum_items
    ssr_sr_items = curriculum_items[-16:] if static_mode else curriculum_items
    ssr_ledger_items = curriculum_items[-16:] if static_mode else curriculum_items

    article_options_html: list[str] = [
        f'<option value="{html.escape(str(item["slug"]), quote=True)}">{html.escape(item["day_badge"])} — {html.escape(item["title"][:58])}</option>'
        for item in ssr_option_items
    ]
    sr_chart_rows_html: list[str] = [
        f"<tr><td>{html.escape(item['day_badge'])}</td><td>{html.escape(item['title'])}</td>"
        f"<td>{item['views']}</td><td>{item['clicks']}</td><td>{item['verify_ms']} ms</td></tr>"
        for item in ssr_sr_items
    ]
    ledger_cards_html: list[str] = []

    for card_idx, item in enumerate(ssr_ledger_items):
        slug = str(item["slug"])

        bundles: dict[str, str] = {}
        if include_copy_bundles:
            bundles = load_bundle_texts(config.exports_dir, slug)
            if not legacy_nasio and not bundles.get("whop_daily_pack"):
                rec = db.get_article(slug)
                if rec is not None:
                    export_whop_daily_pack(rec, config)
                    bundles = load_bundle_texts(config.exports_dir, slug)
            copy_map[f"{slug}:whop_daily_pack"] = bundles.get("whop_daily_pack", "")
            if legacy_nasio:
                copy_map[f"{slug}:nasio_daily_pack"] = bundles.get("nasio_daily_pack", "")
            copy_map[f"{slug}:blogger"] = bundles.get("blogger_html", "")
            copy_map[f"{slug}:patreon_public"] = bundles.get("patreon_public", "")
            copy_map[f"{slug}:patreon_paid"] = bundles.get("patreon_paid", "")
            copy_map[f"{slug}:pinterest"] = bundles.get("pinterest_json", "")
            copy_map[f"{slug}:medium"] = bundles.get("medium_import", "")
            copy_map[f"{slug}:substack"] = bundles.get("substack_post", "")
            copy_map[f"{slug}:linkedin"] = bundles.get("linkedin_snippet", "")
            copy_map[f"{slug}:canonical"] = str(item["canonical_url"])

        if legacy_nasio:
            whop_or_nasio_badge = (
                f'<span class="badge">Nas.io: {"1-HR PACK READY" if bundles.get("nasio_daily_pack") else "READY"}</span>'
            )
            lead_pack_btn = (
                f'<button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:nasio_daily_pack" '
                f'data-label="Copy Nas.io 1-Hr Pack">Copy Nas.io 1-Hr Pack</button>'
            )
        else:
            whop_state = "LIVE FORUM SYNCED" if item["whop_post_id"] else "1-HR PACK READY"
            whop_cls = "badge badge-verified" if item["whop_post_id"] else "badge"
            whop_or_nasio_badge = f'<span class="{whop_cls}">Whop: {whop_state} · {item["whop_views"]}v</span>'
            lead_pack_btn = (
                f'<button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:whop_daily_pack" '
                f'data-label="Copy Whop 1-Hr Pack">Copy Whop 1-Hr Pack</button>'
            )

        devto_badge = (
            f'<a class="badge badge-verified" href="{html.escape(item["devto_url"], quote=True)}" target="_blank" rel="noopener">'
            f'DEV.to LIVE · {item["devto_views"]}v / {item["devto_reactions"] + item["devto_comments"]}e ↗</a>'
            if item["devto_article_id"]
            else '<span class="badge">DEV.to Queued</span>'
        )
        med_badge = (
            f'<a class="badge badge-verified" href="{html.escape(item["medium_url"], quote=True)}" target="_blank" rel="noopener">'
            f'Medium · {html.escape(item["medium_publication"] or "Live")} ↗</a>'
            if item["medium_url"]
            else '<span class="badge">Medium Ready</span>'
        )
        pat_badge = (
            f'<a class="badge badge-verified" href="{html.escape(item["patreon_url"], quote=True)}" target="_blank" rel="noopener">Patreon LIVE ↗</a>'
            if item["patreon_post_id"]
            else '<span class="badge">Patreon MD Ready</span>'
        )
        sub_badge = (
            f'<a class="badge badge-verified" href="{html.escape(item["substack_url"], quote=True)}" target="_blank" rel="noopener">Substack LIVE ↗</a>'
            if item.get("substack_url")
            else '<span class="badge">Substack RSS Ready</span>'
        )

        missing_med_flag = "0" if item["medium_url"] else "1"
        missing_sub_flag = "0" if item.get("substack_url") else "1"
        missing_pat_flag = "0" if item["patreon_post_id"] else "1"
        search_hay = f"{item['day_badge']} {item['title']} {item['pillar_label']} {item['pillar']} {item['medium_publication']}"
        local_post_href = f"{site_prefix}/posts/{html.escape(slug, quote=True)}/index.html"
        page_hide_attr = ' data-page-hidden="1"' if card_idx >= 8 else ""

        if include_copy_bundles:
            drawer_actions_html = f"""              <a class="btn btn-primary" href="{html.escape(item['whop_site_url'], quote=True)}" target="_blank" rel="noopener">Open on faultlessai.whop.site ↗</a>
              {lead_pack_btn}
              <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:patreon_public" data-label="Copy Patreon Public MD">Copy Patreon Public MD</button>
              <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:patreon_paid" data-label="Copy Patreon Paid/Shop MD">Copy Patreon Paid/Shop MD</button>
              <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:blogger" data-label="Copy Blogger Series HTML">Copy Blogger Series HTML</button>
              <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:pinterest" data-label="Copy Pinterest Pin JSON">Copy Pinterest Pin JSON</button>
              <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:medium" data-label="Copy Medium MD">Copy Medium MD</button>
              <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:substack" data-label="Copy Substack MD">Copy Substack MD</button>
              <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:linkedin" data-label="Copy LinkedIn">Copy LinkedIn</button>
              <button type="button" class="btn copy-pack-btn" data-copy-text="{html.escape(item['canonical_url'], quote=True)}" data-label="Copy Canonical URL">Copy Canonical URL</button>"""
        else:
            drawer_actions_html = f"""              <a class="btn btn-primary" href="{html.escape(item['whop_site_url'], quote=True)}" target="_blank" rel="noopener">Open on faultlessai.whop.site ↗</a>
              <a class="btn" href="{site_prefix}/studio.html">Open Rich Copy Studio →</a>
              <button type="button" class="btn copy-pack-btn" data-copy-text="{html.escape(item['canonical_url'], quote=True)}" data-label="Copy Canonical URL">Copy Canonical URL</button>"""

        ledger_cards_html.append(
            f"""        <article class="cf-dispatch-card" data-ledger-card="1"{page_hide_attr} data-pillar="{html.escape(str(item['pillar']), quote=True)}" data-missing-medium="{missing_med_flag}" data-missing-substack="{missing_sub_flag}" data-missing-patreon="{missing_pat_flag}" data-search="{html.escape(search_hay, quote=True)}">
          <div class="cf-dispatch-top">
            <div class="meta-row">
              <span class="badge badge-verified tabular">{html.escape(item["day_badge"])} · {item["verify_ms"]} ms</span>
              {devto_badge}
              {whop_or_nasio_badge}
              {sub_badge}
              {med_badge}
              {pat_badge}
            </div>
            <div class="cf-bar-metrics">
              <span><strong>{item["views"]}</strong> total views</span>
              <span>·</span>
              <span>{item["word_count"]} words</span>
              <a class="quiet-link" href="{local_post_href}">Preview →</a>
            </div>
          </div>
          <h3 class="cf-dispatch-title"><a href="{local_post_href}">{html.escape(item["title"])}</a></h3>
          <details class="cf-drawer">
            <summary>Syndication &amp; 1-Click Copy Packs ({html.escape(item["day_label"])})</summary>
            <div class="cta-row" style="padding-top:0.5rem;" role="group" aria-label="Syndication actions for {html.escape(item['title'], quote=True)}">
{drawer_actions_html}
            </div>
          </details>
        </article>"""
        )

    # Recent Automation Runs Table
    run_rows_html: list[str] = []
    for r in data["automation"]["recent_runs"][:6]:
        r_cls = "badge badge-verified" if r["status"] == "ok" else "badge badge-warn"
        run_rows_html.append(
            f"<tr>"
            f"<td><code>{html.escape(r['run_id'])}</code></td>"
            f'<td class="tabular">{html.escape(r["started_at"])}</td>'
            f"<td>{html.escape(r['mode'])}</td>"
            f'<td class="tabular">{r["articles_verified"]} verified / {r["articles_staged"]} synced</td>'
            f'<td><span class="{r_cls}">{html.escape(r["status"].upper())}</span></td>'
            f"</tr>"
        )

    radar_cards_html: list[str] = []
    for rt in data["radar_threads"]:
        radar_cards_html.append(
            f"""            <li class="cf-bar-row">
              <div class="cf-bar-content">
                <a class="cf-bar-name" href="{html.escape(rt['url'], quote=True)}" target="_blank" rel="noopener">
                  <span class="badge">{html.escape(rt['platform'])}</span>
                  <span>{html.escape(rt['title'][:72])}</span>
                </a>
                <span class="badge badge-verified">{html.escape(rt['topic_badge'])}</span>
              </div>
            </li>"""
        )

    eff_page = active_page if active_page in VALID_DASHBOARD_PAGES else "overview"
    page_meta = DASHBOARD_PAGE_META[eff_page]
    brand_raw = (config.brand_name or "Faultless AI").replace("`", "")
    brand_safe = html.escape(brand_raw)
    mode_pill_txt = "STATIC SNAPSHOT" if static_mode else "LIVE TELEMETRY"
    router_mode = "multipage" if (static_mode and single_page_ssr) else "spa-ssr"
    disk = data["automation"]["disk"]
    style_head_html = (
        '  <link rel="stylesheet" href="./style.css" />\n  <link rel="stylesheet" href="./dashboard.css" />'
        if static_mode
        else f"  <style>\n{SITE_STYLESHEET}\n{DASHBOARD_EXTRA_CSS}\n  </style>"
    )
    script_tail_html = (
        '  <script src="./dashboard.js" defer></script>'
        if static_mode
        else f"  <script>{DASHBOARD_INTERACTIVE_JS}</script>"
    )
    if static_mode and single_page_ssr and eff_page != "overview":
        embedded_insights: dict[str, Any] = {}
    elif static_mode:
        chart_keys = (
            "day_badge",
            "day_label",
            "series_day",
            "pillar",
            "pillar_label",
            "title",
            "views",
            "devto_views",
            "whop_views",
            "engagement",
            "clicks",
            "verify_ms",
            "medium_status",
            "medium_publication",
        )
        slim_curr = [
            {k: row[k] for k in chart_keys if k in row}
            for row in (data.get("timeseries", {}).get("curriculum") or [])
        ][-30:]
        embedded_insights = {
            "generated_at": data["generated_at"],
            "kpis": data["kpis"],
            "timeseries": {
                "daily": data.get("timeseries", {}).get("daily") or [],
                "curriculum": slim_curr,
            },
        }
    else:
        embedded_insights = data

    def _nav_href(pkey: str) -> str:
        meta = DASHBOARD_PAGE_META[pkey]
        return meta["static_href"] if static_mode else meta["live_href"]

    nav_items_html: list[str] = []
    for pkey in VALID_DASHBOARD_PAGES:
        meta = DASHBOARD_PAGE_META[pkey]
        is_cur = pkey == eff_page
        cls = "ed-desk-tab is-active" if is_cur else "ed-desk-tab"
        aria_cur = ' aria-current="page"' if is_cur else ""
        nav_items_html.append(
            f'          <li><a class="{cls}" href="{_nav_href(pkey)}" data-nav-page="{pkey}"{aria_cur}>{html.escape(meta["nav_label"])}</a></li>'
        )
    nav_items_html.append(
        f'          <li><a class="ed-desk-tab" href="{site_prefix}/studio.html">Copy Studio</a></li>'
    )

    clock_meta_html = (
        f'<div style="font-size:0.82rem;color:var(--text-muted);" class="tabular">'
        f'<strong>{html.escape(config.author_name)}</strong> · {html.escape(data["automation"]["now_colombo"])} · '
        f'Next Run: <strong>{html.escape(data["automation"]["next_slot_label"])}</strong> (in {html.escape(data["automation"]["countdown"])})'
        f"</div>"
    )

    def _masthead(pkey: str) -> str:
        m = DASHBOARD_PAGE_META[pkey]
        return f"""        <div class="cf-page-head">
          <div>
            <div class="cf-breadcrumb">{brand_safe} / {html.escape(m["breadcrumb"])}</div>
            <h1 class="cf-page-title">{html.escape(m["heading"])}</h1>
            <p class="cf-page-subtitle">{html.escape(m["subtitle"])}</p>
          </div>
          {clock_meta_html}
        </div>"""

    # Logged Orders rows for Revenue page
    order_rows_html: list[str] = []
    for ord_item in data["orders"][:10]:
        st_lbl = "REFUNDED" if ord_item.get("refunded") else "SETTLED"
        st_cls = "badge badge-warn" if ord_item.get("refunded") else "badge badge-verified"
        order_rows_html.append(
            f"<tr>"
            f"<td><code>{html.escape(str(ord_item.get('order_id', '')))}</code></td>"
            f"<td>{html.escape(str(ord_item.get('storefront', '')))}</td>"
            f'<td class="tabular">${int(ord_item.get("gross_cents", 0)) / 100.0:.2f}</td>'
            f'<td class="tabular">${int(ord_item.get("net_cents", 0)) / 100.0:.2f}</td>'
            f"<td>{html.escape(str(ord_item.get('utm_source') or 'direct'))}</td>"
            f'<td><span class="{st_cls}">{st_lbl}</span></td>'
            f"</tr>"
        )

    pending_med_count = sum(1 for c in curriculum_items if not c["medium_url"])
    pending_sub_count = sum(1 for c in curriculum_items if not c.get("substack_url"))
    pending_pat_count = sum(1 for c in curriculum_items if not c["patreon_post_id"])
    shown_initial = min(8, len(curriculum_items))

    db_budget = data.get("daily_budget") or persist_daily_budget_checkpoint(PipelineDatabase(config.db_path), config)
    rf_data = data.get("reach_forecast") or db_budget.get("reach_forecast") or compute_24h_reach_forecast(
        db,
        config,
        daily_budget=db_budget,
    )
    rf_totals = rf_data.get("totals") or {}
    rf_imp = rf_totals.get("impressions") or {"conservative": 0, "base": 0, "upside": 0}
    rf_clk = rf_totals.get("clicks") or {"conservative": 0, "base": 0, "upside": 0}
    rf_fol = rf_totals.get("new_followers") or {"conservative": 0, "base": 0, "upside": 0}
    rf_conv = rf_data.get("conversion_math") or {}
    rf_prob = rf_conv.get("hit_1usd_probability_pct") or {"conservative": 0.0, "base": 0.0, "upside": 0.0}
    rf_req_v = rf_conv.get("required_views_at_observed_ctr") or {"conservative": 0, "base": 0, "upside": 0}
    rf_req_c = rf_conv.get("required_clicks_for_1_sale") or {"conservative": 100, "base": 50, "upside": 29}
    rf_obs = rf_data.get("observed_baseline") or {}
    rf_hours = float(rf_data.get("hours_remaining", 24.0))
    rf_assess = str(rf_conv.get("honest_assessment") or "").replace("`", "")
    rf_channel_rows_html: list[str] = []
    for rfc in rf_data.get("channels") or []:
        c_imp = rfc.get("impressions") or {}
        c_clk = rfc.get("clicks") or {}
        c_fol = rfc.get("new_followers") or {}
        c_rat = str(rfc.get("rationale") or "").replace("`", "")
        rf_channel_rows_html.append(
            f"<tr>"
            f"<td><strong>{html.escape(str(rfc.get('label') or rfc.get('channel') or ''))}</strong>"
            f'<div style="font-size:0.76rem;color:var(--text-muted);">{html.escape(c_rat)}</div></td>'
            f'<td class="tabular">{int(rfc.get("assets_live", 0))}</td>'
            f'<td class="tabular">{int(c_imp.get("conservative", 0))} / <strong>{int(c_imp.get("base", 0))}</strong> / {int(c_imp.get("upside", 0))}</td>'
            f'<td class="tabular">{int(c_clk.get("conservative", 0))} / <strong>{int(c_clk.get("base", 0))}</strong> / {int(c_clk.get("upside", 0))}</td>'
            f'<td class="tabular">+{int(c_fol.get("conservative", 0))} / <strong>+{int(c_fol.get("base", 0))}</strong> / +{int(c_fol.get("upside", 0))}</td>'
            f"</tr>"
        )
    rf_warm_paths_html = "".join(
        f"<li>{html.escape(str(wp).replace('`', ''))}</li>"
        for wp in (rf_conv.get("warm_conversion_paths") or [])
    )

    tgt_u = float(db_budget.get("target_usd", 1.0))
    vt_stat = db_budget.get("views_target") or {
        "target_views": int(db_budget.get("daily_views_target", 1000)),
        "cycle_num": int(db_budget["active_cycle"]["cycle_num"]),
        "cycle_baseline_views": int(rf_obs.get("total_views", 0)),
        "current_total_views": int(rf_obs.get("total_views", 0)),
        "cycle_views_gained": 0,
        "remaining_views": int(db_budget.get("daily_views_target", 1000)),
        "progress_pct": 0.0,
        "met_directly": False,
        "verdict": "IN PROGRESS",
        "badge_class": "badge-warn",
    }
    vt_target = int(vt_stat["target_views"])
    vt_gained = int(vt_stat["cycle_views_gained"])
    vt_total = int(vt_stat["current_total_views"])
    vt_rem = int(vt_stat["remaining_views"])
    vt_pct = float(vt_stat["progress_pct"])
    vt_verdict = str(vt_stat["verdict"])
    vt_badge = str(vt_stat["badge_class"])

    reach_forecast_overview_html = f"""        <section id="reach-forecast-band" class="cf-band" aria-labelledby="reach-forecast-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <div class="meta-row" style="margin-bottom:0.3rem;">
                  <span class="badge badge-verified tabular">24H REACH &amp; FOLLOWER FORECAST</span>
                  <span class="badge tabular">{rf_hours:.1f}h UNTIL 3:30 PM IST CUTOFF</span>
                  <span class="badge tabular">BASELINE: {int(rf_obs.get("total_views", 0))} VIEWS · {float(rf_obs.get("observed_ctr_pct", 0.0)):.2f}% CTR · {int(rf_obs.get("patreon_followers_baseline", 29))} PATREON FOLLOWERS</span>
                </div>
                <h2 id="reach-forecast-heading" class="cf-panel-title">Expected 24h Reach, {vt_target:,}+ Daily Views Target &amp; ${tgt_u:.2f} Conversion Math</h2>
                <p class="cf-panel-subtitle">{html.escape(rf_assess)}</p>
              </div>
              <div class="cta-row">
                <a class="btn" href="{_nav_href('platforms')}" data-nav-page="platforms">Channel Breakdown →</a>
                <a class="btn" href="{_nav_href('revenue')}" data-nav-page="revenue">Conversion Math →</a>
              </div>
            </div>
            <div class="cf-kpi-panel" style="margin-top:0.8rem;">
              <div class="cf-kpi-cell">
                <span class="cf-kpi-kicker">Expected Views (Cons / Base / Up)</span>
                <span class="cf-kpi-number tabular">{rf_imp["conservative"]} – {rf_imp["upside"]}</span>
                <span class="cf-kpi-sub">Base projection: <strong>{rf_imp["base"]}</strong> vs <strong>{vt_target:,}/day</strong> goal</span>
              </div>
              <div class="cf-kpi-cell">
                <span class="cf-kpi-kicker">Expected Clicks</span>
                <span class="cf-kpi-number tabular">{rf_clk["conservative"]} – {rf_clk["upside"]}</span>
                <span class="cf-kpi-sub">Base: <strong>{rf_clk["base"]}</strong> outbound/storefront clicks</span>
              </div>
              <div class="cf-kpi-cell">
                <span class="cf-kpi-kicker">Expected New Followers</span>
                <span class="cf-kpi-number tabular">+{rf_fol["conservative"]} – +{rf_fol["upside"]}</span>
                <span class="cf-kpi-sub">Base: <strong>+{rf_fol["base"]}</strong> net new followers/subs</span>
              </div>
              <div class="cf-kpi-cell">
                <span class="cf-kpi-kicker">${tgt_u:.2f} Hit Probability</span>
                <span class="cf-kpi-number tabular">{rf_prob["base"]:.1f}%</span>
                <span class="cf-kpi-sub">Range: {rf_prob["conservative"]:.1f}% – {rf_prob["upside"]:.1f}% (needs ~{rf_req_v["base"]:,} cold views or 1 warm sale)</span>
              </div>
            </div>
          </div>
        </section>"""

    reach_forecast_platforms_html = f"""        <section id="platforms-reach-forecast" class="cf-band" aria-labelledby="platforms-forecast-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.15rem;">Deterministic 24h Projection ({rf_hours:.1f}h Remaining)</span>
                <h2 id="platforms-forecast-heading" class="cf-panel-title">24h Reach &amp; Follower Forecast by Channel (Cons / Base / Upside)</h2>
              </div>
              <span class="badge badge-verified tabular">Total Base: {rf_imp["base"]} views · {rf_clk["base"]} clicks · +{rf_fol["base"]} followers</span>
            </div>
            <div class="table-scroll" style="margin-top:0.75rem;">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Channel</th>
                    <th scope="col">Assets</th>
                    <th scope="col">Impressions (Cons / Base / Up)</th>
                    <th scope="col">Clicks (Cons / Base / Up)</th>
                    <th scope="col">New Followers (Cons / Base / Up)</th>
                  </tr>
                </thead>
                <tbody>
                  {"".join(rf_channel_rows_html)}
                </tbody>
              </table>
            </div>
          </div>
        </section>"""

    reach_forecast_revenue_html = f"""        <section id="revenue-reach-forecast" class="cf-band" aria-labelledby="revenue-forecast-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.15rem;">Traffic-to-${tgt_u:.2f}-Net &amp; {vt_target:,}+ Views Conversion Math</span>
                <h2 id="revenue-forecast-heading" class="cf-panel-title">24h Reach Forecast &amp; Required Traffic to Clear ${tgt_u:.2f} Net + {vt_target:,} Views</h2>
                <p class="cf-panel-subtitle">{html.escape(rf_assess)}</p>
              </div>
              <span class="badge badge-verified tabular">${tgt_u:.2f} Hit Odds: {rf_prob["conservative"]:.1f}% / {rf_prob["base"]:.1f}% / {rf_prob["upside"]:.1f}%</span>
            </div>
            <div class="cf-two-col" style="margin-top:0.85rem;">
              <div class="card">
                <h3>Cold Funnel Math ({float(rf_obs.get("observed_ctr_pct", 0.0)):.2f}% Observed CTR)</h3>
                <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);line-height:1.55;">
                  Required clicks for 1 cold sale: <strong>{rf_req_c["upside"]}</strong> (upside 3.5% CVR) · <strong>{rf_req_c["base"]}</strong> (base 2.0% CVR) · <strong>{rf_req_c["conservative"]}</strong> (1.0% CVR).<br />
                  Required views at observed CTR: <strong>{rf_req_v["upside"]:,}</strong> – <strong>{rf_req_v["conservative"]:,}</strong> views (base <strong>{rf_req_v["base"]:,}</strong>).
                </p>
              </div>
              <div class="card">
                <h3>Highest-Leverage Paths Before 3:30 PM IST</h3>
                <ul style="margin:0;padding-left:1.15rem;font-size:0.84rem;color:var(--text-muted);line-height:1.55;">
                  {rf_warm_paths_html}
                </ul>
              </div>
            </div>
          </div>
        </section>"""

    ac_cyc = db_budget["active_cycle"]
    rw_stat = db_budget["runway"]
    wb_bridge = db_budget["whop_10d_bridge"]
    surplus_label = (
        f"+${rw_stat['surplus_usd']:.2f} surplus"
        if float(rw_stat["surplus_usd"]) >= 0
        else f"${abs(float(rw_stat['surplus_usd'])):.2f} needed today"
    )
    active_rem_label = (
        f"Today's ${tgt_u:.2f} net target cleared!"
        if ac_cyc["met_directly"]
        else f"${ac_cyc['remaining_usd']:.2f} net needed before {ac_cyc['window_end_label']}"
    )
    views_rem_label = (
        f"Today's {vt_target:,}+ views target cleared!"
        if vt_stat["met_directly"]
        else f"{vt_rem:,} new views needed in Cycle #{ac_cyc['cycle_num']} (cumulative: {vt_total:,})"
    )
    pack_days = round(5.36 / max(0.01, tgt_u), 2)
    tip_days = round(1.59 / max(0.01, tgt_u), 2)
    pt_days = round(4.35 / max(0.01, tgt_u), 2)
    pro_days = round(12.90 / max(0.01, tgt_u), 2)
    ch_days = round(13.85 / max(0.01, tgt_u), 2)
    whop_cashout_days = round(10.0 / max(0.01, tgt_u), 1)
    cycle_rows_html: list[str] = []
    for cyc in db_budget.get("cycles", []):
        bal_u = float(cyc["ending_balance_usd"])
        bal_str = f"+${bal_u:.2f}" if bal_u >= 0 else f"-${abs(bal_u):.2f}"
        cyc_tag = f"Cycle #{cyc['cycle_num']}" + (" (Active)" if cyc["is_active"] else "")
        cycle_rows_html.append(
            f"<tr>"
            f'<td class="tabular"><strong>{html.escape(cyc_tag)}</strong></td>'
            f'<td class="tabular">{html.escape(str(cyc["window_label"]))}</td>'
            f'<td class="tabular">{int(cyc["paid_orders"])}</td>'
            f'<td class="tabular">${float(cyc["gross_usd"]):.2f}</td>'
            f'<td class="tabular">${float(cyc["fee_usd"]):.2f}</td>'
            f'<td class="tabular"><strong>${float(cyc["net_usd"]):.2f}</strong></td>'
            f'<td class="tabular">${float(cyc["target_usd"]):.2f}</td>'
            f'<td class="tabular">{html.escape(bal_str)}</td>'
            f'<td><span class="badge {html.escape(str(cyc["badge_class"]), quote=True)}">{html.escape(str(cyc["verdict"]))}</span></td>'
            f"</tr>"
        )

    daily_banner_html = f"""        <section id="daily-target-banner" class="cf-band" aria-labelledby="daily-target-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <div class="meta-row" style="margin-bottom:0.35rem;">
                  <span class="badge badge-verified">DAILY ${tgt_u:.2f} NET + {vt_target:,} VIEWS TARGET · CYCLE #{ac_cyc["cycle_num"]}</span>
                  <span class="badge tabular">3:30 PM → 3:30 PM ASIA/COLOMBO</span>
                  <span id="daily-target-countdown" class="badge {html.escape(ac_cyc['badge_class'], quote=True)} tabular" data-cutoff-epoch-ms="{ac_cyc['cutoff_epoch_ms']}" data-countdown-prefix="Closes in " data-countdown-suffix=" (3:30 PM IST)">Closes in {html.escape(ac_cyc["countdown_hms"])} (3:30 PM IST)</span>
                </div>
                <h2 id="daily-target-heading" class="cf-panel-title">Daily ${tgt_u:.2f} Net Revenue &amp; {vt_target:,}+ Views Target ({html.escape(ac_cyc["window_label"])})</h2>
                <p class="cf-panel-subtitle">Every 24-hour cycle (3:30 PM → 3:30 PM IST) targets <strong>${tgt_u:.2f} net USD</strong> and <strong>{vt_target:,}+ new views</strong>. One <strong>$6 Code Pack</strong> (~$5.36 net) funds <strong>{pack_days:.2f} days</strong>; one <strong>$14 Pro Kit</strong> (~$12.90 net) funds <strong>{pro_days:.2f} days</strong>.</p>
              </div>
              <div class="cta-row">
                <a class="btn btn-primary" href="{html.escape(config.impulse_checkout_url, quote=True)}" target="_blank" rel="noopener">$6 Code Pack (Funds {pack_days:.2f}d) ↗</a>
                <a class="btn" href="{html.escape(config.micro_checkout_url, quote=True)}" target="_blank" rel="noopener">$2 Supporter Tip (Nets $1.59) ↗</a>
                <a class="btn" href="{_nav_href('revenue')}" data-nav-page="revenue">Open 3:30 PM Ledger →</a>
              </div>
            </div>

            <div class="cf-meter-grid" style="margin-top:0.85rem;">
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge {html.escape(ac_cyc['badge_class'], quote=True)}">{html.escape(ac_cyc["verdict"])}</span>
                    <span id="daily-active-net" class="badge tabular">${ac_cyc["net_usd"]:.2f} / ${tgt_u:.2f}</span>
                  </div>
                  <h3>Active 24h Revenue (${tgt_u:.2f} Net Goal)</h3>
                  <div class="meter-track" role="progressbar" aria-label="Active 24h net revenue target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(ac_cyc['progress_pct']))}">
                    <div id="daily-active-fill" class="meter-fill" style="width:{min(100.0, max(0.0, float(ac_cyc['progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">{html.escape(active_rem_label)} · Paid orders: <strong>{ac_cyc["paid_orders"]}</strong></p>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge {html.escape(vt_badge, quote=True)}">VIEWS · {html.escape(vt_verdict)}</span>
                    <span id="daily-active-views" class="badge tabular">{vt_gained:,} / {vt_target:,}</span>
                  </div>
                  <h3>Active 24h Views ({vt_target:,}+ Daily Goal)</h3>
                  <div class="meter-track" role="progressbar" aria-label="Active 24h daily views target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(vt_pct))}">
                    <div id="daily-views-fill" class="meter-fill" style="width:{min(100.0, max(0.0, vt_pct)):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">{html.escape(views_rem_label)}</p>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge badge-verified">STREAK: {rw_stat["streak_days"]}D</span>
                    <span id="daily-runway-days" class="badge tabular">{rw_stat["days_funded"]:.2f} Days Funded (${rw_stat["cumulative_net_usd"]:.2f} net)</span>
                  </div>
                  <h3>Cumulative ${tgt_u:.2f}/Day Runway Bank</h3>
                  <div class="meter-track" role="progressbar" aria-label="Cumulative daily revenue runway progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(rw_stat['progress_pct']))}">
                    <div id="daily-runway-fill" class="meter-fill" style="width:{min(100.0, max(0.0, float(rw_stat['progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Required through Cycle #{ac_cyc["cycle_num"]}: <strong>${rw_stat["required_through_today_usd"]:.2f}</strong> · Balance: <strong>{html.escape(surplus_label)}</strong></p>
                </div>
              </div>
            </div>
          </div>
        </section>"""

    seo_geo = data.get("seo_geo") or {}
    seo_files = seo_geo.get("files") or {}
    seo_status_lbl = str(seo_geo.get("status_label") or "ROOT FILES PENDING")
    seo_status_cls = (
        "badge badge-verified"
        if seo_geo.get("audit_passed") is True
        else ("badge badge-warn" if seo_geo.get("audit_passed") is False else "badge")
    )
    seo_file_badges = "".join(
        f'<span class="{"badge badge-verified" if seo_files.get(f_key) else "badge"}">{html.escape(f_lbl)}</span>'
        for f_key, f_lbl in (
            ("robots_txt", "robots.txt"),
            ("llms_txt", "llms.txt"),
            ("llms_full_txt", "llms-full.txt"),
            ("sitemap_xml", "sitemap.xml"),
            ("articles_json", "articles.json"),
            ("curriculum_ledger_json", "curriculum_ledger.json"),
        )
    )

    trends_listing = data.get("trends_and_listing") or {}
    pillar_rows_html: list[str] = []
    for pr in trends_listing.get("pillars") or []:
        p_lbl = html.escape(str(pr.get("label") or pr.get("pillar") or ""))
        top_sig = html.escape(str(pr.get("top_signal_title") or "")[:64])
        pillar_rows_html.append(
            f"""            <li class="cf-bar-row">
              <div class="cf-bar-content">
                <div>
                  <span class="cf-bar-name">{p_lbl}</span>
                  <div style="font-size:0.78rem;color:var(--text-muted);">Top Signal: {top_sig}</div>
                </div>
                <div class="cf-bar-metrics">
                  <span><strong>{int(pr.get("articles_count", 0))}</strong> posts</span>
                  <span><strong>{int(pr.get("total_views", 0))}</strong> views</span>
                  <span><strong>{int(pr.get("live_signals_total", 0))}</strong> live ({int(pr.get("unused_trending_count", 0))} &ge;265)</span>
                </div>
              </div>
            </li>"""
        )
    listing_r = trends_listing.get("listing_readiness") or {}
    pillar_counts = {
        str(p): sum(1 for c in curriculum_items if c.get("pillar") == p)
        for p in ("pillar_a", "pillar_b", "pillar_c")
    }

    # --- PAGE 1: OVERVIEW ---
    overview_section_html = f"""      <section id="page-overview" class="cf-page-view" data-page-view="overview"{'' if eff_page == 'overview' else ' hidden'}>
{_masthead("overview")}

{daily_banner_html}

{reach_forecast_overview_html}

        <section class="cf-band" aria-label="Executive Telemetry Summary">
          <div class="cf-kpi-panel">
            <div class="cf-kpi-cell">
              <span class="cf-kpi-kicker">Total Cross-Platform Views</span>
              <span id="kpi-total-views" class="cf-kpi-number">{kpis["total_views"]:,}</span>
              <span class="cf-kpi-sub">{kpis["connected_platforms"]}/{kpis["total_platforms"]} channels active</span>
            </div>
            <div class="cf-kpi-cell">
              <span class="cf-kpi-kicker">Engagements &amp; Clicks</span>
              <span id="kpi-total-clicks" class="cf-kpi-number">{kpis["total_clicks"]:,}</span>
              <span id="kpi-ctr-sub" class="cf-kpi-sub">{kpis["ctr_pct"]}% CTR · {kpis["total_reactions"]} reacts · {kpis["total_comments"]} comments</span>
            </div>
            <div class="cf-kpi-cell">
              <span class="cf-kpi-kicker">Net Revenue (${tgt_u:.2f}/Day Goal)</span>
              <span id="kpi-net-usd" class="cf-kpi-number">${kpis["net_usd"]:.2f}</span>
              <span id="kpi-net-sub" class="cf-kpi-sub">Today 3:30p: ${ac_cyc["net_usd"]:.2f}/${db_budget["target_usd"]:.2f} · Runway: {rw_stat["days_funded"]:.2f}d</span>
            </div>
            <div class="cf-kpi-cell">
              <span class="cf-kpi-kicker">Ordered Curriculum</span>
              <span id="kpi-curriculum" class="cf-kpi-number">{kpis["verified_articles"]} / {kpis["target_articles"]}</span>
              <span class="cf-kpi-sub">DEV.to {kpis["devto_live"]} · Whop {kpis["whop_live"]} · Sub {kpis["substack_live"]} · Med {kpis["medium_live"]} · Pat {kpis["patreon_live"]}</span>
            </div>
            <div class="cf-kpi-cell">
              <span class="cf-kpi-kicker">Scheduled Autopilot</span>
              <span class="cf-kpi-number">{html.escape(data["automation"]["countdown"])}</span>
              <span class="cf-kpi-sub">{len(data["automation"]["recent_runs"])} logged runs · {kpis["signals_unused"]} signals queued</span>
            </div>
            <div class="cf-kpi-cell">
              <span class="cf-kpi-kicker">Sandbox &amp; SSD Health</span>
              <span class="cf-kpi-number">{html.escape(disk["status_label"])}</span>
              <span class="cf-kpi-sub">100% Python 3.11 stdlib verified</span>
            </div>
          </div>
        </section>

        <section id="analytics-chart" class="cf-band" aria-labelledby="chart-panel-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.2rem;">Cloudflare-Style Unified Telemetry</span>
                <h2 id="chart-panel-heading" class="cf-panel-title">{html.escape(SERIES_30D_NAME)} — Reach, Engagement &amp; Sandbox Velocity</h2>
                <p class="cf-panel-subtitle">Hover or use Left/Right arrow keys on the chart to inspect per-day views, DEV.to reactions, Whop Forum reach, Medium status, and Python verification runtime.</p>
              </div>
              <div style="display:flex;flex-wrap:wrap;gap:0.5rem;">
                <div class="cf-seg-group" role="group" aria-label="Chart X-Axis Mode">
                  <button type="button" class="cf-seg-btn is-active" data-chart-mode="curriculum" aria-pressed="true">Curriculum (Day 01→{kpis["verified_articles"]:02d})</button>
                  <button type="button" class="cf-seg-btn" data-chart-mode="daily" aria-pressed="false">14-Day Timeline</button>
                </div>
                <div class="cf-seg-group" role="group" aria-label="Chart Filter Window">
                  <button type="button" class="cf-seg-btn is-active" data-chart-window="all" aria-pressed="true">All</button>
                  <button type="button" class="cf-seg-btn" data-chart-window="7" aria-pressed="false">Last 7</button>
                  <button type="button" class="cf-seg-btn" data-chart-window="14" aria-pressed="false">Last 14</button>
                  <button type="button" class="cf-seg-btn" data-chart-window="pillar_a" aria-pressed="false">AI Agents</button>
                  <button type="button" class="cf-seg-btn" data-chart-window="pillar_b" aria-pressed="false">SQLite</button>
                  <button type="button" class="cf-seg-btn" data-chart-window="pillar_c" aria-pressed="false">Webhooks</button>
                </div>
              </div>
            </div>

            <div class="cf-legend-row">
              <div class="cf-legend-items" role="group" aria-label="Toggle Chart Metric Series">
                <button type="button" class="cf-legend-chip" data-series-toggle="views" aria-pressed="true">
                  <span class="cf-swatch" style="background:#364fc7;"></span>Total Views
                </button>
                <button type="button" class="cf-legend-chip" data-series-toggle="devto" aria-pressed="true">
                  <span class="cf-swatch" style="background:#4c6ef5;"></span>DEV.to Views
                </button>
                <button type="button" class="cf-legend-chip" data-series-toggle="whop" aria-pressed="true">
                  <span class="cf-swatch" style="background:#0d9488;"></span>Whop Forum Views
                </button>
                <button type="button" class="cf-legend-chip" data-series-toggle="engagement" aria-pressed="true">
                  <span class="cf-swatch" style="background:#d97706;"></span>Engagements &amp; Clicks
                </button>
                <button type="button" class="cf-legend-chip" data-series-toggle="latency" aria-pressed="false">
                  <span class="cf-swatch" style="background:#7c3aed;"></span>Verify Latency (ms)
                </button>
              </div>
              <span class="tabular" style="font-size:0.78rem;color:var(--text-caption);">Last synced: {html.escape(data["generated_at"])}</span>
            </div>

            <div id="cf-chart-region" class="cf-chart-stage" role="region" aria-label="Interactive Omnichannel Traffic and Engagement Chart" tabindex="0">
              <div id="cf-chart-tooltip" class="cf-tooltip" hidden></div>
              <svg id="cf-main-svg" class="cf-svg" viewBox="0 0 1060 290" preserveAspectRatio="xMidYMid meet" aria-hidden="true"></svg>
              <table class="sr-only">
                <caption>Curriculum Telemetry Summary</caption>
                <thead><tr><th scope="col">Day</th><th scope="col">Title</th><th scope="col">Views</th><th scope="col">Clicks</th><th scope="col">Sandbox</th></tr></thead>
                <tbody>{"".join(sr_chart_rows_html)}</tbody>
              </table>
            </div>
          </div>
        </section>

        <section id="seo-geo-trend-band" class="cf-band" aria-label="SEO, GEO and 3-Pillar Trend Readiness">
          <div class="cf-two-col">
            <div class="cf-panel">
              <div class="cf-panel-head">
                <div>
                  <span class="topic-label" style="margin-bottom:0.15rem;">Search &amp; AI Discovery</span>
                  <h2 class="cf-panel-title">SEO &amp; GEO Health</h2>
                </div>
                <span class="{seo_status_cls}">{html.escape(seo_status_lbl)}</span>
              </div>
              <div class="meta-row" style="margin-top:0.85rem;">
                <span class="badge badge-verified tabular">AI Crawlers: {int(seo_geo.get("ai_crawlers_count", 9))}/9</span>
                <span class="badge badge-verified tabular">JSON-LD Schemas: {int(seo_geo.get("required_schemas_count", 4))}/4</span>
                <span class="badge tabular">Posts Ready: {int(seo_geo.get("posts_seo_geo_ready", 0))}/{int(seo_geo.get("posts_total", 0))}</span>
              </div>
              <div class="meta-row" style="margin-top:0.65rem;">
                {seo_file_badges}
              </div>
            </div>

            <div class="cf-panel">
              <div class="cf-panel-head">
                <div>
                  <span class="topic-label" style="margin-bottom:0.15rem;">3-Pillar Reliability Flow</span>
                  <h2 class="cf-panel-title">Dev/AI Trend &amp; Listing Readiness</h2>
                </div>
                <span class="badge badge-verified tabular">{int(listing_r.get("packets_exported", 0))}/{int(listing_r.get("articles_total", 0))} Packets</span>
              </div>
              <ul class="cf-bar-list">
{chr(10).join(pillar_rows_html)}
              </ul>
              <div class="meta-row" style="margin-top:0.75rem;">
                <span class="badge tabular">{int(listing_r.get("configured_channels", 7))} Channels</span>
                <span class="badge tabular">{int(listing_r.get("publications_count", 5))} Tech Pubs</span>
                <span class="badge tabular">{int(listing_r.get("radar_communities_count", 6))} Dev Communities</span>
                <span class="badge badge-verified tabular">&le; {int(listing_r.get("max_storefront_links", 2))} Storefront Links/Post</span>
              </div>
            </div>
          </div>
        </section>

        <section class="cf-band" aria-label="Dedicated Workspace Pages">
          <div class="cf-jump-grid">
            <a class="cf-jump-card" href="{_nav_href('platforms')}" data-nav-page="platforms">
              <span class="cf-jump-kicker">Page 02 · Distribution</span>
              <span class="cf-jump-title">Platforms &amp; Verdicts →</span>
              <span class="cf-jump-sub">{kpis["connected_platforms"]}/{kpis["total_platforms"]} channels · DEV.to, Whop, Medium, Patreon</span>
            </a>
            <a class="cf-jump-card" href="{_nav_href('actions')}" data-nav-page="actions">
              <span class="cf-jump-kicker">Page 03 · Operations</span>
              <span class="cf-jump-title">Action Desk &amp; Radar →</span>
              <span class="cf-jump-sub">Log Medium stats, manual sales &amp; {len(data["radar_threads"])} live radar threads</span>
            </a>
            <a class="cf-jump-card" href="{_nav_href('revenue')}" data-nav-page="revenue">
              <span class="cf-jump-kicker">Page 04 · Monetization</span>
              <span class="cf-jump-title">Revenue &amp; SKUs →</span>
              <span class="cf-jump-sub">${kpis["net_usd"]:.2f} net · 4 payout meters · {len(data["products"])} verified .zip kits</span>
            </a>
            <a class="cf-jump-card" href="{_nav_href('curriculum')}" data-nav-page="curriculum">
              <span class="cf-jump-kicker">Page 05 · Syndication</span>
              <span class="cf-jump-title">Ordered Curriculum →</span>
              <span class="cf-jump-sub">Days 01→{kpis["verified_articles"]:02d} · {pending_med_count} pending Medium · {pending_pat_count} Patreon</span>
            </a>
          </div>
        </section>
      </section>"""

    # --- PAGE 2: PLATFORMS ---
    platforms_section_html = f"""      <section id="page-platforms" class="cf-page-view" data-page-view="platforms"{'' if eff_page == 'platforms' else ' hidden'}>
{_masthead("platforms")}

        <section id="platforms-breakdown" class="cf-band" aria-label="Platform and Content Performance Breakdown">
          <div class="cf-two-col">
            <div class="cf-panel">
              <div class="cf-panel-head">
                <div>
                  <span class="topic-label" style="margin-bottom:0.15rem;">Connected Channels</span>
                  <h2 class="cf-panel-title">Platform Insights &amp; Distribution Matrix</h2>
                </div>
                <a class="quiet-link" href="{site_prefix}/studio.html">Open Rich Copy Studio →</a>
              </div>
              <ul class="cf-bar-list">
{chr(10).join(platform_rows_html)}
              </ul>
            </div>

            <div class="cf-panel">
              <div class="cf-panel-head">
                <div>
                  <span class="topic-label" style="margin-bottom:0.15rem;">Content Velocity</span>
                  <h2 class="cf-panel-title">Top Performing Articles &amp; Tags</h2>
                </div>
                <a class="quiet-link" href="{site_prefix}/index.html">Open Editorial Hub →</a>
              </div>
              <ul class="cf-bar-list">
{chr(10).join(top_article_rows_html) if top_article_rows_html else '<li class="cf-bar-row"><div class="cf-bar-content">No verified articles yet.</div></li>'}
              </ul>
              <div class="meta-row" style="margin-top:0.85rem;">
                {tag_pills}
              </div>
            </div>
          </div>
        </section>

{reach_forecast_platforms_html}

        <section class="cf-band" aria-labelledby="channel-verdicts-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.15rem;">30-Day Experiment Attribution</span>
                <h2 id="channel-verdicts-heading" class="cf-panel-title">Channel Readiness &amp; Deterministic Verdicts</h2>
              </div>
              <a class="quiet-link" href="{_nav_href('curriculum')}" data-nav-page="curriculum">Syndicate Curriculum →</a>
            </div>
            <div class="table-scroll" style="margin-top:0.75rem;">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Channel</th>
                    <th scope="col">Assets</th>
                    <th scope="col">Views</th>
                    <th scope="col">Clicks</th>
                    <th scope="col">CTR</th>
                    <th scope="col">Free Kits</th>
                    <th scope="col">Paid Orders</th>
                    <th scope="col">Net USD</th>
                    <th scope="col">Deterministic Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {"".join(channel_verdict_rows)}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </section>"""

    # --- PAGE 3: ACTION DESK ---
    actions_section_html = f"""      <section id="page-actions" class="cf-page-view" data-page-view="actions"{'' if eff_page == 'actions' else ' hidden'}>
{_masthead("actions")}

        <section id="action-desk" class="cf-band" aria-labelledby="action-desk-heading">
          <div class="cf-two-col">
            <div class="cf-panel">
              <div class="cf-panel-head">
                <div>
                  <span class="topic-label" style="margin-bottom:0.15rem;">Interactive Telemetry Desk</span>
                  <h2 id="action-desk-heading" class="cf-panel-title">Medium Publications, Substack &amp; Order Logger</h2>
                  <p class="cf-panel-subtitle">DEV.to, Whop, Patreon, and Substack archive posts sync automatically. Log Medium Partner/Publication views or manual orders below.</p>
                </div>
                <div class="cta-row">
                  <a class="btn" href="{html.escape(config.substack_publication_url or 'https://faultlessai.substack.com', quote=True)}" target="_blank" rel="noopener">Substack Archive ↗</a>
                  <a class="btn" href="{html.escape(data['medium']['reading_list_url'], quote=True)}" target="_blank" rel="noopener">Medium Ordered List ↗</a>
                </div>
              </div>

              <form id="cf-metric-form" class="cf-form-grid" aria-label="Log Channel Views and Medium Publication Status">
                <div class="cf-field">
                  <label for="m-slug">Curriculum Article</label>
                  <select id="m-slug" name="slug" class="cf-select">{"".join(article_options_html)}</select>
                </div>
                <div class="cf-field">
                  <label for="m-channel">Platform</label>
                  <select id="m-channel" name="channel" class="cf-select">
                    <option value="medium">Medium (@nuwansarat)</option>
                    <option value="substack">Substack</option>
                    <option value="canonical_site">Web Hub (whop.site)</option>
                    <option value="pinterest">Pinterest</option>
                    <option value="blogger">Blogger</option>
                    <option value="devto">DEV.to</option>
                    <option value="whop">Whop Forum</option>
                    <option value="patreon">Patreon</option>
                    <option value="x">X (x.com)</option>
                  </select>
                </div>
                <div class="cf-field">
                  <label for="m-views">Total Views / Reads</label>
                  <input id="m-views" name="views" type="number" min="0" placeholder="e.g. 120" class="cf-input" />
                </div>
                <div class="cf-field">
                  <label for="m-clicks">Clicks / Claps</label>
                  <input id="m-clicks" name="clicks" type="number" min="0" placeholder="e.g. 18" class="cf-input" />
                </div>
                <div class="cf-field">
                  <label for="m-pub">Medium Publication (Optional)</label>
                  <input id="m-pub" name="medium_publication" type="text" placeholder="The Repo / Stackademic" class="cf-input" />
                </div>
                <div class="cf-field">
                  <button type="submit" class="btn btn-primary" style="width:100%;">Save Metrics</button>
                </div>
              </form>

              <div style="margin-top:1.2rem;padding-top:1rem;border-top:1px solid var(--border);">
                <h3 style="margin:0;font-family:var(--font-secondary);font-size:1.12rem;font-weight:400;">Log External Storefront Sale / Lead</h3>
                <form id="cf-order-form" class="cf-form-grid" aria-label="Log External Storefront Order">
                  <div class="cf-field">
                    <label for="o-sf">Storefront</label>
                    <select id="o-sf" name="storefront" class="cf-select">
                      <option value="whop">Whop</option>
                      <option value="patreon">Patreon</option>
                      <option value="lemonsqueezy">Lemon Squeezy</option>
                      <option value="gumroad">Gumroad</option>
                    </select>
                  </div>
                  <div class="cf-field">
                    <label for="o-id">Order ID</label>
                    <input id="o-id" name="order_id" type="text" required placeholder="pay_..." class="cf-input" />
                  </div>
                  <div class="cf-field">
                    <label for="o-gross">Gross USD</label>
                    <input id="o-gross" name="gross_usd" type="text" value="6.00" required class="cf-input" />
                  </div>
                  <div class="cf-field">
                    <label for="o-src">UTM Source</label>
                    <input id="o-src" name="utm_source" type="text" value="devto" class="cf-input" />
                  </div>
                  <div class="cf-field">
                    <button type="submit" class="btn btn-primary" style="width:100%;">Record Order</button>
                  </div>
                </form>
                <div class="cta-row" style="margin-top:0.95rem;">
                  {hero_guide_btn}
                  <button type="button" class="btn copy-pack-btn" data-copy-key="patreon_guide" data-label="Copy Patreon Tiers &amp; Shop Setup">Copy Patreon Tiers &amp; Shop Setup</button>
                  <button type="button" class="btn copy-pack-btn" data-copy-key="dual_storefront_guide" data-label="Copy Lemon Squeezy &amp; Gumroad Setup">Copy Lemon Squeezy &amp; Gumroad Setup</button>
                </div>
              </div>
            </div>

            <div class="cf-panel">
              <div class="cf-panel-head">
                <div>
                  <span class="topic-label" style="margin-bottom:0.15rem;">Organic Follower Engine &amp; Cron Ledger</span>
                  <h2 class="cf-panel-title">Daily 60-Min Radar &amp; Automation Runs</h2>
                </div>
                <a class="btn" href="{site_prefix}/radar.html">Open Full 60-Min Radar →</a>
              </div>
              <ul class="cf-bar-list">
{chr(10).join(radar_cards_html) if radar_cards_html else '<li class="cf-bar-row"><div class="cf-bar-content"><span>Run <code>python3 autopilot.py radar</code> to refresh live HN, Reddit &amp; DEV.to developer threads.</span></div></li>'}
              </ul>
              <div class="table-scroll" style="margin-top:0.95rem;">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Run ID</th>
                      <th scope="col">Started (UTC)</th>
                      <th scope="col">Slot</th>
                      <th scope="col">Output</th>
                      <th scope="col">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {"".join(run_rows_html) if run_rows_html else '<tr><td colspan="5">No automation runs recorded yet.</td></tr>'}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </section>
      </section>"""

    # --- PAGE 4: REVENUE & SKUS ---
    revenue_section_html = f"""      <section id="page-revenue" class="cf-page-view" data-page-view="revenue"{'' if eff_page == 'revenue' else ' hidden'}>
{_masthead("revenue")}

        <section class="cf-band" aria-labelledby="daily-budget-ledger-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.15rem;">3:30 PM → 3:30 PM Asia/Colombo · Daily ${tgt_u:.2f} Net + {vt_target:,} Views Target</span>
                <h2 id="daily-budget-ledger-heading" class="cf-panel-title">Daily ${tgt_u:.2f} Net &amp; {vt_target:,}+ Views Ledger (3:30 PM Cycle History)</h2>
                <p class="cf-panel-subtitle">Strict 24-hour window cutoff at 3:30 PM IST tracking both ${tgt_u:.2f}/day net revenue (with cumulative runway carryover) and {vt_target:,}+ daily cross-platform views.</p>
              </div>
              <div class="cta-row">
                <span class="badge {html.escape(ac_cyc['badge_class'], quote=True)} tabular" data-cutoff-epoch-ms="{ac_cyc['cutoff_epoch_ms']}" data-countdown-prefix="Cycle #{ac_cyc['cycle_num']} closes in " data-countdown-suffix=" (3:30 PM IST)">Cycle #{ac_cyc["cycle_num"]} closes in {html.escape(ac_cyc["countdown_hms"])} (3:30 PM IST)</span>
              </div>
            </div>

            <div class="cf-meter-grid">
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge {html.escape(ac_cyc['badge_class'], quote=True)}">CYCLE #{ac_cyc["cycle_num"]} · {html.escape(ac_cyc["verdict"])}</span>
                    <span class="badge tabular">${ac_cyc["net_usd"]:.2f} / ${tgt_u:.2f}</span>
                  </div>
                  <h3>Active 24h Revenue ({html.escape(ac_cyc["window_label"])})</h3>
                  <div class="meter-track" role="progressbar" aria-label="Revenue page active 24h net target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(ac_cyc['progress_pct']))}">
                    <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ac_cyc['progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">{html.escape(active_rem_label)}</p>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge {html.escape(vt_badge, quote=True)}">DAILY VIEWS · {html.escape(vt_verdict)}</span>
                    <span class="badge tabular">{vt_gained:,} / {vt_target:,}</span>
                  </div>
                  <h3>Active 24h Views ({vt_target:,}+ Goal)</h3>
                  <div class="meter-track" role="progressbar" aria-label="Revenue page active 24h daily views progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(vt_pct))}">
                    <div class="meter-fill" style="width:{min(100.0, max(0.0, vt_pct)):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">{html.escape(views_rem_label)}</p>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge badge-verified">CUMULATIVE RUNWAY</span>
                    <span class="badge tabular">{rw_stat["days_funded"]:.2f} Days Funded</span>
                  </div>
                  <h3>Banked Net vs Required (${rw_stat["cumulative_net_usd"]:.2f} / ${rw_stat["required_through_today_usd"]:.2f})</h3>
                  <div class="meter-track" role="progressbar" aria-label="Revenue page cumulative runway progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(rw_stat['progress_pct']))}">
                    <div class="meter-fill" style="width:{min(100.0, max(0.0, float(rw_stat['progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Streak: <strong>{rw_stat["streak_days"]}d</strong> · Balance: <strong>{html.escape(surplus_label)}</strong></p>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge badge-verified">WHOP $10 CASHOUT BRIDGE</span>
                    <span class="badge tabular">${wb_bridge["banked_net_usd"]:.2f} / $10.00</span>
                  </div>
                  <h3>{whop_cashout_days:.1f} Days × ${tgt_u:.2f}/Day → Instant Payoneer Withdrawal</h3>
                  <div class="meter-track" role="progressbar" aria-label="Whop $10 cashout bridge" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(wb_bridge['progress_pct']))}">
                    <div class="meter-fill" style="width:{min(100.0, max(0.0, float(wb_bridge['progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Remaining to $10 Whop minimum payout: <strong>${wb_bridge["remaining_usd"]:.2f} USD</strong></p>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge">SKU → DAILY RUNWAY MULTIPLIER</span>
                    <span class="badge tabular">NET AFTER FEES</span>
                  </div>
                  <h3>1 Checkout Funds Multiple ${tgt_u:.2f} Days</h3>
                  <p class="tabular" style="margin:0;font-size:0.83rem;color:var(--text-muted);line-height:1.55;">
                    <strong>$2 Tip</strong> = $1.59 net (<strong>{tip_days:.2f}d</strong>) ·
                    <strong>$5 Patreon</strong> = $4.35 net (<strong>{pt_days:.2f}d</strong>) ·
                    <strong>$6 Pack</strong> = $5.36 net (<strong>{pack_days:.2f}d</strong>) ·
                    <strong>$14 Kit</strong> = $12.90 net (<strong>{pro_days:.2f}d</strong>) ·
                    <strong>$15 Challenge</strong> = $13.85 net (<strong>{ch_days:.2f}d</strong>)
                  </p>
                </div>
                <div class="cta-row">
                  <a class="btn btn-primary" href="{html.escape(config.impulse_checkout_url, quote=True)}" target="_blank" rel="noopener">$6 Code Pack ↗</a>
                  <a class="btn" href="{html.escape(config.micro_checkout_url, quote=True)}" target="_blank" rel="noopener">$2 Supporter Tip ↗</a>
                </div>
              </div>
            </div>

            <div class="table-scroll" style="margin-top:1.1rem;">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Cycle</th>
                    <th scope="col">24h Window (Asia/Colombo)</th>
                    <th scope="col">Paid Orders</th>
                    <th scope="col">Gross USD</th>
                    <th scope="col">Fees</th>
                    <th scope="col">Net USD</th>
                    <th scope="col">Daily Goal</th>
                    <th scope="col">Runway Balance</th>
                    <th scope="col">Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {"".join(cycle_rows_html)}
                </tbody>
              </table>
            </div>
          </div>
        </section>

{reach_forecast_revenue_html}

        <section class="cf-band" aria-labelledby="scoreboard-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.15rem;">Revenue &amp; Payout Thresholds</span>
                <h2 id="scoreboard-heading" class="cf-panel-title">30-Day Experiment Scoreboard &amp; Payout Unlock Meters</h2>
              </div>
              <div class="cta-row">
                <a class="quiet-link" href="{'/api/insights' if not static_mode else './articles.json'}">Insights JSON</a>
                <a class="quiet-link" href="{'/api/experiment' if not static_mode else './feed.xml'}">30d Report</a>
              </div>
            </div>

            <div class="cf-meter-grid">
{sf1_card_html}
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge badge-verified">STOREFRONT #2 · PATREON ($5/MO TIER &amp; SHOP)</span>
                    <span class="badge tabular">${pt_meter["net_usd"]:.2f} / $25.00</span>
                  </div>
                  <h3>Storefront #2: Patreon ($25 Payoneer) · Patreon Payoneer Unlock Meter</h3>
                  <div class="meter-track" role="progressbar" aria-label="Patreon payout unlock progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(pt_meter['unlock_progress_pct']))}">
                    <div class="meter-fill" style="width:{min(100.0, max(0.0, float(pt_meter['unlock_progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Free followers: <strong>{pt_meter["free_downloads"]}</strong> · Paid members: <strong>{pt_meter["paid_orders"]}</strong> · Remaining: <strong>${pt_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
                </div>
                <div class="cta-row">
                  <a class="btn" href="{html.escape(config.patreon_url or 'https://www.patreon.com/NuwansaraT', quote=True)}" target="_blank" rel="noopener">Patreon Collection ↗</a>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge">LEMON SQUEEZY ($50 WIRE)</span>
                    <span class="badge tabular">${ls_meter["net_usd"]:.2f} / $50.00</span>
                  </div>
                  <h3>Sri Lanka Bank Wire Unlock Meter</h3>
                  <div class="meter-track" role="progressbar" aria-label="Lemon Squeezy payout unlock progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(ls_meter['unlock_progress_pct']))}">
                    <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ls_meter['unlock_progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Paid orders: <strong>{ls_meter["paid_orders"]}</strong> · Remaining: <strong>${ls_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
                </div>
              </div>
              <div class="card">
                <div>
                  <div class="meta-row">
                    <span class="badge">GUMROAD ($100 BANK)</span>
                    <span class="badge tabular">${gr_meter["net_usd"]:.2f} / $100.00</span>
                  </div>
                  <h3>Sri Lanka Local Bank Deposit Meter</h3>
                  <div class="meter-track" role="progressbar" aria-label="Gumroad payout unlock progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(gr_meter['unlock_progress_pct']))}">
                    <div class="meter-fill" style="width:{min(100.0, max(0.0, float(gr_meter['unlock_progress_pct']))):.1f}%;"></div>
                  </div>
                  <p class="tabular" style="margin:0;font-size:0.84rem;color:var(--text-muted);">Free leads: <strong>{gr_meter["free_downloads"]}</strong> · Paid orders: <strong>{gr_meter["paid_orders"]}</strong></p>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section class="cf-band" aria-labelledby="skus-panel-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.15rem;">Digital Product Catalog</span>
                <h2 id="skus-panel-heading" class="cf-panel-title">Verified .zip Product Artifacts ({len(data["products"])} SKUs) &amp; Order Ledger</h2>
              </div>
              <a class="quiet-link" href="{_nav_href('actions')}" data-nav-page="actions">Log External Sale →</a>
            </div>
            <div class="grid-cards">
{chr(10).join(prod_cards_html)}
            </div>
            <div class="table-scroll" style="margin-top:1.15rem;">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Order ID</th>
                    <th scope="col">Storefront</th>
                    <th scope="col">Gross USD</th>
                    <th scope="col">Net USD</th>
                    <th scope="col">UTM Source</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {"".join(order_rows_html) if order_rows_html else '<tr><td colspan="6">No storefront orders or leads logged yet.</td></tr>'}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </section>"""

    # --- PAGE 5: CURRICULUM ---
    curriculum_section_html = f"""      <section id="page-curriculum" class="cf-page-view" data-page-view="curriculum"{'' if eff_page == 'curriculum' else ' hidden'}>
{_masthead("curriculum")}

        <section id="curriculum-ledger" class="cf-band" aria-labelledby="curriculum-ledger-heading">
          <div class="cf-panel">
            <div class="cf-panel-head">
              <div>
                <span class="topic-label" style="margin-bottom:0.15rem;">Strict Ascending Order (Day 01 → Day {kpis["verified_articles"]:02d})</span>
                <h2 id="curriculum-ledger-heading" class="cf-panel-title">Omnichannel Curriculum &amp; 1-Click Syndication Ledger</h2>
              </div>
              <div class="meta-row">
                <span id="cf-ledger-count" class="badge tabular" data-total-count="{len(curriculum_items)}">Showing 1–{shown_initial} of {len(curriculum_items)}</span>
                <span id="cf-ledger-total-badge" class="badge badge-verified tabular">{len(curriculum_items)} Verified Total</span>
              </div>
            </div>

            <div class="cf-ledger-controls">
              <div class="cf-seg-group" role="group" aria-label="Filter Curriculum Articles">
                <button type="button" class="cf-seg-btn is-active" data-ledger-filter="all" aria-pressed="true">All ({len(curriculum_items)})</button>
                <button type="button" class="cf-seg-btn" data-ledger-filter="missing_substack" aria-pressed="false">Pending Substack ({pending_sub_count})</button>
                <button type="button" class="cf-seg-btn" data-ledger-filter="missing_medium" aria-pressed="false">Pending Medium Import ({pending_med_count})</button>
                <button type="button" class="cf-seg-btn" data-ledger-filter="missing_patreon" aria-pressed="false">Pending Patreon Post ({pending_pat_count})</button>
                <button type="button" class="cf-seg-btn" data-ledger-filter="pillar_a" aria-pressed="false">AI Agents ({pillar_counts["pillar_a"]})</button>
                <button type="button" class="cf-seg-btn" data-ledger-filter="pillar_b" aria-pressed="false">SQLite WAL ({pillar_counts["pillar_b"]})</button>
                <button type="button" class="cf-seg-btn" data-ledger-filter="pillar_c" aria-pressed="false">Webhooks &amp; Security ({pillar_counts["pillar_c"]})</button>
              </div>
              <div>
                <label for="cf-ledger-search" class="sr-only">Search curriculum dispatches</label>
                <input id="cf-ledger-search" type="search" class="ed-search-input" placeholder="Search Day 01..{kpis['verified_articles']:02d}, topic, title…" />
              </div>
            </div>

            <div id="cf-ledger-list">
{chr(10).join(ledger_cards_html) if ledger_cards_html else '<p>No articles verified yet. Run <code>python3 autopilot.py run-daily</code>.</p>'}
            </div>

            <div class="cf-pager-bar" aria-label="Curriculum Pagination">
              <span id="cf-pager-info" class="tabular" style="font-size:0.82rem;color:var(--text-muted);">Showing 1–{shown_initial} of {len(curriculum_items)} ordered dispatches</span>
              <div id="cf-pager-btns" class="cf-pager-btns"></div>
            </div>
          </div>
        </section>
      </section>"""

    page_sections_map: dict[str, str] = {
        "overview": overview_section_html,
        "platforms": platforms_section_html,
        "actions": actions_section_html,
        "revenue": revenue_section_html,
        "curriculum": curriculum_section_html,
    }
    if single_page_ssr:
        rendered_views_html = page_sections_map[eff_page]
    else:
        rendered_views_html = "\n\n".join(page_sections_map[p] for p in VALID_DASHBOARD_PAGES)

    raw_page = f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <title>{brand_safe} — {html.escape(page_meta["nav_label"])} · Analytics &amp; Ops</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@500;600;700&amp;family=Gilda+Display&amp;family=Inter:wght@400;500;600&amp;display=swap" rel="stylesheet" />
{style_head_html}
</head>
<body data-router-mode="{router_mode}" data-active-page="{eff_page}" data-brand-title="{brand_safe}">
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <div id="copy-announcer" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></div>

  <header class="site-header">
    <div class="cf-container header-inner">
      <div class="cf-header-left">
        <a class="brand-link" href="{_nav_href('overview')}" data-nav-page="overview">
          <span>{brand_safe}</span>
        </a>
        <span class="cf-divider" aria-hidden="true"></span>
        <span class="cf-subbrand">Analytics &amp; Ops</span>
        <span class="cf-status-pill"><span class="cf-status-dot" aria-hidden="true"></span>{mode_pill_txt}</span>
      </div>

      <nav aria-label="Dashboard pages">
        <ul class="ed-desk-list">
{chr(10).join(nav_items_html)}
        </ul>
      </nav>

      <div class="ed-header-controls">
        <a class="quiet-link" href="https://faultlessai.whop.site/" target="_blank" rel="noopener">Whop Site ↗</a>
        <button type="button" id="sync-all-btn" class="btn btn-primary">Sync All Platforms</button>
        <button type="button" id="theme-toggle" class="btn btn-ghost" aria-pressed="false" aria-label="Switch color theme">Dark</button>
      </div>
    </div>
  </header>

  <main id="main-content" style="padding-bottom:3.5rem;">
    <div class="cf-container">
      <div id="cf-action-status" class="cf-toast-status" role="status" aria-live="polite" style="padding-top:0.5rem;"></div>

{rendered_views_html}
    </div>
  </main>

  <footer class="site-footer">
    <div class="cf-container">
      <div class="footer-colophon">
        <p style="margin:0;"><strong>{brand_safe}</strong> · Day-to-Day Omnichannel Command Center · {html.escape(config.author_name)} ({html.escape(config.timezone)})</p>
        <div class="cta-row">
          <a class="quiet-link" href="{site_prefix}/index.html">Canonical Hub</a>
          <a class="quiet-link" href="{site_prefix}/studio.html">Rich Copy Studio</a>
          <a class="quiet-link" href="{site_prefix}/radar.html">60-Min Radar</a>
          <a class="quiet-link" href="{site_prefix}/feed.xml">Article RSS</a>
          <a class="quiet-link" href="{site_prefix}/substack_feed.xml">Substack RSS</a>
          <a class="quiet-link" href="{site_prefix}/pinterest_feed.xml">Pinterest RSS</a>
        </div>
      </div>
    </div>
  </footer>

  <script id="insights-data" type="application/json">{_safe_json_for_script(embedded_insights)}</script>
  <script id="copy-bundle-data" type="application/json">{_safe_json_for_script(copy_map)}</script>
{script_tail_html}
</body>
</html>
"""
    return _strip_backticks_outside_scripts(raw_page)


def _build_curriculum_ledger_json_payload(insights: Mapping[str, Any]) -> dict[str, Any]:
    """Build compact `site/curriculum_ledger.json` payload (zero `html_body`, full channel/view/pillar metadata)."""
    ledger_articles: list[dict[str, Any]] = []
    for item in (insights.get("timeseries") or {}).get("curriculum") or []:
        d_num = int(item.get("series_day") or 1)
        ledger_articles.append(
            {
                "slug": str(item.get("slug") or ""),
                "series_day": d_num,
                "series_denominator": series_day_denominator(d_num),
                "day_badge": str(item.get("day_badge") or ""),
                "day_label": str(item.get("day_label") or ""),
                "pillar": str(item.get("pillar") or ""),
                "pillar_label": str(item.get("pillar_label") or ""),
                "title": str(item.get("title") or "").replace("`", ""),
                "word_count": int(item.get("word_count") or 0),
                "verify_ms": float(item.get("verify_ms") or 0.0),
                "views": int(item.get("views") or 0),
                "devto_views": int(item.get("devto_views") or 0),
                "devto_reactions": int(item.get("devto_reactions") or 0),
                "devto_comments": int(item.get("devto_comments") or 0),
                "whop_views": int(item.get("whop_views") or 0),
                "clicks": int(item.get("clicks") or 0),
                "engagement": int(item.get("engagement") or 0),
                "created_date": str(item.get("created_date") or ""),
                "canonical_url": str(item.get("canonical_url") or ""),
                "whop_site_url": str(item.get("whop_site_url") or ""),
                "devto_article_id": item.get("devto_article_id"),
                "devto_url": str(item.get("devto_url") or ""),
                "devto_live": item.get("devto_article_id") is not None,
                "whop_post_id": str(item.get("whop_post_id") or ""),
                "whop_live": bool(item.get("whop_post_id")),
                "patreon_post_id": str(item.get("patreon_post_id") or ""),
                "patreon_url": str(item.get("patreon_url") or ""),
                "patreon_live": bool(item.get("patreon_post_id")),
                "medium_url": str(item.get("medium_url") or ""),
                "medium_publication": str(item.get("medium_publication") or ""),
                "medium_status": str(item.get("medium_status") or ""),
                "medium_live": bool(item.get("medium_url") or item.get("medium_post_id")),
                "substack_url": str(item.get("substack_url") or ""),
                "substack_live": bool(item.get("substack_url") or item.get("substack_post_id")),
            }
        )
    return {
        "generated_at": str(insights.get("generated_at") or utc_now_iso()),
        "count": len(ledger_articles),
        "brand_name": str(insights.get("brand_name") or "Faultless AI").replace("`", ""),
        "articles": ledger_articles,
    }


def write_static_dashboard(
    config: AppConfig,
    *,
    db: Optional[PipelineDatabase] = None,
) -> Path:
    """Write `site/curriculum_ledger.json` and all 5 standalone page-wise static `site/dashboard*.html` mirrors."""
    config.site_dir.mkdir(parents=True, exist_ok=True)
    (config.site_dir / "dashboard.css").write_text(DASHBOARD_EXTRA_CSS.strip() + "\n", encoding="utf-8")
    (config.site_dir / "dashboard.js").write_text(DASHBOARD_INTERACTIVE_JS.strip() + "\n", encoding="utf-8")
    eff_db = db or PipelineDatabase(config.db_path)
    insights = build_insights_payload(config, db=eff_db)
    ledger_payload = _build_curriculum_ledger_json_payload(insights)
    (config.site_dir / "curriculum_ledger.json").write_text(
        json.dumps(ledger_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    if isinstance(insights.get("seo_geo"), dict) and isinstance(insights["seo_geo"].get("files"), dict):
        insights["seo_geo"]["files"]["curriculum_ledger_json"] = True
    for page_key, filename in STATIC_DASHBOARD_FILES.items():
        page_path = config.site_dir / filename
        html_text = render_insights_dashboard_html(
            config,
            insights=insights,
            active_page=page_key,
            single_page_ssr=True,
            include_copy_bundles=False,
            static_mode=True,
        )
        page_path.write_text(html_text, encoding="utf-8")
    return config.site_dir / STATIC_DASHBOARD_FILES["overview"]
