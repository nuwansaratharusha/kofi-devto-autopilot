# Launch Playbook — Faultless Guardrails

Ready-to-paste, zero-hype technical launch templates. Keep replies concrete, stick to reproducible numbers, and skip marketing adjectives.

---

## 1. Show HN

**Title:**
`Show HN: Faultless Guardrails – Zero-dependency Python stdlib cost caps, AIMD 429s & WAL leases`

**URL:**
`https://github.com/nuwansaratharusha/faultless-guardrails`

**Author Top-Level Comment:**
```text
Hey HN — I extracted four small reliability primitives into a zero-dependency Python 3.11+ package (`faultless-guardrails`) after hitting the same four failure modes on single-node AI agents and webhook workers:

1. `TokenBudgetGuard`: SQLite WAL `BEGIN IMMEDIATE` atomic reservation + commit reconciliation for integer cents and tokens (so 24 concurrent threads racing a $2.00 cap allow 20 requests and block 76 with 0 overspend). Explicitly rejects `bool` because `isinstance(True, int)` in Python.
2. `AimdRateController`: Thread-safe TCP-style AIMD (`+1` on success, `×0.6` on HTTP 429 down to `min_limit=1`) using `threading.Condition`, avoiding `2^n` retry lockstep and ignoring false-positive `"429t"` budget errors.
3. `SqliteWalLease`: Single-node cron/job leases with TTL expiry and stale-worker takeover.
4. `verify_hmac_and_nonce`: Dual-key constant-time SHA-256 HMAC (`hmac.compare_digest`) + timestamp check evaluated before touching `webhook_nonces`, preventing unauthenticated callers from poisoning the replay table.

Runs under `python3 -I` with zero third-party packages (`dependencies = []`). On M1 (`Python 3.14.2`, `SQLite 3.50.4`), sequential WAL reserve+commit measures ~438 txns/sec and dual-key HMAC + nonce dedup measures ~978 req/sec.

Repo: https://github.com/nuwansaratharusha/faultless-guardrails
```

---

## 2. `r/LocalLLaMA`

**Title:**
`Zero-dependency Python stdlib guardrails to cap runaway agent tool loops and HTTP 429 storms without Redis`

**Body:**
```text
If you run local or API-backed agent loops on a single box and want hard dollar/token caps + 429 concurrency control without spinning up Redis, I open-sourced `faultless-guardrails` (MIT, Python 3.11+ stdlib only):

- `TokenBudgetGuard`: wraps tool/model calls in SQLite WAL `BEGIN IMMEDIATE` reservations before dispatch and reconciles actual tokens/cents afterward. Concurrent workers cannot race past your hard ceiling (`24 threads / 96 attempts against $2.00 cap -> 20 allowed, 76 blocked, 0c overspend`).
- `AimdRateController`: replaces blind `2^n` sleep retries with TCP AIMD (`+1` on clean calls, `×0.6` on `429`, `min_limit=1`).
- `SqliteWalLease`: prevents overlapping cron/scheduler runs and lets live workers take over expired leases if an OOM kill happens mid-run.

Source & benchmarks: https://github.com/nuwansaratharusha/faultless-guardrails
Happy to take critiques on the SQLite locking / AIMD edge cases.
```

---

## 3. `r/Python`

**Title:**
`Pure-stdlib Python 3.11+ concurrency guardrails: SQLite WAL BEGIN IMMEDIATE budgets, TCP-AIMD 429s, and constant-time HMAC nonces`

**Body:**
```text
Sharing a small zero-dependency library (`faultless-guardrails`, MIT) built purely on Python 3.11+ stdlib (`sqlite3`, `threading`, `hmac`, `hashlib`):

Key implementation details we wrote tests around:
1. Default `sqlite3` `BEGIN` is deferred — two connections reading first and then writing raise `SQLITE_BUSY` mid-transaction regardless of `busy_timeout`. Using `BEGIN IMMEDIATE` up front with `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=5000;` serializes reservations cleanly across threads and processes.
2. `isinstance(True, int)` is `True` in Python, so integer cent/token validators explicitly reject `bool`.
3. `verify_hmac_and_nonce` checks dual-key `hmac.compare_digest` signatures and timestamp tolerance *before* querying/inserting into `webhook_nonces`, and sets `expires_at = max(now, ts) + ttl` to prevent clock-skew replay gaps.

Tests run cleanly in isolated mode (`python3 -I -m unittest discover -s tests -v`).
Repo: https://github.com/nuwansaratharusha/faultless-guardrails
```

---

## 4. `awesome-mcp-servers` & `awesome-python` PR Descriptions

### `awesome-mcp-servers` List Entry & PR Body
- **Line to add:**
  ```markdown
  - [faultless-guardrails](https://github.com/nuwansaratharusha/faultless-guardrails) - Zero-dependency Python 3.11+ stdlib guardrails for MCP tool servers and agents (SQLite WAL cent/token caps, TCP-AIMD 429 control, cron leases, HMAC nonce dedup).
  ```
- **PR Description:**
  ```markdown
  Adds `faultless-guardrails` (MIT, pure Python 3.11+ stdlib, zero pip dependencies).

  Provides drop-in decorators and context managers to protect MCP tool servers and autonomous agent loops against runaway token spend (`TokenBudgetGuard` via SQLite WAL `BEGIN IMMEDIATE`), upstream `HTTP 429` retry storms (`AimdRateController`), overlapping cron runs (`SqliteWalLease`), and webhook replay attacks (`verify_hmac_and_nonce`).

  Verified with `python3 -I -m unittest discover -s tests -v` (13/13 unit & multi-threaded race tests passing).
  ```

### `awesome-python` List Entry & PR Body
- **Line to add:**
  ```markdown
  * [faultless-guardrails](https://github.com/nuwansaratharusha/faultless-guardrails) - Zero-dependency Python 3.11+ stdlib guardrails: SQLite WAL token/cent budget caps, TCP-AIMD 429 rate control, cron leases, and dual-key HMAC nonce replay protection.
  ```
- **PR Description:**
  ```markdown
  Adds `faultless-guardrails` (MIT License, Python >= 3.11, `dependencies = []`).

  - Pure stdlib implementation (`sqlite3` WAL, `threading.Condition`, `hmac.compare_digest`).
  - Tested in isolated `python3 -I` mode with single-thread, edge-case, and 12–24 thread concurrency tests.
  ```
