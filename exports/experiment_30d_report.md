# 30-Day Omnichannel Experiment Report (`2026-11-18` → `2026-12-18`)

- **As-Of Date (`Asia/Colombo`):** `2026-12-19` (Day `30` / `30` · `0` days remaining)
- **Verified Series Articles Built:** `34 / 30`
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
| `whop` | 34 | 37 | 0 | 0.0% | 1 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `patreon` | 34 | 42 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `blogger` | 34 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `devto` | 34 | 573 | 9 | 1.57% | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `canonical_site` | 34 | 126 | 0 | 0.0% | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pinterest` | 34 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `medium` | 34 | 19 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `substack` | 34 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `x` | 34 | 6 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |

---

## 3. Content Pillar Performance Breakdown

| Pillar Track | Verified Posts | Views | Clicks | Free Kits | Paid Orders | Net USD | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `pillar_a` (Fault-Tolerant AI & API Guardrails) | 14 | 402 | 7 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pillar_b` (Zero-Cost Backend, SQLite WAL Queues & Cron Automation) | 11 | 223 | 1 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `pillar_c` (Idempotent Webhooks & Double-Entry Ledger Teardowns) | 9 | 178 | 1 | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |

---

## 4. Channel Readiness & Root-Cause Diagnostics

| Channel | Integration Mode | Live Remote / Staged | Missing Credentials | Root-Cause Diagnostic |
| :--- | :--- | :--- | :--- | :--- |
| `whop` | `LIVE_ACTIVE` | 35 / 34 | None | Top-of-funnel reach confirmed (37 views, 0 clicks, 1 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `patreon` | `LIVE_ACTIVE` | 30 / 34 | None | Low reach & zero conversions (42 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `blogger` | `UNCONFIGURED_DRY_RUN` | 0 / 34 | `BLOGGER_BLOG_ID`, `BLOGGER_REFRESH_TOKEN` | Running in dry_run mode (missing BLOGGER_BLOG_ID, BLOGGER_REFRESH_TOKEN). |
| `devto` | `LIVE_ACTIVE` | 34 / 34 | None | Top-of-funnel reach confirmed (573 views, 9 clicks, 0 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `canonical_site` | `LIVE_ACTIVE` | 34 / 34 | None | Top-of-funnel reach confirmed (126 views, 0 clicks, 0 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `pinterest` | `UNCONFIGURED_DRY_RUN` | 0 / 34 | `PINTEREST_ACCESS_TOKEN`, `PINTEREST_BOARD_ID` | Running in dry_run mode (missing PINTEREST_ACCESS_TOKEN, PINTEREST_BOARD_ID). |
| `medium` | `LIVE_ACTIVE` | 19 / 34 | None | Low reach & zero conversions (19 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `substack` | `LIVE_ACTIVE` | 30 / 34 | None | Low reach & zero conversions (0 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `x` | `LIVE_ACTIVE` | 6 / 34 | None | Low reach & zero conversions (6 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |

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
| `#architecture` | `8` | `239` | `29.88` |
| `#backend` | `12` | `352` | `29.33` |

### Trend Harvester Directives
- Double down on highest-velocity tags (#llm, #tutorial, #performance) via live DEV.to & HN trend harvesting.
- Auto-demoted low-CTR static tags (#fintech) below live AI/MCP/SQLite trending signals.
