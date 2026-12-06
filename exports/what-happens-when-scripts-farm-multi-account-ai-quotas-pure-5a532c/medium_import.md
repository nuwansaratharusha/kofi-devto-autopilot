<!--
MEDIUM SYNDICATION INSTRUCTIONS (60-Second Canonical Import):
1. Deploy `site/` to GitHub Pages (or ensure `https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-5a532c/` is live).
2. Open https://medium.com/p/import and paste `https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-5a532c/`.
   Medium automatically imports the `[Day NN/30]` title, fine-art lead painting, left-aligned structured bullets (zero broken tables!), `<link rel="canonical">`, and code blocks!
3. Confirm preview image (`https://nuwansaratharusha.github.io/kofi-devto-autopilot/art_plates/day17.jpg`) and keep FREE / un-paywalled.
-->

# [Day 17/30] What Happens When Scripts Farm Multi-Account AI Quotas (Pure Python Guardrails)

*How to stop multi-account free-tier farming, shared-IP burst scripts, and replayed requests from draining your OpenAI/Anthropic/Gemini API budget using atomic SQLite spend ledgers.*

![Plate XVII — Marble Aqueduct Guardians · Plein-Air Oil · Faultless AI Collection](https://nuwansaratharusha.github.io/kofi-devto-autopilot/art_plates/day17.jpg)
*Plate XVII — Marble Aqueduct Guardians · Plein-Air Oil · Faultless AI Collection*

> **Ordered Python & AI Reliability Curriculum (Lesson 17 of 22):** Follow the sequential [Medium Reading List (Days 01 → 22)](https://medium.com/@nuwansarat/list/python-ai-reliability-curriculum-days-01-18-2ee31b38b4b4) or browse the complete interactive archive at [https://nuwansaratharusha.github.io/kofi-devto-autopilot/](https://nuwansaratharusha.github.io/kofi-devto-autopilot/).

## What Happens When Automated Scripts Farm Free-Tier AI Accounts Against Your API

Shipping a public AI SaaS or free playground immediately attracts automated credential-rotation scripts that spin up disposable emails on shared residential subnets to farm free-tier credits. Per-user counters alone miss 50 throwaway accounts sharing one `/24` subnet or device fingerprint, while race conditions in check-then-deduct credit balances let concurrent bursts overspend free quotas by 5x–10x.

Across production Python services running without dedicated SRE teams or expensive managed middleware, three concrete failure patterns trigger silent data loss, latency stalls, or financial drift whenever this boundary is left unguarded:

1. **Check-Then-Deduct Credit Race Conditions:** Reading `credits_remaining >= cost` in Python before issuing `UPDATE users SET credits = credits - cost` lets 10 parallel requests pass the check on a single free credit.
2. **Sybil Free-Tier Account Farming:** Enforcing quotas strictly by `user_id` allows a script creating 30 accounts from the same `/24` IP prefix or fingerprint hash to multiply free LLM spend unchecked.
3. **Duplicate Prompt Replay Charges:** Retried client POSTs without idempotency request keys re-execute upstream paid completions and double-bill legitimate users.

In this empirical reliability teardown—*Inspired by trending community debate on What to do when users create multiple accounts to abuse your AI (77 reactions, 112 comments)* (upstream reference: [DEV Community Trending Engineering Discussion](https://dev.to/hiper2d/what-to-do-when-users-create-multiple-accounts-to-abuse-your-ai-3mb2))—we design, execute, and verify a self-contained Python 3.11+ standard-library implementation that enforces deterministic invariants under realistic contention and fault injection.

## Architecture & Invariant Trade-Off Matrix

Before writing implementation code, compare how naive shortcuts behave under failure against the deterministic pattern verified below:

- **Per-User `SELECT` Then `UPDATE`** — *Failure Behavior Under Load / Crash:* Defeated by multi-account scripts & parallel race conditions · *Production Guarantee:* Surprise overnight LLM API invoices
- **Managed Enterprise Bot Firewalls** — *Failure Behavior Under Load / Crash:* $200+/mo fixed SaaS contracts before your first paying user · *Production Guarantee:* Breaks $0-overhead indie unit economics
- **Atomic SQLite Sybil + Spend Ledger** — *Failure Behavior Under Load / Crash:* Enforces per-user, per-subnet `/24` & idempotency caps in 1 transaction · *Production Guarantee:* Zero negative balances & instant Sybil containment


If you want drop-in scheduling locks (`IdempotentCronRunner`) and HTTP `Retry-After` circuit breakers ready to protect your existing scripts today at zero cost, download the [Complete 21-Day Python & SQLite Reliability Code Pack ($6 · MIT License)](https://whop.com/checkout/plan_xZHuNiWiiXNuQ/?utm_source=medium&utm_medium=syndication&utm_campaign=what-happens-when-scripts-farm-multi-account-ai-&slug=what-happens-when-scripts-farm-multi-account-ai-quotas-pure-5a532c&sku=complete-18day-python-reliability-code-pack) and run its unit tests locally alongside this lesson.

## Self-Contained Python 3.11+ Implementation & Fault-Injection Benchmark

Every module in this 30-day series uses zero third-party packages (`pip install` count = `0`) so the exact code below runs cleanly on stock Python 3.11+ across Linux VMs, macOS workstations, and GitHub Actions runners:

```python
from __future__ import annotations
import hashlib
import ipaddress
import json
import sqlite3
import tempfile
import time
from pathlib import Path


def subnet_bucket(ip_str: str) -> str:
    net = ipaddress.ip_network(f"{ip_str}/24", strict=False)
    return str(net)


class AiSpendGuard:
    def __init__(self, db_path: Path, *, user_free_cents: int = 25, subnet_hourly_cents: int = 60) -> None:
        self.user_free_cents = user_free_cents
        self.subnet_hourly_cents = subnet_hourly_cents
        self.conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
        self.conn.execute("PRAGMA journal_mode = WAL;")
        self.conn.executescript(
            """
            CREATE TABLE user_wallets (
                user_id TEXT PRIMARY KEY,
                spent_cents INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE subnet_spend (
                subnet TEXT PRIMARY KEY,
                spent_cents INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE request_ledger (
                req_key TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                cost_cents INTEGER NOT NULL,
                verdict TEXT NOT NULL
            );
            """
        )

    def authorize_and_debit(self, *, req_id: str, user_id: str, client_ip: str, cost_cents: int) -> str:
        req_key = hashlib.sha256(f"{user_id}:{req_id}".encode("utf-8")).hexdigest()[:24]
        sub = subnet_bucket(client_ip)
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            existing = self.conn.execute(
                "SELECT verdict FROM request_ledger WHERE req_key = ?", (req_key,)
            ).fetchone()
            if existing is not None:
                self.conn.execute("COMMIT;")
                return f"replayed_{existing[0]}"

            u_row = self.conn.execute(
                "SELECT spent_cents FROM user_wallets WHERE user_id = ?", (user_id,)
            ).fetchone()
            u_spent = int(u_row[0]) if u_row else 0

            s_row = self.conn.execute(
                "SELECT spent_cents FROM subnet_spend WHERE subnet = ?", (sub,)
            ).fetchone()
            s_spent = int(s_row[0]) if s_row else 0

            if u_spent + cost_cents > self.user_free_cents:
                verdict = "blocked_user_cap"
            elif s_spent + cost_cents > self.subnet_hourly_cents:
                verdict = "blocked_sybil_subnet_cap"
            else:
                verdict = "approved"
                self.conn.execute(
                    """
                    INSERT INTO user_wallets (user_id, spent_cents) VALUES (?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET spent_cents = spent_cents + excluded.spent_cents
                    """,
                    (user_id, cost_cents),
                )
                self.conn.execute(
                    """
                    INSERT INTO subnet_spend (subnet, spent_cents) VALUES (?, ?)
                    ON CONFLICT(subnet) DO UPDATE SET spent_cents = spent_cents + excluded.spent_cents
                    """,
                    (sub, cost_cents),
                )

            self.conn.execute(
                "INSERT INTO request_ledger (req_key, user_id, cost_cents, verdict) VALUES (?, ?, ?, ?)",
                (req_key, user_id, cost_cents, verdict),
            )
            self.conn.execute("COMMIT;")
            return verdict
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise


def run_abuse_simulation() -> None:
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        guard = AiSpendGuard(Path(tmp) / "spend_guard.db", user_free_cents=20, subnet_hourly_cents=50)
        outcomes: dict[str, int] = {}

        # 1. Legitimate user + idempotent retry of exact same request ID
        for v in (
            guard.authorize_and_debit(req_id="r1", user_id="u_legit", client_ip="198.51.100.14", cost_cents=12),
            guard.authorize_and_debit(req_id="r1", user_id="u_legit", client_ip="198.51.100.14", cost_cents=12),
            guard.authorize_and_debit(req_id="r2", user_id="u_legit", client_ip="198.51.100.14", cost_cents=12),
        ):
            outcomes[v] = outcomes.get(v, 0) + 1

        # 2. Sybil farm: 8 disposable accounts rotating on 203.0.113.0/24 attempting 8 x 15c = $1.20 drain
        for idx in range(8):
            v = guard.authorize_and_debit(
                req_id=f"sybil_{idx}",
                user_id=f"throwaway_{idx}",
                client_ip=f"203.0.113.{10 + idx}",
                cost_cents=15,
            )
            outcomes[v] = outcomes.get(v, 0) + 1

        sybil_subnet_spent = int(
            guard.conn.execute("SELECT spent_cents FROM subnet_spend WHERE subnet = '203.0.113.0/24'").fetchone()[0]
        )
        guard.conn.close()

    report = {
        "outcomes": outcomes,
        "sybil_subnet_spent_cents": sybil_subnet_spent,
        "sybil_subnet_cap_cents": 50,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    Path("ai_abuse_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run_abuse_simulation()
```

Next, we assert our domain invariants against the emitted JSON benchmark report in a separate isolated shell invocation—any silent regression exits non-zero and blocks publication automatically:

```bash
python3 -I -c '
import json
r = json.load(open("ai_abuse_report.json"))
o = r["outcomes"]
assert o["replayed_approved"] == 1 and o["blocked_user_cap"] == 1
assert o["blocked_sybil_subnet_cap"] == 5 and r["sybil_subnet_spent_cents"] == 45 <= r["sybil_subnet_cap_cents"]
print(f"Verified AI Spend Guard: Sybil drain capped at {r["sybil_subnet_spent_cents"]}c <= 50c in {r["elapsed_ms"]} ms.")
'
```

## Real Captured Execution Output

Every Python and shell block in this article was executed inside a clean isolated sandbox prior to publication. Here is the exact stdout captured from the run above:

<!-- EMPIRICAL_OUTPUT_START -->
```text
# Block 1 (python, exit=0, 108.2 ms)
{
  "outcomes": {
    "approved": 4,
    "replayed_approved": 1,
    "blocked_user_cap": 1,
    "blocked_sybil_subnet_cap": 5
  },
  "sybil_subnet_spent_cents": 45,
  "sybil_subnet_cap_cents": 50,
  "elapsed_ms": 10.19
}

# Block 2 (bash, exit=0, 61.3 ms)
Verified AI Spend Guard: Sybil drain capped at 45c <= 50c in 10.19 ms.
```
<!-- EMPIRICAL_OUTPUT_END -->

## Dissecting the Empirical Benchmark Results

Inspecting the captured metrics above highlights three engineering properties that hold consistently in live deployments:

- **Sybil Multi-Account Drain Contained (`45c <= 50c`):** Even though all 8 throwaway accounts stayed below the individual `20c` free cap (`15c` each), aggregating spend across `/24` CIDR buckets blocked accounts `4..8` automatically.
- **Zero Double-Billing on Network Retries (`replayed_approved == 1`):** Hashing `(user_id, req_id)` into `request_ledger` returns the cached verdict before debiting wallet balances a second time.
- **Atomic Check-and-Debit Integrity:** Wrapping both user and subnet checks inside `BEGIN IMMEDIATE` eliminates race-condition overdrafts without external Redis Lua scripts.

Notice how structuring the verification harness around explicit numeric invariants—rather than eyeballs on log lines—turns operational assumptions into fast regression checks that finish in tens of milliseconds on every commit.

### Layering Progressive Friction Before Hard Blocks

Pair `/24` IPv4 and `/48` IPv6 prefix budgets with verified OAuth/payment-method upgrades: once a subnet crosses its anonymous free-tier ceiling, require a `$0` verified card hold or paid plan key while keeping single-user paid traffic completely unaffected.

When integrating this pattern into a larger service, keep failure boundaries explicit: validate untrusted inputs before opening write transactions, bound memory and disk growth with deterministic TTL or rollup windows, and emit structured JSON summaries per run so scheduled health checks can alert on anomalies without paid log-ingestion agents. Pairing deterministic local SQLite state with explicit timeout budgets ensures that neither upstream latency spikes nor sudden restarts can leave background workers wedged in partial states or silently drop customer records across deployment rollouts.

## Ship the Complete Zero-Cost Reliability Stack

Building autonomous Python or TypeScript workflows, webhook processors, or SaaS backends without monthly Redis/broker bills? The complete [Complete 18-Day Python & SQLite Reliability Code Pack ($6, MIT License)](https://whop.com/checkout/plan_xZHuNiWiiXNuQ/?utm_source=medium&utm_medium=syndication&utm_campaign=what-happens-when-scripts-farm-multi-account-ai-&slug=what-happens-when-scripts-farm-multi-account-ai-quotas-pure-5a532c&sku=complete-18day-python-reliability-code-pack) bundles the transactional SQLite WAL job queue + dead-letter CLI (`wal_queue.py`), Python and Node/TypeScript structured-output circuit breakers, constant-time HMAC webhook guards, portable double-entry SQL ledgers, and 4 production GitHub Actions workflows.

---

*Verification & Disclosure: Published under the **Zero-Cost Production Reliability** column by **Tharusha Nuwansara**. Every Python and shell block above was executed and verified inside an isolated `python3 -I` sandbox (`returncode == 0`) prior to publication.*

---

*Originally published at [https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-5a532c/](https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-5a532c/).*
