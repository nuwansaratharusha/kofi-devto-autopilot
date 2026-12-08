# 30-Day Omnichannel Experiment Report (`2026-11-18` → `2026-12-18`)

- **As-Of Date (`Asia/Colombo`):** `2026-12-08` (Day `21` / `30` · `10` days remaining)
- **Verified Series Articles Built:** `31 / 30`
- **Total Net Revenue (Refunds Excluded):** `$0.00 USD` (`0` paid orders, `1` free leads, `0` refunded excluded)

---

## 1. Sri Lanka Storefront & Payout Unlock Meters

| Storefront | Net Settled | Payout Unlock Minimum | Progress | Remaining | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Storefront #1: Whop ($10 Min Payout · Built-in Marketplace)** | `$0.00` | `$50.00` ($10 Min Payout · Built-in Marketplace) | `0.0%` | `$50.00` | `ACCUMULATING` |
| **Storefront #2: Patreon ($25 Payoneer)** | `$0.00` | `$25.00` (Payoneer) | `0.0%` | `$25.00` | `ACCUMULATING` |
| **Lemon Squeezy** | `$0.00` | `$50.00` (Bank Wire) | `0.0%` | `$50.00` | `ACCUMULATING` |
| **Gumroad** | `$0.00` | `$100.00` (Local Bank) | `0.0%` | `$100.00` | `ACCUMULATING` |

---

## 2. Channel Attribution & Deterministic Month-2 Verdicts

| Channel | Assets Ready | Views | Clicks | CTR | Free Kits | Paid Orders | Net USD | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `whop` | 31 | 35 | 0 | 0.0% | 1 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `patreon` | 31 | 42 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `blogger` | 31 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `devto` | 31 | 258 | 7 | 2.71% | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `canonical_site` | 31 | 126 | 0 | 0.0% | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pinterest` | 31 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `medium` | 31 | 19 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `substack` | 31 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `x` | 31 | 6 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |

---

## 3. Content Pillar Performance Breakdown

| Pillar Track | Verified Posts | Views | Clicks | Free Kits | Paid Orders | Net USD | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `pillar_a` (Fault-Tolerant AI & API Guardrails) | 13 | 243 | 6 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pillar_b` (Zero-Cost Backend, SQLite WAL Queues & Cron Automation) | 10 | 131 | 0 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pillar_c` (Idempotent Webhooks & Double-Entry Ledger Teardowns) | 8 | 112 | 1 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |

---

## 4. Channel Readiness & Root-Cause Diagnostics

| Channel | Integration Mode | Live Remote / Staged | Missing Credentials | Root-Cause Diagnostic |
| :--- | :--- | :--- | :--- | :--- |
| `whop` | `LIVE_ACTIVE` | 32 / 31 | None | Top-of-funnel reach confirmed (35 views, 0 clicks, 1 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `patreon` | `LIVE_ACTIVE` | 30 / 31 | None | Low reach & zero conversions (42 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `blogger` | `UNCONFIGURED_DRY_RUN` | 0 / 31 | `BLOGGER_BLOG_ID`, `BLOGGER_REFRESH_TOKEN` | Running in dry_run mode (missing BLOGGER_BLOG_ID, BLOGGER_REFRESH_TOKEN). |
| `devto` | `LIVE_ACTIVE` | 31 / 31 | None | Top-of-funnel reach confirmed (258 views, 7 clicks, 0 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `canonical_site` | `LIVE_ACTIVE` | 31 / 31 | None | Top-of-funnel reach confirmed (126 views, 0 clicks, 0 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `pinterest` | `UNCONFIGURED_DRY_RUN` | 0 / 31 | `PINTEREST_ACCESS_TOKEN`, `PINTEREST_BOARD_ID` | Running in dry_run mode (missing PINTEREST_ACCESS_TOKEN, PINTEREST_BOARD_ID). |
| `medium` | `LIVE_ACTIVE` | 19 / 31 | None | Low reach & zero conversions (19 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `substack` | `LIVE_ACTIVE` | 30 / 31 | None | Low reach & zero conversions (0 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `x` | `LIVE_ACTIVE` | 6 / 31 | None | Low reach & zero conversions (6 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |

### Recommended Activation Steps
- Run python3 autopilot.py sync-analytics && python3 autopilot.py sync-stores daily to ingest Whop Forum views, DEV.to views, and checkout conversions.


---

## 5. Content & Tag Velocity Insights

| Tag | Verified Posts | Total Views | Avg Views / Post |
| :--- | :--- | :--- | :--- |
| `#llm` | `1` | `35` | `35.00` |
| `#tutorial` | `1` | `35` | `35.00` |
| `#automation` | `1` | `25` | `25.00` |
| `#backend` | `11` | `253` | `23.00` |
| `#architecture` | `8` | `167` | `20.88` |
| `#performance` | `2` | `39` | `19.50` |

### Trend Harvester Directives
- Double down on highest-velocity tags (#llm, #tutorial, #automation) via live DEV.to & HN trend harvesting.
- Auto-demoted low-CTR static tags (#fintech) below live AI/MCP/SQLite trending signals.
