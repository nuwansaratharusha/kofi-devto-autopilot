"""MIT License — Copyright (c) 2026 Tharusha Nuwansara (Faultless AI)."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable


@dataclass(frozen=True)
class ShadowEvalVerdict:
    passed: bool
    exact_schema_match: bool
    latency_delta_ms: float
    mismatched_keys: tuple[str, ...]


class QuotaAbuseGuard:
    """Atomic SQLite WAL multi-account subnet + fingerprint quota guard (Day 17)."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.conn = sqlite3.connect(str(db_path), isolation_level=None)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS quota_buckets (
                scope_key TEXT PRIMARY KEY,
                used_units INTEGER NOT NULL,
                window_epoch INTEGER NOT NULL
            )
            """
        )

    def allow(self, *, account_id: str, subnet_prefix: str, units: int = 1, max_per_subnet: int = 20, max_per_account: int = 5, window_sec: int = 60, now: float | None = None) -> bool:
        if units <= 0:
            raise ValueError("units must be positive")
        bucket = int((time.time() if now is None else now) // window_sec)
        acct_key = f"acct:{account_id}:{bucket}"
        sub_key = f"sub:{subnet_prefix}:{bucket}"
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            a_row = self.conn.execute("SELECT used_units FROM quota_buckets WHERE scope_key = ?", (acct_key,)).fetchone()
            s_row = self.conn.execute("SELECT used_units FROM quota_buckets WHERE scope_key = ?", (sub_key,)).fetchone()
            a_used = int(a_row[0]) if a_row else 0
            s_used = int(s_row[0]) if s_row else 0
            if a_used + units > max_per_account or s_used + units > max_per_subnet:
                self.conn.execute("ROLLBACK")
                return False
            for k, cur in ((acct_key, a_used), (sub_key, s_used)):
                self.conn.execute(
                    "INSERT INTO quota_buckets(scope_key, used_units, window_epoch) VALUES (?, ?, ?) "
                    "ON CONFLICT(scope_key) DO UPDATE SET used_units = excluded.used_units",
                    (k, cur + units, bucket),
                )
            self.conn.execute("COMMIT")
            return True
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise


class TwoPhaseEscrowLedger:
    """Immutable integer-cent SQLite double-entry authorization, partial capture & void ledger (Day 15)."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.conn = sqlite3.connect(str(db_path), isolation_level=None)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS escrow_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hold_id TEXT NOT NULL,
                idempotency_key TEXT NOT NULL UNIQUE,
                entry_kind TEXT NOT NULL CHECK(entry_kind IN ('HOLD', 'CAPTURE', 'RELEASE')),
                cents INTEGER NOT NULL CHECK(cents > 0)
            )
            """
        )

    def authorize_hold(self, hold_id: str, cents: int, *, idempotency_key: str) -> int:
        return self._record(hold_id, cents, "HOLD", idempotency_key)

    def capture(self, hold_id: str, cents: int, *, idempotency_key: str) -> int:
        return self._record(hold_id, cents, "CAPTURE", idempotency_key)

    def release(self, hold_id: str, cents: int, *, idempotency_key: str) -> int:
        return self._record(hold_id, cents, "RELEASE", idempotency_key)

    def remaining_held_cents(self, hold_id: str) -> int:
        rows = self.conn.execute(
            "SELECT entry_kind, COALESCE(SUM(cents), 0) FROM escrow_entries WHERE hold_id = ? GROUP BY entry_kind",
            (hold_id,),
        ).fetchall()
        totals = {r[0]: int(r[1]) for r in rows}
        return totals.get("HOLD", 0) - totals.get("CAPTURE", 0) - totals.get("RELEASE", 0)

    def _record(self, hold_id: str, cents: int, kind: str, ikey: str) -> int:
        if cents <= 0 or isinstance(cents, bool):
            raise ValueError("cents must be a positive integer")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            existing = self.conn.execute(
                "SELECT cents FROM escrow_entries WHERE idempotency_key = ?", (ikey,)
            ).fetchone()
            if existing:
                self.conn.execute("COMMIT")
                return self.remaining_held_cents(hold_id)
            if kind in {"CAPTURE", "RELEASE"}:
                rem = self.remaining_held_cents(hold_id)
                if cents > rem:
                    self.conn.execute("ROLLBACK")
                    raise ValueError(f"Cannot {kind} {cents} cents; only {rem} held")
            self.conn.execute(
                "INSERT INTO escrow_entries(hold_id, idempotency_key, entry_kind, cents) VALUES (?, ?, ?, ?)",
                (hold_id, ikey, kind, cents),
            )
            self.conn.execute("COMMIT")
            return self.remaining_held_cents(hold_id)
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise


def score_shadow_candidate(
    baseline_json: dict[str, Any],
    candidate_raw: str,
    *,
    required_keys: tuple[str, ...],
    baseline_ms: float,
    candidate_ms: float,
) -> ShadowEvalVerdict:
    """Deterministic shadow-eval scorer comparing candidate LLM output against baseline schema (Day 18)."""
    cleaned = candidate_raw.strip()
    if cleaned.startswith("```"):
        lines = [ln for ln in cleaned.splitlines() if not ln.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()
    try:
        parsed = json.loads(cleaned)
    except ValueError:
        return ShadowEvalVerdict(False, False, round(candidate_ms - baseline_ms, 2), required_keys)
    if not isinstance(parsed, dict):
        return ShadowEvalVerdict(False, False, round(candidate_ms - baseline_ms, 2), required_keys)

    mismatched: list[str] = []
    for k in required_keys:
        if k not in parsed or type(parsed[k]) is not type(baseline_json.get(k)):
            mismatched.append(k)
    exact = len(mismatched) == 0
    return ShadowEvalVerdict(
        passed=exact,
        exact_schema_match=exact,
        latency_delta_ms=round(candidate_ms - baseline_ms, 2),
        mismatched_keys=tuple(mismatched),
    )


def verify_dual_key_hmac(payload: bytes, signature_hex: str, *, active_secret: str, previous_secret: str = "") -> bool:
    """Zero-downtime dual-key constant-time SHA-256 HMAC verification (Day 12)."""
    clean_sig = signature_hex.removeprefix("sha256=").strip().lower()
    for sec in (active_secret, previous_secret):
        if not sec:
            continue
        expected = hmac.new(sec.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        if hmac.compare_digest(clean_sig, expected):
            return True
    return False


class AIMDConcurrencyLimiter:
    """TCP-style Additive-Increase Multiplicative-Decrease concurrency controller for HTTP 429 avoidance (Day 20)."""

    def __init__(self, initial: int = 4, *, min_limit: int = 1, max_limit: int = 32, backoff_ratio: float = 0.6) -> None:
        self.limit = float(initial)
        self.min_limit = max(1, int(min_limit))
        self.max_limit = max(self.min_limit, int(max_limit))
        self.backoff_ratio = float(backoff_ratio)

    @property
    def current_slots(self) -> int:
        return max(self.min_limit, min(self.max_limit, int(math.floor(self.limit))))

    def record_round(self, *, throttled_429: bool) -> int:
        if throttled_429:
            self.limit = max(float(self.min_limit), self.limit * self.backoff_ratio)
        else:
            self.limit = min(float(self.max_limit), self.limit + 1.0)
        return self.current_slots


def validate_mcp_tool_args(raw_args: dict[str, Any], *, workspace_root: Path, max_calls_remaining: int) -> Path:
    """Strict MCP tool argument validator blocking path traversal, bool-as-int coercion & runaway loops (Day 21)."""
    if max_calls_remaining <= 0:
        raise PermissionError("call_ceiling_enforced")
    max_lines = raw_args.get("max_lines", 100)
    if isinstance(max_lines, bool) or not isinstance(max_lines, int) or max_lines <= 0 or max_lines > 2000:
        raise ValueError("invalid_max_lines")
    rel_raw = str(raw_args.get("path") or "").strip()
    if not rel_raw or ".." in PurePosixPath(rel_raw).parts or rel_raw.startswith(("/", "\\")):
        raise PermissionError("dotdot_traversal")
    root_resolved = workspace_root.resolve()
    target = (root_resolved / rel_raw).resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise PermissionError("sandbox_escape")
    return target


class MultiAgentSQLiteStateStore:
    """Atomic SQLite WAL shared state store with optimistic version CAS for parallel AI agents (Day 19)."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_state (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                version INTEGER NOT NULL
            )
            """
        )

    def cas_write(self, key: str, value: dict[str, Any], *, expected_version: int) -> int:
        payload = json.dumps(value, sort_keys=True)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute("SELECT version FROM agent_state WHERE key = ?", (key,)).fetchone()
            cur_ver = int(row[0]) if row else 0
            if cur_ver != expected_version:
                self.conn.execute("ROLLBACK")
                raise RuntimeError(f"version_conflict: expected {expected_version}, got {cur_ver}")
            next_ver = cur_ver + 1
            self.conn.execute(
                "INSERT INTO agent_state(key, value_json, version) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, version = excluded.version",
                (key, payload, next_ver),
            )
            self.conn.execute("COMMIT")
            return next_ver
        except Exception:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise
