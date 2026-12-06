---
name: seo-geo-trend-publishing
description: Workflow for 3-pillar Python & AI Reliability trend research (pillar_a, pillar_b, pillar_c), python3 -I sandbox verification, Day 31+ cover/series scaling, and SEO/GEO site auditing.
---

# SEO, GEO & 3-Pillar Developer Trend Publishing

Use this skill when running or extending the Faultless AI (`kofi-devto-autopilot`) Python & AI Reliability publishing pipeline (`3x/day` at `8:30 AM, 2:30 PM, 8:30 PM Asia/Colombo`, `CRON_TZ=Asia/Colombo 30 8,14,20 * * *`).

## 1. Preserve the Existing 3-Pillar Python & AI Reliability Curriculum

- Never pivot away from the 3 reliability pillars (`pillar_a`: Fault-Tolerant AI & API Guardrails, `pillar_b`: Zero-Cost Backend, SQLite WAL Queues & Cron Automation, `pillar_c`: Idempotent Webhooks & Double-Entry Ledger Teardowns).
- Keep all implementations 100% Python 3.11+ standard library (`dependencies = []`, zero third-party packages).
- Every composed tutorial MUST pass `python3 -I` (isolated mode, scrubbed env, 30s timeout) and `/bin/sh -e` sandbox verification (`engine/verifier.py`) with `>= 750` words, zero banned slop phrases, and `1 <= storefront_links <= 2` (`<= 2` storefront links per article).

## 2. Standard 3x-Daily Publishing & Trend Workflow

1. **Harvest & Score Developer/AI Trends:**
   ```bash
   python3 autopilot.py research-trends --json
   ```
   - Uses zero-key developer/AI feeds (HN Algolia, Reddit `r/Python`/`r/LocalLLaMA`/`r/MachineLearning`/`r/backend`/`r/programming`, arXiv `cs.AI`/`cs.SE`/`cs.DC`, GitHub, PyPI, DEV.to, Python blog RSS) with deterministic offline fallback (`--offline`).
   - Filters out zero-trend candidates (`composite_score <= 0`) and maps winning trends onto valid existing `pillar_a`/`pillar_b`/`pillar_c` blueprints (`TopicSignal.score` in `270..400`).
2. **Execute 3x-Daily Slot (`Day 25..30` -> `Day 31+`):**
   ```bash
   python3 autopilot.py run-daily --advance-series --force-devto --json
   ```
   - Generalizes cleanly past Day 30 using `series_day_denominator(day_num)` (`/30`, `/60`, `/90`) and deterministic `1200x675` SVG plates (`art_plates/day31.svg+`) with zero collisions against `day01.jpg..day30.jpg`.
   - Rebuilds the static site (`robots.txt`, `llms.txt`, `llms-full.txt`, `sitemap.xml`, `articles.json`, 5-page dashboard), writes `exports/<slug>/listing_packets.{json,md}`, runs offline-safe `submit_indexnow(...)`, and refreshes `state/daily_budget_target.json` (`$1.00/day` net USD target, `3:30 PM -> 3:30 PM Asia/Colombo`).
3. **Audit SEO & GEO Artifacts:**
   ```bash
   python3 autopilot.py audit-seo-geo --json
   ```
   - Confirms `site/robots.txt` allows all 9 crawlers (`Googlebot`, `Bingbot`, `GPTBot`, `OAI-SearchBot`, `ChatGPT-User`, `ClaudeBot`, `PerplexityBot`, `Google-Extended`, `Applebot-Extended`), `llms.txt` & `llms-full.txt` are populated, `sitemap.xml` indexes all canonical posts, and every post includes valid `TechArticle`, `FAQPage`, `BreadcrumbList`, `Organization` JSON-LD, OG/Twitter tags, GEO citation summary/FAQ blocks, zero `<table>` tags, and `post_html.count("<article") == 1`.
4. **Inspect Ascending Curriculum Ledger:**
   ```bash
   python3 autopilot.py list-articles --json
   ```

## 3. Execution & Browser Guardrails

- Wrap local unit/E2E test runs in `/Users/tharushanuwansara/.local/bin/agy-boost run-capped`, running at most **1** local test/build command at a time.
- **Strictly Prohibited:** Never launch external desktop Chrome, Playwright Chromium, or `osascript` Chrome from scripts or subagents, and never attempt CAPTCHA bypassing.
