"""Automated Daily 60-Minute Follower & $100/mo Distribution Radar (`engine/growth_radar.py`).

Why passive publishing alone gets ~0 followers on a new profile:
- Supply (`22+` verified Python/SQLite tutorials + `4` `.zip` SKUs) is already built.
- Converting `1` buyer in 24h (`1 x $6.00 = ~$5.36 net USD`) and `14` buyers in 30d
  (`10 x $6.00 + 4 x $14.00 = $116 gross -> ~$105.20 net USD`) requires ~250 targeted daily views
  plus compounding followers across Substack Notes, Medium publications, DEV.to, HN, and Reddit.

This pure-stdlib engine runs automatically inside `autopilot.py run-daily` (and `autopilot.py radar`),
fetching live developer threads from Hacker News Algolia, DEV.to API, and Reddit JSON (with non-blocking
offline fallback), pairing 4 of 5 threads with ZERO-LINK pure stdlib answers (so engineers click your
profile & follow organically — zero spam bans!) and 1 rotating daily flagship community drop, rendered
to an unlisted `noindex` operator desk (`site/radar.html` + `exports/daily_1hr_radar.md`).
"""

from __future__ import annotations

import html
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from engine.config import AppConfig
from engine.db import PipelineDatabase, utc_now_iso
from engine.devto_client import build_ssl_context
from engine.models import ArticleRecord

_RADAR_SSL_CTX = build_ssl_context()
RADAR_USER_AGENT = "FaultlessAI-Radar/1.0 (+https://nuwansaratharusha.github.io/kofi-devto-autopilot)"

PILLAR_REPLY_SNIPPETS: dict[str, dict[str, str]] = {
    "pillar_a": {
        "topic_badge": "AI / Rate Limits / MCP Guardrails",
        "pure_reply": (
            "Two subtle failure modes bite hard here in production Python:\n\n"
            "1. Fixed `2^n` retries wake throttled workers up in lockstep (`HTTP 429` retry storms). Using TCP-style AIMD (`+1` slot on clean rounds, `×0.6` backoff on `429`, `min_limit=1` floor) converges without deadlocking.\n"
            "2. If validating tool JSON in Python, watch out for `isinstance(True, int) == True` (`bool` subclasses `int`), so always guard with `not isinstance(val, bool) and isinstance(val, int)` alongside `Path.resolve()` root checks."
        ),
    },
    "pillar_b": {
        "topic_badge": "SQLite WAL / Queues / Cron Concurrency",
        "pure_reply": (
            "If you're hitting `SQLITE_BUSY` or overlapping cron double-runs on a single node, you usually don't need Redis yet — two stdlib tweaks fix 99% of contention:\n\n"
            "1. Open connections with `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=5000;`.\n"
            "2. Start write transactions with `BEGIN IMMEDIATE` instead of default deferred `BEGIN` (which deadlocks when two readers try upgrading to writers simultaneously), and claim jobs using `lease_expires_at < now` so OOM-killed workers self-heal."
        ),
    },
    "pillar_c": {
        "topic_badge": "Webhooks / Idempotency / Payment Ledgers",
        "pure_reply": (
            "Timestamp windows (`abs(now - ts) <= 300`) alone still allow replay duplicates within the 5-minute window whenever an upstream webhook retries after a timeout.\n\n"
            "Pair `hmac.compare_digest` (supporting both `active_secret` and `previous_secret` during rotation) with an atomic `INSERT INTO webhook_nonces(event_id)` inside the same `BEGIN IMMEDIATE` transaction as your integer-cent ledger write so retries become strict no-ops."
        ),
    },
}

