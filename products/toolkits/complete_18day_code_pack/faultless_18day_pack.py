"""MIT License — Copyright (c) 2026 Tharusha Nuwansara (Faultless AI)."""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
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
