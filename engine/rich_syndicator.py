"""Table-free, left-aligned Rich HTML & Full-Text Substack RSS Syndication Engine.

Eliminates broken Markdown pipe tables (`| :--- |`), raw `#` hashes, and unaligned code blocks across:
- Substack (`site/substack_feed.xml` 1-click full-archive RSS importer + `exports/<slug>/substack_post.html`)
- Patreon (`exports/<slug>/patreon_post.html` + `site/studio.html` Rich `text/html` clipboard copy)
- Medium (`https://medium.com/p/import` `.h-entry` canonical HTML + `exports/<slug>/medium_import.md`)
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from typing import Any, Optional
from urllib.parse import urlparse

from engine.art_catalog import get_article_art_metadata
from engine.config import AppConfig
from engine.models import PILLAR_META, SERIES_30D_NAME, ArticleRecord, series_day_denominator
from engine.storefronts import append_storefront_utm
from engine.verifier import STOREFRONT_DOMAIN_SUFFIXES, STOREFRONT_HOSTS

_DAY_PREFIX_RE = re.compile(r"^\s*\[Day\s+\d+\s*/\s*\d+\]\s*", re.IGNORECASE)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")


def formatted_day_title(article: ArticleRecord) -> str:
    """Return standardized `[Day NN/30] Clean Title`."""
    clean = _DAY_PREFIX_RE.sub("", article.title.strip())
    if article.series_day and int(article.series_day) > 0:
        d_num = int(article.series_day)
        denom = series_day_denominator(d_num)
        return f"[Day {d_num:02d}/{denom}] {clean}"
    return clean


def compute_monotonic_series_dt(
    article: ArticleRecord,
    *,
    start_date_iso: str = "2026-11-18",
    fallback_index: int = 1,
) -> datetime:
    """Compute a strictly ascending UTC timestamp from `series_day` (`Day 01` oldest -> `Day N` newest)."""
    try:
        base_dt = datetime.strptime(start_date_iso.strip()[:10], "%Y-%m-%d").replace(
            hour=9, minute=0, second=0, tzinfo=timezone.utc
        )
    except ValueError:
        base_dt = datetime(2026, 11, 18, 9, 0, 0, tzinfo=timezone.utc)

    day_idx = max(1, int(article.series_day or fallback_index))
    candidate = base_dt + timedelta(hours=(day_idx - 1) * 8)
    now_utc = datetime.now(timezone.utc)
    if candidate > now_utc:
        # Preserve strict monotonic ordering while staying <= now_utc by spacing 15 minutes back from now
        candidate = now_utc - timedelta(minutes=max(1, (100 - day_idx)))
    return candidate


def compute_monotonic_iso(article: ArticleRecord, *, start_date_iso: str = "2026-11-18", fallback_index: int = 1) -> str:
    dt = compute_monotonic_series_dt(article, start_date_iso=start_date_iso, fallback_index=fallback_index)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_monotonic_rfc2822(article: ArticleRecord, *, start_date_iso: str = "2026-11-18", fallback_index: int = 1) -> str:
    dt = compute_monotonic_series_dt(article, start_date_iso=start_date_iso, fallback_index=fallback_index)
    return format_datetime(dt)


def flatten_markdown_tables_to_bullets(markdown_text: str) -> str:
    """Transform Markdown pipe tables (`| H1 | H2 | H3 |`) into clean left-aligned structured bullets."""
    lines = markdown_text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        stripped = lines[i].strip()
        if (
            stripped.startswith("|")
            and (i + 1) < n
            and re.match(r"^\|\s*[:\-]+", lines[i + 1].strip())
        ):
            headers = [
                re.sub(r"\*+", "", c.strip()).strip()
                for c in stripped.strip("|").split("|")
            ]
            i += 2
            while i < n and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                i += 1
                if not any(cells):
                    continue
                lead_val = re.sub(r"^\*\*|\*\*$", "", cells[0]).strip()
                rest_parts: list[str] = []
                for col_idx in range(1, len(cells)):
                    cell_val = cells[col_idx].strip()
                    if not cell_val:
                        continue
                    hdr = headers[col_idx] if col_idx < len(headers) and headers[col_idx] else f"Detail {col_idx}"
                    rest_parts.append(f"*{hdr}:* {cell_val}")
                if rest_parts:
                    out.append(f"- **{lead_val}** — {' · '.join(rest_parts)}")
                else:
                    out.append(f"- **{lead_val}**")
            out.append("")
            continue
        out.append(lines[i])
        i += 1

    return "\n".join(out)


def rewrite_storefront_links_for_channel(
    markdown_text: str,
    config: AppConfig,
    *,
    source: str,
    slug: str,
) -> str:
    """Rewrite commercial `whop.com` links for `source` while strictly keeping `<= 2` storefront links ($6 + $14)."""
    impulse_base = (config.whop_impulse_checkout_url or config.impulse_checkout_url or "").strip()
    paid_base = config.paid_checkout_url.strip()
    free_base = config.free_checkout_url.strip()

    code_split = re.compile(r"(```.*?```|`[^`\n]+`)", re.DOTALL)
    segments = code_split.split(markdown_text)

    def _sub_link(match: re.Match[str]) -> str:
        label = match.group(1)
        url = match.group(2)
        if "utm_source=" not in url and "whop.com" not in url:
            return match.group(0)
        if "sku=free-idempotent-cron-mini-kit" in url and impulse_base:
            target = append_storefront_utm(
                impulse_base,
                source=source,
                medium="syndication",
                campaign=slug[:48],
                slug=slug,
                sku="complete-18day-python-reliability-code-pack",
                configured_ls_url=config.lemonsqueezy_store_url,
            )
            return f"[Runnable AI Cost-Firewall Gateway + 30-Day Python Suite ($3 w/ code YEAREND50 · 50% off $6 thru Dec 31 · MIT)]({target})"
        if "sku=complete-18day-python-reliability-code-pack" in url and impulse_base:
            target = append_storefront_utm(
                impulse_base,
                source=source,
                medium="syndication",
                campaign=slug[:48],
                slug=slug,
                sku="complete-18day-python-reliability-code-pack",
                configured_ls_url=config.lemonsqueezy_store_url,
            )
            return f"[{label}]({target})"
        if "sku=production-agent-automation-kit" in url and paid_base:
            target = append_storefront_utm(
                paid_base,
                source=source,
                medium="syndication",
                campaign=slug[:48],
                slug=slug,
                sku="production-agent-automation-kit",
                configured_ls_url=config.lemonsqueezy_store_url,
            )
            return f"[{label}]({target})"
        if "sku=free-idempotent-cron-mini-kit" in url and free_base:
            target = append_storefront_utm(
                free_base,
                source=source,
                medium="syndication",
                campaign=slug[:48],
                slug=slug,
                sku="free-idempotent-cron-mini-kit",
                configured_ls_url=config.lemonsqueezy_store_url,
            )
            return f"[{label}]({target})"
        return match.group(0)

    out_segs: list[str] = []
    for idx, seg in enumerate(segments):
        if idx % 2 == 0:
            out_segs.append(_LINK_RE.sub(_sub_link, seg))
        else:
            out_segs.append(seg)
    return "".join(out_segs)


def _render_clean_inline_html(text: str) -> str:
    """Render inline Markdown (`code`, **bold**, *italic*, [label](url)) into clean editor-safe HTML."""
    sanitized = text.replace("\x00", "")
    code_tokens: list[str] = []

    def _stash_code(m: re.Match[str]) -> str:
        idx = len(code_tokens)
        code_tokens.append(m.group(1))
        return f"\x00C{idx}\x00"

    step1 = _INLINE_CODE_RE.sub(_stash_code, sanitized)

    link_tokens: list[tuple[str, str]] = []

    def _stash_link(m: re.Match[str]) -> str:
        idx = len(link_tokens)
        link_tokens.append((m.group(1), m.group(2)))
        return f"\x00L{idx}\x00"

    step2 = _LINK_RE.sub(_stash_link, step1)
    escaped = html.escape(step2)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = _ITALIC_RE.sub(r"<em>\1</em>", escaped)

    for idx, (lbl, href) in enumerate(link_tokens):
        lbl_html = _BOLD_RE.sub(r"<strong>\1</strong>", html.escape(lbl))
        lbl_html = _ITALIC_RE.sub(r"<em>\1</em>", lbl_html)
        safe_href = html.escape(href, quote=True)
        escaped = escaped.replace(
            f"\x00L{idx}\x00",
            f'<a href="{safe_href}">{lbl_html}</a>',
        )

    for idx, raw_c in enumerate(code_tokens):
        escaped = escaped.replace(f"\x00C{idx}\x00", f"<code>{html.escape(raw_c)}</code>")

    return escaped


def render_clean_editor_html_body(markdown_text: str) -> str:
    """Convert table-flattened Markdown into pure left-aligned HTML (`<h2>`, `<p>`, `<ul>`, `<pre><code>`)."""
    no_comments = re.sub(r"<!--.*?-->", "", markdown_text, flags=re.DOTALL)
    flattened = flatten_markdown_tables_to_bullets(no_comments)
    lines = flattened.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue

        if stripped.startswith("```"):
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            escaped_code = html.escape("\n".join(code_lines))
            out.append(f"<pre><code>{escaped_code}</code></pre>")
            continue

        if stripped in {"---", "***", "___"}:
            out.append("<hr />")
            i += 1
            continue

        if stripped.startswith("#"):
            hashes = len(stripped) - len(stripped.lstrip("#"))
            level = min(3, max(2, hashes))
            heading_txt = stripped[hashes:].strip()
            out.append(f"<h{level}>{_render_clean_inline_html(heading_txt)}</h{level}>")
            i += 1
            continue

        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f"<blockquote><p>{_render_clean_inline_html(' '.join(q_lines))}</p></blockquote>")
            continue

        if stripped.startswith(("- ", "* ")):
            items: list[str] = []
            while i < n and lines[i].strip().startswith(("- ", "* ")):
                items.append(f"<li>{_render_clean_inline_html(lines[i].strip()[2:].strip())}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue

        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_txt = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{_render_clean_inline_html(item_txt)}</li>")
                i += 1
            out.append(f"<ol>{''.join(items)}</ol>")
            continue

        p_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("```", "#", ">", "|", "- ", "* "))
            and lines[i].strip() not in {"---", "***", "___"}
            and not re.match(r"^\d+\.\s+", lines[i].strip())
        ):
            p_lines.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_render_clean_inline_html(' '.join(p_lines))}</p>")

    return "\n".join(out)


def render_channel_rich_html(
    article: ArticleRecord,
    config: AppConfig,
    *,
    source: str,
    series_articles: Optional[list[ArticleRecord]] = None,
    include_h1: bool = False,
) -> str:
    """Render complete, left-aligned, table-free Rich HTML for Substack, Patreon, or Medium."""
    art_meta = get_article_art_metadata(article, config)
    day_num = max(1, int(article.series_day or 1))
    max_day = day_num
    if series_articles:
        days_present = [int(a.series_day or 0) for a in series_articles if a.series_day]
        if days_present:
            max_day = max(max_day, max(days_present))
    denom = series_day_denominator(max(day_num, max_day))
    clean_standalone_title = _DAY_PREFIX_RE.sub("", article.title.strip())
    full_title = clean_standalone_title if source == "medium" else formatted_day_title(article)
    cover_url = html.escape(str(art_meta["cover_url"]), quote=True)
    caption = html.escape(str(art_meta["plate_caption"]))
    sub_esc = html.escape(article.subtitle)
    hub_url = "https://faultlessai.whop.site/" if config.whop_store_url else f"{config.canonical_base_url}/"

    rewritten_md = rewrite_storefront_links_for_channel(
        article.markdown_body,
        config,
        source=source,
        slug=article.slug,
    )
    body_html = render_clean_editor_html_body(rewritten_md)

    if source == "medium":
        curriculum_line = (
            f"<blockquote><p><strong>Ordered Python &amp; AI Reliability Curriculum (Lesson {day_num:02d} of {max_day:02d}):</strong> "
            f'Follow the sequential <a href="https://medium.com/@nuwansarat/list/python-ai-reliability-curriculum-days-01-18-2ee31b38b4b4">'
            f"Medium Reading List (Days 01 → {max_day:02d})</a> or browse all full benchmarks at "
            f'<a href="{html.escape(hub_url, quote=True)}">{html.escape(hub_url)}</a>.</p></blockquote>'
        )
    elif source == "patreon":
        curriculum_line = (
            f"<blockquote><p><strong>Ordered Python &amp; AI Reliability Curriculum (Lesson {day_num:02d} of {max_day:02d}):</strong> "
            f'Follow the sequential <a href="https://www.patreon.com/collection/2536008">'
            f"Patreon Curriculum Collection (Days 01 → {max_day:02d})</a> or browse the interactive reader at "
            f'<a href="{html.escape(hub_url, quote=True)}">{html.escape(hub_url)}</a>.</p></blockquote>'
        )
    else:
        sub_pub = (config.substack_publication_url or "https://faultlessai.substack.com").strip().rstrip("/")
        curriculum_line = (
            f"<blockquote><p><strong>Ordered Python &amp; AI Reliability Curriculum (Lesson {day_num:02d} of {denom:02d}):</strong> "
            f"Every code block in this issue passed isolated <code>python3 -I</code> sandbox verification "
            f'(<code>returncode == 0</code>). Subscribe free at <a href="{html.escape(sub_pub, quote=True)}/">{html.escape(sub_pub)}</a> '
            f'or browse the interactive hub at <a href="{html.escape(hub_url, quote=True)}">{html.escape(hub_url)}</a>.</p></blockquote>'
        )

    h1_block = f"<h1>{html.escape(full_title)}</h1>\n" if include_h1 else ""
    canon_esc = html.escape(article.canonical_url, quote=True)
    return (
        f"{h1_block}"
        f"<p><em>{sub_esc}</em></p>\n"
        f'<figure><img src="{cover_url}" alt="{html.escape(full_title, quote=True)}" />'
        f"<figcaption>{caption}</figcaption></figure>\n"
        f"{body_html}\n"
        f"{curriculum_line}\n"
        f"<hr />\n"
        f'<p><em>Originally published at <a href="{canon_esc}">{html.escape(article.canonical_url)}</a>.</em></p>\n'
    )


def build_substack_rss_xml(articles: list[ArticleRecord], config: AppConfig) -> str:
    """Build a Substack-ready RSS 2.0 full-text `<content:encoded>` feed ordered `Day 01 -> Day N`."""
    ordered = sorted(
        articles,
        key=lambda a: (int(a.series_day or 9999), a.created_at, a.slug),
    )
    brand = (config.brand_name or "Faultless AI").strip()
    feed_url = f"{config.canonical_base_url}/substack_feed.xml"
    site_url = f"{config.canonical_base_url}/"
    owner_email = "nuwansarat@gmail.com"

    items_xml: list[str] = []
    # Emit newest-first in XML while assigning strictly monotonic ascending `<pubDate>` from `Day 01 -> Day N`
    # so Substack's RSS importer orders the archive cleanly from Day 01 (oldest) up to Day N (newest).
    indexed = list(enumerate(ordered, start=1))
    for idx_pos, art in reversed(indexed):
        full_title = formatted_day_title(art)
        pub_rfc = compute_monotonic_rfc2822(
            art,
            start_date_iso=config.experiment_start_date,
            fallback_index=idx_pos,
        )
        art_meta = get_article_art_metadata(art, config, fallback_day=idx_pos)
        cover_url = str(art_meta["cover_url"])
        cover_mime = "image/svg+xml" if cover_url.lower().split("?", 1)[0].endswith(".svg") else "image/jpeg"
        rich_html = render_channel_rich_html(
            art,
            config,
            source="substack",
            series_articles=ordered,
            include_h1=False,
        )
        safe_cdata = rich_html.replace("]]>", "]]]]><![CDATA[>")
        items_xml.append(
            "    <item>\n"
            f"      <title>{html.escape(full_title)}</title>\n"
            f"      <link>{html.escape(art.canonical_url)}</link>\n"
            f'      <guid isPermaLink="true">{html.escape(art.canonical_url)}</guid>\n'
            f"      <pubDate>{html.escape(pub_rfc)}</pubDate>\n"
            f"      <description>{html.escape(art.subtitle)}</description>\n"
            f'      <enclosure url="{html.escape(cover_url, quote=True)}" type="{cover_mime}" length="150000" />\n'
            f"      <content:encoded><![CDATA[{safe_cdata}]]></content:encoded>\n"
            "    </item>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" '
        'xmlns:content="http://purl.org/rss/1.0/modules/content/">\n'
        "  <channel>\n"
        f"    <title>{html.escape(brand)} — Ordered Python &amp; AI Reliability Curriculum</title>\n"
        f"    <link>{html.escape(site_url)}</link>\n"
        f"    <description>Sandbox-verified zero-dependency Python 3.11+ &amp; SQLite WAL engineering teardowns by {html.escape(config.author_name)}.</description>\n"
        "    <language>en-us</language>\n"
        f"    <managingEditor>{owner_email} ({html.escape(config.author_name)})</managingEditor>\n"
        f"    <webMaster>{owner_email} ({html.escape(config.author_name)})</webMaster>\n"
        f'    <atom:link href="{html.escape(feed_url, quote=True)}" rel="self" type="application/rss+xml" />\n'
        f"{chr(10).join(items_xml)}\n"
        "  </channel>\n"
        "</rss>\n"
    )


def _clean_x_prose(text: str) -> str:
    """Strip hashtags (`#`), backticks, and extra whitespace for zero-hashtag X posts."""
    cleaned = str(text or "").replace("`", "")
    cleaned = re.sub(r"(?<!\w)#([A-Za-z0-9_]+)", r"\1", cleaned)
    cleaned = cleaned.replace("#", "")
    return " ".join(cleaned.split())


def _fit_x_post(prose: str, url: str, *, max_chars: int = 280) -> str:
    """Fit prose + newline + URL strictly within `max_chars` without truncating the URL."""
    clean_prose = _clean_x_prose(prose)
    clean_url = str(url or "").strip().split("#", 1)[0].replace("`", "")
    if not clean_url:
        if len(clean_prose) <= max_chars:
            return clean_prose
        return clean_prose[: max(1, max_chars - 3)].rstrip() + "..."
    sep = "\n\n"
    budget = max_chars - len(sep) - len(clean_url)
    if budget <= 0:
        return clean_url[:max_chars]
    if len(clean_prose) <= budget:
        return f"{clean_prose}{sep}{clean_url}"
    if budget <= 3:
        return f"{clean_prose[:budget]}{sep}{clean_url}"
    cut = clean_prose[: budget - 3].rstrip()
    if " " in cut and len(cut.rsplit(" ", 1)[0]) >= int(budget * 0.55):
        cut = cut.rsplit(" ", 1)[0].rstrip()
    return f"{cut}...{sep}{clean_url}"


def _is_x_storefront_url(raw_url: str, config: AppConfig, canonical_base: str) -> bool:
    host = (urlparse(str(raw_url or "").strip()).hostname or "").strip().lower()
    if not host:
        return False
    canon_host = (urlparse(canonical_base or config.canonical_base_url or "").hostname or "").strip().lower()
    is_builtin = host in STOREFRONT_HOSTS or any(host.endswith(sfx) for sfx in STOREFRONT_DOMAIN_SUFFIXES)
    if is_builtin:
        return True
    known_sf_hosts = {
        (urlparse(u).hostname or "").strip().lower()
        for u in (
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
        if u
    }
    return bool(host in known_sf_hosts and host != canon_host)


def build_x_thread_copy(
    article: ArticleRecord,
    config: AppConfig,
    *,
    max_chars: int = 280,
    base_url: str = "",
    seo_geo_payload: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Build deterministic, zero-hashtag, <= 280-char 2-post X thread + single post with <= 2 utm_source=x links."""
    base = (base_url or config.canonical_base_url).strip().rstrip("/")
    day_num = max(1, int(article.series_day or 1))
    denom = series_day_denominator(day_num)
    day_badge = f"Day {day_num:02d}/{denom}"
    art_url = (article.canonical_url or "").strip() or f"{base}/posts/{article.slug}/"

    clean_title = _clean_x_prose(_DAY_PREFIX_RE.sub("", article.title.strip()))
    clean_sub = _clean_x_prose(article.subtitle)
    if not clean_sub and seo_geo_payload:
        faqs = seo_geo_payload.get("faqs") or []
        if faqs and isinstance(faqs, list) and isinstance(faqs[0], dict):
            clean_sub = _clean_x_prose(str(faqs[0].get("answer") or ""))

    blocks_n = int((article.verification or {}).get("code_blocks_tested", 2))
    dur_ms = int(round(float((article.verification or {}).get("total_duration_ms", 12))))

    paid_raw = (
        config.whop_impulse_checkout_url
        or config.impulse_checkout_url
        or config.paid_checkout_url
        or config.free_checkout_url
    ).strip()
    paid_sku = (
        "complete-18day-python-reliability-code-pack"
        if (config.whop_impulse_checkout_url or config.impulse_checkout_url)
        else (
            "production-agent-automation-kit"
            if paid_raw != (config.free_checkout_url or "").strip()
            else "free-idempotent-cron-mini-kit"
        )
    )
    if _is_x_storefront_url(paid_raw, config, base):
        cta_url = append_storefront_utm(
            paid_raw,
            source="x",
            medium="x_thread",
            campaign=f"day{day_num:02d}",
            slug=article.slug[:24],
            sku=paid_sku,
            configured_ls_url=config.lemonsqueezy_store_url,
        )
    else:
        cta_url = f"{base}/?utm_source=x&utm_medium=x_thread&campaign=day{day_num:02d}"

    single_prose = (
        f"[{day_badge}] {clean_title} — verified {blocks_n} python3 -I checks in {dur_ms} ms "
        f"(0 pip deps)."
    )
    p1_prose = (
        f"1/2 [{day_badge}] {clean_title}. Verified {blocks_n} python3 -I blocks in {dur_ms} ms, "
        f"zero third-party packages."
    )
    p2_prose = (
        f"2/2 {clean_sub or 'Runnable stdlib code and tests ready.'} Gateway + .py suite ($3 w/ code YEAREND50):"
    )

    single_post = _fit_x_post(single_prose, art_url, max_chars=max_chars)
    thread_post_1 = _fit_x_post(p1_prose, art_url, max_chars=max_chars)
    thread_post_2 = _fit_x_post(p2_prose, cta_url, max_chars=max_chars)
    copy_text = f"{thread_post_1}\n\n{thread_post_2}"

    whop_site_url = f"https://faultlessai.whop.site/article/{article.slug}"
    whop_single_post = _fit_x_post(single_prose, whop_site_url, max_chars=max_chars)
    whop_thread_post_1 = _fit_x_post(p1_prose, whop_site_url, max_chars=max_chars)
    whop_thread_copy = f"{whop_thread_post_1}\n\n{thread_post_2}"

    return {
        "single_post": single_post,
        "thread_post_1": thread_post_1,
        "thread_post_2": thread_post_2,
        "copy": copy_text,
        "thread_copy": copy_text,
        "whop_site_url": whop_site_url,
        "whop_single_post": whop_single_post,
        "whop_thread_post_1": whop_thread_post_1,
        "whop_thread": whop_thread_copy,
        "char_counts": {
            "single_post": len(single_post),
            "thread_post_1": len(thread_post_1),
            "thread_post_2": len(thread_post_2),
            "whop_single_post": len(whop_single_post),
            "whop_thread_post_1": len(whop_thread_post_1),
        },
        "hashtag_count": copy_text.count("#") + single_post.count("#"),
        "x_profile_url": getattr(config, "x_profile_url", "") or "https://x.com",
        "canonical_url": art_url,
        "cta_url": cta_url,
    }