WEEKDAY_COMMUNITY_ROTATION: dict[int, dict[str, str]] = {
    0: {
        "day_name": "Monday",
        "channel": "Reddit r/Python (1.2M devs)",
        "submit_url": "https://www.reddit.com/r/Python/submit",
        "rule": "Post full runnable stdlib breakdown + benchmark numbers in text body; put ONLY 1 ad-free GitHub Pages canonical link at the bottom (never a raw whop.com link).",
    },
    1: {
        "day_name": "Tuesday",
        "channel": "Hacker News — Show HN",
        "submit_url": "https://news.ycombinator.com/submit",
        "rule": "Submit ad-free canonical GitHub Pages URL (`?utm_source=hackernews&utm_medium=show_hn`). Post a calm 4-line technical context comment immediately after submitting.",
    },
    2: {
        "day_name": "Wednesday",
        "channel": "Reddit r/LLMDevs or r/LocalLLaMA",
        "submit_url": "https://www.reddit.com/r/LLMDevs/submit",
        "rule": "Focus on multi-agent SQLite state contention, AIMD 429 control, or MCP tool sandboxing; zero commercial links in the Reddit post itself.",
    },
    3: {
        "day_name": "Thursday",
        "channel": "X (x.com) + LinkedIn Engineering Thread",
        "submit_url": "https://x.com/compose/post",
        "rule": "Post a 2-part zero-hashtag X thread (<= 280 chars/post: Post 1 benchmark hook + canonical link, Post 2 takeaway + 1 utm_source=x CTA) and mirror on LinkedIn.",
    },
    4: {
        "day_name": "Friday",
        "channel": "Reddit r/madeinpython or r/FastAPI",
        "submit_url": "https://www.reddit.com/r/madeinpython/submit",
        "rule": "Share open stdlib architecture pattern + unit-test snippet; answer every technical comment within 2 hours to maximize weekend top-feed placement.",
    },
    5: {
        "day_name": "Saturday",
        "channel": "DEV.to `#discuss` Question Thread + Medium CodeX/Stackademic",
        "submit_url": "https://dev.to/new",
        "rule": "Publish 1 short `#discuss` `#python` architecture question on DEV.to (drives massive comment & follower velocity!) + submit 1 draft from studio.html into CodeX/Stackademic.",
    },
    6: {
        "day_name": "Sunday",
        "channel": "Patreon (29 Warm Subscribers) + Substack Weekly Digest",
        "submit_url": "https://www.patreon.com/NuwansaraT",
        "rule": "Send 1 curated weekly engineering roundup to your warm Patreon + Substack subscribers highlighting top 3 benchmarks + the $6 Complete Python Code Pack.",
    },
}


def _classify_pillar(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("webhook", "hmac", "stripe", "payment", "ledger", "idempoten", "billing", "escrow")):
        return "pillar_c"
    if any(k in low for k in ("sqlite", "queue", "redis", "celery", "cron", "wal", "deadlock", "lock", "postgres", "database")):
        return "pillar_b"
    return "pillar_a"


