# Free Idempotent Cron & API Circuit-Breaker Mini-Kit

**Python 3.11+ • Zero Third-Party Dependencies • MIT Licensed**  
Created by **Tharusha Nuwansara · Faultless AI** (`https://faultlessai.whop.site`)

---

## Why This Exists

Overlapping cron schedules (`crontab`, GitHub Actions `schedule`, systemd timers, container restarts) routinely double-charge webhooks or hammer rate-limited APIs during transient `429`/`503` spikes. You should not need a Redis cluster or Celery broker just to run a deterministic scheduled script safely.

This mini-kit gives you two single-file, stdlib-only building blocks:

1. **`idempotent_cron.py`** — Atomic SQLite WAL execution lease (`BEGIN IMMEDIATE`) with deterministic window keys (`minutely`, `hourly`, `daily`) and automatic stale-lease takeover if a previous worker OOM-killed mid-flight.
2. **`api_guard.py`** — Bounded HTTP retry client with `Retry-After` header parsing, full-jitter exponential backoff, and a `CLOSED -> OPEN -> HALF_OPEN` circuit breaker.

---

## 30-Second Quickstart

```bash
# 1. Run the deterministic unit test suite
python3 -m unittest discover -v

# 2. Run both interactive demos
python3 idempotent_cron.py --demo
python3 api_guard.py --demo
```

## Drop-In Usage

```python
from api_guard import GuardedHttpClient
from idempotent_cron import IdempotentCronRunner, compute_window_key

runner = IdempotentCronRunner("./state/cron.db", lease_seconds=300)
http = GuardedHttpClient(max_attempts=3)

def sync_orders() -> dict:
    resp = http.request("GET", "https://httpbin.org/json")
    return {"status": resp.status}

outcome = runner.run_once(
    job_name="hourly-order-sync",
    execution_key=compute_window_key("hourly-order-sync", cadence="hourly"),
    fn=sync_orders,
)
print(outcome)
```

---

## Unlock All 21 Zero-Dependency Python & SQLite Reliability Primitives

| Tier | Modules Included | License & Price |
| :--- | :--- | :--- |
| **This Free Mini-Kit (`$0`)** | `idempotent_cron.py`, `api_guard.py` (`2` core modules) | MIT · Free |
| **[Complete 21-Day Python & SQLite Code Pack (`$6`)](https://whop.com/checkout/plan_xZHuNiWiiXNuQ/?utm_source=free_kit_readme&utm_medium=upsell&sku=complete-18day-python-reliability-code-pack)** | Adds `MultiAgentSQLiteStateStore` (CAS), `AIMDConcurrencyLimiter`, `validate_mcp_tool_args` (MCP sandbox), `QuotaAbuseGuard`, `TwoPhaseEscrowLedger`, `score_shadow_candidate`, `verify_dual_key_hmac` + full `unittest` suite | MIT · **$6 one-time** |
| **[Pro AI Agent & Backend Starter Kit (`$14`)](https://whop.com/tharusha-nuwansara/production-ai-agent-zero-cost-backend-reliability-starter-kit/?utm_source=free_kit_readme&utm_medium=upsell&sku=production-agent-automation-kit)** | Full 16-file polyglot suite: SQLite WAL Job Queue + Dead-Letter CLI (`wal_queue.py`), Python + Node/TypeScript (`agent_guardrails.mjs` & `.d.ts`) routers, double-entry SQL schema, and 4 GitHub Actions workflows | MIT · **$14 one-time** |
