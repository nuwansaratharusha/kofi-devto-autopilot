# [Day 48/60] awa-pg 0.6.20: Pure Python Reliability Benchmark

**Benchmarking atomic BEGIN IMMEDIATE visibility leases, duplicate webhook suppression, and poison-pill dead-letter isolation on a single SQLite WAL file.**

![Plate XLVIII — Morning Canal Lock Equilibrium · Impasto Oil · Faultless AI Collection](https://nuwansaratharusha.github.io/kofi-devto-autopilot/art_plates/day48.jpg)
*Plate XLVIII — Morning Canal Lock Equilibrium · Impasto Oil · Faultless AI Collection*

Welcome to **Day 48 of 60** in *30 Days of Zero-Cost Production Python & AI Reliability* (Zero-Cost Backend, SQLite WAL Queues & Cron Automation). Every code snippet in today's tutorial was executed inside an isolated `python3 -I` sandbox (`2` blocks verified in `65.68 ms` with `returncode == 0`).

- **Interactive Ordered Reader (`Days 01 → 60`):** [faultlessai.whop.site/article/awa-pg-0-6-20-pure-python-reliability-benchmark-372482](https://faultlessai.whop.site/article/awa-pg-0-6-20-pure-python-reliability-benchmark-372482)
- **Canonical Reference:** [https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/awa-pg-0-6-20-pure-python-reliability-benchmark-372482/](https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/awa-pg-0-6-20-pure-python-reliability-benchmark-372482/)

---

## Why Most Small-to-Midsize Backends Do Not Need Redis Just to Queue Jobs

Spinning up an external Redis instance, Celery worker fleet, and broker health monitor before your service handles thousands of concurrent writes per second introduces three immediate operational taxes: extra monthly hosting bills, cross-network serialization timeouts, and split-brain state where a database row commits while the broker publish silently drops.

Modern SQLite running in **Write-Ahead Logging (`WAL`)** mode on local NVMe/APFS/ext4 storage easily sustains thousands of atomic transactions per second—*provided* you configure locking, visibility leases, and poison-pill quarantine correctly. When teams complain about `sqlite3.OperationalError: database is locked`, the root cause is almost always one of three mistakes:

1. Leaving SQLite in legacy rollback-journal mode instead of enabling `PRAGMA journal_mode=WAL;` and `PRAGMA busy_timeout=5000;`.
2. Opening an implicit deferred `SELECT` transaction and attempting an `UPDATE` halfway through, triggering an instant deadlock between two workers competing to upgrade from a shared read lock to a reserved write lock.
3. Retrying a malformed ("poison-pill") job forever at the head of the queue until healthy jobs starve behind it.

In this teardown—*Postgres-native background job queue — Python SDK with async/sync workers, transactional enqueue, and progress tracking. Install awa-pg ui* (technical reference: [PyPI Package Release](https://pypi.org/project/awa-pg/0.6.20/))—we write and benchmark a complete transactional SQLite WAL queue in pure Python 3.11+ that processes 400 burst events, suppresses duplicate retries atomically, and isolates a simulated crashing worker into a `dead_letter` state without losing a single healthy job.

## Four SQLite Invariants That Make Disk Queues Production-Safe

- **Duplicate Upstream Triggers** — *Broken Pattern:* Plain `INSERT` enqueues two copies of the same order webhook · *Atomic SQLite WAL Pattern:* Enforce `idempotency_key TEXT NOT NULL UNIQUE` with `INSERT OR IGNORE` inside `BEGIN IMMEDIATE`
- **Lock-Upgrade Deadlocks** — *Broken Pattern:* `SELECT` ready job first, then `UPDATE` status in Python's default transaction mode · *Atomic SQLite WAL Pattern:* Start every claim transaction with explicit `BEGIN IMMEDIATE` (`isolation_level=None`) so SQLite serializes writers cleanly via `busy_timeout`
- **Worker OOM / SIGKILL Mid-Job** — *Broken Pattern:* `DELETE FROM queue RETURNING *` permanently destroys in-flight work on crash · *Atomic SQLite WAL Pattern:* Set `status = 'leased'` with `lease_expires_at = now + lease_sec` so surviving workers reclaim expired leases automatically
- **Poison-Pill Infinite Loops** — *Broken Pattern:* Expired leases re-enter the queue indefinitely · *Atomic SQLite WAL Pattern:* Promote leased rows where `attempts >= max_attempts` straight to `dead_letter` before claiming the next ready item


For single-command cron jobs where you only need atomic window deduplication (`hourly` / `daily`) and HTTP backoff without a full queue table, download the [Runnable AI Cost-Firewall Gateway + 30-Day Python Suite ($3 w/ code YEAREND50 · 50% off $6 thru Dec 31 · MIT)](https://whop.com/checkout/plan_xZHuNiWiiXNuQ/?utm_source=devto&utm_medium=tutorial&utm_campaign=awa-pg-0-6-20-pure-python-reliability-benchmark-&slug=awa-pg-0-6-20-pure-python-reliability-benchmark-372482&sku=complete-18day-python-reliability-code-pack) and drop `idempotent_cron.py` directly into your scheduler.

## Runnable SQLite WAL Queue & Crash-Recovery Benchmark

The standalone script below initializes a fresh SQLite WAL database, enqueues 400 burst events (with every 5th event simulating a duplicate retry key), simulates a worker repeatedly crashing on `job_0` until its visibility lease expires 3 times, and measures end-to-end throughput:

```python
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path


def init_wal_queue(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS queue_jobs (
            job_id TEXT PRIMARY KEY,
            idempotency_key TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('queued', 'leased', 'completed', 'dead_letter')),
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            available_at REAL NOT NULL,
            lease_expires_at REAL
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_queue_ready ON queue_jobs(status, available_at);"
    )
    return conn


def enqueue_idempotent(conn: sqlite3.Connection, job_id: str, idem_key: str, payload: dict, now: float) -> bool:
    conn.execute("BEGIN IMMEDIATE;")
    try:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO queue_jobs (job_id, idempotency_key, payload, status, available_at)
            VALUES (?, ?, ?, 'queued', ?)
            """,
            (job_id, idem_key, json.dumps(payload), now),
        )
        conn.execute("COMMIT;")
        return cur.rowcount == 1
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def claim_next(conn: sqlite3.Connection, now: float, lease_sec: float = 15.0) -> sqlite3.Row | None:
    conn.execute("BEGIN IMMEDIATE;")
    try:
        conn.execute(
            """
            UPDATE queue_jobs
               SET status = 'dead_letter', lease_expires_at = NULL
             WHERE status = 'leased' AND lease_expires_at <= ? AND attempts >= max_attempts
            """,
            (now,),
        )
        row = conn.execute(
            """
            SELECT job_id FROM queue_jobs
             WHERE (status = 'queued' AND available_at <= ?)
                OR (status = 'leased' AND lease_expires_at <= ? AND attempts < max_attempts)
             ORDER BY available_at ASC
             LIMIT 1
            """,
            (now, now),
        ).fetchone()
        if row is None:
            conn.execute("COMMIT;")
            return None
        conn.execute(
            """
            UPDATE queue_jobs
               SET status = 'leased', attempts = attempts + 1, lease_expires_at = ?
             WHERE job_id = ?
            """,
            (now + lease_sec, row["job_id"]),
        )
        claimed = conn.execute("SELECT * FROM queue_jobs WHERE job_id = ?", (row["job_id"],)).fetchone()
        conn.execute("COMMIT;")
        return claimed
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def run_wal_benchmark() -> None:
    db_file = Path("wal_bench.db")
    conn = init_wal_queue(db_file)
    now = 1_760_000_000.0
    t0 = time.perf_counter()

    inserted = 0
    duplicates_suppressed = 0
    for i in range(400):
        idem = f"evt_{i - 1}" if i % 5 == 4 else f"evt_{i}"
        if enqueue_idempotent(conn, f"job_{i}", idem, {"seq": i}, now):
            inserted += 1
        else:
            duplicates_suppressed += 1

    completed = 0
    while True:
        leased = claim_next(conn, now, lease_sec=5.0)
        if leased is None:
            break
        if leased["job_id"] == "job_0":
            now += 6.0
            continue
        conn.execute("UPDATE queue_jobs SET status = 'completed', lease_expires_at = NULL WHERE job_id = ?", (leased["job_id"],))
        completed += 1

    dlq_count = int(conn.execute("SELECT COUNT(*) FROM queue_jobs WHERE status = 'dead_letter'").fetchone()[0])
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    throughput = round((inserted + completed) / max(0.001, elapsed_ms / 1000.0), 1)

    report = {
        "enqueued_unique": inserted,
        "duplicates_suppressed": duplicates_suppressed,
        "completed_cleanly": completed,
        "dead_letter_quarantined": dlq_count,
        "elapsed_ms": elapsed_ms,
        "ops_per_sec": throughput,
    }
    Path("wal_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    conn.close()


if __name__ == "__main__":
    run_wal_benchmark()
```

Now we verify strict conservation of jobs (`completed_cleanly + dead_letter_quarantined == enqueued_unique`) using an isolated assertion check:

```bash
python3 -I -c '
import json
r = json.load(open("wal_report.json"))
assert r["dead_letter_quarantined"] == 1, "Poison job was not isolated in dead_letter!"
assert r["completed_cleanly"] + r["dead_letter_quarantined"] == r["enqueued_unique"]
print(f"Verified SQLite WAL accounting: {r["completed_cleanly"]} completed + 1 DLQ = {r["enqueued_unique"]} unique jobs ({r["ops_per_sec"]} ops/sec).")
'
```

## Real Captured Execution Output

The benchmark and conservation check above were executed inside an isolated sandbox before this post was staged. Here is the exact captured output:

<!-- EMPIRICAL_OUTPUT_START -->
```text
# Block 1 (python, exit=0, 50.0 ms)
{
  "enqueued_unique": 320,
  "duplicates_suppressed": 80,
  "completed_cleanly": 319,
  "dead_letter_quarantined": 1,
  "elapsed_ms": 25.4,
  "ops_per_sec": 25157.5
}

# Block 2 (bash, exit=0, 15.7 ms)
Verified SQLite WAL accounting: 319 completed + 1 DLQ = 320 unique jobs (25157.5 ops/sec).
```
<!-- EMPIRICAL_OUTPUT_END -->

## Dissecting the Benchmark Results

Notice three concrete operational properties proven by the run above:

- **Zero Duplicate Side Effects:** Out of 400 incoming enqueue calls, all 80 duplicate `idempotency_key` retries were suppressed at the storage constraint layer before a worker ever woke up (`320` unique jobs enqueued).
- **Deterministic Crash Isolation:** When `job_0` simulated three consecutive worker crashes across visibility-timeout boundaries, the claim query promoted `job_0` to `dead_letter` on the fourth pass while completing all `319` healthy jobs without manual intervention.
- **Sub-50ms Batch Latency:** All 320 unique enqueues plus 322 atomic `BEGIN IMMEDIATE` lease claims and completions finished in tens of milliseconds on standard local storage (`ops_per_sec` in the thousands), leaving huge headroom for indie SaaS backends, webhook consumers, and scheduled AI pipelines.

### When You Should Migrate Beyond SQLite WAL

Engineering honesty matters: SQLite WAL requires a single host filesystem (attached NVMe, EBS, or Fly/Railway persistent volume) because WAL shared-memory (`-shm`) relies on OS-local mmap semantics. Do **not** mount a SQLite WAL file across NFS or SMB network shares. Once you need multi-region active-active writers across separate VMs, port the exact same `lease_expires_at` + `BEGIN` / `FOR UPDATE SKIP LOCKED` schema to PostgreSQL.

## Grab the Complete CLI, Dead-Letter Replayer & CI Workflows

If you want the full CLI wrapper (`enqueue`, `stats`, `requeue-dlq`), exponential NACK backoff, Python + Node/TypeScript LLM circuit breakers, HMAC webhook replay guards, and 4 GitHub Actions YAML workflows ready to ship, pick up the [Production AI Agent & Zero-Cost Backend Reliability Starter Kit ($14, MIT License)](https://whop.com/tharusha-nuwansara/production-ai-agent-zero-cost-backend-reliability-starter-kit/?utm_source=devto&utm_medium=tutorial&utm_campaign=awa-pg-0-6-20-pure-python-reliability-benchmark-&slug=awa-pg-0-6-20-pure-python-reliability-benchmark-372482&sku=production-agent-automation-kit).

---

*Verification & Disclosure: Published under the **Zero-Cost Production Reliability** column by **Tharusha Nuwansara**. Every Python and shell block above was executed and verified inside an isolated `python3 -I` sandbox (`returncode == 0`) prior to publication.*

---

## Download Today's Runnable Kits
1. **Free Starter Sample ($0+):** [Free Idempotent Cron & API Circuit-Breaker Mini-Kit](https://whop.com/checkout/plan_rNDWoO6bujfMk/?utm_source=patreon&utm_medium=public_post&utm_campaign=30d_day48&slug=awa-pg-0-6-20-pure-python-reliability-benchmark-372482&sku=free-idempotent-cron-mini-kit)
2. **Complete 21-Day Python & SQLite Code Pack ($6 · Instant `.py` Suite):** [All Verified `.py` Primitives + Unit Tests + Curriculum Cheat Sheet](https://whop.com/checkout/plan_xZHuNiWiiXNuQ/?utm_source=patreon&utm_medium=public_post&utm_campaign=30d_day48&slug=awa-pg-0-6-20-pure-python-reliability-benchmark-372482&sku=complete-18day-python-reliability-code-pack)
3. **Full 15-File Production Kit ($14 Shop / Paid Members):** [Production AI Agent & Backend Reliability Starter Kit](https://whop.com/tharusha-nuwansara/production-ai-agent-zero-cost-backend-reliability-starter-kit/?utm_source=patreon&utm_medium=tier_post&utm_campaign=30d_day48&slug=awa-pg-0-6-20-pure-python-reliability-benchmark-372482&sku=production-agent-automation-kit)
   *(Paid Patreon members can also download `production-agent-automation-kit.zip` directly from today's member attachment post on [https://www.patreon.com/NuwansaraT](https://www.patreon.com/NuwansaraT)!)*

---

### 📚 Ordered 30 Days of Zero-Cost Production Python & AI Reliability Index (Days 01 → 48)
1. **Day 01/30:** [Zero-Dependency Python Circuit Breakers & Self-Repairing JSON Routers for Unreliable LLM APIs](https://www.patreon.com/posts/177360095?collection=2536008)
2. **Day 02/30:** [Replacing Redis Queue With a 180-Line Transactional SQLite WAL Job Broker & Dead-Letter CLI](https://www.patreon.com/posts/177408204?collection=2536008)
3. **Day 03/30:** [Constant-Time HMAC Webhook Verification & Integer-Cent Double-Entry SQL Ledgers in Python](https://www.patreon.com/posts/177408324?collection=2536008)
4. **Day 04/30:** [Why Naive Exponential Backoff Causes Retry Storms (And Fixing HTTP 429 With Full Jitter in Pure Python)](https://www.patreon.com/posts/177408356?collection=2536008)
5. **Day 05/30:** [Eliminating Overlapping Cron Double-Execution With SQLite WAL Leases and Stale-Lock Takeover](https://www.patreon.com/posts/177408391?collection=2536008)
6. **Day 06/30:** [Why Timestamp Windows Alone Fail Webhook Security (Atomic SQLite Nonce Deduplication Under Load)](https://www.patreon.com/posts/177408448?collection=2536008)
7. **Day 07/30:** [Enforcing Deterministic Token Ceilings and Multi-Provider Failover in Tool-Calling Loops](https://www.patreon.com/posts/177408464?collection=2536008)
8. **Day 08/30:** [How One Poison-Pill Job Crashes Background Workers (Exponential NACK & Dead-Letter Replay in SQLite)](https://www.patreon.com/posts/177408479?collection=2536008)
9. **Day 09/30:** [Why Payment Webhook Balances Quietly Drift in Production (Zero-Drift SQL Reconciliation in Python)](https://www.patreon.com/posts/177408503?collection=2536008)
10. **Day 10/30:** [Why LLM SSE Streams Hang Forever in Production (Idle-Chunk Watchdogs & Partial JSON Recovery in Python)](https://www.patreon.com/posts/177408519?collection=2536008)
11. **Day 11/30:** [Atomic Token-Bucket API Rate Limiting in SQLite WAL Without Redis Lua Scripts](https://www.patreon.com/posts/177408548?collection=2536008)
12. **Day 12/30:** [Zero-Downtime Webhook Secret Rotation With Dual-Key Constant-Time HMAC Verification](https://www.patreon.com/posts/177408595?collection=2536008)
13. **Day 13/30:** [Cutting P99 LLM & API Tail Latency With Speculative Hedged Requests and Token Caps](https://www.patreon.com/posts/177408618?collection=2536008)
14. **Day 14/30:** [Eliminating Dual-Write Split-Brain With a SQLite WAL Transactional Outbox Relay](https://www.patreon.com/posts/177408636?collection=2536008)
15. **Day 15/30:** [Modeling Two-Phase Payment Holds, Partial Captures, and Releases in Double-Entry SQL](https://www.patreon.com/posts/177354192?collection=2536008)
16. **Day 16/30:** [Per-Tenant Bulkhead Semaphores: Stopping One Noisy API Key From Starving Worker Pools](https://www.patreon.com/posts/177408727?collection=2536008)
17. **Day 17/30:** [What Happens When Scripts Farm Multi-Account AI Quotas (Pure Python Guardrails)](https://www.patreon.com/posts/177201825?collection=2536008)
18. **Day 18/30:** [Zero Repeat AI Agent Regressions: Deterministic Shadow-Eval Scoring in Python](https://www.patreon.com/posts/177336067?collection=2536008)
19. **Day 19/30:** [What SQLite Actually Does When 10 AI Agents Write Shared State at Once](https://www.patreon.com/posts/177408835?collection=2536008)
20. **Day 20/30:** [Stopping HTTP 429 Retry Storms Across Parallel AI Workers With AIMD Control](https://www.patreon.com/posts/177408859?collection=2536008)
21. **Day 21/30:** [How to Stop Hallucinated MCP Tool Calls From Escaping Your Python Sandbox](https://www.patreon.com/posts/177408879?collection=2536008)
22. **Day 22/30:** [Running Multi-Step AI Agent Tool Pipelines Without Cyclic Deadlocks in Python](https://www.patreon.com/posts/177408895?collection=2536008)
23. **Day 23/30:** [Zero-Downtime SQLite WAL Hot Snapshots With sqlite3.backup and PRAGMA quick_check](https://www.patreon.com/posts/177410007?collection=2536008)
24. **Day 24/30:** [Zero-Penny-Lost Revenue Splits: Largest-Remainder Integer-Cent Allocation in Python](https://www.patreon.com/posts/177440562?collection=2536008)
25. **Day 25/30:** [Content-Addressed SQLite WAL Caching for Deterministic Tool & Embedding Deduplication](https://www.patreon.com/posts/177440728?collection=2536008)
26. **Day 26/30:** [How We Replaced a $99/mo Search Service With 140 Lines of SQLite FTS5 and BM25](https://www.patreon.com/NuwansaraT/posts/day-26-30-paid-177482117)
27. **Day 27/30:** [One Leaky MCP Tool Subprocess Can Freeze Your AI Agent: Hardening Stdio JSON-RPC in Python](https://www.patreon.com/NuwansaraT/posts/day-27-30-mcp-in-177490476)
28. **Day 28/30:** [Why SQLite Telemetry Logs Quietly Fill Production Disks (Capping Storage in 120 Lines of Python)](https://www.patreon.com/NuwansaraT/posts/day-28-30-disk-177513717)
29. **Day 29/30:** [One Unprotected AI Endpoint Can Drain Your API Budget Overnight: Per-Key Token Ceilings and AIMD Rate Control in Python](https://www.patreon.com/NuwansaraT/posts/day-29-30-one-ai-177513841)
30. **Day 30/30:** [Running Multi-Step AI Workflows in SQLite Without Long Write Locks (Optimistic Compare-And-Swap Sagas)](https://www.patreon.com/NuwansaraT/posts/day-30-30-multi-177567494)
31. **Day 31/60:** [Tamper-Evident SHA-256 Hash-Chained Audit Logs in Double-Entry SQLite Ledgers](https://faultlessai.whop.site/article/tamper-evident-sha-256-hash-chained-audit-logs-in-double-06f1c7)
32. **Day 32/60:** [MCP stdio JSON-RPC Sandboxing and Tool-Call Guardrails in Pure Python](https://faultlessai.whop.site/article/mcp-stdio-json-rpc-sandboxing-and-tool-call-guardrails-in-665f39)
33. **Day 33/60:** [Preventing Multi-Gigabyte SQLite WAL File Bloat With Passive & Truncate Checkpoint Guards](https://faultlessai.whop.site/article/preventing-multi-gigabyte-sqlite-wal-file-bloat-with-passive-truncate-f008b5)
34. **Day 34/60:** [Stateless Offline Digital Product License Verification With Canonical Signed Claims](https://faultlessai.whop.site/article/stateless-offline-digital-product-license-verification-with-canonical-signed-claims-df18b0)
35. **Day 35/60:** [Idle-Chunk SSE Streaming Watchdogs and Partial JSON Recovery for LLM Routers](https://faultlessai.whop.site/article/idle-chunk-sse-streaming-watchdogs-and-partial-json-recovery-for-0c388c)
36. **Day 36/60:** [Concurrent Multi-Agent Writes in SQLite WAL Without Database Locked Errors](https://faultlessai.whop.site/article/concurrent-multi-agent-writes-in-sqlite-wal-without-database-locked-c7d23b)
37. **Day 37/60:** [Handling Out-of-Order Payment Webhooks With Monotonic Event-Rank State Guards](https://faultlessai.whop.site/article/handling-out-of-order-payment-webhooks-with-monotonic-event-rank-23179a)
38. **Day 38/60:** [Adaptive AIMD Concurrency Control for Upstream HTTP 429 LLM Rate Quotas](https://faultlessai.whop.site/article/adaptive-aimd-concurrency-control-for-upstream-http-429-llm-rate-de2de2)
39. **Day 39/60:** [Local Hybrid Search With SQLite FTS5 BM25 Triggers for Zero-Cost AI Agents](https://faultlessai.whop.site/article/local-hybrid-search-with-sqlite-fts5-bm25-triggers-for-zero-0b2caf)
40. **Day 40/60:** [Multi-Currency USD-to-LKR Payout Accounting Without Cross-Currency Ledger Drift](https://faultlessai.whop.site/article/multi-currency-usd-to-lkr-payout-accounting-without-cross-currency-118156)
41. **Day 41/60:** [I built a VS Code extension to replace paid AI coding agents by exploiting free chatbots 😈](https://faultlessai.whop.site/article/i-built-a-vs-code-extension-to-replace-paid-ai-7a795c)
42. **Day 42/60:** [Replacing Paid Vector Databases With Pure SQLite FTS5 BM25 for Local AI Agents](https://faultlessai.whop.site/article/replacing-paid-vector-databases-with-pure-sqlite-fts5-bm25-for-8c3057)
43. **Day 43/60:** [Blocking Multi-Account Sybil API Abuse and Subnet Quota Drain in Python](https://faultlessai.whop.site/article/blocking-multi-account-sybil-api-abuse-and-subnet-quota-drain-b65ceb)
44. **Day 44/60:** [Why Stalled LLM Streams Hang Workers for 120s (Monotonic Watchdog Fix in Python)](https://faultlessai.whop.site/article/why-stalled-llm-streams-hang-workers-for-120s-monotonic-watchdog-503ea5)
45. **Day 45/60:** [Supernova: Scaling Vector Search Evaluation to 10 Billion Vectors](https://faultlessai.whop.site/article/supernova-scaling-vector-search-evaluation-to-10-billion-vectors-a217ab)
46. **Day 46/60:** [Zero-Downtime Webhook Secret Rotation With Dual-Key Constant-Time HMAC Guards](https://faultlessai.whop.site/article/zero-downtime-webhook-secret-rotation-with-dual-key-constant-time-1210a2)
47. **Day 47/60:** [My AI agent said it cleared two queues. It never made the call](https://faultlessai.whop.site/article/my-ai-agent-said-it-cleared-two-queues-it-never-9e5f92)
48. **Day 48/60:** [awa-pg 0.6.20: Pure Python Reliability Benchmark](https://faultlessai.whop.site/article/awa-pg-0-6-20-pure-python-reliability-benchmark-372482)
