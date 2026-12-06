# [Day 03/30] Constant-Time HMAC Webhook Verification & Integer-Cent Double-Entry SQL Ledgers in Python

**How to verify raw webhook bytes in constant time, block intra-window replay attacks with SQLite WAL nonces, and record zero-drift integer-cent journal postings.**

![Plate III — Glass-Domed Loggia Balance · Oil & Gouache · Faultless AI Collection](https://nuwansaratharusha.github.io/kofi-devto-autopilot/art_plates/day03.jpg)
*Plate III — Glass-Domed Loggia Balance · Oil & Gouache · Faultless AI Collection*

Welcome to **Day 03 of 30** in *30 Days of Zero-Cost Production Python & AI Reliability* (Idempotent Webhooks & Double-Entry Ledger Teardowns). Every code snippet in today's tutorial was executed inside an isolated `python3 -I` sandbox (`2` blocks verified in `91.08 ms` with `returncode == 0`).

- **Interactive Ordered Reader (`Days 01 → 30`):** [faultlessai.whop.site/article/constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f](https://faultlessai.whop.site/article/constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f)
- **Canonical Reference:** [https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f/](https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f/)

---

## Three Subtle Bugs Hiding in Typical Payment Webhook Handlers

Handling incoming `order.paid` or subscription webhooks from Stripe, Patreon, Gumroad, or Lemon Squeezy looks deceptively simple until real network retries and adversarial traffic hit your endpoint. Across dozens of production codebases, the same three vulnerabilities show up repeatedly:

1. **Verifying Re-Serialized JSON Instead of Raw Bytes:** Parsing the HTTP request body into a Python `dict` and calling `json.dumps(body)` before computing `HMAC-SHA256` alters whitespace and key ordering, breaking legitimate signatures—while comparing hex strings with `==` instead of `hmac.compare_digest` leaks timing side-channels.
2. **Relying Exclusively on a 5-Minute Timestamp Tolerance:** Checking `abs(now - timestamp) <= 300` stops yesterday's captured curl payload, but does *nothing* to stop an attacker—or an aggressive upstream retry proxy—from replaying the exact same valid signed request six times within that 300-second window.
3. **Storing Currency in `FLOAT` Columns With Mutable Balance Counters:** Updating `SET balance = balance + 13.29` in IEEE-754 floating point accumulates binary rounding drift (`13.29 * 3 = 39.870000000000005`) and leaves zero audit trail when a refund or processor fee adjustment arrives out of order.

In this Friday reliability teardown—*Defending payment webhooks against timing side-channels, 5-minute replay windows, and floating-point rounding drift.* (reference documentation: [Python 3 Standard Library Docs](https://docs.python.org/3/library/hmac.html))—we build and test a constant-time HMAC webhook ingester backed by atomic SQLite WAL replay-nonce deduplication and an immutable, integer-cent double-entry ledger.

## Security & Accounting Invariants

- **Timing Side-Channel & Body Mutation** — *Vulnerable Shortcut:* `computed_hex == header_hex` on re-serialized JSON · *Production Invariant:* Compute `HMAC-SHA256(secret, f"{ts}.{nonce}." + raw_bytes)` and compare via `hmac.compare_digest`
- **Intra-Window Replay (`< 300s`)** — *Vulnerable Shortcut:* Stateless timestamp check only · *Production Invariant:* Insert `nonce` into `webhook_nonces(nonce PRIMARY KEY)` inside the *same* `BEGIN IMMEDIATE` transaction as the ledger write
- **Floating-Point Drift** — *Vulnerable Shortcut:* `REAL` / `FLOAT` dollar columns · *Production Invariant:* Store strictly positive integer minor units (`amount_cents INTEGER CHECK (amount_cents > 0)`)
- **Unbalanced Mutations** — *Vulnerable Shortcut:* `UPDATE accounts SET balance = ...` · *Production Invariant:* Record immutable `DEBIT` and `CREDIT` postings per `tx_id` and assert `SUM(DEBIT) == SUM(CREDIT)`


Need a lightweight idempotent cron runner and HTTP retry guard to pair with your reconciliation jobs? Download the [Complete 21-Day Python & SQLite Reliability Code Pack ($6 · MIT License)](https://whop.com/checkout/plan_xZHuNiWiiXNuQ/?utm_source=devto&utm_medium=tutorial&utm_campaign=constant-time-hmac-webhook-verification-integer-&slug=constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f&sku=complete-18day-python-reliability-code-pack) to get started at zero cost.

## Runnable Constant-Time HMAC & Double-Entry Ledger Verification

The self-contained Python 3.11+ script below processes 24 signed `$14.00` (`1400` cents gross, `71` cents fee, `1329` cents net) order webhooks, fires 6 intra-window replay attacks, 1 tampered-amount signature attack, and 1 stale-timestamp attack, and verifies that total debits equal total credits down to the exact cent:

```python
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from pathlib import Path


def sign_event(secret: bytes, ts: int, nonce: str, raw_body: bytes) -> str:
    msg = f"{ts}.{nonce}.".encode("utf-8") + raw_body
    sig = hmac.new(secret, msg, hashlib.sha256).hexdigest()
    return f"t={ts},id={nonce},v1={sig}"


def open_ledger(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS webhook_nonces (
            nonce TEXT PRIMARY KEY,
            received_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS journal_entries (
            tx_id TEXT PRIMARY KEY,
            external_event_id TEXT NOT NULL UNIQUE,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS postings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_id TEXT NOT NULL REFERENCES journal_entries(tx_id),
            account TEXT NOT NULL,
            direction TEXT NOT NULL CHECK (direction IN ('DEBIT', 'CREDIT')),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0)
        );
        """
    )
    return conn


def ingest_payment_webhook(
    conn: sqlite3.Connection,
    secret: bytes,
    header: str,
    raw_body: bytes,
    now_ts: int,
    tolerance_sec: int = 300,
) -> str:
    kv = dict(part.split("=", 1) for part in header.split(",") if "=" in part)
    ts = int(kv["t"])
    nonce = kv["id"]
    provided_sig = kv["v1"]

    if abs(now_ts - ts) > tolerance_sec:
        return "rejected_stale_timestamp"

    expected_sig = hmac.new(secret, f"{ts}.{nonce}.".encode("utf-8") + raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_sig, provided_sig):
        return "rejected_bad_signature"

    event = json.loads(raw_body.decode("utf-8"))
    gross_cents = int(event["gross_cents"])
    fee_cents = int(event["fee_cents"])
    net_cents = gross_cents - fee_cents
    if net_cents <= 0 or (net_cents + fee_cents) != gross_cents:
        raise ValueError("Unbalanced integer-cent posting")

    conn.execute("BEGIN IMMEDIATE;")
    try:
        dup = conn.execute("SELECT 1 FROM webhook_nonces WHERE nonce = ?", (nonce,)).fetchone()
        if dup is not None:
            conn.execute("ROLLBACK;")
            return "rejected_replay_nonce"

        conn.execute("INSERT INTO webhook_nonces (nonce, received_at) VALUES (?, ?)", (nonce, now_ts))
        tx_id = f"tx_{nonce}"
        conn.execute(
            "INSERT INTO journal_entries (tx_id, external_event_id, created_at) VALUES (?, ?, ?)",
            (tx_id, event["event_id"], now_ts),
        )
        conn.executemany(
            "INSERT INTO postings (tx_id, account, direction, amount_cents) VALUES (?, ?, ?, ?)",
            [
                (tx_id, "cash_settlement", "DEBIT", net_cents),
                (tx_id, "processor_fees", "DEBIT", fee_cents),
                (tx_id, "digital_product_revenue", "CREDIT", gross_cents),
            ],
        )
        conn.execute("COMMIT;")
        return "posted"
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def run_ledger_verification() -> None:
    secret = b"whsec_production_grade_key_991"
    conn = open_ledger(Path("ledger_verify.db"))
    now_ts = 1_760_500_000
    t0 = time.perf_counter()

    outcomes = {"posted": 0, "rejected_replay_nonce": 0, "rejected_bad_signature": 0, "rejected_stale_timestamp": 0}
    for i in range(1, 25):
        body = json.dumps({"event_id": f"ord_{i}", "gross_cents": 1400, "fee_cents": 71}).encode("utf-8")
        hdr = sign_event(secret, now_ts - 5, f"nonce_{i}", body)
        outcomes[ingest_payment_webhook(conn, secret, hdr, body, now_ts)] += 1
        if i <= 6:
            outcomes[ingest_payment_webhook(conn, secret, hdr, body, now_ts + 2)] += 1

    tampered_hdr = sign_event(secret, now_ts - 2, "nonce_tamper", b'{"event_id":"x","gross_cents":1400,"fee_cents":0}')
    outcomes[ingest_payment_webhook(conn, secret, tampered_hdr, b'{"event_id":"x","gross_cents":9900,"fee_cents":0}', now_ts)] += 1

    stale_body = b'{"event_id":"stale_1","gross_cents":1400,"fee_cents":71}'
    stale_hdr = sign_event(secret, now_ts - 900, "nonce_stale", stale_body)
    outcomes[ingest_payment_webhook(conn, secret, stale_hdr, stale_body, now_ts)] += 1

    debits = conn.execute("SELECT SUM(amount_cents) FROM postings WHERE direction = 'DEBIT'").fetchone()[0]
    credits = conn.execute("SELECT SUM(amount_cents) FROM postings WHERE direction = 'CREDIT'").fetchone()[0]
    net_cash = conn.execute("SELECT SUM(amount_cents) FROM postings WHERE account = 'cash_settlement'").fetchone()[0]
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    summary = {
        **outcomes,
        "total_debits_cents": int(debits),
        "total_credits_cents": int(credits),
        "ledger_imbalance_cents": int(debits) - int(credits),
        "net_settlement_usd": round(int(net_cash) / 100.0, 2),
        "elapsed_ms": elapsed_ms,
    }
    Path("ledger_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    conn.close()


if __name__ == "__main__":
    run_ledger_verification()
```

Next, we run an independent assertion script over `ledger_report.json` to confirm zero ledger imbalance (`ledger_imbalance_cents == 0`) and `100%` rejection across all 8 simulated attacks:

```bash
python3 -I -c '
import json
d = json.load(open("ledger_report.json"))
assert d["ledger_imbalance_cents"] == 0, "Double-entry ledger out of balance!"
assert d["rejected_replay_nonce"] == 6 and d["rejected_bad_signature"] == 1 and d["rejected_stale_timestamp"] == 1
print(f"Verified zero-imbalance ledger (${d["net_settlement_usd"]} net across {d["posted"]} orders; 8 attacks blocked).")
'
```

## Real Captured Execution Output

Both blocks above ran inside a clean isolated sandbox prior to staging. Here is the exact stdout captured from the run:

<!-- EMPIRICAL_OUTPUT_START -->
```text
# Block 1 (python, exit=0, 55.3 ms)
{
  "posted": 24,
  "rejected_replay_nonce": 6,
  "rejected_bad_signature": 1,
  "rejected_stale_timestamp": 1,
  "total_debits_cents": 33600,
  "total_credits_cents": 33600,
  "ledger_imbalance_cents": 0,
  "net_settlement_usd": 318.96,
  "elapsed_ms": 3.96
}

# Block 2 (bash, exit=0, 35.7 ms)
Verified zero-imbalance ledger ($318.96 net across 24 orders; 8 attacks blocked).
```
<!-- EMPIRICAL_OUTPUT_END -->

## Why Atomic Nonce + Ledger Coupling Eliminates Race Conditions

Examine the transaction boundary inside `ingest_payment_webhook` above:

- **Single Atomic Commit (`BEGIN IMMEDIATE`):** Checking `webhook_nonces`, inserting the `journal_entries` header (`UNIQUE` on `external_event_id`), and writing all three `DEBIT`/`CREDIT` postings happen inside one atomic WAL write lock. If two identical webhooks arrive on parallel threads 50 microseconds apart, the second writer deterministically hits the `webhook_nonces` constraint and rolls back with `rejected_replay_nonce`—zero chance of double-crediting entitlements.
- **Exact Fee Visibility:** By splitting every `$14.00` order into `DEBIT cash_settlement (1329)`, `DEBIT processor_fees (71)`, and `CREDIT digital_product_revenue (1400)`, reconciling bank payouts at the end of the month is a single `SELECT SUM(amount_cents)` query with `0` cents of rounding discrepancy (`$318.96` net across 24 orders).
- **Bounded Nonce Table Growth:** Because timestamps older than `tolerance_sec` (`300s`) are rejected before touching SQLite, your `webhook_nonces` table only ever needs to retain rows from the last `2 * tolerance_sec` (10 minutes), keeping disk usage under a few kilobytes even at high volume.

### Handling Refunds, Chargebacks, and Multi-Gateway Payouts

When you later add a refund or dispute webhook handler (`charge.refunded`), never `DELETE` or `UPDATE` an existing row in `postings`. Instead, insert a new compensating `journal_entries` transaction whose postings reverse the original directions (`DEBIT digital_product_revenue`, `CREDIT cash_settlement`, and `CREDIT processor_fees` if the payment processor returns its fee). That immutable append-only discipline lets you reconstruct exact point-in-time account balances for any historical UTC timestamp, compare Patreon, Gumroad, or Lemon Squeezy settlement CSV exports line-by-line against `journal_entries.external_event_id`, and spot missing webhook deliveries in milliseconds using a single `LEFT JOIN` reconciliation query.

## Get the Full SQL Schema, Python/Node Guards & Queue Kit

To skip wiring boilerplate from scratch, grab the [Production AI Agent & Zero-Cost Backend Reliability Starter Kit ($14, MIT License)](https://whop.com/tharusha-nuwansara/production-ai-agent-zero-cost-backend-reliability-starter-kit/?utm_source=devto&utm_medium=tutorial&utm_campaign=constant-time-hmac-webhook-verification-integer-&slug=constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f&sku=production-agent-automation-kit)—it includes the portable SQLite/PostgreSQL `sql/idempotent_ledger.sql` schema with account-balance views, `webhook_hmac.py`, Node/TypeScript `verifyWebhookSignature` (`agent_guardrails.mjs`), the transactional SQLite WAL queue + dead-letter CLI, and 4 GitHub Actions blueprints.

---

*Verification & Disclosure: Published under the **Zero-Cost Production Reliability** column by **Tharusha Nuwansara**. Every Python and shell block above was executed and verified inside an isolated `python3 -I` sandbox (`returncode == 0`) prior to publication.*

---

## Download Today's Runnable Kits
1. **Free Starter Sample ($0+):** [Free Idempotent Cron & API Circuit-Breaker Mini-Kit](https://whop.com/checkout/plan_rNDWoO6bujfMk/?utm_source=patreon&utm_medium=public_post&utm_campaign=30d_day03&slug=constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f&sku=free-idempotent-cron-mini-kit)
2. **Complete 21-Day Python & SQLite Code Pack ($6 · Instant `.py` Suite):** [All Verified `.py` Primitives + Unit Tests + Curriculum Cheat Sheet](https://whop.com/checkout/plan_xZHuNiWiiXNuQ/?utm_source=patreon&utm_medium=public_post&utm_campaign=30d_day03&slug=constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f&sku=complete-18day-python-reliability-code-pack)
3. **Full 15-File Production Kit ($14 Shop / Paid Members):** [Production AI Agent & Backend Reliability Starter Kit](https://whop.com/tharusha-nuwansara/production-ai-agent-zero-cost-backend-reliability-starter-kit/?utm_source=patreon&utm_medium=tier_post&utm_campaign=30d_day03&slug=constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f&sku=production-agent-automation-kit)
   *(Paid Patreon members can also download `production-agent-automation-kit.zip` directly from today's member attachment post on [https://www.patreon.com/NuwansaraT](https://www.patreon.com/NuwansaraT)!)*

---

### 📚 Ordered 30 Days of Zero-Cost Production Python & AI Reliability Index (Days 01 → 22)
1. **Day 01/30:** [Zero-Dependency Python Circuit Breakers & Self-Repairing JSON Routers for Unreliable LLM APIs](https://www.patreon.com/NuwansaraT/posts/day-01-30-zero-177360095)
2. **Day 02/30:** [Replacing Redis Queue With a 180-Line Transactional SQLite WAL Job Broker & Dead-Letter CLI](https://faultlessai.whop.site/article/replacing-redis-queue-with-a-180-line-transactional-sqlite-wal-48c679)
3. **Day 03/30:** [Constant-Time HMAC Webhook Verification & Integer-Cent Double-Entry SQL Ledgers in Python](https://faultlessai.whop.site/article/constant-time-hmac-webhook-verification-integer-cent-double-entry-sql-cd295f)
4. **Day 04/30:** [Why Naive Exponential Backoff Causes Retry Storms (And Fixing HTTP 429 With Full Jitter in Pure Python)](https://faultlessai.whop.site/article/why-naive-exponential-backoff-causes-retry-storms-and-fixing-http-ee531e)
5. **Day 05/30:** [Eliminating Overlapping Cron Double-Execution With SQLite WAL Leases and Stale-Lock Takeover](https://faultlessai.whop.site/article/eliminating-overlapping-cron-double-execution-with-sqlite-wal-leases-and-b373d4)
6. **Day 06/30:** [Why Timestamp Windows Alone Fail Webhook Security (Atomic SQLite Nonce Deduplication Under Load)](https://faultlessai.whop.site/article/why-timestamp-windows-alone-fail-webhook-security-atomic-sqlite-nonce-64887a)
7. **Day 07/30:** [Enforcing Deterministic Token Ceilings and Multi-Provider Failover in Tool-Calling Loops](https://faultlessai.whop.site/article/enforcing-deterministic-token-ceilings-and-multi-provider-failover-in-tool-d368ec)
8. **Day 08/30:** [Poison-Pill Isolation: Designing Exponential NACK Backoff and Dead-Letter Replay in SQLite](https://faultlessai.whop.site/article/poison-pill-isolation-designing-exponential-nack-backoff-and-dead-letter-433b47)
9. **Day 09/30:** [Zero-Drift Payment Reconciliation: Auditing Payment Webhooks Against Immutable SQL Postings](https://faultlessai.whop.site/article/zero-drift-payment-reconciliation-auditing-payment-webhooks-against-immutable-sql-13a5a3)
10. **Day 10/30:** [Idle-Chunk Watchdogs & Partial JSON Recovery for Stalled SSE LLM Streams in Python](https://faultlessai.whop.site/article/idle-chunk-watchdogs-partial-json-recovery-for-stalled-sse-llm-e98e07)
11. **Day 11/30:** [Atomic Token-Bucket API Rate Limiting in SQLite WAL Without Redis Lua Scripts](https://faultlessai.whop.site/article/atomic-token-bucket-api-rate-limiting-in-sqlite-wal-without-0389ea)
12. **Day 12/30:** [Zero-Downtime Webhook Secret Rotation With Dual-Key Constant-Time HMAC Verification](https://faultlessai.whop.site/article/zero-downtime-webhook-secret-rotation-with-dual-key-constant-time-a7ff91)
13. **Day 13/30:** [Cutting P99 LLM & API Tail Latency With Speculative Hedged Requests and Token Caps](https://faultlessai.whop.site/article/cutting-p99-llm-api-tail-latency-with-speculative-hedged-requests-70da42)
14. **Day 14/30:** [Eliminating Dual-Write Split-Brain With a SQLite WAL Transactional Outbox Relay](https://faultlessai.whop.site/article/eliminating-dual-write-split-brain-with-a-sqlite-wal-transactional-d3fc42)
15. **Day 15/30:** [Modeling Two-Phase Payment Holds, Partial Captures, and Releases in Double-Entry SQL](https://www.patreon.com/NuwansaraT/posts/day-15-30-two-in-177354192)
16. **Day 16/30:** [Per-Tenant Bulkhead Semaphores: Stopping One Noisy API Key From Starving Worker Pools](https://faultlessai.whop.site/article/per-tenant-bulkhead-semaphores-stopping-one-noisy-api-key-from-f9b3b3)
17. **Day 17/30:** [What Happens When Scripts Farm Multi-Account AI Quotas (Pure Python Guardrails)](https://www.patreon.com/NuwansaraT/posts/what-happens-ai-177201825)
18. **Day 18/30:** [Zero Repeat AI Agent Regressions: Deterministic Shadow-Eval Scoring in Python](https://www.patreon.com/NuwansaraT/posts/day-18-30-zero-177336067)
19. **Day 19/30:** [What SQLite Actually Does When 10 AI Agents Write Shared State at Once](https://faultlessai.whop.site/article/what-sqlite-actually-does-when-10-ai-agents-write-shared-b58b3f)
20. **Day 20/30:** [Stopping HTTP 429 Retry Storms Across Parallel AI Workers With AIMD Control](https://faultlessai.whop.site/article/stopping-http-429-retry-storms-across-parallel-ai-workers-with-c281db)
21. **Day 21/30:** [How to Stop Hallucinated MCP Tool Calls From Escaping Your Python Sandbox](https://faultlessai.whop.site/article/how-to-stop-hallucinated-mcp-tool-calls-from-escaping-your-f327ce)
22. **Day 22/30:** [Running Multi-Step AI Agent Tool Pipelines Without Cyclic Deadlocks in Python](https://faultlessai.whop.site/article/running-multi-step-ai-agent-tool-pipelines-without-cyclic-deadlocks-c19e1b)
