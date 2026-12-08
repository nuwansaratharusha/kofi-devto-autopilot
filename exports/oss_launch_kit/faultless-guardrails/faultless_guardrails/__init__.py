"""Zero-dependency Python 3.11+ stdlib guardrails for production AI agents.

Provides four thread-safe, pure-stdlib primitives:
1. ``TokenBudgetGuard`` — SQLite WAL ``BEGIN IMMEDIATE`` atomic cent/token hard cap
2. ``AimdRateController`` — Thread-safe TCP-AIMD ``HTTP 429`` concurrency controller
3. ``SqliteWalLease`` — SQLite WAL cron lease / idempotency lock with TTL takeover
4. ``verify_hmac_and_nonce`` (+ ``SqliteNonceStore``, ``sign_webhook``) — dual-key
   constant-time SHA-256 HMAC verification and atomic nonce replay protection.

MIT License — Copyright (c) 2026 Tharusha Nuwansara (Faultless AI).
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import hmac
import math
import random
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "GuardrailError",
    "BudgetExceededError",
    "AimdThrottledError",
    "LeaseLockedError",
    "WebhookVerificationError",
    "WebhookReplayError",
    "TokenBudgetGuard",
    "AimdRateController",
    "SqliteWalLease",
    "SqliteNonceStore",
    "sign_webhook",
    "verify_hmac_and_nonce",
]


class GuardrailError(RuntimeError):
    """Base error for Faultless Guardrails operations."""

    status_code = 500


class BudgetExceededError(GuardrailError):
    """Raised when a key exceeds its atomic cent or token hard ceiling."""

    status_code = 402

    def __init__(
        self,
        message: str,
        *,
        api_key: str = "",
        remaining_cents: int = 0,
        remaining_tokens: int = 0,
    ) -> None:
        super().__init__(message)
        self.api_key = api_key
        self.remaining_cents = remaining_cents
        self.remaining_tokens = remaining_tokens


class AimdThrottledError(GuardrailError):
    """Raised when the AIMD concurrency window is saturated (HTTP 429 backoff)."""

    status_code = 429

    def __init__(
        self,
        message: str,
        *,
        scope: str = "global",
        limit: int = 1,
    ) -> None:
        super().__init__(message)
        self.scope = scope
        self.limit = limit


class LeaseLockedError(GuardrailError):
    """Raised when an active SQLite WAL cron lease is held by another owner."""

    status_code = 423

    def __init__(
        self,
        message: str,
        *,
        lease_name: str = "",
        owner_id: str = "",
    ) -> None:
        super().__init__(message)
        self.lease_name = lease_name
        self.owner_id = owner_id


class WebhookVerificationError(ValueError):
    """Raised when a webhook signature or timestamp tolerance check fails."""

    status_code = 401


class WebhookReplayError(WebhookVerificationError):
    """Raised when a verified webhook nonce has already been processed."""

    status_code = 409


def _require_non_neg_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer (bool is rejected)")
    return value


def _require_pos_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer (bool is rejected)")
    return value


def _require_pos_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a positive finite number")
    out = float(value)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be a positive finite number")
    return out


class _SqliteWalBase:
    """Shared SQLite WAL connection + retry helper supporting ``:memory:`` & disk files."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self._is_memory = self.db_path == ":memory:"
        self._clock = clock or time.time
        self._lock = threading.RLock()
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

    def __enter__(self) -> Any:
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
        msg = str(exc).lower()
        return "locked" in msg or "busy" in msg

    @classmethod
    def _run_with_lock_retry(
        cls,
        fn: Callable[[], Any],
        *,
        max_attempts: int = 24,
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
                raise GuardrailError("In-memory guardrail store has already been closed")
            yield self._memory_conn
            return

        conn = self._open_connection()
        try:
            yield conn
        finally:
            conn.close()

    @classmethod
    def _begin_immediate(cls, conn: sqlite3.Connection) -> None:
        cls._run_with_lock_retry(lambda: conn.execute("BEGIN IMMEDIATE"), max_attempts=24)

    def _execute_schema_init(self, statements: tuple[str, ...]) -> None:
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
            self._run_with_lock_retry(_attempt, max_attempts=24)


class _ReservationHandle:
    """Mutable handle yielded by ``TokenBudgetGuard.track``."""

    def __init__(
        self,
        reservation_id: str,
        estimated_tokens: int,
        estimated_cents: int,
    ) -> None:
        self.reservation_id = reservation_id
        self.actual_tokens = estimated_tokens
        self.actual_cents = estimated_cents

    def set_actual(
        self,
        *,
        tokens: int | None = None,
        cents: int | None = None,
    ) -> None:
        if tokens is not None:
            self.actual_tokens = _require_non_neg_int(tokens, "tokens")
        if cents is not None:
            self.actual_cents = _require_non_neg_int(cents, "cents")


class TokenBudgetGuard(_SqliteWalBase):
    """Atomic SQLite WAL ``BEGIN IMMEDIATE`` cent and token hard-cap ledger."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        default_cap_cents: int = 200,
        default_cap_tokens: int = 100_000,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.default_cap_cents = _require_non_neg_int(default_cap_cents, "default_cap_cents")
        self.default_cap_tokens = _require_non_neg_int(default_cap_tokens, "default_cap_tokens")
        super().__init__(db_path, clock=clock)
        self._init_schema()

    def _init_schema(self) -> None:
        self._execute_schema_init(
            (
                """
                CREATE TABLE IF NOT EXISTS budget_accounts (
                    api_key TEXT PRIMARY KEY,
                    label TEXT NOT NULL DEFAULT '',
                    cap_cents INTEGER NOT NULL,
                    cap_tokens INTEGER NOT NULL,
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
                CREATE TABLE IF NOT EXISTS budget_reservations (
                    reservation_id TEXT PRIMARY KEY,
                    api_key TEXT NOT NULL,
                    estimated_tokens INTEGER NOT NULL,
                    estimated_cents INTEGER NOT NULL,
                    actual_tokens INTEGER NOT NULL DEFAULT 0,
                    actual_cents INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """,
            )
        )

    @staticmethod
    def _validate_key(key: str) -> str:
        if not isinstance(key, str) or not key.strip():
            raise ValueError("key must be a non-empty string")
        return key.strip()

    def _ensure_account(self, conn: sqlite3.Connection, key: str, now: float) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO budget_accounts(
                api_key, label, cap_cents, cap_tokens, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (key, key, self.default_cap_cents, self.default_cap_tokens, now),
        )

    @staticmethod
    def _format_row(row: tuple[Any, ...]) -> dict[str, Any]:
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
        rem_cents = max(0, int(cap_cents) - int(spent_cents) - int(reserved_cents))
        rem_tokens = max(0, int(cap_tokens) - int(spent_tokens) - int(reserved_tokens))
        return {
            "api_key": str(api_key),
            "label": str(label),
            "cap_cents": int(cap_cents),
            "cap_tokens": int(cap_tokens),
            "spent_cents": int(spent_cents),
            "reserved_cents": int(reserved_cents),
            "remaining_cents": rem_cents,
            "spent_tokens": int(spent_tokens),
            "reserved_tokens": int(reserved_tokens),
            "remaining_tokens": rem_tokens,
            "blocked_requests": int(blocked_requests),
            "saved_cents": int(saved_cents),
            "updated_at": float(updated_at),
        }

    def _fetch_status_in_conn(self, conn: sqlite3.Connection, key: str) -> dict[str, Any]:
        row = conn.execute(
            """
            SELECT api_key, label, cap_cents, cap_tokens, spent_cents, reserved_cents,
                   spent_tokens, reserved_tokens, blocked_requests, saved_cents, updated_at
            FROM budget_accounts WHERE api_key = ?
            """,
            (key,),
        ).fetchone()
        assert row is not None
        return self._format_row(row)

    def set_cap(
        self,
        key: str,
        *,
        cap_cents: int,
        cap_tokens: int,
        label: str = "",
    ) -> dict[str, Any]:
        clean_key = self._validate_key(key)
        c_cents = _require_non_neg_int(cap_cents, "cap_cents")
        c_tokens = _require_non_neg_int(cap_tokens, "cap_tokens")
        eff_label = label if label else clean_key
        now = self._clock()
        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                conn.execute(
                    """
                    INSERT INTO budget_accounts(api_key, label, cap_cents, cap_tokens, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(api_key) DO UPDATE SET
                        label = excluded.label,
                        cap_cents = excluded.cap_cents,
                        cap_tokens = excluded.cap_tokens,
                        updated_at = excluded.updated_at
                    """,
                    (clean_key, eff_label, c_cents, c_tokens, now),
                )
                out = self._fetch_status_in_conn(conn, clean_key)
                conn.execute("COMMIT")
                return out
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def reserve(
        self,
        key: str,
        *,
        estimated_tokens: int = 0,
        estimated_cents: int = 0,
        reservation_id: str | None = None,
    ) -> str:
        clean_key = self._validate_key(key)
        est_t = _require_non_neg_int(estimated_tokens, "estimated_tokens")
        est_c = _require_non_neg_int(estimated_cents, "estimated_cents")
        res_id = reservation_id or f"res_{uuid.uuid4().hex[:16]}"
        if not isinstance(res_id, str) or not res_id.strip():
            raise ValueError("reservation_id must be a non-empty string")
        now = self._clock()

        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                self._ensure_account(conn, clean_key, now)
                row = conn.execute(
                    """
                    SELECT cap_cents, cap_tokens, spent_cents, reserved_cents,
                           spent_tokens, reserved_tokens
                    FROM budget_accounts WHERE api_key = ?
                    """,
                    (clean_key,),
                ).fetchone()
                assert row is not None
                cap_c, cap_t, spent_c, res_c, spent_t, res_t = (int(v) for v in row)
                rem_c = max(0, cap_c - spent_c - res_c)
                rem_t = max(0, cap_t - spent_t - res_t)

                if (spent_c + res_c + est_c) > cap_c or (spent_t + res_t + est_t) > cap_t:
                    conn.execute(
                        """
                        UPDATE budget_accounts
                        SET blocked_requests = blocked_requests + 1,
                            saved_cents = saved_cents + ?,
                            updated_at = ?
                        WHERE api_key = ?
                        """,
                        (est_c, now, clean_key),
                    )
                    conn.execute("COMMIT")
                    raise BudgetExceededError(
                        f"Budget cap exceeded for '{clean_key}': "
                        f"requested {est_c}c/{est_t}t with {rem_c}c/{rem_t}t remaining",
                        api_key=clean_key,
                        remaining_cents=rem_c,
                        remaining_tokens=rem_t,
                    )

                dup = conn.execute(
                    "SELECT 1 FROM budget_reservations WHERE reservation_id = ?",
                    (res_id,),
                ).fetchone()
                if dup is not None:
                    raise GuardrailError(f"Duplicate reservation_id: {res_id}")

                conn.execute(
                    """
                    INSERT INTO budget_reservations(
                        reservation_id, api_key, estimated_tokens, estimated_cents,
                        status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 'reserved', ?, ?)
                    """,
                    (res_id, clean_key, est_t, est_c, now, now),
                )
                conn.execute(
                    """
                    UPDATE budget_accounts
                    SET reserved_cents = reserved_cents + ?,
                        reserved_tokens = reserved_tokens + ?,
                        updated_at = ?
                    WHERE api_key = ?
                    """,
                    (est_c, est_t, now, clean_key),
                )
                conn.execute("COMMIT")
                return res_id
            except BudgetExceededError:
                raise
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def commit(
        self,
        reservation_id: str,
        *,
        actual_tokens: int,
        actual_cents: int,
    ) -> dict[str, Any]:
        act_t = _require_non_neg_int(actual_tokens, "actual_tokens")
        act_c = _require_non_neg_int(actual_cents, "actual_cents")
        now = self._clock()
        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                row = conn.execute(
                    """
                    SELECT api_key, estimated_tokens, estimated_cents, status
                    FROM budget_reservations WHERE reservation_id = ?
                    """,
                    (reservation_id,),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise KeyError(f"Unknown reservation_id: {reservation_id}")
                api_key, est_t, est_c, status = str(row[0]), int(row[1]), int(row[2]), str(row[3])
                if status == "committed":
                    out = self._fetch_status_in_conn(conn, api_key)
                    conn.execute("COMMIT")
                    return out
                if status != "reserved":
                    conn.execute("ROLLBACK")
                    raise GuardrailError(
                        f"Cannot commit reservation '{reservation_id}' in state '{status}'"
                    )

                conn.execute(
                    """
                    UPDATE budget_accounts
                    SET reserved_cents = MAX(0, reserved_cents - ?),
                        reserved_tokens = MAX(0, reserved_tokens - ?),
                        spent_cents = spent_cents + ?,
                        spent_tokens = spent_tokens + ?,
                        updated_at = ?
                    WHERE api_key = ?
                    """,
                    (est_c, est_t, act_c, act_t, now, api_key),
                )
                conn.execute(
                    """
                    UPDATE budget_reservations
                    SET status = 'committed',
                        actual_tokens = ?,
                        actual_cents = ?,
                        updated_at = ?
                    WHERE reservation_id = ?
                    """,
                    (act_t, act_c, now, reservation_id),
                )
                out = self._fetch_status_in_conn(conn, api_key)
                conn.execute("COMMIT")
                return out
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def release(self, reservation_id: str) -> bool:
        now = self._clock()
        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                row = conn.execute(
                    """
                    SELECT api_key, estimated_tokens, estimated_cents, status
                    FROM budget_reservations WHERE reservation_id = ?
                    """,
                    (reservation_id,),
                ).fetchone()
                if row is None or str(row[3]) != "reserved":
                    conn.execute("ROLLBACK")
                    return False
                api_key, est_t, est_c = str(row[0]), int(row[1]), int(row[2])
                conn.execute(
                    """
                    UPDATE budget_accounts
                    SET reserved_cents = MAX(0, reserved_cents - ?),
                        reserved_tokens = MAX(0, reserved_tokens - ?),
                        updated_at = ?
                    WHERE api_key = ?
                    """,
                    (est_c, est_t, now, api_key),
                )
                conn.execute(
                    """
                    UPDATE budget_reservations
                    SET status = 'released', updated_at = ?
                    WHERE reservation_id = ?
                    """,
                    (now, reservation_id),
                )
                conn.execute("COMMIT")
                return True
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def status(self, key: str) -> dict[str, Any]:
        clean_key = self._validate_key(key)
        now = self._clock()
        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                self._ensure_account(conn, clean_key, now)
                out = self._fetch_status_in_conn(conn, clean_key)
                conn.execute("COMMIT")
                return out
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    @contextlib.contextmanager
    def track(
        self,
        key: str,
        *,
        estimated_tokens: int = 0,
        estimated_cents: int = 0,
    ) -> Iterator[_ReservationHandle]:
        est_t = _require_non_neg_int(estimated_tokens, "estimated_tokens")
        est_c = _require_non_neg_int(estimated_cents, "estimated_cents")
        res_id = self.reserve(
            key,
            estimated_tokens=est_t,
            estimated_cents=est_c,
        )
        handle = _ReservationHandle(res_id, est_t, est_c)
        committed = False
        try:
            yield handle
            self.commit(
                res_id,
                actual_tokens=handle.actual_tokens,
                actual_cents=handle.actual_cents,
            )
            committed = True
        finally:
            if not committed:
                self.release(res_id)

    def protect(
        self,
        *,
        key: str,
        estimated_tokens: int = 0,
        estimated_cents: int = 0,
        usage_extractor: Callable[[Any], tuple[int, int]] | None = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                with self.track(
                    key,
                    estimated_tokens=estimated_tokens,
                    estimated_cents=estimated_cents,
                ) as handle:
                    result = fn(*args, **kwargs)
                    if usage_extractor is not None:
                        act_t, act_c = usage_extractor(result)
                        handle.set_actual(tokens=act_t, cents=act_c)
                    return result

            return wrapper

        return decorator


class AimdRateController:
    """Thread-safe TCP-AIMD ``HTTP 429`` concurrency & rate controller (+1 / x0.6)."""

    def __init__(
        self,
        initial_limit: int = 4,
        *,
        min_limit: int = 1,
        max_limit: int = 64,
        additive_step: float = 1.0,
        backoff_factor: float = 0.6,
        scope: str = "global",
    ) -> None:
        self.min_limit = _require_pos_int(min_limit, "min_limit")
        self.max_limit = _require_pos_int(max_limit, "max_limit")
        if self.max_limit < self.min_limit:
            raise ValueError("max_limit must be >= min_limit")
        init_val = _require_pos_int(initial_limit, "initial_limit")
        self.additive_step = _require_pos_finite_float(additive_step, "additive_step")
        self.backoff_factor = _require_pos_finite_float(backoff_factor, "backoff_factor")
        if self.backoff_factor >= 1.0:
            raise ValueError("backoff_factor must be strictly less than 1.0")
        self.scope = scope or "global"

        self._cond = threading.Condition(threading.RLock())
        self._limit = float(max(self.min_limit, min(self.max_limit, init_val)))
        self._in_flight = 0
        self._healthy_count = 0
        self._throttled_count = 0
        self._rejected_count = 0

    @property
    def limit(self) -> int:
        with self._cond:
            return max(self.min_limit, min(self.max_limit, int(math.floor(self._limit))))

    @property
    def in_flight(self) -> int:
        with self._cond:
            return self._in_flight

    def record_success(self) -> int:
        with self._cond:
            self._limit = min(float(self.max_limit), self._limit + self.additive_step)
            self._healthy_count += 1
            self._cond.notify_all()
            return self.limit

    def record_throttle(self) -> int:
        with self._cond:
            self._limit = max(float(self.min_limit), self._limit * self.backoff_factor)
            self._throttled_count += 1
            self._cond.notify_all()
            return self.limit

    def record_outcome(self, *, throttled_429: bool) -> int:
        if throttled_429:
            return self.record_throttle()
        return self.record_success()

    def acquire(self, *, blocking: bool = False, timeout: float | None = None) -> bool:
        if timeout is not None and (isinstance(timeout, bool) or not math.isfinite(float(timeout)) or timeout < 0):
            raise ValueError("timeout must be None or a non-negative finite number")
        deadline = (time.monotonic() + float(timeout)) if (blocking and timeout is not None) else None
        with self._cond:
            while self._in_flight >= max(self.min_limit, min(self.max_limit, int(math.floor(self._limit)))):
                if not blocking:
                    self._rejected_count += 1
                    return False
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.0:
                        self._rejected_count += 1
                        return False
                    self._cond.wait(timeout=remaining)
                else:
                    self._cond.wait()
            self._in_flight += 1
            return True

    def release(self, *, throttled_429: bool | None = None) -> None:
        with self._cond:
            if self._in_flight > 0:
                self._in_flight -= 1
            if throttled_429 is True:
                self._limit = max(float(self.min_limit), self._limit * self.backoff_factor)
                self._throttled_count += 1
            elif throttled_429 is False:
                self._limit = min(float(self.max_limit), self._limit + self.additive_step)
                self._healthy_count += 1
            self._cond.notify_all()

    @staticmethod
    def _default_is_429(exc: BaseException) -> bool:
        if isinstance(exc, (BudgetExceededError, AimdThrottledError)):
            return False
        status_code = getattr(exc, "status_code", None)
        code = getattr(exc, "code", None)
        if status_code == 429 or code == 429:
            return True
        if status_code is not None or code is not None:
            return False
        return bool(re.search(r"\b429\b", str(exc)))

    @contextlib.contextmanager
    def slot(
        self,
        *,
        blocking: bool = False,
        timeout: float | None = None,
        is_429: Callable[[BaseException], bool] | None = None,
    ) -> Iterator[None]:
        if not self.acquire(blocking=blocking, timeout=timeout):
            raise AimdThrottledError(
                f"AIMD concurrency limit ({self.limit}) saturated for '{self.scope}'",
                scope=self.scope,
                limit=self.limit,
            )
        matcher = is_429 or self._default_is_429
        outcome_throttled: bool | None = None
        try:
            yield
        except BaseException as exc:
            if matcher(exc):
                outcome_throttled = True
            raise
        else:
            outcome_throttled = False
        finally:
            self.release(throttled_429=outcome_throttled)

    def limit_calls(
        self,
        *,
        blocking: bool = False,
        timeout: float | None = None,
        is_429: Callable[[BaseException], bool] | None = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                with self.slot(blocking=blocking, timeout=timeout, is_429=is_429):
                    return fn(*args, **kwargs)

            return wrapper

        return decorator

    def stats(self) -> dict[str, Any]:
        with self._cond:
            return {
                "scope": self.scope,
                "limit": max(self.min_limit, min(self.max_limit, int(math.floor(self._limit)))),
                "raw_limit": round(self._limit, 4),
                "in_flight": self._in_flight,
                "min_limit": self.min_limit,
                "max_limit": self.max_limit,
                "healthy_count": self._healthy_count,
                "throttled_count": self._throttled_count,
                "rejected_count": self._rejected_count,
            }


class SqliteWalLease(_SqliteWalBase):
    """Atomic SQLite WAL cron lease / idempotency lock with TTL takeover."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        super().__init__(db_path, clock=clock)
        self._init_schema()

    def _init_schema(self) -> None:
        self._execute_schema_init(
            (
                """
                CREATE TABLE IF NOT EXISTS cron_leases (
                    lease_name TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    acquired_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """,
            )
        )

    @staticmethod
    def _validate_nonempty(val: str, name: str) -> str:
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{name} must be a non-empty string")
        return val.strip()

    def acquire(
        self,
        lease_name: str,
        *,
        owner_id: str,
        ttl_seconds: float = 60.0,
    ) -> bool:
        lname = self._validate_nonempty(lease_name, "lease_name")
        oid = self._validate_nonempty(owner_id, "owner_id")
        ttl = _require_pos_finite_float(ttl_seconds, "ttl_seconds")
        now = self._clock()
        expires_at = now + ttl

        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                existing = conn.execute(
                    "SELECT owner_id, acquired_at, expires_at FROM cron_leases WHERE lease_name = ?",
                    (lname,),
                ).fetchone()
                acquired_at = now
                if existing is not None:
                    cur_owner, cur_acq, cur_exp = str(existing[0]), float(existing[1]), float(existing[2])
                    if cur_exp > now and cur_owner != oid:
                        conn.execute("ROLLBACK")
                        return False
                    if cur_exp > now and cur_owner == oid:
                        acquired_at = cur_acq
                conn.execute(
                    """
                    INSERT INTO cron_leases(lease_name, owner_id, acquired_at, expires_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(lease_name) DO UPDATE SET
                        owner_id = excluded.owner_id,
                        acquired_at = excluded.acquired_at,
                        expires_at = excluded.expires_at,
                        updated_at = excluded.updated_at
                    """,
                    (lname, oid, acquired_at, expires_at, now),
                )
                conn.execute("COMMIT")
                return True
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def renew(
        self,
        lease_name: str,
        *,
        owner_id: str,
        ttl_seconds: float = 60.0,
    ) -> bool:
        lname = self._validate_nonempty(lease_name, "lease_name")
        oid = self._validate_nonempty(owner_id, "owner_id")
        ttl = _require_pos_finite_float(ttl_seconds, "ttl_seconds")
        now = self._clock()
        expires_at = now + ttl

        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                existing = conn.execute(
                    "SELECT owner_id, expires_at FROM cron_leases WHERE lease_name = ?",
                    (lname,),
                ).fetchone()
                if existing is None:
                    conn.execute("ROLLBACK")
                    return False
                cur_owner, cur_exp = str(existing[0]), float(existing[1])
                if cur_owner != oid or cur_exp <= now:
                    conn.execute("ROLLBACK")
                    return False
                conn.execute(
                    "UPDATE cron_leases SET expires_at = ?, updated_at = ? WHERE lease_name = ? AND owner_id = ?",
                    (expires_at, now, lname, oid),
                )
                conn.execute("COMMIT")
                return True
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def release(self, lease_name: str, *, owner_id: str) -> bool:
        lname = self._validate_nonempty(lease_name, "lease_name")
        oid = self._validate_nonempty(owner_id, "owner_id")
        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                cur = conn.execute(
                    "DELETE FROM cron_leases WHERE lease_name = ? AND owner_id = ?",
                    (lname, oid),
                )
                conn.execute("COMMIT")
                return cur.rowcount > 0
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def inspect(self, lease_name: str) -> dict[str, Any] | None:
        lname = self._validate_nonempty(lease_name, "lease_name")
        now = self._clock()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT lease_name, owner_id, acquired_at, expires_at, updated_at
                FROM cron_leases WHERE lease_name = ?
                """,
                (lname,),
            ).fetchone()
        if row is None:
            return None
        return {
            "lease_name": str(row[0]),
            "owner_id": str(row[1]),
            "acquired_at": float(row[2]),
            "expires_at": float(row[3]),
            "updated_at": float(row[4]),
            "active": float(row[3]) > now,
        }

    @contextlib.contextmanager
    def hold(
        self,
        lease_name: str,
        *,
        owner_id: str | None = None,
        ttl_seconds: float = 60.0,
        raise_on_locked: bool = True,
    ) -> Iterator[str | None]:
        eff_owner = owner_id or f"worker_{uuid.uuid4().hex[:12]}"
        acquired = self.acquire(lease_name, owner_id=eff_owner, ttl_seconds=ttl_seconds)
        if not acquired:
            if raise_on_locked:
                info = self.inspect(lease_name) or {}
                raise LeaseLockedError(
                    f"Lease '{lease_name}' is held by '{info.get('owner_id', 'unknown')}'",
                    lease_name=lease_name,
                    owner_id=str(info.get("owner_id", "")),
                )
            yield None
            return
        try:
            yield eff_owner
        finally:
            self.release(lease_name, owner_id=eff_owner)

    def cron_lock(
        self,
        lease_name: str,
        *,
        ttl_seconds: float = 60.0,
        owner_id: str | None = None,
        release_on_exit: bool = True,
        on_locked: str = "skip",
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if on_locked not in ("skip", "raise"):
            raise ValueError("on_locked must be 'skip' or 'raise'")

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                eff_owner = owner_id or f"worker_{uuid.uuid4().hex[:12]}"
                acquired = self.acquire(
                    lease_name,
                    owner_id=eff_owner,
                    ttl_seconds=ttl_seconds,
                )
                if not acquired:
                    if on_locked == "raise":
                        info = self.inspect(lease_name) or {}
                        raise LeaseLockedError(
                            f"Lease '{lease_name}' is held by '{info.get('owner_id', 'unknown')}'",
                            lease_name=lease_name,
                            owner_id=str(info.get("owner_id", "")),
                        )
                    return None
                try:
                    return fn(*args, **kwargs)
                finally:
                    if release_on_exit:
                        self.release(lease_name, owner_id=eff_owner)

            return wrapper

        return decorator


def _to_secret_bytes(secret: str | bytes) -> bytes:
    if isinstance(secret, bytes):
        return secret
    if isinstance(secret, str):
        return secret.encode("utf-8")
    raise TypeError("secret must be str or bytes")


def sign_webhook(
    secret: str | bytes,
    payload_bytes: bytes,
    *,
    timestamp: int | None = None,
    nonce: str = "evt_1",
) -> str:
    """Create a constant-time SHA-256 webhook signature header (``t=...,id=...,v1=...``)."""
    ts = int(time.time()) if timestamp is None else int(timestamp)
    if not isinstance(nonce, str) or not nonce.strip():
        raise ValueError("nonce must be a non-empty string")
    if not isinstance(payload_bytes, (bytes, bytearray)):
        raise TypeError("payload_bytes must be bytes")
    sec_bytes = _to_secret_bytes(secret)
    signed = f"{ts}.{nonce}.".encode("utf-8") + bytes(payload_bytes)
    digest = hmac.new(sec_bytes, signed, hashlib.sha256).hexdigest()
    return f"t={ts},id={nonce},v1={digest}"


class SqliteNonceStore(_SqliteWalBase):
    """Atomic SQLite WAL webhook nonce deduplication store with expiry cleanup."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        super().__init__(db_path, clock=clock)
        self._init_schema()

    def _init_schema(self) -> None:
        self._execute_schema_init(
            (
                """
                CREATE TABLE IF NOT EXISTS webhook_nonces (
                    nonce TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    received_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                )
                """,
            )
        )

    def check_and_store(
        self,
        nonce: str,
        *,
        source: str = "webhook",
        expires_at: float,
        now: float | None = None,
    ) -> None:
        if not isinstance(nonce, str) or not nonce.strip():
            raise WebhookVerificationError("Empty webhook nonce")
        eff_now = self._clock() if now is None else float(now)
        with self._lock, self._connect() as conn:
            self._begin_immediate(conn)
            try:
                conn.execute("DELETE FROM webhook_nonces WHERE expires_at < ?", (eff_now,))
                dup = conn.execute(
                    "SELECT 1 FROM webhook_nonces WHERE nonce = ?",
                    (nonce,),
                ).fetchone()
                if dup is not None:
                    conn.execute("ROLLBACK")
                    raise WebhookReplayError(f"Duplicate webhook nonce rejected: {nonce}")
                conn.execute(
                    """
                    INSERT INTO webhook_nonces(nonce, source, received_at, expires_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (nonce, source, eff_now, float(expires_at)),
                )
                conn.execute("COMMIT")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def count_active(self) -> int:
        now = self._clock()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM webhook_nonces WHERE expires_at >= ?",
                (now,),
            ).fetchone()
            return int(row[0]) if row else 0


def verify_hmac_and_nonce(
    payload_bytes: bytes,
    signature_header: str,
    *,
    active_secret: str | bytes,
    previous_secret: str | bytes = "",
    db_path: str | Path | SqliteNonceStore = ":memory:",
    tolerance_seconds: int | None = 300,
    nonce: str = "",
    timestamp: int | None = None,
    source: str = "webhook",
    clock: Callable[[], float] | None = None,
) -> dict[str, Any]:
    """Verify dual-key SHA-256 HMAC + timestamp window BEFORE atomic nonce deduplication."""
    if not isinstance(payload_bytes, (bytes, bytearray)):
        raise TypeError("payload_bytes must be bytes")
    if not signature_header or not isinstance(signature_header, str):
        raise WebhookVerificationError("Missing webhook signature header")

    secrets: list[tuple[str, bytes]] = []
    if active_secret:
        secrets.append(("active", _to_secret_bytes(active_secret)))
    if previous_secret:
        secrets.append(("previous", _to_secret_bytes(previous_secret)))
    if not secrets:
        raise WebhookVerificationError("No webhook verification secrets configured")

    eff_clock = clock or (db_path._clock if isinstance(db_path, SqliteNonceStore) else time.time)
    now = eff_clock()
    header = signature_header.strip()
    matched_key = ""
    resolved_nonce = nonce.strip()
    resolved_ts = int(now) if timestamp is None else int(timestamp)
    raw_bytes = bytes(payload_bytes)

    if header.lower().startswith("sha256="):
        sig_hex = header.split("=", 1)[1].strip().lower()
        if not sig_hex:
            raise WebhookVerificationError("Empty sha256 webhook signature")
        if timestamp is not None and tolerance_seconds is not None:
            if abs(now - resolved_ts) > tolerance_seconds:
                raise WebhookVerificationError("Webhook timestamp outside tolerance window")
        for label, sec_bytes in secrets:
            expected = hmac.new(sec_bytes, raw_bytes, hashlib.sha256).hexdigest()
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

        signed = f"{resolved_ts}.{resolved_nonce}.".encode("utf-8") + raw_bytes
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

    owns_store = not isinstance(db_path, SqliteNonceStore)
    store = db_path if isinstance(db_path, SqliteNonceStore) else SqliteNonceStore(db_path, clock=eff_clock)
    try:
        store.check_and_store(resolved_nonce, source=source, expires_at=expires_at, now=now)
    finally:
        if owns_store:
            store.close()

    return {
        "verified": True,
        "nonce": resolved_nonce,
        "timestamp": resolved_ts,
        "matched_key": matched_key,
        "source": source,
    }
