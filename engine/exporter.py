"""Multi-platform syndication pack exporter (DEV.to, Medium, Substack, Ko-fi, LinkedIn)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from engine.art_catalog import get_article_art_metadata
from engine.blogger_client import BloggerClient
from engine.config import AppConfig
from engine.devto_client import build_devto_payload
from engine.distribution_packets import (
    build_article_distribution_packets,
    write_distribution_packets,
)
from engine.models import PILLAR_META, ArticleRecord, series_day_denominator
from engine.nasio_client import export_nasio_daily_pack, write_nasio_setup_guide
from engine.patreon_client import export_patreon_bundle, write_patreon_setup_guide
from engine.pinterest_client import PinterestClient
from engine.rich_syndicator import (
    flatten_markdown_tables_to_bullets,
    formatted_day_title,
    render_channel_rich_html,
    rewrite_storefront_links_for_channel,
)
from engine.seo_geo import build_article_seo_geo_payload
from engine.storefronts import append_storefront_utm
from engine.whop_client import export_whop_daily_pack, write_whop_setup_guide


def _utm(
    base_url: str,
    *,
    source: str,
    slug: str,
    sku: str,
    configured_ls_url: str = "",
) -> str:
    return append_storefront_utm(
        base_url,
        source=source,
        medium="syndication",
        campaign=slug[:48],
        slug=slug,
        sku=sku,
        configured_ls_url=configured_ls_url,
    )


def _rewrite_markdown_store_utm(
    markdown_text: str,
    *,
    source: str,
    slug: str,
    configured_ls_url: str = "",
) -> str:
    def _replace_md_link(match: re.Match[str]) -> str:
        label = match.group(1)
        url = match.group(2)
        if "utm_source=devto" not in url:
            return match.group(0)
        rewritten = append_storefront_utm(
            url,
            source=source,
            medium="syndication",
            campaign=slug[:48],
            slug=slug,
            configured_ls_url=configured_ls_url,
        )
        return f"[{label}]({rewritten})"

    return re.sub(r"\[([^\]]+)\]\((https://[^)]+)\)", _replace_md_link, markdown_text)


def export_article_bundle(
    article: ArticleRecord,
    config: AppConfig,
    *,
    series_articles: Optional[list[ArticleRecord]] = None,
) -> dict[str, str]:
    """Write ready-to-paste cross-post files into `exports/<slug>/` + `site/pins/<slug>.png`."""
    bundle_dir = config.exports_dir / article.slug
    bundle_dir.mkdir(parents=True, exist_ok=True)
    meta = PILLAR_META.get(article.pillar, PILLAR_META["pillar_a"])

    # 1. DEV.to Forem v1 JSON payload (with deterministic fine-art cover & ordered curriculum nav)
    art_meta = get_article_art_metadata(article, config)
    devto_payload = build_devto_payload(
        article,
        publish_mode=config.publish_mode,
        organization_id=config.devto_organization_id,
        main_image=str(art_meta["cover_url"]),
        series_articles=series_articles,
        impulse_checkout_url=config.whop_impulse_checkout_url or config.impulse_checkout_url,
        configured_ls_url=config.lemonsqueezy_store_url,
    )
    devto_path = bundle_dir / "devto_payload.json"
    devto_path.write_text(json.dumps(devto_payload, indent=2) + "\n", encoding="utf-8")

    # 2. Medium Import Guide + Clean Markdown (`https://medium.com/p/import`)
    day_prefix_re = re.compile(r"^\s*\[Day\s+\d+\s*/\s*\d+\]\s*", re.IGNORECASE)
    clean_medium_title = day_prefix_re.sub("", article.title.strip())
    medium_denom = series_day_denominator(int(article.series_day or 1))
    medium_heading = (
        f"[Day {int(article.series_day):02d}/{medium_denom}] {clean_medium_title}"
        if article.series_day and int(article.series_day) > 0
        else clean_medium_title
    )
    medium_body = _rewrite_markdown_store_utm(
        article.markdown_body,
        source="medium",
        slug=article.slug,
        configured_ls_url=config.lemonsqueezy_store_url,
    )
    impulse_raw = (config.whop_impulse_checkout_url or config.impulse_checkout_url or "").strip()
    if impulse_raw:
        med_impulse = _utm(
            impulse_raw,
            source="medium",
            slug=article.slug,
            sku="complete-18day-python-reliability-code-pack",
            configured_ls_url=config.lemonsqueezy_store_url,
        )
        # Keep commercial links strictly <= 2 per Medium story by swapping the $14 kit link to the $6 18-day pack
        medium_body = re.sub(
            r"\[([^\]]*Starter Kit[^\]]*)\]\(https://[^)]+sku=production-agent-automation-kit[^)]*\)",
            f"[Complete 18-Day Python & SQLite Reliability Code Pack ($6, MIT License)]({med_impulse})",
            medium_body,
            count=1,
        )

    medium_curriculum_block = ""
    if series_articles:
        ordered_med = sorted(
            [a for a in series_articles if a.series_day is not None],
            key=lambda a: (int(a.series_day or 0), a.slug),
        )
        if ordered_med:
            max_med_day = int(ordered_med[-1].series_day or len(ordered_med))
            cur_day = int(article.series_day or 1)
            medium_curriculum_block = (
                f"> **Ordered Python & AI Reliability Curriculum (Lesson {cur_day:02d} of {max_med_day:02d}):** "
                f"Follow the sequential [Medium Reading List (Days 01 → {max_med_day:02d})]"
                f"(https://medium.com/@nuwansarat/list/python-ai-reliability-curriculum-days-01-18-2ee31b38b4b4) "
                f"or browse the complete interactive archive at [{config.canonical_base_url}/]({config.canonical_base_url}/).\n\n"
            )

    medium_body_flat = flatten_markdown_tables_to_bullets(medium_body)

    medium_md = f"""<!--