def _default_json_fetcher(url: str, timeout: float = 6.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": RADAR_USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_RADAR_SSL_CTX) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def discover_live_developer_threads(
    *,
    offline: bool = False,
    fetcher: Callable[[str, float], Any] = _default_json_fetcher,
    max_items: int = 8,
) -> list[dict[str, Any]]:
    """Fetch active developer threads from HN Algolia, DEV.to, and Reddit JSON (graceful fallback)."""
    fallback_threads = [
        {
            "platform": "Hacker News",
            "title": "Ask HN: Lightweight alternatives to Redis/Celery for single-node Python background jobs?",
            "url": "https://news.ycombinator.com/from?site=sqlite.org",
            "points": 42,
            "comments": 29,
            "pillar": "pillar_b",
        },
        {
            "platform": "DEV.to #python",
            "title": "Handling OpenAI & Anthropic HTTP 429 rate limits cleanly in async/threaded Python agents",
            "url": "https://dev.to/t/python",
            "points": 28,
            "comments": 11,
            "pillar": "pillar_a",
        },
        {
            "platform": "Reddit r/LLMDevs",
            "title": "Securing local MCP tool servers against prompt-injected file reads and runaway tool loops",
            "url": "https://www.reddit.com/r/LLMDevs/new/",
            "points": 35,
            "comments": 18,
            "pillar": "pillar_a",
        },
        {
            "platform": "Reddit r/Python",
            "title": "SQLite WAL concurrency gotchas when multiple worker processes write simultaneously",
            "url": "https://www.reddit.com/r/Python/new/",
            "points": 51,
            "comments": 34,
            "pillar": "pillar_b",
        },
        {
            "platform": "DEV.to #security",
            "title": "Idempotent webhook processing & secret rotation without dropping in-flight Stripe/Whop events",
            "url": "https://dev.to/t/security",
            "points": 19,
            "comments": 7,
            "pillar": "pillar_c",
        },
    ]
    if offline:
        return fallback_threads[:max_items]

    collected: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # 1. Hacker News Algolia (recent 72h stories on Python / SQLite / MCP / LLM rate limits)
    try:
        min_ts = int(time.time()) - 72 * 3600
        hn_q = urllib.parse.quote("sqlite OR python OR mcp OR webhook OR rate limit")
        hn_url = f"https://hn.algolia.com/api/v1/search_by_date?tags=story&numericFilters=created_at_i>{min_ts},points>3&query={hn_q}&hitsPerPage=8"
        hn_data = fetcher(hn_url, 6.0)
        for hit in (hn_data.get("hits") or [])[:5]:
            oid = str(hit.get("objectID") or "").strip()
            title = str(hit.get("title") or "").strip()
            if not oid or not title:
                continue
            item_url = f"https://news.ycombinator.com/item?id={oid}"
            if item_url in seen_urls:
                continue
            seen_urls.add(item_url)
            collected.append(
                {
                    "platform": "Hacker News",
                    "title": title,
                    "url": item_url,
                    "points": int(hit.get("points") or 0),
                    "comments": int(hit.get("num_comments") or 0),
                    "pillar": _classify_pillar(title),
                }
            )
    except (OSError, ValueError, KeyError):
        pass

    # 2. DEV.to active Python & AI articles (excluding our own @tharushanuwansara / @faultlessai posts!)
    for tag in ("python", "ai"):
        try:
            dev_url = f"https://dev.to/api/articles?tag={tag}&per_page=8&top=2"
            dev_items = fetcher(dev_url, 6.0)
            if isinstance(dev_items, list):
                for item in dev_items:
                    u_str = str(item.get("url") or "").strip()
                    author_u = str((item.get("user") or {}).get("username") or "").lower()
                    org_u = str((item.get("organization") or {}).get("slug") or "").lower()
                    if not u_str or u_str in seen_urls or author_u == "tharushanuwansara" or org_u == "faultlessai":
                        continue
                    t_str = str(item.get("title") or "").strip()
                    seen_urls.add(u_str)
                    collected.append(
                        {
                            "platform": f"DEV.to #{tag}",
                            "title": t_str,
                            "url": u_str,
                            "points": int(item.get("public_reactions_count") or 0),
                            "comments": int(item.get("comments_count") or 0),
                            "pillar": _classify_pillar(t_str + " " + " ".join(item.get("tag_list") or [])),
                        }
                    )
                    if len(collected) >= max_items + 2:
                        break
        except (OSError, ValueError, KeyError):
            pass

    # 3. Reddit public JSON (`r/Python` + `r/LLMDevs`, <= 2 lightweight requests, 100% non-blocking)
    for sub_name in ("Python", "LLMDevs"):
        if len(collected) >= max_items + 4:
            break
        try:
            r_url = f"https://www.reddit.com/r/{sub_name}/new.json?limit=5"
            r_data = fetcher(r_url, 5.0)
            children = ((r_data.get("data") or {}).get("children") or []) if isinstance(r_data, dict) else []
            for ch in children:
                d = ch.get("data") or {}
                perm = str(d.get("permalink") or "").strip()
                t_str = str(d.get("title") or "").strip()
                if not perm or not t_str:
                    continue
                full_u = f"https://www.reddit.com{perm}"
                if full_u in seen_urls:
                    continue
                seen_urls.add(full_u)
                collected.append(
                    {
                        "platform": f"Reddit r/{sub_name}",
                        "title": t_str,
                        "url": full_u,
                        "points": int(d.get("score") or 0),
                        "comments": int(d.get("num_comments") or 0),
                        "pillar": _classify_pillar(t_str),
                    }
                )
        except (OSError, ValueError, KeyError):
            pass

    if not collected:
        return fallback_threads[:max_items]

    collected.sort(key=lambda x: (x["comments"] * 2 + x["points"]), reverse=True)
    return collected[:max_items]


def _pick_matching_article(articles: list[ArticleRecord], pillar: str) -> Optional[ArticleRecord]:
    matching = [a for a in reversed(articles) if a.pillar == pillar]
    if matching:
        return matching[0]
    return articles[-1] if articles else None


