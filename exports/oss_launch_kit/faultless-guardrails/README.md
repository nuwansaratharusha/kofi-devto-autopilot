# Faultless Guardrails

Zero-dependency Python 3.11+ standard-library guardrails for production AI agents, tool servers, and webhook-driven workers.

Built to stop four common single-node failures without Redis, Docker, or external pip dependencies:

1. **Runaway agent loops (`TokenBudgetGuard`)** — Atomic SQLite WAL `BEGIN IMMEDIATE` reservation and reconciliation of integer cents and tokens (`bool` rejected).
2. **`HTTP 429` retry storms (`AimdRateController`)** — Thread-safe TCP-style Additive Increase / Multiplicative Decrease (`+1` on healthy calls, `×0.6` on `429`, `min_limit=1`).
3. **Overlapping cron double-runs (`SqliteWalLease`)** — Atomic SQLite WAL leases with TTL expiry, stale-worker takeover, renewal, and owner-scoped release.
4. **Webhook replay & secret rotation gaps (`verify_hmac_and_nonce`)** — Dual-key constant-time SHA-256 HMAC (`hmac.compare_digest`) validated **before** atomic SQLite nonce deduplication.

## Install

Zero runtime dependencies (`dependencies = []`, Python 3.11+ stdlib only):

```bash
pip install faultless-guardrails
```

Or install directly from source (works in offline/isolated environments):

```bash
pip install -e . --no-build-isolation
```

## Quickstart

### 1. Atomic Token & Cent Hard Cap (`TokenBudgetGuard`)

```python
from faultless_guardrails import BudgetExceededError, TokenBudgetGuard

guard = TokenBudgetGuard("guardrails.db", default_cap_cents=200, default_cap_tokens=100_000)
guard.set_cap("prod_agent", cap_cents=200, cap_tokens=50_000)

@guard.protect(
    key="prod_agent",
    estimated_tokens=1_500,
    estimated_cents=10,
    usage_extractor=lambda resp: (resp["tokens"], resp["cents"]),
)
def call_model(prompt: str) -> dict[str, int]:
    return {"tokens": 420, "cents": 3}

try:
    call_model("summarize logs")
except BudgetExceededError as exc:
    print(f"Blocked (HTTP {exc.status_code}): {exc.remaining_cents}c left")
```

### 2. TCP-AIMD `HTTP 429` Concurrency Control (`AimdRateController`)

```python
from faultless_guardrails import AimdRateController, AimdThrottledError

aimd = AimdRateController(initial_limit=8, min_limit=1, max_limit=32, backoff_factor=0.6)

@aimd.limit_calls(blocking=True, timeout=2.0)
def invoke_llm() -> str:
    # Raises on HTTP 429 -> limit shrinks by *0.6 (floor=1).
    # Succeeds -> limit grows by +1 up to max_limit.
    return "ok"
```

### 3. Cron Lease & Stale Takeover (`SqliteWalLease`)

```python
from faultless_guardrails import SqliteWalLease

leases = SqliteWalLease("guardrails.db")

@leases.cron_lock("daily_digest", ttl_seconds=120.0, on_locked="skip")
def run_digest() -> str:
    return "dispatched"
```

### 4. Dual-Key HMAC + Atomic Nonce Replay Guard (`verify_hmac_and_nonce`)

```python
from faultless_guardrails import SqliteNonceStore, sign_webhook, verify_hmac_and_nonce

store = SqliteNonceStore("guardrails.db")
payload = b'{"event":"payment.succeeded","cents":600}'
header = sign_webhook("new_secret", payload, nonce="evt_101")

result = verify_hmac_and_nonce(
    payload,
    header,
    active_secret="new_secret",
    previous_secret="old_secret",
    db_path=store,
    tolerance_seconds=300,
)
assert result["verified"] is True
```

## Reproducible Local Benchmark

Measured directly on `Python 3.14.2 | SQLite 3.50.4 | arm64` using isolated `python3 -I` mode:

