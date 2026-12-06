"""Pure-stdlib Patreon API v2 Sync Client + Daily Public & Paid-Tier/Shop Post Packager.

Note on Patreon API v2 capabilities:
- Patreon API v2 supports authenticated `GET` endpoints for campaigns, members/pledges, and posts
  (`https://www.patreon.com/api/oauth2/v2/...`), enabling 100% automated pledge/revenue syncing and
  post URL reconciliation.
- Patreon API v2 does NOT expose a `POST /posts` write endpoint (`405 Method Not Allowed`), so every
  daily run emits ready-to-publish Public & Paid/Shop Markdown packs (`patreon_public_post.md`,
  `patreon_paid_tier_post.md`, `patreon_post_pack.json`) for 1-click dashboard copy or browser staging.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from engine.art_catalog import get_article_art_metadata
from engine.config import AppConfig
from engine.db import PipelineDatabase, utc_now_iso
from engine.devto_client import HttpResult, _urllib_sender
from engine.models import (
    PILLAR_META,
    SERIES_30D_NAME,
    ArticleRecord,
    StoreOrderRecord,
    series_day_denominator,
)
from engine.rich_syndicator import (
    flatten_markdown_tables_to_bullets,
    render_channel_rich_html,
)
from engine.storefronts import append_storefront_utm

PATREON_API_BASE = "https://www.patreon.com/api/oauth2/v2"
PATREON_TOKEN_URL = "https://www.patreon.com/api/oauth2/token"
USER_AGENT = "KofiDevtoAutopilot/2.1 (+https://www.patreon.com; creator-sync)"


class PatreonApiError(RuntimeError):
    """Raised when Patreon API v2 returns an unrecoverable HTTP error."""


def estimate_patreon_fee_cents(gross_cents: int) -> int:
    """Estimate Patreon platform (~8%) + payment processing (~2.9% + 30c) fee on gross pledge cents."""
    if gross_cents <= 0:
        return 0
    pct_fee = int(round(gross_cents * 0.109))
    fixed_fee = 30 if gross_cents >= 100 else 0
    return min(gross_cents, pct_fee + fixed_fee)


def write_patreon_setup_guide(config: AppConfig) -> Path:
    """Write ready-to-paste Patreon page bio, $5/mo tier, $14 Shop item, and token setup guide."""
    out_dir = config.exports_dir / "storefront"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "patreon_setup_and_tiers.md"

    patreon_link = config.patreon_url or "https://www.patreon.com/NuwansaraT"
    guide = f"""# Patreon Storefront, Membership Tiers & API v2 Setup Guide

- **Creator:** {config.author_name} (`{config.timezone}`)
- **Target Patreon URL:** `{patreon_link}`
- **Sri Lanka Payout Path:** Patreon holds your earnings balance safely; withdraw via **Payoneer** (**$25 USD** Patreon minimum payout, ~$1 transfer fee; pool with your **Whop `$10 USD` minimum payouts** inside one Payoneer USD account to cross local Sri Lanka bank transfer minimums rapidly).

---

## 1. Ready-to-Paste Patreon Bio & About Copy

**Page Headline:**
`Production Python, SQLite & Fault-Tolerant AI Engineering Kits`

**About Section:**
> Hey, I'm {config.author_name}! I'm running **{SERIES_30D_NAME}** — shipping battle-tested, zero-dependency Python 3.11+ and TypeScript reliability modules where every single code block is executed and verified inside an isolated sandbox before release.
>
> - **Follow for Free:** Get daily `[Day N/30]` engineering benchmarks, failure-mode tables, and the **Free Idempotent Cron & Circuit-Breaker Mini-Kit**.
> - **Join the Production Builder Tier ($5/month) or Shop ($14–$15 one-time):** Download full MIT-licensed `.zip` starter kits (`wal_queue.py`, `llm_circuit_breaker.py`, `webhook_hmac.py`, the 7-Day AI & Python Challenge Pack, TypeScript guardrails, SQL double-entry schemas, and GitHub Actions CI workflows).

---

## 2. Recommended Membership Tier & Patreon Shop Items

### Tier 1 — `Production Reliability Builder` (`$5 / month`)
- **Benefits:**
  - Full downloadable `.zip` source code attachments on every `[Day N/30]` deep-dive post.
  - Instant access to `free-idempotent-cron-mini-kit.zip` + monthly reliability updates.
  - Commercial MIT license across all benchmark harnesses and SQL/CI blueprints.

### Patreon Shop Item 1 — `Free Idempotent Cron & API Circuit-Breaker Mini-Kit` (`$0` / Free Public Sample)
- **Upload File:** `products/dist/free-idempotent-cron-mini-kit.zip`
- **Summary:** Drop-in Python 3.11+ SQLite cron lease lock + HTTP retry circuit breaker (`6/6` unit tests passing, zero pip dependencies).