def generate_daily_growth_radar(
    db: PipelineDatabase,
    config: AppConfig,
    *,
    as_of_date: Optional[str] = None,
    offline: bool = False,
    fetcher: Callable[[str, float], Any] = _default_json_fetcher,
) -> dict[str, Any]:
    """Generate `site/radar.html` (`noindex`, unlisted) & `exports/daily_1hr_radar.md` for 60-min execution."""
    eff_date = (as_of_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
    try:
        weekday_idx = datetime.strptime(eff_date[:10], "%Y-%m-%d").weekday()
    except ValueError:
        weekday_idx = datetime.now(timezone.utc).weekday()

    articles = sorted(
        db.list_articles(verified_only=True),
        key=lambda a: (int(a.series_day or 999), a.slug),
    )
    latest_art = articles[-1] if articles else None
    rotation = WEEKDAY_COMMUNITY_ROTATION.get(weekday_idx, WEEKDAY_COMMUNITY_ROTATION[0])

    # Pull live revenue & view totals from SQLite + 3:30 PM Daily $1.00 Budget Window + 24h Reach Forecast
    from engine.daily_budget import compute_daily_budget_status
    from engine.reach_forecast import compute_24h_reach_forecast
    from engine.rich_syndicator import build_x_thread_copy

    orders = db.list_store_orders()
    budget_stat = compute_daily_budget_status(orders, config)
    reach_forecast = compute_24h_reach_forecast(db, config, daily_budget=budget_stat)
    active_cyc = budget_stat["active_cycle"]
    runway_stat = budget_stat["runway"]
    net_cents = sum(int(o.net_cents) for o in orders if not o.refunded and int(o.gross_cents) > 0)
    paid_orders_n = sum(1 for o in orders if not o.refunded and int(o.gross_cents) > 0)
    free_leads_n = sum(1 for o in orders if not o.refunded and int(o.gross_cents) == 0)
    net_usd = round(net_cents / 100.0, 2)
    rem_24h = float(active_cyc["remaining_usd"])
    rem_30d = round(max(0.0, 100.0 - net_usd), 2)

    threads = discover_live_developer_threads(offline=offline, fetcher=fetcher, max_items=5)
    enriched_threads: list[dict[str, Any]] = []
    for idx, th in enumerate(threads):
        p_code = th["pillar"]
        snip_meta = PILLAR_REPLY_SNIPPETS.get(p_code, PILLAR_REPLY_SNIPPETS["pillar_a"])
        matched_art = _pick_matching_article(articles, p_code)
        # Strict Anti-Ban Rule: 4 of 5 replies contain ZERO links (pure technical value -> organic profile clicks/follows!).
        # Only card #1 (idx == 0) includes an optional ad-free canonical GitHub Pages benchmark citation.
        reply_text = snip_meta["pure_reply"]
        if idx == 0 and matched_art is not None:
            reply_text += f"\n\n(Full stdlib benchmark if useful: {matched_art.canonical_url})"
        enriched_threads.append(
            {
                **th,
                "topic_badge": snip_meta["topic_badge"],
                "reply_template": reply_text,
                "zero_link": idx > 0,
            }
        )

    lead_title = latest_art.title if latest_art else "Zero-Dependency Python 3.11 & SQLite WAL Reliability"
    lead_sub = latest_art.subtitle if latest_art else "Deterministic stdlib benchmarks for production AI agents."
    lead_canon = (
        f"{latest_art.canonical_url}?utm_source=community&utm_medium=daily_drop&utm_campaign=radar_{eff_date}"
        if latest_art
        else f"{config.canonical_base_url}/"
    )
    substack_note = (
        f"Production Python reliability rule of thumb:\n\n"
        f"{lead_sub}\n\n"
        f"Just verified [{lead_title}] inside an isolated `python3 -I` sandbox (`0` third-party pip packages). "
        f"Full benchmark + stdlib code on Faultless AI: {config.canonical_base_url}/"
    )
    whop_dm_welcome = (
        "Hey! Saw you grabbed the Free Python Cron & Circuit-Breaker Mini-Kit on Faultless AI — thank you! "
        "Curious what kind of Python / AI workflow you're building right now? "
        "(Also just added Days 19–21 — multi-agent SQLite CAS, AIMD 429 control & MCP sandboxing — into the $6 Complete 21-Day .py Suite if you ever want all 21 modules in one zip.)"
    )
    x_source_art = latest_art or ArticleRecord(
        slug="zero-dependency-python-reliability",
        signal_fingerprint="radar_x_fallback",
        pillar="pillar_a",
        scheduled_slot="Thu",
        title="Zero-Dependency Python 3.11 & SQLite WAL Reliability",
        subtitle="Deterministic stdlib benchmarks for production AI agents.",
        tags=["python", "sqlite"],
        canonical_url=f"{config.canonical_base_url}/",
        markdown_body="",
        word_count=800,
        status="code_verified",
        verification={"code_blocks_tested": 2, "total_duration_ms": 12.0},
        series_day=1,
    )
    x_pkt = build_x_thread_copy(x_source_art, config)
    x_thread_copy = x_pkt["copy"]
    rf_tot = reach_forecast["totals"]
    rf_conv = reach_forecast["conversion_math"]
    rf_imp = rf_tot["impressions"]
    rf_fol = rf_tot["new_followers"]
    rf_prob = rf_conv["hit_1usd_probability_pct"]
    flagship_post_body = (
        f"Title Idea: {lead_title} (Pure Python 3.11+ Stdlib Benchmark)\n\n"
        f"{lead_sub}\n\n"
        f"- Tested inside an isolated `python3 -I` environment (`returncode == 0`, zero pip dependencies).\n"
        f"- Covers deterministic failure-injection + sub-millisecond SQLite WAL / stdlib guardrails.\n\n"
        f"Full runnable code & captured stdout benchmark:\n{lead_canon}"
    )

    # Write Markdown summary (`exports/daily_1hr_radar.md`)
    md_lines = [
        f"# Daily 60-Minute Follower & $100/mo Execution Desk ({eff_date} · {rotation['day_name']})",
        "",
        f"- **Current Net Earned:** `${net_usd:.2f} USD` (`{paid_orders_n}` paid sales, `{free_leads_n}` free Whop leads)",
        f"- **24-Hour `$5+` Net Target:** `1 × $6.00` Complete `.py` Pack = **`~$5.36 net USD`** (`${rem_24h:.2f}` remaining)",
        f"- **30-Day `$100+` Net Target:** `10 × $6.00 + 4 × $14.00 = 14 sales` = **`~$105.20 net USD`** (`${rem_30d:.2f}` remaining)",
        f"- **24h Reach Forecast (`{reach_forecast['hours_remaining']:.1f}h` until 3:30 PM IST):** `{rf_imp['conservative']}-{rf_imp['upside']}` impressions (base `{rf_imp['base']}`), `+{rf_fol['conservative']}-{rf_fol['upside']}` new followers (base `+{rf_fol['base']}`), `$1.00` hit probability `{rf_prob['base']:.1f}%` (`{rf_prob['conservative']:.1f}%-{rf_prob['upside']:.1f}%`)",
        "",
        "## Block 1 (Minutes 0–15): Owned Channels, Substack Note, X Thread & Medium Publication",
        f"1. **Post 1 Substack Note (`substack.com/notes`):**\n\n```text\n{substack_note}\n```\n",
        f"2. **Post 1 Zero-Hashtag 2-Part X Thread (`https://x.com/compose/post` · `<= 280` chars/post):**\n\n```text\n{x_thread_copy}\n```\n",
        f"3. **Submit 1 Lesson from Studio (`{config.canonical_base_url}/studio.html`) to `CodeX` or `Stackademic` (`88K+` followers).**",
        f"4. **Warm Welcome DM to New Free-Kit Downloaders on Whop:**\n\n```text\n{whop_dm_welcome}\n```\n",
        "## Block 2 (Minutes 15–40): 5 Pure Technical Replies on Active Developer Threads (Follower Magnet)",
    ]
    for i, item in enumerate(enriched_threads, start=1):
        md_lines.append(
            f"### {i}. [{item['platform']}] {item['title']} ({item['points']} pts · {item['comments']} comments)\n"
            f"- Open Thread: {item['url']}\n"
            f"- Reply Angle ({'ZERO-LINK Profile Magnet' if item['zero_link'] else 'Includes 1 Canonical Benchmark Link'}):\n\n"
            f"```text\n{item['reply_template']}\n```\n"
        )
    md_lines.extend(
        [
            f"## Block 3 (Minutes 40–60): Today's Rotating Flagship Drop — {rotation['channel']}",
            f"- Submit Page: {rotation['submit_url']}",
            f"- Anti-Ban Rule: {rotation['rule']}",
            f"\n```text\n{flagship_post_body}\n```\n",
        ]
    )
    md_path = config.exports_dir / "daily_1hr_radar.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    # Build unlisted `noindex` `site/radar.html`
    copy_payloads: dict[str, str] = {
        "substack_note": substack_note,
        "x_thread": x_thread_copy,
        "whop_dm": whop_dm_welcome,
        "flagship_post": flagship_post_body,
    }
    thread_cards_html: list[str] = []
    for i, item in enumerate(enriched_threads, start=1):
        key = f"reply_{i}"
        copy_payloads[key] = item["reply_template"]
        badge_cls = "tag-safe" if item["zero_link"] else "tag-canon"
        badge_txt = "Zero-Link Follower Reply" if item["zero_link"] else "1 Canonical Benchmark Link"
        thread_cards_html.append(
            f'<div class="rcard">'
            f'<label class="chk-row"><input type="checkbox" data-task="thread_{i}" /> '
            f'<span><strong>[{html.escape(item["platform"])}]</strong> {html.escape(item["title"])}</span></label>'
            f'<div class="rmeta"><span>{html.escape(item["topic_badge"])}</span> · '
            f'<span>{item["points"]} reactions/pts · {item["comments"]} comments</span> · '
            f'<span class="{badge_cls}">{badge_txt}</span></div>'
            f"<pre>{html.escape(item['reply_template'])}</pre>"
            f'<div class="ractions">'
            f'<a class="rbtn rbtn-primary" href="{html.escape(item["url"], quote=True)}" target="_blank" rel="noopener">1. Open Live Thread ↗</a>'
            f'<button type="button" class="rbtn" data-copy="{key}">2. Copy Technical Reply</button>'
            f"</div></div>"
        )

    safe_json = json.dumps(copy_payloads).replace("</", "<\\/")
    studio_url = f"{config.canonical_base_url}/studio.html"
    radar_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <title>Faultless AI — Daily 60-Min Engineering Triage &amp; Distribution Desk ({html.escape(eff_date)})</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@500;600;700&family=Gilda+Display&family=Inter:wght@400;500;600&display=swap" rel="stylesheet" />
  <style>
    :root {{ --bg: #faf9f5; --surface: #ffffff; --ink: #171717; --muted: #525252; --border: #e5e2da; --accent: #1d4ed8; --ok: #15803d; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: 'Inter', system-ui, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.55; text-align: left; }}
    .wrap {{ max-width: 1040px; margin: 0 auto; padding: 2rem 1.25rem 4rem; }}
    .kicker {{ font-family: 'Cinzel', Georgia, serif; letter-spacing: 0.05em; font-size: 0.85rem; color: var(--muted); text-transform: uppercase; }}
    h1 {{ font-family: 'Gilda Display', Georgia, serif; font-weight: 400; font-size: 2rem; margin: 0.3rem 0 0.9rem; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 0.85rem; margin-bottom: 1.5rem; }}
    .kpi {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem; }}
    .kpi-lbl {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }}
    .kpi-val {{ font-size: 1.45rem; font-weight: 600; margin-top: 0.2rem; }}
    .kpi-sub {{ font-size: 0.82rem; color: var(--muted); margin-top: 0.2rem; }}
    .block-sec {{ margin-top: 1.75rem; }}
    .block-sec h2 {{ font-family: 'Cinzel', Georgia, serif; font-size: 1rem; letter-spacing: 0.04em; border-bottom: 1px solid var(--border); padding-bottom: 0.45rem; }}
    .rcard {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.15rem; margin-top: 0.85rem; }}
    .chk-row {{ display: flex; align-items: flex-start; gap: 0.6rem; cursor: pointer; font-size: 0.98rem; }}
    .chk-row input {{ width: 20px; height: 20px; margin-top: 0.15rem; flex-shrink: 0; }}
    .rmeta {{ font-size: 0.82rem; color: var(--muted); margin: 0.4rem 0 0.6rem 1.85rem; }}
    .tag-safe {{ color: var(--ok); font-weight: 600; }}
    .tag-canon {{ color: var(--accent); font-weight: 600; }}
    pre {{ background: #f5f3ec; border: 1px solid var(--border); border-radius: 6px; padding: 0.75rem; overflow-x: auto; white-space: pre-wrap; font-size: 0.85rem; margin: 0.5rem 0 0.75rem 1.85rem; }}
    .ractions {{ display: flex; flex-wrap: wrap; gap: 0.5rem; margin-left: 1.85rem; }}
    .rbtn {{ min-height: 44px; padding: 0.5rem 0.9rem; border-radius: 6px; border: 1px solid var(--border); background: #f8f7f3; color: var(--ink); font-size: 0.85rem; font-weight: 500; cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; }}
    .rbtn-primary {{ background: #171717; color: #fff; border-color: #171717; }}
    #toast {{ position: fixed; bottom: 1.25rem; right: 1.25rem; background: #171717; color: #fff; padding: 0.7rem 1.1rem; border-radius: 8px; font-size: 0.9rem; opacity: 0; pointer-events: none; transition: opacity 0.18s ease; }}
    #toast.show {{ opacity: 1; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="kicker">Faultless AI · Unlisted Operator Desk ({html.escape(eff_date)} · {html.escape(rotation["day_name"])})</div>
    <h1>Daily 60-Minute Follower &amp; $100/Month Execution Radar</h1>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-lbl">Net Earned Balance</div>
        <div class="kpi-val">${net_usd:.2f} USD</div>
        <div class="kpi-sub">{paid_orders_n} paid orders · {free_leads_n} Whop free leads</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">Daily $1.00 Target (3:30 PM IST)</div>
        <div class="kpi-val">${active_cyc["net_usd"]:.2f} / $1.00</div>
        <div class="kpi-sub">Runway: {runway_stat["days_funded"]:.2f}d · ${rem_24h:.2f} left ({active_cyc["countdown_short"]})</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">30-Day $100+ Net Target</div>
        <div class="kpi-val">14 Total Sales</div>
        <div class="kpi-sub">10 × $6 + 4 × $14 = ~$105.20 net (${rem_30d:.2f} to go)</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">Automated Supply Live</div>
        <div class="kpi-val">{len(articles)} Tutorials</div>
        <div class="kpi-sub">3 new verified posts/day on autopilot</div>
      </div>
      <div class="kpi">
        <div class="kpi-lbl">24h Reach &amp; Follower Forecast</div>
        <div class="kpi-val">{rf_imp["conservative"]}–{rf_imp["upside"]} Views</div>
        <div class="kpi-sub">Base {rf_imp["base"]} views · +{rf_fol["conservative"]}–{rf_fol["upside"]} followers · $1 odds {rf_prob["base"]:.1f}%</div>
      </div>
    </div>

    <section class="block-sec">
      <h2>Minutes 0–15 · Substack Note, X Thread, Medium &amp; Warm Subscribers</h2>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b1_x_thread" /> <span><strong>Post 1 Zero-Hashtag 2-Part X Thread</strong> (<code>&le; 280</code> chars/post, <code>0</code> hashtags, <code>&le; 1</code> <code>utm_source=x</code> link)</span></label>
        <pre>{html.escape(x_thread_copy)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="https://x.com/compose/post" target="_blank" rel="noopener">Open X Compose ↗</a>
          <button type="button" class="rbtn" data-copy="x_thread">Copy X 2-Post Thread</button>
          <a class="rbtn" href="{html.escape(studio_url, quote=True)}" target="_blank" rel="noopener">Open Ordered Studio ↗</a>
        </div>
      </div>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b1_substack" /> <span><strong>Post Today's Substack Note</strong> (reaches non-followers across Substack's AI/Python feed) + import <code>substack_feed.xml</code> if not done yet</span></label>
        <pre>{html.escape(substack_note)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="https://substack.com/notes" target="_blank" rel="noopener">Open Substack Notes ↗</a>
          <button type="button" class="rbtn" data-copy="substack_note">Copy Substack Note</button>
          <a class="rbtn" href="{html.escape(studio_url, quote=True)}" target="_blank" rel="noopener">Open Ordered 01→{len(articles):02d} Rich Studio ↗</a>
        </div>
      </div>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b1_warm" /> <span><strong>Send 1 Warm Welcome / Patreon Release Note</strong> (message new Whop free-kit downloaders + 29 Patreon followers)</span></label>
        <pre>{html.escape(whop_dm_welcome)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="https://whop.com/dashboard/biz_Af4z3lgivbct7t/" target="_blank" rel="noopener">Open Whop Members ↗</a>
          <a class="rbtn" href="https://www.patreon.com/NuwansaraT" target="_blank" rel="noopener">Open Patreon (29 Followers) ↗</a>
          <button type="button" class="rbtn" data-copy="whop_dm">Copy Warm Welcome Note</button>
        </div>
      </div>
    </section>

    <section class="block-sec">
      <h2>Minutes 15–40 · Live Developer Q&amp;A Radar (5 Pure Technical Replies = Daily Followers)</h2>
      {"".join(thread_cards_html)}
    </section>

    <section class="block-sec">
      <h2>Minutes 40–60 · Today's Rotating Flagship Drop: {html.escape(rotation["channel"])}</h2>
      <div class="rcard">
        <label class="chk-row"><input type="checkbox" data-task="b3_flagship" /> <span><strong>Publish Today's Flagship Benchmark</strong> ({html.escape(rotation["rule"])})</span></label>
        <pre>{html.escape(flagship_post_body)}</pre>
        <div class="ractions">
          <a class="rbtn rbtn-primary" href="{html.escape(rotation["submit_url"], quote=True)}" target="_blank" rel="noopener">Open {html.escape(rotation["channel"])} ↗</a>
          <button type="button" class="rbtn" data-copy="flagship_post">Copy Flagship Benchmark Post</button>
        </div>
      </div>
    </section>
  </div>
  <div id="toast" role="status" aria-live="polite"></div>
  <script>
    var PAYLOADS = {safe_json};
    var STORAGE_PREFIX = 'faultless_radar_{html.escape(eff_date)}_';
    var toastEl = document.getElementById('toast');
    var tmr = null;
    function toast(msg) {{
      toastEl.textContent = msg;
      toastEl.classList.add('show');
      if (tmr) clearTimeout(tmr);
      tmr = setTimeout(function() {{ toastEl.classList.remove('show'); }}, 2200);
    }}
    document.querySelectorAll('input[type="checkbox"][data-task]').forEach(function(cb) {{
      var k = STORAGE_PREFIX + cb.getAttribute('data-task');
      try {{ cb.checked = localStorage.getItem(k) === '1'; }} catch (e) {{}}
      cb.addEventListener('change', function() {{
        try {{ localStorage.setItem(k, cb.checked ? '1' : '0'); }} catch (e) {{}}
      }});
    }});
    document.addEventListener('click', function(ev) {{
      var btn = ev.target.closest('button[data-copy]');
      if (!btn) return;
      var k = btn.getAttribute('data-copy');
      if (PAYLOADS[k]) {{
        navigator.clipboard.writeText(PAYLOADS[k]).then(function() {{
          toast('Copied to clipboard!');
        }});
      }}
    }});
  </script>
</body>
</html>
"""
    site_radar_path = config.site_dir / "radar.html"
    site_radar_path.parent.mkdir(parents=True, exist_ok=True)
    site_radar_path.write_text(radar_html, encoding="utf-8")

    exp_radar_html = config.exports_dir / "daily_1hr_radar.html"
    exp_radar_html.write_text(radar_html, encoding="utf-8")

    return {
        "generated_at": utc_now_iso(),
        "date": eff_date,
        "weekday": rotation["day_name"],
        "flagship_channel": rotation["channel"],
        "threads_discovered": len(enriched_threads),
        "radar_html": str(site_radar_path),
        "radar_md": str(md_path),
        "net_usd": net_usd,
        "target_24h_usd": 1.0,
        "daily_cutoff": "15:30 Asia/Colombo",
        "daily_active_net_usd": float(active_cyc["net_usd"]),
        "daily_days_funded": float(runway_stat["days_funded"]),
        "target_30d_net_usd": 105.2,
        "reach_forecast": reach_forecast,
    }