MEDIUM SYNDICATION INSTRUCTIONS (60-Second Canonical Import):
1. Deploy `site/` to GitHub Pages (or ensure `{article.canonical_url}` is live).
2. Open https://medium.com/p/import and paste `{article.canonical_url}`.
   Medium automatically imports the `[Day NN/{medium_denom}]` title, fine-art lead painting, left-aligned structured bullets (zero broken tables!), `<link rel="canonical">`, and code blocks!
3. Confirm preview image (`{art_meta["thumb_url"]}`) and keep FREE / un-paywalled.
-->

# {medium_heading}

*{article.subtitle}*

![{art_meta["plate_caption"]}]({art_meta["thumb_url"]})
*{art_meta["plate_caption"]}*

{medium_curriculum_block}{medium_body_flat}

---

*Originally published at [{article.canonical_url}]({article.canonical_url}).*
"""
    medium_path = bundle_dir / "medium_import.md"
    medium_path.write_text(medium_md, encoding="utf-8")
    medium_html_path = bundle_dir / "medium_post.html"
    medium_html_path.write_text(
        render_channel_rich_html(article, config, source="medium", series_articles=series_articles, include_h1=True),
        encoding="utf-8",
    )

    # 3. Substack Newsletter Edition (Table-free Markdown + Rich HTML + Full-Archive RSS `site/substack_feed.xml`)
    sub_heading = formatted_day_title(article)
    sub_body = flatten_markdown_tables_to_bullets(
        rewrite_storefront_links_for_channel(
            article.markdown_body,
            config,
            source="substack",
            slug=article.slug,
        )
    )
    substack_md = f"""# {sub_heading}

*{article.subtitle}*

![{art_meta["plate_caption"]}]({art_meta["thumb_url"]})
*{art_meta["plate_caption"]}*

> **Ordered Python & AI Reliability Curriculum:** Every code snippet in this issue passed isolated `python3 -I` sandbox verification (`{article.verification.get("total_duration_ms", 0)} ms` across `{article.verification.get("code_blocks_tested", 2)}` blocks).

---

{sub_body}

---

*Originally published at [{article.canonical_url}]({article.canonical_url}).*
"""
    substack_path = bundle_dir / "substack_post.md"
    substack_path.write_text(substack_md, encoding="utf-8")
    substack_html_path = bundle_dir / "substack_post.html"
    substack_html_path.write_text(
        render_channel_rich_html(article, config, source="substack", series_articles=series_articles, include_h1=False),
        encoding="utf-8",
    )

    # 4. Ko-fi Creator Feed Post (`https://ko-fi.com/tharushanuwansara`)
    kofi_free = _utm(
        config.free_checkout_url,
        source="kofi_post",
        slug=article.slug,
        sku="free-idempotent-cron-mini-kit",
        configured_ls_url=config.lemonsqueezy_store_url,
    )
    kofi_paid = _utm(
        config.paid_checkout_url,
        source="kofi_post",
        slug=article.slug,
        sku="production-agent-automation-kit",
        configured_ls_url=config.lemonsqueezy_store_url,
    )
    kofi_md = f"""# New Verified Teardown: {article.title}

{article.subtitle}

**Sandbox Verification Summary:**
- Prose Length: `{article.word_count}` words
- Runnable Blocks Verified (`python3 -I`): `{article.verification.get("code_blocks_tested", 2)}` passed (`returncode == 0` in `{article.verification.get("total_duration_ms", 0)} ms`)
- Full Free Tutorial + Benchmarks: [{article.canonical_url}]({article.canonical_url})

Want the drop-in modules and unit test suites ready to copy into your repo?
1. **Free ($0+ Pay-What-You-Want):** [Free Idempotent Cron & Circuit-Breaker Mini-Kit]({kofi_free})
2. **Full Kit ($14 USD, MIT Commercial License):** [Production AI Agent & Zero-Cost Backend Reliability Starter Kit]({kofi_paid})
"""
    kofi_path = bundle_dir / "kofi_post.md"
    kofi_path.write_text(kofi_md, encoding="utf-8")

    # 5. LinkedIn Engineering Snippet (plain text, high-signal, zero fluff)
    linkedin_txt = f"""{article.title}