```bash
python3 -I - <<'PY'
import platform, sqlite3, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, ".")
from faultless_guardrails import (
    AimdRateController,
    BudgetExceededError,
    SqliteNonceStore,
    TokenBudgetGuard,
    sign_webhook,
    verify_hmac_and_nonce,
)

def main() -> None:
    print(f"Python {platform.python_version()} | SQLite {sqlite3.sqlite_version} | {platform.machine()}")
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "bench.db"
        guard = TokenBudgetGuard(db)
        guard.set_cap("bench", cap_cents=500_000, cap_tokens=50_000_000)
        t0 = time.perf_counter()
        for _ in range(500):
            with guard.track("bench", estimated_tokens=100, estimated_cents=1):
                pass
        dt_seq = time.perf_counter() - t0
        print(f"Sequential WAL reserve+commit: 500 txns in {dt_seq*1000:.1f}ms ({500/dt_seq:.0f} txns/sec)")

        guard.set_cap("race", cap_cents=200, cap_tokens=20_000)
        barrier = threading.Barrier(24)
        lock = threading.Lock()
        ok = blocked = 0
        t1 = time.perf_counter()

        def w():
            nonlocal ok, blocked
            barrier.wait()
            for _ in range(4):
                try:
                    with guard.track("race", estimated_tokens=100, estimated_cents=10):
                        pass
                    with lock:
                        ok += 1
                except BudgetExceededError:
                    with lock:
                        blocked += 1

        ts = [threading.Thread(target=w) for _ in range(24)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        dt_mt = time.perf_counter() - t1
        st = guard.status("race")
        print(
            f"24-thread race (96 attempts, $2.00 cap): allowed={ok}, blocked={blocked}, "
            f"spent={st['spent_cents']}c, saved={st['saved_cents']}c in {dt_mt*1000:.1f}ms"
        )
        guard.close()

        ctrl = AimdRateController(initial_limit=16, min_limit=1, max_limit=32)
        t2 = time.perf_counter()
        for i in range(60):
            with ctrl.slot():
                pass
            if i in (5, 6, 7):
                ctrl.record_throttle()
        dt_aimd = time.perf_counter() - t2
        print(f"60-call AIMD slot+backoff: final_limit={ctrl.limit}, stats={ctrl.stats()} in {dt_aimd*1000:.2f}ms")

        payload = b'{"event":"invoice.paid","cents":600}'
        store = SqliteNonceStore(Path(tmp) / "nonces.db")
        t3 = time.perf_counter()
        for i in range(200):
            hdr = sign_webhook("sec_live", payload, nonce=f"evt_{i}")
            verify_hmac_and_nonce(payload, hdr, active_secret="sec_live", db_path=store)
        dt_hmac = time.perf_counter() - t3
        store.close()
        print(f"Dual-key HMAC + SQLite WAL nonce dedup: 200 webhooks in {dt_hmac*1000:.1f}ms ({200/dt_hmac:.0f} req/sec)")


main()
PY
```

Observed output on this host:

```text
Python 3.14.2 | SQLite 3.50.4 | arm64
Sequential WAL reserve+commit: 500 txns in 1200.7ms (416 txns/sec)
24-thread race (96 attempts, $2.00 cap): allowed=20, blocked=76, spent=200c, saved=760c in 107.7ms
60-call AIMD slot+backoff: final_limit=32, stats={'scope': 'global', 'limit': 32, 'raw_limit': 32.0, 'in_flight': 0, 'min_limit': 1, 'max_limit': 32, 'healthy_count': 60, 'throttled_count': 3, 'rejected_count': 0} in 0.12ms
Dual-key HMAC + SQLite WAL nonce dedup: 200 webhooks in 182.0ms (1099 req/sec)
```

## Tests

```bash
python3 -I -m unittest discover -s tests -v
```

## Free OSS Core vs. Runnable Cost-Firewall Gateway

| Capability | `faultless-guardrails` (MIT OSS) | Gateway Suite (`faultless_gateway.py` + `/admin` UI) |
| :--- | :---: | :---: |
| `TokenBudgetGuard`, `AimdRateController`, `SqliteWalLease`, `verify_hmac_and_nonce` | Included | Included |
| Drop-in HTTP Server (`python3 faultless_gateway.py --port 8090`) | — | Included |
| Live `/admin` Web Dashboard, `/v1/metrics` & Multi-Key Controls | — | Included |
| SQLite WAL Dead-Letter Queue (DLQ) & Safe Replay Endpoints | — | Included |
| Complete 30+ Day Verified `.py` Reliability Suite & Unit Tests | — | Included |

- **Download the Gateway Suite (MIT):** <https://whop.com/checkout/plan_xZHuNiWiiXNuQ/> — use code **`YEAREND50`** for **50% off (\$3 instead of \$6)** through Dec 31, 2026 (first 25 builders).

## Links

- Source Repository: <https://github.com/nuwansaratharusha/faultless-guardrails>
- Full Gateway & Interactive Reader: <https://faultlessai.whop.site/>
- Production Reliability Consulting: <https://zipsolutions.lk>
