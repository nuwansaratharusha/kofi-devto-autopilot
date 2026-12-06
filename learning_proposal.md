# Learning Proposal — Faultless AI (`kofi-devto-autopilot`) M1–M5 Engineering & Distribution Learnings

## 1. Reusable Workspace Skills & Rules Created / Updated

### Workspace Skills (`.agents/skills/`)
1. **`.agents/skills/seo-geo-trend-publishing/SKILL.md`** *(created in M4)*
   - Standardizes the 3x-daily (`CRON_TZ=Asia/Colombo 30 8,14,20 * * *`) Python & AI Reliability publishing loop (`research-trends --json`, `run-daily --advance-series --force-devto --json`, `audit-seo-geo --json`, `list-articles --json`).
   - Enforces 3-pillar fidelity (`pillar_a`, `pillar_b`, `pillar_c`), 100% Python 3.11+ stdlib (`dependencies = []`), `python3 -I` + `/bin/sh -e` sandbox verification, Day 31+ SVG cover & `series_day_denominator` scaling, single-concurrent `agy-boost run-capped` execution, and zero external browser/CAPTCHA violations.
2. **`.agents/skills/subagent-listing-distribution/SKILL.md`** *(created in M4)*
   - Governs subagent listing and traffic packet workflows (`exports/<slug>/listing_packets.{json,md}`) across 6 configured channels (`canonical_web_hub`, `whop_forum`, `devto`, `substack`, `patreon`, `medium`), 5 search/AI discovery signals (`sitemap`, `rss`, `indexnow`, `llms`, `llms_full`), 5 unmetered Medium tech publications (*The Repo*, *Stackademic*, *Towards AI*, *Level Up Coding*, *Python in Plain English*), and 6 zero-spam developer radar communities (Hacker News + 5 subreddits).
   - Codifies the hard `<= 2` storefront link cap verified via `urllib.parse.urlparse(url).hostname` and `0` storefront links on radar threads.
3. **`.agents/skills/zero-capital-monetization/SKILL.md`** *(baseline)*
   - Encapsulates `$0`-capital storefront constraints (`Asia/Colombo` payout routing, `.zip` test-gated products, anti-slop execution proof, and canonical-first syndication).

### Always-On Workspace Rules (`.agents/rules/`)
- **`.agents/rules/omnichannel-brand-and-ordering.md`** *(updated in M5)*
  - Generalized Rule 1 from hardcoded `Day 01 -> Day 30` / `[Day NN/30]` to `Day 01 -> Day N` / `[Day NN/{denom}]` via `series_day_denominator(day_num)` (preserving `/30` for Days `1..30`) and locked 3-pillar Python & AI Reliability focus.
  - Generalized Rule 5 to pair `day01.jpg..day30.jpg` (Days `1..30`) with deterministic `1200x675` SVG cover plates `art_plates/day31.svg+` via `resolve_cover_plate` (Days `31+`), eliminating `% 30` thumbnail collisions.

---

## 2. Concrete M1–M5 Engineering Lessons Learned

### L1. Two-Tier Developer Anchor Scoring & Homonym Disambiguation (`engine/trend_research.py`)
- **Problem:** Naive substring matching on social feeds produces false positives on short tech terms (e.g., `"rag"`, `"wal"`, `"hmac"`, `"sse"`) or domain homonyms (`"agent"` in real estate/travel, `"token"` in crypto/NFT, `"queue"` in theme parks, `"python"` in snakes).
- **Solution:** Separate **Tier A** strong dev/AI anchors (`237` unambiguous technical terms) from **Tier B** contextual anchors (`80` terms requiring `2+` hits or dev-source context), apply explicit word-boundary regexes for short acronyms (`\brag\b`, `\bwal\b`, `\bhmac\b`, `\bsse\b`, `\bllm\b`, `\bmcp\b`), and maintain explicit homonym exclusion guards before computing `composite_score = round(trend_velocity * pillar_fit, 4)`. Map non-zero scores to `270..400` so `db.select_unused_signals(prefer_trending=True)` (`score >= 265`) naturally promotes live trends without overriding pillar rotation, and eliminate silent fallback to `pillar_c_hmac_ledger` in `composer.py` by raising explicit `ValueError` on unknown `blueprint_key`s.

