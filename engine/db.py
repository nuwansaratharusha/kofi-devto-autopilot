"""SQLite WAL state ledger for signals, verified articles, store orders, metrics & publish runs."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from engine.models import (
    VALID_CHANNELS,
    ArticleRecord,
    ChannelMetricRecord,
    StoreOrderRecord,
    TopicSignal,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


ARTICLE_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("series_day", "INTEGER"),
    ("blogger_post_id", "TEXT"),
    ("blogger_url", "TEXT"),
    ("pinterest_pin_id", "TEXT"),
    ("pinterest_url", "TEXT"),
    ("patreon_post_id", "TEXT"),
    ("patreon_url", "TEXT"),
    ("whop_post_id", "TEXT"),
    ("whop_url", "TEXT"),
    ("medium_post_id", "TEXT"),
    ("medium_url", "TEXT"),
    ("medium_publication", "TEXT"),
    ("medium_status", "TEXT"),
    ("substack_post_id", "TEXT"),
    ("substack_url", "TEXT"),
)

CHANNEL_METRICS_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("reactions", "INTEGER NOT NULL DEFAULT 0"),
    ("comments", "INTEGER NOT NULL DEFAULT 0"),
    ("reading_time_min", "INTEGER NOT NULL DEFAULT 0"),
    ("remote_published_at", "TEXT NOT NULL DEFAULT ''"),
)


class PipelineDatabase:
    """Durable SQLite WAL ledger preventing duplicate topics and duplicate API posts."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=5000;")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT NOT NULL UNIQUE,
                    pillar TEXT NOT NULL,
                    blueprint_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    score INTEGER NOT NULL DEFAULT 0,
                    tags_json TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    discovered_at TEXT NOT NULL,
                    used_at TEXT
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_signals_unused ON signals(pillar, used_at, score DESC);"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT NOT NULL UNIQUE,
                    signal_fingerprint TEXT NOT NULL REFERENCES signals(fingerprint),
                    pillar TEXT NOT NULL,
                    scheduled_slot TEXT NOT NULL,
                    title TEXT NOT NULL,
                    subtitle TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    canonical_url TEXT NOT NULL,
                    markdown_body TEXT NOT NULL,
                    word_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    verification_json TEXT NOT NULL DEFAULT '{}',
                    devto_article_id INTEGER,
                    devto_url TEXT,
                    published_mode TEXT NOT NULL DEFAULT 'draft',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    series_day INTEGER,
                    blogger_post_id TEXT,
                    blogger_url TEXT,
                    pinterest_pin_id TEXT,
                    pinterest_url TEXT,
                    patreon_post_id TEXT,
                    patreon_url TEXT,
                    whop_post_id TEXT,
                    whop_url TEXT
                );
                """
            )
            existing_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(articles);").fetchall()
            }
            for col_name, col_type in ARTICLE_MIGRATION_COLUMNS:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE articles ADD COLUMN {col_name} {col_type};")

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_articles_status ON articles(status, created_at DESC);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_articles_series_day ON articles(series_day);"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS store_orders (
                    storefront TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    sku TEXT NOT NULL DEFAULT '',
                    product_name TEXT NOT NULL DEFAULT '',
                    gross_cents INTEGER NOT NULL DEFAULT 0,
                    fee_cents INTEGER NOT NULL DEFAULT 0,
                    net_cents INTEGER NOT NULL DEFAULT 0,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    refunded INTEGER NOT NULL DEFAULT 0,
                    utm_source TEXT NOT NULL DEFAULT '',
                    utm_medium TEXT NOT NULL DEFAULT '',
                    utm_campaign TEXT NOT NULL DEFAULT '',
                    attributed_slug TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    synced_at TEXT NOT NULL,
                    raw_json TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY (storefront, order_id)
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_orders_utm ON store_orders(utm_source, refunded);"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS channel_metrics (
                    slug TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    views INTEGER NOT NULL DEFAULT 0,
                    clicks INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    reactions INTEGER NOT NULL DEFAULT 0,
                    comments INTEGER NOT NULL DEFAULT 0,
                    reading_time_min INTEGER NOT NULL DEFAULT 0,
                    remote_published_at TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (slug, channel)
                );
                """
            )
            existing_cm_cols = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(channel_metrics);").fetchall()
            }
            for cm_col, cm_type in CHANNEL_METRICS_MIGRATION_COLUMNS:
                if cm_col not in existing_cm_cols:
                    conn.execute(f"ALTER TABLE channel_metrics ADD COLUMN {cm_col} {cm_type};")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS metric_snapshots (
                    snapshot_date TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    views INTEGER NOT NULL DEFAULT 0,
                    reactions INTEGER NOT NULL DEFAULT 0,
                    comments INTEGER NOT NULL DEFAULT 0,
                    engagement INTEGER NOT NULL DEFAULT 0,
                    clicks INTEGER NOT NULL DEFAULT 0,
                    articles_live INTEGER NOT NULL DEFAULT 0,
                    free_orders INTEGER NOT NULL DEFAULT 0,
                    paid_orders INTEGER NOT NULL DEFAULT 0,
                    gross_cents INTEGER NOT NULL DEFAULT 0,
                    net_cents INTEGER NOT NULL DEFAULT 0,
                    recorded_at TEXT NOT NULL,
                    PRIMARY KEY (snapshot_date, channel)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS publish_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL UNIQUE,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    articles_verified INTEGER NOT NULL DEFAULT 0,
                    articles_staged INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}'
                );
                """
            )

    def upsert_signals(self, signals: Iterable[TopicSignal]) -> int:
        """Insert newly discovered signals; ignores duplicates by `fingerprint`."""
        now = utc_now_iso()
        inserted = 0
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                for raw_sig in signals:
                    sig = raw_sig.with_defaults(now)
                    cur = conn.execute(
                        """
                        INSERT OR IGNORE INTO signals (
                            fingerprint, pillar, blueprint_key, title, source,
                            source_url, score, tags_json, summary, discovered_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            sig.fingerprint,
                            sig.pillar,
                            sig.blueprint_key,
                            sig.title,
                            sig.source,
                            sig.source_url,
                            sig.score,
                            json.dumps(sig.tags),
                            sig.summary,
                            sig.discovered_at,
                        ),
                    )
                    if cur.rowcount == 1:
                        inserted += 1
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        return inserted

    def boost_or_upsert_trending_signals(
        self,
        signals: Iterable[TopicSignal],
        *,
        demote_low_ctr_tags: tuple[str, ...] = ("fintech",),
    ) -> dict[str, int]:
        """Upsert live signals, boosting unused signal scores and demoting low-CTR static tags."""
        inserted = 0
        boosted = 0
        demoted = 0
        now_iso = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                for raw in signals:
                    sig = raw.with_defaults(now_iso)
                    existing = conn.execute(
                        "SELECT score, used_at FROM signals WHERE fingerprint = ?",
                        (sig.fingerprint,),
                    ).fetchone()
                    if existing is None:
                        conn.execute(
                            """
                            INSERT INTO signals (
                                fingerprint, pillar, blueprint_key, title, source,
                                source_url, score, tags_json, summary, discovered_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                sig.fingerprint,
                                sig.pillar,
                                sig.blueprint_key,
                                sig.title,
                                sig.source,
                                sig.source_url,
                                sig.score,
                                json.dumps(sig.tags),
                                sig.summary,
                                sig.discovered_at,
                            ),
                        )
                        inserted += 1
                    elif existing["used_at"] is None and sig.score > int(existing["score"]):
                        conn.execute(
                            """
                            UPDATE signals
                               SET pillar = ?,
                                   blueprint_key = ?,
                                   title = ?,
                                   score = ?,
                                   tags_json = ?,
                                   summary = ?
                             WHERE fingerprint = ? AND used_at IS NULL
                            """,
                            (
                                sig.pillar,
                                sig.blueprint_key,
                                sig.title,
                                sig.score,
                                json.dumps(sig.tags),
                                sig.summary,
                                sig.fingerprint,
                            ),
                        )
                        boosted += 1

                for low_tag in demote_low_ctr_tags:
                    t_clean = str(low_tag or "").strip().lower()
                    if not t_clean:
                        continue
                    cur = conn.execute(
                        """
                        UPDATE signals
                           SET score = MIN(score, 110)
                         WHERE used_at IS NULL
                           AND source = 'deterministic_seed'
                           AND score > 110
                           AND LOWER(tags_json) LIKE ?
                        """,
                        (f'%"{t_clean}"%',),
                    )
                    demoted += max(0, int(cur.rowcount or 0))
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        return {"inserted": inserted, "boosted": boosted, "demoted_static": demoted}

    @staticmethod
    def _row_to_signal(row: sqlite3.Row) -> TopicSignal:
        return TopicSignal(
            pillar=str(row["pillar"]),
            title=str(row["title"]),
            source=str(row["source"]),
            source_url=str(row["source_url"]),
            score=int(row["score"]),
            tags=list(json.loads(row["tags_json"])),
            summary=str(row["summary"]),
            blueprint_key=str(row["blueprint_key"]),
            fingerprint=str(row["fingerprint"]),
            discovered_at=str(row["discovered_at"]),
        )

    def select_unused_signals(
        self,
        *,
        limit: int = 3,
        pillar_filter: Optional[str] = None,
        prefer_trending: bool = False,
    ) -> list[TopicSignal]:
        """Pick up to `limit` unused signals, prioritizing high-velocity live trends when `prefer_trending=True`."""
        ring = ["pillar_a", "pillar_b", "pillar_c"]
        selected: list[TopicSignal] = []
        chosen_fps: set[str] = set()

        with self._connect() as conn:
            last_used_row = conn.execute(
                """
                SELECT pillar FROM signals
                 WHERE used_at IS NOT NULL
                 ORDER BY used_at DESC, id DESC
                 LIMIT 1
                """
            ).fetchone()
            prev_pillar = str(last_used_row["pillar"]) if last_used_row is not None else ""

            if prefer_trending and pillar_filter is None and limit > 0:
                while len(selected) < limit:
                    placeholders = ",".join("?" for _ in chosen_fps)
                    not_in_clause = f"AND fingerprint NOT IN ({placeholders})" if chosen_fps else ""
                    avoid_p = selected[-1].pillar if selected else prev_pillar
                    trend_row = conn.execute(
                        f"""
                        SELECT * FROM signals
                         WHERE used_at IS NULL
                           AND source != 'deterministic_seed'
                           AND score >= 265
                           AND blueprint_key NOT IN (
                               SELECT blueprint_key FROM signals WHERE used_at IS NOT NULL
                           )
                           {not_in_clause}
                         ORDER BY
                           CASE WHEN pillar = ? THEN 1 ELSE 0 END ASC,
                           score DESC,
                           id ASC
                         LIMIT 1
                        """,
                        [*chosen_fps, avoid_p],
                    ).fetchone()
                    if trend_row is None:
                        break
                    sig_t = self._row_to_signal(trend_row)
                    selected.append(sig_t)
                    chosen_fps.add(sig_t.fingerprint)
                if len(selected) >= limit:
                    return selected

            if pillar_filter:
                pillars = [pillar_filter]
            else:
                if prev_pillar in ring:
                    next_idx = (ring.index(prev_pillar) + 1) % len(ring)
                    pillars = ring[next_idx:] + ring[:next_idx]
                else:
                    pillars = list(ring)

            while len(selected) < limit:
                progress = False
                for p in pillars:
                    if len(selected) >= limit:
                        break
                    placeholders = ",".join("?" for _ in chosen_fps)
                    not_in_clause = f"AND fingerprint NOT IN ({placeholders})" if chosen_fps else ""
                    query = f"""
                        SELECT * FROM signals
                         WHERE pillar = ?
                           AND used_at IS NULL
                           {not_in_clause}
                         ORDER BY
                           CASE WHEN blueprint_key IN (
                               SELECT blueprint_key FROM signals WHERE used_at IS NOT NULL
                           ) THEN 1 ELSE 0 END ASC,
                           score DESC,
                           id ASC
                         LIMIT 1
                    """
                    params: list[Any] = [p, *chosen_fps]
                    row = conn.execute(query, params).fetchone()
                    if row is not None:
                        sig = self._row_to_signal(row)
                        selected.append(sig)
                        chosen_fps.add(sig.fingerprint)
                        progress = True
                if not progress:
                    break
        return selected

    def mark_signal_used(self, fingerprint: str) -> None:
        precise_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        with self._connect() as conn:
            conn.execute(
                "UPDATE signals SET used_at = COALESCE(used_at, ?) WHERE fingerprint = ?",
                (precise_iso, fingerprint),
            )

    @staticmethod
    def _row_to_article(row: sqlite3.Row) -> ArticleRecord:
        keys = row.keys()
        return ArticleRecord(
            slug=str(row["slug"]),
            signal_fingerprint=str(row["signal_fingerprint"]),
            pillar=str(row["pillar"]),
            scheduled_slot=str(row["scheduled_slot"]),
            title=str(row["title"]),
            subtitle=str(row["subtitle"]),
            tags=list(json.loads(row["tags_json"])),
            canonical_url=str(row["canonical_url"]),
            markdown_body=str(row["markdown_body"]),
            word_count=int(row["word_count"]),
            status=str(row["status"]),
            verification=dict(json.loads(row["verification_json"])),
            devto_article_id=int(row["devto_article_id"]) if row["devto_article_id"] is not None else None,
            devto_url=str(row["devto_url"]) if row["devto_url"] is not None else None,
            published_mode=str(row["published_mode"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            series_day=int(row["series_day"]) if "series_day" in keys and row["series_day"] is not None else None,
            blogger_post_id=str(row["blogger_post_id"]) if "blogger_post_id" in keys and row["blogger_post_id"] is not None else None,
            blogger_url=str(row["blogger_url"]) if "blogger_url" in keys and row["blogger_url"] is not None else None,
            pinterest_pin_id=str(row["pinterest_pin_id"]) if "pinterest_pin_id" in keys and row["pinterest_pin_id"] is not None else None,
            pinterest_url=str(row["pinterest_url"]) if "pinterest_url" in keys and row["pinterest_url"] is not None else None,
            patreon_post_id=str(row["patreon_post_id"]) if "patreon_post_id" in keys and row["patreon_post_id"] is not None else None,
            patreon_url=str(row["patreon_url"]) if "patreon_url" in keys and row["patreon_url"] is not None else None,
            whop_post_id=str(row["whop_post_id"]) if "whop_post_id" in keys and row["whop_post_id"] is not None else None,
            whop_url=str(row["whop_url"]) if "whop_url" in keys and row["whop_url"] is not None else None,
            medium_post_id=str(row["medium_post_id"]) if "medium_post_id" in keys and row["medium_post_id"] is not None else None,
            medium_url=str(row["medium_url"]) if "medium_url" in keys and row["medium_url"] is not None else None,
            medium_publication=str(row["medium_publication"]) if "medium_publication" in keys and row["medium_publication"] is not None else None,
            medium_status=str(row["medium_status"]) if "medium_status" in keys and row["medium_status"] is not None else None,
            substack_post_id=str(row["substack_post_id"]) if "substack_post_id" in keys and row["substack_post_id"] is not None else None,
            substack_url=str(row["substack_url"]) if "substack_url" in keys and row["substack_url"] is not None else None,
        )

    def save_article(self, article: ArticleRecord) -> ArticleRecord:
        now = utc_now_iso()
        created = article.created_at or now
        updated = now
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                existing = conn.execute(
                    """
                    SELECT created_at, devto_article_id, devto_url,
                           series_day, blogger_post_id, blogger_url,
                           pinterest_pin_id, pinterest_url,
                           patreon_post_id, patreon_url,
                           whop_post_id, whop_url,
                           medium_post_id, medium_url,
                           medium_publication, medium_status,
                           substack_post_id, substack_url
                      FROM articles
                     WHERE slug = ?
                    """,
                    (article.slug,),
                ).fetchone()
                if existing is not None:
                    created = str(existing["created_at"])
                    if article.devto_article_id is None and existing["devto_article_id"] is not None:
                        article.devto_article_id = int(existing["devto_article_id"])
                    if article.devto_url is None and existing["devto_url"] is not None:
                        article.devto_url = str(existing["devto_url"])
                    if article.series_day is None and existing["series_day"] is not None:
                        article.series_day = int(existing["series_day"])
                    if article.blogger_post_id is None and existing["blogger_post_id"] is not None:
                        article.blogger_post_id = str(existing["blogger_post_id"])
                    if article.blogger_url is None and existing["blogger_url"] is not None:
                        article.blogger_url = str(existing["blogger_url"])
                    if article.pinterest_pin_id is None and existing["pinterest_pin_id"] is not None:
                        article.pinterest_pin_id = str(existing["pinterest_pin_id"])
                    if article.pinterest_url is None and existing["pinterest_url"] is not None:
                        article.pinterest_url = str(existing["pinterest_url"])
                    if article.patreon_post_id is None and existing["patreon_post_id"] is not None:
                        article.patreon_post_id = str(existing["patreon_post_id"])
                    if article.patreon_url is None and existing["patreon_url"] is not None:
                        article.patreon_url = str(existing["patreon_url"])
                    if article.whop_post_id is None and existing["whop_post_id"] is not None:
                        article.whop_post_id = str(existing["whop_post_id"])
                    if article.whop_url is None and existing["whop_url"] is not None:
                        article.whop_url = str(existing["whop_url"])
                    if article.medium_post_id is None and existing["medium_post_id"] is not None:
                        article.medium_post_id = str(existing["medium_post_id"])
                    if article.medium_url is None and existing["medium_url"] is not None:
                        article.medium_url = str(existing["medium_url"])
                    if article.medium_publication is None and existing["medium_publication"] is not None:
                        article.medium_publication = str(existing["medium_publication"])
                    if article.medium_status is None and existing["medium_status"] is not None:
                        article.medium_status = str(existing["medium_status"])
                    if article.substack_post_id is None and existing["substack_post_id"] is not None:
                        article.substack_post_id = str(existing["substack_post_id"])
                    if article.substack_url is None and existing["substack_url"] is not None:
                        article.substack_url = str(existing["substack_url"])

                conn.execute(
                    """
                    INSERT INTO articles (
                        slug, signal_fingerprint, pillar, scheduled_slot, title, subtitle,
                        tags_json, canonical_url, markdown_body, word_count, status,
                        verification_json, devto_article_id, devto_url, published_mode,
                        created_at, updated_at, series_day,
                        blogger_post_id, blogger_url, pinterest_pin_id, pinterest_url,
                        patreon_post_id, patreon_url, whop_post_id, whop_url,
                        medium_post_id, medium_url, medium_publication, medium_status,
                        substack_post_id, substack_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(slug) DO UPDATE SET
                        title = excluded.title,
                        subtitle = excluded.subtitle,
                        tags_json = excluded.tags_json,
                        canonical_url = excluded.canonical_url,
                        markdown_body = excluded.markdown_body,
                        word_count = excluded.word_count,
                        status = excluded.status,
                        verification_json = excluded.verification_json,
                        devto_article_id = excluded.devto_article_id,
                        devto_url = excluded.devto_url,
                        published_mode = excluded.published_mode,
                        updated_at = excluded.updated_at,
                        series_day = excluded.series_day,
                        blogger_post_id = excluded.blogger_post_id,
                        blogger_url = excluded.blogger_url,
                        pinterest_pin_id = excluded.pinterest_pin_id,
                        pinterest_url = excluded.pinterest_url,
                        patreon_post_id = excluded.patreon_post_id,
                        patreon_url = excluded.patreon_url,
                        whop_post_id = excluded.whop_post_id,
                        whop_url = excluded.whop_url,
                        medium_post_id = excluded.medium_post_id,
                        medium_url = excluded.medium_url,
                        medium_publication = excluded.medium_publication,
                        medium_status = excluded.medium_status,
                        substack_post_id = excluded.substack_post_id,
                        substack_url = excluded.substack_url
                    """,
                    (
                        article.slug,
                        article.signal_fingerprint,
                        article.pillar,
                        article.scheduled_slot,
                        article.title,
                        article.subtitle,
                        json.dumps(article.tags),
                        article.canonical_url,
                        article.markdown_body,
                        article.word_count,
                        article.status,
                        json.dumps(article.verification),
                        article.devto_article_id,
                        article.devto_url,
                        article.published_mode,
                        created,
                        updated,
                        article.series_day,
                        article.blogger_post_id,
                        article.blogger_url,
                        article.pinterest_pin_id,
                        article.pinterest_url,
                        article.patreon_post_id,
                        article.patreon_url,
                        article.whop_post_id,
                        article.whop_url,
                        article.medium_post_id,
                        article.medium_url,
                        article.medium_publication,
                        article.medium_status,
                        article.substack_post_id,
                        article.substack_url,
                    ),
                )
                row = conn.execute("SELECT * FROM articles WHERE slug = ?", (article.slug,)).fetchone()
                conn.execute("COMMIT;")
                assert row is not None
                return self._row_to_article(row)
            except Exception:
                conn.execute("ROLLBACK;")
                raise

    def get_article(self, slug: str) -> Optional[ArticleRecord]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM articles WHERE slug = ?", (slug,)).fetchone()
            return self._row_to_article(row) if row is not None else None

    def get_article_by_series_day(self, series_day: int) -> Optional[ArticleRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE series_day = ? ORDER BY id ASC LIMIT 1",
                (int(series_day),),
            ).fetchone()
            return self._row_to_article(row) if row is not None else None

    def next_series_day(self) -> int:
        with self._connect() as conn:
            val = conn.execute("SELECT COALESCE(MAX(series_day), COUNT(*)) FROM articles").fetchone()[0]
            return int(val or 0) + 1

    def list_articles(self, *, verified_only: bool = False) -> list[ArticleRecord]:
        valid_statuses = ("code_verified", "staged_draft", "published_live")
        with self._connect() as conn:
            if verified_only:
                rows = conn.execute(
                    """
                    SELECT * FROM articles
                     WHERE status IN (?, ?, ?)
                     ORDER BY COALESCE(series_day, id) ASC, id ASC
                    """,
                    valid_statuses,
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM articles ORDER BY COALESCE(series_day, id) ASC, id ASC"
                ).fetchall()
            return [self._row_to_article(r) for r in rows]

    @staticmethod
    def _row_to_store_order(row: sqlite3.Row) -> StoreOrderRecord:
        return StoreOrderRecord(
            storefront=str(row["storefront"]),
            order_id=str(row["order_id"]),
            sku=str(row["sku"]),
            product_name=str(row["product_name"]),
            gross_cents=int(row["gross_cents"]),
            fee_cents=int(row["fee_cents"]),
            net_cents=int(row["net_cents"]),
            currency=str(row["currency"]),
            refunded=bool(int(row["refunded"])),
            utm_source=str(row["utm_source"]),
            utm_medium=str(row["utm_medium"]),
            utm_campaign=str(row["utm_campaign"]),
            attributed_slug=str(row["attributed_slug"]),
            created_at=str(row["created_at"]),
            synced_at=str(row["synced_at"]),
            raw_data=dict(json.loads(row["raw_json"] or "{}")),
        )

    def upsert_store_orders(self, orders: Iterable[StoreOrderRecord]) -> int:
        now = utc_now_iso()
        upserted = 0
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                known_slugs = {
                    str(r["slug"])
                    for r in conn.execute("SELECT slug FROM articles").fetchall()
                }
                for ord_rec in orders:
                    attr_slug = ord_rec.attributed_slug.strip()
                    if not attr_slug and ord_rec.utm_campaign:
                        cand = ord_rec.utm_campaign.strip()
                        if cand in known_slugs:
                            attr_slug = cand
                        else:
                            for ks in known_slugs:
                                if ks.startswith(cand) and len(cand) >= 12:
                                    attr_slug = ks
                                    break
                    net_val = 0 if ord_rec.refunded else int(ord_rec.net_cents)
                    conn.execute(
                        """
                        INSERT INTO store_orders (
                            storefront, order_id, sku, product_name,
                            gross_cents, fee_cents, net_cents, currency, refunded,
                            utm_source, utm_medium, utm_campaign, attributed_slug,
                            created_at, synced_at, raw_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(storefront, order_id) DO UPDATE SET
                            sku = CASE WHEN excluded.sku != '' THEN excluded.sku ELSE store_orders.sku END,
                            product_name = CASE WHEN excluded.product_name != '' THEN excluded.product_name ELSE store_orders.product_name END,
                            gross_cents = CASE WHEN excluded.gross_cents > 0 OR excluded.refunded = 0 THEN excluded.gross_cents ELSE store_orders.gross_cents END,
                            fee_cents = CASE WHEN excluded.fee_cents > 0 OR excluded.refunded = 0 THEN excluded.fee_cents ELSE store_orders.fee_cents END,
                            net_cents = excluded.net_cents,
                            currency = CASE WHEN excluded.currency != '' THEN excluded.currency ELSE store_orders.currency END,
                            refunded = excluded.refunded,
                            utm_source = CASE WHEN excluded.utm_source != '' THEN excluded.utm_source ELSE store_orders.utm_source END,
                            utm_medium = CASE WHEN excluded.utm_medium != '' THEN excluded.utm_medium ELSE store_orders.utm_medium END,
                            utm_campaign = CASE WHEN excluded.utm_campaign != '' THEN excluded.utm_campaign ELSE store_orders.utm_campaign END,
                            attributed_slug = CASE WHEN excluded.attributed_slug != '' THEN excluded.attributed_slug ELSE store_orders.attributed_slug END,
                            synced_at = excluded.synced_at,
                            raw_json = excluded.raw_json
                        """,
                        (
                            ord_rec.storefront.strip().lower(),
                            str(ord_rec.order_id).strip(),
                            ord_rec.sku.strip(),
                            ord_rec.product_name.strip(),
                            int(ord_rec.gross_cents),
                            int(ord_rec.fee_cents),
                            net_val,
                            (ord_rec.currency or "USD").strip().upper(),
                            1 if ord_rec.refunded else 0,
                            ord_rec.utm_source.strip().lower(),
                            ord_rec.utm_medium.strip().lower(),
                            ord_rec.utm_campaign.strip(),
                            attr_slug,
                            ord_rec.created_at or now,
                            ord_rec.synced_at or now,
                            json.dumps(ord_rec.raw_data),
                        ),
                    )
                    upserted += 1
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        return upserted

    def delete_store_orders(self, keys: Iterable[tuple[str, str]]) -> int:
        pairs = [(sf.strip().lower(), str(oid).strip()) for sf, oid in keys if sf and oid]
        if not pairs:
            return 0
        deleted = 0
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                for sf, oid in pairs:
                    cur = conn.execute(
                        "DELETE FROM store_orders WHERE storefront = ? AND order_id = ?",
                        (sf, oid),
                    )
                    if cur.rowcount > 0:
                        deleted += cur.rowcount
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        return deleted

    def list_store_orders(self, *, include_refunded: bool = True) -> list[StoreOrderRecord]:
        with self._connect() as conn:
            if include_refunded:
                rows = conn.execute(
                    "SELECT * FROM store_orders ORDER BY created_at ASC, storefront ASC, order_id ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM store_orders WHERE refunded = 0 ORDER BY created_at ASC, storefront ASC, order_id ASC"
                ).fetchall()
            return [self._row_to_store_order(r) for r in rows]

    def upsert_channel_metrics(
        self,
        *,
        slug: str,
        channel: str,
        views: Optional[int] = None,
        clicks: Optional[int] = None,
        reactions: Optional[int] = None,
        comments: Optional[int] = None,
        reading_time_min: Optional[int] = None,
        remote_published_at: Optional[str] = None,
    ) -> ChannelMetricRecord:
        norm_channel = channel.strip().lower()
        if norm_channel not in VALID_CHANNELS:
            raise ValueError(f"Invalid channel '{channel}'. Expected one of {VALID_CHANNELS}")
        for label, val in (("views", views), ("clicks", clicks), ("reactions", reactions), ("comments", comments)):
            if isinstance(val, bool):
                raise ValueError(f"{label} must be an integer, not bool")
            if val is not None and val < 0:
                raise ValueError(f"{label} must be >= 0")

        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                existing = conn.execute(
                    """
                    SELECT views, clicks, reactions, comments, reading_time_min, remote_published_at
                      FROM channel_metrics
                     WHERE slug = ? AND channel = ?
                    """,
                    (slug, norm_channel),
                ).fetchone()
                eff_views = int(views) if views is not None else (int(existing["views"]) if existing else 0)
                eff_clicks = int(clicks) if clicks is not None else (int(existing["clicks"]) if existing else 0)
                eff_reactions = int(reactions) if reactions is not None else (int(existing["reactions"]) if existing else 0)
                eff_comments = int(comments) if comments is not None else (int(existing["comments"]) if existing else 0)
                eff_read_min = (
                    max(0, int(reading_time_min))
                    if reading_time_min is not None
                    else (int(existing["reading_time_min"]) if existing else 0)
                )
                eff_pub_at = (
                    str(remote_published_at).strip()
                    if remote_published_at is not None
                    else (str(existing["remote_published_at"]) if existing else "")
                )

                conn.execute(
                    """
                    INSERT INTO channel_metrics (
                        slug, channel, views, clicks, updated_at,
                        reactions, comments, reading_time_min, remote_published_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(slug, channel) DO UPDATE SET
                        views = excluded.views,
                        clicks = excluded.clicks,
                        updated_at = excluded.updated_at,
                        reactions = excluded.reactions,
                        comments = excluded.comments,
                        reading_time_min = excluded.reading_time_min,
                        remote_published_at = excluded.remote_published_at
                    """,
                    (
                        slug,
                        norm_channel,
                        eff_views,
                        eff_clicks,
                        now,
                        eff_reactions,
                        eff_comments,
                        eff_read_min,
                        eff_pub_at,
                    ),
                )
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        return ChannelMetricRecord(
            slug=slug,
            channel=norm_channel,
            views=eff_views,
            clicks=eff_clicks,
            updated_at=now,
            reactions=eff_reactions,
            comments=eff_comments,
            reading_time_min=eff_read_min,
            remote_published_at=eff_pub_at,
        )

    def upsert_channel_metrics_monotonic(
        self,
        *,
        slug: str,
        channel: str,
        min_views: int = 0,
        min_clicks: int = 0,
        min_reactions: int = 0,
        min_comments: int = 0,
        reading_time_min: int = 0,
        remote_published_at: str = "",
    ) -> ChannelMetricRecord:
        """Upsert `channel_metrics` enforcing monotonic floors across views, clicks, reactions & comments."""
        norm_channel = channel.strip().lower()
        if norm_channel not in VALID_CHANNELS:
            raise ValueError(f"Invalid channel '{channel}'. Expected one of {VALID_CHANNELS}")
        floor_v = max(0, int(min_views))
        floor_c = max(0, int(min_clicks))
        floor_r = max(0, int(min_reactions))
        floor_cm = max(0, int(min_comments))
        floor_rt = max(0, int(reading_time_min))

        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                existing = conn.execute(
                    """
                    SELECT views, clicks, reactions, comments, reading_time_min, remote_published_at
                      FROM channel_metrics
                     WHERE slug = ? AND channel = ?
                    """,
                    (slug, norm_channel),
                ).fetchone()
                eff_views = max(int(existing["views"]) if existing else 0, floor_v)
                eff_clicks = max(int(existing["clicks"]) if existing else 0, floor_c)
                eff_reactions = max(int(existing["reactions"]) if existing else 0, floor_r)
                eff_comments = max(int(existing["comments"]) if existing else 0, floor_cm)
                eff_rt = max(int(existing["reading_time_min"]) if existing else 0, floor_rt)
                eff_pub = str(remote_published_at).strip() or (
                    str(existing["remote_published_at"]) if existing else ""
                )

                conn.execute(
                    """
                    INSERT INTO channel_metrics (
                        slug, channel, views, clicks, updated_at,
                        reactions, comments, reading_time_min, remote_published_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(slug, channel) DO UPDATE SET
                        views = excluded.views,
                        clicks = excluded.clicks,
                        updated_at = excluded.updated_at,
                        reactions = excluded.reactions,
                        comments = excluded.comments,
                        reading_time_min = excluded.reading_time_min,
                        remote_published_at = excluded.remote_published_at
                    """,
                    (
                        slug,
                        norm_channel,
                        eff_views,
                        eff_clicks,
                        now,
                        eff_reactions,
                        eff_comments,
                        eff_rt,
                        eff_pub,
                    ),
                )
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        return ChannelMetricRecord(
            slug=slug,
            channel=norm_channel,
            views=eff_views,
            clicks=eff_clicks,
            updated_at=now,
            reactions=eff_reactions,
            comments=eff_comments,
            reading_time_min=eff_rt,
            remote_published_at=eff_pub,
        )

    def list_channel_metrics(self, *, slug: Optional[str] = None) -> list[ChannelMetricRecord]:
        with self._connect() as conn:
            if slug:
                rows = conn.execute(
                    "SELECT * FROM channel_metrics WHERE slug = ? ORDER BY channel ASC",
                    (slug,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM channel_metrics ORDER BY slug ASC, channel ASC"
                ).fetchall()
            out: list[ChannelMetricRecord] = []
            for r in rows:
                r_keys = r.keys()
                out.append(
                    ChannelMetricRecord(
                        slug=str(r["slug"]),
                        channel=str(r["channel"]),
                        views=int(r["views"]),
                        clicks=int(r["clicks"]),
                        updated_at=str(r["updated_at"]),
                        reactions=int(r["reactions"]) if "reactions" in r_keys and r["reactions"] is not None else 0,
                        comments=int(r["comments"]) if "comments" in r_keys and r["comments"] is not None else 0,
                        reading_time_min=int(r["reading_time_min"]) if "reading_time_min" in r_keys and r["reading_time_min"] is not None else 0,
                        remote_published_at=str(r["remote_published_at"]) if "remote_published_at" in r_keys and r["remote_published_at"] is not None else "",
                    )
                )
            return out

    def record_metric_snapshot(self, *, snapshot_date: str) -> int:
        """Persist daily channel & all-channel rollup snapshots for Cloudflare-style time-series charts."""
        snap_day = snapshot_date.strip()[:10]
        if not snap_day:
            return 0
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                cm_rows = conn.execute(
                    """
                    SELECT channel,
                           COALESCE(SUM(views), 0) AS views,
                           COALESCE(SUM(reactions), 0) AS reactions,
                           COALESCE(SUM(comments), 0) AS comments,
                           COALESCE(SUM(clicks), 0) AS clicks
                      FROM channel_metrics
                     GROUP BY channel
                    """
                ).fetchall()
                by_ch: dict[str, dict[str, int]] = {}
                for r in cm_rows:
                    ch = str(r["channel"])
                    by_ch[ch] = {
                        "views": int(r["views"]),
                        "reactions": int(r["reactions"]),
                        "comments": int(r["comments"]),
                        "engagement": int(r["reactions"]) + int(r["comments"]),
                        "clicks": int(r["clicks"]),
                        "articles_live": 0,
                        "free_orders": 0,
                        "paid_orders": 0,
                        "gross_cents": 0,
                        "net_cents": 0,
                    }

                live_counts = {
                    "devto": conn.execute("SELECT COUNT(*) FROM articles WHERE devto_article_id IS NOT NULL").fetchone()[0],
                    "whop": conn.execute("SELECT COUNT(*) FROM articles WHERE whop_post_id IS NOT NULL").fetchone()[0],
                    "patreon": conn.execute("SELECT COUNT(*) FROM articles WHERE patreon_post_id IS NOT NULL").fetchone()[0],
                    "medium": conn.execute("SELECT COUNT(*) FROM articles WHERE medium_url IS NOT NULL OR medium_post_id IS NOT NULL").fetchone()[0],
                    "substack": conn.execute("SELECT COUNT(*) FROM articles WHERE substack_url IS NOT NULL OR substack_post_id IS NOT NULL").fetchone()[0],
                    "blogger": conn.execute("SELECT COUNT(*) FROM articles WHERE blogger_post_id IS NOT NULL").fetchone()[0],
                    "pinterest": conn.execute("SELECT COUNT(*) FROM articles WHERE pinterest_pin_id IS NOT NULL").fetchone()[0],
                    "canonical_site": conn.execute("SELECT COUNT(*) FROM articles WHERE status IN ('code_verified', 'staged_draft', 'published_live')").fetchone()[0],
                }
                for ch_k, cnt_v in live_counts.items():
                    slot = by_ch.setdefault(
                        ch_k,
                        {
                            "views": 0,
                            "reactions": 0,
                            "comments": 0,
                            "engagement": 0,
                            "clicks": 0,
                            "articles_live": 0,
                            "free_orders": 0,
                            "paid_orders": 0,
                            "gross_cents": 0,
                            "net_cents": 0,
                        },
                    )
                    slot["articles_live"] = int(cnt_v or 0)

                ord_rows = conn.execute(
                    "SELECT storefront, utm_source, gross_cents, net_cents FROM store_orders WHERE refunded = 0"
                ).fetchall()
                total_free = 0
                total_paid = 0
                total_gross = 0
                total_net = 0
                for o in ord_rows:
                    gc = int(o["gross_cents"] or 0)
                    nc = int(o["net_cents"] or 0)
                    if gc > 0:
                        total_paid += 1
                    else:
                        total_free += 1
                    total_gross += gc
                    total_net += nc
                    raw_src = str(o["utm_source"] or o["storefront"] or "").strip().lower()
                    ch_target = raw_src if raw_src in by_ch else str(o["storefront"] or "").strip().lower()
                    if ch_target in by_ch:
                        if gc > 0:
                            by_ch[ch_target]["paid_orders"] += 1
                        else:
                            by_ch[ch_target]["free_orders"] += 1
                        by_ch[ch_target]["gross_cents"] += gc
                        by_ch[ch_target]["net_cents"] += nc

                rollup = {
                    "views": sum(v["views"] for v in by_ch.values()),
                    "reactions": sum(v["reactions"] for v in by_ch.values()),
                    "comments": sum(v["comments"] for v in by_ch.values()),
                    "engagement": sum(v["engagement"] for v in by_ch.values()),
                    "clicks": sum(v["clicks"] for v in by_ch.values()),
                    "articles_live": int(live_counts["canonical_site"] or 0),
                    "free_orders": total_free,
                    "paid_orders": total_paid,
                    "gross_cents": total_gross,
                    "net_cents": total_net,
                }
                by_ch["all"] = rollup

                written = 0
                for ch_name, vals in by_ch.items():
                    conn.execute(
                        """
                        INSERT INTO metric_snapshots (
                            snapshot_date, channel, views, reactions, comments, engagement,
                            clicks, articles_live, free_orders, paid_orders,
                            gross_cents, net_cents, recorded_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(snapshot_date, channel) DO UPDATE SET
                            views = excluded.views,
                            reactions = excluded.reactions,
                            comments = excluded.comments,
                            engagement = excluded.engagement,
                            clicks = excluded.clicks,
                            articles_live = excluded.articles_live,
                            free_orders = excluded.free_orders,
                            paid_orders = excluded.paid_orders,
                            gross_cents = excluded.gross_cents,
                            net_cents = excluded.net_cents,
                            recorded_at = excluded.recorded_at
                        """,
                        (
                            snap_day,
                            ch_name,
                            vals["views"],
                            vals["reactions"],
                            vals["comments"],
                            vals["engagement"],
                            vals["clicks"],
                            vals["articles_live"],
                            vals["free_orders"],
                            vals["paid_orders"],
                            vals["gross_cents"],
                            vals["net_cents"],
                            now,
                        ),
                    )
                    written += 1
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
        return written

    def list_metric_snapshots(self, *, limit_days: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            dates = [
                str(r["snapshot_date"])
                for r in conn.execute(
                    "SELECT DISTINCT snapshot_date FROM metric_snapshots ORDER BY snapshot_date DESC LIMIT ?",
                    (max(1, int(limit_days)),),
                ).fetchall()
            ]
            if not dates:
                return []
            min_date = min(dates)
            rows = conn.execute(
                """
                SELECT * FROM metric_snapshots
                 WHERE snapshot_date >= ?
                 ORDER BY snapshot_date ASC, channel ASC
                """,
                (min_date,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_publish_runs(self, *, limit: int = 25) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, run_id, started_at, finished_at, mode,
                       articles_verified, articles_staged, status, details_json
                  FROM publish_runs
                 ORDER BY id DESC
                 LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                try:
                    details = json.loads(r["details_json"] or "{}")
                except ValueError:
                    details = {}
                out.append(
                    {
                        "id": int(r["id"]),
                        "run_id": str(r["run_id"]),
                        "started_at": str(r["started_at"]),
                        "finished_at": str(r["finished_at"]),
                        "mode": str(r["mode"]),
                        "articles_verified": int(r["articles_verified"]),
                        "articles_staged": int(r["articles_staged"]),
                        "status": str(r["status"]),
                        "details": details,
                    }
                )
            return out

    def record_publish_run(
        self,
        *,
        run_id: str,
        started_at: str,
        finished_at: str,
        mode: str,
        articles_verified: int,
        articles_staged: int,
        status: str,
        details: dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO publish_runs (
                    run_id, started_at, finished_at, mode,
                    articles_verified, articles_staged, status, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    started_at,
                    finished_at,
                    mode,
                    articles_verified,
                    articles_staged,
                    status,
                    json.dumps(details),
                ),
            )

    def summary_counts(self) -> dict[str, Any]:
        with self._connect() as conn:
            sig_total = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
            sig_unused = conn.execute("SELECT COUNT(*) FROM signals WHERE used_at IS NULL").fetchone()[0]
            art_total = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            art_verified = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE status IN ('code_verified', 'staged_draft', 'published_live')"
            ).fetchone()[0]
            art_staged = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE devto_article_id IS NOT NULL"
            ).fetchone()[0]
            art_blogger = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE blogger_post_id IS NOT NULL"
            ).fetchone()[0]
            art_pinterest = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE pinterest_pin_id IS NOT NULL"
            ).fetchone()[0]
            art_patreon = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE patreon_post_id IS NOT NULL"
            ).fetchone()[0]
            art_whop = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE whop_post_id IS NOT NULL"
            ).fetchone()[0]
            art_medium = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE medium_url IS NOT NULL OR medium_post_id IS NOT NULL"
            ).fetchone()[0]
            art_substack = conn.execute(
                "SELECT COUNT(*) FROM articles WHERE substack_url IS NOT NULL OR substack_post_id IS NOT NULL"
            ).fetchone()[0]
            paid_orders = conn.execute(
                "SELECT COUNT(*) FROM store_orders WHERE refunded = 0 AND gross_cents > 0"
            ).fetchone()[0]
            net_cents = conn.execute(
                "SELECT COALESCE(SUM(net_cents), 0) FROM store_orders WHERE refunded = 0"
            ).fetchone()[0]
            runs_total = conn.execute("SELECT COUNT(*) FROM publish_runs").fetchone()[0]
        return {
            "signals_total": int(sig_total),
            "signals_unused": int(sig_unused),
            "articles_total": int(art_total),
            "articles_verified": int(art_verified),
            "articles_staged_remote": int(art_staged),
            "articles_blogger_remote": int(art_blogger),
            "articles_pinterest_remote": int(art_pinterest),
            "articles_patreon_remote": int(art_patreon),
            "articles_whop_remote": int(art_whop),
            "articles_medium_remote": int(art_medium),
            "articles_substack_remote": int(art_substack),
            "store_orders_paid": int(paid_orders),
            "net_revenue_cents": int(net_cents),
            "publish_runs_total": int(runs_total),
        }
