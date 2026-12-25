"""Pure-stdlib SEO & GEO (Generative Engine Optimization) engine for Faultless AI."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Mapping, Optional
from urllib.parse import urlparse

from engine.art_catalog import resolve_cover_plate
from engine.models import PILLAR_META, SERIES_30D_NAME, ArticleRecord, series_day_denominator
from engine.rich_syndicator import compute_monotonic_iso, formatted_day_title
from engine.verifier import STOREFRONT_DOMAIN_SUFFIXES, STOREFRONT_HOSTS

AI_CRAWLERS: tuple[str, ...] = (
    "Googlebot",
    "Bingbot",
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "PerplexityBot",
    "Google-Extended",
    "Applebot-Extended",
)

REQUIRED_JSONLD_TYPES: tuple[str, ...] = (
    "TechArticle",
    "FAQPage",
    "BreadcrumbList",
    "Organization",
)

INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
DEFAULT_BASE_URL = "https://nuwansaratharusha.github.io/kofi-devto-autopilot"
DEFAULT_AUTHOR = "Tharusha Nuwansara"
DEFAULT_BRAND = "Faultless AI"
AUTHOR_ENTITY_HOME = "https://nuwansaratharusha.github.io/"
AUTHOR_ENTITY_ID = "https://nuwansaratharusha.github.io/#person"
AUTHOR_IMAGE_URL = "https://avatars.githubusercontent.com/u/228377590?v=4"
AUTHOR_SAME_AS: tuple[str, ...] = (
    "https://www.linkedin.com/in/tharusha-n/",
    "https://github.com/nuwansaratharusha",
    "https://zipsolutions.lk/",
    "https://faultlessai.whop.site/",
    "https://nuwansaratharusha.github.io/kofi-devto-autopilot/",
    "https://github.com/nuwansaratharusha/faultless-guardrails",
    "https://x.com/NuwansaraT",
    "https://medium.com/@nuwansarat",
    "https://dev.to/faultlessai",
    "https://www.patreon.com/NuwansaraT",
    "https://faultlessai.substack.com/",
)


def build_author_person_ld(author_name: str = DEFAULT_AUTHOR) -> dict[str, Any]:
    """Return enriched Schema.org Person JSON-LD linked to Tharusha Nuwansara's canonical @id entity."""
    clean_author = _strip_backticks(author_name or DEFAULT_AUTHOR)
    if clean_author == DEFAULT_AUTHOR:
        return {
            "@type": "Person",
            "@id": AUTHOR_ENTITY_ID,
            "name": clean_author,
            "url": AUTHOR_ENTITY_HOME,
            "image": AUTHOR_IMAGE_URL,
            "jobTitle": "Founder of Zip Solutions & Creator of Faultless AI",
            "worksFor": {
                "@type": "Organization",
                "name": "Zip Solutions",
                "url": "https://zipsolutions.lk/",
            },
            "sameAs": list(AUTHOR_SAME_AS),
        }
    return {
        "@type": "Person",
        "name": clean_author,
    }

DESK_LABELS: dict[str, str] = {
    "pillar_a": "AI Agents",
    "pillar_b": "SQLite & Queues",
    "pillar_c": "Webhooks & Ledgers",
}

_DEFAULT_TOOLKIT_FALLBACK: tuple[dict[str, Any], ...] = (
    {
        "slug": "free-idempotent-cron-mini-kit",
        "title": "Free Idempotent Cron & API Circuit-Breaker Mini-Kit (Python 3.11+ Zero-Dep)",
        "price_usd": 0,
        "summary": "Atomic SQLite WAL lease locking and HTTP exponential-backoff circuit breaker with unittest suite.",
    },
    {
        "slug": "complete-18day-python-reliability-code-pack",
        "title": "Complete 21-Day Python & SQLite Reliability Code Pack (Verified .py Suite)",
        "price_usd": 6,
        "summary": "Unified Python 3.11+ reliability module covering SQLite WAL CAS, AIMD 429 control, MCP sandboxing, and dual-key HMAC.",
    },
    {
        "slug": "production-agent-automation-kit",
        "title": "Production AI Agent & Zero-Cost Backend Reliability Starter Kit (Python + Node/TS + SQL + CI)",
        "price_usd": 14,
        "summary": "Transactional SQLite WAL job queue, Python/Node LLM schema breakers, HMAC webhook verifier, and idempotent SQL ledgers.",
    },
    {
        "slug": "nasio-7day-ai-automation-challenge-pack",
        "title": "7-Day Fault-Tolerant Python & AI Agent Reliability Challenge Pack (7 Daily Labs + Workbook)",
        "price_usd": 15,
        "summary": "Seven runnable Python 3.11+ reliability failure-injection labs with participant workbook and unit tests.",
    },
)

