"""Isolated pure-stdlib unit & concurrency tests for faultless-guardrails."""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

PACKAGE_ROOT = str(Path(__file__).resolve().parent.parent)
if PACKAGE_ROOT not in sys.path:
    sys.path.insert(0, PACKAGE_ROOT)

from faultless_guardrails import (  # noqa: E402
    AimdRateController,
    AimdThrottledError,
    BudgetExceededError,
    GuardrailError,
    LeaseLockedError,
    SqliteNonceStore,
    SqliteWalLease,
    TokenBudgetGuard,
    WebhookReplayError,
    WebhookVerificationError,
    sign_webhook,
    verify_hmac_and_nonce,
)


class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


class TestTokenBudgetGuard(unittest.TestCase):
    def test_reserve_commit_reconciliation_idempotency_and_release(self) -> None:
        with TokenBudgetGuard(":memory:", default_cap_cents=100, default_cap_tokens=10_000) as guard:
            res_id = guard.reserve("key_alpha", estimated_tokens=1000, estimated_cents=30)
            st_mid = guard.status("key_alpha")
            self.assertEqual(st_mid["reserved_cents"], 30)
            self.assertEqual(st_mid["remaining_cents"], 70)

            # Commit with lower actual spend reconciles reserved -> spent cleanly
            st_done = guard.commit(res_id, actual_tokens=450, actual_cents=12)
            self.assertEqual(st_done["spent_cents"], 12)
            self.assertEqual(st_done["reserved_cents"], 0)
            self.assertEqual(st_done["spent_tokens"], 450)
            self.assertEqual(st_done["remaining_cents"], 88)

            # Double commit is idempotent (does not double-charge)
            st_dup = guard.commit(res_id, actual_tokens=999, actual_cents=99)
            self.assertEqual(st_dup["spent_cents"], 12)
            self.assertEqual(st_dup["spent_tokens"], 450)

            # Release returns reserved amount; committing a released reservation fails
            res_2 = guard.reserve("key_alpha", estimated_tokens=500, estimated_cents=20)
            self.assertTrue(guard.release(res_2))
            self.assertFalse(guard.release(res_2))
            self.assertEqual(guard.status("key_alpha")["reserved_cents"], 0)
            with self.assertRaises(GuardrailError):
                guard.commit(res_2, actual_tokens=10, actual_cents=1)

    def test_track_context_and_protect_decorator_rollback_on_error(self) -> None:
        with TokenBudgetGuard(":memory:", default_cap_cents=50, default_cap_tokens=5000) as guard:
            with guard.track("svc", estimated_tokens=100, estimated_cents=20) as handle:
                handle.set_actual(tokens=80, cents=15)
            self.assertEqual(guard.status("svc")["spent_cents"], 15)

            with self.assertRaises(RuntimeError):
                with guard.track("svc", estimated_tokens=100, estimated_cents=20):
                    raise RuntimeError("upstream crash")
            self.assertEqual(guard.status("svc")["reserved_cents"], 0)
            self.assertEqual(guard.status("svc")["spent_cents"], 15)

            @guard.protect(
                key="svc",
                estimated_tokens=500,
                estimated_cents=35,
                usage_extractor=lambda out: (out["tokens"], out["cents"]),
            )
            def run_agent(ok: bool) -> dict[str, int]:
                if not ok:
                    raise ValueError("bad output")
                return {"tokens": 200, "cents": 10}

            out = run_agent(True)
            self.assertEqual(out["cents"], 10)
            self.assertEqual(guard.status("svc")["spent_cents"], 25)

            # Next call exceeds remaining 25c -> BudgetExceededError
            with self.assertRaises(BudgetExceededError) as ctx:
                run_agent(True)
            self.assertEqual(ctx.exception.status_code, 402)
            self.assertEqual(ctx.exception.remaining_cents, 25)
            st = guard.status("svc")
            self.assertEqual(st["blocked_requests"], 1)
            self.assertEqual(st["saved_cents"], 35)

    def test_rejects_bool_inputs(self) -> None:
        with self.assertRaises(ValueError):
            TokenBudgetGuard(":memory:", default_cap_cents=True)  # type: ignore[arg-type]
        with TokenBudgetGuard(":memory:") as guard:
            with self.assertRaises(ValueError):
                guard.set_cap("k", cap_cents=False, cap_tokens=100)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                guard.reserve("k", estimated_tokens=True, estimated_cents=1)  # type: ignore[arg-type]

    def test_multithreaded_sqlite_wal_zero_overspend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "budget.db"
            guard = TokenBudgetGuard(db_path)
            guard.set_cap("tenant_race", cap_cents=100, cap_tokens=10_000)

            barrier = threading.Barrier(16)
            results_lock = threading.Lock()
            allowed_count = 0
            blocked_count = 0
            errors: list[BaseException] = []

            def worker(idx: int) -> None:
                nonlocal allowed_count, blocked_count
                # Exercise distinct guard instances hitting the same WAL file
                local_guard = TokenBudgetGuard(db_path) if idx % 2 == 0 else guard
                try:
                    barrier.wait(timeout=5.0)
                    for _ in range(2):
                        try:
                            with local_guard.track("tenant_race", estimated_tokens=100, estimated_cents=10):
                                time.sleep(0.002)
                            with results_lock:
                                allowed_count += 1
                        except BudgetExceededError:
                            with results_lock:
                                blocked_count += 1
                except BaseException as exc:  # pragma: no cover - diagnostic
                    with results_lock:
                        errors.append(exc)
                finally:
                    if local_guard is not guard:
                        local_guard.close()

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10.0)

            self.assertEqual(errors, [])
            self.assertEqual(allowed_count, 10)
            self.assertEqual(blocked_count, 22)
            st = guard.status("tenant_race")
            self.assertEqual(st["spent_cents"], 100)
            self.assertEqual(st["reserved_cents"], 0)
            self.assertEqual(st["blocked_requests"], 22)
            self.assertEqual(st["saved_cents"], 220)
            guard.close()