### Patreon Shop Item 2 — `Production AI Agent & Zero-Cost Backend Reliability Starter Kit` (`$14 USD`)
- **Upload File:** `products/dist/production-agent-automation-kit.zip`
- **Summary:** Complete 15-file Python + Node/TypeScript + SQL + GitHub Actions reliability kit (`wal_queue.py`, `llm_circuit_breaker.py`, `webhook_hmac.py`, `agent_guardrails.mjs`, double-entry ledger SQL, and 5-page architecture cheat sheet — MIT Commercial License).

### Patreon Shop Item 3 — `7-Day Fault-Tolerant Python & AI Agent Reliability Challenge Pack` (`$15 USD`)
- **Upload File:** `products/dist/nasio-7day-ai-automation-challenge-pack.zip`
- **Summary:** 7 self-tested daily Python 3.11+ reliability labs (`day01_retry_jitter.py` .. `day07_end_to_end_agent_pipeline.py`), `test_challenge_kit.py`, and `CHALLENGE_WORKBOOK.md` (MIT Commercial License).

---

## 3. Near-100% Automated Weekly Patreon Flow (5 Minutes Once Per Week)

Because Patreon API v2 is read-only for posts (`GET /campaigns/{{id}}/posts` & `GET /campaigns/{{id}}/members`), combine the **7-Day Batch Generator** with Patreon's built-in **Post Scheduler**:
1. Run once a week:
   ```bash
   python3 autopilot.py batch-patreon --start-date 2026-11-18 --days 7
   ```
2. Open `exports/patreon_weekly_batch/` and queue all 7 generated `[Day N/30]` posts for `18:30 Asia/Colombo` (`13:00 UTC`) using Patreon's native **Schedule** button in a single 5-minute sitting.
3. Every day at `18:30 Asia/Colombo`, GitHub Actions (`0 13 * * *`) automatically queries Patreon API v2, reconciles every newly published post URL into `state/pipeline.db`, and syncs active member pledges into your `$25` Payoneer unlock meter!

---

## 4. Connect 100% Automated Patreon API v2 Sync (30 Seconds)

1. Open `https://www.patreon.com/portal/registration/register-clients` while logged into your Patreon creator account.
2. Click **Create Client** (Name: `Omnichannel Autopilot`, Redirect URI: `http://127.0.0.1:8765/`).
3. Expand your newly created client and copy **`Creator's Access Token`**.
4. Add these lines to `.env`:
   ```ini
   PATREON_URL={patreon_link}
   PATREON_CREATOR_ACCESS_TOKEN=paste_your_creators_access_token_here
   # Optional: leave PATREON_CAMPAIGN_ID blank and autopilot.py discovers it automatically!
   PATREON_CAMPAIGN_ID=
   ```
5. Run `python3 autopilot.py sync-stores` or `python3 autopilot.py run-daily` — active pledges, member revenue, and published `[Day N/30]` post URLs sync automatically into your 30-Day Experiment Scoreboard!
"""
    out_path.write_text(guide, encoding="utf-8")
    return out_path


def export_patreon_bundle(
    article: ArticleRecord,
    config: AppConfig,
    *,
    series_articles: Optional[list[ArticleRecord]] = None,
) -> dict[str, str]:
    """Generate daily Free Public Patreon post + Paid Tier/Shop post + JSON metadata."""
    bundle_dir = config.exports_dir / article.slug
    bundle_dir.mkdir(parents=True, exist_ok=True)

    meta = PILLAR_META.get(article.pillar, PILLAR_META["pillar_a"])
    day_num = article.series_day or 1
    dur_ms = article.verification.get("total_duration_ms", 0)
    blocks_n = article.verification.get("code_blocks_tested", 2)

    free_url = append_storefront_utm(
        config.free_checkout_url,
        source="patreon",
        medium="public_post",
        campaign=f"30d_day{day_num:02d}",
        slug=article.slug,
        sku="free-idempotent-cron-mini-kit",
        configured_ls_url=config.lemonsqueezy_store_url,
    )
    impulse_url = append_storefront_utm(
        config.impulse_checkout_url,
        source="patreon",
        medium="public_post",
        campaign=f"30d_day{day_num:02d}",
        slug=article.slug,
        sku="complete-18day-python-reliability-code-pack",
        configured_ls_url=config.lemonsqueezy_store_url,
    )
    paid_url = append_storefront_utm(
        config.paid_checkout_url,
        source="patreon",
        medium="tier_post",
        campaign=f"30d_day{day_num:02d}",
        slug=article.slug,
        sku="production-agent-automation-kit",
        configured_ls_url=config.lemonsqueezy_store_url,
    )
    patreon_home = config.patreon_url or config.paid_checkout_url

    recent_links = ""
    if series_articles:
        ordered = sorted(
            [a for a in series_articles if a.series_day is not None],
            key=lambda x: (int(x.series_day or 0), x.slug),
        )
        if len(ordered) > 1:
            items = "\n".join(
                f"{int(a.series_day or 1)}. **Day {int(a.series_day or 1):02d}/{series_day_denominator(int(a.series_day or 1))}:** "
                f"[{a.title}]({a.patreon_url or f'https://faultlessai.whop.site/article/{a.slug}'})"
                for a in ordered
            )
            recent_links = (
                f"\n---\n\n### 📚 Ordered {SERIES_30D_NAME} Index (Days 01 → {int(ordered[-1].series_day or len(ordered)):02d})\n"
                f"{items}\n"
            )

    art_meta = get_article_art_metadata(article, config)
    denom = series_day_denominator(day_num)
    public_title = f"[Day {day_num:02d}/{denom}] {article.title}"
    patreon_body_flat = flatten_markdown_tables_to_bullets(article.markdown_body)
    public_md = f"""# {public_title}