_SCRIPT_TAG_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.DOTALL | re.IGNORECASE)
_JSONLD_SCRIPT_RE = re.compile(
    r'<script\s+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
_ECONTENT_BLOCK_RE = re.compile(
    r'<div\s+class="e-content"[^>]*>(.*?)</article>',
    re.DOTALL | re.IGNORECASE,
)
_HREF_RE = re.compile(r'href="([^"]+)"', re.IGNORECASE)
_MD_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_MD_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def _norm_base_url(base_url: str) -> str:
    cleaned = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    return cleaned or DEFAULT_BASE_URL


def _strip_backticks(value: str) -> str:
    return str(value or "").replace("`", "")


def _clean_plain_text(value: str) -> str:
    text = _MD_COMMENT_RE.sub(" ", str(value or ""))
    text = _MD_FENCE_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = text.replace("**", "").replace("*", "").replace("`", "")
    return " ".join(text.split())


def _extract_prose_summary(article: ArticleRecord) -> str:
    sub = _clean_plain_text(article.subtitle or "")
    first_para = ""
    for line in (article.markdown_body or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith(("#", "```", "|", "- ", "* ", ">", "<!--", "---", "***", "___")):
            continue
        if re.match(r"^\d+\.\s+", s):
            continue
        candidate = _clean_plain_text(s)
        if len(candidate) >= 40:
            first_para = candidate
            break
    if sub and first_para and first_para.lower() not in sub.lower() and len(sub) < 160:
        combined = f"{sub.rstrip('.')} — {first_para}"
    else:
        combined = sub or first_para or _clean_plain_text(article.title)
    if len(combined) > 360:
        combined = combined[:357].rsplit(" ", 1)[0].rstrip(".,;:") + "..."
    return _strip_backticks(combined)


def _article_url(article: ArticleRecord, base: str) -> str:
    canon = (article.canonical_url or "").strip()
    if canon:
        return canon
    return f"{base}/posts/{article.slug}/"


def _topic_query_param(pillar: str) -> str:
    return "pillar_a" if pillar == "pillar_a" else "backend"


def _is_storefront_url(url: str) -> bool:
    host = urlparse(url.strip()).netloc.strip().lower()
    if not host:
        return False
    if host in STOREFRONT_HOSTS:
        return True
    return any(host.endswith(sfx) for sfx in STOREFRONT_DOMAIN_SUFFIXES)


def _select_cluster_siblings(
    article: ArticleRecord,
    all_articles: list[ArticleRecord],
    limit: int = 4,
) -> list[ArticleRecord]:
    seen_slugs: set[str] = {article.slug}
    same_pillar: list[ArticleRecord] = []
    other_pillar: list[ArticleRecord] = []

    for candidate in all_articles:
        if not candidate.slug or candidate.slug in seen_slugs:
            continue
        seen_slugs.add(candidate.slug)
        if candidate.pillar == article.pillar:
            same_pillar.append(candidate)
        else:
            other_pillar.append(candidate)

    same_pillar.sort(key=lambda a: (int(a.series_day or 9999), a.slug))
    other_pillar.sort(key=lambda a: (int(a.series_day or 9999), a.slug))
    return (same_pillar + other_pillar)[:limit]


def build_article_seo_geo_payload(
    article: ArticleRecord,
    all_articles: list[ArticleRecord],
    base_url: str,
    *,
    cover_url: str = "",
    author_name: str = DEFAULT_AUTHOR,
    brand_name: str = DEFAULT_BRAND,
    start_date_iso: str = "2026-11-18",
) -> dict[str, Any]:
    """Build JSON-LD schemas (TechArticle, FAQPage, BreadcrumbList, Organization) & GEO HTML blocks."""
    base = _norm_base_url(base_url)
    meta = PILLAR_META.get(article.pillar, PILLAR_META["pillar_a"])
    pillar_label = _strip_backticks(meta["label"])
    desk_label = _strip_backticks(DESK_LABELS.get(article.pillar, "AI Agents"))
    clean_author = _strip_backticks(author_name or DEFAULT_AUTHOR)
    clean_brand = _strip_backticks(brand_name or DEFAULT_BRAND)

    day_num = int(article.series_day) if article.series_day and int(article.series_day) > 0 else 1
    denom = series_day_denominator(day_num)
    clean_title = _strip_backticks(formatted_day_title(article))
    clean_sub = _strip_backticks(article.subtitle or "")
    thesis = _extract_prose_summary(article)
    art_url = _article_url(article, base)

    eff_cover = (cover_url or "").strip()
    if not eff_cover:
        plate = resolve_cover_plate(day_num)
        eff_cover = f"{base}/{plate['rel_file']}"

    pub_iso = compute_monotonic_iso(
        article,
        start_date_iso=start_date_iso,
        fallback_index=day_num,
    )
    mod_iso = (article.updated_at or "").strip() or pub_iso

    verification = article.verification if isinstance(article.verification, Mapping) else {}
    code_blocks_tested = int(verification.get("code_blocks_tested", 0) or 0)
    duration_ms = float(verification.get("total_duration_ms", 0.0) or 0.0)
    word_count = int(article.word_count or 0)
    clean_tags = [_strip_backticks(str(t).strip()) for t in (article.tags or []) if str(t).strip()][:4]

    if code_blocks_tested > 0:
        verify_answer = (
            f"All {code_blocks_tested} runnable code block(s) executed cleanly in an isolated "
            f"python3 -I sandbox with scrubbed environment variables in {duration_ms:.1f} ms "
            f"across {word_count} prose words."
        )
        verify_badge = f"python3 -I ({code_blocks_tested} blocks, {duration_ms:.1f} ms)"
    else:
        verify_answer = (
            "All runnable Python snippets are written for isolated python3 -I sandbox verification "
            "with scrubbed environment variables and zero third-party packages."
        )
        verify_badge = "python3 -I zero-dependency stdlib"

    faqs: list[dict[str, str]] = [
        {
            "question": f"What production reliability failure does {clean_title} address?",
            "answer": (
                f"{thesis or clean_sub or clean_title} This guide is part of the {pillar_label} "
                f"track (Day {day_num:02d}/{denom}) in {SERIES_30D_NAME}."
            ),
        },
        {
            "question": f"Does {clean_title} require external pip dependencies?",
            "answer": (
                f"No. Every implementation in {clean_brand} runs on the Python 3.11+ standard library "
                "with zero third-party packages, making it safe for cron runners, CI jobs, and minimal containers."
            ),
        },
        {
            "question": "How is the sample code in this article verified?",
            "answer": verify_answer,
        },
        {
            "question": f"How does this dispatch connect to the {desk_label} pillar?",
            "answer": (
                f"It is Day {day_num:02d}/{denom} under {pillar_label} ({desk_label}), "
                f"published canonically at {art_url} with sibling patterns linked in the topic cluster."
            ),
        },
    ]

    topic_param = _topic_query_param(article.pillar)
    pillar_hub_url = f"{base}/?topic={topic_param}"

    tech_article_ld: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": clean_title,
        "description": clean_sub or thesis,
        "datePublished": pub_iso,
        "dateModified": mod_iso,
        "wordCount": word_count,
        "articleSection": pillar_label,
        "keywords": ", ".join(clean_tags) if clean_tags else desk_label,
        "author": build_author_person_ld(clean_author),
        "publisher": {
            "@type": "Organization",
            "name": clean_brand,
            "logo": {
                "@type": "ImageObject",
                "url": f"{base}/logo.png",
            },
        },
        "mainEntityOfPage": art_url,
        "image": eff_cover,
    }

    faq_page_ld: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": _strip_backticks(item["question"]),
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": _strip_backticks(item["answer"]),
                },
            }
            for item in faqs
        ],
    }

    breadcrumb_ld: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": 1,
                "name": "Home",
                "item": f"{base}/",
            },
            {
                "@type": "ListItem",
                "position": 2,
                "name": pillar_label,
                "item": pillar_hub_url,
            },
            {
                "@type": "ListItem",
                "position": 3,
                "name": clean_title,
                "item": art_url,
            },
        ],
    }

    organization_ld: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": clean_brand,
        "url": f"{base}/",
        "logo": f"{base}/logo.png",
        "founder": build_author_person_ld(clean_author),
    }

    citation_summary_html = (
        f'<section class="geo-citation-summary" aria-label="GEO Citation Summary">\n'
        f'  <div class="geo-summary-kicker">{html.escape(pillar_label)} · Day {day_num:02d}/{denom} · Python 3.11+ Stdlib</div>\n'
        f'  <h2>Key Engineering Summary</h2>\n'
        f'  <p>{html.escape(thesis)}</p>\n'
        f'  <dl class="geo-summary-facts">\n'
        f'    <div><dt>Sandbox Verification</dt><dd>{html.escape(verify_badge)}</dd></div>\n'
        f'    <div><dt>Length</dt><dd>{word_count} words</dd></div>\n'
        f'    <div><dt>Canonical Source</dt><dd><a href="{html.escape(art_url, quote=True)}">{html.escape(art_url)}</a></dd></div>\n'
        f'  </dl>\n'
        f'</section>'
    )

    faq_items_html = "\n".join(
        f'    <div class="geo-faq-item">\n'
        f'      <dt>{html.escape(_strip_backticks(item["question"]))}</dt>\n'
        f'      <dd>{html.escape(_strip_backticks(item["answer"]))}</dd>\n'
        f'    </div>'
        for item in faqs
    )
    faq_html = (
        f'<section class="geo-faq" aria-label="Frequently Asked Questions">\n'
        f'  <h2>Frequently Asked Questions</h2>\n'
        f'  <dl class="geo-faq-list">\n'
        f'{faq_items_html}\n'
        f'  </dl>\n'
        f'</section>'
    )

    siblings = _select_cluster_siblings(article, all_articles, limit=4)
    cluster_slugs = [sib.slug for sib in siblings]
    sibling_links_list = [
        f'    <li><a href="../{html.escape(sib.slug, quote=True)}/index.html">'
        f'{html.escape(_strip_backticks(formatted_day_title(sib)))}</a> '
        f'<span class="geo-cluster-pill">({html.escape(_strip_backticks(DESK_LABELS.get(sib.pillar, "AI Agents")))})</span></li>'
        for sib in siblings
    ]
    sibling_links_list.append(
        f'    <li><a href="../../index.html?topic={html.escape(topic_param, quote=True)}">'
        f'Explore all {html.escape(desk_label)} reliability dispatches</a></li>'
    )
    cluster_links_html = (
        f'<nav class="geo-cluster-links" aria-label="Topic Cluster">\n'
        f'  <h2>{html.escape(pillar_label)} — Related Topic Cluster</h2>\n'
        f'  <ul>\n'
        f'{chr(10).join(sibling_links_list)}\n'
        f'  </ul>\n'
        f'</nav>'
    )

    return {
        "json_ld_blocks": [tech_article_ld, faq_page_ld, breadcrumb_ld, organization_ld],
        "citation_summary_html": citation_summary_html,
        "faq_html": faq_html,
        "cluster_links_html": cluster_links_html,
        "faqs": faqs,
        "cluster_slugs": cluster_slugs,
    }