class TestAimdRateController(unittest.TestCase):
    def test_aimd_additive_increase_and_multiplicative_decrease(self) -> None:
        ctrl = AimdRateController(initial_limit=5, min_limit=1, max_limit=8, backoff_factor=0.6)
        self.assertEqual(ctrl.limit, 5)
        self.assertEqual(ctrl.record_success(), 6)
        self.assertEqual(ctrl.record_throttle(), 3)  # floor(6 * 0.6) == 3
        self.assertEqual(ctrl.record_throttle(), 2)  # floor(3.6 * 0.6 = 2.16) == 2
        self.assertEqual(ctrl.record_throttle(), 1)  # floor(2.16 * 0.6 = 1.296) == 1
        self.assertEqual(ctrl.record_throttle(), 1)  # min_limit=1 floor

    def test_decorator_avoids_false_positive_429_on_budget_or_429t(self) -> None:
        ctrl = AimdRateController(initial_limit=4, min_limit=1, max_limit=8)

        class FakeHttp429(RuntimeError):
            status_code = 429

        @ctrl.limit_calls()
        def fn(mode: str) -> str:
            if mode == "429":
                raise FakeHttp429("rate limited")
            if mode == "429t":
                raise BudgetExceededError("429t remaining in budget", remaining_tokens=429)
            if mode == "plain_429t":
                raise ValueError("only 429t left")
            return "ok"

        self.assertEqual(fn("ok"), "ok")
        self.assertEqual(ctrl.limit, 5)

        with self.assertRaises(BudgetExceededError):
            fn("429t")
        with self.assertRaises(ValueError):
            fn("plain_429t")
        # Neither non-429 exception reduced the limit
        self.assertEqual(ctrl.limit, 5)
        self.assertEqual(ctrl.stats()["throttled_count"], 0)

        with self.assertRaises(FakeHttp429):
            fn("429")
        self.assertEqual(ctrl.limit, 3)  # floor(5 * 0.6) == 3
        self.assertEqual(ctrl.stats()["throttled_count"], 1)

    def test_non_blocking_saturation_and_multithreaded_peak_cap(self) -> None:
        ctrl = AimdRateController(initial_limit=3, min_limit=1, max_limit=4)
        self.assertTrue(ctrl.acquire())
        self.assertTrue(ctrl.acquire())
        self.assertTrue(ctrl.acquire())
        self.assertFalse(ctrl.acquire(blocking=False))
        with self.assertRaises(AimdThrottledError):
            with ctrl.slot(blocking=False):
                pass
        for _ in range(3):
            ctrl.release()

        ctrl_mt = AimdRateController(initial_limit=3, min_limit=1, max_limit=4)
        peak_lock = threading.Lock()
        active = 0
        peak = 0
        errors: list[BaseException] = []

        def worker(i: int) -> None:
            nonlocal active, peak
            try:
                with ctrl_mt.slot(blocking=True, timeout=3.0):
                    with peak_lock:
                        active += 1
                        if active > peak:
                            peak = active
                    time.sleep(0.005)
                    if i == 0:
                        raise RuntimeError("HTTP 429 upstream busy")
            except RuntimeError as exc:
                if "HTTP 429" not in str(exc):
                    errors.append(exc)
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)
            finally:
                with peak_lock:
                    if active > 0:
                        active -= 1

        # Use explicit tracking inside slot cleanly
        peak = 0
        active = 0

        def clean_worker(i: int) -> None:
            nonlocal active, peak
            entered = False
            try:
                with ctrl_mt.slot(blocking=True, timeout=5.0):
                    entered = True
                    with peak_lock:
                        active += 1
                        if active > peak:
                            peak = active
                    time.sleep(0.004)
                    if i == 2:
                        raise RuntimeError("HTTP 429 upstream busy")
            except RuntimeError as exc:
                if "HTTP 429" not in str(exc):
                    errors.append(exc)
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)
            finally:
                if entered:
                    with peak_lock:
                        active -= 1

        threads = [threading.Thread(target=clean_worker, args=(i,)) for i in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)

        self.assertEqual(errors, [])
        self.assertLessEqual(peak, ctrl_mt.max_limit)
        self.assertGreaterEqual(peak, 1)
        self.assertEqual(ctrl_mt.in_flight, 0)
        self.assertEqual(ctrl_mt.stats()["throttled_count"], 1)


