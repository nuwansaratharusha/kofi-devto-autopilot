# Complete Python & SQLite Reliability Suite + AI Cost-Firewall Gateway (`Days 01 → 18`)

Zero-dependency **Python 3.11+ standard library** runnable AI Cost-Firewall Gateway (`faultless_gateway.py`), live `/admin` web dashboard, and reference implementations (`faultless_18day_pack.py`) from **Faultless AI** (*Founded by Tharusha Nuwansara* — `https://faultlessai.whop.site/`).

## Quick Verification (`0` Third-Party Packages Required)

```bash
# Run unit & live HTTP /admin + runaway cutoff test suite
python3 -m unittest test_18day_code_pack -v

# Run isolated Gateway end-to-end self-test
python3 faultless_gateway.py --self-test

# Launch live Cost-Firewall Gateway & /admin Dashboard UI on http://127.0.0.1:8090/admin
python3 faultless_gateway.py --port 8090
```

## Runnable AI Cost-Firewall Gateway (`faultless_gateway.py`)

- **HTTP Endpoints (`ThreadingHTTPServer`)**:
  - `GET /admin` — Live HTML dashboard showing API key budgets, blocked-loop savings, AIMD concurrency limit, WAL job queue, and dead-letter replay
  - `GET /api/metrics` & `GET /health` — Live JSON telemetry
  - `POST /v1/guard/check` & `POST /v1/guard/commit` — SQLite WAL `BEGIN IMMEDIATE` cent/token hard caps (`402` cutoff) + TCP-AIMD `HTTP 429` control
  - `POST /api/keys/cap` — Update per-API-key cent and token ceilings
  - `POST /v1/webhooks/ingest` — Dual-key constant-time SHA-256 HMAC verification (`401`) + atomic nonce deduplication (`409`)
  - `POST /api/replay-dead-letter` — Requeue failed jobs from dead-letter back into WAL execution
- **Drop-In Decorators**: `@token_budget_guard`, `@aimd_breaker`, `@sqlite_cron_lease`, `@hmac_webhook_guard` (backed by `GatewayState`).

## Ordered 18-Day Curriculum Map (`01 → 18`)

1. **Day 01** — Circuit Breakers & Self-Repairing JSON Routers
2. **Day 02** — Transactional SQLite WAL Job Broker & Dead-Letter CLI
3. **Day 03** — Constant-Time HMAC Webhooks & Double-Entry SQL Ledgers
4. **Day 04** — HTTP 429 Exponential Backoff With Full Jitter
5. **Day 05** — SQLite WAL Cron Leases & Stale-Lock Takeover
6. **Day 06** — Atomic SQLite Webhook Nonce Deduplication
7. **Day 07** — Deterministic Token Ceilings & Multi-Provider Failover
8. **Day 08** — Poison-Pill Isolation & Exponential NACK Backoff
9. **Day 09** — Zero-Drift Payment Webhook Reconciliation
10. **Day 10** — Idle-Chunk SSE Stream Watchdogs & Partial JSON Recovery
11. **Day 11** — Atomic SQLite Token-Bucket API Rate Limiting
12. **Day 12** — Zero-Downtime Dual-Key HMAC Secret Rotation (`verify_dual_key_hmac`)
13. **Day 13** — Speculative Hedged Requests for P99 Tail Latency
14. **Day 14** — SQLite WAL Transactional Outbox Relay
15. **Day 15** — Two-Phase Payment Holds, Partial Captures & Releases (`TwoPhaseEscrowLedger`)
16. **Day 16** — Per-Tenant Bulkhead Semaphores
17. **Day 17** — Multi-Account & Subnet AI Quota Abuse Guardrails (`QuotaAbuseGuard`)
18. **Day 18** — Deterministic Shadow-Eval Scoring (`score_shadow_candidate`)
