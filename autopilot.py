#!/usr/bin/env python3
"""Unified CLI & Localhost Control Center for the Omnichannel Content & Storefront Autopilot."""

from __future__ import annotations

import argparse
import html
import json
import mimetypes
import sys
import threading
import uuid
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

from engine.analytics import sync_all_analytics
from engine.blogger_client import BloggerClient, run_blogger_pkce_loopback
from engine.composer import compose_article, refresh_article_storefront_links
from engine.config import AppConfig, _clean_public_whop_url
from engine.daily_budget import persist_daily_budget_checkpoint
from engine.dashboard import (
    build_insights_payload,
    persist_medium_article_state,
    render_insights_dashboard_html,
    resolve_dashboard_page,
    write_static_dashboard,
)
from engine.db import PipelineDatabase, utc_now_iso
from engine.devto_client import DevtoClient, DevtoPublishError
from engine.experiment import (
    COLOMBO_TZ,
    build_experiment_report,
    colombo_today_iso,
    compute_content_velocity_insights,
    compute_series_day_for_date,
    is_mon_wed_fri,
    render_experiment_markdown,
    write_experiment_artifacts,
)
from engine.exporter import export_article_bundle, load_bundle_texts
from engine.growth_radar import generate_daily_growth_radar
from engine.harvester import harvest_signals
from engine.market_pulse import run_market_seo_pulse
from engine.models import PILLAR_META, SERIES_30D_NAME, VALID_CHANNELS, series_day_denominator
from engine.nasio_client import (
    NasioWebhookError,
    VALID_ORDER_STOREFRONTS,
    build_logged_order,
    export_nasio_daily_pack,
    parse_nasio_webhook_payload,
    verify_nasio_webhook_auth,
    write_nasio_setup_guide,
)
from engine.patreon_client import (
    PatreonApiError,
    PatreonClient,
    export_patreon_bundle,
    generate_patreon_weekly_batch,
    write_patreon_setup_guide,
)
from engine.pinterest_client import PinterestClient
from engine.seo_geo import audit_site_seo_geo, submit_indexnow
from engine.site_builder import SITE_STYLESHEET, build_static_site, refresh_site_scoreboard
from engine.storefronts import StorefrontApiError, sync_storefronts
from engine.trend_research import research_market_trends
from engine.verifier import verify_article
from engine.whop_client import (
    DEFAULT_WHOP_COMPANY_ID,
    WhopApiError,
    WhopClient,
    WhopWebhookError,
    export_whop_daily_pack,
    ingest_whop_webhook_order,
    parse_whop_webhook_payload,
    verify_whop_webhook_auth,
    write_whop_setup_guide,
)
from products.builder import build_all_products, load_catalog

PILLAR_CLI_MAP = {
    "a": "pillar_a",
    "pillar_a": "pillar_a",
    "b": "pillar_b",
    "pillar_b": "pillar_b",
    "c": "pillar_c",
    "pillar_c": "pillar_c",
}


def _safe_json_for_html_script(obj: Any) -> str:
    """Serialize JSON safely for embedding inside `<script type="application/json">`."""
    raw = json.dumps(obj)
    return raw.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def _load_or_build_products(config: AppConfig, *, force_rebuild: bool = False) -> dict[str, Any]:
    manifest_file = config.dist_dir / "manifest.json"
    storefront_copy_file = config.exports_dir / "storefront" / "kofi_profile_and_shop_copy.md"
    dual_setup_file = config.exports_dir / "storefront" / "lemonsqueezy_and_gumroad_setup.md"
    whop_setup_file = config.exports_dir / "storefront" / "whop_setup_and_challenge_guide.md"
    nasio_setup_file = config.exports_dir / "storefront" / "nasio_setup_and_challenge_guide.md"
    catalog = load_catalog(config.project_root)
    expected_count = len(catalog.get("products", []))
    if not force_rebuild and manifest_file.is_file():
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        products = data.get("products", [])
        if len(products) == expected_count and all(
            (config.dist_dir / str(p["zip_filename"])).is_file() for p in products
        ):
            from products.builder import (
                BuiltProductArtifact,
                _render_dual_storefront_setup,
                _render_nasio_setup_and_challenge_guide,
                _render_storefront_copy,
                _render_whop_setup_and_challenge_guide,
            )

            normalized_products = [
                {**p, "zip_path": str(config.dist_dir / str(p["zip_filename"]))}
                for p in products
            ]
            storefront_copy_file.parent.mkdir(parents=True, exist_ok=True)
            arts = [BuiltProductArtifact(**np) for np in normalized_products]
            whop_setup_file.write_text(
                _render_whop_setup_and_challenge_guide(
                    catalog,
                    arts,
                    whop_company_id=config.whop_company_id or DEFAULT_WHOP_COMPANY_ID,
                    whop_store_url=config.whop_store_url,
                    patreon_url=config.patreon_url,
                ),
                encoding="utf-8",
            )
            if not (
                storefront_copy_file.is_file()
                and dual_setup_file.is_file()
                and nasio_setup_file.is_file()
            ):
                if not storefront_copy_file.is_file():
                    storefront_copy_file.write_text(
                        _render_storefront_copy(
                            catalog,
                            arts,
                            kofi_profile_url=config.kofi_profile_url,
                            primary_store_url=config.primary_store_url,
                            mirror_store_url=config.mirror_store_url,
                        ),
                        encoding="utf-8",
                    )
                if not dual_setup_file.is_file():
                    dual_setup_file.write_text(
                        _render_dual_storefront_setup(
                            catalog,
                            arts,
                            lemonsqueezy_store_url=config.lemonsqueezy_store_url,
                            gumroad_store_url=config.gumroad_store_url,
                        ),
                        encoding="utf-8",
                    )
                if not nasio_setup_file.is_file():
                    nasio_setup_file.write_text(
                        _render_nasio_setup_and_challenge_guide(
                            catalog,
                            arts,
                            nasio_store_url=config.nasio_store_url,
                            patreon_url=config.patreon_url,
                        ),
                        encoding="utf-8",
                    )
            return {
                "manifest_path": str(manifest_file),
                "storefront_copy_path": str(storefront_copy_file),
                "dual_storefront_setup_path": str(dual_setup_file),
                "whop_setup_path": str(whop_setup_file),
                "nasio_setup_path": str(nasio_setup_file),
                "products": normalized_products,
            }
    return build_all_products(
        config.project_root,
        kofi_profile_url=config.kofi_profile_url,
        primary_store_url=config.primary_store_url,
        mirror_store_url=config.mirror_store_url,
        lemonsqueezy_store_url=config.lemonsqueezy_store_url,
        gumroad_store_url=config.gumroad_store_url,
        whop_company_id=config.whop_company_id or DEFAULT_WHOP_COMPANY_ID,
        whop_store_url=config.whop_store_url,
        whop_affiliate_handle=config.whop_affiliate_handle,
        nasio_store_url=config.nasio_store_url,
        patreon_url=config.patreon_url,
    )


def cmd_build_products(config: AppConfig, *, as_json: bool = False) -> dict[str, Any]:
    result = _load_or_build_products(config, force_rebuild=True)
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Built {len(result['products'])} verified .zip toolkits:")
        for p in result["products"]:
            print(
                f"  - {p['zip_filename']} ({p['size_bytes']:,} bytes | SHA-256: {p['sha256'][:16]}...)"
            )
        print(f"Whop Challenge & API setup ready at: {result['whop_setup_path']}")
        print(f"Dual Storefront setup ready at     : {result['dual_storefront_setup_path']}")
        print(f"Storefront copy ready at           : {result['storefront_copy_path']}")
    return result


def cmd_run_pipeline(
    config: AppConfig,
    *,
    limit: int = 3,
    pillar: Optional[str] = None,
    push_draft: bool = False,
    offline: bool = False,
    as_json: bool = False,
) -> dict[str, Any]:
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    started_at = utc_now_iso()
    db = PipelineDatabase(config.db_path)

    product_info = _load_or_build_products(config, force_rebuild=False)
    discovered = harvest_signals(offline=offline)
    if offline:
        newly_inserted = db.upsert_signals(discovered)
    else:
        vel_pre = compute_content_velocity_insights(db)
        low_tags = tuple(vel_pre.get("underperforming_tags") or ("fintech",))
        boost_stats = db.boost_or_upsert_trending_signals(discovered, demote_low_ctr_tags=low_tags)
        newly_inserted = int(boost_stats["inserted"])

    pillar_code = PILLAR_CLI_MAP.get(pillar.lower()) if pillar else None
    candidates = db.select_unused_signals(
        limit=max(0, limit),
        pillar_filter=pillar_code,
        prefer_trending=not offline,
    )

    devto = DevtoClient(config)
    processed_articles: list[dict[str, Any]] = []
    verified_count = 0
    staged_count = 0

    for sig in candidates:
        day_num = db.next_series_day()
        draft_record = compose_article(sig, config, series_day=day_num)
        verified_record, report = verify_article(draft_record, config=config)
        saved = db.save_article(verified_record)
        db.mark_signal_used(sig.fingerprint)

        entry: dict[str, Any] = {
            "slug": saved.slug,
            "series_day": saved.series_day,
            "pillar": saved.pillar,
            "scheduled_slot": saved.scheduled_slot,
            "title": saved.title,
            "status": saved.status,
            "word_count": saved.word_count,
            "verification": report.to_dict(),
        }

        if report.passed:
            verified_count += 1
            series_so_far = db.list_articles(verified_only=True)
            bundle_paths = export_article_bundle(saved, config, series_articles=series_so_far)
            entry["exports"] = bundle_paths

            if push_draft:
                push_res = devto.stage_or_publish(saved)
                saved = db.save_article(saved)
                entry["devto"] = push_res
                if push_res.get("status") in {"staged_draft", "published_live"}:
                    staged_count += 1
        processed_articles.append(entry)

    all_verified = db.list_articles(verified_only=True)
    # Re-export Blogger series index so earlier days link to newly added days cleanly
    for art in all_verified:
        BloggerClient(config).export_artifacts(art, series_articles=all_verified)

    exp_artifacts = write_experiment_artifacts(db, config)
    site_summary = build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )

    finished_at = utc_now_iso()
    summary: dict[str, Any] = {
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "signals_harvested": len(discovered),
        "signals_newly_inserted": newly_inserted,
        "articles_processed": processed_articles,
        "articles_verified_this_run": verified_count,
        "total_verified_articles_on_site": len(all_verified),
        "site": site_summary,
        "experiment_report_json": exp_artifacts["json_path"],
        "products": product_info["products"],
    }
    db.record_publish_run(
        run_id=run_id,
        started_at=started_at,
        finished_at=finished_at,
        mode=config.publish_mode if push_draft else "local_verify",
        articles_verified=verified_count,
        articles_staged=staged_count,
        status="ok",
        details={"articles": [a["slug"] for a in processed_articles]},
    )

    if as_json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"[{run_id}] Verified {verified_count}/{len(processed_articles)} new tutorials "
            f"({len(all_verified)} total live on static canonical hub)."
        )
        for item in processed_articles:
            devto_state = item.get("devto", {}).get("status", "local_bundle_ready")
            item_day = int(item.get("series_day") or 1)
            item_denom = series_day_denominator(item_day)
            print(
                f"  - [Day {item['series_day']}/{item_denom} | {item['status']}] {item['slug']} ({item['word_count']} words | dev.to: {devto_state})"
            )
        print(f"Static site built at: {site_summary['index_html']}")
    return summary