class TestSqliteWalLease(unittest.TestCase):
    def test_stale_takeover_owner_scoping_and_decorators(self) -> None:
        clk = FakeClock()
        with SqliteWalLease(":memory:", clock=clk) as lease:
            self.assertTrue(lease.acquire("daily_job", owner_id="worker_a", ttl_seconds=10.0))
            self.assertFalse(lease.acquire("daily_job", owner_id="worker_b", ttl_seconds=10.0))
            self.assertFalse(lease.release("daily_job", owner_id="worker_b"))
            self.assertFalse(lease.renew("daily_job", owner_id="worker_b", ttl_seconds=10.0))
            self.assertTrue(lease.renew("daily_job", owner_id="worker_a", ttl_seconds=15.0))

            # Advance clock past renewed TTL -> stale takeover succeeds
            clk.advance(16.0)
            self.assertTrue(lease.acquire("daily_job", owner_id="worker_b", ttl_seconds=10.0))
            self.assertFalse(lease.renew("daily_job", owner_id="worker_a", ttl_seconds=10.0))
            self.assertTrue(lease.release("daily_job", owner_id="worker_b"))

            with lease.hold("cron_x", owner_id="w1", ttl_seconds=30.0) as held_by:
                self.assertEqual(held_by, "w1")
                with self.assertRaises(LeaseLockedError):
                    with lease.hold("cron_x", owner_id="w2", ttl_seconds=30.0):
                        pass

            # Decorator skip vs raise
            calls = 0

            @lease.cron_lock("cron_y", owner_id="d1", ttl_seconds=20.0, release_on_exit=False, on_locked="skip")
            def task_skip() -> str:
                nonlocal calls
                calls += 1
                return "ran"

            @lease.cron_lock("cron_y", owner_id="d2", ttl_seconds=20.0, on_locked="raise")
            def task_raise() -> str:
                return "never"

            self.assertEqual(task_skip(), "ran")

            @lease.cron_lock("cron_y", owner_id="d3", ttl_seconds=20.0, on_locked="skip")
            def task_skip_other() -> str:
                return "blocked"

            self.assertIsNone(task_skip_other())
            with self.assertRaises(LeaseLockedError):
                task_raise()
            self.assertEqual(calls, 1)

    def test_multithreaded_mutual_exclusion(self) -> None:
        clk = FakeClock()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "leases.db"
            lease = SqliteWalLease(db_path, clock=clk)
            barrier = threading.Barrier(12)
            lock = threading.Lock()
            winners: list[str] = []

            def contend(idx: int) -> None:
                local = SqliteWalLease(db_path, clock=clk)
                try:
                    barrier.wait(timeout=5.0)
                    oid = f"node_{idx}"
                    if local.acquire("singleton_cron", owner_id=oid, ttl_seconds=60.0):
                        with lock:
                            winners.append(oid)
                finally:
                    local.close()

            threads = [threading.Thread(target=contend, args=(i,)) for i in range(12)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10.0)

            self.assertEqual(len(winners), 1)
            info = lease.inspect("singleton_cron")
            self.assertIsNotNone(info)
            self.assertEqual(info["owner_id"], winners[0])  # type: ignore[index]
            lease.close()


