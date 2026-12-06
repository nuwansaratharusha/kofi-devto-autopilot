# 30-Day Omnichannel Experiment Report (`2026-11-18` → `2026-12-18`)

- **As-Of Date (`Asia/Colombo`):** `2026-12-06` (Day `19` / `30` · `12` days remaining)
- **Verified Series Articles Built:** `25 / 30`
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
| `whop` | 25 | 32 | 0 | 0.0% | 1 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `patreon` | 25 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `blogger` | 25 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `devto` | 25 | 153 | 4 | 2.61% | 0 | 0 | $0.00 | **BOTTLENECK — KEEP CHANNEL, FIX CTA** |
| `canonical_site` | 25 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `pinterest` | 25 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `medium` | 25 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `substack` | 25 | 0 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `x` | 25 | 1 | 0 | 0.0% | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |

---

## 3. Content Pillar Performance Breakdown

| Pillar Track | Verified Posts | Views | Clicks | Free Kits | Paid Orders | Net USD | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `pillar_a` (Fault-Tolerant AI & API Guardrails) | 11 | 82 | 4 | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `pillar_b` (Zero-Cost Backend, SQLite WAL Queues & Cron Automation) | 7 | 72 | 0 | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |
| `pillar_c` (Idempotent Webhooks & Double-Entry Ledger Teardowns) | 7 | 32 | 0 | 0 | 0 | $0.00 | **NOT WORKING — PAUSE & REALLOCATE** |

---

## 4. Channel Readiness & Root-Cause Diagnostics

| Channel | Integration Mode | Live Remote / Staged | Missing Credentials | Root-Cause Diagnostic |
| :--- | :--- | :--- | :--- | :--- |
| `whop` | `LIVE_ACTIVE` | 26 / 25 | None | Top-of-funnel reach confirmed (32 views, 0 clicks, 1 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `patreon` | `LIVE_ACTIVE` | 25 / 25 | None | Low reach & zero conversions (0 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `blogger` | `UNCONFIGURED_DRY_RUN` | 0 / 25 | `BLOGGER_BLOG_ID`, `BLOGGER_REFRESH_TOKEN` | Running in dry_run mode (missing BLOGGER_BLOG_ID, BLOGGER_REFRESH_TOKEN). |
| `devto` | `LIVE_ACTIVE` | 25 / 25 | None | Top-of-funnel reach confirmed (153 views, 4 clicks, 0 free downloads) with $0 paid checkout — keep publishing and tighten above-the-fold $15 Challenge / $14 Kit CTA. |
| `canonical_site` | `LIVE_ACTIVE` | 25 / 25 | None | Static GitHub Pages hub is deployed live, but awaits inbound referral traffic from Whop/DEV.to. |
| `pinterest` | `UNCONFIGURED_DRY_RUN` | 0 / 25 | `PINTEREST_ACCESS_TOKEN`, `PINTEREST_BOARD_ID` | Running in dry_run mode (missing PINTEREST_ACCESS_TOKEN, PINTEREST_BOARD_ID). |
| `medium` | `LIVE_ACTIVE` | 12 / 25 | None | Low reach & zero conversions (0 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `substack` | `LIVE_ACTIVE` | 25 / 25 | None | Low reach & zero conversions (0 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |
| `x` | `LIVE_ACTIVE` | 1 / 25 | None | Low reach & zero conversions (1 views, 0 clicks, 0 orders) — pause manual effort here if unchanged by Day 30 and reallocate to top channel. |

### Recommended Activation Steps
- Run python3 autopilot.py sync-analytics && python3 autopilot.py sync-stores daily to ingest Whop Forum views, DEV.to views, and checkout conversions.


---

## 5. Content & Tag Velocity Insights

| Tag | Verified Posts | Total Views | Avg Views / Post |
| :--- | :--- | :--- | :--- |
| `#automation` | `1` | `15` | `15.00` |
| `#api` | `5` | `58` | `11.60` |
| `#backend` | `9` | `99` | `11.00` |
| `#architecture` | `7` | `73` | `10.43` |
| `#sqlite` | `8` | `73` | `9.12` |
| `#agents` | `3` | `25` | `8.33` |

### Trend Harvester Directives
- Double down on highest-velocity tags (#automation, #api, #backend) via live DEV.to & HN trend harvesting.
- Auto-demoted low-CTR static tags (#programming, #fintech, #sql) below live AI/MCP/SQLite trending signals.
