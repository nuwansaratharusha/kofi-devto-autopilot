#!/usr/bin/env python3
"""Faultless AI Cost-Firewall Gateway, Live /admin Dashboard & Stdlib Guardrail Decorators.

MIT License — Copyright (c) 2026 Tharusha Nuwansara (Faultless AI).

100% Python 3.11+ standard library (zero third-party runtime dependencies).
Runs cleanly under `python3 -E -s` and `python3 -I`.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import hashlib
import hmac
import html
import json
import math
import random
import re
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlparse


class GatewayError(RuntimeError):
    """Base error for Faultless Gateway operations."""

    status_code = 500


class BudgetExceededError(GatewayError):
    """Raised when an API key hits its cent or token hard ceiling."""

    status_code = 402


class AimdThrottledError(GatewayError):
    """Raised when the AIMD concurrency window is saturated or throttled (HTTP 429)."""

    status_code = 429


class WebhookVerificationError(ValueError):
    """Raised when an incoming webhook signature or timestamp is invalid."""

    status_code = 401


class WebhookReplayError(WebhookVerificationError):
    """Raised when a valid webhook nonce has already been processed."""

    status_code = 409


def _require_non_neg_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _require_pos_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def sign_webhook(
    secret: str | bytes,
    payload_bytes: bytes,
    *,
    timestamp: int | None = None,
    nonce: str = "evt_1",
) -> str:
    """Create a constant-time SHA-256 webhook signature header (`t=...,id=...,v1=...`)."""
    ts = int(time.time()) if timestamp is None else int(timestamp)
    if not nonce or not isinstance(nonce, str):
        raise ValueError("nonce must be a non-empty string")
    secret_bytes = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)
    signed = f"{ts}.{nonce}.".encode("utf-8") + payload_bytes
    digest = hmac.new(secret_bytes, signed, hashlib.sha256).hexdigest()
    return f"t={ts},id={nonce},v1={digest}"


class GatewayState:
    """Thread-safe SQLite WAL state engine for budgets, AIMD 429 control, webhooks & jobs."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        clock: Callable[[], float] | None = None,
        default_cap_cents: int = 200,
        default_cap_tokens: int = 100_000,
        aimd_initial: float = 4.0,
        aimd_min: int = 1,
        aimd_max: int = 32,
        aimd_backoff_ratio: float = 0.6,
    ) -> None:
        self.db_path = str(db_path)
        self._is_memory = self.db_path == ":memory:"
        self._clock = clock or time.time
        self.default_cap_cents = _require_non_neg_int(default_cap_cents, "default_cap_cents")
        self.default_cap_tokens = _require_non_neg_int(default_cap_tokens, "default_cap_tokens")
        self.aimd_min = _require_pos_int(aimd_min, "aimd_min")
        self.aimd_max = _require_pos_int(aimd_max, "aimd_max")
        if self.aimd_max < self.aimd_min:
            raise ValueError("aimd_max must be >= aimd_min")
        if not (0.0 < aimd_backoff_ratio < 1.0):
            raise ValueError("aimd_backoff_ratio must be strictly between 0 and 1")
        self.aimd_initial = max(float(self.aimd_min), min(float(self.aimd_max), float(aimd_initial)))
        self.aimd_backoff_ratio = float(aimd_backoff_ratio)

        self._lock = threading.RLock()
        self._in_flight: dict[str, int] = {}
        self._memory_conn: sqlite3.Connection | None = None

        if self._is_memory:
            self._memory_conn = sqlite3.connect(
                ":memory:",
                isolation_level=None,
                check_same_thread=False,
            )
            self._memory_conn.execute("PRAGMA busy_timeout=5000;")
            self._memory_conn.execute("PRAGMA foreign_keys=ON;")
        else:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._init_schema()

    def __enter__(self) -> GatewayState:
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            if self._memory_conn is not None:
                self._memory_conn.close()
                self._memory_conn = None

    @staticmethod
    def _is_lock_error(exc: sqlite3.OperationalError) -> bool:
        err_code = getattr(exc, "sqlite_errorcode", None)
        if err_code in (5, 6):
            return True
        msg = str(exc).lower()
        return "locked" in msg or "busy" in msg

    @classmethod
    def _run_with_lock_retry(
        cls,
        fn: Callable[[], Any],
        *,
        max_attempts: int = 32,
    ) -> Any:
        for attempt in range(max_attempts):
            try:
                return fn()
            except sqlite3.OperationalError as exc:
                if cls._is_lock_error(exc) and attempt < max_attempts - 1:
                    time.sleep(random.uniform(0.002, 0.015))
                    continue
                raise

    def _open_connection(self) -> sqlite3.Connection:
        def _attempt() -> sqlite3.Connection:
            conn = sqlite3.connect(
                self.db_path,
                timeout=5.0,
                isolation_level=None,
                check_same_thread=False,
            )
            try:
                conn.execute("PRAGMA busy_timeout=5000;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute("PRAGMA foreign_keys=ON;")
                return conn
            except Exception:
                conn.close()
                raise

        return self._run_with_lock_retry(_attempt)

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if self._is_memory:
            if self._memory_conn is None:
                raise GatewayError("In-memory GatewayState has already been closed")
            yield self._memory_conn
            return

        conn = self._open_connection()
        try:
            yield conn
        finally:
            conn.close()

    @classmethod
    def _begin_immediate(cls, conn: sqlite3.Connection) -> None:
        def _attempt() -> None:
            try:
                conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if cls._is_lock_error(exc) and conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                raise

        cls._run_with_lock_retry(_attempt)

    def _execute_schema_init(
        self,
        statements: tuple[str, ...],
        *,
        post_init: Callable[[sqlite3.Connection], None] | None = None,
    ) -> None:
        def _attempt() -> None:
            with self._lock, self._connect() as conn:
                if not self._is_memory:
                    conn.execute("PRAGMA busy_timeout=5000;")
                    conn.execute("PRAGMA journal_mode=WAL;")
                    conn.execute("PRAGMA synchronous=NORMAL;")
                self._begin_immediate(conn)
                try:
                    for stmt in statements:
                        conn.execute(stmt)
                    if post_init is not None:
                        post_init(conn)
                    if conn.in_transaction:
                        conn.execute("COMMIT")
                except Exception:
                    if conn.in_transaction:
                        try:
                            conn.execute("ROLLBACK")
                        except sqlite3.Error:
                            pass
                    raise

        if self._is_memory:
            _attempt()
        else:
            self._run_with_lock_retry(_attempt, max_attempts=32)

    def _run_write_tx(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        def _attempt() -> Any:
            with self._lock, self._connect() as conn:
                self._begin_immediate(conn)
                try:
                    result = fn(conn)
                    if conn.in_transaction:
                        conn.execute("COMMIT")
                    return result
                except Exception:
                    if conn.in_transaction:
                        try:
                            conn.execute("ROLLBACK")
                        except sqlite3.Error:
                            pass
                    raise

        if self._is_memory:
            return _attempt()
        return self._run_with_lock_retry(_attempt)

    def _run_read(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        def _attempt() -> Any:
            with self._lock, self._connect() as conn:
                return fn(conn)

        if self._is_memory:
            return _attempt()
        return self._run_with_lock_retry(_attempt)

    def _init_schema(self) -> None:
        now = self._clock()
        self._execute_schema_init(
            (
                """
                CREATE TABLE IF NOT EXISTS api_keys (
                    api_key TEXT PRIMARY KEY,
                    label TEXT NOT NULL DEFAULT '',
                    cap_cents INTEGER NOT NULL CHECK(cap_cents >= 0),
                    cap_tokens INTEGER NOT NULL CHECK(cap_tokens >= 0),
                    spent_cents INTEGER NOT NULL DEFAULT 0,
                    reserved_cents INTEGER NOT NULL DEFAULT 0,
                    spent_tokens INTEGER NOT NULL DEFAULT 0,
                    reserved_tokens INTEGER NOT NULL DEFAULT 0,
                    blocked_requests INTEGER NOT NULL DEFAULT 0,
                    saved_cents INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS token_reservations (
                    reservation_id TEXT PRIMARY KEY,
                    api_key TEXT NOT NULL REFERENCES api_keys(api_key),
                    estimated_tokens INTEGER NOT NULL,
                    estimated_cents INTEGER NOT NULL,
                    actual_tokens INTEGER,
                    actual_cents INTEGER,
                    status TEXT NOT NULL CHECK(status IN ('reserved', 'committed', 'released')),
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS aimd_state (
                    scope TEXT PRIMARY KEY,
                    current_limit REAL NOT NULL,
                    min_limit INTEGER NOT NULL,
                    max_limit INTEGER NOT NULL,
                    backoff_ratio REAL NOT NULL,
                    healthy_count INTEGER NOT NULL DEFAULT 0,
                    throttled_429_count INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS webhook_nonces (
                    nonce TEXT PRIMARY KEY,
                    source TEXT NOT NULL DEFAULT 'webhook',
                    received_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS gateway_jobs (
                    job_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    priority INTEGER NOT NULL DEFAULT 100,
                    status TEXT NOT NULL CHECK(status IN ('queued', 'leased', 'completed', 'dead_letter')),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    available_at REAL NOT NULL,
                    lease_owner TEXT,
                    lease_expires_at REAL,
                    last_error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_gateway_jobs_claim
                ON gateway_jobs(topic, status, available_at, priority)
                """,
                """
                CREATE TABLE IF NOT EXISTS cron_leases (
                    lease_name TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """,
            ),
            post_init=lambda conn: self._ensure_aimd_row(conn, "global", now),
        )

    def _ensure_aimd_row(self, conn: sqlite3.Connection, scope: str, now: float) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO aimd_state(
                scope, current_limit, min_limit, max_limit, backoff_ratio,
                healthy_count, throttled_429_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, 0, 0, ?)
            """,
            (scope, self.aimd_initial, self.aimd_min, self.aimd_max, self.aimd_backoff_ratio, now),
        )

    def upsert_api_key(
        self,
        api_key: str,
        *,
        cap_cents: int,
        cap_tokens: int,
        label: str = "",
    ) -> dict[str, Any]:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("api_key must be a non-empty string")
        api_key = api_key.strip()
        cap_c = _require_non_neg_int(cap_cents, "cap_cents")
        cap_t = _require_non_neg_int(cap_tokens, "cap_tokens")
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> tuple[Any, ...]:
            conn.execute(
                """
                INSERT INTO api_keys(api_key, label, cap_cents, cap_tokens, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(api_key) DO UPDATE SET
                    cap_cents = excluded.cap_cents,
                    cap_tokens = excluded.cap_tokens,
                    label = CASE WHEN excluded.label != '' THEN excluded.label ELSE api_keys.label END,
                    updated_at = excluded.updated_at
                """,
                (api_key, label, cap_c, cap_t, now),
            )
            row = conn.execute(
                """
                SELECT api_key, label, cap_cents, cap_tokens, spent_cents, reserved_cents,
                       spent_tokens, reserved_tokens, blocked_requests, saved_cents, updated_at
                FROM api_keys WHERE api_key = ?
                """,
                (api_key,),
            ).fetchone()
            assert row is not None
            return row

        row = self._run_write_tx(_tx)
        return self._format_key_row(row)

    @staticmethod
    def _format_key_row(row: tuple[Any, ...]) -> dict[str, Any]:
        (
            api_key,
            label,
            cap_cents,
            cap_tokens,
            spent_cents,
            reserved_cents,
            spent_tokens,
            reserved_tokens,
            blocked_requests,
            saved_cents,
            updated_at,
        ) = row
        return {
            "api_key": str(api_key),
            "label": str(label),
            "cap_cents": int(cap_cents),
            "cap_tokens": int(cap_tokens),
            "spent_cents": int(spent_cents),
            "reserved_cents": int(reserved_cents),
            "spent_tokens": int(spent_tokens),
            "reserved_tokens": int(reserved_tokens),
            "remaining_cents": max(0, int(cap_cents) - int(spent_cents) - int(reserved_cents)),
            "remaining_tokens": max(0, int(cap_tokens) - int(spent_tokens) - int(reserved_tokens)),
            "blocked_requests": int(blocked_requests),
            "saved_cents": int(saved_cents),
            "updated_at": float(updated_at),
        }

    def reserve_tokens(
        self,
        api_key: str,
        *,
        estimated_tokens: int,
        estimated_cents: int,
        reservation_id: str | None = None,
        default_cap_cents: int | None = None,
        default_cap_tokens: int | None = None,
    ) -> dict[str, Any]:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("api_key must be a non-empty string")
        api_key = api_key.strip()
        est_t = _require_non_neg_int(estimated_tokens, "estimated_tokens")
        est_c = _require_non_neg_int(estimated_cents, "estimated_cents")
        def_c = self.default_cap_cents if default_cap_cents is None else _require_non_neg_int(default_cap_cents, "default_cap_cents")
        def_t = self.default_cap_tokens if default_cap_tokens is None else _require_non_neg_int(default_cap_tokens, "default_cap_tokens")
        if reservation_id is not None:
            if not isinstance(reservation_id, str) or not reservation_id.strip():
                raise ValueError("reservation_id must be a non-empty string")
            res_id = reservation_id.strip()
        else:
            res_id = f"res_{uuid.uuid4().hex[:12]}"
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> dict[str, Any]:
            conn.execute(
                """
                INSERT OR IGNORE INTO api_keys(api_key, label, cap_cents, cap_tokens, updated_at)
                VALUES (?, '', ?, ?, ?)
                """,
                (api_key, def_c, def_t, now),
            )
            row = conn.execute(
                """
                SELECT cap_cents, cap_tokens, spent_cents, reserved_cents,
                       spent_tokens, reserved_tokens, blocked_requests, saved_cents
                FROM api_keys WHERE api_key = ?
                """,
                (api_key,),
            ).fetchone()
            assert row is not None
            cap_c, cap_t, spent_c, res_c, spent_t, res_t, blocked, saved = (int(x) for x in row)

            cents_overflow = (spent_c + res_c + est_c) > cap_c
            tokens_overflow = (spent_t + res_t + est_t) > cap_t
            if cents_overflow or tokens_overflow:
                new_blocked = blocked + 1
                new_saved = saved + est_c
                conn.execute(
                    """
                    UPDATE api_keys
                    SET blocked_requests = ?, saved_cents = ?, updated_at = ?
                    WHERE api_key = ?
                    """,
                    (new_blocked, new_saved, now, api_key),
                )
                return {
                    "allowed": False,
                    "status_code": 402,
                    "reason": "budget_cap_exceeded",
                    "api_key": api_key,
                    "cap_cents": cap_c,
                    "cap_tokens": cap_t,
                    "remaining_cents": max(0, cap_c - spent_c - res_c),
                    "remaining_tokens": max(0, cap_t - spent_t - res_t),
                    "blocked_requests": new_blocked,
                    "saved_cents": new_saved,
                }

            dup_res = conn.execute(
                "SELECT 1 FROM token_reservations WHERE reservation_id = ?",
                (res_id,),
            ).fetchone()
            if dup_res is not None:
                raise GatewayError(f"Duplicate reservation_id: {res_id}")

            conn.execute(
                """
                INSERT INTO token_reservations(
                    reservation_id, api_key, estimated_tokens, estimated_cents,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'reserved', ?, ?)
                """,
                (res_id, api_key, est_t, est_c, now, now),
            )
            new_res_c = res_c + est_c
            new_res_t = res_t + est_t
            conn.execute(
                """
                UPDATE api_keys
                SET reserved_cents = ?, reserved_tokens = ?, updated_at = ?
                WHERE api_key = ?
                """,
                (new_res_c, new_res_t, now, api_key),
            )
            return {
                "allowed": True,
                "status_code": 200,
                "reservation_id": res_id,
                "api_key": api_key,
                "cap_cents": cap_c,
                "cap_tokens": cap_t,
                "remaining_cents": max(0, cap_c - spent_c - new_res_c),
                "remaining_tokens": max(0, cap_t - spent_t - new_res_t),
                "blocked_requests": blocked,
                "saved_cents": saved,
            }

        return self._run_write_tx(_tx)

    def commit_usage(
        self,
        reservation_id: str,
        *,
        actual_tokens: int,
        actual_cents: int,
    ) -> dict[str, Any]:
        if not isinstance(reservation_id, str) or not reservation_id.strip():
            raise ValueError("reservation_id must be a non-empty string")
        reservation_id = reservation_id.strip()
        act_t = _require_non_neg_int(actual_tokens, "actual_tokens")
        act_c = _require_non_neg_int(actual_cents, "actual_cents")
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> dict[str, Any]:
            res_row = conn.execute(
                """
                SELECT api_key, estimated_tokens, estimated_cents, actual_tokens, actual_cents, status
                FROM token_reservations WHERE reservation_id = ?
                """,
                (reservation_id,),
            ).fetchone()
            if res_row is None:
                raise KeyError(f"Unknown reservation_id: {reservation_id}")

            api_key, est_t, est_c, prev_act_t, prev_act_c, status = res_row
            if status == "committed":
                key_row = conn.execute(
                    "SELECT spent_cents, spent_tokens FROM api_keys WHERE api_key = ?",
                    (api_key,),
                ).fetchone()
                return {
                    "reservation_id": reservation_id,
                    "api_key": str(api_key),
                    "status": "committed",
                    "already_committed": True,
                    "actual_tokens": int(prev_act_t or 0),
                    "actual_cents": int(prev_act_c or 0),
                    "spent_cents": int(key_row[0]) if key_row else 0,
                    "spent_tokens": int(key_row[1]) if key_row else 0,
                }
            if status == "released":
                raise GatewayError(f"Reservation {reservation_id} was already released")

            conn.execute(
                """
                UPDATE api_keys
                SET reserved_cents = MAX(0, reserved_cents - ?),
                    reserved_tokens = MAX(0, reserved_tokens - ?),
                    spent_cents = spent_cents + ?,
                    spent_tokens = spent_tokens + ?,
                    updated_at = ?
                WHERE api_key = ?
                """,
                (int(est_c), int(est_t), act_c, act_t, now, api_key),
            )
            conn.execute(
                """
                UPDATE token_reservations
                SET actual_tokens = ?, actual_cents = ?, status = 'committed', updated_at = ?
                WHERE reservation_id = ?
                """,
                (act_t, act_c, now, reservation_id),
            )
            key_row = conn.execute(
                "SELECT spent_cents, spent_tokens FROM api_keys WHERE api_key = ?",
                (api_key,),
            ).fetchone()
            return {
                "reservation_id": reservation_id,
                "api_key": str(api_key),
                "status": "committed",
                "already_committed": False,
                "actual_tokens": act_t,
                "actual_cents": act_c,
                "spent_cents": int(key_row[0]) if key_row else act_c,
                "spent_tokens": int(key_row[1]) if key_row else act_t,
            }

        return self._run_write_tx(_tx)

    def release_reservation(self, reservation_id: str) -> dict[str, Any]:
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> dict[str, Any]:
            res_row = conn.execute(
                """
                SELECT api_key, estimated_tokens, estimated_cents, status
                FROM token_reservations WHERE reservation_id = ?
                """,
                (reservation_id,),
            ).fetchone()
            if res_row is None:
                conn.execute("ROLLBACK")
                return {"released": False, "reason": "not_found"}

            api_key, est_t, est_c, status = res_row
            if status != "reserved":
                return {"released": False, "status": str(status)}

            conn.execute(
                """
                UPDATE api_keys
                SET reserved_cents = MAX(0, reserved_cents - ?),
                    reserved_tokens = MAX(0, reserved_tokens - ?),
                    updated_at = ?
                WHERE api_key = ?
                """,
                (int(est_c), int(est_t), now, api_key),
            )
            conn.execute(
                """
                UPDATE token_reservations
                SET status = 'released', updated_at = ?
                WHERE reservation_id = ?
                """,
                (now, reservation_id),
            )
            return {"released": True, "reservation_id": reservation_id, "status": "released"}

        return self._run_write_tx(_tx)

    def aimd_limit(self, scope: str = "global") -> int:
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> tuple[Any, ...]:
            self._ensure_aimd_row(conn, scope, now)
            row = conn.execute(
                "SELECT current_limit, min_limit, max_limit FROM aimd_state WHERE scope = ?",
                (scope,),
            ).fetchone()
            assert row is not None
            return row

        row = self._run_write_tx(_tx)
        cur_limit, min_lim, max_lim = float(row[0]), int(row[1]), int(row[2])
        return max(min_lim, min(max_lim, int(math.floor(cur_limit))))

    def aimd_record(self, *, throttled_429: bool, scope: str = "global") -> int:
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> int:
            self._ensure_aimd_row(conn, scope, now)
            row = conn.execute(
                """
                SELECT current_limit, min_limit, max_limit, backoff_ratio,
                       healthy_count, throttled_429_count
                FROM aimd_state WHERE scope = ?
                """,
                (scope,),
            ).fetchone()
            assert row is not None
            cur_lim = float(row[0])
            min_lim = int(row[1])
            max_lim = int(row[2])
            ratio = float(row[3])
            healthy = int(row[4])
            throttled = int(row[5])

            if throttled_429:
                new_lim = max(float(min_lim), cur_lim * ratio)
                throttled += 1
            else:
                new_lim = min(float(max_lim), cur_lim + 1.0)
                healthy += 1

            conn.execute(
                """
                UPDATE aimd_state
                SET current_limit = ?, healthy_count = ?, throttled_429_count = ?, updated_at = ?
                WHERE scope = ?
                """,
                (new_lim, healthy, throttled, now, scope),
            )
            return max(min_lim, min(max_lim, int(math.floor(new_lim))))

        return self._run_write_tx(_tx)

    def acquire_aimd_slot(self, scope: str = "global") -> bool:
        with self._lock:
            limit = self.aimd_limit(scope)
            in_flight = self._in_flight.get(scope, 0)
            if in_flight >= limit:
                return False
            self._in_flight[scope] = in_flight + 1
            return True

    def release_aimd_slot(self, scope: str = "global") -> None:
        with self._lock:
            in_flight = self._in_flight.get(scope, 0)
            if in_flight > 0:
                self._in_flight[scope] = in_flight - 1

    def verify_webhook(
        self,
        payload_bytes: bytes,
        signature_header: str,
        *,
        active_secret: str,
        previous_secret: str = "",
        nonce: str = "",
        timestamp: int | None = None,
        tolerance_seconds: int | None = 300,
        source: str = "webhook",
    ) -> dict[str, Any]:
        if not signature_header or not isinstance(signature_header, str):
            raise WebhookVerificationError("Missing webhook signature header")
        secrets: list[tuple[str, bytes]] = []
        if active_secret:
            secrets.append(("active", active_secret.encode("utf-8")))
        if previous_secret:
            secrets.append(("previous", previous_secret.encode("utf-8")))
        if not secrets:
            raise WebhookVerificationError("No webhook verification secrets configured")

        now = self._clock()
        header = signature_header.strip()
        matched_key = ""
        resolved_nonce = nonce.strip()
        resolved_ts = int(now) if timestamp is None else int(timestamp)

        if header.lower().startswith("sha256="):
            sig_hex = header.split("=", 1)[1].strip().lower()
            if not sig_hex:
                raise WebhookVerificationError("Empty sha256 webhook signature")
            if timestamp is not None and tolerance_seconds is not None:
                if abs(now - resolved_ts) > tolerance_seconds:
                    raise WebhookVerificationError("Webhook timestamp outside tolerance window")
            for label, sec_bytes in secrets:
                expected = hmac.new(sec_bytes, payload_bytes, hashlib.sha256).hexdigest()
                if hmac.compare_digest(expected, sig_hex):
                    matched_key = label
                    break
            if not matched_key:
                raise WebhookVerificationError("Invalid sha256 webhook signature")
            if not resolved_nonce:
                resolved_nonce = f"sha256:{sig_hex[:32]}"
        else:
            parsed: dict[str, list[str]] = {}
            for part in header.split(","):
                if "=" not in part:
                    continue
                k, v = part.strip().split("=", 1)
                parsed.setdefault(k.strip(), []).append(v.strip())

            t_vals = parsed.get("t", [])
            id_vals = parsed.get("id", [])
            v1_vals = parsed.get("v1", [])
            if not t_vals or not id_vals or not v1_vals:
                raise WebhookVerificationError("Malformed webhook signature header (expected t, id, v1)")
            try:
                resolved_ts = int(t_vals[0])
            except ValueError as exc:
                raise WebhookVerificationError("Invalid webhook timestamp") from exc
            resolved_nonce = id_vals[0]
            if not resolved_nonce:
                raise WebhookVerificationError("Empty webhook nonce")

            if tolerance_seconds is not None and abs(now - resolved_ts) > tolerance_seconds:
                raise WebhookVerificationError("Webhook timestamp outside tolerance window")

            signed = f"{resolved_ts}.{resolved_nonce}.".encode("utf-8") + payload_bytes
            for label, sec_bytes in secrets:
                expected = hmac.new(sec_bytes, signed, hashlib.sha256).hexdigest()
                if any(hmac.compare_digest(expected, cand.lower()) for cand in v1_vals):
                    matched_key = label
                    break
            if not matched_key:
                raise WebhookVerificationError("Invalid webhook HMAC signature")

        ttl = float(tolerance_seconds) if tolerance_seconds is not None and tolerance_seconds > 0 else 3600.0
        anchor_ts = max(now, float(resolved_ts)) if tolerance_seconds is not None else now
        expires_at = anchor_ts + ttl + 1.0

        def _tx(conn: sqlite3.Connection) -> None:
            conn.execute("DELETE FROM webhook_nonces WHERE expires_at < ?", (now,))
            dup = conn.execute(
                "SELECT 1 FROM webhook_nonces WHERE nonce = ?",
                (resolved_nonce,),
            ).fetchone()
            if dup is not None:
                raise WebhookReplayError(f"Duplicate webhook nonce rejected: {resolved_nonce}")
            conn.execute(
                """
                INSERT INTO webhook_nonces(nonce, source, received_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (resolved_nonce, source, now, expires_at),
            )

        self._run_write_tx(_tx)

        return {
            "verified": True,
            "nonce": resolved_nonce,
            "timestamp": resolved_ts,
            "matched_key": matched_key,
            "source": source,
        }

    def enqueue_job(
        self,
        topic: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        priority: int = 100,
        max_attempts: int = 3,
        delay_seconds: float = 0.0,
    ) -> dict[str, Any]:
        if not topic or not isinstance(topic, str):
            raise ValueError("topic must be a non-empty string")
        _require_pos_int(max_attempts, "max_attempts")
        if isinstance(priority, bool) or not isinstance(priority, int):
            raise ValueError("priority must be an int")
        idem_key = idempotency_key or f"idem_{uuid.uuid4().hex}"
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        payload_json = json.dumps(payload, sort_keys=True)
        now = self._clock()
        available_at = now + max(0.0, float(delay_seconds))

        def _tx(conn: sqlite3.Connection) -> tuple[dict[str, Any], bool]:
            existing = conn.execute(
                """
                SELECT job_id, topic, idempotency_key, payload_json, priority, status,
                       attempts, max_attempts, available_at, lease_owner, lease_expires_at,
                       last_error, created_at, updated_at
                FROM gateway_jobs WHERE idempotency_key = ?
                """,
                (idem_key,),
            ).fetchone()
            if existing is not None:
                return self._format_job_row(existing), True

            conn.execute(
                """
                INSERT INTO gateway_jobs(
                    job_id, topic, idempotency_key, payload_json, priority, status,
                    attempts, max_attempts, available_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'queued', 0, ?, ?, ?, ?)
                """,
                (job_id, topic, idem_key, payload_json, priority, max_attempts, available_at, now, now),
            )
            row = conn.execute(
                """
                SELECT job_id, topic, idempotency_key, payload_json, priority, status,
                       attempts, max_attempts, available_at, lease_owner, lease_expires_at,
                       last_error, created_at, updated_at
                FROM gateway_jobs WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
            assert row is not None
            return self._format_job_row(row), False

        res, deduplicated = self._run_write_tx(_tx)
        res["deduplicated"] = deduplicated
        return res

    @staticmethod
    def _format_job_row(row: tuple[Any, ...]) -> dict[str, Any]:
        (
            job_id,
            topic,
            idem_key,
            payload_json,
            priority,
            status,
            attempts,
            max_attempts,
            available_at,
            lease_owner,
            lease_expires_at,
            last_error,
            created_at,
            updated_at,
        ) = row
        return {
            "job_id": str(job_id),
            "topic": str(topic),
            "idempotency_key": str(idem_key),
            "payload": json.loads(payload_json),
            "priority": int(priority),
            "status": str(status),
            "attempts": int(attempts),
            "max_attempts": int(max_attempts),
            "available_at": float(available_at),
            "lease_owner": lease_owner,
            "lease_expires_at": float(lease_expires_at) if lease_expires_at is not None else None,
            "last_error": last_error,
            "created_at": float(created_at),
            "updated_at": float(updated_at),
        }

    def claim_job(
        self,
        topic: str,
        *,
        worker_id: str,
        visibility_timeout: float = 30.0,
    ) -> dict[str, Any] | None:
        now = self._clock()
        lease_exp = now + max(0.1, float(visibility_timeout))

        def _tx(conn: sqlite3.Connection) -> tuple[Any, ...] | None:
            conn.execute(
                """
                UPDATE gateway_jobs
                SET status = CASE WHEN attempts >= max_attempts THEN 'dead_letter' ELSE 'queued' END,
                    lease_owner = NULL,
                    lease_expires_at = NULL,
                    last_error = COALESCE(last_error, 'lease_expired'),
                    updated_at = ?
                WHERE status = 'leased' AND lease_expires_at <= ?
                """,
                (now, now),
            )
            row = conn.execute(
                """
                SELECT job_id FROM gateway_jobs
                WHERE topic = ? AND status = 'queued' AND available_at <= ?
                ORDER BY priority ASC, created_at ASC
                LIMIT 1
                """,
                (topic, now),
            ).fetchone()
            if row is None:
                return None
            job_id = str(row[0])
            conn.execute(
                """
                UPDATE gateway_jobs
                SET status = 'leased',
                    attempts = attempts + 1,
                    lease_owner = ?,
                    lease_expires_at = ?,
                    updated_at = ?
                WHERE job_id = ?
                """,
                (worker_id, lease_exp, now, job_id),
            )
            return conn.execute(
                """
                SELECT job_id, topic, idempotency_key, payload_json, priority, status,
                       attempts, max_attempts, available_at, lease_owner, lease_expires_at,
                       last_error, created_at, updated_at
                FROM gateway_jobs WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()

        claimed = self._run_write_tx(_tx)
        return self._format_job_row(claimed) if claimed is not None else None

    def ack_job(self, job_id: str, *, worker_id: str | None = None) -> bool:
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> bool:
            if worker_id is None:
                cur = conn.execute(
                    """
                    UPDATE gateway_jobs
                    SET status = 'completed', lease_owner = NULL, lease_expires_at = NULL, updated_at = ?
                    WHERE job_id = ? AND status = 'leased'
                    """,
                    (now, job_id),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE gateway_jobs
                    SET status = 'completed', lease_owner = NULL, lease_expires_at = NULL, updated_at = ?
                    WHERE job_id = ? AND status = 'leased' AND lease_owner = ?
                    """,
                    (now, job_id, worker_id),
                )
            return cur.rowcount == 1

        return bool(self._run_write_tx(_tx))

    def nack_job(self, job_id: str, *, error: str, base_backoff: float = 1.0) -> dict[str, Any]:
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> tuple[Any, ...]:
            row = conn.execute(
                "SELECT status, attempts, max_attempts FROM gateway_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"Unknown job_id: {job_id}")
            status, attempts, max_attempts = str(row[0]), int(row[1]), int(row[2])
            if status != "leased":
                raise GatewayError(f"Cannot nack job {job_id} in status '{status}' (must be 'leased')")
            if attempts >= max_attempts:
                conn.execute(
                    """
                    UPDATE gateway_jobs
                    SET status = 'dead_letter', lease_owner = NULL, lease_expires_at = NULL,
                        last_error = ?, updated_at = ?
                    WHERE job_id = ? AND status = 'leased'
                    """,
                    (error, now, job_id),
                )
            else:
                delay = float(base_backoff) * (2 ** max(0, attempts - 1))
                conn.execute(
                    """
                    UPDATE gateway_jobs
                    SET status = 'queued', available_at = ?, lease_owner = NULL,
                        lease_expires_at = NULL, last_error = ?, updated_at = ?
                    WHERE job_id = ? AND status = 'leased'
                    """,
                    (now + delay, error, now, job_id),
                )
            updated = conn.execute(
                """
                SELECT job_id, topic, idempotency_key, payload_json, priority, status,
                       attempts, max_attempts, available_at, lease_owner, lease_expires_at,
                       last_error, created_at, updated_at
                FROM gateway_jobs WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
            assert updated is not None
            return updated

        updated = self._run_write_tx(_tx)
        return self._format_job_row(updated)

    def replay_dead_letters(self, topic: str | None = None) -> int:
        now = self._clock()

        def _tx(conn: sqlite3.Connection) -> int:
            if topic:
                cur = conn.execute(
                    """
                    UPDATE gateway_jobs
                    SET status = 'queued', attempts = 0, available_at = ?,
                        lease_owner = NULL, lease_expires_at = NULL, updated_at = ?
                    WHERE status = 'dead_letter' AND topic = ?
                    """,
                    (now, now, topic),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE gateway_jobs
                    SET status = 'queued', attempts = 0, available_at = ?,
                        lease_owner = NULL, lease_expires_at = NULL, updated_at = ?
                    WHERE status = 'dead_letter'
                    """,
                    (now, now),
                )
            return int(cur.rowcount)

        return int(self._run_write_tx(_tx))

    def list_dead_letters(self, limit: int = 50) -> list[dict[str, Any]]:
        lim = _require_pos_int(limit, "limit")
        rows = self._run_read(
            lambda conn: conn.execute(
                """
                SELECT job_id, topic, idempotency_key, payload_json, priority, status,
                       attempts, max_attempts, available_at, lease_owner, lease_expires_at,
                       last_error, created_at, updated_at
                FROM gateway_jobs
                WHERE status = 'dead_letter'
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (lim,),
            ).fetchall()
        )
        return [self._format_job_row(r) for r in rows]

    def queue_stats(self) -> dict[str, int]:
        counts = {"queued": 0, "leased": 0, "completed": 0, "dead_letter": 0}
        rows = self._run_read(
            lambda conn: conn.execute(
                "SELECT status, COUNT(*) FROM gateway_jobs GROUP BY status"
            ).fetchall()
        )
        for status, count in rows:
            if status in counts:
                counts[str(status)] = int(count)
        return counts

    def acquire_cron_lease(
        self,
        lease_name: str,
        *,
        owner_id: str,
        ttl_seconds: float = 60.0,
    ) -> bool:
        if not lease_name or not owner_id:
            raise ValueError("lease_name and owner_id must be non-empty")
        now = self._clock()
        expires_at = now + max(0.05, float(ttl_seconds))

        def _tx(conn: sqlite3.Connection) -> bool:
            existing = conn.execute(
                "SELECT owner_id, expires_at FROM cron_leases WHERE lease_name = ?",
                (lease_name,),
            ).fetchone()
            if existing is not None:
                cur_owner, cur_exp = str(existing[0]), float(existing[1])
                if cur_exp > now and cur_owner != owner_id:
                    conn.execute("ROLLBACK")
                    return False
            conn.execute(
                """
                INSERT INTO cron_leases(lease_name, owner_id, expires_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(lease_name) DO UPDATE SET
                    owner_id = excluded.owner_id,
                    expires_at = excluded.expires_at,
                    updated_at = excluded.updated_at
                """,
                (lease_name, owner_id, expires_at, now),
            )
            return True

        return bool(self._run_write_tx(_tx))

    def release_cron_lease(self, lease_name: str, *, owner_id: str) -> bool:
        def _tx(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "DELETE FROM cron_leases WHERE lease_name = ? AND owner_id = ?",
                (lease_name, owner_id),
            )
            return cur.rowcount > 0

        return bool(self._run_write_tx(_tx))

    def get_metrics(self, scope: str = "global") -> dict[str, Any]:
        now = self._clock()

        def _read_snapshot(
            conn: sqlite3.Connection,
        ) -> tuple[list[tuple[Any, ...]], tuple[Any, ...] | None, tuple[Any, ...] | None]:
            aimd_row = conn.execute(
                """
                SELECT current_limit, min_limit, max_limit, backoff_ratio,
                       healthy_count, throttled_429_count
                FROM aimd_state WHERE scope = ?
                """,
                (scope,),
            ).fetchone()
            if aimd_row is None:
                return [], None, None
            key_rows = conn.execute(
                """
                SELECT api_key, label, cap_cents, cap_tokens, spent_cents, reserved_cents,
                       spent_tokens, reserved_tokens, blocked_requests, saved_cents, updated_at
                FROM api_keys
                ORDER BY updated_at DESC, api_key ASC
                """
            ).fetchall()
            nonce_row = conn.execute(
                "SELECT COUNT(*) FROM webhook_nonces WHERE expires_at > ?",
                (now,),
            ).fetchone()
            return key_rows, aimd_row, nonce_row

        key_rows, aimd_row, nonce_row = self._run_read(_read_snapshot)
        if aimd_row is None:
            self._run_write_tx(lambda conn: self._ensure_aimd_row(conn, scope, now))
            key_rows, aimd_row, nonce_row = self._run_read(_read_snapshot)

        keys = [self._format_key_row(r) for r in key_rows]
        queue = self.queue_stats()
        dead_letters = self.list_dead_letters(limit=25)
        assert aimd_row is not None
        cur_lim, min_lim, max_lim, ratio, healthy, throttled = aimd_row
        concurrency_limit = max(int(min_lim), min(int(max_lim), int(math.floor(float(cur_lim)))))

        return {
            "keys": keys,
            "totals": {
                "active_keys": len(keys),
                "total_spent_cents": sum(k["spent_cents"] for k in keys),
                "total_reserved_cents": sum(k["reserved_cents"] for k in keys),
                "total_saved_cents": sum(k["saved_cents"] for k in keys),
                "total_blocked_requests": sum(k["blocked_requests"] for k in keys),
            },
            "aimd": {
                "scope": scope,
                "concurrency_limit": concurrency_limit,
                "in_flight": self._in_flight.get(scope, 0),
                "min_limit": int(min_lim),
                "max_limit": int(max_lim),
                "backoff_ratio": float(ratio),
                "healthy_count": int(healthy),
                "throttled_429_count": int(throttled),
            },
            "queue": queue,
            "dead_letters": dead_letters,
            "nonces_active": int(nonce_row[0]) if nonce_row else 0,
        }


# ---------------------------------------------------------------------------
# Four Drop-In SDK Decorators
# ---------------------------------------------------------------------------


def token_budget_guard(
    state: GatewayState,
    *,
    api_key: str,
    estimated_tokens: int = 1000,
    estimated_cents: int = 5,
    usage_extractor: Callable[[Any], tuple[int, int]] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Enforce an atomic SQLite WAL cent/token hard cap around any Python call."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            reservation = state.reserve_tokens(
                api_key,
                estimated_tokens=estimated_tokens,
                estimated_cents=estimated_cents,
            )
            if not reservation["allowed"]:
                raise BudgetExceededError(
                    f"Budget cap exceeded for '{api_key}': "
                    f"{reservation['remaining_cents']}c / {reservation['remaining_tokens']}t remaining"
                )
            res_id = str(reservation["reservation_id"])
            committed = False
            try:
                result = fn(*args, **kwargs)
                if usage_extractor is not None:
                    act_tokens, act_cents = usage_extractor(result)
                else:
                    act_tokens, act_cents = estimated_tokens, estimated_cents
                state.commit_usage(res_id, actual_tokens=act_tokens, actual_cents=act_cents)
                committed = True
                return result
            finally:
                if not committed:
                    state.release_reservation(res_id)

        return wrapper

    return decorator


def aimd_breaker(
    state: GatewayState,
    *,
    scope: str = "global",
    is_429: Callable[[BaseException], bool] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """TCP-AIMD concurrency controller (+1 healthy, *0.6 on HTTP 429 down to min_limit=1)."""

    def _default_is_429(exc: BaseException) -> bool:
        status_code = getattr(exc, "status_code", None)
        code = getattr(exc, "code", None)
        if status_code == 429 or code == 429:
            return True
        if status_code is not None or code is not None or isinstance(exc, BudgetExceededError):
            return False
        return bool(re.search(r"\b429\b", str(exc)))

    matcher = is_429 or _default_is_429

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not state.acquire_aimd_slot(scope):
                raise AimdThrottledError(
                    f"AIMD concurrency limit ({state.aimd_limit(scope)}) saturated for '{scope}'"
                )
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:
                if matcher(exc):
                    state.aimd_record(throttled_429=True, scope=scope)
                raise
            else:
                state.aimd_record(throttled_429=False, scope=scope)
                return result
            finally:
                state.release_aimd_slot(scope)

        return wrapper

    return decorator


def sqlite_cron_lease(
    state: GatewayState,
    *,
    lease_name: str,
    ttl_seconds: float = 60.0,
    owner_id: str | None = None,
    release_on_exit: bool = False,
    on_locked: str = "skip",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Prevent overlapping cron executions using an atomic SQLite WAL lease."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            effective_owner = owner_id or f"worker_{uuid.uuid4().hex[:8]}"
            acquired = state.acquire_cron_lease(
                lease_name,
                owner_id=effective_owner,
                ttl_seconds=ttl_seconds,
            )
            if not acquired:
                if on_locked == "raise":
                    raise GatewayError(f"Cron lease '{lease_name}' is currently locked")
                return None
            try:
                return fn(*args, **kwargs)
            finally:
                if release_on_exit:
                    state.release_cron_lease(lease_name, owner_id=effective_owner)

        return wrapper

    return decorator


def hmac_webhook_guard(
    state: GatewayState,
    *,
    active_secret: str,
    previous_secret: str = "",
    tolerance_seconds: int | None = 300,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Verify dual-key constant-time HMAC signature and nonce before invoking handler."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(
            payload_bytes: bytes,
            signature_header: str,
            *args: Any,
            **kwargs: Any,
        ) -> Any:
            state.verify_webhook(
                payload_bytes,
                signature_header,
                active_secret=active_secret,
                previous_secret=previous_secret,
                tolerance_seconds=tolerance_seconds,
            )
            return fn(payload_bytes, signature_header, *args, **kwargs)

        return wrapper

    return decorator


# ---------------------------------------------------------------------------
# Live ThreadingHTTPServer & /admin Dashboard UI
# ---------------------------------------------------------------------------


def render_admin_html(metrics: dict[str, Any]) -> str:
    totals = metrics["totals"]
    aimd = metrics["aimd"]
    queue = metrics["queue"]
    keys = metrics["keys"]
    dead_letters = metrics["dead_letters"]

    key_rows_html = []
    for item in keys:
        key_esc = html.escape(str(item["api_key"]), quote=True)
        label_esc = html.escape(str(item["label"] or "default"), quote=True)
        key_rows_html.append(
            "<tr>"
            f"<td><code>{key_esc}</code><div class=\"muted\">{label_esc}</div></td>"
            f"<td>{item['spent_cents']}c / {item['cap_cents']}c</td>"
            f"<td>{item['spent_tokens']} / {item['cap_tokens']}</td>"
            f"<td>{item['blocked_requests']}</td>"
            f"<td class=\"good\">${item['saved_cents'] / 100:.2f}</td>"
            "</tr>"
        )
    if not key_rows_html:
        key_rows_html.append('<tr><td colspan="5" class="muted">No API keys recorded yet.</td></tr>')

    dlq_rows_html = []
    for job in dead_letters:
        job_id_esc = html.escape(str(job["job_id"]), quote=True)
        topic_esc = html.escape(str(job["topic"]), quote=True)
        err_esc = html.escape(str(job["last_error"] or "unknown"), quote=True)
        dlq_rows_html.append(
            "<tr>"
            f"<td><code>{job_id_esc}</code></td>"
            f"<td>{topic_esc}</td>"
            f"<td>{job['attempts']}/{job['max_attempts']}</td>"
            f"<td>{err_esc}</td>"
            "</tr>"
        )
    if not dlq_rows_html:
        dlq_rows_html.append('<tr><td colspan="4" class="muted">Dead-letter queue is empty.</td></tr>')

    saved_usd = totals["total_saved_cents"] / 100.0
    spent_usd = totals["total_spent_cents"] / 100.0

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Faultless AI Cost-Firewall Gateway — /admin</title>
  <style>
    :root {{
      --bg: #0f1318;
      --surface: #171d24;
      --border: #28313d;
      --text: #e8edf2;
      --muted: #98a6b8;
      --accent: #d4a853;
      --good: #34d399;
      --warn: #f87171;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 24px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .wrap {{ max-width: 1080px; margin: 0 auto; }}
    header {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 12px; padding-bottom: 18px; border-bottom: 1px solid var(--border);
    }}
    h1 {{ margin: 0; font-size: 1.35rem; letter-spacing: 0.02em; }}
    .badge {{
      display: inline-block; padding: 4px 10px; border-radius: 999px;
      font-size: 0.8rem; background: #1e293b; color: var(--accent); border: 1px solid var(--border);
    }}
    .grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 14px; margin: 20px 0;
    }}
    .card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px;
    }}
    .label {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }}
    .val {{ font-size: 1.6rem; font-weight: 700; margin-top: 4px; }}
    .good {{ color: var(--good); }}
    .warn {{ color: var(--warn); }}
    .muted {{ color: var(--muted); font-size: 0.85rem; }}
    section {{ margin-top: 22px; }}
    h2 {{ font-size: 1.05rem; margin: 0 0 10px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
    th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-weight: 600; font-size: 0.8rem; text-transform: uppercase; }}
    code {{ background: #0b0e12; padding: 2px 6px; border-radius: 4px; font-size: 0.85em; }}
    .controls {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
    input, button {{
      padding: 8px 12px; border-radius: 6px; border: 1px solid var(--border);
      background: #0b0e12; color: var(--text); font-size: 0.9rem;
    }}
    button {{
      background: var(--accent); color: #111; font-weight: 600; border: none; cursor: pointer;
    }}
    button.secondary {{ background: #263140; color: var(--text); border: 1px solid var(--border); }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Faultless AI Cost-Firewall Gateway</h1>
        <div class="muted">SQLite WAL Hard Caps • TCP-AIMD 429 Limiter • Dual-Key HMAC • Dead-Letter Replay</div>
      </div>
      <span class="badge" id="status-badge">LIVE • Stdlib Gateway</span>
    </header>

    <div class="grid">
      <div class="card">
        <div class="label">Blocked Loop Savings</div>
        <div class="val good" id="kpi-saved">${saved_usd:.2f}</div>
        <div class="muted"><span id="kpi-blocked">{totals["total_blocked_requests"]}</span> runaway calls stopped</div>
      </div>
      <div class="card">
        <div class="label">Total Authorized Spend</div>
        <div class="val" id="kpi-spent">${spent_usd:.2f}</div>
        <div class="muted"><span id="kpi-keys">{totals["active_keys"]}</span> active API keys</div>
      </div>
      <div class="card">
        <div class="label">AIMD Concurrency Limit</div>
        <div class="val" id="kpi-aimd">{aimd["concurrency_limit"]} / {aimd["max_limit"]}</div>
        <div class="muted">429 events: <span id="kpi-429">{aimd["throttled_429_count"]}</span></div>
      </div>
      <div class="card">
        <div class="label">WAL Job Queue</div>
        <div class="val" id="kpi-queue">{queue["queued"]} queued</div>
        <div class="muted">Dead-letter: <span id="kpi-dlq">{queue["dead_letter"]}</span> • Completed: {queue["completed"]}</div>
      </div>
    </div>

    <section class="card">
      <h2>API Key Budget Controls</h2>
      <form class="controls" id="cap-form">
        <input id="cap-key" placeholder="api_key (e.g. prod_agent)" required>
        <input id="cap-cents" type="number" min="0" value="200" placeholder="cap_cents" required>
        <input id="cap-tokens" type="number" min="0" value="100000" placeholder="cap_tokens" required>
        <button type="submit">Update Key Cap</button>
        <button type="button" class="secondary" id="refresh-btn">Refresh Metrics</button>
      </form>
      <div class="muted" id="cap-feedback" style="margin-top:8px;"></div>
      <table>
        <thead>
          <tr><th>API Key</th><th>Spend / Cap (Cents)</th><th>Tokens</th><th>Blocked</th><th>Saved</th></tr>
        </thead>
        <tbody id="keys-tbody">{"".join(key_rows_html)}</tbody>
      </table>
    </section>

    <section class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:10px;">
        <h2 style="margin:0;">Dead-Letter Queue</h2>
        <button type="button" id="replay-dlq-btn">Replay Dead-Letter Queue</button>
      </div>
      <div class="muted" id="dlq-feedback"></div>
      <table>
        <thead>
          <tr><th>Job ID</th><th>Topic</th><th>Attempts</th><th>Last Error</th></tr>
        </thead>
        <tbody id="dlq-tbody">{"".join(dlq_rows_html)}</tbody>
      </table>
    </section>
  </div>
  <script>
    async function refreshMetrics() {{
      try {{
        const res = await fetch('/api/metrics');
        if (!res.ok) return;
        const data = await res.json();
        document.getElementById('kpi-saved').textContent = '$' + (data.totals.total_saved_cents / 100).toFixed(2);
        document.getElementById('kpi-blocked').textContent = String(data.totals.total_blocked_requests);
        document.getElementById('kpi-spent').textContent = '$' + (data.totals.total_spent_cents / 100).toFixed(2);
        document.getElementById('kpi-keys').textContent = String(data.totals.active_keys);
        document.getElementById('kpi-aimd').textContent = data.aimd.concurrency_limit + ' / ' + data.aimd.max_limit;
        document.getElementById('kpi-429').textContent = String(data.aimd.throttled_429_count);
        document.getElementById('kpi-queue').textContent = data.queue.queued + ' queued';
        document.getElementById('kpi-dlq').textContent = String(data.queue.dead_letter);

        const keysBody = document.getElementById('keys-tbody');
        keysBody.textContent = '';
        if (!data.keys.length) {{
          const tr = document.createElement('tr');
          const td = document.createElement('td');
          td.colSpan = 5;
          td.className = 'muted';
          td.textContent = 'No API keys recorded yet.';
          tr.appendChild(td);
          keysBody.appendChild(tr);
        }} else {{
          for (const k of data.keys) {{
            const tr = document.createElement('tr');
            const c1 = document.createElement('td');
            const code = document.createElement('code');
            code.textContent = k.api_key;
            c1.appendChild(code);
            const c2 = document.createElement('td');
            c2.textContent = k.spent_cents + 'c / ' + k.cap_cents + 'c';
            const c3 = document.createElement('td');
            c3.textContent = k.spent_tokens + ' / ' + k.cap_tokens;
            const c4 = document.createElement('td');
            c4.textContent = String(k.blocked_requests);
            const c5 = document.createElement('td');
            c5.className = 'good';
            c5.textContent = '$' + (k.saved_cents / 100).toFixed(2);
            tr.append(c1, c2, c3, c4, c5);
            keysBody.appendChild(tr);
          }}
        }}

        const dlqBody = document.getElementById('dlq-tbody');
        dlqBody.textContent = '';
        if (!data.dead_letters.length) {{
          const tr = document.createElement('tr');
          const td = document.createElement('td');
          td.colSpan = 4;
          td.className = 'muted';
          td.textContent = 'Dead-letter queue is empty.';
          tr.appendChild(td);
          dlqBody.appendChild(tr);
        }} else {{
          for (const job of data.dead_letters) {{
            const tr = document.createElement('tr');
            const c1 = document.createElement('td');
            const code = document.createElement('code');
            code.textContent = job.job_id;
            c1.appendChild(code);
            const c2 = document.createElement('td');
            c2.textContent = job.topic;
            const c3 = document.createElement('td');
            c3.textContent = job.attempts + '/' + job.max_attempts;
            const c4 = document.createElement('td');
            c4.textContent = job.last_error || 'unknown';
            tr.append(c1, c2, c3, c4);
            dlqBody.appendChild(tr);
          }}
        }}
      }} catch (_err) {{}}
    }}

    document.getElementById('cap-form').addEventListener('submit', async (ev) => {{
      ev.preventDefault();
      const api_key = document.getElementById('cap-key').value.trim();
      const cap_cents = Number(document.getElementById('cap-cents').value);
      const cap_tokens = Number(document.getElementById('cap-tokens').value);
      const res = await fetch('/api/keys/cap', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ api_key, cap_cents, cap_tokens }})
      }});
      const body = await res.json();
      document.getElementById('cap-feedback').textContent = res.ok
        ? 'Updated ' + body.api_key + ' cap to ' + body.cap_cents + 'c / ' + body.cap_tokens + ' tokens.'
        : 'Error: ' + (body.error || res.status);
      refreshMetrics();
    }});

    document.getElementById('replay-dlq-btn').addEventListener('click', async () => {{
      const res = await fetch('/api/replay-dead-letter', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{}})
      }});
      const body = await res.json();
      document.getElementById('dlq-feedback').textContent =
        'Requeued ' + (body.requeued || 0) + ' dead-letter job(s).';
      refreshMetrics();
    }});

    document.getElementById('refresh-btn').addEventListener('click', refreshMetrics);
    setInterval(refreshMetrics, 3000);
  </script>