class TestVerifyHmacAndNonce(unittest.TestCase):
    def test_dual_key_rotation_signature_before_nonce_and_clock_skew(self) -> None:
        clk = FakeClock(1_700_000_000.0)
        payload = b'{"event":"payment.succeeded","cents":600}'
        store = SqliteNonceStore(":memory:", clock=clk)

        # Forged signature with real nonce must fail WITHOUT poisoning the nonce store
        forged = f"t={int(clk())},id=evt_real_1,v1={'0' * 64}"
        with self.assertRaises(WebhookVerificationError):
            verify_hmac_and_nonce(
                payload,
                forged,
                active_secret="sec_new",
                previous_secret="sec_old",
                db_path=store,
                clock=clk,
            )
        self.assertEqual(store.count_active(), 0)

        # Legitimate delivery with the same nonce immediately succeeds
        hdr_new = sign_webhook("sec_new", payload, timestamp=int(clk()), nonce="evt_real_1")
        res_new = verify_hmac_and_nonce(
            payload,
            hdr_new,
            active_secret="sec_new",
            previous_secret="sec_old",
            db_path=store,
            clock=clk,
        )
        self.assertTrue(res_new["verified"])
        self.assertEqual(res_new["matched_key"], "active")

        # Replaying evt_real_1 fails with WebhookReplayError (409)
        with self.assertRaises(WebhookReplayError) as rep_ctx:
            verify_hmac_and_nonce(
                payload,
                hdr_new,
                active_secret="sec_new",
                previous_secret="sec_old",
                db_path=store,
                clock=clk,
            )
        self.assertEqual(rep_ctx.exception.status_code, 409)

        # Previous secret rotation works cleanly
        hdr_old = sign_webhook("sec_old", payload, timestamp=int(clk()), nonce="evt_rot_2")
        res_old = verify_hmac_and_nonce(
            payload,
            hdr_old,
            active_secret="sec_new",
            previous_secret="sec_old",
            db_path=store,
            clock=clk,
        )
        self.assertEqual(res_old["matched_key"], "previous")

        # Future clock-skew replay protection: signed at now + 299, replayed at now + 301
        skew_ts = int(clk()) + 299
        hdr_skew = sign_webhook("sec_new", payload, timestamp=skew_ts, nonce="evt_skew_3")
        verify_hmac_and_nonce(
            payload,
            hdr_skew,
            active_secret="sec_new",
            db_path=store,
            tolerance_seconds=300,
            clock=clk,
        )
        clk.advance(301.0)  # now = T + 301, still within abs(now - skew_ts) = 2 <= 300!
        with self.assertRaises(WebhookReplayError):
            verify_hmac_and_nonce(
                payload,
                hdr_skew,
                active_secret="sec_new",
                db_path=store,
                tolerance_seconds=300,
                clock=clk,
            )

        # sha256= header support + expired nonce pruning
        clk.advance(700.0)
        sha_sig = "sha256=" + hmac.new(b"sec_new", payload, hashlib.sha256).hexdigest()
        res_sha = verify_hmac_and_nonce(
            payload,
            sha_sig,
            active_secret="sec_new",
            db_path=store,
            nonce="evt_sha_4",
            timestamp=int(clk()),
            clock=clk,
        )
        self.assertTrue(res_sha["verified"])
        self.assertEqual(store.count_active(), 1)  # earlier expired nonces pruned
        store.close()

    def test_exact_boundary_replay_rejected(self) -> None:
        clk = FakeClock(1_700_001_000.0)
        payload = b'{"event":"boundary.test"}'
        store = SqliteNonceStore(":memory:", clock=clk)

        # 1. Signed at ts == now, replayed at exact now == ts + tolerance_seconds
        ts = int(clk())
        hdr = sign_webhook("sec_b", payload, timestamp=ts, nonce="evt_boundary_replay")
        res = verify_hmac_and_nonce(
            payload,
            hdr,
            active_secret="sec_b",
            db_path=store,
            tolerance_seconds=300,
            clock=clk,
        )
        self.assertTrue(res["verified"])

        clk.advance(300.0)  # now == ts + tolerance_seconds (still accepted by timestamp check)
        with self.assertRaises(WebhookReplayError):
            verify_hmac_and_nonce(
                payload,
                hdr,
                active_secret="sec_b",
                db_path=store,
                tolerance_seconds=300,
                clock=clk,
            )

        # 2. Future clock-skew at exact boundary ts == now + tolerance_seconds, replayed at ts + tolerance_seconds
        skew_ts = int(clk()) + 300
        hdr_skew = sign_webhook("sec_b", payload, timestamp=skew_ts, nonce="evt_future_boundary")
        verify_hmac_and_nonce(
            payload,
            hdr_skew,
            active_secret="sec_b",
            db_path=store,
            tolerance_seconds=300,
            clock=clk,
        )
        clk.advance(600.0)  # now == skew_ts + 300
        with self.assertRaises(WebhookReplayError):
            verify_hmac_and_nonce(
                payload,
                hdr_skew,
                active_secret="sec_b",
                db_path=store,
                tolerance_seconds=300,
                clock=clk,
            )

        # 3. Past tolerance window raises WebhookVerificationError (401), not replay
        clk.advance(1.0)
        with self.assertRaises(WebhookVerificationError) as exc_ctx:
            verify_hmac_and_nonce(
                payload,
                hdr_skew,
                active_secret="sec_b",
                db_path=store,
                tolerance_seconds=300,
                clock=clk,
            )
        self.assertNotIsInstance(exc_ctx.exception, WebhookReplayError)

        # 4. Direct SqliteNonceStore strict `<` boundary
        store.check_and_store("evt_direct_eq", expires_at=100.0, now=100.0)
        with self.assertRaises(WebhookReplayError):
            store.check_and_store("evt_direct_eq", expires_at=200.0, now=100.0)
        store.check_and_store("evt_direct_eq", expires_at=200.0, now=100.001)
        store.close()

    def test_multithreaded_replay_race(self) -> None:
        clk = FakeClock(1_700_000_000.0)
        payload = b'{"order":"ord_99"}'
        hdr = sign_webhook("sec_mt", payload, timestamp=int(clk()), nonce="evt_race_1")

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "nonces.db"
            barrier = threading.Barrier(12)
            lock = threading.Lock()
            verified = 0
            replays = 0
            errors: list[BaseException] = []

            def deliver() -> None:
                nonlocal verified, replays
                try:
                    barrier.wait(timeout=5.0)
                    verify_hmac_and_nonce(
                        payload,
                        hdr,
                        active_secret="sec_mt",
                        db_path=db_path,
                        clock=clk,
                    )
                    with lock:
                        verified += 1
                except WebhookReplayError:
                    with lock:
                        replays += 1
                except BaseException as exc:  # pragma: no cover
                    with lock:
                        errors.append(exc)

            threads = [threading.Thread(target=deliver) for _ in range(12)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10.0)

            self.assertEqual(errors, [])
            self.assertEqual(verified, 1)
            self.assertEqual(replays, 11)