### L2. HTML Escaping Outside `<script>` & Strict RFC 9309 / XML Audits (`engine/seo_geo.py`, `engine/site_builder.py`)
- **Problem:** Dashboard and post HTML checks enforce zero raw backticks (`` ` ``) outside `<script>` tags. Unpaired markdown backticks inside prose/summaries or fenced `<pre><code>` blocks leak literal `` ` `` into rendered HTML. Additionally, naive line-by-line `robots.txt` scanners miss grouped RFC 9309 `User-agent:` directives (`User-agent: GPTBot\nUser-agent: ClaudeBot\nAllow: /`), and regex sitemap checks miss XML structure errors.
- **Solution:** Normalize unpaired backticks and escape literal backticks inside rendered code/summary blocks as `&#96;` (`_escape_html_no_backticks`), strip backticks outside `<script>...</script>` in dashboard rendering (`_strip_backticks_outside_scripts`), parse `robots.txt` via RFC 9309 stanza state machines checking all 9 crawlers (`Googlebot`, `Bingbot`, `GPTBot`, `OAI-SearchBot`, `ChatGPT-User`, `ClaudeBot`, `PerplexityBot`, `Google-Extended`, `Applebot-Extended`), and validate `sitemap.xml` via `xml.etree.ElementTree` `<loc>` inspection.

### L3. Static Dashboard `O(1)` Size Scaling & Progressive Client Hydration (`engine/dashboard.py`)
- **Problem:** Rendering all `N` curriculum cards (~2,972 B/card), full `slim_curr` JSON (~412 B/article), `<table class="sr-only">` rows (~171 B/article), and `<option>` elements directly into static HTML causes `dashboard-curriculum.html` to breach `110,000 B` at ~36 articles and `dashboard.html` to breach `110,000 B` at ~150 articles.
- **Solution:** Emit a compact `site/curriculum_ledger.json` (zero `html_body`/`toc`, `separators=(",", ":")`) alongside the 5 static HTML files; in `static_mode=True`, cap SSR `ledger_cards_html` to the latest 16 cards, `sr_chart_rows_html` to 16 rows, `embedded_insights["timeseries"]["curriculum"]` to 30 entries, and `article_options_html` to 60 entries, while displaying the total verified count in `#cf-ledger-total-badge` and `data-total-count`. In `dashboard.js`, fetch `./curriculum_ledger.json` over HTTP to hydrate the full ledger, chart, and `<select>`, while silently falling back to SSR DOM state under `file://`, offline errors, or minimal DOM mocks.

### L4. Opt-Out Backward Compatibility (`clamp_30d`) & Dynamic Series Denominators (`engine/experiment.py`, `engine/models.py`, `engine/art_catalog.py`)
- **Problem:** Existing 30-day experiment tests rely on `compute_series_day_for_date(..., clamp_30d=True)` capping dates past Day 30, whereas daily/batch production pipelines must advance cleanly to `Day 31+` without reusing `day01.jpg..day30.jpg` covers or emitting `[Day 31/30]` / `Day 31 of 30` strings.
- **Solution:** Default `clamp_30d: bool = True` for full backward compatibility while passing `clamp_30d=False` in production daily/batch callers (`autopilot.py`, `patreon_client.py`); introduce `series_day_denominator(day_num)` (`30` for 1..30, `60` for 31..60, `90` for 61..90) across all clients (`seo_geo`, `rich_syndicator`, `whop_client`, `patreon_client`, `nasio_client`, `pinterest_client`, `blogger_client`, `exporter`, `dashboard`); and use `resolve_cover_plate(day_num)` (`day01.jpg..day30.jpg` for 1..30, deterministic `1200x675` `dayNN.svg` + `image/svg+xml` RSS enclosure MIME for 31+).

### L5. Anti-Spoofing Storefront Link Accounting (`engine/distribution_packets.py`)
- **Problem:** Substring checks (`"whop.com" in url`) can be fooled by query-parameter spoofing (`https://evil.example/?next=whop.com`), and misconfigured fallbacks where `primary_store_url == canonical_base_url` can over-count canonical web-hub links as storefront links.
- **Solution:** Parse every extracted URL with `urllib.parse.urlparse(url).hostname` (stripping credentials/ports, checking exact hostnames and subdomain suffixes), explicitly exclude `canonical_base_url`'s hostname from `collect_storefront_hosts(...)`, and assert `max_observed <= 2` across every generated channel, publication, and radar packet.

### L6. Zero-Hashtag `<= 280`-Char X Thread Synthesis & UTM Length Budgeting (`engine/rich_syndicator.py`, `engine/distribution_packets.py`)
- **Problem:** Canonical article URLs (`130–155` chars) plus full UTM-tagged Whop checkout URLs (`~225` chars with 90-char slugs) exceed X's `280`-character limit if combined in one post (`> 370` chars) or leave insufficient prose headroom in Post 2.
- **Solution:** Split X distribution into a 2-post zero-hashtag thread (`thread_post_1` carries the `[Day NN/denom]` `python3 -I` metric + canonical URL with `0` storefront links; `thread_post_2` carries the takeaway + `1` `utm_source=x` storefront URL using compact `campaign=dayNN` and 24-char slug prefix matching `experiment.py`'s `>= 12`-char prefix resolver), and deterministically fit prose to `280 - len(sep) - len(url)` so `single_post`, `thread_post_1`, and `thread_post_2` strictly satisfy `<= 280` chars, `0` `#` hashtags, and `<= 2` storefront links across every article.

### L7. Deterministic 24h Reach, Follower & `$1.00` Conversion Forecasting (`engine/reach_forecast.py`, `engine/daily_budget.py`, `engine/dashboard.py`)
- **Problem:** Operators need realistic, non-inflated visibility into expected 24h impressions, new followers, and `$1.00` net target probability before the next `3:30 PM Asia/Colombo` cutoff without breaking `compute_daily_budget_status(orders, config)`'s 2-argument signature or inflating static dashboard HTML above `110 KB`.
- **Solution:** Keep `compute_daily_budget_status` pure and attach `"reach_forecast"` inside `persist_daily_budget_checkpoint(db, config)`, computing Conservative/Base/Upside channel ranges directly from live SQLite `channel_metrics`, active asset counts, `29` warm Patreon followers, and remaining cutoff hours, while surfacing compact SSR forecast bands on Overview, Platforms, and Revenue under `110 KB` with zero raw backticks outside `<script>`.