def _parse_iso_utc(raw_iso: str) -> Optional[datetime]:
    val = (raw_iso or "").strip()
    if not val:
        return None
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def cmd_run_daily(
    config: AppConfig,
    *,
    date_str: Optional[str] = None,
    offline: bool = False,
    force_devto: bool = False,
    advance_series: bool = False,
    max_new_articles: int = 1,
    slot_cooldown_minutes: int = 90,
    clamp_30d: Optional[bool] = None,
    once_per_day: bool = False,
    as_json: bool = False,
) -> dict[str, Any]:
    """Execute daily/multi-slot omnichannel publishing (up to 3 new verified [Day NN] articles/day)."""
    run_id = f"daily_{uuid.uuid4().hex[:12]}"
    started_at = utc_now_iso()
    effective_date = (date_str or colombo_today_iso()).strip()
    clamped_max_new = max(1, min(3, int(max_new_articles)))
    use_advance = bool(advance_series) or clamped_max_new > 1
    eff_clamp = (not use_advance) if clamp_30d is None else bool(clamp_30d)
    day_num = compute_series_day_for_date(
        effective_date,
        config.experiment_start_date,
        clamp_30d=eff_clamp,
    )

    db = PipelineDatabase(config.db_path)
    if once_per_day:
        existing_today: Any = None
        for art in db.list_articles(verified_only=False):
            dt_utc = _parse_iso_utc(art.created_at)
            if dt_utc is None:
                continue
            if dt_utc.astimezone(COLOMBO_TZ).strftime("%Y-%m-%d") == effective_date:
                existing_today = art
        if existing_today is not None:
            existing_day = int(existing_today.series_day or day_num)
            denom_out = series_day_denominator(existing_day)
            skip_msg = (
                f"Skipped --once-per-day: article '{existing_today.slug}' already created on "
                f"{effective_date} (Asia/Colombo)"
            )
            skipped_channel: dict[str, Any] = {
                "status": "skipped_once_per_day",
                "reason": skip_msg,
            }
            finished_at = utc_now_iso()
            db.record_publish_run(
                run_id=run_id,
                started_at=started_at,
                finished_at=finished_at,
                mode=f"daily:{effective_date}:once_per_day_skip",
                articles_verified=0,
                articles_staged=0,
                status="ok",
                details={
                    "date": effective_date,
                    "series_day": existing_day,
                    "existing_article_slug": existing_today.slug,
                    "once_per_day_skipped": True,
                    "skipped_reason": skip_msg,
                },
            )
            skip_result: dict[str, Any] = {
                "run_id": run_id,
                "date": effective_date,
                "series_day": existing_day,
                "series_denominator": denom_out,
                "composed_fresh": False,
                "slot_dedup_reused": False,
                "once_per_day_skipped": True,
                "existing_article_slug": existing_today.slug,
                "skipped_reason": skip_msg,
                "articles_batch": [],
                "article": None,
                "blogger": dict(skipped_channel),
                "patreon": dict(skipped_channel),
                "whop": dict(skipped_channel),
                "nasio": dict(skipped_channel),
                "pinterest": dict(skipped_channel),
                "devto": dict(skipped_channel),
            }
            if as_json:
                print(json.dumps(skip_result, indent=2))
            else:
                print(f"[{run_id}] {skip_msg}")
            return skip_result
    product_info = _load_or_build_products(config, force_rebuild=False)
    discovered = harvest_signals(offline=offline)
    if offline:
        db.upsert_signals(discovered)
    else:
        vel_pre = compute_content_velocity_insights(db, as_of=effective_date)
        low_tags = tuple(vel_pre.get("underperforming_tags") or ("fintech",))
        db.boost_or_upsert_trending_signals(discovered, demote_low_ctr_tags=low_tags)

    target_articles: list[Any] = []
    composed_fresh = False
    slot_dedup_reused = False
    first_new_series_day: Optional[int] = None

    if not use_advance:
        saved_single = db.get_article_by_series_day(day_num)
        if saved_single is None:
            candidates = db.select_unused_signals(limit=1, prefer_trending=not offline)
            if candidates:
                sig = candidates[0]
                draft_record = compose_article(sig, config, series_day=day_num)
                verified_record, _ = verify_article(draft_record, config=config)
                saved_single = db.save_article(verified_record)
                db.mark_signal_used(sig.fingerprint)
                composed_fresh = True
                first_new_series_day = day_num
        elif refresh_article_storefront_links(saved_single, config):
            saved_single = db.save_article(saved_single)
        if saved_single is not None:
            target_articles.append(saved_single)
    else:
        existing_ordered = sorted(
            db.list_articles(verified_only=False),
            key=lambda a: (int(a.series_day or 0), a.slug),
        )
        if clamped_max_new == 1 and slot_cooldown_minutes > 0 and existing_ordered:
            latest_art = existing_ordered[-1]
            latest_dt = _parse_iso_utc(latest_art.created_at)
            now_dt = datetime.now(timezone.utc)
            if latest_dt is not None and (now_dt - latest_dt).total_seconds() < (slot_cooldown_minutes * 60):
                if refresh_article_storefront_links(latest_art, config):
                    latest_art = db.save_article(latest_art)
                target_articles.append(latest_art)
                day_num = int(latest_art.series_day or day_num)
                slot_dedup_reused = True

        if not slot_dedup_reused:
            for _ in range(clamped_max_new):
                next_day = db.next_series_day()
                candidates = db.select_unused_signals(limit=1, prefer_trending=not offline)
                if not candidates:
                    break
                sig = candidates[0]
                draft_record = compose_article(sig, config, series_day=next_day)
                verified_record, _ = verify_article(draft_record, config=config)
                saved_item = db.save_article(verified_record)
                db.mark_signal_used(sig.fingerprint)
                target_articles.append(saved_item)
                day_num = next_day
                if verified_record.status != "verification_failed":
                    composed_fresh = True
                    if first_new_series_day is None:
                        first_new_series_day = next_day
                else:
                    break

    blogger_res: dict[str, Any] = {"status": "no_article_available"}
    patreon_res: dict[str, Any] = {"status": "no_article_available"}
    whop_res: dict[str, Any] = {"status": "no_article_available"}
    nasio_res: dict[str, Any] = {"status": "no_article_available"}
    pinterest_res: dict[str, Any] = {"status": "no_article_available"}
    devto_res: dict[str, Any] = {"status": "no_article_available"}
    articles_batch: list[dict[str, Any]] = []
    live_devto_posts_created = 0
    saved = target_articles[-1] if target_articles else None

    for t_idx, cur_art in enumerate(target_articles):
        b_res: dict[str, Any] = {"status": "no_article_available"}
        pt_res: dict[str, Any] = {"status": "no_article_available"}
        w_res: dict[str, Any] = {"status": "no_article_available"}
        n_res: dict[str, Any] = {"status": "no_article_available"}
        pin_res: dict[str, Any] = {"status": "no_article_available"}
        d_res: dict[str, Any] = {"status": "no_article_available"}
        bundle_res: dict[str, str] = {}

        if cur_art.status in {"code_verified", "staged_draft", "published_live"}:
            all_verified_pre = db.list_articles(verified_only=True)
            blogger_client = BloggerClient(config)
            if offline and blogger_client.has_live_credentials():
                _, b_html, b_json = blogger_client.export_artifacts(cur_art, series_articles=all_verified_pre)
                b_res = {"status": "dry_run", "html_path": str(b_html), "payload_path": str(b_json)}
            else:
                b_res = blogger_client.stage_or_publish(cur_art, series_articles=all_verified_pre)
            cur_art = db.save_article(cur_art)

            patreon_client = PatreonClient(config)
            if offline:
                pt_paths = export_patreon_bundle(cur_art, config, series_articles=all_verified_pre)
                write_patreon_setup_guide(config)
                pt_res = {
                    "status": "pack_ready",
                    "reason": "Offline mode: exported Public & Paid/Shop Markdown packs locally.",
                    **pt_paths,
                }
            else:
                pt_res = patreon_client.package_and_reconcile(
                    cur_art,
                    db=db,
                    series_articles=all_verified_pre,
                )
            cur_art = db.save_article(cur_art)

            whop_client = WhopClient(config)
            try:
                w_res = whop_client.publish_daily_post(
                    cur_art,
                    db=db,
                    series_articles=all_verified_pre,
                    offline=offline,
                )
            except (WhopApiError, OSError) as whop_exc:
                whop_paths = export_whop_daily_pack(cur_art, config, series_articles=all_verified_pre)
                whop_guide = write_whop_setup_guide(config)
                w_res = {
                    "status": "pack_ready",
                    "api_sync_mode": "error_fallback",
                    "error": str(whop_exc),
                    "setup_guide": str(whop_guide),
                    **whop_paths,
                }
            cur_art = db.save_article(cur_art)

            if config.is_legacy_nasio_mode:
                nasio_paths = export_nasio_daily_pack(cur_art, config, series_articles=all_verified_pre)
                nasio_guide = write_nasio_setup_guide(config)
                n_res = {
                    "status": "pack_ready",
                    "setup_guide": str(nasio_guide),
                    **nasio_paths,
                }
            else:
                n_res = {"status": "superseded_by_whop"}

            pinterest_client = PinterestClient(config)
            if offline and pinterest_client.has_live_credentials():
                dry_pin_cfg = AppConfig(**{**config.__dict__, "pinterest_access_token": ""})
                pin_res = PinterestClient(dry_pin_cfg).render_and_publish(cur_art)
            else:
                pin_res = pinterest_client.render_and_publish(cur_art)
            cur_art = db.save_article(cur_art)

            all_verified_cur = db.list_articles(verified_only=True)
            bundle_res = export_article_bundle(cur_art, config, series_articles=all_verified_cur)

            if force_devto or is_mon_wed_fri(effective_date):
                if offline and config.devto_api_key:
                    dry_devto_cfg = AppConfig(**{**config.__dict__, "devto_api_key": ""})
                    d_res = DevtoClient(dry_devto_cfg).stage_or_publish(cur_art, series_articles=all_verified_cur)
                else:
                    if live_devto_posts_created > 0 and config.devto_api_key and cur_art.devto_article_id is None:
                        import time as _time
                        _time.sleep(35.0)
                    try:
                        d_res = DevtoClient(config).stage_or_publish(cur_art, series_articles=all_verified_cur)
                        if d_res.get("operation") == "created":
                            live_devto_posts_created += 1
                    except (DevtoPublishError, OSError) as d_exc:
                        d_res = {"status": "network_deferred" if isinstance(d_exc, OSError) else "rate_limited_deferred", "error": str(d_exc)}
                cur_art = db.save_article(cur_art)
            elif not offline and config.devto_api_key and cur_art.devto_article_id is None:
                if live_devto_posts_created > 0:
                    import time as _time
                    _time.sleep(35.0)
                try:
                    d_res = DevtoClient(config).stage_or_publish(cur_art, series_articles=all_verified_cur)
                    if d_res.get("operation") == "created":
                        live_devto_posts_created += 1
                except (DevtoPublishError, OSError) as d_exc:
                    d_res = {"status": "network_deferred" if isinstance(d_exc, OSError) else "rate_limited_deferred", "error": str(d_exc)}
                cur_art = db.save_article(cur_art)
            else:
                d_res = {
                    "status": "skipped_non_mwf_cadence",
                    "reason": f"{effective_date} is outside Mon/Wed/Fri DEV.to cadence (pass --force-devto to override).",
                }

        saved = cur_art
        day_num = int(cur_art.series_day or day_num)
        blogger_res, patreon_res, whop_res, nasio_res, pinterest_res, devto_res = (
            b_res,
            pt_res,
            w_res,
            n_res,
            pin_res,
            d_res,
        )
        articles_batch.append(
            {
                "series_day": int(cur_art.series_day or day_num),
                "series_denominator": series_day_denominator(int(cur_art.series_day or day_num)),
                "slug": cur_art.slug,
                "title": cur_art.title,
                "status": cur_art.status,
                "word_count": cur_art.word_count,
                "whop_status": w_res.get("status"),
                "devto_status": d_res.get("status"),
                "devto_url": cur_art.devto_url,
                "listing_packets_json": bundle_res.get("listing_packets_json", ""),
                "listing_packets_md": bundle_res.get("listing_packets_md", ""),
            }
        )

    # Maximize safe daily DEV.to velocity in STRICT ASCENDING `series_day` order (Day 01 -> Day N)
    if not offline and config.devto_api_key and live_devto_posts_created < 3:
        ordered_verified = sorted(
            db.list_articles(verified_only=True),
            key=lambda a: (int(a.series_day or 999), a.slug),
        )
        processed_slugs = {a["slug"] for a in articles_batch}
        backlog_candidates = [
            a
            for a in ordered_verified
            if a.devto_article_id is None and a.slug not in processed_slugs
        ]
        remaining_slots = max(0, 3 - live_devto_posts_created)
        for catchup_art in backlog_candidates[:remaining_slots]:
            try:
                if live_devto_posts_created > 0:
                    import time as _time
                    _time.sleep(35.0)
                c_res = DevtoClient(config).stage_or_publish(catchup_art, series_articles=ordered_verified)
                if c_res.get("operation") == "created":
                    live_devto_posts_created += 1
                db.save_article(catchup_art)
            except (DevtoPublishError, OSError):
                break

    # Incrementally refresh ONLY Day 01 (anchor) + immediate predecessor on DEV.to & Pinned Master Index on Whop
    if not offline and composed_fresh:
        ordered_after = sorted(
            db.list_articles(verified_only=True),
            key=lambda a: (int(a.series_day or 999), a.slug),
        )
        if config.devto_api_key and live_devto_posts_created > 0 and first_new_series_day is not None:
            refresh_days = {1, max(1, first_new_series_day - 1)}
            for ref_art in ordered_after:
                if int(ref_art.series_day or 0) in refresh_days and ref_art.devto_article_id is not None:
                    try:
                        import time as _time
                        _time.sleep(4.0)
                        DevtoClient(config).stage_or_publish(ref_art, series_articles=ordered_after)
                        db.save_article(ref_art)
                    except (DevtoPublishError, OSError):
                        pass
        whop_live = WhopClient(config)
        if whop_live.has_live_credentials():
            try:
                whop_live.ensure_pinned_showcase_post(
                    series_articles=ordered_after,
                    force_update=True,
                )
            except (WhopApiError, OSError):
                pass

    if offline:
        store_sync_res = {
            "synced_at": utc_now_iso(),
            "whop": {
                "status": "dry_run",
                "company_id": config.whop_company_id,
                "payments_synced": 0,
                "memberships_synced": 0,
                "orders_synced": 0,
            },
            "gumroad": {"status": "dry_run", "products_count": 0, "orders_synced": 0, "drafts_created": []},
            "lemonsqueezy": {"status": "dry_run", "products_count": 0, "orders_synced": 0},
            "patreon": {"status": "dry_run", "campaign_id": config.patreon_campaign_id, "orders_synced": 0},
        }
        analytics_sync_res: dict[str, Any] = {
            "synced_at": utc_now_iso(),
            "whop": {"status": "dry_run", "posts_matched": 0, "views_total": 0},
            "devto": {"status": "dry_run", "articles_matched": 0, "views_total": 0},
            "patreon": {"status": "dry_run", "posts_matched": 0, "views_total": 0},
            "order_click_floors_applied": 0,
        }
    else:
        try:
            store_sync_res = sync_storefronts(config, db)
        except (WhopApiError, PatreonApiError, StorefrontApiError, OSError) as sync_exc:
            store_sync_res = {
                "synced_at": utc_now_iso(),
                "error": str(sync_exc),
                "whop": {"status": "error", "orders_synced": 0},
                "gumroad": {"status": "error", "orders_synced": 0},
                "lemonsqueezy": {"status": "error", "orders_synced": 0},
                "patreon": {"status": "error", "orders_synced": 0},
            }
        analytics_sync_res = sync_all_analytics(config, db)
    all_verified = db.list_articles(verified_only=True)
    for art in all_verified:
        BloggerClient(config).export_artifacts(art, series_articles=all_verified)
        if not config.is_legacy_nasio_mode:
            export_whop_daily_pack(art, config, series_articles=all_verified)

    exp_artifacts = write_experiment_artifacts(db, config, as_of=effective_date)
    site_summary = build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    indexnow_urls = [
        a.canonical_url for a in target_articles if getattr(a, "canonical_url", "")
    ]
    indexnow_urls.append(f"{config.canonical_base_url.rstrip('/')}/")
    indexnow_res = submit_indexnow(
        indexnow_urls,
        config.canonical_base_url,
        offline=offline,
        site_dir=config.site_dir,
    )
    budget_res = persist_daily_budget_checkpoint(db, config)
    trend_signals_count = sum(
        1 for s in discovered if getattr(s, "source", "") != "deterministic_seed"
    )
    radar_summary = generate_daily_growth_radar(
        db,
        config,
        as_of_date=effective_date,
        offline=offline,
    )

    finished_at = utc_now_iso()
    staged_n = int(
        sum(
            1
            for r in (blogger_res, patreon_res, whop_res, pinterest_res, devto_res)
            if r.get("status") in {"staged_draft", "published_live", "staged_pack_synced"}
        )
    )
    verified_batch_n = sum(1 for a in articles_batch if a.get("status") != "verification_failed")
    db.record_publish_run(
        run_id=run_id,
        started_at=started_at,
        finished_at=finished_at,
        mode=f"daily:{effective_date}",
        articles_verified=verified_batch_n,
        articles_staged=staged_n,
        status="ok" if (saved is None or saved.status != "verification_failed") else "verification_failed",
        details={
            "date": effective_date,
            "series_day": day_num,
            "slug": saved.slug if saved else None,
            "composed_fresh": composed_fresh,
            "slot_dedup_reused": slot_dedup_reused,
            "articles_batch_count": len(articles_batch),
        },
    )

    denom_out = series_day_denominator(day_num)
    result = {
        "run_id": run_id,
        "date": effective_date,
        "series_day": day_num,
        "series_denominator": denom_out,
        "composed_fresh": composed_fresh,
        "slot_dedup_reused": slot_dedup_reused,
        "once_per_day_skipped": False,
        "articles_batch": articles_batch,
        "article": {
            "slug": saved.slug,
            "title": saved.title,
            "status": saved.status,
            "word_count": saved.word_count,
        }
        if saved
        else None,
        "blogger": blogger_res,
        "patreon": patreon_res,
        "whop": whop_res,
        "nasio": nasio_res,
        "pinterest": pinterest_res,
        "devto": devto_res,
        "storefronts": store_sync_res,
        "analytics": analytics_sync_res,
        "site": site_summary,
        "indexnow": indexnow_res,
        "daily_budget": {
            "target_usd": budget_res["target_usd"],
            "active_cycle": budget_res["active_cycle"],
            "runway": budget_res["runway"],
            "state_path": budget_res["state_path"],
            "export_path": budget_res["export_path"],
        },
        "trend_signals_count": trend_signals_count,
        "radar": radar_summary,
        "experiment_report_json": exp_artifacts["json_path"],
        "experiment_report_md": exp_artifacts["markdown_path"],
    }
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        slug_lbl = saved.slug if saved else "none"
        print(f"[{run_id}] Day {day_num}/{denom_out} ({effective_date}) -> {slug_lbl} (batch={len(articles_batch)})")
        print(f"  - Blogger   : {blogger_res.get('status')}")
        print(f"  - Patreon   : {patreon_res.get('status')}")
        print(f"  - Whop      : {whop_res.get('status')} ({whop_res.get('whop_daily_pack', '')})")
        print(f"  - DEV.to    : {devto_res.get('status')}")
        print(f"  - 30d Report: {exp_artifacts['markdown_path']}")
    return result