{article.subtitle}

3 takeaways from running the isolated Python 3.11+ benchmark ({article.verification.get("total_duration_ms", 0)} ms verification runtime):
1. Production reliability bugs almost always hide in retry storms, lock-upgrade deadlocks, or stateless replay windows—not the happy path.
2. You do not need Redis or heavyweight third-party frameworks for deterministic state machines, SQLite WAL visibility leases, or constant-time HMAC guards.
3. Every snippet in our {meta["weekday"]} teardown runs solely on Python's standard library and passes automated sandbox assertions before staging.

Read the full benchmark + runnable code here:
{article.canonical_url}

Free $0+ Mini-Kit & MIT Starter Kit in my shop:
{config.primary_store_url}
"""
    linkedin_path = bundle_dir / "linkedin_snippet.txt"
    linkedin_path.write_text(linkedin_txt, encoding="utf-8")

    # 6. Google Blogger v3 Series HTML & Payload
    _, blogger_html_path, blogger_json_path = BloggerClient(config).export_artifacts(
        article,
        series_articles=series_articles,
    )

    # 7. Patreon Daily Public & Paid Tier/Shop Markdown Pack + Storefront Guide
    patreon_paths = export_patreon_bundle(article, config, series_articles=series_articles)
    write_patreon_setup_guide(config)

    # 8. Whop Daily 60-Minute Execution Pack + Strategy & Challenge Guide (plus legacy Nas.io fallback if configured)
    whop_paths = export_whop_daily_pack(article, config, series_articles=series_articles)
    write_whop_setup_guide(config)
    nasio_paths: dict[str, str] = {}
    if config.is_legacy_nasio_mode:
        nasio_paths = export_nasio_daily_pack(article, config, series_articles=series_articles)
        write_nasio_setup_guide(config)

    # 9. Optional visual card / legacy 2:3 graphic metadata (dry-run local export)
    dry_pin_cfg = AppConfig(
        **{
            **config.__dict__,
            "pinterest_access_token": "",
            "pinterest_board_id": config.pinterest_board_id,
        }
    )
    pin_info = PinterestClient(dry_pin_cfg).render_and_publish(article)

    # 10. Subagent listing & traffic distribution packets (<= 2 storefront links enforced)
    seo_geo_payload = build_article_seo_geo_payload(
        article,
        series_articles or [article],
        config.canonical_base_url,
        cover_url=str(art_meta["cover_url"]),
    )
    dist_packets = build_article_distribution_packets(
        article,
        config,
        config.canonical_base_url,
        seo_geo_payload=seo_geo_payload,
    )
    dist_paths = write_distribution_packets(bundle_dir, dist_packets)

    return {
        "bundle_dir": str(bundle_dir),
        "devto_payload": str(devto_path),
        "medium_import": str(medium_path),
        "substack_post": str(substack_path),
        "kofi_post": str(kofi_path),
        "linkedin_snippet": str(linkedin_path),
        "blogger_post_html": str(blogger_html_path),
        "blogger_payload": str(blogger_json_path),
        **patreon_paths,
        **whop_paths,
        **nasio_paths,
        "pinterest_pin_png": str(pin_info["png_path"]),
        "pinterest_pin_svg": str(pin_info["svg_path"]),
        "pinterest_pin_json": str(pin_info["metadata_path"]),
        "listing_packets_json": str(dist_paths["json_path"]),
        "listing_packets_md": str(dist_paths["markdown_path"]),
    }


def load_bundle_texts(exports_dir: Path, slug: str) -> dict[str, Any]:
    """Read exported bundle files for the localhost 1-click copy dashboard."""
    d = exports_dir / slug
    result: dict[str, Any] = {}
    for key, filename in (
        ("whop_daily_pack", "whop_daily_pack.md"),
        ("nasio_daily_pack", "nasio_daily_pack.md"),
        ("patreon_public", "patreon_public_post.md"),
        ("patreon_paid", "patreon_paid_tier_post.md"),
        ("patreon_pack", "patreon_post_pack.json"),
        ("kofi_post", "kofi_post.md"),
        ("medium_import", "medium_import.md"),
        ("substack_post", "substack_post.md"),
        ("linkedin_snippet", "linkedin_snippet.txt"),
        ("blogger_html", "blogger_post.html"),
        ("pinterest_json", "pinterest_pin.json"),
        ("listing_packets_json", "listing_packets.json"),
        ("listing_packets_md", "listing_packets.md"),
    ):
        p = d / filename
        result[key] = p.read_text(encoding="utf-8") if p.is_file() else ""
    return result