def render_robots_txt(base_url: str) -> str:
    """Generate robots.txt welcoming search engines and AI crawlers with sitemap pointer."""
    base = _norm_base_url(base_url)
    lines: list[str] = []
    for crawler in AI_CRAWLERS:
        lines.append(f"User-agent: {crawler}")
        lines.append("Allow: /")
        lines.append("")
    lines.append("User-agent: *")
    lines.append("Allow: /")
    lines.append("")
    lines.append(f"Sitemap: {base}/sitemap.xml")
    return "\n".join(lines) + "\n"


def _extract_catalog_products(catalog: Any) -> list[dict[str, Any]]:
    if isinstance(catalog, Mapping):
        raw = catalog.get("products") or []
    elif isinstance(catalog, (list, tuple)):
        raw = list(catalog)
    else:
        raw = []

    items: list[dict[str, Any]] = []
    for entry in raw:
        if isinstance(entry, Mapping):
            title = _strip_backticks(str(entry.get("title") or entry.get("slug") or "")).strip()
            if not title:
                continue
            items.append(
                {
                    "slug": str(entry.get("slug") or ""),
                    "title": title,
                    "price_usd": int(entry.get("price_usd", 0) or 0),
                    "summary": _clean_plain_text(str(entry.get("summary") or entry.get("tagline") or "")),
                }
            )
    if not items:
        return [dict(item) for item in _DEFAULT_TOOLKIT_FALLBACK]
    return items