def cmd_batch_patreon(
    config: AppConfig,
    *,
    start_date: Optional[str] = None,
    days: int = 7,
    offline: bool = False,
    clamp_30d: bool = True,
    as_json: bool = False,
) -> dict[str, Any]:
    """Generate a 7-day verified Patreon Public + Paid/Shop queue pack + attachment manifest."""
    eff_start = (start_date or colombo_today_iso()).strip()
    product_info = _load_or_build_products(config, force_rebuild=False)
    batch_res = generate_patreon_weekly_batch(
        config,
        start_date=eff_start,
        days=days,
        offline=offline,
        clamp_30d=clamp_30d,
    )
    db = PipelineDatabase(config.db_path)
    all_verified = db.list_articles(verified_only=True)
    for art in all_verified:
        export_article_bundle(art, config, series_articles=all_verified)
    exp_artifacts = write_experiment_artifacts(db, config)
    build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    if as_json:
        print(json.dumps(batch_res, indent=2))
    else:
        print(
            f"Generated {batch_res['days']}-day Patreon Scheduler Batch ({batch_res['start_date']} -> {batch_res['end_date']}):"
        )
        for item in batch_res["items"]:
            item_day = int(item["series_day"])
            item_denom = item.get("series_denominator") or series_day_denominator(item_day)
            print(
                f"  - [Day {item['series_day']}/{item_denom} | {item['date']}] {item['slug']} -> {Path(item['public_markdown_path']).name}"
            )
        print(f"Batch manifest ready at: {batch_res['manifest_path']}")
    return batch_res


def cmd_log_order(
    config: AppConfig,
    *,
    storefront: str,
    order_id: str,
    gross_usd: float | str,
    fee_usd: Optional[float | str] = None,
    utm_source: str = "",
    utm_medium: str = "manual_log",
    utm_campaign: str = "30d_exp_2026_11",
    sku: str = "",
    slug: str = "",
    product_name: str = "",
    refunded: bool = False,
    as_json: bool = False,
) -> dict[str, Any]:
    """Record a Nas.io, Patreon, Lemon Squeezy, or Gumroad sale/free lead into `state/pipeline.db`."""
    order = build_logged_order(
        storefront=storefront,
        order_id=order_id,
        gross_usd=gross_usd,
        fee_usd=fee_usd,
        utm_source=utm_source,
        utm_medium=utm_medium,
        utm_campaign=utm_campaign,
        sku=sku,
        slug=slug,
        product_name=product_name,
        refunded=refunded,
    )
    db = PipelineDatabase(config.db_path)
    db.upsert_store_orders([order])
    db.record_metric_snapshot(snapshot_date=colombo_today_iso())
    exp_artifacts = write_experiment_artifacts(db, config)
    product_info = _load_or_build_products(config, force_rebuild=False)
    all_verified = db.list_articles(verified_only=True)
    build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    meter = exp_artifacts["report"]["storefronts"][order.storefront]
    out = {
        "order": order.to_dict(),
        "storefront_meter": meter,
        "totals": exp_artifacts["report"]["totals"],
        "experiment_report_json": exp_artifacts["json_path"],
    }
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(
            f"Logged {order.storefront} order '{order.order_id}' (${order.net_cents / 100.0:.2f} net USD | "
            f"meter: ${meter['net_usd']:.2f}/${meter['threshold_usd']:.2f} USD · {meter['unlock_progress_pct']}%)"
        )
    return out


def cmd_setup_whop(
    config: AppConfig,
    *,
    as_json: bool = False,
) -> dict[str, Any]:
    """Idempotently provision/verify all 3 catalog SKUs, plans, pinned showcase & experiences on Whop API v1."""
    product_info = _load_or_build_products(config, force_rebuild=False)
    catalog = load_catalog(config.project_root)
    whop = WhopClient(config)
    prov_res = whop.ensure_catalog_products(catalog)

    eff_cfg = config
    if prov_res.get("status") == "provisioned" and config.whop_store_url:
        free_u = config.whop_free_checkout_url
        imp_u = config.whop_impulse_checkout_url
        paid_u = config.whop_paid_checkout_url
        chal_u = config.whop_challenge_checkout_url
        for item in prov_res.get("products_provisioned") or []:
            sku = str(item.get("sku") or "").strip()
            c_url = _clean_public_whop_url(str(item.get("checkout_url") or ""))
            p_url = _clean_public_whop_url(str(item.get("product_url") or ""))
            if sku == "free-idempotent-cron-mini-kit" and not free_u:
                free_u = c_url or p_url
            elif sku == "complete-18day-python-reliability-code-pack" and not imp_u:
                imp_u = c_url or p_url
            elif sku == "production-agent-automation-kit" and not paid_u:
                paid_u = p_url or c_url
            elif sku == "nasio-7day-ai-automation-challenge-pack" and not chal_u:
                chal_u = p_url or c_url
        if (free_u, imp_u, paid_u, chal_u) != (
            config.whop_free_checkout_url,
            config.whop_impulse_checkout_url,
            config.whop_paid_checkout_url,
            config.whop_challenge_checkout_url,
        ):
            eff_cfg = AppConfig(
                **{
                    **config.__dict__,
                    "whop_free_checkout_url": free_u,
                    "whop_impulse_checkout_url": imp_u,
                    "whop_paid_checkout_url": paid_u,
                    "whop_challenge_checkout_url": chal_u,
                }
            )

    db = PipelineDatabase(eff_cfg.db_path)
    all_verified = db.list_articles(verified_only=True)
    pinned_res: dict[str, Any] = {"status": "dry_run", "operation": "skipped_no_credentials"}
    affiliate_post_res: dict[str, Any] = {"status": "dry_run", "operation": "skipped_no_credentials"}
    supporter_tip_res: dict[str, Any] = {"status": "dry_run", "operation": "skipped_no_credentials"}
    if whop.has_live_credentials():
        eff_whop = WhopClient(eff_cfg)
        try:
            supporter_tip_res = eff_whop.ensure_supporter_tip_plan()
            tip_url = _clean_public_whop_url(str(supporter_tip_res.get("checkout_url") or ""))
            if tip_url and tip_url != eff_cfg.whop_micro_checkout_url:
                eff_cfg = AppConfig(**{**eff_cfg.__dict__, "whop_micro_checkout_url": tip_url})
                eff_whop = WhopClient(eff_cfg)
        except WhopApiError as exc:
            supporter_tip_res = {"status": "error_non_fatal", "error": str(exc)}
        try:
            pinned_res = eff_whop.ensure_pinned_showcase_post(
                provisioned_catalog=prov_res,
                series_articles=all_verified,
            )
        except WhopApiError as exc:
            pinned_res = {"status": "error_non_fatal", "error": str(exc)}
        try:
            affiliate_post_res = eff_whop.ensure_affiliate_stack_post()
        except WhopApiError as exc:
            affiliate_post_res = {"status": "error_non_fatal", "error": str(exc)}

    guide_path = write_whop_setup_guide(eff_cfg)
    refreshed_count = 0
    for art in all_verified:
        if refresh_article_storefront_links(art, eff_cfg):
            db.save_article(art)
            refreshed_count += 1
    if refreshed_count:
        all_verified = db.list_articles(verified_only=True)
        for art in all_verified:
            export_article_bundle(art, eff_cfg, series_articles=all_verified)
            BloggerClient(eff_cfg).export_artifacts(art, series_articles=all_verified)

    exp_artifacts = write_experiment_artifacts(db, eff_cfg)
    build_static_site(
        all_verified,
        product_info["products"],
        eff_cfg,
        experiment_report=exp_artifacts["report"],
    )
    out = {
        **prov_res,
        "supporter_tip_plan": supporter_tip_res,
        "pinned_showcase": pinned_res,
        "affiliate_stack_post": affiliate_post_res,
        "articles_cta_refreshed": refreshed_count,
        "setup_guide": str(guide_path),
        "experiment_report_json": exp_artifacts["json_path"],
    }
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(f"Whop Catalog Provisioning ({out['status']} · {out['company_id']}):")
        for p in out.get("products_provisioned", []):
            print(
                f"  - [{p['product_operation']}/{p['plan_operation']}] {p['sku']} "
                f"(${p['price_usd']} USD -> product={p['product_id']} plan={p['plan_id']})"
            )
        if not out.get("products_provisioned"):
            print(f"  - {out.get('reason', 'No live API key configured yet.')}")
        print(f"  - Pinned Showcase: {pinned_res.get('status')} ({pinned_res.get('operation', '')})")
        print(f"Setup guide ready at: {guide_path}")
    return out


def cmd_sync_analytics(
    config: AppConfig,
    *,
    as_json: bool = False,
) -> dict[str, Any]:
    """Pull live Whop Forum views/likes/comments, DEV.to page views/reactions, and Patreon metrics into SQLite."""
    db = PipelineDatabase(config.db_path)
    sync_res = sync_all_analytics(config, db)
    exp_artifacts = write_experiment_artifacts(db, config)
    product_info = _load_or_build_products(config, force_rebuild=False)
    all_verified = db.list_articles(verified_only=True)
    build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    out = {
        **sync_res,
        "experiment_report_json": exp_artifacts["json_path"],
        "diagnostics": exp_artifacts["report"]["diagnostics"],
    }
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(f"Live Analytics Sync ({out['synced_at']}):")
        print(f"  - Whop Forum : {out['whop'].get('status')} (views={out['whop'].get('views_total', 0)})")
        print(f"  - DEV.to     : {out['devto'].get('status')} (views={out['devto'].get('views_total', 0)})")
        print(f"  - Patreon    : {out['patreon'].get('status')} (views={out['patreon'].get('views_total', 0)})")
        print(
            f"  - Substack   : {out['substack'].get('status')} "
            f"(posts={out['substack'].get('posts_matched', 0)}, eng={out['substack'].get('engagement_total', 0)})"
        )
    return out


def cmd_sync_stores(
    config: AppConfig,
    *,
    create_gumroad_drafts: bool = False,
    provision_whop: bool = False,
    as_json: bool = False,
) -> dict[str, Any]:
    db = PipelineDatabase(config.db_path)
    catalog_products = load_catalog(config.project_root).get("products", [])
    sync_res = sync_storefronts(
        config,
        db,
        create_gumroad_drafts=create_gumroad_drafts,
        provision_whop=provision_whop,
        catalog_products=catalog_products,
    )
    exp_artifacts = write_experiment_artifacts(db, config)
    product_info = _load_or_build_products(config, force_rebuild=False)
    all_verified = db.list_articles(verified_only=True)
    build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    out = {
        **sync_res,
        "experiment_report_json": exp_artifacts["json_path"],
        "storefront_meters": exp_artifacts["report"]["storefronts"],
    }
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(f"Storefront Sync ({out['synced_at']}):")
        print(f"  - Whop         : {out['whop']['status']} ({out['whop']['orders_synced']} payments/memberships)")
        print(f"  - Patreon      : {out['patreon']['status']} ({out['patreon']['orders_synced']} members/orders)")
        print(f"  - Gumroad      : {out['gumroad']['status']} ({out['gumroad']['orders_synced']} orders)")
        print(f"  - LemonSqueezy : {out['lemonsqueezy']['status']} ({out['lemonsqueezy']['orders_synced']} orders)")
    return out