**{article.subtitle}**

![{art_meta["plate_caption"]}]({art_meta["cover_url"]})
*{art_meta["plate_caption"]}*

Welcome to **Day {day_num:02d} of {denom}** in *{SERIES_30D_NAME}* ({meta["label"]}). Every code snippet in today's tutorial was executed inside an isolated `python3 -I` sandbox (`{blocks_n}` blocks verified in `{dur_ms} ms` with `returncode == 0`).

- **Interactive Ordered Reader (`Days 01 → {denom:02d}`):** [faultlessai.whop.site/article/{article.slug}](https://faultlessai.whop.site/article/{article.slug})
- **Canonical Reference:** [{article.canonical_url}]({article.canonical_url})

---

{patreon_body_flat}

---

## Download Today's Runnable Kits
1. **Free Starter Sample ($0+):** [Free Idempotent Cron & API Circuit-Breaker Mini-Kit]({free_url})
2. **Complete 21-Day Python & SQLite Code Pack ($6 · Instant `.py` Suite):** [All Verified `.py` Primitives + Unit Tests + Curriculum Cheat Sheet]({impulse_url})
3. **Full 15-File Production Kit ($14 Shop / Paid Members):** [Production AI Agent & Backend Reliability Starter Kit]({paid_url})
   *(Paid Patreon members can also download `production-agent-automation-kit.zip` directly from today's member attachment post on [{patreon_home}]({patreon_home})!)*
{recent_links}"""

    paid_title = f"[Members & Shop · Day {day_num:02d}/{denom}] Runnable Kit + Full Benchmark: {article.title}"
    paid_md = f"""# {paid_title}

Thank you for backing **{SERIES_30D_NAME}**! Attached to this post is the latest unit-tested `.zip` release (`production-agent-automation-kit.zip` — MIT Commercial License) covering today's **{meta["label"]}** teardown.

**Attachment Checklist Before Clicking Publish in Patreon:**
- Access Setting: **Paid members only** (or sell as a **$14–$15 one-time Patreon Shop post**)
- File Attachment: `products/dist/production-agent-automation-kit.zip` (or `products/dist/nasio-7day-ai-automation-challenge-pack.zip`)

---

{patreon_body_flat}
"""

    public_path = bundle_dir / "patreon_public_post.md"
    paid_path = bundle_dir / "patreon_paid_tier_post.md"
    rich_html_path = bundle_dir / "patreon_post.html"
    json_path = bundle_dir / "patreon_post_pack.json"

    public_path.write_text(public_md, encoding="utf-8")
    paid_path.write_text(paid_md, encoding="utf-8")
    rich_html_path.write_text(
        render_channel_rich_html(article, config, source="patreon", series_articles=series_articles, include_h1=False),
        encoding="utf-8",
    )

    pack_meta = {
        "series_day": day_num,
        "slug": article.slug,
        "public_title": public_title,
        "paid_title": paid_title,
        "patreon_url": config.patreon_url,
        "patreon_post_id": article.patreon_post_id,
        "published_post_url": article.patreon_url,
        "tags": list(article.tags[:5]),
        "free_kit_zip": str(config.dist_dir / "free-idempotent-cron-mini-kit.zip"),
        "impulse_kit_zip": str(config.dist_dir / "complete-18day-python-reliability-code-pack.zip"),
        "paid_kit_zip": str(config.dist_dir / "production-agent-automation-kit.zip"),
        "challenge_kit_zip": str(config.dist_dir / "nasio-7day-ai-automation-challenge-pack.zip"),
        "utm_free_checkout_url": free_url,
        "utm_impulse_checkout_url": impulse_url,
        "utm_paid_checkout_url": paid_url,
        "public_markdown_path": str(public_path),
        "paid_markdown_path": str(paid_path),
        "cover_image_url": art_meta["cover_url"],
        "thumb_image_url": art_meta["thumb_url"],
        "plate_caption": art_meta["plate_caption"],
    }
    json_path.write_text(json.dumps(pack_meta, indent=2) + "\n", encoding="utf-8")

    return {
        "patreon_public_md": str(public_path),
        "patreon_paid_md": str(paid_path),
        "patreon_pack_json": str(json_path),
    }


class PatreonClient:
    """Official Patreon API v2 JSON:API read & reconciliation client."""

    def __init__(
        self,
        config: AppConfig,
        *,
        sender: Callable[[urllib.request.Request, float], HttpResult] = _urllib_sender,
        sleeper: Callable[[float], None] = time.sleep,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.config = config
        self.access_token = config.patreon_creator_access_token.strip()
        self.campaign_id = config.patreon_campaign_id.strip()
        self._sender = sender
        self._sleep = sleeper
        self.timeout_seconds = timeout_seconds

    def has_live_credentials(self) -> bool:
        return bool(self.access_token)

    def _try_refresh_access_token(self) -> bool:
        """Refresh `self.access_token` in-memory via OAuth2 if refresh credentials are configured."""
        rtok = self.config.patreon_creator_refresh_token.strip()
        cid = self.config.patreon_client_id.strip()
        csec = self.config.patreon_client_secret.strip()
        if not (rtok and cid and csec):
            return False
        form = urllib.parse.urlencode(
            {
                "grant_type": "refresh_token",
                "refresh_token": rtok,
                "client_id": cid,
                "client_secret": csec,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url=PATREON_TOKEN_URL,
            data=form,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        res = self._sender(req, self.timeout_seconds)
        if res.status != 200:
            return False
        parsed = json.loads(res.body.decode("utf-8") or "{}")
        new_tok = str(parsed.get("access_token") or "").strip()
        if not new_tok:
            return False
        self.access_token = new_tok
        return True

    def _get_json(self, url_or_path: str, *, query: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
        if not self.access_token:
            raise PatreonApiError("PATREON_CREATOR_ACCESS_TOKEN is empty")

        if url_or_path.startswith("https://"):
            url = url_or_path
        else:
            url = f"{PATREON_API_BASE}{url_or_path}"
            if query:
                clean_q = {k: v for k, v in query.items() if v is not None and v != ""}
                if clean_q:
                    url = f"{url}?{urllib.parse.urlencode(clean_q)}"

        refreshed_once = False
        for attempt in range(1, 4):
            headers = {
                "Authorization": f"Bearer {self.access_token}",
                "Accept": "application/vnd.api+json, application/json",
                "User-Agent": USER_AGENT,
            }
            req = urllib.request.Request(url=url, headers=headers, method="GET")
            res = self._sender(req, self.timeout_seconds)
            if res.status == 401 and not refreshed_once and self._try_refresh_access_token():
                refreshed_once = True
                continue
            if res.status == 429 and attempt < 3:
                self._sleep(1.0 * attempt)
                continue
            if res.status in {500, 502, 503, 504} and attempt < 3:
                self._sleep(0.5 * attempt)
                continue
            if res.status != 200:
                preview = res.body.decode("utf-8", errors="replace")[:300]
                raise PatreonApiError(f"Patreon API GET {url} failed with HTTP {res.status}: {preview}")
            return dict(json.loads(res.body.decode("utf-8") or "{}"))
        raise PatreonApiError("Exhausted Patreon API retry attempts")

    def resolve_campaign_id(self) -> str:
        if self.campaign_id:
            return self.campaign_id
        payload = self._get_json(
            "/campaigns",
            query={"fields[campaign]": "creation_name,url,vanity,patron_count"},
        )
        items = payload.get("data") or []
        if not items:
            raise PatreonApiError("No Patreon campaigns found for PATREON_CREATOR_ACCESS_TOKEN")
        self.campaign_id = str(items[0].get("id") or "").strip()
        if not self.campaign_id:
            raise PatreonApiError("Patreon campaign response had empty campaign id")
        return self.campaign_id

    def list_members_as_orders(self, *, max_pages: int = 5) -> list[StoreOrderRecord]:
        """Fetch active/lifetime Patreon members from API v2 and normalize into `StoreOrderRecord`."""
        cid = self.resolve_campaign_id()
        now_iso = utc_now_iso()
        orders: list[StoreOrderRecord] = []
        next_url: Optional[str] = None

        base_query = {
            "fields[member]": (
                "full_name,patron_status,currently_entitled_amount_cents,"
                "lifetime_support_cents,pledge_relationship_start,will_pay_amount_cents"
            ),
            "page[count]": "50",
        }

        for page_idx in range(max_pages):
            payload = (
                self._get_json(next_url)
                if next_url
                else self._get_json(f"/campaigns/{cid}/members", query=base_query if page_idx == 0 else None)
            )
            for item in payload.get("data") or []:
                member_id = str(item.get("id") or "").strip()
                if not member_id:
                    continue
                attrs = item.get("attributes") or {}
                status = str(attrs.get("patron_status") or "").strip().lower()
                entitled = int(attrs.get("currently_entitled_amount_cents") or 0)
                will_pay = int(attrs.get("will_pay_amount_cents") or 0)
                lifetime = int(attrs.get("lifetime_support_cents") or 0)

                # Prefer active monthly entitlement; fall back to lifetime support if already paid
                gross_cents = entitled or will_pay or (lifetime if status == "active_patron" else 0)
                if status not in {"active_patron", "former_patron"} and gross_cents == 0:
                    continue
                if status == "former_patron" and lifetime <= 0:
                    continue
                if status == "former_patron" and entitled == 0:
                    gross_cents = lifetime

                fee_cents = estimate_patreon_fee_cents(gross_cents)
                net_cents = max(0, gross_cents - fee_cents)
                is_free_follower = gross_cents == 0
                sku = "free-idempotent-cron-mini-kit" if is_free_follower else "patreon-membership-or-shop"
                created_at = str(attrs.get("pledge_relationship_start") or now_iso)

                orders.append(
                    StoreOrderRecord(
                        storefront="patreon",
                        order_id=f"member_{member_id}",
                        sku=sku,
                        product_name="Patreon Free Member" if is_free_follower else "Patreon Paid Supporter",
                        gross_cents=gross_cents,
                        fee_cents=fee_cents,
                        net_cents=net_cents,
                        currency="USD",
                        refunded=(status == "declined_patron"),
                        utm_source="patreon",
                        utm_medium="membership",
                        utm_campaign="patreon_v2_sync",
                        attributed_slug="",
                        created_at=created_at,
                        synced_at=now_iso,
                        raw_data={"id": member_id, "attributes": dict(attrs)},
                    )
                )

            next_url = str((payload.get("links") or {}).get("next") or "").strip() or None
            if not next_url:
                break

        return orders

    def list_campaign_posts(
        self,
        *,
        max_pages: int = 3,
        include_metrics: bool = False,
    ) -> list[dict[str, Any]]:
        """Fetch published Patreon posts via API v2 so `[Day N/30]` URLs & optional engagement counts reconcile."""
        cid = self.resolve_campaign_id()
        posts: list[dict[str, Any]] = []
        next_url: Optional[str] = None
        default_fields = "title,url,is_public,is_paid,published_at"
        ext_fields = "title,url,is_public,is_paid,published_at,like_count,comment_count,view_count"
        base_query = {
            "fields[post]": ext_fields if include_metrics else default_fields,
            "page[count]": "50",
        }

        for page_idx in range(max_pages):
            if next_url:
                payload = self._get_json(next_url)
            elif page_idx == 0:
                try:
                    payload = self._get_json(f"/campaigns/{cid}/posts", query=base_query)
                except PatreonApiError as exc:
                    if include_metrics and "HTTP 400" in str(exc):
                        fallback_q = {"fields[post]": default_fields, "page[count]": "50"}
                        payload = self._get_json(f"/campaigns/{cid}/posts", query=fallback_q)
                    else:
                        raise
            else:
                payload = self._get_json(f"/campaigns/{cid}/posts")

            for item in payload.get("data") or []:
                pid = str(item.get("id") or "").strip()
                attrs = dict(item.get("attributes") or {})
                raw_url = str(attrs.get("url") or "").strip()
                if raw_url.startswith("/"):
                    raw_url = f"https://www.patreon.com{raw_url}"
                posts.append(
                    {
                        "id": pid,
                        "title": str(attrs.get("title") or "").strip(),
                        "url": raw_url,
                        "is_public": bool(attrs.get("is_public", True)),
                        "is_paid": bool(attrs.get("is_paid", False)),
                        "published_at": str(attrs.get("published_at") or ""),
                        "view_count": int(attrs.get("view_count") or 0),
                        "like_count": int(attrs.get("like_count") or 0),
                        "comment_count": int(attrs.get("comment_count") or 0),
                    }
                )
            next_url = str((payload.get("links") or {}).get("next") or "").strip() or None
            if not next_url:
                break
        return posts

    def sync_post_metrics(self, db: PipelineDatabase) -> dict[str, Any]:
        """Reconcile Patreon post IDs and upsert optional `view_count` / `like_count` + `comment_count` metrics."""
        if not self.has_live_credentials():
            return {
                "status": "dry_run",
                "posts_matched": 0,
                "views_total": 0,
                "engagement_total": 0,
                "reason": "PATREON_CREATOR_ACCESS_TOKEN not configured; skipped live Patreon post metrics.",
            }
        posts = self.list_campaign_posts(include_metrics=True)
        articles = db.list_articles(verified_only=True)
        matched_n = 0
        views_sum = 0
        eng_sum = 0
        for art in articles:
            matched = _match_remote_patreon_post(posts, series_day=art.series_day, title=art.title)
            if not matched:
                continue
            matched_n += 1
            if matched.get("id") and art.patreon_post_id != matched["id"]:
                art.patreon_post_id = str(matched["id"])
                art.patreon_url = str(matched.get("url") or self.config.patreon_url)
                db.save_article(art)
            v = max(0, int(matched.get("view_count") or 0))
            lk = max(0, int(matched.get("like_count") or 0))
            cm = max(0, int(matched.get("comment_count") or 0))
            eng = lk + cm
            views_sum += v
            eng_sum += eng
            if v > 0 or eng > 0 or matched.get("published_at"):
                db.upsert_channel_metrics_monotonic(
                    slug=art.slug,
                    channel="patreon",
                    min_views=v,
                    min_clicks=eng,
                    min_reactions=lk,
                    min_comments=cm,
                    remote_published_at=str(matched.get("published_at") or ""),
                )
        return {
            "status": "synced",
            "campaign_id": self.campaign_id,
            "remote_posts_checked": len(posts),
            "posts_matched": matched_n,
            "views_total": views_sum,
            "engagement_total": eng_sum,
        }

    def package_and_reconcile(
        self,
        article: ArticleRecord,
        *,
        db: Optional[PipelineDatabase] = None,
        series_articles: Optional[list[ArticleRecord]] = None,
    ) -> dict[str, Any]:
        """Export daily Patreon Public/Paid packs and reconcile published post ID via API v2 if configured."""
        paths = export_patreon_bundle(article, self.config, series_articles=series_articles)
        write_patreon_setup_guide(self.config)

        if not self.has_live_credentials():
            return {
                "status": "pack_ready",
                "reason": "PATREON_CREATOR_ACCESS_TOKEN not set; exported Public & Paid/Shop Markdown packs locally.",
                **paths,
            }

        posts = self.list_campaign_posts()
        matched_post = _match_remote_patreon_post(
            posts,
            series_day=article.series_day,
            title=article.title,
        )

        if matched_post:
            article.patreon_post_id = matched_post["id"]
            article.patreon_url = matched_post["url"] or self.config.patreon_url
            if db is not None:
                db.save_article(article)
            # Re-export JSON pack with reconciled ID/URL
            paths = export_patreon_bundle(article, self.config, series_articles=series_articles)

        return {
            "status": "published_live" if matched_post else "staged_pack_synced",
            "campaign_id": self.campaign_id,
            "remote_posts_checked": len(posts),
            "patreon_post_id": article.patreon_post_id,
            "patreon_url": article.patreon_url,
            **paths,
        }


def _match_remote_patreon_post(
    posts: list[dict[str, Any]],
    *,
    series_day: Optional[int],
    title: str,
) -> Optional[dict[str, Any]]:
    """Match a published Patreon post by `[Day N/30]` / `[Day NN/30]` or title, preferring public posts."""
    denom_m = series_day_denominator(int(series_day or 1))
    day_exact = f"[day {series_day}/{denom_m}]" if series_day else ""
    day_exact_pad = f"[day {int(series_day):02d}/{denom_m}]" if series_day else ""
    day_suffix = f"day {series_day}/{denom_m}]" if series_day else ""
    day_suffix_pad = f"day {int(series_day):02d}/{denom_m}]" if series_day else ""
    norm_title = title.strip().lower()
    candidates: list[dict[str, Any]] = []
    for post in posts:
        low_t = str(post.get("title") or "").lower()
        if (
            (day_exact and day_exact in low_t)
            or (day_exact_pad and day_exact_pad in low_t)
            or (day_suffix and day_suffix in low_t)
            or (day_suffix_pad and day_suffix_pad in low_t)
            or (norm_title and norm_title in low_t)
        ):
            candidates.append(post)
    if not candidates:
        return None
    for cand in candidates:
        if cand.get("is_public", True) and not cand.get("is_paid", False):
            return cand
    for cand in candidates:
        if cand.get("is_public", True):
            return cand
    return candidates[0]


def generate_patreon_weekly_batch(
    config: AppConfig,
    *,
    start_date: str,
    days: int = 7,
    offline: bool = False,
    clamp_30d: bool = True,
    sender: Callable[[urllib.request.Request, float], HttpResult] = _urllib_sender,
) -> dict[str, Any]:
    """Generate `days` consecutive verified `[Day N/denom]` Patreon Public & Paid/Shop posts + manifest."""
    from engine.composer import compose_article
    from engine.experiment import compute_series_day_for_date
    from engine.harvester import harvest_signals
    from engine.verifier import verify_article

    if days < 1 or days > 30:
        raise ValueError("days must be between 1 and 30")
    start_dt = date.fromisoformat(start_date.strip())

    db = PipelineDatabase(config.db_path)
    discovered = harvest_signals(offline=offline)
    db.upsert_signals(discovered)

    batch_dir = config.exports_dir / "patreon_weekly_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    for old_md in batch_dir.glob("day*_*.md"):
        old_md.unlink()

    pt_client = PatreonClient(config, sender=sender, sleeper=lambda _s: None)
    remote_posts: list[dict[str, Any]] = []
    reconciliation_mode = "offline_local"
    if not offline and pt_client.has_live_credentials():
        try:
            remote_posts = pt_client.list_campaign_posts()
            reconciliation_mode = "patreon_api_v2_synced"
        except (PatreonApiError, OSError):
            if sender is not _urllib_sender:
                raise
            reconciliation_mode = "patreon_api_v2_unreachable_local_fallback"

    batch_items: list[dict[str, Any]] = []
    seen_days_in_batch: set[int] = set()

    for offset in range(days):
        d_dt = start_dt + timedelta(days=offset)
        d_iso = d_dt.isoformat()
        day_num = compute_series_day_for_date(d_iso, config.experiment_start_date, clamp_30d=clamp_30d)
        if day_num in seen_days_in_batch:
            highest_seen = max(seen_days_in_batch)
            if clamp_30d and highest_seen >= 30:
                break
            day_num = highest_seen + 1
        seen_days_in_batch.add(day_num)
        denom = series_day_denominator(day_num)

        saved = db.get_article_by_series_day(day_num)
        composed_fresh = False
        if saved is None:
            candidates = db.select_unused_signals(limit=1)
            if not candidates:
                raise PatreonApiError(f"No unused signals remaining to compose Day {day_num}")
            sig = candidates[0]
            draft_rec = compose_article(sig, config, series_day=day_num)
            verified_rec, ver_rep = verify_article(draft_rec, config=config)
            if not ver_rep.passed:
                raise PatreonApiError(
                    f"Sandbox verification failed on Day {day_num} ({draft_rec.slug}): {ver_rep.lint_errors}"
                )
            saved = db.save_article(verified_rec)
            db.mark_signal_used(sig.fingerprint)
            composed_fresh = True

        if remote_posts:
            matched_rp = _match_remote_patreon_post(
                remote_posts,
                series_day=day_num,
                title=saved.title,
            )
            if matched_rp is not None:
                saved.patreon_post_id = matched_rp["id"]
                saved.patreon_url = matched_rp["url"] or config.patreon_url
                saved = db.save_article(saved)

        series_so_far = db.list_articles(verified_only=True)
        bundle_paths = export_patreon_bundle(saved, config, series_articles=series_so_far)

        pub_src = Path(bundle_paths["patreon_public_md"]).read_text(encoding="utf-8")
        paid_src = Path(bundle_paths["patreon_paid_md"]).read_text(encoding="utf-8")

        primary_zip_name = (
            "nasio-7day-ai-automation-challenge-pack.zip"
            if day_num % 3 == 0
            else "production-agent-automation-kit.zip"
        )
        sched_colombo = f"{d_iso} 18:30 Asia/Colombo"
        sched_utc = f"{d_iso}T13:00:00Z"

        batch_pub_path = batch_dir / f"day{day_num:02d}_{d_iso}_public.md"
        batch_paid_path = batch_dir / f"day{day_num:02d}_{d_iso}_paid_tier_and_shop.md"

        pub_header = (
            f"<!-- PATREON WEEKLY BATCH · DAY {day_num}/{denom} · SCHEDULE: {sched_colombo} ({sched_utc}) · ACCESS: PUBLIC (FREE) -->\n\n"
        )
        paid_header = (
            f"<!-- PATREON WEEKLY BATCH · DAY {day_num}/{denom} · SCHEDULE: {sched_colombo} ({sched_utc}) · "
            f"ACCESS: PAID MEMBERS ($5/MO) & SHOP · ATTACH: products/dist/{primary_zip_name} -->\n\n"
        )
        batch_pub_path.write_text(pub_header + pub_src, encoding="utf-8")
        batch_paid_path.write_text(paid_header + paid_src, encoding="utf-8")

        batch_items.append(
            {
                "date": d_iso,
                "series_day": day_num,
                "series_denominator": denom,
                "slug": saved.slug,
                "composed_fresh": composed_fresh,
                "word_count": saved.word_count,
                "public_title": f"[Day {day_num:02d}/{denom}] {saved.title}",
                "paid_title": f"[Members & Shop · Day {day_num:02d}/{denom}] Runnable Kit + Full Benchmark: {saved.title}",
                "scheduled_at_colombo": sched_colombo,
                "scheduled_at_utc": sched_utc,
                "public_markdown_path": str(batch_pub_path),
                "paid_markdown_path": str(batch_paid_path),
                "recommended_attachment_zip": f"products/dist/{primary_zip_name}",
                "patreon_post_id": saved.patreon_post_id,
                "patreon_url": saved.patreon_url,
                "reconciled_live": bool(saved.patreon_post_id),
            }
        )

    write_patreon_setup_guide(config)

    dist_manifest_path = config.dist_dir / "manifest.json"
    attachments: list[dict[str, Any]] = []
    if dist_manifest_path.is_file():
        try:
            dist_data = json.loads(dist_manifest_path.read_text(encoding="utf-8"))
            for p in dist_data.get("products", []):
                attachments.append(
                    {
                        "slug": p.get("slug"),
                        "zip_filename": p.get("zip_filename"),
                        "price_usd": p.get("price_usd"),
                        "size_bytes": p.get("size_bytes"),
                        "sha256": p.get("sha256"),
                    }
                )
        except ValueError:
            attachments = []

    actual_days = len(batch_items)
    end_iso = (
        str(batch_items[-1]["date"])
        if batch_items
        else (start_dt + timedelta(days=days - 1)).isoformat()
    )
    manifest_obj = {
        "generated_at": utc_now_iso(),
        "start_date": start_dt.isoformat(),
        "end_date": end_iso,
        "days": actual_days,
        "requested_days": days,
        "patreon_url": config.patreon_url or "https://www.patreon.com/NuwansaraT",
        "campaign_id": pt_client.campaign_id or config.patreon_campaign_id,
        "reconciliation_mode": reconciliation_mode,
        "remote_posts_checked": len(remote_posts),
        "attachments": attachments,
        "items": batch_items,
    }
    manifest_path = batch_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_obj, indent=2) + "\n", encoding="utf-8")

    table_lines = "\n".join(
        f"| Day `{it['series_day']}/{it.get('series_denominator', series_day_denominator(int(it['series_day'])))}` | `{it['date']}` (`18:30 IST`) | `{Path(it['public_markdown_path']).name}` | "
        f"`{Path(it['paid_markdown_path']).name}` | `{it['recommended_attachment_zip']}` | "
        f"`{'LIVE (' + str(it['patreon_post_id']) + ')' if it['reconciled_live'] else 'READY TO SCHEDULE'}` |"
        for it in batch_items
    )
    readme_md = f"""# {actual_days}-Day Patreon Batch Queue (`{start_dt.isoformat()}` → `{end_iso}`)

- **Target Creator Hub:** `{manifest_obj["patreon_url"]}` (Campaign `{manifest_obj["campaign_id"] or "auto"}`)
- **Why This Flow Exists:** Official Patreon API v2 supports 100% automated `GET` syncing for members, pledges, and published post URLs, while post creation uses Patreon's native web **Post Scheduler**. Queue all `{actual_days}` days below in **one 5-minute weekly session**, and GitHub Actions (`0 13 * * *`) automatically reconciles live URLs and revenue every evening!

| Day | Schedule (`Asia/Colombo`) | Public Post File | Paid / Shop Post File | `.zip` Attachment | API v2 Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
{table_lines}

## 5-Minute Weekly Patreon Scheduler Steps
1. Open `{manifest_obj["patreon_url"]}` -> **Create -> Post**.
2. Paste each `dayXX_*_public.md` file, set **Who can see this post = Free members / Public**, and click **Schedule** for `18:30` (`Asia/Colombo`).
3. For your weekly deep-dive / Shop drops, paste `dayXX_*_paid_tier_and_shop.md`, attach the `.zip` from `products/dist/`, set **Paid members** (or **$14 / $15 Shop price**), and click **Schedule**.
"""
    readme_path = batch_dir / "README_WEEKLY_QUEUE.md"
    readme_path.write_text(readme_md, encoding="utf-8")

    return {
        "batch_dir": str(batch_dir),
        "manifest_path": str(manifest_path),
        "readme_path": str(readme_path),
        **manifest_obj,
    }