</body>
</html>
"""


class FaultlessGatewayServer(ThreadingHTTPServer):
    """Threaded stdlib HTTP server exposing the Cost-Firewall Gateway & /admin UI."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        *,
        state: GatewayState,
        active_webhook_secret: str = "whsec_faultless_active",
        previous_webhook_secret: str = "",
        owns_state: bool = True,
    ) -> None:
        self.state = state
        self.active_webhook_secret = active_webhook_secret
        self.previous_webhook_secret = previous_webhook_secret
        self._owns_state = owns_state
        super().__init__(server_address, RequestHandlerClass)

    def server_close(self) -> None:
        try:
            super().server_close()
        finally:
            if self._owns_state:
                self.state.close()


class _GatewayRequestHandler(BaseHTTPRequestHandler):
    server: FaultlessGatewayServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _read_raw_body(self) -> bytes:
        raw_len = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header") from exc
        if length < 0 or length > 2_000_000:
            raise ValueError("Request body size out of bounds")
        return self.rfile.read(length) if length > 0 else b""

    def _read_json_body(self, *, allow_empty: bool = False) -> dict[str, Any]:
        raw = self._read_raw_body()
        if not raw:
            if allow_empty:
                return {}
            raise ValueError("Empty JSON request body")
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status_code: int, html_text: str) -> None:
        body = html_text.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/admin"):
            metrics = self.server.state.get_metrics()
            self._send_html(200, render_admin_html(metrics))
            return
        if path == "/api/metrics":
            self._send_json(200, self.server.state.get_metrics())
            return
        if path == "/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "aimd_limit": self.server.state.aimd_limit("global"),
                    "queue": self.server.state.queue_stats(),
                },
            )
            return
        self._send_json(404, {"error": f"Not found: {path}"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        state = self.server.state

        if path == "/api/keys/cap":
            try:
                data = self._read_json_body()
                if "api_key" not in data or "cap_cents" not in data or "cap_tokens" not in data:
                    raise ValueError("api_key, cap_cents, and cap_tokens are required")
                raw_key = data["api_key"]
                if not isinstance(raw_key, str) or not raw_key.strip():
                    raise ValueError("api_key must be a non-empty string")
                raw_label = data.get("label", "")
                if raw_label is None:
                    raw_label = ""
                if not isinstance(raw_label, str):
                    raise ValueError("label must be a string")
                updated = state.upsert_api_key(
                    raw_key.strip(),
                    cap_cents=data["cap_cents"],
                    cap_tokens=data["cap_tokens"],
                    label=raw_label,
                )
            except (KeyError, ValueError, json.JSONDecodeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, updated)
            return

        if path == "/v1/guard/check":
            try:
                data = self._read_json_body()
                raw_key = data.get("api_key")
                if not isinstance(raw_key, str) or not raw_key.strip():
                    raise ValueError("api_key must be a non-empty string")
                api_key = raw_key.strip()
                raw_res_id = data.get("reservation_id")
                reservation_id: str | None = None
                if raw_res_id is not None:
                    if not isinstance(raw_res_id, str) or not raw_res_id.strip():
                        raise ValueError("reservation_id must be a non-empty string")
                    reservation_id = raw_res_id.strip()
                est_tokens = _require_non_neg_int(data.get("estimated_tokens", 0), "estimated_tokens")
                est_cents = _require_non_neg_int(data.get("estimated_cents", 0), "estimated_cents")
                auto_commit = bool(data.get("auto_commit", True))
                act_tokens = _require_non_neg_int(data.get("actual_tokens", est_tokens), "actual_tokens")
                act_cents = _require_non_neg_int(data.get("actual_cents", est_cents), "actual_cents")
                simulate_429 = bool(data.get("simulate_429", False))
                raw_scope = data.get("scope", "global")
                scope = raw_scope.strip() if isinstance(raw_scope, str) and raw_scope.strip() else "global"
                if "cap_cents" in data and "cap_tokens" in data:
                    raw_label = data.get("label", "")
                    if raw_label is None:
                        raw_label = ""
                    if not isinstance(raw_label, str):
                        raise ValueError("label must be a string")
                    state.upsert_api_key(
                        api_key,
                        cap_cents=data["cap_cents"],
                        cap_tokens=data["cap_tokens"],
                        label=raw_label,
                    )
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return

            if simulate_429:
                new_lim = state.aimd_record(throttled_429=True, scope=scope)
                self._send_json(
                    429,
                    {
                        "allowed": False,
                        "status_code": 429,
                        "reason": "aimd_429_throttled",
                        "aimd_limit": new_lim,
                    },
                )
                return

            if not state.acquire_aimd_slot(scope):
                self._send_json(
                    429,
                    {
                        "allowed": False,
                        "status_code": 429,
                        "reason": "aimd_concurrency_saturated",
                        "aimd_limit": state.aimd_limit(scope),
                    },
                )
                return

            try:
                res = state.reserve_tokens(
                    api_key,
                    estimated_tokens=est_tokens,
                    estimated_cents=est_cents,
                    reservation_id=reservation_id,
                )
                if not res["allowed"]:
                    self._send_json(402, res)
                    return

                if auto_commit:
                    commit = state.commit_usage(
                        str(res["reservation_id"]),
                        actual_tokens=act_tokens,
                        actual_cents=act_cents,
                    )
                    res["committed"] = True
                    res["spent_cents"] = commit["spent_cents"]
                    res["spent_tokens"] = commit["spent_tokens"]
                else:
                    res["committed"] = False

                res["aimd_limit"] = state.aimd_record(throttled_429=False, scope=scope)
                self._send_json(200, res)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except GatewayError as exc:
                self._send_json(409, {"error": str(exc)})
            finally:
                state.release_aimd_slot(scope)
            return

        if path == "/v1/guard/commit":
            try:
                data = self._read_json_body()
                for required_key in ("reservation_id", "actual_tokens", "actual_cents"):
                    if required_key not in data:
                        raise ValueError(f"Missing required field: {required_key}")
                raw_res_id = data["reservation_id"]
                if not isinstance(raw_res_id, str) or not raw_res_id.strip():
                    raise ValueError("reservation_id must be a non-empty string")
                act_tokens = _require_non_neg_int(data["actual_tokens"], "actual_tokens")
                act_cents = _require_non_neg_int(data["actual_cents"], "actual_cents")
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return

            try:
                commit = state.commit_usage(
                    raw_res_id.strip(),
                    actual_tokens=act_tokens,
                    actual_cents=act_cents,
                )
            except KeyError as exc:
                self._send_json(404, {"error": str(exc)})
                return
            except GatewayError as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, commit)
            return

        if path == "/v1/webhooks/ingest":
            try:
                raw_body = self._read_raw_body()
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return

            sig_header = (
                self.headers.get("X-Faultless-Signature")
                or self.headers.get("X-Webhook-Signature")
                or ""
            )
            nonce_hdr = self.headers.get("X-Webhook-Nonce", "")
            ts_hdr = self.headers.get("X-Webhook-Timestamp")
            ts_val: int | None = None
            if ts_hdr:
                try:
                    ts_val = int(ts_hdr)
                except ValueError:
                    self._send_json(401, {"verified": False, "error": "Invalid X-Webhook-Timestamp"})
                    return

            try:
                verified = state.verify_webhook(
                    raw_body,
                    sig_header,
                    active_secret=self.server.active_webhook_secret,
                    previous_secret=self.server.previous_webhook_secret,
                    nonce=nonce_hdr,
                    timestamp=ts_val,
                )
            except WebhookReplayError as exc:
                self._send_json(409, {"verified": False, "error": str(exc)})
                return
            except WebhookVerificationError as exc:
                self._send_json(401, {"verified": False, "error": str(exc)})
                return

            try:
                parsed = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                payload = parsed if isinstance(parsed, dict) else {"value": parsed}
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = {"raw_sha256": hashlib.sha256(raw_body).hexdigest()}

            job = state.enqueue_job(
                "webhooks",
                payload,
                idempotency_key=f"wh:{verified['nonce']}",
            )
            self._send_json(
                200,
                {
                    "verified": True,
                    "enqueued": True,
                    "job_id": job["job_id"],
                    "nonce": verified["nonce"],
                    "matched_key": verified["matched_key"],
                },
            )
            return

        if path == "/api/replay-dead-letter":
            try:
                data = self._read_json_body(allow_empty=True)
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            topic = data.get("topic")
            topic_str = str(topic) if topic else None
            requeued = state.replay_dead_letters(topic=topic_str)
            self._send_json(200, {"requeued": requeued, "queue": state.queue_stats()})
            return

        self._send_json(404, {"error": f"Not found: {path}"})


def create_server(
    host: str = "127.0.0.1",
    port: int = 8090,
    *,
    db_path: str | Path = ":memory:",
    active_webhook_secret: str = "whsec_faultless_active",
    previous_webhook_secret: str = "",
    state: GatewayState | None = None,
) -> FaultlessGatewayServer:
    """Create a configured FaultlessGatewayServer ready for `serve_forever()`."""
    owns_state = state is None
    effective_state = state if state is not None else GatewayState(db_path=db_path)
    return FaultlessGatewayServer(
        (host, port),
        _GatewayRequestHandler,
        state=effective_state,
        active_webhook_secret=active_webhook_secret,
        previous_webhook_secret=previous_webhook_secret,
        owns_state=owns_state,
    )


# ---------------------------------------------------------------------------
# Isolated Self-Test & CLI
# ---------------------------------------------------------------------------


def _http_call(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=5.0) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        try:
            return int(exc.code), exc.read()
        finally:
            exc.close()


def _run_self_test() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "gateway_selftest.db"
        srv = create_server(
            "127.0.0.1",
            0,
            db_path=db_file,
            active_webhook_secret="whsec_new_key",
            previous_webhook_secret="whsec_old_key",
        )
        host, port = srv.server_address[:2]
        base = f"http://{host}:{port}"
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            status_admin, html_bytes = _http_call(f"{base}/admin")
            assert status_admin == 200, f"/admin status {status_admin}"
            assert b"Faultless AI Cost-Firewall Gateway" in html_bytes

            status_health, health_bytes = _http_call(f"{base}/health")
            assert status_health == 200
            assert json.loads(health_bytes.decode("utf-8"))["status"] == "ok"

            cap_body = json.dumps({"api_key": "agent_alpha", "cap_cents": 200, "cap_tokens": 5000}).encode("utf-8")
            st_cap, _ = _http_call(f"{base}/api/keys/cap", method="POST", body=cap_body, headers={"Content-Type": "application/json"})
            assert st_cap == 200

            call_body = json.dumps({"api_key": "agent_alpha", "estimated_tokens": 1000, "estimated_cents": 100}).encode("utf-8")
            st1, _ = _http_call(f"{base}/v1/guard/check", method="POST", body=call_body, headers={"Content-Type": "application/json"})
            st2, _ = _http_call(f"{base}/v1/guard/check", method="POST", body=call_body, headers={"Content-Type": "application/json"})
            st3, _ = _http_call(f"{base}/v1/guard/check", method="POST", body=call_body, headers={"Content-Type": "application/json"})
            assert (st1, st2, st3) == (200, 200, 402), f"Unexpected budget cutoff statuses {(st1, st2, st3)}"

            st429, body429 = _http_call(
                f"{base}/v1/guard/check",
                method="POST",
                body=json.dumps({"api_key": "agent_alpha", "simulate_429": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert st429 == 429
            aimd_after_429 = json.loads(body429.decode("utf-8"))["aimd_limit"]

            wh_body = b'{"event":"sale.completed","amount_cents":1400}'
            bad_st, _ = _http_call(
                f"{base}/v1/webhooks/ingest",
                method="POST",
                body=wh_body,
                headers={"X-Faultless-Signature": "t=1,id=bad,v1=deadbeef"},
            )
            assert bad_st == 401

            good_sig = sign_webhook("whsec_old_key", wh_body, nonce="evt_selftest_1")
            ok_st, ok_wh = _http_call(
                f"{base}/v1/webhooks/ingest",
                method="POST",
                body=wh_body,
                headers={"X-Faultless-Signature": good_sig},
            )
            assert ok_st == 200
            assert json.loads(ok_wh.decode("utf-8"))["matched_key"] == "previous"

            replay_st, _ = _http_call(
                f"{base}/v1/webhooks/ingest",
                method="POST",
                body=wh_body,
                headers={"X-Faultless-Signature": good_sig},
            )
            assert replay_st == 409

            job = srv.state.enqueue_job("billing", {"id": 1}, idempotency_key="dlq_selftest", max_attempts=1)
            claimed = srv.state.claim_job("billing", worker_id="w1")
            assert claimed is not None and claimed["job_id"] == job["job_id"]
            nacked = srv.state.nack_job(job["job_id"], error="upstream_timeout")
            assert nacked["status"] == "dead_letter"

            dlq_st, dlq_bytes = _http_call(f"{base}/api/replay-dead-letter", method="POST", body=b"{}")
            assert dlq_st == 200
            assert json.loads(dlq_bytes.decode("utf-8"))["requeued"] == 1

            @token_budget_guard(srv.state, api_key="dec_agent", estimated_tokens=100, estimated_cents=150)
            def guarded_call() -> str:
                return "ok"

            assert guarded_call() == "ok"
            try:
                guarded_call()
            except BudgetExceededError:
                pass
            else:
                raise AssertionError("Expected BudgetExceededError on second guarded_call")

            @aimd_breaker(srv.state, scope="dec_scope")
            def aimd_call() -> str:
                return "ok"

            assert aimd_call() == "ok"

            runs = {"count": 0}

            @sqlite_cron_lease(srv.state, lease_name="selftest_cron", ttl_seconds=60.0)
            def cron_job() -> int:
                runs["count"] += 1
                return runs["count"]

            assert cron_job() == 1
            assert cron_job() is None

            @hmac_webhook_guard(srv.state, active_secret="whsec_new_key")
            def wh_handler(raw: bytes, _sig: str) -> int:
                return len(raw)

            dec_sig = sign_webhook("whsec_new_key", b"hello", nonce="evt_dec_1")
            assert wh_handler(b"hello", dec_sig) == 5

            _, metrics_bytes = _http_call(f"{base}/api/metrics")
            metrics = json.loads(metrics_bytes.decode("utf-8"))
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=5.0)

    return {
        "ok": True,
        "passed": True,
        "admin_status": status_admin,
        "aimd_after_429": aimd_after_429,
        "blocked_requests": metrics["totals"]["total_blocked_requests"],
        "saved_cents": metrics["totals"]["total_saved_cents"],
        "requeued_dlq": 1,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Faultless AI Cost-Firewall Gateway")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8090, help="Listen port (default: 8090; 0 = ephemeral)")
    parser.add_argument("--db", default=":memory:", help="SQLite WAL path or :memory:")
    parser.add_argument("--webhook-secret", default="whsec_faultless_active", help="Active HMAC webhook secret")
    parser.add_argument("--previous-webhook-secret", default="", help="Optional previous HMAC secret for rotation")
    parser.add_argument("--self-test", action="store_true", help="Run isolated self-test suite and exit")
    args = parser.parse_args(argv)

    if args.self_test:
        report = _run_self_test()
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0

    srv = create_server(
        args.host,
        args.port,
        db_path=args.db,
        active_webhook_secret=args.webhook_secret,
        previous_webhook_secret=args.previous_webhook_secret,
    )
    bound_host, bound_port = srv.server_address[:2]
    print(
        json.dumps(
            {
                "status": "listening",
                "admin_url": f"http://{bound_host}:{bound_port}/admin",
                "metrics_url": f"http://{bound_host}:{bound_port}/api/metrics",
                "db": args.db,
            }
        ),
        flush=True,
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