def cmd_log_metrics(
    config: AppConfig,
    *,
    slug: str,
    channel: str,
    views: Optional[int] = None,
    clicks: Optional[int] = None,
    as_json: bool = False,
) -> dict[str, Any]:
    db = PipelineDatabase(config.db_path)
    rec = db.upsert_channel_metrics(slug=slug, channel=channel, views=views, clicks=clicks)
    db.record_metric_snapshot(snapshot_date=colombo_today_iso())
    exp_artifacts = write_experiment_artifacts(db, config)
    product_info = _load_or_build_products(config, force_rebuild=False)
    all_verified = db.list_articles(verified_only=True)
    build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    out = {
        "metric": rec.to_dict(),
        "channel_verdict": exp_artifacts["report"]["channels"][rec.channel]["verdict"],
        "experiment_report_json": exp_artifacts["json_path"],
    }
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(
            f"Logged {rec.channel} metrics for '{rec.slug}': views={rec.views}, clicks={rec.clicks} "
            f"-> Verdict: {out['channel_verdict']}"
        )
    return out


def cmd_check_daily_target(
    config: AppConfig,
    *,
    as_json: bool = False,
) -> dict[str, Any]:
    """Evaluate and persist the 3:30 PM -> 3:30 PM Asia/Colombo $1.00 net daily budget ledger."""
    db = PipelineDatabase(config.db_path)
    res = persist_daily_budget_checkpoint(db, config)
    write_static_dashboard(config, db=db)
    if as_json:
        print(json.dumps(res, indent=2))
    else:
        ac = res["active_cycle"]
        rw = res["runway"]
        rf = res.get("reach_forecast") or {}
        rf_tot = rf.get("totals") or {}
        rf_imp = rf_tot.get("impressions") or {}
        rf_fol = rf_tot.get("new_followers") or {}
        rf_prob = ((rf.get("conversion_math") or {}).get("hit_1usd_probability_pct") or {})
        print(
            f"Daily ${res['target_usd']:.2f} Net Target · Cycle #{ac['cycle_num']} "
            f"({ac['window_label']}) -> ${ac['net_usd']:.2f} / ${res['target_usd']:.2f} [{ac['verdict']}] "
            f"| Runway: {rw['days_funded']:.2f}d (${rw['cumulative_net_usd']:.2f} net, {rw['streak_days']}d streak) "
            f"| Closes in {ac['countdown_hms']}"
        )
        if rf:
            print(
                f"24h Forecast ({rf.get('hours_remaining', 0):.1f}h left): "
                f"{rf_imp.get('conservative', 0)}-{rf_imp.get('upside', 0)} views (base {rf_imp.get('base', 0)}) | "
                f"+{rf_fol.get('conservative', 0)}-{rf_fol.get('upside', 0)} followers (base +{rf_fol.get('base', 0)}) | "
                f"$1.00 hit odds: {rf_prob.get('base', 0.0):.1f}% ({rf_prob.get('conservative', 0.0):.1f}%-{rf_prob.get('upside', 0.0):.1f}%)"
            )
    return res


def cmd_build_site(
    config: AppConfig,
    *,
    as_json: bool = False,
) -> dict[str, Any]:
    """Rebuild static editorial hub, Studio, RSS feeds, and 5-page dashboard HTML files."""
    db = PipelineDatabase(config.db_path)
    exp_artifacts = write_experiment_artifacts(db, config)
    product_info = _load_or_build_products(config, force_rebuild=False)
    all_verified = db.list_articles(verified_only=True)
    site_res = build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    budget_res = persist_daily_budget_checkpoint(db, config)
    out = {
        **site_res,
        "daily_budget": {
            "target_usd": budget_res["target_usd"],
            "active_cycle": budget_res["active_cycle"],
            "runway": budget_res["runway"],
        },
    }
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(f"Rebuilt static hub & 5-page dashboard ({len(all_verified)} verified articles) -> {config.site_dir}")
    return out


def cmd_research_trends(
    config: AppConfig,
    *,
    pillar: Optional[str] = None,
    limit: int = 12,
    offline: bool = False,
    persist: bool = False,
    as_json: bool = False,
) -> dict[str, Any]:
    """Harvest and score live 3-pillar developer & AI-engineering trend candidates."""
    pillar_code = PILLAR_CLI_MAP.get(pillar.lower(), pillar) if pillar else None
    raw_res = research_market_trends(
        offline=offline,
        pillar=pillar_code,
        limit=max(1, int(limit)),
    )
    signals_objs = list(raw_res.get("signals") or [])
    persisted_count = 0
    if persist and signals_objs:
        db = PipelineDatabase(config.db_path)
        persisted_count = int(db.upsert_signals(signals_objs))

    out: dict[str, Any] = {
        "ok": bool(raw_res.get("ok", True)),
        "mode": raw_res.get("mode", "offline" if offline else "live"),
        "pillar_filter": raw_res.get("pillar_filter"),
        "total_raw": int(raw_res.get("total_raw", 0)),
        "filtered_zero_trend": int(raw_res.get("filtered_zero_trend", 0)),
        "persisted_count": persisted_count,
        "candidates": list(raw_res.get("candidates") or []),
        "signals": [s.to_dict() if hasattr(s, "to_dict") else s for s in signals_objs],
    }
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(
            f"Trend Research ({out['mode']}): {len(out['candidates'])} scored candidates "
            f"(raw={out['total_raw']}, filtered_zero_trend={out['filtered_zero_trend']}, persisted={persisted_count})"
        )
        for cand in out["candidates"]:
            print(
                f"  - [{cand['pillar']} -> {cand['blueprint_key']} | score={cand['scaled_score']} "
                f"(comp={cand['composite_score']})] {cand['title']}"
            )
    return out


def cmd_audit_seo_geo(
    config: AppConfig,
    *,
    site_dir: Optional[Path | str] = None,
    as_json: bool = False,
) -> dict[str, Any]:
    """Audit static site SEO/GEO completeness, crawler access, and HTML invariants."""
    target_site = Path(site_dir) if site_dir is not None else config.site_dir
    if target_site.resolve() != config.site_dir.resolve():
        articles = None
    else:
        db = PipelineDatabase(config.db_path)
        articles = db.list_articles(verified_only=True) or None

    audit = audit_site_seo_geo(
        target_site,
        articles=articles,
        base_url=config.canonical_base_url,
    )
    if as_json:
        print(json.dumps(audit, indent=2))
    else:
        status_lbl = "PASS" if audit.get("passed") else "FAIL"
        checks = audit.get("checks") or {}
        print(
            f"SEO/GEO Audit [{status_lbl}] ({audit.get('site_dir')}): "
            f"posts={checks.get('posts_passed', 0)}/{checks.get('posts_total', 0)}, "
            f"robots={checks.get('robots_txt')}, llms={checks.get('llms_txt')}, "
            f"llms_full={checks.get('llms_full_txt')}, sitemap={checks.get('sitemap_xml')}"
        )
        for err in audit.get("errors") or []:
            print(f"  ERROR: {err}")
        for warn in audit.get("warnings") or []:
            print(f"  WARN : {warn}")
    return audit


def cmd_pulse_market_seo(
    config: AppConfig,
    *,
    offline: bool = False,
    force_indexnow: bool = False,
    limit: int = 15,
    as_json: bool = False,
) -> dict[str, Any]:
    """Execute continuous Market Analysis, 9-source Trend Research, Conversion Radar & SEO/GEO Pulse."""
    pulse = run_market_seo_pulse(
        config,
        offline=offline,
        force_indexnow=force_indexnow,
        trend_limit=limit,
        rebuild_site_fn=lambda cfg: cmd_build_site(cfg, as_json=False),
    )
    if as_json:
        print(json.dumps(pulse, indent=2))
    else:
        ma = pulse["market_analysis"]
        seo = pulse["seo_geo"]
        idx = pulse["indexnow"]
        print(
            f"Market & SEO/GEO Pulse ({pulse['date_colombo']} · {'offline' if offline else 'live'}): "
            f"winner={ma['winning_market_pillar']} | "
            f"trends_persisted={pulse['trend_research']['persisted_count']} | "
            f"seo_passed={seo['passed']} ({seo['checked_posts']} posts) | "
            f"indexnow={idx['status']} ({idx['submitted']}/{idx['url_count']})"
        )
    return pulse


def cmd_list_articles(
    config: AppConfig,
    *,
    pillar: Optional[str] = None,
    day_min: Optional[int] = None,
    day_max: Optional[int] = None,
    include_unverified: bool = False,
    as_json: bool = False,
) -> dict[str, Any]:
    """List curriculum articles in ascending series_day order with channel live flags."""
    db = PipelineDatabase(config.db_path)
    articles = db.list_articles(verified_only=not include_unverified)
    pillar_code = PILLAR_CLI_MAP.get(pillar.lower(), pillar) if pillar else None

    rows: list[dict[str, Any]] = []
    for art in sorted(articles, key=lambda a: (int(a.series_day or 999999), a.slug)):
        day_val = int(art.series_day or 0)
        if pillar_code and art.pillar != pillar_code:
            continue
        if day_min is not None and day_val < int(day_min):
            continue
        if day_max is not None and day_val > int(day_max):
            continue
        denom_val = series_day_denominator(max(1, day_val))
        day_badge = f"Day {day_val:02d}/{denom_val}" if day_val > 0 else art.scheduled_slot
        meta = PILLAR_META.get(art.pillar, PILLAR_META["pillar_a"])
        rows.append(
            {
                "slug": art.slug,
                "title": art.title,
                "day_badge": day_badge,
                "series_day": day_val,
                "series_denominator": denom_val,
                "pillar": art.pillar,
                "pillar_label": meta["label"],
                "status": art.status,
                "word_count": int(art.word_count or 0),
                "canonical_url": art.canonical_url,
                "devto_live": bool(art.devto_article_id),
                "whop_live": bool(art.whop_post_id),
                "patreon_live": bool(art.patreon_post_id),
                "blogger_live": bool(art.blogger_post_id),
                "medium_live": bool(art.medium_url),
                "substack_live": bool(art.substack_url),
            }
        )

    out = {"count": len(rows), "articles": rows}
    if as_json:
        print(json.dumps(out, indent=2))
    else:
        print(f"Articles ({len(rows)}):")
        for row in rows:
            live_flags = ",".join(
                name
                for name, flag in (
                    ("devto", row["devto_live"]),
                    ("whop", row["whop_live"]),
                    ("patreon", row["patreon_live"]),
                    ("blogger", row["blogger_live"]),
                    ("medium", row["medium_live"]),
                    ("substack", row["substack_live"]),
                )
                if flag
            ) or "local"
            print(
                f"  - [{row['day_badge']} | {row['pillar']} | {row['word_count']}w | {live_flags}] "
                f"{row['slug']} -> {row['canonical_url']}"
            )
    return out


def cmd_report_30d(
    config: AppConfig,
    *,
    as_of: Optional[str] = None,
    as_json: bool = False,
) -> dict[str, Any]:
    db = PipelineDatabase(config.db_path)
    exp_artifacts = write_experiment_artifacts(db, config, as_of=as_of)
    product_info = _load_or_build_products(config, force_rebuild=False)
    all_verified = db.list_articles(verified_only=True)
    build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )
    if as_json:
        print(json.dumps(exp_artifacts["report"], indent=2))
    else:
        print(render_experiment_markdown(exp_artifacts["report"]))
    return exp_artifacts["report"]


def cmd_auth_blogger(
    config: AppConfig,
    *,
    timeout_seconds: float = 120.0,
    open_browser: bool = True,
    as_json: bool = False,
) -> dict[str, Any]:
    res = run_blogger_pkce_loopback(
        config,
        timeout_seconds=timeout_seconds,
        open_browser=open_browser,
    )
    if as_json:
        print(json.dumps(res, indent=2))
    else:
        print("Blogger OAuth2 PKCE authorization succeeded! Add this line to your .env:")
        print(f"BLOGGER_REFRESH_TOKEN={res['refresh_token']}")
    return res


def cmd_push_devto(
    config: AppConfig,
    *,
    slug: str,
    live: bool = False,
    as_json: bool = False,
) -> dict[str, Any]:
    db = PipelineDatabase(config.db_path)
    article = db.get_article(slug)
    if article is None:
        raise DevtoPublishError(f"No article found in SQLite ledger with slug '{slug}'")

    if refresh_article_storefront_links(article, config):
        article = db.save_article(article)

    client = DevtoClient(config)
    mode_override = "live" if live else config.publish_mode
    all_verified_pre = db.list_articles(verified_only=True)
    result = client.stage_or_publish(
        article,
        mode_override=mode_override,
        series_articles=all_verified_pre,
    )
    article = db.save_article(article)

    all_verified = db.list_articles(verified_only=True)
    export_article_bundle(article, config, series_articles=all_verified)
    product_info = _load_or_build_products(config, force_rebuild=False)
    exp_artifacts = write_experiment_artifacts(db, config)
    build_static_site(
        all_verified,
        product_info["products"],
        config,
        experiment_report=exp_artifacts["report"],
    )

    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(f"DEV.to push result for '{slug}': {result['status']}")
        if result.get("devto_url"):
            print(f"  URL: {result['devto_url']}")
        else:
            print(f"  Payload: {result.get('payload_path')}")
    return result


