---
name: subagent-listing-distribution
description: Subagent workflow for distributing Faultless AI 3-pillar Python & AI Reliability listing packets across configured channels, discovery signals, tech publications, and dev radar threads with <= 2 storefront links.
---

# Subagent Listing & Traffic Distribution Workflow

Use this skill when dispatching or auditing listing and distribution packets generated under `exports/<slug>/listing_packets.json` and `exports/<slug>/listing_packets.md`.

## 1. Strict Anti-Spam & Curriculum Rules

- **3-Pillar Fidelity:** Distribute only verified Faultless AI Python & AI Reliability tutorials (`pillar_a`, `pillar_b`, `pillar_c`) in strict ascending `series_day` order (`Day 01 -> Day N`, using `series_day_denominator(day_num)`).
- **Hard Storefront Link Cap (`<= 2`):** Every channel copy block, publication pitch, and community post MUST contain **`<= 2` storefront links** (enforced programmatically via `urllib.parse.urlparse(url).hostname` in `engine/distribution_packets.py`). Never inject a 3rd storefront link or use URL shorteners/redirects to hide storefront links.
- **Unmetered & Canonical-First:** Always keep Medium canonical imports (`https://medium.com/p/import`) **unmetered (free)** with `<link rel="canonical">` pointing to `canonical_web_hub`.
- **Zero Cold DM Spam:** Community radar posts (`Hacker News`, Reddit) must contain **0 storefront links** and at most 1 canonical technical link.

## 2. Packet Targets (`exports/<slug>/listing_packets.json`)

1. **Configured Channels (`channels`):**
   - `canonical_web_hub` — GitHub Pages canonical post + `faultlessai.whop.site/article/<slug>`
   - `whop_forum` — Whop Announcements & Forum drop (`<= 2` storefront links)
   - `devto` — Forem v1 payload (`<= 4` tags, `series: None`, canonical URL)
   - `substack` — Table-free newsletter copy + `site/substack_feed.xml`
   - `patreon` — Public free post + Paid/Shop pointer (`<= 2` storefront links)
   - `medium` — `https://medium.com/p/import` canonical import + Reading List
2. **Search & AI Discovery Signals (`discovery_signals`):**
   - `sitemap` (`sitemap.xml`), `rss` (`feed.xml`, `substack_feed.xml`, `pinterest_feed.xml`), `indexnow` (`https://api.indexnow.org/indexnow`), `llms` (`llms.txt`), `llms_full` (`llms-full.txt`).
3. **Tech Publications & Radar Threads (`publications_and_radar`):**
   - **Publications (unmetered canonical import):** *The Repo*, *Stackademic*, *Towards AI*, *Level Up Coding*, *Python in Plain English*.
   - **Radar Threads (0 storefront links):** *Hacker News* (`Show HN`), *Reddit* (`r/Python`, `r/LocalLLaMA`, `r/MachineLearning`, `r/backend`, `r/programming`).

## 3. Prohibited Automation Actions

- **No External Desktop Browsers:** Scripts and subagents MUST NOT launch external desktop Chrome, Playwright Chromium, `osascript` Chrome, or Chrome DevTools MCP.
- **No CAPTCHA Bypassing:** Never attempt to solve, evade, or automate CAPTCHAs or login walls; stage ready-to-submit packets cleanly in `exports/<slug>/listing_packets.{json,md}` for operator or API dispatch.
- **No Unapproved Config Edits:** Never modify `~/.gemini/config/user_config.json` or mutate live `state/pipeline.db` during test runs.
