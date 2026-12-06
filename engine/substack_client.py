"""Zero-Stripe Substack Archive & RSS Telemetry Client (`nuwansarat.substack.com`).

Syncs live published post URLs, Substack post IDs, reaction/heart counts, and comment counts
from Substack's public `/api/v1/archive` endpoint (with `/feed` RSS 2.0 XML fallback) using
pure Python 3.11+ stdlib — requiring zero Stripe account and zero private session cookies.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Mapping

from engine.config import AppConfig
from engine.db import PipelineDatabase
from engine.devto_client import HttpResult, _urllib_sender
from engine.models import series_day_denominator


class SubstackSyncError(RuntimeError):
    """Raised when Substack public archive/RSS sync encounters an unrecoverable error."""


def _safe_int(val: Any) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    if isinstance(val, (int, float)):
        return max(0, int(val))
    try:
        return max(0, int(str(val).strip()))
    except ValueError:
        return 0


def _norm_title(raw: str) -> str:
    cleaned = re.sub(r"^\s*\[day\s+\d+\s*/\s*\d+\]\s*", "", str(raw or ""), flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()


class SubstackClient:
    """Public read-only Substack publication telemetry synchronizer."""

    def __init__(
        self,
        config: AppConfig,
        *,
        sender: Callable[[urllib.request.Request, float], HttpResult] = _urllib_sender,
        sleeper: Callable[[float], None] = time.sleep,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.config = config
        self._sender = sender
        self._sleeper = sleeper
        self._timeout = timeout_seconds

    @property
    def publication_url(self) -> str:
        return self.config.substack_publication_url.strip().rstrip("/")

    def _normalize_substack_post_url(self, raw_url: str, slug: str) -> str:
        pub = self.publication_url
        clean_slug = slug.strip().strip("/")
        cand = raw_url.strip()
        if clean_slug and pub and ("substack.com/p/" not in cand.lower()):
            return f"{pub}/p/{clean_slug}"
        if cand.startswith("https://") and "substack.com/" in cand.lower():
            return cand
        if clean_slug and pub:
            return f"{pub}/p/{clean_slug}"
        return cand

    def list_archive_posts(self, *, limit: int = 12, max_pages: int = 5) -> tuple[str, list[dict[str, Any]]]:
        """Fetch public Substack posts via `/api/v1/archive` with `/feed` RSS 2.0 fallback."""
        pub = self.publication_url
        if not pub:
            return "dry_run", []

        posts: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        api_ok = False
        eff_limit = max(1, min(12, int(limit)))

        for page_idx in range(max_pages):
            offset = page_idx * eff_limit
            query = "sort=new" if offset == 0 else f"sort=new&offset={offset}&limit={eff_limit}"
            api_url = f"{pub}/api/v1/archive?{query}"
            req = urllib.request.Request(
                url=api_url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "Mozilla/5.0 (compatible; FaultlessAI-Autopilot/1.0)",
                },
                method="GET",
            )
            res = self._sender(req, self._timeout)
            if int(res.status) != 200:
                break
            try:
                raw_json = json.loads(res.body.decode("utf-8", errors="replace"))
            except ValueError:
                break
            if isinstance(raw_json, list):
                payload = raw_json
            elif isinstance(raw_json, Mapping) and isinstance(raw_json.get("posts"), list):
                payload = raw_json["posts"]
            else:
                break
            api_ok = True
            if not payload:
                break
            for item in payload:
                if not isinstance(item, Mapping):
                    continue
                slug = str(item.get("slug") or "").strip()
                pid = str(item.get("id") or slug).strip()
                if not pid or pid in seen_ids:
                    continue
                seen_ids.add(pid)
                raw_url = str(item.get("canonical_url") or "")
                post_url = self._normalize_substack_post_url(raw_url, slug)
                react_map = item.get("reactions")
                map_sum = (
                    sum(_safe_int(v) for v in react_map.values())
                    if isinstance(react_map, Mapping)
                    else 0
                )
                reactions = max(_safe_int(item.get("reaction_count")), map_sum)
                comments = _safe_int(item.get("comment_count"))
                posts.append(
                    {
                        "id": pid,
                        "slug": slug,
                        "title": str(item.get("title") or "").strip(),
                        "url": post_url,
                        "published_at": str(item.get("post_date") or "").strip(),
                        "reactions": reactions,
                        "comments": comments,
                    }
                )
            if len(payload) < eff_limit:
                break
            self._sleeper(0.05)

        if api_ok:
            return "archive_api_v1", posts

        # Fallback: parse public RSS 2.0 `/feed`
        rss_req = urllib.request.Request(
            url=f"{pub}/feed",
            headers={
                "Accept": "application/rss+xml, application/xml, text/xml;q=0.9",
                "User-Agent": "FaultlessAI-Autopilot/1.0",
            },
            method="GET",
        )
        rss_res = self._sender(rss_req, self._timeout)
        if int(rss_res.status) != 200:
            raise SubstackSyncError(f"Substack archive & RSS returned HTTP {rss_res.status} for {pub}")
        try:
            root = ET.fromstring(rss_res.body.decode("utf-8", errors="replace"))
        except ET.ParseError as exc:
            raise SubstackSyncError(f"Invalid Substack RSS XML for {pub}: {exc}") from exc

        for item_el in root.findall("./channel/item"):
            title = (item_el.findtext("title") or "").strip()
            link = (item_el.findtext("link") or "").strip()
            guid = (item_el.findtext("guid") or "").strip()
            pub_date = (item_el.findtext("pubDate") or "").strip()
            slug = ""
            for candidate_u in (link, guid):
                m = re.search(r"/p/([a-zA-Z0-9_-]+)", candidate_u)
                if m:
                    slug = m.group(1)
                    break
            post_url = self._normalize_substack_post_url(link or guid, slug)
            pid = slug or guid or post_url
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            posts.append(
                {
                    "id": pid,
                    "slug": slug,
                    "title": title,
                    "url": post_url,
                    "published_at": pub_date,
                    "reactions": 0,
                    "comments": 0,
                }
            )
        return "rss_feed_fallback", posts

    def sync_archive_metrics(self, db: PipelineDatabase) -> dict[str, Any]:
        """Match live Substack posts to verified `ArticleRecord`s and upsert `channel_metrics`."""
        pub = self.publication_url
        if not pub:
            return {
                "status": "dry_run",
                "publication_url": "",
                "source_mode": "dry_run",
                "remote_posts_checked": 0,
                "posts_matched": 0,
                "reactions_total": 0,
                "comments_total": 0,
                "engagement_total": 0,
            }

        source_mode, remote_posts = self.list_archive_posts()
        verified_articles = db.list_articles(verified_only=True)

        matched = 0
        reactions_total = 0
        comments_total = 0
        matched_remote_ids: set[str] = set()

        for art in verified_articles:
            d_num = int(art.series_day or 0)
            denom = series_day_denominator(d_num or 1)
            art_norm_title = _norm_title(art.title)
            chosen: dict[str, Any] | None = None

            for rem in remote_posts:
                rid = str(rem["id"])
                if rid in matched_remote_ids:
                    continue
                r_slug = str(rem.get("slug") or "").lower()
                r_title_low = str(rem.get("title") or "").lower()
                r_norm = _norm_title(str(rem.get("title") or ""))

                if art.substack_post_id and art.substack_post_id == rid:
                    chosen = rem
                    break
                if r_slug and (r_slug == art.slug.lower() or r_slug.startswith(art.slug[:42].lower())):
                    chosen = rem
                    break
                if d_num > 0 and (
                    f"[day {d_num:02d}/{denom}]" in r_title_low
                    or f"[day {d_num}/{denom}]" in r_title_low
                ):
                    chosen = rem
                    break
                if art_norm_title and r_norm and (art_norm_title == r_norm or art_norm_title in r_norm):
                    chosen = rem
                    break

            if chosen is None:
                # Direct per-slug JSON lookup (`/api/v1/posts/<slug>`) for posts older than the 20-item RSS window
                slug_req = urllib.request.Request(
                    url=f"{pub}/api/v1/posts/{art.slug}",
                    headers={
                        "Accept": "application/json",
                        "User-Agent": "Mozilla/5.0 (compatible; FaultlessAI-Autopilot/1.0)",
                    },
                    method="GET",
                )
                slug_res = self._sender(slug_req, self._timeout)
                if int(slug_res.status) == 200:
                    try:
                        p_obj = json.loads(slug_res.body.decode("utf-8", errors="replace"))
                    except ValueError:
                        p_obj = None
                    if isinstance(p_obj, Mapping) and (p_obj.get("id") or p_obj.get("slug")):
                        p_slug = str(p_obj.get("slug") or art.slug).strip()
                        chosen = {
                            "id": str(p_obj.get("id") or p_slug).strip(),
                            "slug": p_slug,
                            "title": str(p_obj.get("title") or art.title).strip(),
                            "url": self._normalize_substack_post_url(str(p_obj.get("canonical_url") or ""), p_slug),
                            "published_at": str(p_obj.get("post_date") or "").strip(),
                            "reactions": _safe_int(p_obj.get("reaction_count")),
                            "comments": _safe_int(p_obj.get("comment_count")),
                        }
                if chosen is None:
                    continue

            matched_remote_ids.add(str(chosen["id"]))
            matched += 1
            art.substack_post_id = str(chosen["id"])
            if chosen.get("url"):
                art.substack_url = str(chosen["url"])
            db.save_article(art)

            r_cnt = _safe_int(chosen.get("reactions"))
            c_cnt = _safe_int(chosen.get("comments"))
            eng = r_cnt + c_cnt
            reactions_total += r_cnt
            comments_total += c_cnt

            db.upsert_channel_metrics_monotonic(
                slug=art.slug,
                channel="substack",
                min_views=eng,
                min_clicks=eng,
                min_reactions=r_cnt,
                min_comments=c_cnt,
                remote_published_at=str(chosen.get("published_at") or ""),
            )

        return {
            "status": "synced",
            "publication_url": pub,
            "source_mode": source_mode,
            "remote_posts_checked": len(remote_posts),
            "posts_matched": matched,
            "reactions_total": reactions_total,
            "comments_total": comments_total,
            "engagement_total": reactions_total + comments_total,
        }