def gather_status(config: AppConfig) -> dict[str, Any]:
    db = PipelineDatabase(config.db_path)
    counts = db.summary_counts()
    articles = db.list_articles(verified_only=False)
    exp_report = build_experiment_report(db, config)

    manifest_path = config.dist_dir / "manifest.json"
    products: list[dict[str, Any]] = []
    if manifest_path.is_file():
        products = json.loads(manifest_path.read_text(encoding="utf-8")).get("products", [])

    return {
        "author": config.author_name,
        "timezone": config.timezone,
        "schedule": "Daily 18:30 Asia/Colombo (Blogger + Patreon) & Mon/Wed/Fri (DEV.to)",
        "experiment_window": f"{config.experiment_start_date} -> {config.experiment_end_date}",
        "publish_mode": config.publish_mode,
        "blogger_publish_mode": config.blogger_publish_mode,
        "devto_api_key_configured": bool(config.devto_api_key),
        "blogger_credentials_configured": BloggerClient(config).has_live_credentials(),
        "patreon_credentials_configured": PatreonClient(config).has_live_credentials(),
        "whop_credentials_configured": WhopClient(config).has_live_credentials(),
        "pinterest_credentials_configured": PinterestClient(config).has_live_credentials(),
        "lemonsqueezy_api_configured": bool(config.lemonsqueezy_api_key),
        "gumroad_api_configured": bool(config.gumroad_access_token),
        "kofi_profile_url": config.kofi_profile_url,
        "primary_store_url": config.primary_store_url,
        "mirror_store_url": config.mirror_store_url,
        "whop_company_id": config.whop_company_id or DEFAULT_WHOP_COMPANY_ID,
        "whop_dashboard_url": config.whop_dashboard_url,
        "whop_store_url": config.whop_store_url,
        "whop_free_checkout_url": config.whop_free_checkout_url,
        "whop_impulse_checkout_url": config.whop_impulse_checkout_url,
        "whop_paid_checkout_url": config.whop_paid_checkout_url,
        "whop_challenge_checkout_url": config.whop_challenge_checkout_url,
        "whop_affiliate_handle": config.whop_affiliate_handle,
        "whop_forum_experience_id": config.whop_forum_experience_id,
        "whop_chat_experience_id": config.whop_chat_experience_id,
        "whop_webhook_secret_configured": bool(config.whop_webhook_secret),
        "nasio_store_url": config.nasio_store_url,
        "nasio_webhook_secret_configured": bool(config.nasio_webhook_secret),
        "patreon_url": config.patreon_url,
        "lemonsqueezy_store_url": config.lemonsqueezy_store_url,
        "gumroad_store_url": config.gumroad_store_url,
        "free_checkout_url": config.free_checkout_url,
        "impulse_checkout_url": config.impulse_checkout_url,
        "paid_checkout_url": config.paid_checkout_url,
        "challenge_checkout_url": config.challenge_checkout_url,
        "canonical_base_url": config.canonical_base_url,
        "counts": counts,
        "products": products,
        "experiment": exp_report,
        "articles": [
            {
                "slug": a.slug,
                "series_day": a.series_day,
                "pillar": a.pillar,
                "scheduled_slot": a.scheduled_slot,
                "title": a.title,
                "status": a.status,
                "word_count": a.word_count,
                "canonical_url": a.canonical_url,
                "devto_article_id": a.devto_article_id,
                "devto_url": a.devto_url,
                "blogger_post_id": a.blogger_post_id,
                "blogger_url": a.blogger_url,
                "patreon_post_id": a.patreon_post_id,
                "patreon_url": a.patreon_url,
                "whop_post_id": a.whop_post_id,
                "whop_url": a.whop_url,
                "pinterest_pin_id": a.pinterest_pin_id,
                "pinterest_url": a.pinterest_url,
                "duration_ms": a.verification.get("total_duration_ms", 0),
                "code_blocks_tested": a.verification.get("code_blocks_tested", 0),
            }
            for a in articles
        ],
    }


def cmd_status(config: AppConfig, *, as_json: bool = False) -> dict[str, Any]:
    info = gather_status(config)
    if as_json:
        print(json.dumps(info, indent=2))
    else:
        print(f"=== Omnichannel Verified Autopilot ({info['author']}) ===")
        print(f"Experiment     : {info['experiment_window']} ({info['timezone']})")
        print(f"Schedule       : {info['schedule']}")
        print(f"Free Checkout  : {info['free_checkout_url']}")
        print(f"Paid Checkout  : {info['paid_checkout_url']}")
        max_day = max([int(a.get("series_day") or 0) for a in info["articles"]] or [1])
        denom_tot = series_day_denominator(max(max_day, int(info["counts"]["articles_verified"] or 1)))
        print(
            f"Ledger Counts  : {info['counts']['articles_verified']}/{denom_tot} verified articles / "
            f"{info['counts']['signals_unused']} unused signals queued"
        )
        print(f"Built Products : {len(info['products'])} .zip kits in products/dist/")
        for a in info["articles"]:
            if a.get("series_day"):
                a_day = int(a["series_day"])
                day_tag = f"Day {a_day}/{series_day_denominator(a_day)}"
            else:
                day_tag = a["scheduled_slot"]
            print(f"  * [{day_tag} | {a['status']}] {a['slug']} ({a['word_count']} words)")
    return info


def render_dashboard_html(config: AppConfig, *, active_page: str = "overview") -> str:
    """Render the zero-dependency accessible Faultless AI Analytics & Operator Dashboard."""
    return render_insights_dashboard_html(
        config,
        active_page=active_page,
        single_page_ssr=False,
        include_copy_bundles=True,
        static_mode=False,
    )


