# 30-Day Omnichannel Experiment Report (`2026-11-18` → `2026-12-18`)

- **As-Of Date (`Asia/Colombo`):** `2026-12-14` (Day `27` / `30` · `4` days remaining)
- **Verified Series Articles Built:** `32 / 30`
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
| `whop` | 32 | 35 | 0 | 0.0% | 1 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `patreon` | 32 | 42 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `blogger` | 32 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `devto` | 32 | 468 | 8 | 1.71% | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `canonical_site` | 32 | 126 | 0 | 0.0% | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pinterest` | 32 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `medium` | 32 | 19 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `substack` | 32 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `x` | 32 | 6 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |

---

## 3. Content Pillar Performance Breakdown

| Pillar Track | Verified Posts | Views | Clicks | Free Kits | Paid Orders | Net USD | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `pillar_a` (Fault-Tolerant AI & API Guardrails) | 14 | 356 | 6 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pillar_b` (Zero-Cost Backend, SQLite WAL Queues & Cron Automation) | 10 | 183 | 1 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pillar_c` (Idempotent Webhooks & Double-Entry Ledger Teardowns) | 8 | 157 | 1 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |

---

## 4. Channel Readiness & Root-Cause Diagnostics

| Channel | Integration Mode | Live Remote / Staged | Missing Credentials | Root-Cause Diagnostic |
| :--- | :--- | :--- | :--- | :--- |
| `whop` | `LIVE_ACTIVE` | 33 / 32 | None | Top-of-funnel reach confirmed (35 views, 0 clicks, 1 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `patreon` | `LIVE_ACTIVE` | 30 / 32 | None | Low reach & zero conversions (42 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `blogger` | `UNCONFIGURED_DRY_RUN` | 0 / 32 | `BLOGGER_BLOG_ID`, `BLOGGER_REFRESH_TOKEN` | Running in dry_run mode (missing BLOGGER_BLOG_ID, BLOGGER_REFRESH_TOKEN). |
| `devto` | `LIVE_ACTIVE` | 32 / 32 | None | Top-of-funnel reach confirmed (468 views, 8 clicks, 0 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `canonical_site` | `LIVE_ACTIVE` | 32 / 32 | None | Top-of-funnel reach confirmed (126 views, 0 clicks, 0 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `pinterest` | `UNCONFIGURED_DRY_RUN` | 0 / 32 | `PINTEREST_ACCESS_TOKEN`, `PINTEREST_BOARD_ID` | Running in dry_run mode (missing PINTEREST_ACCESS_TOKEN, PINTEREST_BOARD_ID). |
| `medium` | `LIVE_ACTIVE` | 19 / 32 | None | Low reach & zero conversions (19 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `substack` | `LIVE_ACTIVE` | 30 / 32 | None | Low reach & zero conversions (0 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `x` | `LIVE_ACTIVE` | 6 / 32 | None | Low reach & zero conversions (6 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |

### Recommended Activation Steps
- Run python3 autopilot.py sync-analytics && python3 autopilot.py sync-stores daily to ingest Whop Forum views, DEV.to views, and checkout conversions.


---

## 5. Content & Tag Velocity Insights

| Tag | Verified Posts | Total Views | Avg Views / Post |
| :--- | :--- | :--- | :--- |
| `#llm` | `1` | `45` | `45.00` |
| `#tutorial` | `1` | `45` | `45.00` |
| `#performance` | `2` | `81` | `40.50` |
| `#automation` | `1` | `35` | `35.00` |
| `#backend` | `11` | `331` | `30.09` |
| `#architecture` | `8` | `229` | `28.62` |

### Trend Harvester Directives
- Double down on highest-velocity tags (#llm, #tutorial, #performance) via live DEV.to & HN trend harvesting.
- Auto-demoted low-CTR static tags (#fintech) below live AI/MCP/SQLite trending signals.