def _sorted_articles_asc(articles: list[ArticleRecord]) -> list[ArticleRecord]:
    return sorted(
        articles,
        key=lambda a: (int(a.series_day or 999999), a.created_at or "", a.slug),
    )


def render_llms_txt(
    articles: list[ArticleRecord],
    base_url: str,
    catalog: Any = None,
) -> str:
    """Generate concise llms.txt index following the llms.txt specification."""
    base = _norm_base_url(base_url)
    products = _extract_catalog_products(catalog)
    ordered = _sorted_articles_asc(articles)

    lines: list[str] = [
        f"# {DEFAULT_BRAND}",
        "",
        (
            "> Zero-dependency Python 3.11+ reliability engineering hub by Tharusha Nuwansara. "
            "Covers fault-tolerant AI agents, transactional SQLite WAL queues, and constant-time HMAC webhooks & ledgers."
        ),
        "",
        "## Reliability Pillars",
        f"- **Fault-Tolerant AI & API Guardrails (`pillar_a`)**: {PILLAR_META['pillar_a']['label']} — {base}/?topic=pillar_a",
        f"- **Transactional SQLite WAL & Zero-Cost Backend Queues (`pillar_b`)**: {PILLAR_META['pillar_b']['label']} — {base}/?topic=backend",
        f"- **Constant-Time HMAC Webhooks, Double-Entry Ledgers & API Security (`pillar_c`)**: {PILLAR_META['pillar_c']['label']} — {base}/?topic=backend",
        "",
        "## Discovery Feeds & Sitemaps",
        f"- [Author Entity Home — {DEFAULT_AUTHOR}]({AUTHOR_ENTITY_HOME}): Official biography, Zip Solutions & Faultless AI ventures, and verified profile graph.",
        "- [Interactive Reader Hub (Whop Site)](https://faultlessai.whop.site/): Live interactive reader mirror for all ordered Python 3.11+ & AI reliability dispatches.",
        f"- [Full LLM Knowledge Index]({base}/llms-full.txt): Complete article summaries, metrics, and FAQs.",
        f"- [XML Sitemap]({base}/sitemap.xml): Canonical URL index for search and AI crawlers.",
        f"- [RSS 2.0 Feed]({base}/feed.xml): Latest Python & AI reliability dispatches.",
        f"- [Substack Full-Text RSS]({base}/substack_feed.xml): Table-free rich syndication feed.",
        f"- [Pinterest Pin RSS]({base}/pinterest_feed.xml): Visual engineering benchmark cards.",
        f"- [JSON Article Catalog]({base}/articles.json): Structured machine-readable article & toolkit catalog.",
        "",
        "## Production Reliability Toolkits",
    ]
    for prod in products:
        price_label = f"${prod['price_usd']}"
        summary = prod["summary"] or "Zero-dependency MIT-licensed Python toolkit."
        lines.append(f"- **{prod['title']}** ({price_label}): {summary}")

    lines.extend(["", "## Published Articles (Day 01 -> Day N)"])
    if not ordered:
        lines.append(f"- [{DEFAULT_BRAND} Web Hub]({base}/): Canonical Python & AI Reliability curriculum.")
    else:
        for art in ordered:
            art_url = _article_url(art, base)
            clean_title = _strip_backticks(formatted_day_title(art))
            clean_sub = _clean_plain_text(art.subtitle or art.title)
            lines.append(f"- [{clean_title}]({art_url}): {clean_sub}")

    return "\n".join(lines) + "\n"


