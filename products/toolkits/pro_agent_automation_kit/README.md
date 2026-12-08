# Production AI Agent & Zero-Cost Backend Reliability Starter Kit

**Python 3.11+ & Node.js 18+ • Zero Third-Party Dependencies • MIT Commercial License**  
Created by **Tharusha Nuwansara · Faultless AI** (`https://faultlessai.whop.site`)

---

## What's Inside This Kit

| File | Stack | Purpose |
| :--- | :--- | :--- |
| `faultless_gateway.py` | Python 3.11+ | Runnable AI Cost-Firewall Gateway + live `ThreadingHTTPServer` `/admin` Dashboard UI, SQLite WAL `BEGIN IMMEDIATE` cent/token hard caps (`402`), TCP-AIMD 429 limiter, dual-key HMAC + nonce dedup, DLQ replay, `--self-test` / `--port`, and 4 decorators (`@token_budget_guard`, `@aimd_breaker`, `@sqlite_cron_lease`, `@hmac_webhook_guard`). |
| `wal_queue.py` | Python 3.11+ | Transactional SQLite WAL job queue with atomic visibility leases, exponential backoff, and dead-letter CLI (`enqueue`, `stats`, `requeue-dlq`, `--demo`). |
| `llm_circuit_breaker.py` | Python 3.11+ | Multi-provider structured JSON validator, repair-prompt loop, hard token budget guard, and circuit breaker. |
| `webhook_hmac.py` | Python 3.11+ | Constant-time SHA-256 HMAC webhook signer/verifier with timestamp window + SQLite WAL replay-nonce guard. |
| `agent_guardrails.mjs` + `.d.ts` | Node 18+ / TS | Zero-dependency ES module + TypeScript types for `CircuitBreaker`, `extractStructuredJson`, and `verifyWebhookSignature`. |
| `sql/idempotent_ledger.sql` | SQLite / Postgres | Double-entry integer-cent financial ledger & webhook event deduplication schema. |
| `github_actions/*.yml` | GitHub Actions | 4 ready-to-drop CI/cron workflows (idempotent cron, SQLite state snapshot, polyglot guardrail CI, canary probe). |
| `CHEATSHEET_ARCHITECTURE.md` | Reference | Production invariants for WAL locking, LLM schema repair, HMAC replay defense, and double-entry accounting. |

---

## Verify Everything Locally in 5 Seconds

```bash
# Run Python unit + live HTTP /admin & decorator test suite
python3 -m unittest test_pro_kit -v

# Run isolated AI Cost-Firewall Gateway self-test
python3 faultless_gateway.py --self-test

# Start live Gateway & /admin UI at http://127.0.0.1:8090/admin
python3 faultless_gateway.py --port 8090

# Run Node.js zero-dependency guardrail test suite
node --test test_guardrails.mjs

# Run interactive SQLite WAL queue CLI demo
python3 wal_queue.py --demo
```

---

## License

Released under the **MIT License** (`LICENSE`) — unrestricted use in personal, client, SaaS, and commercial applications.