class TestColdStartSqliteInitRace(unittest.TestCase):
    def test_20_round_12_thread_cold_start_init_zero_lock_errors(self) -> None:
        clk = FakeClock(1_700_002_000.0)
        payload = b'{"event":"cold_start.probe"}'

        with tempfile.TemporaryDirectory() as tmp:
            for round_idx in range(20):
                round_dir = Path(tmp) / f"round_{round_idx}"
                round_dir.mkdir(parents=True, exist_ok=True)

                nonce_db = round_dir / "nonces.db"
                hmac_db = round_dir / "hmac.db"
                budget_db = round_dir / "budget.db"
                lease_db = round_dir / "leases.db"

                hdr = sign_webhook(
                    "sec_cold",
                    payload,
                    timestamp=int(clk()),
                    nonce=f"evt_cold_{round_idx}",
                )

                nonce_barrier = threading.Barrier(12)
                hmac_barrier = threading.Barrier(12)
                budget_barrier = threading.Barrier(12)
                lease_barrier = threading.Barrier(12)

                lock = threading.Lock()
                errors: list[tuple[str, BaseException]] = []
                hmac_verified = 0
                hmac_replays = 0
                lease_winners: list[str] = []

                def worker(tid: int) -> None:
                    nonlocal hmac_verified, hmac_replays

                    # 1. Cold-start SqliteNonceStore concurrent schema init
                    n_store: SqliteNonceStore | None = None
                    try:
                        nonce_barrier.wait(timeout=5.0)
                        n_store = SqliteNonceStore(nonce_db, clock=clk)
                        n_store.check_and_store(
                            f"nonce_{round_idx}_{tid}",
                            expires_at=clk() + 60.0,
                            now=clk(),
                        )
                    except BaseException as exc:  # pragma: no cover - diagnostic
                        with lock:
                            errors.append(("SqliteNonceStore", exc))
                    finally:
                        if n_store is not None:
                            n_store.close()

                    # 2. Cold-start verify_hmac_and_nonce against brand-new file
                    try:
                        hmac_barrier.wait(timeout=5.0)
                        verify_hmac_and_nonce(
                            payload,
                            hdr,
                            active_secret="sec_cold",
                            db_path=hmac_db,
                            clock=clk,
                        )
                        with lock:
                            hmac_verified += 1
                    except WebhookReplayError:
                        with lock:
                            hmac_replays += 1
                    except BaseException as exc:  # pragma: no cover - diagnostic
                        with lock:
                            errors.append(("verify_hmac_and_nonce", exc))

                    # 3. Cold-start TokenBudgetGuard concurrent schema init
                    b_guard: TokenBudgetGuard | None = None
                    try:
                        budget_barrier.wait(timeout=5.0)
                        b_guard = TokenBudgetGuard(
                            budget_db,
                            default_cap_cents=500,
                            default_cap_tokens=50_000,
                            clock=clk,
                        )
                        with b_guard.track(
                            f"tenant_{tid % 2}",
                            estimated_tokens=50,
                            estimated_cents=10,
                        ):
                            pass
                    except BaseException as exc:  # pragma: no cover - diagnostic
                        with lock:
                            errors.append(("TokenBudgetGuard", exc))
                    finally:
                        if b_guard is not None:
                            b_guard.close()

                    # 4. Cold-start SqliteWalLease concurrent schema init
                    w_lease: SqliteWalLease | None = None
                    try:
                        lease_barrier.wait(timeout=5.0)
                        w_lease = SqliteWalLease(lease_db, clock=clk)
                        oid = f"node_{tid}"
                        if w_lease.acquire(
                            f"lease_{round_idx}",
                            owner_id=oid,
                            ttl_seconds=60.0,
                        ):
                            with lock:
                                lease_winners.append(oid)
                    except BaseException as exc:  # pragma: no cover - diagnostic
                        with lock:
                            errors.append(("SqliteWalLease", exc))
                    finally:
                        if w_lease is not None:
                            w_lease.close()

                threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=15.0)

                op_errors = [e for e in errors if isinstance(e[1], sqlite3.OperationalError)]
                self.assertEqual(op_errors, [], f"round {round_idx} sqlite errors: {op_errors}")
                self.assertEqual(errors, [], f"round {round_idx} unexpected errors: {errors}")
                self.assertEqual(hmac_verified, 1, f"round {round_idx}")
                self.assertEqual(hmac_replays, 11, f"round {round_idx}")
                self.assertEqual(len(lease_winners), 1, f"round {round_idx}")

                with SqliteNonceStore(nonce_db, clock=clk) as chk_n:
                    self.assertEqual(chk_n.count_active(), 12)
                with TokenBudgetGuard(budget_db, clock=clk) as chk_b:
                    self.assertEqual(chk_b.status("tenant_0")["spent_cents"], 60)
                    self.assertEqual(chk_b.status("tenant_1")["spent_cents"], 60)
                with SqliteWalLease(lease_db, clock=clk) as chk_l:
                    info = chk_l.inspect(f"lease_{round_idx}")
                    self.assertIsNotNone(info)
                    self.assertEqual(info["owner_id"], lease_winners[0])  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