def render_llms_full_txt(
    articles: list[ArticleRecord],
    base_url: str,
    catalog: Any = None,
) -> str:
    """Generate expanded llms-full.txt dossier with summaries, metrics, and FAQs for every article."""
    base = _norm_base_url(base_url)
    ordered = _sorted_articles_asc(articles)
    header = render_llms_txt(ordered, base, catalog=catalog).rstrip("\n")

    sections: list[str] = [header, "", "## Full Article Dossiers"]
    for art in ordered:
        payload = build_article_seo_geo_payload(art, ordered, base)
        art_url = _article_url(art, base)
        clean_title = _strip_backticks(formatted_day_title(art))
        meta = PILLAR_META.get(art.pillar, PILLAR_META["pillar_a"])
        day_num = int(art.series_day) if art.series_day and int(art.series_day) > 0 else 1
        denom = series_day_denominator(day_num)
        verification = art.verification if isinstance(art.verification, Mapping) else {}
        blocks_tested = int(verification.get("code_blocks_tested", 0) or 0)
        duration_ms = float(verification.get("total_duration_ms", 0.0) or 0.0)
        tags = ", ".join(_strip_backticks(t) for t in (art.tags or [])[:4]) or "python"
        thesis = _extract_prose_summary(art)

        sections.extend(
            [
                "",
                f"### {clean_title}",
                f"- Canonical URL: {art_url}",
                f"- Interactive Reader URL: https://faultlessai.whop.site/article/{art.slug}",
                f"- Pillar: {meta['label']} ({art.pillar})",
                f"- Series Position: Day {day_num:02d}/{denom}",
                f"- Tags: {tags}",
                f"- Metrics: {int(art.word_count or 0)} words | {blocks_tested} verified blocks | {duration_ms:.1f} ms",
                f"- Summary: {thesis}",
                "- FAQs:",
            ]
        )
        for faq in payload["faqs"]:
            sections.append(f"  - Q: {faq['question']}")
            sections.append(f"    A: {faq['answer']}")

    return "\n".join(sections) + "\n"


def render_sitemap_xml(articles: list[ArticleRecord], base_url: str) -> str:
    """Generate expanded XML sitemap including posts, llms*.txt, feeds, and articles.json (never radar/studio/dashboard)."""
    base = _norm_base_url(base_url)
    urlset = ET.Element("urlset", {"xmlns": "http://www.sitemaps.org/schemas/sitemap/0.9"})

    root_url = ET.SubElement(urlset, "url")
    ET.SubElement(root_url, "loc").text = f"{base}/"

    for art in articles:
        art_url = _article_url(art, base)
        day_num = int(art.series_day) if art.series_day and int(art.series_day) > 0 else 1
        lastmod_src = (art.updated_at or art.created_at or "").strip()
        if len(lastmod_src) < 10:
            lastmod_src = compute_monotonic_iso(art, fallback_index=day_num)
        u = ET.SubElement(urlset, "url")
        ET.SubElement(u, "loc").text = art_url
        ET.SubElement(u, "lastmod").text = lastmod_src[:10]

    for extra_path in (
        "llms.txt",
        "llms-full.txt",
        "feed.xml",
        "substack_feed.xml",
        "pinterest_feed.xml",
        "articles.json",
    ):
        u = ET.SubElement(urlset, "url")
        ET.SubElement(u, "loc").text = f"{base}/{extra_path}"

    xml_bytes = ET.tostring(urlset, encoding="utf-8", xml_declaration=True)
    return xml_bytes.decode("utf-8") + "\n"


_INDEXNOW_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


def _resolve_indexnow_key(base_url: str, key: str = "") -> str:
    explicit = (key or "").strip()
    if explicit:
        return explicit
    env_val = os.environ.get("INDEXNOW_KEY", "").strip()
    if env_val:
        return env_val
    return hashlib.sha256(_norm_base_url(base_url).encode("utf-8")).hexdigest()[:32]


def _validate_indexnow_key(resolved_key: str) -> str:
    if not _INDEXNOW_KEY_RE.fullmatch(resolved_key):
        raise ValueError(
            f"Invalid IndexNow key {resolved_key!r}: must match [A-Za-z0-9_-]{{8,128}}"
        )
    return resolved_key


