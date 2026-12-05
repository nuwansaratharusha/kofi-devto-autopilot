"""Unit tests for the Complete 18-Day Python & SQLite Reliability Code Pack."""

from __future__ import annotations

import hashlib
import hmac
import tempfile
import unittest
from pathlib import Path

from faultless_18day_pack import (
    AIMDConcurrencyLimiter,
    MultiAgentSQLiteStateStore,
    QuotaAbuseGuard,
    TwoPhaseEscrowLedger,
    score_shadow_candidate,
    validate_mcp_tool_args,
    verify_dual_key_hmac,
)


class TestComplete18DayCodePack(unittest.TestCase):
    def test_quota_abuse_guard_blocks_subnet_and_account_farming(self) -> None:
        guard = QuotaAbuseGuard()
        for i in range(4):
            self.assertTrue(guard.allow(account_id=f"user_{i}", subnet_prefix="203.0.113.0/24", units=5, max_per_subnet=20, max_per_account=5, now=1000.0))
        self.assertFalse(guard.allow(account_id="user_5", subnet_prefix="203.0.113.0/24", units=1, max_per_subnet=20, max_per_account=5, now=1000.0))

    def test_two_phase_escrow_partial_capture_and_idempotent_release(self) -> None:
        ledger = TwoPhaseEscrowLedger()
        self.assertEqual(ledger.authorize_hold("ord_1", 1500, idempotency_key="hold_1"), 1500)
        self.assertEqual(ledger.capture("ord_1", 900, idempotency_key="cap_1"), 600)
        self.assertEqual(ledger.capture("ord_1", 900, idempotency_key="cap_1"), 600)
        with self.assertRaises(ValueError):
            ledger.capture("ord_1", 700, idempotency_key="cap_over")
        self.assertEqual(ledger.release("ord_1", 600, idempotency_key="rel_1"), 0)

    def test_shadow_eval_scorer_catches_bool_int_trap_and_fences(self) -> None:
        base = {"action": "refund", "cents": 500}
        ok = score_shadow_candidate(base, '```json\n{"action": "approve", "cents": 250}\n```', required_keys=("action", "cents"), baseline_ms=420.0, candidate_ms=135.0)
        self.assertTrue(ok.passed)
        self.assertEqual(ok.latency_delta_ms, -285.0)
        bad = score_shadow_candidate(base, '{"action": "approve", "cents": true}', required_keys=("action", "cents"), baseline_ms=420.0, candidate_ms=110.0)
        self.assertFalse(bad.passed)
        self.assertEqual(bad.mismatched_keys, ("cents",))

    def test_dual_key_hmac_accepts_previous_key_during_rotation(self) -> None:
        body = b'{"event":"payment.succeeded","cents":600}'
        old_sig = hmac.new(b"old_sec", body, hashlib.sha256).hexdigest()
        self.assertTrue(verify_dual_key_hmac(body, f"sha256={old_sig}", active_secret="new_sec", previous_secret="old_sec"))
        self.assertFalse(verify_dual_key_hmac(body, "sha256=deadbeef", active_secret="new_sec", previous_secret="old_sec"))

    def test_aimd_limiter_mcp_sandbox_and_multi_agent_cas(self) -> None:
        aimd = AIMDConcurrencyLimiter(initial=4, min_limit=1, max_limit=8, backoff_ratio=0.5)
        self.assertEqual(aimd.record_round(throttled_429=False), 5)
        self.assertEqual(aimd.record_round(throttled_429=True), 2)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ok_p = validate_mcp_tool_args({"path": "notes/todo.md", "max_lines": 50}, workspace_root=root, max_calls_remaining=3)
            self.assertTrue(str(ok_p).startswith(str(root.resolve())))
            with self.assertRaises(PermissionError):
                validate_mcp_tool_args({"path": "../etc/passwd", "max_lines": 10}, workspace_root=root, max_calls_remaining=3)
            with self.assertRaises(ValueError):
                validate_mcp_tool_args({"path": "notes.md", "max_lines": True}, workspace_root=root, max_calls_remaining=3)

        store = MultiAgentSQLiteStateStore()
        self.assertEqual(store.cas_write("job:1", {"step": "plan"}, expected_version=0), 1)
        with self.assertRaises(RuntimeError):
            store.cas_write("job:1", {"step": "stale_agent"}, expected_version=0)


if __name__ == "__main__":
    unittest.main()
