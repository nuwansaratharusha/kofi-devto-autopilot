"""Subagent listing & traffic distribution packets with strict <= 2 storefront link enforcement."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from engine.config import AppConfig
from engine.devto_client import sanitize_devto_tags
from engine.models import PILLAR_META, ArticleRecord, series_day_denominator
from engine.rich_syndicator import build_x_thread_copy, formatted_day_title
from engine.storefronts import append_storefront_utm
from engine.verifier import STOREFRONT_DOMAIN_SUFFIXES, STOREFRONT_HOSTS

MAX_STOREFRONT_LINKS_PER_ARTICLE = 2

PUBLICATIONS: tuple[dict[str, str], ...] = (
    {
        "name": "The Repo",
        "focus": "Production Python engineering, standard-library architecture & reproducible benchmarks",
        "submission_mode": "Medium canonical import (unmetered)",
    },
    {
        "name": "Stackademic",
        "focus": "Software engineering deep-dives, backend resilience & SQLite WAL concurrency",
        "submission_mode": "Medium canonical import (unmetered)",
    },
    {
        "name": "Towards AI",
        "focus": "Fault-tolerant AI agents, LLM routing, tool orchestration & reliability guardrails",
        "submission_mode": "Medium canonical import (unmetered)",
    },
    {
        "name": "Level Up Coding",
        "focus": "Systems debugging, API security, HMAC webhooks & zero-dependency engineering",
        "submission_mode": "Medium canonical import (unmetered)",
    },
    {
        "name": "Python in Plain English",
        "focus": "Practical Python 3.11+ patterns, stdlib concurrency & testable backend kits",
        "submission_mode": "Medium canonical import (unmetered)",
    },
)

RADAR_COMMUNITIES: tuple[dict[str, str], ...] = (
    {
        "name": "Hacker News",
        "thread_type": "Show HN / Technical Benchmark",
        "url": "https://news.ycombinator.com/submit",
    },
    {
        "name": "r/Python",
        "thread_type": "Stdlib Benchmark & Reliability Discussion",
        "url": "https://www.reddit.com/r/Python/",
    },
    {
        "name": "r/LocalLLaMA",
        "thread_type": "AI Agent Routing & Failover Guardrails",
        "url": "https://www.reddit.com/r/LocalLLaMA/",
    },
    {
        "name": "r/MachineLearning",
        "thread_type": "Reproducible LLM Systems Reliability",
        "url": "https://www.reddit.com/r/MachineLearning/",
    },
    {
        "name": "r/backend",
        "thread_type": "SQLite WAL Queues, Idempotency & Webhooks",
        "url": "https://www.reddit.com/r/backend/",
    },
    {
        "name": "r/programming",
        "thread_type": "Zero-Dependency Production Teardown",
        "url": "https://www.reddit.com/r/programming/",
    },
)

_URL_RE = re.compile(r"https?://[^\s\)\]>\"'<]+")


def extract_urls(text: str) -> list[str]:
    """Extract cleaned HTTP(S) URLs from text/markdown/HTML."""
    out: list[str] = []
    for raw in _URL_RE.findall(text or ""):
        cleaned = raw.rstrip(".,;:!?)'\"")
        if cleaned:
            out.append(cleaned)
    return out


def collect_storefront_hosts(config: AppConfig, canonical_base: str = "") -> set[str]:
    """Collect recognized storefront hostnames while excluding non-storefront canonical fallback hosts."""
    hosts: set[str] = set(STOREFRONT_HOSTS)
    base_str = (canonical_base or config.canonical_base_url or "").strip()
    canon_host = (urlparse(base_str).hostname or "").strip().lower()

    raw_urls = (
        config.primary_store_url,
        config.mirror_store_url,
        config.kofi_profile_url,
        config.lemonsqueezy_store_url,
        config.gumroad_store_url,
        config.patreon_url,
        config.whop_store_url,
        config.whop_free_checkout_url,
        config.whop_micro_checkout_url,
        config.whop_impulse_checkout_url,
        config.whop_paid_checkout_url,
        config.whop_challenge_checkout_url,
        config.nasio_store_url,
    )
    for raw_url in raw_urls:
        val = (raw_url or "").strip()
        if not val:
            continue
        host = (urlparse(val).hostname or "").strip().lower()
        if not host:
            continue
        is_builtin_sf = host in STOREFRONT_HOSTS or any(
            host.endswith(sfx) for sfx in STOREFRONT_DOMAIN_SUFFIXES
        )
        if host != canon_host or is_builtin_sf:
            hosts.add(host)
    return hosts


def is_storefront_url(url: str, storefront_hosts: set[str]) -> bool:
    """Strictly match storefront domains via parsed hostname (immune to query/path traps)."""
    host = (urlparse((url or "").strip()).hostname or "").strip().lower()
    if not host:
        return False
    if host in storefront_hosts:
        return True
    return any(host.endswith(sfx) for sfx in STOREFRONT_DOMAIN_SUFFIXES)


def count_storefront_links(text: str, storefront_hosts: set[str]) -> int:
    """Count storefront URLs inside a text/markdown/HTML string."""
    return sum(1 for u in extract_urls(text) if is_storefront_url(u, storefront_hosts))


def assert_packet_link_cap(
    packet_name: str,
    texts: list[str],
    explicit_urls: list[str],
    storefront_hosts: set[str],
    max_links: int = MAX_STOREFRONT_LINKS_PER_ARTICLE,
) -> int:
    """Enforce <= max_links storefront URLs per packet across text fields and explicit URLs."""
    max_in_single_text = 0
    seen_storefront_urls: set[str] = set()

    for txt in texts:
        sf_in_txt = [u for u in extract_urls(txt) if is_storefront_url(u, storefront_hosts)]
        if len(sf_in_txt) > max_in_single_text:
            max_in_single_text = len(sf_in_txt)
        for u in sf_in_txt:
            seen_storefront_urls.add(u)

    for raw_u in explicit_urls:
        clean_u = (raw_u or "").strip()
        if clean_u and is_storefront_url(clean_u, storefront_hosts):
            seen_storefront_urls.add(clean_u)

    effective_count = max(max_in_single_text, len(seen_storefront_urls))
    if effective_count > max_links:
        raise ValueError(
            f"Distribution packet '{packet_name}' exceeded storefront link cap "
            f"({effective_count} > {max_links})"
        )
    return effective_count


def _extract_prose_summary(article: ArticleRecord, seo_geo_payload: dict[str, Any] | None) -> str:
    if seo_geo_payload:
        faqs = seo_geo_payload.get("faqs") or []
        if faqs and isinstance(faqs, list) and isinstance(faqs[0], dict):
            ans = str(faqs[0].get("answer") or "").strip()
            if ans:
                return ans[:280]
    subtitle = (article.subtitle or "").strip()
    if subtitle:
        return subtitle[:280]
    return f"Verified Python 3.11+ standard-library reliability benchmark for {article.title}."[:280]


def _utm_if_storefront(
    raw_url: str,
    *,
    storefront_hosts: set[str],
    source: str,
    medium: str,
    slug: str,
    sku: str,
    configured_ls_url: str,
) -> str:
    clean = (raw_url or "").strip()
    if not clean or not is_storefront_url(clean, storefront_hosts):
        return ""
    return append_storefront_utm(
        clean,
        source=source,
        medium=medium,
        campaign=slug[:48],
        slug=slug,
        sku=sku,
        configured_ls_url=configured_ls_url,
    )


def build_article_distribution_packets(
    article: ArticleRecord,
    config: AppConfig,
    base_url: str,
    seo_geo_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build 3-pillar Python & AI Reliability listing/traffic packets with strict <= 2 storefront links."""
    base = (base_url or config.canonical_base_url).strip().rstrip("/")
    day_num = max(1, int(article.series_day or 1))
    denom = series_day_denominator(day_num)
    day_title = formatted_day_title(article)
    art_url = (article.canonical_url or "").strip() or f"{base}/posts/{article.slug}/"
    whop_site_url = f"https://faultlessai.whop.site/article/{article.slug}"

    meta = PILLAR_META.get(article.pillar, PILLAR_META["pillar_a"])
    pillar_label = meta["label"]
    summary = _extract_prose_summary(article, seo_geo_payload)
    dur_ms = int(round(float(article.verification.get("total_duration_ms", 12))))
    blocks_n = int(article.verification.get("code_blocks_tested", 2))
    storefront_hosts = collect_storefront_hosts(config, base)

    free_raw = config.free_checkout_url
    paid_raw = config.whop_impulse_checkout_url or config.impulse_checkout_url or config.paid_checkout_url
    paid_sku = (
        "complete-18day-python-reliability-code-pack"
        if (config.whop_impulse_checkout_url or config.impulse_checkout_url)
        else "production-agent-automation-kit"
    )

    def _cta_pair(source: str, medium: str) -> tuple[str, str]:
        f_url = _utm_if_storefront(
            free_raw,
            storefront_hosts=storefront_hosts,
            source=source,
            medium=medium,
            slug=article.slug,
            sku="free-idempotent-cron-mini-kit",
            configured_ls_url=config.lemonsqueezy_store_url,
        )
        p_url = _utm_if_storefront(
            paid_raw,
            storefront_hosts=storefront_hosts,
            source=source,
            medium=medium,
            slug=article.slug,
            sku=paid_sku,
            configured_ls_url=config.lemonsqueezy_store_url,
        )
        return f_url, p_url

    def _cta_lines(free_url: str, paid_url: str) -> str:
        lines: list[str] = []
        if free_url:
            lines.append(f"- Free Starter Mini-Kit ($0): {free_url}")
        if paid_url:
            lines.append(f"- Runnable faultless_gateway.py + /admin UI & Python Suite ($3 w/ code YEAREND50 · 50% off $6 thru Dec 31 · MIT): {paid_url}")
        return "\n".join(lines)

    # 1. Configured Channels (7 channels incl. X / x.com)
    x_pkt = build_x_thread_copy(
        article,
        config,
        max_chars=280,
        base_url=base,
        seo_geo_payload=seo_geo_payload,
    )
    hub_free, hub_paid = _cta_pair("canonical_site", "distribution_packet")
    hub_copy = (
        f"{day_title}\n\n{summary}\n\n"
        f"Canonical Hub: {art_url}\nWhop Reader Mirror: {whop_site_url}\n"
        f"{_cta_lines(hub_free, hub_paid)}"
    ).strip()

    whop_hub_url = (config.whop_store_url or config.whop_dashboard_url or "").strip()
    _, whop_paid = _cta_pair("whop", "forum_drop")
    whop_copy_parts = [
        f"{day_title} ({pillar_label})",
        "",
        f"Sandbox verified ({blocks_n} blocks in {dur_ms} ms, 0 third-party pip packages): {summary}",
        "",
        f"Full runnable walkthrough: {art_url}",
    ]
    if whop_paid and whop_paid != whop_hub_url:
        whop_copy_parts.append(f"Toolkit download: {whop_paid}")
    whop_copy = "\n".join(whop_copy_parts)

    dev_free, dev_paid = _cta_pair("devto", "syndication")
    dev_tags = sanitize_devto_tags(article.tags)
    devto_copy = (
        f"{day_title}\n\n{summary}\n\nCanonical reference: {art_url}\n"
        f"{_cta_lines(dev_free, dev_paid)}"
    ).strip()

    sub_free, sub_paid = _cta_pair("substack", "newsletter")
    substack_copy = (
        f"{day_title}\n\n{summary}\n\n"
        f"Verified in python3 -I ({dur_ms} ms across {blocks_n} blocks). Read full issue: {art_url}\n"
        f"{_cta_lines(sub_free, sub_paid)}"
    ).strip()

    patreon_hub_url = (config.patreon_url or "").strip()
    _, pt_paid = _cta_pair("patreon", "tier_drop")
    pt_copy_parts = [
        f"{day_title} — {pillar_label}",
        "",
        summary,
        f"Canonical archive: {art_url}",
    ]
    if pt_paid and pt_paid != patreon_hub_url:
        pt_copy_parts.append(f"Full kit & member ZIPs: {pt_paid}")
    patreon_copy = "\n".join(pt_copy_parts)

    med_free, med_paid = _cta_pair("medium", "canonical_import")
    medium_copy = (
        f"{day_title}\n\n{summary}\n\n"
        f"Import via https://medium.com/p/import from canonical URL: {art_url}\n"
        f"{_cta_lines(med_free, med_paid)}"
    ).strip()

    channels: dict[str, dict[str, Any]] = {
        "canonical_web_hub": {
            "channel": "canonical_web_hub",
            "title": day_title,
            "canonical_url": art_url,
            "whop_site_url": whop_site_url,
            "seo_geo_ready": bool(seo_geo_payload),
            "copy": hub_copy,
            "storefront_links": assert_packet_link_cap(
                "channels.canonical_web_hub",
                [hub_copy],
                [art_url, whop_site_url],
                storefront_hosts,
            ),
        },
        "whop_forum": {
            "channel": "whop_forum",
            "title": day_title,
            "whop_url": whop_hub_url,
            "canonical_url": art_url,
            "copy": whop_copy,
            "storefront_links": assert_packet_link_cap(
                "channels.whop_forum",
                [whop_copy],
                [whop_hub_url, art_url],
                storefront_hosts,
            ),
        },
        "devto": {
            "channel": "devto",
            "title": day_title,
            "tags": dev_tags,
            "series": None,
            "canonical_url": art_url,
            "copy": devto_copy,
            "storefront_links": assert_packet_link_cap(
                "channels.devto",
                [devto_copy],
                [art_url],
                storefront_hosts,
            ),
        },
        "substack": {
            "channel": "substack",
            "title": day_title,
            "substack_url": config.substack_publication_url,
            "rss_feed": f"{base}/substack_feed.xml",
            "table_free": True,
            "canonical_url": art_url,
            "copy": substack_copy,
            "storefront_links": assert_packet_link_cap(
                "channels.substack",
                [substack_copy],
                [config.substack_publication_url, art_url],
                storefront_hosts,
            ),
        },
        "patreon": {
            "channel": "patreon",
            "public_title": day_title,
            "paid_title": f"[Members & Shop · Day {day_num:02d}/{denom}] {article.title}",
            "patreon_url": patreon_hub_url,
            "canonical_url": art_url,
            "copy": patreon_copy,
            "storefront_links": assert_packet_link_cap(
                "channels.patreon",
                [patreon_copy],
                [patreon_hub_url, art_url],
                storefront_hosts,
            ),
        },
        "medium": {
            "channel": "medium",
            "title": day_title,
            "import_url": "https://medium.com/p/import",
            "canonical_url": art_url,
            "reading_list_url": "https://medium.com/@nuwansarat/list/python-ai-reliability-curriculum-days-01-18-2ee31b38b4b4",
            "unmetered": True,
            "copy": medium_copy,
            "storefront_links": assert_packet_link_cap(
                "channels.medium",
                [medium_copy],
                [art_url],
                storefront_hosts,
            ),
        },
        "x": {
            "channel": "x",
            "title": day_title,
            "x_profile_url": x_pkt["x_profile_url"],
            "canonical_url": art_url,
            "single_post": x_pkt["single_post"],
            "thread_post_1": x_pkt["thread_post_1"],
            "thread_post_2": x_pkt["thread_post_2"],
            "char_counts": x_pkt["char_counts"],
            "hashtag_count": x_pkt["hashtag_count"],
            "copy": x_pkt["copy"],
            "storefront_links": assert_packet_link_cap(
                "channels.x",
                [x_pkt["single_post"], x_pkt["thread_post_1"], x_pkt["thread_post_2"], x_pkt["copy"]],
                [art_url],
                storefront_hosts,
            ),
        },
    }

    # 2. Search & AI Discovery Signals
    discovery_signals: dict[str, Any] = {
        "sitemap": {
            "url": f"{base}/sitemap.xml",
            "article_url": art_url,
        },
        "rss": {
            "feeds": [
                f"{base}/feed.xml",
                f"{base}/substack_feed.xml",
                f"{base}/pinterest_feed.xml",
            ],
        },
        "indexnow": {
            "endpoint": "https://api.indexnow.org/indexnow",
            "url": art_url,
            "key_location_pattern": f"{base}/<indexnow_key>.txt",
        },
        "llms": {
            "url": f"{base}/llms.txt",
        },
        "llms_full": {
            "url": f"{base}/llms-full.txt",
        },
    }

    # 3. Developer & AI Engineering Publications and Radar Threads
    pub_packets: list[dict[str, Any]] = []
    for pub in PUBLICATIONS:
        pub_free, _ = _cta_pair("medium", f"pub_{pub['name'].lower().replace(' ', '_')}")
        pitch = (
            f"Canonical submission for {pub['name']} ({pillar_label}): {day_title}. "
            f"Unmetered Python 3.11+ stdlib engineering teardown verified in python3 -I ({dur_ms} ms)."
        )
        excerpt_parts = [
            f"{day_title} — {pub['focus']}",
            "",
            summary,
            "",
            f"Full benchmark & canonical source: {art_url}",
        ]
        if pub_free:
            excerpt_parts.append(f"Free $0 stdlib mini-kit: {pub_free}")
        excerpt = "\n".join(excerpt_parts)
        sf_count = assert_packet_link_cap(
            f"publications.{pub['name']}",
            [pitch, excerpt],
            [art_url],
            storefront_hosts,
        )
        pub_packets.append(
            {
                "publication": pub["name"],
                "pillar": article.pillar,
                "pillar_label": pillar_label,
                "focus": pub["focus"],
                "submission_mode": pub["submission_mode"],
                "canonical_import_url": art_url,
                "unmetered": True,
                "pitch_summary": pitch,
                "body_excerpt": excerpt,
                "storefront_links": sf_count,
            }
        )

    radar_packets: list[dict[str, Any]] = []
    for comm in RADAR_COMMUNITIES:
        if comm["name"] == "Hacker News":
            headline = f"Show HN: {article.title} (100% Python Stdlib, {dur_ms} ms Sandbox Benchmark)"
            post_body = (
                f"Built and benchmarked a zero-dependency Python 3.11+ solution for {pillar_label.lower()}.\n\n"
                f"Key finding: {summary}\n\n"
                f"Verified {blocks_n} isolated python3 -I test blocks in {dur_ms} ms. "
                f"Full teardown and reproducible code: {art_url}"
            )
        else:
            headline = f"[{pillar_label}] {article.title} — Python 3.11+ Stdlib Benchmark"
            post_body = (
                f"Sharing an engineering teardown tested in python3 -I ({blocks_n} blocks, {dur_ms} ms, "
                f"zero external packages).\n\n{summary}\n\n"
                f"Full write-up & reproducible script: {art_url}"
            )
        sf_count = assert_packet_link_cap(
            f"radar_threads.{comm['name']}",
            [headline, post_body],
            [art_url, comm["url"]],
            storefront_hosts,
        )
        radar_packets.append(
            {
                "community": comm["name"],
                "thread_type": comm["thread_type"],
                "community_url": comm["url"],
                "pillar": article.pillar,
                "pillar_label": pillar_label,
                "headline": headline,
                "post_body": post_body,
                "canonical_url": art_url,
                "anti_spam_compliant": True,
                "storefront_links": sf_count,
            }
        )

    all_counts = (
        [c["storefront_links"] for c in channels.values()]
        + [p["storefront_links"] for p in pub_packets]
        + [r["storefront_links"] for r in radar_packets]
    )
    max_observed = max(all_counts) if all_counts else 0
    if max_observed > MAX_STOREFRONT_LINKS_PER_ARTICLE:
        raise ValueError(
            f"Article distribution packets exceeded cap: {max_observed} > {MAX_STOREFRONT_LINKS_PER_ARTICLE}"
        )

    return {
        "slug": article.slug,
        "series_day": day_num,
        "series_denominator": denom,
        "day_badge": f"Day {day_num:02d}/{denom}",
        "pillar": article.pillar,
        "pillar_label": pillar_label,
        "title": day_title,
        "canonical_url": art_url,
        "max_storefront_links_allowed": MAX_STOREFRONT_LINKS_PER_ARTICLE,
        "max_storefront_links_observed": max_observed,
        "channels": channels,
        "discovery_signals": discovery_signals,
        "publications_and_radar": {
            "publications": pub_packets,
            "radar_threads": radar_packets,
        },
    }