def _default_http_post(url: str, body: bytes, headers: dict[str, str], timeout: float = 10.0) -> tuple[int, str]:
    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        try:
            err_body = err.read().decode("utf-8", errors="replace")
        finally:
            err.close()
        return int(err.code), err_body


def submit_indexnow(
    urls: list[str],
    base_url: str,
    key: str = "",
    offline: bool = False,
    *,
    site_dir: Optional[Path] = None,
    http_post: Optional[Callable[..., Any]] = None,
) -> dict[str, Any]:
    """Submit URLs to IndexNow with offline-safe dry-run, subpath keyLocation, and key-file output."""
    base = _norm_base_url(base_url)
    resolved_key = _validate_indexnow_key(_resolve_indexnow_key(base, key=key))

    clean_urls: list[str] = []
    seen: set[str] = set()
    for raw_url in urls:
        u = str(raw_url or "").strip()
        if u and u not in seen:
            seen.add(u)
            clean_urls.append(u)

    key_file_str = ""
    if site_dir is not None:
        site_path = Path(site_dir)
        site_path.mkdir(parents=True, exist_ok=True)
        key_file_path = site_path / f"{resolved_key}.txt"
        key_file_path.write_text(resolved_key, encoding="utf-8")
        key_file_str = str(key_file_path)

    parsed = urlparse(base)
    key_location = f"{base}/{resolved_key}.txt"
    payload = {
        "host": parsed.netloc,
        "key": resolved_key,
        "keyLocation": key_location,
        "urlList": clean_urls,
    }

    if offline:
        return {
            "ok": True,
            "status": "skipped_offline",
            "status_code": 0,
            "submitted": 0,
            "url_count": len(clean_urls),
            "key": resolved_key,
            "key_location": key_location,
            "key_file": key_file_str,
            "payload": payload,
        }

    if not clean_urls:
        return {
            "ok": True,
            "status": "skipped_empty",
            "status_code": 0,
            "submitted": 0,
            "url_count": 0,
            "key": resolved_key,
            "key_location": key_location,
            "key_file": key_file_str,
            "payload": payload,
        }

    poster = http_post or _default_http_post
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}

    try:
        raw_resp = poster(INDEXNOW_ENDPOINT, encoded, headers)
        status_code = 200
        resp_body = ""
        if isinstance(raw_resp, int):
            status_code = raw_resp
        elif isinstance(raw_resp, (tuple, list)) and raw_resp:
            status_code = int(raw_resp[0])
            if len(raw_resp) > 1:
                resp_body = str(raw_resp[1])
        elif isinstance(raw_resp, Mapping):
            status_code = int(raw_resp.get("status", raw_resp.get("status_code", 200)))
            resp_body = str(raw_resp.get("body", ""))
        elif hasattr(raw_resp, "status"):
            status_code = int(getattr(raw_resp, "status"))
            if hasattr(raw_resp, "body"):
                raw_b = getattr(raw_resp, "body")
                resp_body = raw_b.decode("utf-8", errors="replace") if isinstance(raw_b, bytes) else str(raw_b)

        ok = 200 <= status_code < 300
        return {
            "ok": ok,
            "status": "submitted" if ok else "http_error",
            "status_code": status_code,
            "submitted": len(clean_urls) if ok else 0,
            "url_count": len(clean_urls),
            "key": resolved_key,
            "key_location": key_location,
            "key_file": key_file_str,
            "response_body": resp_body[:500],
            "payload": payload,
        }
    except Exception as exc:  # noqa: BLE001 — transient network errors must not abort pipeline
        return {
            "ok": False,
            "status": "error",
            "status_code": 0,
            "submitted": 0,
            "url_count": len(clean_urls),
            "key": resolved_key,
            "key_location": key_location,
            "key_file": key_file_str,
            "error": str(exc),
            "payload": payload,
        }


def _check_robots_agent_allowed(robots_text: str, agent: str) -> bool:
    """Evaluate RFC 9309 grouped User-agent sections; any matching Disallow: / denies access."""
    target = agent.strip().lower()
    groups: list[tuple[set[str], list[tuple[str, str]]]] = []
    current_agents: set[str] = set()
    current_rules: list[tuple[str, str]] = []
    in_rules = False

    for raw_ln in robots_text.splitlines():
        ln = raw_ln.split("#", 1)[0].strip()
        if not ln or ":" not in ln:
            continue
        field, val = ln.split(":", 1)
        field_low = field.strip().lower()
        val_clean = val.strip()
        if field_low == "user-agent":
            if in_rules and current_agents:
                groups.append((current_agents, current_rules))
                current_agents = set()
                current_rules = []
                in_rules = False
            if val_clean:
                current_agents.add(val_clean.lower())
        elif current_agents:
            in_rules = True
            current_rules.append((field_low, val_clean))

    if current_agents:
        groups.append((current_agents, current_rules))

    matched_section = False
    has_allow_root = False
    has_disallow_root = False

    for agents_set, rules in groups:
        if target not in agents_set:
            continue
        matched_section = True
        for field_low, val_clean in rules:
            if field_low == "allow" and val_clean == "/":
                has_allow_root = True
            elif field_low == "disallow" and val_clean == "/":
                has_disallow_root = True

    return matched_section and has_allow_root and not has_disallow_root