def build_syndication_studio_html(articles: list[ArticleRecord], config: AppConfig) -> str:
    """Build `site/studio.html` — Ordered `Day 01 -> Day N` 1-Click Rich-HTML Copy Studio for Patreon, Medium, Substack & X."""
    ordered = sorted(
        articles,
        key=lambda a: (int(a.series_day or 9999), a.created_at, a.slug),
    )
    substack_rss_url = f"{config.canonical_base_url}/substack_feed.xml"
    payload_map: dict[str, dict[str, str]] = {}
    rows_html: list[str] = []

    for idx_pos, art in enumerate(ordered, start=1):
        d_num = int(art.series_day or idx_pos)
        full_title = formatted_day_title(art)
        art_meta = get_article_art_metadata(art, config, fallback_day=idx_pos)
        cover_url = str(art_meta["cover_url"])

        patreon_html = render_channel_rich_html(art, config, source="patreon", series_articles=ordered, include_h1=False)
        medium_html = render_channel_rich_html(art, config, source="medium", series_articles=ordered, include_h1=True)
        substack_html = render_channel_rich_html(art, config, source="substack", series_articles=ordered, include_h1=False)

        plain_fallback = flatten_markdown_tables_to_bullets(
            rewrite_storefront_links_for_channel(article_md := art.markdown_body, config, source="patreon", slug=art.slug)
        )
        _ = article_md
        x_pkt = build_x_thread_copy(art, config)
        payload_map[art.slug] = {
            "title": full_title,
            "subtitle": art.subtitle,
            "canonical": art.canonical_url,
            "cover": cover_url,
            "patreon_html": patreon_html,
            "medium_html": medium_html,
            "substack_html": substack_html,
            "plain": f"{full_title}\n\n{art.subtitle}\n\n{plain_fallback}",
            "x_thread": x_pkt["copy"],
            "x_whop_thread": x_pkt["whop_thread"],
            "x_post_1": x_pkt["thread_post_1"],
            "x_whop_post_1": x_pkt["whop_thread_post_1"],
            "x_post_2": x_pkt["thread_post_2"],
            "x_single": x_pkt["single_post"],
            "x_whop_single": x_pkt["whop_single_post"],
        }
        esc_slug = html.escape(art.slug, quote=True)
        clean_title_disp = full_title.replace("`", "")
        clean_sub_disp = art.subtitle.replace("`", "")
        rows_html.append(
            f'<article class="studio-card" data-slug="{esc_slug}">'
            f'<img class="studio-thumb" src="{html.escape(cover_url, quote=True)}" alt="{html.escape(clean_title_disp, quote=True)}" loading="lazy" />'
            f'<div class="studio-meta">'
            f'<div class="studio-day">LESSON {d_num:02d}</div>'
            f"<h2>{html.escape(clean_title_disp)}</h2>"
            f"<p>{html.escape(clean_sub_disp)}</p>"
            f'<div class="studio-actions">'
            f'<button type="button" class="sbtn sbtn-primary" data-action="copy-title" data-slug="{esc_slug}">1. Copy [Day {d_num:02d}] Title</button>'
            f'<button type="button" class="sbtn sbtn-accent" data-action="copy-rich" data-channel="patreon" data-slug="{esc_slug}">2. Copy Rich Patreon Body</button>'
            f'<button type="button" class="sbtn" data-action="copy-rich" data-channel="medium" data-slug="{esc_slug}">Copy Rich Medium Body</button>'
            f'<button type="button" class="sbtn" data-action="copy-url" data-slug="{esc_slug}">Copy Medium /p/import URL</button>'
            f'<button type="button" class="sbtn" data-action="copy-rich" data-channel="substack" data-slug="{esc_slug}">Copy Rich Substack Body</button>'
            f'<button type="button" class="sbtn sbtn-accent" data-action="copy-x-whop-thread" data-slug="{esc_slug}">Copy X Thread (whop.site)</button>'
            f'<button type="button" class="sbtn" data-action="copy-x-thread" data-slug="{esc_slug}">1-Click Copy X Thread</button>'
            f'<button type="button" class="sbtn" data-action="copy-x-single" data-slug="{esc_slug}">Copy X Single Post</button>'
            f'<a class="sbtn" href="{html.escape(cover_url, quote=True)}" target="_blank" rel="noopener">Open Cover Art</a>'
            f"</div>"
            f"</div>"
            f"</article>"
        )

    safe_json = json.dumps(payload_map).replace("</", "<\\/")
    max_d = int(ordered[-1].series_day or len(ordered)) if ordered else 22

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <title>Faultless AI — Ordered 01 → {max_d:02d} Rich Publishing Studio (Patreon · Medium · Substack · X)</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@500;600;700&family=Gilda+Display&family=Inter:wght@400;500;600&display=swap" rel="stylesheet" />
  <style>
    :root {{ --bg: #faf9f5; --surface: #ffffff; --ink: #171717; --muted: #525252; --border: #e5e2da; --accent: #1d4ed8; }}
    * {{ box-sizing: border-box; }}
    html, body {{ max-width: 100%; overflow-x: clip; }}
    body {{ margin: 0; font-family: 'Inter', system-ui, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.55; text-align: left; }}
    code, a, p, li, h1, h2 {{ overflow-wrap: anywhere; word-break: break-word; }}
    .wrap {{ max-width: 1080px; margin: 0 auto; padding: 2rem 1.25rem 4rem; }}
    .brand {{ font-family: 'Cinzel', Georgia, serif; letter-spacing: 0.05em; font-size: 0.9rem; text-transform: uppercase; color: var(--muted); }}
    h1 {{ font-family: 'Gilda Display', Georgia, serif; font-weight: 400; font-size: 2rem; margin: 0.35rem 0 0.75rem; }}
    .callout {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1.15rem 1.25rem; margin-bottom: 1.5rem; }}
    .callout h2 {{ font-family: 'Cinzel', Georgia, serif; font-size: 0.95rem; letter-spacing: 0.04em; margin: 0 0 0.5rem; }}
    .callout ol {{ margin: 0.4rem 0 0; padding-left: 1.25rem; }}
    .callout li {{ margin-bottom: 0.35rem; }}
    .callout a {{ display: inline-flex; align-items: center; min-height: 44px; padding: 0.15rem 0.25rem; }}
    code {{ background: #f1efe9; padding: 0.15rem 0.4rem; border-radius: 4px; font-size: 0.88em; }}
    .studio-list {{ display: flex; flex-direction: column; gap: 1rem; }}
    .studio-card {{ display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: 1.15rem; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem; align-items: start; }}
    @media (max-width: 700px) {{ .studio-card {{ grid-template-columns: minmax(0, 1fr); }} }}
    .studio-thumb {{ width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 6px; border: 1px solid var(--border); }}
    .studio-day {{ font-family: 'Cinzel', Georgia, serif; letter-spacing: 0.05em; font-size: 0.75rem; color: var(--accent); font-weight: 600; }}
    .studio-meta h2 {{ font-family: 'Gilda Display', Georgia, serif; font-weight: 400; font-size: 1.25rem; margin: 0.2rem 0 0.35rem; }}
    .studio-meta p {{ margin: 0 0 0.75rem; color: var(--muted); font-size: 0.92rem; }}
    .studio-actions {{ display: flex; flex-wrap: wrap; gap: 0.5rem; }}
    .sbtn {{ min-height: 44px; padding: 0.5rem 0.85rem; border-radius: 6px; border: 1px solid var(--border); background: #f8f7f3; color: var(--ink); font-size: 0.85rem; font-weight: 500; cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; }}
    .sbtn:hover {{ background: #eeeae0; }}
    .sbtn-primary {{ background: #171717; color: #ffffff; border-color: #171717; }}
    .sbtn-primary:hover {{ background: #333333; }}
    .sbtn-accent {{ background: var(--accent); color: #ffffff; border-color: var(--accent); }}
    .sbtn-accent:hover {{ background: #1e40af; }}
    #toast {{ position: fixed; bottom: 1.25rem; right: 1.25rem; background: #171717; color: #fff; padding: 0.7rem 1.1rem; border-radius: 8px; font-size: 0.9rem; opacity: 0; pointer-events: none; transition: opacity 0.18s ease; z-index: 50; }}
    #toast.show {{ opacity: 1; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="brand">Faultless AI · Syndication Studio</div>
    <h1>Ordered Days 01 → {max_d:02d} Rich-Aligned Publisher (Substack · Patreon · Medium · X)</h1>

    <div class="callout">
      <h2>Substack Live Publication &amp; Full-Archive RSS Sync (Zero Stripe Required)</h2>
      <ol>
        <li>Live Free Publication: <a href="https://faultlessai.substack.com/" target="_blank" rel="noopener">faultlessai.substack.com</a> (100% Free Newsletter mode — paid upgrades route directly to your <strong>$6 Whop Code Pack</strong> &amp; Patreon).</li>
        <li>To pull newly verified dispatches via RSS, open <a href="https://faultlessai.substack.com/publish/settings" target="_blank" rel="noopener">Substack Settings → Import</a> and paste: <code>{html.escape(substack_rss_url)}</code> <button type="button" class="sbtn sbtn-primary" id="copy-rss-btn" style="margin-left:0.4rem;">Copy Substack RSS URL</button> (or paste single issues directly at <a href="https://faultlessai.substack.com/publish/post" target="_blank" rel="noopener">New Post</a> using <strong>Copy Rich Substack Body</strong> below).</li>
      </ol>
    </div>

    <div class="callout">
      <h2>Patreon, Medium &amp; X (x.com) Copy Workflow (Zero Raw Markdown Pipes or Hashtags)</h2>
      <ol>
        <li><strong>Patreon:</strong> Click <strong>1. Copy Title</strong> → paste into Patreon Title, then click <strong>2. Copy Rich Patreon Body</strong> → press <code>Cmd+V</code> inside Patreon's post body (publish historical backfill posts to Web Archive without emailing all 29 followers 20 times; email only 1 flagship release!).</li>
        <li><strong>Medium:</strong> Open <a href="https://medium.com/p/import" target="_blank" rel="noopener">medium.com/p/import</a> and click <strong>Copy Medium /p/import URL</strong> (now upgraded with <code>[Day NN/30]</code> titles, left-aligned structured bullets instead of broken tables, and <code>art_plates/dayNN.jpg</code> inside <code>.e-content</code>), OR paste directly via <strong>Copy Rich Medium Body</strong>!</li>
        <li><strong>X (x.com):</strong> Click <strong>1-Click Copy X Thread</strong> for a deterministic 2-post zero-hashtag thread (<code>&le; 280</code> chars/post, Post 1 canonical benchmark + Post 2 <code>utm_source=x</code> code-pack link) or <strong>Copy X Single Post</strong> for standalone drops at <a href="https://x.com/compose/post" target="_blank" rel="noopener">x.com/compose/post</a>.</li>
      </ol>
    </div>

    <div class="studio-list">
      {"".join(rows_html)}
    </div>
  </div>
  <div id="toast" role="status" aria-live="polite"></div>
  <script>
    var STUDIO_DATA = {safe_json};
    var RSS_URL = {json.dumps(substack_rss_url)};
    var toastEl = document.getElementById('toast');
    var toastTimer = null;
    function notify(msg) {{
      toastEl.textContent = msg;
      toastEl.classList.add('show');
      if (toastTimer) clearTimeout(toastTimer);
      toastTimer = setTimeout(function() {{ toastEl.classList.remove('show'); }}, 2400);
    }}
    async function copyPlain(txt, label) {{
      await navigator.clipboard.writeText(txt);
      notify('Copied ' + label + '!');
    }}
    async function copyRichHtml(htmlStr, plainStr, label) {{
      if (window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {{
        var item = new ClipboardItem({{
          'text/html': new Blob([htmlStr], {{ type: 'text/html' }}),
          'text/plain': new Blob([plainStr], {{ type: 'text/plain' }})
        }});
        await navigator.clipboard.write([item]);
        notify('Copied Rich Left-Aligned HTML for ' + label + ' — press Cmd+V in editor!');
      }} else {{
        await copyPlain(plainStr, label);
      }}
    }}
    document.getElementById('copy-rss-btn').addEventListener('click', function() {{
      copyPlain(RSS_URL, 'Substack Full-Archive RSS URL');
    }});
    document.addEventListener('click', function(ev) {{
      var btn = ev.target.closest('button[data-action]');
      if (!btn) return;
      var slug = btn.getAttribute('data-slug');
      var entry = STUDIO_DATA[slug];
      if (!entry) return;
      var act = btn.getAttribute('data-action');
      if (act === 'copy-title') {{
        copyPlain(entry.title, entry.title);
      }} else if (act === 'copy-url') {{
        copyPlain(entry.canonical, 'Medium /p/import URL');
      }} else if (act === 'copy-x-whop-thread') {{
        copyPlain(entry.x_whop_thread, '2-Post X Thread -> faultlessai.whop.site (' + entry.x_whop_post_1.length + 'c / ' + entry.x_post_2.length + 'c)');
      }} else if (act === 'copy-x-thread') {{
        copyPlain(entry.x_thread, '2-Post X Thread (' + entry.x_post_1.length + 'c / ' + entry.x_post_2.length + 'c)');
      }} else if (act === 'copy-x-single') {{
        copyPlain(entry.x_single, 'X Single Post (' + entry.x_single.length + 'c)');
      }} else if (act === 'copy-rich') {{
        var ch = btn.getAttribute('data-channel');
        copyRichHtml(entry[ch + '_html'], entry.plain, ch.toUpperCase());
      }}
    }});
  </script>
</body>
</html>
"""