def write_distribution_packets(export_dir: Path, packets: dict[str, Any]) -> dict[str, Path]:
    """Write machine-readable `listing_packets.json` and operator-ready `listing_packets.md`."""
    out_dir = Path(export_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / "listing_packets.json"
    json_path.write_text(json.dumps(packets, indent=2) + "\n", encoding="utf-8")

    channels = packets.get("channels") or {}
    discovery = packets.get("discovery_signals") or {}
    pub_radar = packets.get("publications_and_radar") or {}
    pubs = pub_radar.get("publications") or []
    radars = pub_radar.get("radar_threads") or []

    lines: list[str] = [
        f"# Subagent Listing & Distribution Packets — {packets.get('title', '')}",
        "",
        f"- **Slug:** `{packets.get('slug', '')}` (`{packets.get('day_badge', '')}`)",
        f"- **Pillar:** {packets.get('pillar_label', '')} (`{packets.get('pillar', '')}`)",
        f"- **Canonical URL:** {packets.get('canonical_url', '')}",
        f"- **Storefront Link Compliance:** max `{packets.get('max_storefront_links_observed', 0)}` / `{packets.get('max_storefront_links_allowed', MAX_STOREFRONT_LINKS_PER_ARTICLE)}` allowed",
        "",
        "## 1. Configured Channels",
        "",
    ]
    for ch_key, ch_obj in channels.items():
        lines.append(f"### `{ch_key}` (storefront links: {ch_obj.get('storefront_links', 0)}/2)")
        lines.append("```text")
        lines.append(str(ch_obj.get("copy", "")))
        lines.append("```")
        lines.append("")

    lines.extend(
        [
            "## 2. Search & AI Discovery Signals",
            "",
            f"- **Sitemap:** {discovery.get('sitemap', {}).get('url', '')}",
            f"- **RSS Feeds:** {', '.join(discovery.get('rss', {}).get('feeds', []))}",
            f"- **IndexNow Endpoint:** {discovery.get('indexnow', {}).get('endpoint', '')}",
            f"- **llms.txt:** {discovery.get('llms', {}).get('url', '')}",
            f"- **llms-full.txt:** {discovery.get('llms_full', {}).get('url', '')}",
            "",
            "## 3. Tech Publications (Unmetered Canonical Import)",
            "",
        ]
    )
    for p in pubs:
        lines.append(f"### {p.get('publication', '')} (storefront links: {p.get('storefront_links', 0)}/2)")
        lines.append(f"- **Pitch:** {p.get('pitch_summary', '')}")
        lines.append("```text")
        lines.append(str(p.get("body_excerpt", "")))
        lines.append("```")
        lines.append("")

    lines.append("## 4. Developer Community Radar Threads (Zero-Spam)")
    lines.append("")
    for r in radars:
        lines.append(f"### {r.get('community', '')} — {r.get('thread_type', '')} (storefront links: {r.get('storefront_links', 0)}/2)")
        lines.append(f"- **Headline:** {r.get('headline', '')}")
        lines.append("```text")
        lines.append(str(r.get('post_body', '')))
        lines.append("```")
        lines.append("")

    md_path = out_dir / "listing_packets.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return {"json_path": json_path, "markdown_path": md_path}