def audit_site_seo_geo(
    site_dir: Path,
    articles: Optional[list[ArticleRecord]] = None,
    base_url: str = "",
) -> dict[str, Any]:
    """Audit generated static site for SEO/GEO completeness, crawler access, and HTML invariants."""
    site_path = Path(site_dir)
    errors: list[str] = []
    warnings: list[str] = []

    resolved_base = (base_url or "").strip().rstrip("/")
    if not resolved_base:
        articles_json = site_path / "articles.json"
        if articles_json.is_file():
            try:
                cat = json.loads(articles_json.read_text(encoding="utf-8"))
                resolved_base = str(cat.get("canonical_base_url") or "").strip().rstrip("/")
            except (OSError, ValueError):
                resolved_base = ""

    robots_path = site_path / "robots.txt"
    robots_ok = False
    if not robots_path.is_file():
        errors.append("Missing robots.txt")
    else:
        robots_raw = robots_path.read_text(encoding="utf-8")
        missing_crawlers = [c for c in AI_CRAWLERS if not _check_robots_agent_allowed(robots_raw, c)]
        if missing_crawlers:
            errors.append(f"robots.txt missing Allow: / for crawlers: {', '.join(missing_crawlers)}")
        if not _check_robots_agent_allowed(robots_raw, "*"):
            errors.append("robots.txt missing User-agent: * Allow: /")
        sitemap_lines = [
            ln.split(":", 1)[1].strip()
            for ln in robots_raw.splitlines()
            if ln.strip().lower().startswith("sitemap:")
        ]
        if not sitemap_lines or not any(s.endswith("/sitemap.xml") for s in sitemap_lines):
            errors.append("robots.txt missing valid Sitemap: .../sitemap.xml directive")
        elif resolved_base and not any(s == f"{resolved_base}/sitemap.xml" for s in sitemap_lines):
            errors.append(f"robots.txt Sitemap does not match {resolved_base}/sitemap.xml")
        if not resolved_base and sitemap_lines:
            resolved_base = sitemap_lines[0].removesuffix("/sitemap.xml").rstrip("/")
        if not any(e.startswith("robots.txt") or e == "Missing robots.txt" for e in errors):
            robots_ok = True

    if not resolved_base:
        resolved_base = DEFAULT_BASE_URL

    llms_path = site_path / "llms.txt"
    llms_full_path = site_path / "llms-full.txt"
    llms_raw = ""
    llms_full_raw = ""
    llms_ok = False
    llms_full_ok = False

    if not llms_path.is_file() or not llms_path.read_text(encoding="utf-8").strip():
        errors.append("Missing or empty llms.txt")
    else:
        llms_raw = llms_path.read_text(encoding="utf-8")
        if "pillar_a" not in llms_raw or "pillar_b" not in llms_raw or "pillar_c" not in llms_raw:
            errors.append("llms.txt missing 3-pillar reliability references")
        else:
            llms_ok = True

    if not llms_full_path.is_file() or not llms_full_path.read_text(encoding="utf-8").strip():
        errors.append("Missing or empty llms-full.txt")
    else:
        llms_full_raw = llms_full_path.read_text(encoding="utf-8")
        llms_full_ok = True

    sitemap_path = site_path / "sitemap.xml"
    sitemap_ok = False
    sitemap_locs: set[str] = set()
    if not sitemap_path.is_file():
        errors.append("Missing sitemap.xml")
    else:
        sitemap_raw = sitemap_path.read_text(encoding="utf-8")
        try:
            sm_root = ET.fromstring(sitemap_raw)
            for el in sm_root.iter():
                if el.tag.endswith("loc") and el.text:
                    sitemap_locs.add(el.text.strip())
            for loc in sorted(sitemap_locs):
                path_low = urlparse(loc).path.lower()
                segments = [seg for seg in path_low.split("/") if seg]
                filename = segments[-1] if segments else ""
                in_posts = (len(segments) >= 2 and segments[-2] == "posts") or (
                    len(segments) >= 3 and segments[-3] == "posts" and filename == "index.html"
                )
                if filename in ("radar.html", "studio.html", "dashboard.html"):
                    errors.append(f"sitemap.xml must not include operational page '{filename}'")
                elif filename.startswith("dashboard-") and (filename.endswith(".html") or not in_posts):
                    errors.append(f"sitemap.xml must not include operational page '{filename}'")
            expected_static = (
                f"{resolved_base}/",
                f"{resolved_base}/llms.txt",
                f"{resolved_base}/llms-full.txt",
                f"{resolved_base}/feed.xml",
                f"{resolved_base}/substack_feed.xml",
                f"{resolved_base}/pinterest_feed.xml",
                f"{resolved_base}/articles.json",
            )
            missing_sm = [u for u in expected_static if u not in sitemap_locs]
            if missing_sm:
                errors.append(f"sitemap.xml missing required URLs: {', '.join(missing_sm)}")
            if not any("sitemap.xml" in e for e in errors):
                sitemap_ok = True
        except ET.ParseError as exc:
            errors.append(f"sitemap.xml invalid XML: {exc}")

    post_targets: list[tuple[str, str, Path]] = []
    if articles is not None:
        for art in articles:
            p = site_path / "posts" / art.slug / "index.html"
            post_targets.append((art.slug, _article_url(art, resolved_base), p))
    else:
        posts_dir = site_path / "posts"
        if posts_dir.is_dir():
            for idx_file in sorted(posts_dir.glob("*/index.html")):
                slug = idx_file.parent.name
                post_targets.append((slug, f"{resolved_base}/posts/{slug}/", idx_file))

    if not post_targets:
        errors.append("No post HTML files found to audit")

    posts_passed = 0
    required_og_twitter = (
        'property="og:title"',
        'property="og:description"',
        'property="og:url"',
        'property="og:image"',
        'property="og:type"',
        'property="article:published_time"',
        'property="article:modified_time"',
        'property="article:section"',
        'name="twitter:card"',
        'name="twitter:title"',
        'name="twitter:description"',
        'name="twitter:image"',
    )

    for slug, art_url, post_file in post_targets:
        post_errs: list[str] = []
        if not post_file.is_file():
            errors.append(f"Missing post HTML for '{slug}': {post_file}")
            continue

        if sitemap_locs and art_url not in sitemap_locs:
            post_errs.append(f"Post '{slug}' URL missing from sitemap.xml ({art_url})")
        if llms_raw and slug not in llms_raw and art_url not in llms_raw:
            post_errs.append(f"Post '{slug}' missing from llms.txt")
        if llms_full_raw and slug not in llms_full_raw and art_url not in llms_full_raw:
            post_errs.append(f"Post '{slug}' missing from llms-full.txt")

        post_html = post_file.read_text(encoding="utf-8")
        if post_html.count("<article") != 1:
            post_errs.append(f"Post '{slug}' has <article count={post_html.count('<article')} (expected 1)")
        if "<table" in post_html.lower():
            post_errs.append(f"Post '{slug}' contains forbidden <table> tag")
        if 'rel="canonical"' not in post_html:
            post_errs.append(f"Post '{slug}' missing rel=\"canonical\"")

        no_scripts = _SCRIPT_TAG_RE.sub("", post_html)
        if "`" in no_scripts:
            post_errs.append(f"Post '{slug}' contains raw backtick outside <script>")

        for meta_marker in required_og_twitter:
            if meta_marker not in post_html:
                post_errs.append(f"Post '{slug}' missing meta {meta_marker}")

        for geo_cls in ("geo-citation-summary", "geo-faq", "geo-cluster-links"):
            if geo_cls not in post_html:
                post_errs.append(f"Post '{slug}' missing visible GEO block '{geo_cls}'")

        found_types: set[str] = set()
        for raw_ld in _JSONLD_SCRIPT_RE.findall(post_html):
            try:
                parsed_ld = json.loads(raw_ld)
            except ValueError as exc:
                post_errs.append(f"Post '{slug}' invalid JSON-LD: {exc}")
                continue
            ld_items = parsed_ld if isinstance(parsed_ld, list) else [parsed_ld]
            for obj in ld_items:
                if isinstance(obj, Mapping):
                    t_val = obj.get("@type")
                    if isinstance(t_val, str):
                        found_types.add(t_val)
                    elif isinstance(t_val, list):
                        found_types.update(str(x) for x in t_val)
        missing_ld = [t for t in REQUIRED_JSONLD_TYPES if t not in found_types]
        if missing_ld:
            post_errs.append(f"Post '{slug}' missing JSON-LD @type(s): {', '.join(missing_ld)}")

        econtent_match = _ECONTENT_BLOCK_RE.search(post_html)
        if econtent_match is None:
            post_errs.append(f"Post '{slug}' missing .e-content container")
        else:
            econtent_html = econtent_match.group(1)
            sf_count = sum(
                1
                for raw_href in _HREF_RE.findall(econtent_html)
                if _is_storefront_url(html.unescape(raw_href))
            )
            if sf_count > 2:
                post_errs.append(f"Post '{slug}' .e-content has {sf_count} storefront links (max 2)")

        if not post_errs:
            posts_passed += 1
        else:
            errors.extend(post_errs)

    return {
        "passed": len(errors) == 0,
        "site_dir": str(site_path),
        "base_url": resolved_base,
        "checked_posts": len(post_targets),
        "errors": errors,
        "warnings": warnings,
        "checks": {
            "robots_txt": robots_ok,
            "llms_txt": llms_ok,
            "llms_full_txt": llms_full_ok,
            "sitemap_xml": sitemap_ok,
            "posts_passed": posts_passed,
            "posts_total": len(post_targets),
        },
    }
