#!/usr/bin/env python3
"""Unit tests for the Flagship Production AI Agent & Zero-Cost Backend Starter Kit."""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from faultless_gateway import (
    AimdThrottledError,
    BudgetExceededError as GatewayBudgetExceededError,
    GatewayError,
    GatewayState,
    WebhookReplayError,
    WebhookVerificationError as GatewayWebhookVerificationError,
    aimd_breaker,
    create_server,
    hmac_webhook_guard,
    sign_webhook,
    sqlite_cron_lease,
    token_budget_guard,
)

from llm_circuit_breaker import (
    AllProvidersFailedError,
    BudgetExceededError,
    ProviderSpec,
    StructuredAgentRouter,
)
from wal_queue import SqliteWalQueue
from webhook_hmac import WebhookReplayGuard, WebhookVerificationError, sign_webhook_payload


class TestWalQueue(unittest.TestCase):
    def test_idempotent_enqueue_claim_ack_and_dlq_replay(self) -> None:
        now = {"t": 1000.0}
        with tempfile.TemporaryDirectory() as tmp:
            q = SqliteWalQueue(Path(tmp) / "q.db", clock=lambda: now["t"])
            j1 = q.enqueue("emails", {"to": "dev@example.org"}, idempotency_key="msg-1", max_attempts=2)
            j2 = q.enqueue("emails", {"to": "dev@example.org"}, idempotency_key="msg-1", max_attempts=2)
            self.assertEqual(j1.job_id, j2.job_id)

            c1 = q.claim("emails", worker_id="w1", visibility_timeout=10.0)
            self.assertIsNotNone(c1)
            assert c1 is not None
            self.assertEqual(c1.attempts, 1)

            # First failure -> queued with backoff
            q.nack(c1.job_id, error="smtp_timeout", base_backoff=5.0)
            self.assertIsNone(q.claim("emails", worker_id="w1"))  # backoff active

            now["t"] = 1006.0
            c2 = q.claim("emails", worker_id="w1", visibility_timeout=10.0)
            self.assertIsNotNone(c2)
            assert c2 is not None
            self.assertEqual(c2.attempts, 2)

            # Second failure reaches max_attempts=2 -> moved to dead_letter
            dlq_job = q.nack(c2.job_id, error="smtp_timeout_2")
            self.assertEqual(dlq_job.status, "dead_letter")
            self.assertEqual(q.stats()["dead_letter"], 1)

            # Replay DLQ and complete cleanly
            replayed = q.requeue_dead_letters("emails")
            self.assertEqual(replayed, 1)
            c3 = q.claim("emails", worker_id="w2")
            assert c3 is not None
            self.assertTrue(q.ack(c3.job_id, worker_id="w2"))
            self.assertEqual(q.stats()["completed"], 1)

    def test_wal_queue_cli_demo(self) -> None:
        here = Path(__file__).resolve().parent
        proc = subprocess.run(
            [sys.executable, "-I", str(here / "wal_queue.py"), "--demo"],
            cwd=str(here),
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        self.assertIn('"completed": 1', proc.stdout)


class TestStructuredAgentRouter(unittest.TestCase):
    def test_self_repairs_malformed_json_and_fails_over_on_outage(self) -> None:
        calls = {"primary": 0, "backup": 0}

        def flaky_primary(_prompt: str) -> tuple[str, int]:
            calls["primary"] += 1
            raise RuntimeError("503 upstream overloaded")

        def fenced_backup(prompt: str) -> tuple[str, int]:
            calls["backup"] += 1
            if calls["backup"] == 1:
                return ("```json\n{\"summary\": \"missing score\"}\n```", 120)
            self.assertIn("REPAIR_HINT", prompt)
            return ("```json\n{\"summary\": \"verified\", \"score\": 98}\n```", 140)

        router = StructuredAgentRouter(
            [
                ProviderSpec("primary-llm", flaky_primary, failure_threshold=1, cooldown_seconds=60.0),
                ProviderSpec("backup-llm", fenced_backup, failure_threshold=2, cooldown_seconds=60.0),
            ],
            max_total_tokens=2000,
        )
        data, winner = router.invoke_structured(
            "Analyze deployment risk",
            {"summary": str, "score": int},
            retries_per_provider=2,
        )
        self.assertEqual(winner, "backup-llm")
        self.assertEqual(data, {"summary": "verified", "score": 98})
        self.assertTrue(router.is_open("primary-llm"))
        self.assertEqual(router.tokens_consumed, 260)

    def test_budget_cap_halts_runaway_loop(self) -> None:
        router = StructuredAgentRouter(
            [ProviderSpec("cheap", lambda _p: ('{"ok": true}', 500))],
            max_total_tokens=400,
        )
        router.tokens_consumed = 400
        with self.assertRaises(BudgetExceededError):
            router.invoke_structured("ping", {"ok": bool})

    def test_all_providers_failed_raises_summary(self) -> None:
        router = StructuredAgentRouter(
            [ProviderSpec("broken", lambda _p: ("not json", 10))],
            max_total_tokens=1000,
        )
        with self.assertRaises(AllProvidersFailedError):
            router.invoke_structured("ping", {"ok": bool}, retries_per_provider=1)


class TestWebhookReplayGuard(unittest.TestCase):
    def test_constant_time_hmac_accepts_valid_and_blocks_replay_or_tamper(self) -> None:
        now = {"t": 1760000000.0}
        secret = "whsec_live_test_secret_key"
        body = b'{"event":"shop.order","amount_usd":14}'

        with tempfile.TemporaryDirectory() as tmp:
            guard = WebhookReplayGuard(
                Path(tmp) / "webhooks.db", tolerance_seconds=300, clock=lambda: now["t"]
            )
            header = sign_webhook_payload(secret, body, timestamp=1760000000, nonce="evt_1001")
            res = guard.verify_and_record(secret, header, body)
            self.assertTrue(res["verified"])

            # Exact replay rejected
            with self.assertRaises(WebhookVerificationError):
                guard.verify_and_record(secret, header, body)

            # Tampered body rejected
            header2 = sign_webhook_payload(secret, body, timestamp=1760000005, nonce="evt_1002")
            with self.assertRaises(WebhookVerificationError):
                guard.verify_and_record(secret, header2, b'{"event":"shop.order","amount_usd":0}')

            # Stale timestamp rejected
            stale_header = sign_webhook_payload(secret, body, timestamp=1759999000, nonce="evt_1003")
            with self.assertRaises(WebhookVerificationError):
                guard.verify_and_record(secret, stale_header, body)


class TestFaultlessGateway(unittest.TestCase):
    @staticmethod
    def _http(
        url: str,
        *,
        method: str = "GET",
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, str, bytes]:
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=5.0) as resp:
                return int(resp.status), str(resp.headers.get("Content-Type", "")), resp.read()
        except urllib.error.HTTPError as exc:
            try:
                return int(exc.code), str(exc.headers.get("Content-Type", "")), exc.read()
            finally:
                exc.close()

    def test_live_http_admin_metrics_budget_cutoff_aimd_hmac_and_dlq_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = create_server(
                "127.0.0.1",
                0,
                db_path=Path(tmp) / "gw.db",
                active_webhook_secret="sec_new",
                previous_webhook_secret="sec_old",
            )
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                st_admin, ct_admin, html_bytes = self._http(f"{base}/admin")
                self.assertEqual(st_admin, 200)
                self.assertIn("text/html", ct_admin)
                html_text = html_bytes.decode("utf-8")
                self.assertIn("Faultless AI Cost-Firewall Gateway", html_text)
                self.assertIn("AIMD", html_text)
                self.assertIn("Dead-Letter", html_text)

                st_metrics, _, metrics_bytes = self._http(f"{base}/api/metrics")
                self.assertEqual(st_metrics, 200)
                metrics_init = json.loads(metrics_bytes.decode("utf-8"))
                self.assertIn("keys", metrics_init)
                self.assertIn("aimd", metrics_init)
                self.assertIn("queue", metrics_init)
                self.assertIn("totals", metrics_init)

                st_cap, _, _ = self._http(
                    f"{base}/api/keys/cap",
                    method="POST",
                    body=json.dumps({"api_key": "agent_live", "cap_cents": 200, "cap_tokens": 5000}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_cap, 200)

                payload = json.dumps({"api_key": "agent_live", "estimated_tokens": 1000, "estimated_cents": 100}).encode("utf-8")
                st1, _, b1 = self._http(f"{base}/v1/guard/check", method="POST", body=payload, headers={"Content-Type": "application/json"})
                st2, _, b2 = self._http(f"{base}/v1/guard/check", method="POST", body=payload, headers={"Content-Type": "application/json"})
                st3, _, b3 = self._http(f"{base}/v1/guard/check", method="POST", body=payload, headers={"Content-Type": "application/json"})
                self.assertEqual(st1, 200)
                self.assertTrue(json.loads(b1.decode("utf-8"))["allowed"])
                self.assertEqual(st2, 200)
                self.assertTrue(json.loads(b2.decode("utf-8"))["allowed"])
                self.assertEqual(st3, 402)
                self.assertFalse(json.loads(b3.decode("utf-8"))["allowed"])

                _, _, m_after_cutoff = self._http(f"{base}/api/metrics")
                totals = json.loads(m_after_cutoff.decode("utf-8"))["totals"]
                self.assertEqual(totals["total_blocked_requests"], 1)
                self.assertEqual(totals["total_saved_cents"], 100)

                limit_before = srv.state.aimd_limit("global")
                st429, _, b429 = self._http(
                    f"{base}/v1/guard/check",
                    method="POST",
                    body=json.dumps({"api_key": "agent_live", "simulate_429": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st429, 429)
                self.assertLess(json.loads(b429.decode("utf-8"))["aimd_limit"], limit_before)

                wh_body = b'{"event":"order.paid","cents":1400}'
                st_bad, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=wh_body,
                    headers={"X-Faultless-Signature": "t=1,id=bad_1,v1=deadbeef"},
                )
                self.assertEqual(st_bad, 401)

                sig_old = sign_webhook("sec_old", wh_body, nonce="evt_live_1")
                st_ok, _, b_ok = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=wh_body,
                    headers={"X-Faultless-Signature": sig_old},
                )
                self.assertEqual(st_ok, 200)
                self.assertEqual(json.loads(b_ok.decode("utf-8"))["matched_key"], "previous")

                st_rep, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=wh_body,
                    headers={"X-Faultless-Signature": sig_old},
                )
                self.assertEqual(st_rep, 409)

                sha_hex = hmac.new(b"sec_new", wh_body, hashlib.sha256).hexdigest()
                st_sha, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=wh_body,
                    headers={"X-Webhook-Signature": f"sha256={sha_hex}", "X-Webhook-Nonce": "evt_sha_1"},
                )
                self.assertEqual(st_sha, 200)

                job = srv.state.enqueue_job("emails", {"to": "dev@example.org"}, idempotency_key="dlq_live_1", max_attempts=1)
                claimed = srv.state.claim_job("emails", worker_id="w_live")
                self.assertIsNotNone(claimed)
                srv.state.nack_job(job["job_id"], error="smtp_503")

                st_dlq, _, b_dlq = self._http(f"{base}/api/replay-dead-letter", method="POST", body=b"{}")
                self.assertEqual(st_dlq, 200)
                dlq_res = json.loads(b_dlq.decode("utf-8"))
                self.assertEqual(dlq_res["requeued"], 1)
                self.assertGreaterEqual(dlq_res["queue"]["queued"], 1)
            finally:
                srv.shutdown()
                srv.server_close()
                thread.join(timeout=5.0)

    def test_gateway_decorators_budget_aimd_cron_and_hmac(self) -> None:
        now = {"t": 1000.0}
        with tempfile.TemporaryDirectory() as tmp:
            state = GatewayState(Path(tmp) / "dec.db", clock=lambda: now["t"], aimd_initial=4.0, aimd_min=1, aimd_max=8)
            try:
                state.upsert_api_key("dec_key", cap_cents=150, cap_tokens=1000)

                @token_budget_guard(state, api_key="dec_key", estimated_tokens=400, estimated_cents=100)
                def flaky_then_ok(should_fail: bool = False) -> str:
                    if should_fail:
                        raise RuntimeError("transient_error")
                    return "done"

                with self.assertRaises(RuntimeError):
                    flaky_then_ok(should_fail=True)
                self.assertEqual(flaky_then_ok(should_fail=False), "done")
                with self.assertRaises(GatewayBudgetExceededError):
                    flaky_then_ok(should_fail=False)

                class Http429Error(RuntimeError):
                    status_code = 429

                @aimd_breaker(state, scope="dec_aimd")
                def call_upstream(fail_429: bool = False) -> str:
                    if fail_429:
                        raise Http429Error("rate limited")
                    return "ok"

                self.assertEqual(call_upstream(False), "ok")
                self.assertEqual(state.aimd_limit("dec_aimd"), 5)
                with self.assertRaises(Http429Error):
                    call_upstream(True)
                self.assertEqual(state.aimd_limit("dec_aimd"), 3)

                for _ in range(3):
                    self.assertTrue(state.acquire_aimd_slot("dec_aimd"))
                with self.assertRaises(AimdThrottledError):
                    call_upstream(False)
                for _ in range(3):
                    state.release_aimd_slot("dec_aimd")

                runs = {"n": 0}

                @sqlite_cron_lease(state, lease_name="daily_job", ttl_seconds=30.0)
                def run_cron() -> int:
                    runs["n"] += 1
                    return runs["n"]

                self.assertEqual(run_cron(), 1)
                self.assertIsNone(run_cron())
                now["t"] = 1031.0
                self.assertEqual(run_cron(), 2)

                @hmac_webhook_guard(state, active_secret="s_new", previous_secret="s_old")
                def handle_hook(raw: bytes, _sig: str) -> int:
                    return len(raw)

                sig = sign_webhook("s_old", b"payload", timestamp=1031, nonce="n_1")
                self.assertEqual(handle_hook(b"payload", sig), 7)
                with self.assertRaises(WebhookReplayError):
                    handle_hook(b"payload", sig)
                with self.assertRaises(GatewayWebhookVerificationError):
                    handle_hook(b"payload", "t=1031,id=n_2,v1=bad")
            finally:
                state.close()

    def test_gateway_cli_self_test_and_no_db_pollution(self) -> None:
        here = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-I", str(here / "faultless_gateway.py"), "--self-test"],
                cwd=str(tmp),
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
        report = json.loads(proc.stdout)
        self.assertTrue(report["passed"])
        self.assertEqual(list(here.glob("*.db*")), [])

    def test_gateway_regression_validation_commit_skew_leak_nack_and_429(self) -> None:
        now = {"t": 1700000000.0}
        with tempfile.TemporaryDirectory() as tmp:
            state = GatewayState(Path(tmp) / "reg.db", clock=lambda: now["t"], aimd_initial=4.0, aimd_min=1, aimd_max=8)
            srv = create_server(
                "127.0.0.1",
                0,
                state=state,
                active_webhook_secret="sec_reg",
            )
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Strict api_key validation (HTTP + GatewayState)
                for bad_key in (None, 12345, True, [], {}, "", "   "):
                    st_cap, _, _ = self._http(
                        f"{base}/api/keys/cap",
                        method="POST",
                        body=json.dumps({"api_key": bad_key, "cap_cents": 100, "cap_tokens": 1000}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(st_cap, 400, f"Expected 400 for /api/keys/cap api_key={bad_key!r}")
                    st_chk, _, _ = self._http(
                        f"{base}/v1/guard/check",
                        method="POST",
                        body=json.dumps({"api_key": bad_key, "estimated_cents": 10, "estimated_tokens": 10}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(st_chk, 400, f"Expected 400 for /v1/guard/check api_key={bad_key!r}")

                with self.assertRaises(ValueError):
                    state.upsert_api_key("   ", cap_cents=100, cap_tokens=1000)
                with self.assertRaises(ValueError):
                    state.reserve_tokens("   ", estimated_tokens=10, estimated_cents=10)

                # 2. /v1/guard/commit missing fields -> 400, unknown -> 404, released -> 409
                state.upsert_api_key("commit_key", cap_cents=200, cap_tokens=2000)
                res = state.reserve_tokens("commit_key", estimated_tokens=100, estimated_cents=50)
                res_id = str(res["reservation_id"])

                st_missing, _, _ = self._http(
                    f"{base}/v1/guard/commit",
                    method="POST",
                    body=json.dumps({"reservation_id": res_id}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_missing, 400)

                st_bad_rid, _, _ = self._http(
                    f"{base}/v1/guard/commit",
                    method="POST",
                    body=json.dumps({"reservation_id": "   ", "actual_tokens": 10, "actual_cents": 5}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_bad_rid, 400)

                st_unknown, _, _ = self._http(
                    f"{base}/v1/guard/commit",
                    method="POST",
                    body=json.dumps({"reservation_id": "res_missing_id", "actual_tokens": 10, "actual_cents": 5}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_unknown, 404)

                state.release_reservation(res_id)
                st_released, _, b_released = self._http(
                    f"{base}/v1/guard/commit",
                    method="POST",
                    body=json.dumps({"reservation_id": res_id, "actual_tokens": 10, "actual_cents": 5}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_released, 409)
                self.assertIn("released", json.loads(b_released.decode("utf-8"))["error"])

                # 3. Future clock-skew webhook nonce replay protection
                wh_body = b'{"event":"skew.test"}'
                skew_ts = int(now["t"]) + 299
                skew_sig = sign_webhook("sec_reg", wh_body, timestamp=skew_ts, nonce="n_skew_replay")
                st_wh1, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=wh_body,
                    headers={"X-Faultless-Signature": skew_sig},
                )
                self.assertEqual(st_wh1, 200)

                now["t"] += 301.0
                st_wh2, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=wh_body,
                    headers={"X-Faultless-Signature": skew_sig},
                )
                self.assertEqual(st_wh2, 409)

                # 4. @token_budget_guard releases reservation when usage_extractor or commit_usage fails
                state.upsert_api_key("leak_key", cap_cents=200, cap_tokens=2000)

                def bad_extractor(_res: str) -> tuple[int, int]:
                    raise RuntimeError("extractor_boom")

                @token_budget_guard(
                    state,
                    api_key="leak_key",
                    estimated_tokens=500,
                    estimated_cents=100,
                    usage_extractor=bad_extractor,
                )
                def guarded_bad_extractor() -> str:
                    return "ok"

                with self.assertRaises(RuntimeError):
                    guarded_bad_extractor()
                leak_metrics = next(k for k in state.get_metrics()["keys"] if k["api_key"] == "leak_key")
                self.assertEqual(leak_metrics["reserved_cents"], 0)
                self.assertEqual(leak_metrics["reserved_tokens"], 0)
                self.assertEqual(leak_metrics["spent_cents"], 0)

                # 5. nack_job cannot resurrect completed or dead_letter jobs
                queued_before = state.queue_stats()["queued"]
                job = state.enqueue_job("orders", {"id": 99}, idempotency_key="nack_guard_1", max_attempts=2)
                with self.assertRaises(GatewayError):
                    state.nack_job(job["job_id"], error="nack_while_queued")
                claimed = state.claim_job("orders", worker_id="w1")
                self.assertIsNotNone(claimed)
                self.assertTrue(state.ack_job(job["job_id"], worker_id="w1"))
                with self.assertRaises(GatewayError):
                    state.nack_job(job["job_id"], error="late_nack")
                stats = state.queue_stats()
                self.assertEqual(stats["completed"], 1)
                self.assertEqual(stats["queued"], queued_before)
                self.assertIsNone(state.claim_job("orders", worker_id="w2"))

                # 6. _default_is_429 avoids false positives on BudgetExceededError or "429t"
                @aimd_breaker(state, scope="reg_429")
                def fn_with_err(exc: BaseException) -> None:
                    raise exc

                lim_before = state.aimd_limit("reg_429")
                with self.assertRaises(GatewayBudgetExceededError):
                    fn_with_err(GatewayBudgetExceededError("429c / 429t remaining"))
                self.assertEqual(state.aimd_limit("reg_429"), lim_before)

                with self.assertRaises(RuntimeError):
                    fn_with_err(RuntimeError("429t remaining"))
                self.assertEqual(state.aimd_limit("reg_429"), lim_before)

                with self.assertRaises(RuntimeError):
                    fn_with_err(RuntimeError("HTTP 429 Too Many Requests"))
                self.assertLess(state.aimd_limit("reg_429"), lim_before)
            finally:
                srv.shutdown()
                srv.server_close()
                thread.join(timeout=5.0)
                state.close()

    def test_gateway_exact_boundary_webhook_replay_and_reservation_id_guards(self) -> None:
        now = {"t": 1700001000.0}
        with tempfile.TemporaryDirectory() as tmp:
            state = GatewayState(Path(tmp) / "t5_reg.db", clock=lambda: now["t"])
            srv = create_server(
                "127.0.0.1",
                0,
                state=state,
                active_webhook_secret="sec_t5",
            )
            host, port = srv.server_address[:2]
            base = f"http://{host}:{port}"
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. Exact tolerance_seconds=300 boundary replay (now == resolved_ts + 300)
                body1 = b'{"event":"boundary.exact"}'
                ts1 = int(now["t"])
                sig1 = sign_webhook("sec_t5", body1, timestamp=ts1, nonce="evt_exact_boundary")
                st1, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=body1,
                    headers={"X-Faultless-Signature": sig1},
                )
                self.assertEqual(st1, 200)

                now["t"] = float(ts1 + 300)
                st1_rep, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=body1,
                    headers={"X-Faultless-Signature": sig1},
                )
                self.assertEqual(st1_rep, 409)
                with self.assertRaises(WebhookReplayError):
                    state.verify_webhook(body1, sig1, active_secret="sec_t5", tolerance_seconds=300)

                # 2. Future clock-skew exact boundary (resolved_ts == now0 + 300, replayed at now0 + 600)
                now0 = 1700002000.0
                now["t"] = now0
                body2 = b'{"event":"boundary.skew"}'
                skew_ts = int(now0) + 300
                sig2 = sign_webhook("sec_t5", body2, timestamp=skew_ts, nonce="evt_skew_exact")
                st2, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=body2,
                    headers={"X-Faultless-Signature": sig2},
                )
                self.assertEqual(st2, 200)

                now["t"] = now0 + 600.0
                st2_rep, _, _ = self._http(
                    f"{base}/v1/webhooks/ingest",
                    method="POST",
                    body=body2,
                    headers={"X-Faultless-Signature": sig2},
                )
                self.assertEqual(st2_rep, 409)
                with self.assertRaises(WebhookReplayError):
                    state.verify_webhook(body2, sig2, active_secret="sec_t5", tolerance_seconds=300)

                # 3. reserve_tokens rejects whitespace/empty/non-string reservation_id and duplicate reservation_id
                state.upsert_api_key("res_guard_key", cap_cents=500, cap_tokens=5000)
                for bad_rid in ("", "   ", "\t\n", 123, True, ["r"]):
                    with self.assertRaises(ValueError):
                        state.reserve_tokens(
                            "res_guard_key",
                            estimated_tokens=50,
                            estimated_cents=10,
                            reservation_id=bad_rid,  # type: ignore[arg-type]
                        )

                ok_res = state.reserve_tokens(
                    "res_guard_key",
                    estimated_tokens=100,
                    estimated_cents=25,
                    reservation_id="  fixed_res_01  ",
                )
                self.assertEqual(ok_res["reservation_id"], "fixed_res_01")
                with self.assertRaises(GatewayError):
                    state.reserve_tokens(
                        "res_guard_key",
                        estimated_tokens=100,
                        estimated_cents=25,
                        reservation_id="fixed_res_01",
                    )

                metrics = next(k for k in state.get_metrics()["keys"] if k["api_key"] == "res_guard_key")
                self.assertEqual(metrics["reserved_cents"], 25)
                self.assertEqual(metrics["reserved_tokens"], 100)

                # 4. HTTP POST /v1/guard/check enforces reservation_id validation (400) and deduplication (409)
                for bad_rid in ("", "   ", "\t\n", 123, True, ["r"]):
                    st_bad_http, _, b_bad_http = self._http(
                        f"{base}/v1/guard/check",
                        method="POST",
                        body=json.dumps(
                            {
                                "api_key": "http_res_guard_key",
                                "cap_cents": 500,
                                "cap_tokens": 5000,
                                "estimated_tokens": 100,
                                "estimated_cents": 25,
                                "reservation_id": bad_rid,
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(st_bad_http, 400, f"Expected 400 for reservation_id={bad_rid!r}")
                    self.assertIn("reservation_id", json.loads(b_bad_http.decode("utf-8"))["error"])

                dup_payload = json.dumps(
                    {
                        "api_key": "http_res_guard_key",
                        "cap_cents": 500,
                        "cap_tokens": 5000,
                        "estimated_tokens": 100,
                        "estimated_cents": 25,
                        "reservation_id": "http_dup_1",
                    }
                ).encode("utf-8")
                st_ok_1, _, b_ok_1 = self._http(
                    f"{base}/v1/guard/check",
                    method="POST",
                    body=dup_payload,
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_ok_1, 200)
                body_ok_1 = json.loads(b_ok_1.decode("utf-8"))
                self.assertEqual(body_ok_1["reservation_id"], "http_dup_1")
                self.assertEqual(body_ok_1["spent_cents"], 25)

                st_dup_2, _, b_dup_2 = self._http(
                    f"{base}/v1/guard/check",
                    method="POST",
                    body=dup_payload,
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_dup_2, 409)
                self.assertIn("http_dup_1", json.loads(b_dup_2.decode("utf-8"))["error"])

                st_auto, _, b_auto = self._http(
                    f"{base}/v1/guard/check",
                    method="POST",
                    body=json.dumps(
                        {
                            "api_key": "http_res_guard_key",
                            "estimated_tokens": 50,
                            "estimated_cents": 10,
                            "reservation_id": None,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(st_auto, 200)
                self.assertTrue(json.loads(b_auto.decode("utf-8"))["reservation_id"].startswith("res_"))

                m_http = state.get_metrics()
                http_key_metrics = next(k for k in m_http["keys"] if k["api_key"] == "http_res_guard_key")
                self.assertEqual(http_key_metrics["spent_cents"], 35)
                self.assertEqual(http_key_metrics["reserved_cents"], 0)
                self.assertEqual(m_http["aimd"]["in_flight"], 0)
            finally:
                srv.shutdown()
                srv.server_close()
                thread.join(timeout=5.0)
                state.close()

    def test_gateway_multi_instance_cold_start_wal_barrier_zero_lock_errors(self) -> None:
        now_val = 1_700_005_000.0
        payload = b'{"event":"cold_start.gateway"}'
        with tempfile.TemporaryDirectory() as tmp:
            for round_idx in range(25):
                db_file = Path(tmp) / f"cold_{round_idx}.db"
                sig = sign_webhook(
                    "sec_cold",
                    payload,
                    timestamp=int(now_val),
                    nonce=f"evt_cold_gw_{round_idx}",
                )
                barrier = threading.Barrier(12)
                lock = threading.Lock()
                errors: list[tuple[int, BaseException]] = []
                lease_winners: list[str] = []
                wh_verified = 0
                wh_replays = 0

                def worker(tid: int) -> None:
                    nonlocal wh_verified, wh_replays
                    st: GatewayState | None = None
                    try:
                        barrier.wait(timeout=10.0)
                        st = GatewayState(
                            db_file,
                            clock=lambda: now_val,
                            default_cap_cents=500,
                            default_cap_tokens=50_000,
                        )
                        res = st.reserve_tokens(
                            f"tenant_{tid % 2}",
                            estimated_tokens=50,
                            estimated_cents=10,
                        )
                        self.assertTrue(res["allowed"])
                        st.commit_usage(
                            str(res["reservation_id"]),
                            actual_tokens=50,
                            actual_cents=10,
                        )
                        if st.acquire_cron_lease(
                            f"lease_{round_idx}",
                            owner_id=f"w_{tid}",
                            ttl_seconds=60.0,
                        ):
                            with lock:
                                lease_winners.append(f"w_{tid}")
                        try:
                            st.verify_webhook(
                                payload,
                                sig,
                                active_secret="sec_cold",
                            )
                            with lock:
                                wh_verified += 1
                        except WebhookReplayError:
                            with lock:
                                wh_replays += 1
                        st.enqueue_job(
                            "cold_topic",
                            {"tid": tid},
                            idempotency_key=f"job_{round_idx}",
                        )
                    except BaseException as exc:  # pragma: no cover - diagnostic
                        with lock:
                            errors.append((tid, exc))
                    finally:
                        if st is not None:
                            st.close()

                threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=20.0)

                op_errors = [e for e in errors if isinstance(e[1], sqlite3.OperationalError)]
                self.assertEqual(op_errors, [], f"round {round_idx} sqlite errors: {op_errors}")
                self.assertEqual(errors, [], f"round {round_idx} unexpected errors: {errors}")
                self.assertEqual(len(lease_winners), 1, f"round {round_idx}")
                self.assertEqual(wh_verified, 1, f"round {round_idx}")
                self.assertEqual(wh_replays, 11, f"round {round_idx}")

                with GatewayState(db_file, clock=lambda: now_val) as chk:
                    m = chk.get_metrics()
                    by_key = {k["api_key"]: k for k in m["keys"]}
                    self.assertEqual(by_key["tenant_0"]["spent_cents"], 60)
                    self.assertEqual(by_key["tenant_1"]["spent_cents"], 60)
                    self.assertEqual(by_key["tenant_0"]["reserved_cents"], 0)
                    self.assertEqual(by_key["tenant_1"]["reserved_cents"], 0)
                    self.assertEqual(m["queue"]["queued"], 1)


if __name__ == "__main__":
    unittest.main()