def _legacy_render_dashboard_unused(config: AppConfig) -> str:
    status_data = gather_status(config)
    exp = status_data["experiment"]
    wh_meter = exp["storefronts"]["whop"]
    ns_meter = exp["storefronts"]["nasio"]
    ls_meter = exp["storefronts"]["lemonsqueezy"]
    gr_meter = exp["storefronts"]["gumroad"]
    pt_meter = exp["storefronts"]["patreon"]
    legacy_nasio = config.is_legacy_nasio_mode
    copy_map: dict[str, str] = {}

    whop_guide_path = write_whop_setup_guide(config)
    copy_map["whop_guide"] = whop_guide_path.read_text(encoding="utf-8")

    if legacy_nasio:
        nasio_guide_path = write_nasio_setup_guide(config)
        copy_map["nasio_guide"] = nasio_guide_path.read_text(encoding="utf-8")

    patreon_guide_path = write_patreon_setup_guide(config)
    copy_map["patreon_guide"] = patreon_guide_path.read_text(encoding="utf-8")

    storefront_md_path = config.exports_dir / "storefront" / "kofi_profile_and_shop_copy.md"
    copy_map["storefront_guide"] = (
        storefront_md_path.read_text(encoding="utf-8")
        if storefront_md_path.is_file()
        else "Run python3 autopilot.py build-products to generate storefront copy."
    )
    dual_md_path = config.exports_dir / "storefront" / "lemonsqueezy_and_gumroad_setup.md"
    copy_map["dual_storefront_guide"] = (
        dual_md_path.read_text(encoding="utf-8")
        if dual_md_path.is_file()
        else "Run python3 autopilot.py build-products to generate Lemon Squeezy & Gumroad setup copy."
    )

    prod_cards: list[str] = []
    for p in status_data["products"]:
        p_slug = str(p.get("slug", ""))
        is_free = int(p["price_usd"]) == 0
        if p_slug == "nasio-7day-ai-automation-challenge-pack":
            price_str = (
                f"${p['price_usd']} USD 7-Day Challenge (Nas.io & Patreon)"
                if legacy_nasio
                else f"${p['price_usd']} USD 7-Day Challenge (Whop & Patreon)"
            )
        elif p_slug == "complete-18day-python-reliability-code-pack":
            price_str = f"${p['price_usd']} USD Complete 18-Day .py Code Pack (Whop)"
        elif is_free:
            price_str = "$0+ PWYW (Free Lead Magnet)"
        else:
            price_str = f"${p['price_usd']} USD Flagship Starter Kit"
        fname = str(p["zip_filename"])
        prod_cards.append(
            f"""        <div class="card">
          <div>
            <div class="meta-row">
              <span class="badge badge-verified">TESTS PASSED</span>
              <span class="badge tabular">{html.escape(price_str)}</span>
            </div>
            <h3>{html.escape(str(p["title"]))}</h3>
            <p class="tabular">Size: <strong>{int(p["size_bytes"]):,} bytes</strong> · Files: <strong>{int(p["file_count"])}</strong> · SHA-256: <code>{html.escape(str(p["sha256"])[:16])}…</code></p>
          </div>
          <div class="cta-row">
            <a class="btn btn-primary" href="/dist/{html.escape(fname, quote=True)}" download>Download {html.escape(fname)}</a>
          </div>
        </div>"""
        )

    channel_rows: list[str] = []
    for ch_key, ch_data in exp["channels"].items():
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
        note_html = (
            f'<div class="tabular" style="font-size:0.8rem;color:var(--text-muted);margin-top:0.25rem;">{html.escape(diag_note)}</div>'
            if diag_note
            else ""
        )
        channel_rows.append(
            f"<tr>"
            f"<td><code>{html.escape(ch_key)}</code>{r_badge}</td>"
            f'<td class="tabular">{ch_data["posts_remote_id_logged"]} / {ch_data["posts_prepared"]}</td>'
            f'<td class="tabular">{ch_data["views"]}</td>'
            f'<td class="tabular">{ch_data["clicks"]}</td>'
            f'<td class="tabular">{ch_data["ctr_pct"]}%</td>'
            f'<td class="tabular">{ch_data["free_downloads"]}</td>'
            f'<td class="tabular">{ch_data["paid_orders"]}</td>'
            f'<td class="tabular">${ch_data["net_usd"]:.2f}</td>'
            f'<td><span class="{v_cls}">{html.escape(v_txt)}</span>{note_html}</td>'
            f"</tr>"
        )

    article_cards: list[str] = []
    for idx, art in enumerate(reversed(status_data["articles"]), start=1):
        slug = str(art["slug"])
        day_num = art.get("series_day") or (len(status_data["articles"]) - idx + 1)
        bundles = load_bundle_texts(config.exports_dir, slug)
        if not legacy_nasio and not bundles.get("whop_daily_pack"):
            rec = PipelineDatabase(config.db_path).get_article(slug)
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
        copy_map[f"{slug}:kofi"] = bundles.get("kofi_post", "")
        copy_map[f"{slug}:medium"] = bundles.get("medium_import", "")
        copy_map[f"{slug}:substack"] = bundles.get("substack_post", "")
        copy_map[f"{slug}:linkedin"] = bundles.get("linkedin_snippet", "")
        copy_map[f"{slug}:canonical"] = str(art["canonical_url"])

        meta = PILLAR_META.get(str(art["pillar"]), PILLAR_META["pillar_a"])
        blogger_state = "LIVE/DRAFT SYNCED" if art.get("blogger_post_id") else "HTML EXPORTED"
        patreon_state = "LIVE SYNCED v2" if art.get("patreon_post_id") else "PUBLIC + TIER MD READY"
        if legacy_nasio:
            lead_badge = f'<span class="badge">Nas.io: {"1-HR PACK READY" if bundles.get("nasio_daily_pack") else "PENDING"}</span>'
            lead_pack_btn = f'<button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:nasio_daily_pack" data-label="Copy Nas.io 1-Hr Pack">Copy Nas.io 1-Hr Pack</button>'
        else:
            whop_state = (
                "LIVE FORUM SYNCED"
                if art.get("whop_post_id")
                else ("1-HR PACK READY" if bundles.get("whop_daily_pack") else "PENDING")
            )
            lead_badge = f'<span class="badge">Whop: {whop_state}</span>'
            lead_pack_btn = f'<button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:whop_daily_pack" data-label="Copy Whop 1-Hr Pack">Copy Whop 1-Hr Pack</button>'

        article_cards.append(
            f"""        <article class="card">
          <div>
            <div class="meta-row">
              <span class="badge badge-verified">DAY {day_num}/{series_day_denominator(int(day_num or 1))} · {html.escape(str(art["status"]).upper())} ({art["duration_ms"]} ms)</span>
              {lead_badge}
              <span class="badge">Patreon: {patreon_state}</span>
              <span class="badge">Blogger: {blogger_state}</span>
              <span class="badge">{html.escape(meta["weekday"])}</span>
              <span class="tabular">{art["word_count"]} words · {art["code_blocks_tested"]} blocks</span>
            </div>
            <h3><a href="/site/posts/{html.escape(slug, quote=True)}/index.html" style="color:var(--text);text-decoration:none;">{html.escape(str(art["title"]))}</a></h3>
            <p class="tabular">Canonical URL: <code>{html.escape(str(art["canonical_url"]))}</code></p>
          </div>
          <div class="cta-row" role="group" aria-label="Syndication actions for {html.escape(str(art['title']), quote=True)}">
            <a class="btn btn-primary" href="/site/posts/{html.escape(slug, quote=True)}/index.html">Preview Post</a>
            {lead_pack_btn}
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:patreon_public" data-label="Copy Patreon Public MD">Copy Patreon Public MD</button>
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:patreon_paid" data-label="Copy Patreon Paid/Shop MD">Copy Patreon Paid/Shop MD</button>
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:blogger" data-label="Copy Blogger Series HTML">Copy Blogger Series HTML</button>
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:pinterest" data-label="Copy Pinterest Pin JSON">Copy Pinterest Pin JSON</button>
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:medium" data-label="Copy Medium MD">Copy Medium MD</button>
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:substack" data-label="Copy Substack MD">Copy Substack MD</button>
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:linkedin" data-label="Copy LinkedIn">Copy LinkedIn</button>
            <button type="button" class="btn copy-pack-btn" data-copy-key="{html.escape(slug, quote=True)}:canonical" data-label="Copy Canonical URL">Copy Canonical URL</button>
          </div>
        </article>"""
        )

    embedded_json = _safe_json_for_html_script(copy_map)

    if legacy_nasio:
        dash_title = "Omnichannel Control Center — Nas.io, Patreon, Lemon Squeezy, Gumroad &amp; Blogger"
        hero_desc = "Focused Month-1 Nas.io ($15 7-Day Challenge · $10 Payoneer USD / $65 LKR Wire) + Automated Patreon ($25 Payoneer · 7-day weekly scheduler + daily API v2 sync) paired with Blogger series publishing and Mon/Wed/Fri DEV.to syndication."
        hero_guide_btn = '<button type="button" class="btn btn-primary copy-pack-btn" data-copy-key="nasio_guide" data-label="Copy Nas.io Challenge &amp; Payout Guide">Copy Nas.io Challenge &amp; Payout Guide</button>'
        kpi_lead_label = "Nas.io ($10 Payoneer / $50 Goal)"
        kpi_lead_val = f'${ns_meter["net_usd"]:.2f} ({ns_meter["unlock_progress_pct"]:.1f}%)'
        sf1_card_dash = f"""          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">NAS.IO ($15 7-DAY CHALLENGE)</span>
                <span class="badge tabular">${ns_meter["net_usd"]:.2f} / $50.00</span>
              </div>
              <h3>Nas.io ($10 Payoneer USD / $65 LKR Wire)</h3>
              <div class="meter-track" role="progressbar" aria-label="Nas.io $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(ns_meter['unlock_progress_pct']))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ns_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">Free leads: <strong>{ns_meter["free_downloads"]}</strong> · Paid seats/orders: <strong>{ns_meter["paid_orders"]}</strong> · Remaining to $50 target: <strong>${ns_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
            </div>
          </div>"""
        skus_heading = "2. Storefront <code>.zip</code> Toolkits (Nas.io + Patreon Shop + Lemon Squeezy + Gumroad)"
    else:
        dash_title = "Omnichannel Control Center — Whop, Patreon, Lemon Squeezy, Gumroad &amp; Blogger"
        hero_desc = f"Focused Month-1 Whop ({html.escape(config.whop_company_id or DEFAULT_WHOP_COMPANY_ID)} · $15 7-Day Challenge · $10 Min Payout · Built-in Discover Marketplace) + Automated Patreon ($25 Payoneer · 7-day weekly scheduler + daily API v2 sync) paired with Blogger series publishing and Mon/Wed/Fri DEV.to syndication."
        hero_guide_btn = '<button type="button" class="btn btn-primary copy-pack-btn" data-copy-key="whop_guide" data-label="Copy Whop Challenge &amp; Marketplace Guide">Copy Whop Challenge &amp; Marketplace Guide</button>'
        kpi_lead_label = "Whop ($10 Min Payout / $50 Goal)"
        kpi_lead_val = f'${wh_meter["net_usd"]:.2f} ({wh_meter["unlock_progress_pct"]:.1f}%)'
        sf1_card_dash = f"""          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #1 · WHOP ($15 CHALLENGE)</span>
                <span class="badge tabular">${wh_meter["net_usd"]:.2f} / $50.00</span>
              </div>
              <h3>Storefront #1: Whop ($10 Min Payout · Built-in Marketplace)</h3>
              <div class="meter-track" role="progressbar" aria-label="Whop $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(wh_meter['unlock_progress_pct']))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(wh_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">Free members: <strong>{wh_meter["free_downloads"]}</strong> · Paid Challenge/orders: <strong>{wh_meter["paid_orders"]}</strong> · Remaining to $50 target: <strong>${wh_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
            </div>
          </div>"""
        skus_heading = "2. Storefront <code>.zip</code> Toolkits (Whop Challenges/Files + Patreon Shop + Lemon Squeezy + Gumroad)"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{dash_title}</title>
  <style>
{SITE_STYLESHEET}
  .kpi-strip {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
    gap: 1rem;
    margin-top: 1.25rem;
  }}
  .kpi-box {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 0.65rem;
    padding: 1rem;
    min-width: 0;
    max-width: 100%;
    overflow-wrap: anywhere;
  }}
  .kpi-label {{
    font-size: 0.8rem;
    font-weight: 700;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }}
  .kpi-val {{
    margin-top: 0.3rem;
    font-size: 1.35rem;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
  }}
  .stack-list {{
    display: flex;
    flex-direction: column;
    gap: 1.25rem;
  }}
  .copy-pack-btn[data-copied="true"] {{
    background: var(--badge-ok-bg);
    color: var(--badge-ok-fg);
    border-color: var(--accent);
  }}
  </style>
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <div id="copy-announcer" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></div>
  <header class="site-header">
    <div class="container header-inner">
      <a class="brand-link" href="/">{html.escape(config.author_name)} · Omnichannel Autopilot</a>
      <nav aria-label="Dashboard navigation">
        <ul class="nav-list">
          <li><a class="nav-link" href="/site/index.html">Canonical Hub</a></li>
          <li><a class="nav-link" href="/site/pinterest_feed.xml">Pinterest RSS</a></li>
          <li><a class="nav-link" href="/site/feed.xml">Article RSS</a></li>
          <li><a class="nav-link" href="/api/experiment">30d JSON</a></li>
          <li><a class="nav-link" href="/api/status">Status JSON</a></li>
          <li><button type="button" id="theme-toggle" class="btn" aria-pressed="false" aria-label="Switch color theme">Dark Theme</button></li>
        </ul>
      </nav>
    </div>
  </header>

  <main id="main-content">
    <section class="hero">
      <div class="container">
        <span class="badge badge-verified">30-DAY EXPERIMENT · NOV 18 → DEC 18, 2026</span>
        <h1>{html.escape(SERIES_30D_NAME)}</h1>
        <p>{hero_desc}</p>
        <div class="cta-row">
          {hero_guide_btn}
          <button type="button" class="btn copy-pack-btn" data-copy-key="patreon_guide" data-label="Copy Patreon Tiers &amp; Shop Setup">Copy Patreon Tiers &amp; Shop Setup</button>
          <button type="button" class="btn copy-pack-btn" data-copy-key="dual_storefront_guide" data-label="Copy Lemon Squeezy &amp; Gumroad Setup">Copy Lemon Squeezy &amp; Gumroad Setup</button>
          <a class="btn" href="/site/index.html">Preview Static Hub</a>
        </div>
        <div class="kpi-strip">
          <div class="kpi-box">
            <div class="kpi-label">30-Day Curriculum</div>
            <div class="kpi-val tabular">{status_data["counts"]["articles_verified"]} / 30 Verified</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">{kpi_lead_label}</div>
            <div class="kpi-val tabular">{kpi_lead_val}</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">Patreon ($25 Payoneer)</div>
            <div class="kpi-val tabular">${pt_meter["net_usd"]:.2f} ({pt_meter["unlock_progress_pct"]:.1f}%)</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">Lemon Squeezy ($50 Wire)</div>
            <div class="kpi-val tabular">${ls_meter["net_usd"]:.2f} ({ls_meter["unlock_progress_pct"]:.1f}%)</div>
          </div>
          <div class="kpi-box">
            <div class="kpi-label">Gumroad ($100 Bank)</div>
            <div class="kpi-val tabular">${gr_meter["net_usd"]:.2f} ({gr_meter["unlock_progress_pct"]:.1f}%)</div>
          </div>
        </div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="scoreboard-heading">
      <div class="container">
        <h2 id="scoreboard-heading" class="section-title">1. 30-Day Experiment Scoreboard (Nov 18 → Dec 18, 2026)</h2>
        <div class="grid-cards">
{sf1_card_dash}
          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #2 · PATREON ($5/MO TIER &amp; $14 SHOP)</span>
                <span class="badge tabular">${pt_meter["net_usd"]:.2f} / $25.00</span>
              </div>
              <h3>Storefront #2: Patreon ($25 Payoneer) · Patreon Payoneer Unlock Meter</h3>
              <div class="meter-track" role="progressbar" aria-label="Patreon payout unlock progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(pt_meter['unlock_progress_pct']))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(pt_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">Free followers: <strong>{pt_meter["free_downloads"]}</strong> · Paid members: <strong>{pt_meter["paid_orders"]}</strong> · Remaining: <strong>${pt_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
            </div>
          </div>
          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">LEMON SQUEEZY ($14 FLAGSHIP)</span>
                <span class="badge tabular">${ls_meter["net_usd"]:.2f} / $50.00</span>
              </div>
              <h3>Sri Lanka Bank Wire Unlock Meter</h3>
              <div class="meter-track" role="progressbar" aria-label="Lemon Squeezy payout unlock progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(ls_meter['unlock_progress_pct']))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ls_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">Paid orders: <strong>{ls_meter["paid_orders"]}</strong> · Remaining to unlock wire: <strong>${ls_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
            </div>
          </div>
          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">GUMROAD ($0+ LEAD MAGNET &amp; MIRROR)</span>
                <span class="badge tabular">${gr_meter["net_usd"]:.2f} / $100.00</span>
              </div>
              <h3>Sri Lanka Local Bank Deposit Meter</h3>
              <div class="meter-track" role="progressbar" aria-label="Gumroad payout unlock progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(gr_meter['unlock_progress_pct']))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(gr_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">Free leads: <strong>{gr_meter["free_downloads"]}</strong> · Paid orders: <strong>{gr_meter["paid_orders"]}</strong> · Remaining: <strong>${gr_meter["remaining_to_unlock_usd"]:.2f} USD</strong></p>
            </div>
          </div>
        </div>
        <div class="table-scroll">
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
                <th scope="col">Deterministic Month-2 Verdict</th>
              </tr>
            </thead>
            <tbody>
              {"".join(channel_rows)}
            </tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="skus-heading">
      <div class="container">
        <h2 id="skus-heading" class="section-title">{skus_heading}</h2>
        <div class="grid-cards">
{chr(10).join(prod_cards)}
        </div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="syndication-heading">
      <div class="container">
        <h2 id="syndication-heading" class="section-title">3. Daily Verified Series, Patreon Public/Paid Packs &amp; 1-Click Syndication</h2>
        <div class="stack-list">
{chr(10).join(article_cards) if article_cards else '<p>No articles generated yet. Run <code>python3 autopilot.py run-daily</code>.</p>'}
        </div>
      </div>
    </section>
  </main>

  <footer class="site-footer">
    <div class="container">
      <p>Free Checkout: <code>{html.escape(config.free_checkout_url)}</code> · Paid Checkout: <code>{html.escape(config.paid_checkout_url)}</code> · Timezone: <code>{html.escape(config.timezone)}</code></p>
    </div>
  </footer>

  <script id="copy-bundle-data" type="application/json">{embedded_json}</script>
  <script>
  (function () {{
    var root = document.documentElement;
    var saved = null;
    try {{ saved = localStorage.getItem('autopilot_theme'); }} catch (e) {{}}
    if (saved === 'dark' || saved === 'light') {{
      root.setAttribute('data-theme', saved);
    }}
    var toggle = document.getElementById('theme-toggle');
    function syncThemeBtn() {{
      if (!toggle) return;
      var isDark = root.getAttribute('data-theme') === 'dark' ||
        (!root.getAttribute('data-theme') && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
      toggle.setAttribute('aria-pressed', isDark ? 'true' : 'false');
      toggle.textContent = isDark ? 'Light Theme' : 'Dark Theme';
    }}
    syncThemeBtn();
    if (toggle) {{
      toggle.addEventListener('click', function () {{
        var cur = root.getAttribute('data-theme');
        var sysDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        var next = cur ? (cur === 'dark' ? 'light' : 'dark') : (sysDark ? 'light' : 'dark');
        root.setAttribute('data-theme', next);
        try {{ localStorage.setItem('autopilot_theme', next); }} catch (e) {{}}
        syncThemeBtn();
      }});
    }}

    var dataEl = document.getElementById('copy-bundle-data');
    var copyMap = dataEl ? JSON.parse(dataEl.textContent || '{{}}') : {{}};
    var announcer = document.getElementById('copy-announcer');

    document.addEventListener('click', function (ev) {{
      var btn = ev.target.closest('.copy-pack-btn');
      if (!btn) return;
      var key = btn.getAttribute('data-copy-key') || '';
      var payload = copyMap[key] || '';
      var origLabel = btn.getAttribute('data-label') || btn.textContent;

      function confirmCopied() {{
        btn.textContent = 'Copied!';
        btn.setAttribute('data-copied', 'true');
        if (announcer) {{
          announcer.textContent = origLabel + ' copied to clipboard.';
        }}
        setTimeout(function () {{
          btn.textContent = origLabel;
          btn.removeAttribute('data-copied');
        }}, 2000);
      }}

      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(payload).then(confirmCopied).catch(confirmCopied);
      }} else {{
        confirmCopied();
      }}
    }});
  }})();
  </script>
</body>
</html>
"""


def create_dashboard_handler(config: AppConfig) -> type[BaseHTTPRequestHandler]:
    webhook_lock = threading.Lock()

    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_bytes(
            self,
            status: int,
            content_type: str,
            body: bytes,
            extra_headers: Optional[dict[str, str]] = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _verify_local_action_request(self) -> Optional[tuple[HTTPStatus, str]]:
            client_ip = str(self.client_address[0] if self.client_address else "")
            if client_ip not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
                return HTTPStatus.FORBIDDEN, "loopback_only"
            if (self.headers.get("X-Autopilot-Client") or "").strip().lower() != "dashboard":
                return HTTPStatus.FORBIDDEN, "missing_client_header"
            for hdr_name in ("Origin", "Referer"):
                raw_hdr = (self.headers.get(hdr_name) or "").strip()
                if raw_hdr:
                    host = (urlparse(raw_hdr).hostname or "").lower()
                    if host not in {"127.0.0.1", "localhost", "::1"}:
                        return HTTPStatus.FORBIDDEN, "forbidden_origin"
            return None

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            route = unquote(parsed.path)
            query_page = (parse_qs(parsed.query).get("page") or [""])[0]

            resolved_page = resolve_dashboard_page(route, query_page)
            if resolved_page is not None:
                body = render_dashboard_html(config, active_page=resolved_page).encode("utf-8")
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", body)
                return

            if route == "/api/insights":
                body = json.dumps(build_insights_payload(config), indent=2).encode("utf-8")
                self._send_bytes(
                    HTTPStatus.OK,
                    "application/json; charset=utf-8",
                    body,
                    {"Cache-Control": "no-store"},
                )
                return

            if route == "/api/status":
                body = json.dumps(gather_status(config), indent=2).encode("utf-8")
                self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", body)
                return

            if route == "/api/experiment":
                db = PipelineDatabase(config.db_path)
                body = json.dumps(build_experiment_report(db, config), indent=2).encode("utf-8")
                self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", body)
                return

            if route == "/api/daily-target":
                db = PipelineDatabase(config.db_path)
                body = json.dumps(persist_daily_budget_checkpoint(db, config), indent=2).encode("utf-8")
                self._send_bytes(
                    HTTPStatus.OK,
                    "application/json; charset=utf-8",
                    body,
                    {"Cache-Control": "no-store"},
                )
                return

            if route.startswith("/dist/"):
                rel = route[len("/dist/") :].lstrip("/")
                target = (config.dist_dir / rel).resolve()
                if not target.is_relative_to(config.dist_dir.resolve()) or not target.is_file():
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not found")
                    return
                self._send_bytes(
                    HTTPStatus.OK,
                    "application/zip",
                    target.read_bytes(),
                    {"Content-Disposition": f'attachment; filename="{target.name}"'},
                )
                return

            if route == "/site":
                route = "/site/index.html"

            if route.startswith("/site/"):
                rel = route[len("/site/") :].lstrip("/") or "index.html"
                candidate = (config.site_dir / rel).resolve()
                if candidate.is_dir():
                    candidate = (candidate / "index.html").resolve()
                if not candidate.is_relative_to(config.site_dir.resolve()) or not candidate.is_file():
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not found")
                    return
                guessed, _ = mimetypes.guess_type(str(candidate))
                ctype = guessed or "application/octet-stream"
                if ctype.startswith("text/") or ctype in {"application/xml", "application/rss+xml"}:
                    ctype = f"{ctype}; charset=utf-8"
                self._send_bytes(HTTPStatus.OK, ctype, candidate.read_bytes())
                return

            self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not found")

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            route = unquote(parsed.path)

            action_routes = {"/api/actions/sync", "/api/actions/log-metric", "/api/actions/log-order"}
            webhook_routes = {"/api/webhooks/whop", "/api/webhooks/nasio"}
            if route not in (action_routes | webhook_routes):
                err_body = json.dumps({"ok": False, "error": "not_found"}).encode("utf-8")
                self._send_bytes(HTTPStatus.NOT_FOUND, "application/json; charset=utf-8", err_body)
                return

            try:
                content_len = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                content_len = -1

            if content_len > 65_536:
                err_body = json.dumps({"ok": False, "error": "payload_too_large"}).encode("utf-8")
                self._send_bytes(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    "application/json; charset=utf-8",
                    err_body,
                )
                return

            if route in action_routes:
                csrf_err = self._verify_local_action_request()
                if csrf_err is not None:
                    st_code, reason = csrf_err
                    err_b = json.dumps({"ok": False, "error": reason}).encode("utf-8")
                    self._send_bytes(st_code, "application/json; charset=utf-8", err_b)
                    return

                raw_act = self.rfile.read(content_len) if content_len > 0 else b"{}"
                try:
                    act_payload = json.loads(raw_act.decode("utf-8") or "{}")
                    if not isinstance(act_payload, dict):
                        raise ValueError("JSON body must be an object")
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                    err_b = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err_b)
                    return

                with webhook_lock:
                    db = PipelineDatabase(config.db_path)
                    if route == "/api/actions/sync":
                        catalog_products = load_catalog(config.project_root).get("products", [])
                        try:
                            sf_res = sync_storefronts(config, db, catalog_products=catalog_products)
                        except (WhopApiError, PatreonApiError, StorefrontApiError, OSError) as exc:
                            sf_res = {"status": "error_non_fatal", "error": str(exc)}
                        an_res = sync_all_analytics(config, db)
                        db.record_metric_snapshot(snapshot_date=colombo_today_iso())
                        exp_art = write_experiment_artifacts(db, config)
                        p_info = _load_or_build_products(config, force_rebuild=False)
                        refresh_site_scoreboard(
                            db.list_articles(verified_only=True),
                            p_info["products"],
                            config,
                            experiment_report=exp_art["report"],
                        )
                        write_static_dashboard(config, db=db)
                        out_b = json.dumps(
                            {
                                "ok": True,
                                "sync": {"storefronts": sf_res, "analytics": an_res},
                                "insights": build_insights_payload(config, db=db),
                            },
                            indent=2,
                        ).encode("utf-8")
                        self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", out_b)
                        return

                    if route == "/api/actions/log-metric":
                        slug_v = str(act_payload.get("slug") or "").strip()
                        ch_v = str(act_payload.get("channel") or "").strip().lower()
                        if not slug_v or db.get_article(slug_v) is None:
                            err_b = json.dumps({"ok": False, "error": f"Unknown article slug '{slug_v}'"}).encode("utf-8")
                            self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err_b)
                            return

                        def _opt_int(key: str) -> Optional[int]:
                            val = act_payload.get(key)
                            if val is None or val == "":
                                return None
                            if isinstance(val, bool):
                                raise ValueError(f"{key} cannot be boolean")
                            parsed_i = int(val)
                            if parsed_i < 0:
                                raise ValueError(f"{key} must be >= 0")
                            return parsed_i

                        try:
                            views_i = _opt_int("views")
                            clicks_i = _opt_int("clicks")
                            reacts_i = _opt_int("reactions")
                            comms_i = _opt_int("comments")
                            rec_m = db.upsert_channel_metrics(
                                slug=slug_v,
                                channel=ch_v,
                                views=views_i,
                                clicks=clicks_i,
                                reactions=reacts_i,
                                comments=comms_i,
                            )
                        except (ValueError, TypeError) as exc:
                            err_b = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                            self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err_b)
                            return

                        med_url = str(act_payload.get("medium_url") or "").strip()
                        med_pub = str(act_payload.get("medium_publication") or "").strip()
                        med_st = str(act_payload.get("medium_status") or "").strip()
                        if ch_v == "medium" and (med_url or med_pub or med_st):
                            art_rec = db.get_article(slug_v)
                            if art_rec is not None:
                                if med_url:
                                    art_rec.medium_url = med_url
                                if med_pub:
                                    art_rec.medium_publication = med_pub
                                if med_st:
                                    art_rec.medium_status = med_st
                                db.save_article(art_rec)
                            persist_medium_article_state(
                                config,
                                slug=slug_v,
                                medium_url=med_url,
                                medium_publication=med_pub,
                                medium_status=med_st,
                                views=views_i,
                                clicks=clicks_i,
                            )

                        db.record_metric_snapshot(snapshot_date=colombo_today_iso())
                        exp_art = write_experiment_artifacts(db, config)
                        p_info = _load_or_build_products(config, force_rebuild=False)
                        refresh_site_scoreboard(
                            db.list_articles(verified_only=True),
                            p_info["products"],
                            config,
                            experiment_report=exp_art["report"],
                        )
                        write_static_dashboard(config, db=db)
                        out_b = json.dumps(
                            {
                                "ok": True,
                                "metric": rec_m.to_dict(),
                                "insights": build_insights_payload(config, db=db),
                            },
                            indent=2,
                        ).encode("utf-8")
                        self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", out_b)
                        return

                    if route == "/api/actions/log-order":
                        try:
                            logged_ord = build_logged_order(
                                storefront=str(act_payload.get("storefront") or "whop"),
                                order_id=str(act_payload.get("order_id") or "").strip(),
                                gross_usd=act_payload.get("gross_usd", "0"),
                                fee_usd=act_payload.get("fee_usd"),
                                utm_source=str(act_payload.get("utm_source") or ""),
                                utm_medium=str(act_payload.get("utm_medium") or "dashboard_log"),
                                utm_campaign=str(act_payload.get("utm_campaign") or "30d_exp_2026_11"),
                                sku=str(act_payload.get("sku") or ""),
                                slug=str(act_payload.get("slug") or ""),
                                product_name=str(act_payload.get("product_name") or ""),
                                refunded=bool(act_payload.get("refunded", False)),
                            )
                        except (NasioWebhookError, ValueError, TypeError) as exc:
                            err_b = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                            self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err_b)
                            return

                        db.upsert_store_orders([logged_ord])
                        db.record_metric_snapshot(snapshot_date=colombo_today_iso())
                        exp_art = write_experiment_artifacts(db, config)
                        p_info = _load_or_build_products(config, force_rebuild=False)
                        refresh_site_scoreboard(
                            db.list_articles(verified_only=True),
                            p_info["products"],
                            config,
                            experiment_report=exp_art["report"],
                        )
                        write_static_dashboard(config, db=db)
                        out_b = json.dumps(
                            {
                                "ok": True,
                                "order": logged_ord.to_dict(),
                                "insights": build_insights_payload(config, db=db),
                            },
                            indent=2,
                        ).encode("utf-8")
                        self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", out_b)
                        return

            if content_len <= 0:
                err_body = json.dumps({"ok": False, "error": "empty_request_body"}).encode("utf-8")
                self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err_body)
                return

            raw_body = self.rfile.read(content_len)
            header_map = {str(k): str(v) for k, v in self.headers.items()}
            is_whop_route = route == "/api/webhooks/whop"

            if is_whop_route:
                if not verify_whop_webhook_auth(raw_body, header_map, config.whop_webhook_secret):
                    err_body = json.dumps({"ok": False, "error": "unauthorized_webhook_signature"}).encode("utf-8")
                    self._send_bytes(HTTPStatus.UNAUTHORIZED, "application/json; charset=utf-8", err_body)
                    return
                try:
                    payload = json.loads(raw_body.decode("utf-8"))
                    order = parse_whop_webhook_payload(
                        payload,
                        expected_company_id=config.whop_company_id,
                    )
                except (UnicodeDecodeError, json.JSONDecodeError, WhopWebhookError, ValueError) as exc:
                    err_body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err_body)
                    return
            else:
                if not verify_nasio_webhook_auth(raw_body, header_map, config.nasio_webhook_secret):
                    err_body = json.dumps({"ok": False, "error": "unauthorized_webhook_signature"}).encode("utf-8")
                    self._send_bytes(HTTPStatus.UNAUTHORIZED, "application/json; charset=utf-8", err_body)
                    return
                try:
                    payload = json.loads(raw_body.decode("utf-8"))
                    order = parse_nasio_webhook_payload(payload)
                except (UnicodeDecodeError, json.JSONDecodeError, NasioWebhookError, ValueError) as exc:
                    err_body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err_body)
                    return

            meter_key = "whop_meter" if is_whop_route else "nasio_meter"
            sf_key = "whop" if is_whop_route else "nasio"
            with webhook_lock:
                db = PipelineDatabase(config.db_path)
                if is_whop_route:
                    order = ingest_whop_webhook_order(db, order)
                elif order is not None:
                    db.upsert_store_orders([order])

                if order is None:
                    cur_report = build_experiment_report(db, config)
                    ignored_body = json.dumps(
                        {
                            "ok": True,
                            "ignored": True,
                            "order": None,
                            meter_key: cur_report["storefronts"][sf_key],
                        },
                        indent=2,
                    ).encode("utf-8")
                    self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", ignored_body)
                    return

                exp_artifacts = write_experiment_artifacts(db, config)
                manifest_path = config.dist_dir / "manifest.json"
                products: list[dict[str, Any]] = []
                if manifest_path.is_file():
                    try:
                        products = json.loads(manifest_path.read_text(encoding="utf-8")).get("products", [])
                    except ValueError:
                        products = []
                all_verified = db.list_articles(verified_only=True)
                refresh_site_scoreboard(
                    all_verified,
                    products,
                    config,
                    experiment_report=exp_artifacts["report"],
                )
            ok_body = json.dumps(
                {
                    "ok": True,
                    "order": order.to_dict(),
                    meter_key: exp_artifacts["report"]["storefronts"][sf_key],
                },
                indent=2,
            ).encode("utf-8")
            self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", ok_body)

    return DashboardHandler


def cmd_serve(config: AppConfig, *, host: str = "127.0.0.1", port: int = 8765) -> None:
    handler_cls = create_dashboard_handler(config)
    server = ThreadingHTTPServer((host, port), handler_cls)
    actual_host, actual_port = server.server_address[:2]
    print(f"Autopilot Review Dashboard listening on http://{actual_host}:{actual_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autopilot.py",
        description="Omnichannel Lemon Squeezy, Gumroad, Blogger, Pinterest & DEV.to Autopilot CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build-products", help="Unit-test and package deterministic .zip kits")
    p_build.add_argument("--json", action="store_true", help="Emit JSON output")

    p_run = sub.add_parser("run-pipeline", help="Harvest signals, compose, sandbox-verify, build site & stage")
    p_run.add_argument("--limit", type=int, default=3, help="Max new tutorials to verify in this run")
    p_run.add_argument("--pillar", choices=["a", "b", "c"], default=None, help="Optional single pillar filter")
    p_run.add_argument("--push-draft", action="store_true", help="Stage verified tutorials via DEV.to API (or dry-run)")
    p_run.add_argument("--offline", action="store_true", help="Use deterministic pillar seeds only (skip HTTP trend fetch)")
    p_run.add_argument("--json", action="store_true", help="Emit JSON summary")

    p_daily = sub.add_parser(
        "run-daily",
        help="Daily/multi-slot automation: up to 3 new verified [Day NN] articles/day across all channels",
    )
    p_daily.add_argument("--date", default=None, help="Override Asia/Colombo date (YYYY-MM-DD)")
    p_daily.add_argument("--offline", action="store_true", help="Use deterministic 30-day seeds only")
    p_daily.add_argument("--force-devto", action="store_true", help="Also stage/publish DEV.to on non-Mon/Wed/Fri dates")
    p_daily.add_argument(
        "--advance-series",
        action="store_true",
        help="Advance to next_series_day (max_existing + 1) on every scheduled slot instead of 1/calendar-day",
    )
    p_daily.add_argument(
        "--max-new-articles",
        type=int,
        default=1,
        help="Number of new verified articles to compose & syndicate in this run (1..3, default: 1)",
    )
    p_daily.add_argument(
        "--slot-cooldown-minutes",
        type=int,
        default=90,
        help="Dual-runner deduplication window in minutes when --advance-series runs with --max-new-articles=1 (default: 90)",
    )
    p_daily.add_argument(
        "--unclamped",
        action="store_true",
        help="Allow calendar series_day computation past Day 30 even without --advance-series",
    )
    p_daily.add_argument(
        "--once-per-day",
        action="store_true",
        help="Skip composing/publishing if an article was already created today in Asia/Colombo (YYYY-MM-DD)",
    )
    p_daily.add_argument("--json", action="store_true", help="Emit JSON summary")

    p_batch_pt = sub.add_parser(
        "batch-patreon",
        help="Generate 7 consecutive days of verified Patreon Public + Paid/Shop posts & attachment manifest",
    )
    p_batch_pt.add_argument("--start-date", default=None, help="Batch start date YYYY-MM-DD (default: today in Asia/Colombo)")
    p_batch_pt.add_argument("--days", type=int, default=7, help="Number of consecutive days to generate (1..30, default: 7)")
    p_batch_pt.add_argument("--offline", action="store_true", help="Skip live HTTP calls during batch generation")
    p_batch_pt.add_argument("--no-clamp", action="store_true", help="Advance batch past Day 30 into Day 31+")
    p_batch_pt.add_argument("--json", action="store_true", help="Emit JSON output")

    p_order = sub.add_parser(
        "log-order",
        help="Log a Whop, Patreon, Lemon Squeezy, or Gumroad sale/free lead into state/pipeline.db",
    )
    p_order.add_argument("--storefront", required=True, choices=list(VALID_ORDER_STOREFRONTS), help="Storefront source")
    p_order.add_argument("--order-id", required=True, help="Unique storefront transaction/order ID")
    p_order.add_argument("--gross-usd", required=True, type=str, help="Gross order amount in USD (e.g. 15, 14.99, $15.00, or 0 for free lead)")
    p_order.add_argument("--fee-usd", default=None, type=str, help="Optional platform/gateway fee in USD")
    p_order.add_argument("--utm-source", default="", help="Traffic attribution channel (e.g. whop, patreon, blogger, devto)")
    p_order.add_argument("--utm-medium", default="manual_log", help="UTM medium")
    p_order.add_argument("--utm-campaign", default="30d_exp_2026_11", help="UTM campaign")
    p_order.add_argument("--sku", default="", help="Product SKU slug")
    p_order.add_argument("--slug", default="", help="Attributed article slug")
    p_order.add_argument("--product-name", default="", help="Optional human-readable product title")
    p_order.add_argument("--refunded", action="store_true", help="Mark order as refunded (0 net revenue)")
    p_order.add_argument("--json", action="store_true", help="Emit JSON output")

    p_setup_whop = sub.add_parser(
        "setup-whop",
        help="Idempotently provision/verify all 3 catalog SKUs, plans & experiences on Whop API v1",
    )
    p_setup_whop.add_argument("--json", action="store_true", help="Emit JSON output")

    p_sync = sub.add_parser("sync-stores", help="Sync Whop v1, Patreon v2, Gumroad v2 & Lemon Squeezy v1 orders + UTM attribution")
    p_sync.add_argument("--create-gumroad-drafts", action="store_true", help="Create unpublished Gumroad v2 draft SKUs if missing")
    p_sync.add_argument("--provision-whop", action="store_true", help="Also ensure 3 catalog products & plans exist on Whop")
    p_sync.add_argument("--json", action="store_true", help="Emit JSON output")

    p_sync_an = sub.add_parser(
        "sync-analytics",
        help="Pull live Whop Forum views/likes/comments, DEV.to views/reactions & Patreon metrics into SQLite",
    )
    p_sync_an.add_argument("--json", action="store_true", help="Emit JSON output")

    p_metrics = sub.add_parser("log-metrics", help="Record per-article channel views & clicks for 30d experiment verdicts")
    p_metrics.add_argument("--slug", required=True, help="Article slug")
    p_metrics.add_argument("--channel", required=True, choices=list(VALID_CHANNELS), help="Traffic channel")
    p_metrics.add_argument("--views", type=int, default=None, help="Total views/impressions on channel")
    p_metrics.add_argument("--clicks", type=int, default=None, help="Total outbound/storefront clicks on channel")
    p_metrics.add_argument("--json", action="store_true", help="Emit JSON output")

    p_rep = sub.add_parser("report-30d", help="Compute 30-day experiment KPIs, payout meters & deterministic verdicts")
    p_rep.add_argument("--as-of", default=None, help="Evaluation date YYYY-MM-DD (default: today in Asia/Colombo)")
    p_rep.add_argument("--json", action="store_true", help="Emit JSON output")

    p_daily_target = sub.add_parser(
        "check-daily-target",
        help="Evaluate & persist the daily 3:30 PM -> 3:30 PM Asia/Colombo $1.00 net budget target",
    )
    p_daily_target.add_argument("--json", action="store_true", help="Emit JSON output")

    p_build_site = sub.add_parser(
        "build-site",
        help="Rebuild static editorial hub, Rich Studio, Substack RSS & 5-page analytics dashboard",
    )
    p_build_site.add_argument("--json", action="store_true", help="Emit JSON output")

    p_auth = sub.add_parser("auth-blogger", help="Run loopback PKCE OAuth2 consent for Google Blogger API v3")
    p_auth.add_argument("--timeout", type=float, default=120.0, help="Loopback callback timeout in seconds (default: 120)")
    p_auth.add_argument("--no-browser", action="store_true", help="Print OAuth URL without calling webbrowser.open")
    p_auth.add_argument("--json", action="store_true", help="Emit JSON output")

    p_push = sub.add_parser("push-devto", help="Push a verified article slug to DEV.to (POST or idempotent PUT)")
    p_push.add_argument("--slug", required=True, help="Article slug in state/pipeline.db")
    p_push.add_argument("--live", action="store_true", help="Override PUBLISH_MODE and publish live immediately")
    p_push.add_argument("--json", action="store_true", help="Emit JSON output")

    p_status = sub.add_parser("status", help="Show SQLite ledger, product artifacts, and staging health")
    p_status.add_argument("--json", action="store_true", help="Emit JSON output")

    p_radar = sub.add_parser(
        "radar",
        help="Generate unlisted Daily 60-Min Follower & $100/mo Execution Radar (HN + DEV.to + Reddit)",
    )
    p_radar.add_argument("--date", default=None, help="Optional date YYYY-MM-DD (default: today in Asia/Colombo)")
    p_radar.add_argument("--offline", action="store_true", help="Skip live HTTP thread fetch and use deterministic fallback")
    p_radar.add_argument("--json", action="store_true", help="Emit JSON summary")

    p_trends = sub.add_parser(
        "research-trends",
        help="Harvest & score live developer/AI-engineering trend signals across the 3 reliability pillars",
    )
    p_trends.add_argument(
        "--pillar",
        choices=["pillar_a", "pillar_b", "pillar_c"],
        default=None,
        help="Optional pillar filter",
    )
    p_trends.add_argument("--limit", type=int, default=12, help="Max scored candidates to return (default: 12)")
    p_trends.add_argument("--offline", action="store_true", help="Use deterministic offline trend fallback")
    p_trends.add_argument("--persist", action="store_true", help="Upsert discovered TopicSignals into SQLite")
    p_trends.add_argument("--json", action="store_true", help="Emit JSON output")

    p_audit = sub.add_parser(
        "audit-seo-geo",
        help="Audit generated static site for SEO/GEO completeness, crawlers, and HTML invariants",
    )
    p_audit.add_argument("--site-dir", default=None, help="Optional static site directory override")
    p_audit.add_argument("--json", action="store_true", help="Emit JSON output")

    p_pulse = sub.add_parser(
        "pulse-market-seo",
        help="Run always-on Market Analysis, 9-source Trend Research, Conversion Radar & SEO/GEO + IndexNow pulse",
    )
    p_pulse.add_argument("--limit", type=int, default=15, help="Max scored trend candidates to inspect (default: 15)")
    p_pulse.add_argument("--offline", action="store_true", help="Run deterministically without live network requests")
    p_pulse.add_argument("--force-indexnow", action="store_true", help="Force live IndexNow submission even if URL digest is unchanged")
    p_pulse.add_argument("--json", action="store_true", help="Emit JSON output")

    p_list = sub.add_parser(
        "list-articles",
        help="List curriculum articles in ascending series_day order with channel live status",
    )
    p_list.add_argument(
        "--pillar",
        choices=["pillar_a", "pillar_b", "pillar_c"],
        default=None,
        help="Optional pillar filter",
    )
    p_list.add_argument("--day-min", type=int, default=None, help="Minimum series_day filter")
    p_list.add_argument("--day-max", type=int, default=None, help="Maximum series_day filter")
    p_list.add_argument("--all", action="store_true", dest="include_unverified", help="Include unverified articles")
    p_list.add_argument("--json", action="store_true", help="Emit JSON output")

    p_serve = sub.add_parser("serve", help="Start localhost review & 1-click copy dashboard")
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    config = AppConfig.load()

    try:
        if args.command == "build-products":
            cmd_build_products(config, as_json=args.json)
            return 0
        if args.command == "run-pipeline":
            res = cmd_run_pipeline(
                config,
                limit=args.limit,
                pillar=args.pillar,
                push_draft=args.push_draft,
                offline=args.offline,
                as_json=args.json,
            )
            failed = [
                a for a in res["articles_processed"] if a.get("status") == "verification_failed"
            ]
            return 1 if failed else 0
        if args.command == "run-daily":
            res_daily = cmd_run_daily(
                config,
                date_str=args.date,
                offline=args.offline,
                force_devto=args.force_devto,
                advance_series=args.advance_series,
                max_new_articles=args.max_new_articles,
                slot_cooldown_minutes=args.slot_cooldown_minutes,
                clamp_30d=False if args.unclamped else None,
                once_per_day=args.once_per_day,
                as_json=args.json,
            )
            art_info = res_daily.get("article") or {}
            return 1 if art_info.get("status") == "verification_failed" else 0
        if args.command == "radar":
            db_r = PipelineDatabase(config.db_path)
            eff_d = (args.date or colombo_today_iso()).strip()
            rad_res = generate_daily_growth_radar(db_r, config, as_of_date=eff_d, offline=args.offline)
            if args.json:
                print(json.dumps(rad_res, indent=2))
            else:
                print(f"Daily 60-Min Growth Radar ({rad_res['date']} · {rad_res['weekday']}) -> {rad_res['radar_html']}")
            return 0
        if args.command == "batch-patreon":
            cmd_batch_patreon(
                config,
                start_date=args.start_date,
                days=args.days,
                offline=args.offline,
                clamp_30d=not args.no_clamp,
                as_json=args.json,
            )
            return 0
        if args.command == "research-trends":
            cmd_research_trends(
                config,
                pillar=args.pillar,
                limit=args.limit,
                offline=args.offline,
                persist=args.persist,
                as_json=args.json,
            )
            return 0
        if args.command == "audit-seo-geo":
            audit_res = cmd_audit_seo_geo(
                config,
                site_dir=args.site_dir,
                as_json=args.json,
            )
            return 0 if audit_res.get("passed") else 1
        if args.command == "pulse-market-seo":
            pulse_res = cmd_pulse_market_seo(
                config,
                offline=args.offline,
                force_indexnow=args.force_indexnow,
                limit=args.limit,
                as_json=args.json,
            )
            return 0 if pulse_res["seo_geo"].get("passed") else 1
        if args.command == "list-articles":
            cmd_list_articles(
                config,
                pillar=args.pillar,
                day_min=args.day_min,
                day_max=args.day_max,
                include_unverified=args.include_unverified,
                as_json=args.json,
            )
            return 0
        if args.command == "log-order":
            cmd_log_order(
                config,
                storefront=args.storefront,
                order_id=args.order_id,
                gross_usd=args.gross_usd,
                fee_usd=args.fee_usd,
                utm_source=args.utm_source,
                utm_medium=args.utm_medium,
                utm_campaign=args.utm_campaign,
                sku=args.sku,
                slug=args.slug,
                product_name=args.product_name,
                refunded=args.refunded,
                as_json=args.json,
            )
            return 0
        if args.command == "setup-whop":
            cmd_setup_whop(config, as_json=args.json)
            return 0
        if args.command == "sync-stores":
            cmd_sync_stores(
                config,
                create_gumroad_drafts=args.create_gumroad_drafts,
                provision_whop=args.provision_whop,
                as_json=args.json,
            )
            return 0
        if args.command == "sync-analytics":
            cmd_sync_analytics(config, as_json=args.json)
            return 0
        if args.command == "log-metrics":
            cmd_log_metrics(
                config,
                slug=args.slug,
                channel=args.channel,
                views=args.views,
                clicks=args.clicks,
                as_json=args.json,
            )
            return 0
        if args.command == "report-30d":
            cmd_report_30d(config, as_of=args.as_of, as_json=args.json)
            return 0
        if args.command == "check-daily-target":
            cmd_check_daily_target(config, as_json=args.json)
            return 0
        if args.command == "build-site":
            cmd_build_site(config, as_json=args.json)
            return 0
        if args.command == "auth-blogger":
            cmd_auth_blogger(
                config,
                timeout_seconds=args.timeout,
                open_browser=not args.no_browser,
                as_json=args.json,
            )
            return 0
        if args.command == "push-devto":
            cmd_push_devto(config, slug=args.slug, live=args.live, as_json=args.json)
            return 0
        if args.command == "status":
            cmd_status(config, as_json=args.json)
            return 0
        if args.command == "serve":
            cmd_serve(config, host=args.host, port=args.port)
            return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
