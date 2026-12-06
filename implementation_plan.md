# Implementation Plan — Faultless AI (`kofi-devto-autopilot`) SEO/GEO, Live Developer Trend Research, Day 31+ Scaling & Subagent Distribution Expansion

> **Scope Alignment (Follow-up 2026-12-06T12:41:07Z)**: Preserves **100% of the existing Faultless AI Python & AI Reliability curriculum, 3 Pillars (`pillar_a`, `pillar_b`, `pillar_c`), Day 01..30 -> Day 31+ ordered series, and 4 verified `.zip` products ($0, $2, $6, $14, $15)**. Zero Business/Finance/Marketing/Economics curriculum pivot or industry-specific blueprints/tags.

## 1. Goal & Baseline Verification

### 1.1 Objective
Expand the **Faultless AI** (`kofi-devto-autopilot`) publishing and digital-product monetization system—operating strictly on **100% Python 3.11+ standard library** with zero external dependencies—to deliver:
1. **Comprehensive SEO & GEO (R1)** across all 24 existing canonical web-hub articles and all newly generated Python & AI Reliability posts, plus site-level `robots.txt`, `llms.txt`, `llms-full.txt`, expanded `sitemap.xml`, and offline-safe `IndexNow` support.
2. **Live Developer & AI-Engineering Trend Research for the Existing 3 Pillars (R2)** harvesting zero-key public feeds (Hacker News Algolia, Reddit JSON/RSS `r/Python`/`r/LocalLLaMA`/`r/MachineLearning`/`r/backend`/`r/programming`, arXiv Atom `cs.AI`/`cs.SE`/`cs.DC`, GitHub REST, PyPI RSS, DEV.to API, and Python blog RSS `blog.python.org`) with deterministic offline fallback mapped to `pillar_a`, `pillar_b`, `pillar_c`, composite `Developer Search/Trend Velocity × Pillar Fit` scoring, zero-trend filtering, `TopicSignal.score` in `270..400`, and bridging directly into valid existing `composer.py` / `curriculum_30d.py` reliability blueprints (`python3 -I` sandbox-verified, removing silent `pillar_c_hmac_ledger` fallback on unknown `blueprint_key`).
3. **3x-Daily Trend-Backed Pipeline (`30 8,14,20 * * * Asia/Colombo`), Day 25–30 & Day 31+ Generalization, and CLI (R3)** eliminating Day 31+ cover collisions and `/30` hardcodings, while adding standalone `research-trends`, `audit-seo-geo`, and `list-articles` CLI commands.
4. **Subagent Listing & Traffic Workflows (R4)** across configured channels (`canonical_web_hub`, `whop_forum`, `devto`, `substack`, `patreon`, `medium`), discovery signals (`sitemap.xml`, RSS, `IndexNow`, `llms.txt`, `llms-full.txt`), and developer/AI publications & radar threads (*The Repo*, *Stackademic*, *Towards AI*, *Level Up Coding*, *Python in Plain English*, HN `Show HN`, Reddit `r/Python`/`r/LocalLLaMA`/`r/MachineLearning`/`r/backend`/`r/programming`) with programmatic `<= 2` storefront link compliance.
5. **5-Page Dashboard Scaling (`< 110 KB` & 0 outside-script backticks), Sidecar Schedule Updates (`CRON_TZ=Asia/Colombo`, 0 `*` wildcards), Learnings (`learning_proposal.md`), and Host Guardrails (R5)** driving toward the active **`$1.00/day` net USD target (`3:30 PM -> 3:30 PM Asia/Colombo`)**.

### 1.2 Verified Current Baseline
The following repository and host state was directly observed before any code edits:
- **Runtime & Zero-Dependency Constraint**: `python3 --version` is **`Python 3.14.2`**; `pyproject.toml` sets `requires-python = ">=3.11"` and `dependencies = []`. AST inspection across `autopilot.py`, `engine/*.py`, `products/*.py`, and `tests/*.py` confirms zero third-party imports.
- **Baseline Test Suite**: `/Users/tharushanuwansara/.local/bin/agy-boost run-capped python3 -m unittest discover -s tests -v` passes **`41/41` tests in `63.8s`** (`63.815s`–`63.895s`, 0 failures, 0 errors) across 11 test files.
- **Content & Database State (`state/pipeline.db`)**: **24 verified `published_live` articles** (`Day 01`–`Day 24`, `pillar_a=10`, `pillar_b=7`, `pillar_c=7`), 49 signals (24 used, 25 unused across the 33 valid reliability blueprints), and 4 deterministic `.zip` toolkits (`$0` Free Mini-Kit, `$2` Supporter Tip, `$6` Complete Python & SQLite Reliability Code Pack, `$14` Production AI Agent & Backend Reliability Starter Kit, `$15` 7-Day Challenge Pack).
- **Static Site & 5-Page Dashboard (`site/`)**:
  - Canonical base URL: `https://nuwansaratharusha.github.io/kofi-devto-autopilot` (`engine/config.py:210-217`, `.env.example:68`).
  - 24 post HTML files (`site/posts/<slug>/index.html`, `29,404 B`–`34,883 B`) currently include `TechArticle` JSON-LD + OG/Twitter tags, but lack `FAQPage`/`BreadcrumbList`/`Organization` JSON-LD, visible GEO citation summaries/FAQs, topic-cluster links, `robots.txt`, `llms.txt`, `llms-full.txt`, and `IndexNow`.
  - 5 static dashboard pages (`16.8 KB–78.1 KB`, 0 backticks outside `<script>`):
    - `site/dashboard.html`: `33,715 B` (`32.9 KB`)
    - `site/dashboard-platforms.html`: `24,363 B` (`23.8 KB`)
    - `site/dashboard-actions.html`: `16,845 B` (`16.5 KB`)
    - `site/dashboard-revenue.html`: `20,156 B` (`19.7 KB`)
    - `site/dashboard-curriculum.html`: `78,134 B` (`76.3 KB`, leaving `31,866 B` headroom below `110,000 B`)
- **Daily Monetization Window**: `engine/daily_budget.py` tracks the **`$1.00/day` (`100` net cents)** cycle from **`3:30 PM -> 3:30 PM Asia/Colombo`** (`state/daily_budget_target.json`), anchored to the 10-day `$10.00` Whop Payoneer payout minimum.
- **Host Resources & Sidecars**: Free APFS disk space is **`7.4 GiB`** (`df -h /Users/tharushanuwansara`, passes `>= 4.0 GiB` gate). Two project sidecars exist in `~/.gemini/config/sidecars/`: `kofi-content-autopilot/sidecar.json` (`CRON_TZ=Asia/Colombo 30 8,14,20 * * *`) and `faultless-daily-1usd-target/sidecar.json` (`CRON_TZ=Asia/Colombo 30 15 * * *`).

---

## 2. Requirement-by-Requirement Architecture (R1–R5)

### R1. SEO & GEO Retrofit and Generation (`engine/seo_geo.py` + `engine/site_builder.py`)

#### 2.1.1 New Module: `engine/seo_geo.py`
Pure-stdlib SEO/GEO generator, IndexNow client, and site auditor implementing the `PROJECT.md` contract:
- **Crawler Allowlist (`AI_CRAWLERS`)**:
  `("Googlebot", "Bingbot", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "PerplexityBot", "Google-Extended", "Applebot-Extended")`.
- **Per-Article Payload (`build_article_seo_geo_payload(article, all_articles, base_url)`)**:
  - Returns `json_ld_blocks`, `citation_summary_html`, `faq_html`, `cluster_links_html`, `faqs`, `cluster_slugs`.
  - **4 JSON-LD Schemas** emitted as valid `<script type="application/ld+json">` blocks in `<head>` on every canonical post page:
    1. `TechArticle` — enriched with `headline`, `description`, `datePublished`, `dateModified`, `wordCount`, `articleSection` (`PILLAR_META[article.pillar]["label"]`), `keywords`, `author` (`Person`), `publisher` (`Organization`), `mainEntityOfPage`, `image`.
    2. `FAQPage` — 3–4 deterministic technical/implementation Q&A items derived from the article's title, pillar (`pillar_a`/`pillar_b`/`pillar_c`), verified empirical metrics (`word_count`, `code_blocks_tested`, `total_duration_ms`), and zero-dependency Python 3.11+ architecture.
    3. `BreadcrumbList` — 3-step hierarchy: `Home` (`{base_url}/`) -> `Pillar Cluster` (`{base_url}/#{article.pillar}`) -> `Article` (`{article.canonical_url}`).
    4. `Organization` — standalone publisher identity (`Faultless AI`, URL `{base_url}/`, logo `{base_url}/logo.png`, founder/author `Tharusha Nuwansara`).
  - **OpenGraph & Twitter Meta Tags**: Complete `og:site_name`, `og:title`, `og:description`, `og:url`, `og:image`, `og:type` (`article`), `article:published_time`, `article:modified_time`, `article:section`, `article:tag`, and `twitter:card` (`summary_large_image`), `twitter:title`, `twitter:description`, `twitter:image`.
  - **Visible GEO Blocks (Zero `<table>` / Nested `<article>` Invariant)**:
    - **Citation Summary Card** (`<section class="geo-citation-summary" aria-label="GEO Citation Summary">`): concise, high-signal extractable thesis statement, verified sandbox benchmark telemetry (`python3 -I`, zero external deps), primary reliability pillar label (`PILLAR_META[article.pillar]["label"]`), and explicit canonical citation URL (`{article.canonical_url}`) for LLM answer engines.
    - **Structured FAQ Section** (`<section class="geo-faq" aria-label="Frequently Asked Questions">`): visible `<details>` / `<dl>` Q&A pairs matching the `FAQPage` JSON-LD 1:1 so search and generative crawlers verify visible parity.
  - **Internal Topic-Cluster Links (`cluster_links_html`)**: Links to sibling articles within the same reliability pillar (`pillar_a`, `pillar_b`, `pillar_c`), plus cross-pillar hub anchor links back to `{base_url}/#topics` — keeping internal cluster navigation rich while strictly preserving `.e-content` storefront link limits.
  - **Post HTML Invariant**: `citation_summary_html`, `faq_html`, and `cluster_links_html` MUST NOT emit `<table>` or nested `<article>` tags anywhere in rendered post HTML (`post_html.count("<article") == 1` and `"<table" not in post_html`, preserving `tests/test_publishers_and_cli.py:184, 206`).
- **Canonical Base URL & Storefront Link Cap Distinction**:
  - All canonical URLs, `og:url`, `sitemap.xml` `<loc>`, `robots.txt` `Sitemap:`, `llms.txt`, `llms-full.txt`, and `IndexNow` payloads resolve against `config.canonical_base_url.rstrip("/")` (default `https://nuwansaratharusha.github.io/kofi-devto-autopilot`, supporting GitHub Pages subpath deployment cleanly).
  - **Storefront Link Cap (`<= 2`) Scope**: `engine/verifier.py:19,174-201` enforces `1 <= storefront_links <= 2` on the article Markdown body (rendered inside `<div class="e-content">` on canonical post pages and syndicated to external channels/listing packets). Site-wide navigation chrome (`<header class="site-header">`, `<div class="article-end-callout">`, `<footer class="site-footer">`) remains separate from `.e-content`, while GEO summary/FAQ/cluster blocks add zero extra storefront links (`<= 2` storefront links strictly preserved inside `.e-content` and markdown exports).
- **Site-Level Artifacts**:
  - `render_robots_txt(base_url)`: Generates `site/robots.txt` explicitly granting `Allow: /` to all 9 required crawlers (`Googlebot`, `Bingbot`, `GPTBot`, `OAI-SearchBot`, `ChatGPT-User`, `ClaudeBot`, `PerplexityBot`, `Google-Extended`, `Applebot-Extended`) plus `User-agent: *` (`Allow: /`) and `Sitemap: {base_url}/sitemap.xml`.
  - `render_llms_txt(articles, base_url, catalog=None)`: Generates `site/llms.txt` following the `llms.txt` Markdown standard (`# Faultless AI`, blockquote summary, the 3 Python & AI Reliability pillars `pillar_a`/`pillar_b`/`pillar_c`, feeds/sitemaps, the 4 `.zip` reliability kits, and ascending `Day 01 -> Day N` canonical links with descriptions).
  - `render_llms_full_txt(articles, base_url, catalog=None)`: Generates `site/llms-full.txt` containing full AI-ingestible summaries, key empirical metrics, FAQs, pillar labels, and canonical URLs for every verified article.
  - `render_sitemap_xml(articles, base_url)`: Generates expanded `site/sitemap.xml` indexing `{base_url}/`, all `{base_url}/posts/<slug>/` pages with `<lastmod>`, `{base_url}/llms.txt`, `{base_url}/llms-full.txt`, `{base_url}/feed.xml`, `{base_url}/substack_feed.xml`, `{base_url}/pinterest_feed.xml`, and `{base_url}/articles.json`.
- **Offline-Safe IndexNow (`submit_indexnow(urls, base_url, key="", offline=False, *, site_dir=None, http_post=None)`)**:
  - Full signature: `submit_indexnow(urls: list[str], base_url: str, key: str = "", offline: bool = False, *, site_dir: Path | None = None, http_post: Callable[..., Any] | None = None) -> dict[str, Any]`.
  - Resolves key from explicit `key`, `INDEXNOW_KEY` environment variable, or deterministic 32-hex derivation from `base_url` (no `AppConfig` modification needed), and writes `site/{key}.txt` key-verification file when `site_dir` is provided.
  - When `offline=True` or no live submission is configured, returns `{"status": "skipped_offline" | "dry_run", "submitted": 0, "url_count": len(urls), "payload": ...}` with zero network calls.
  - When live and configured, submits `POST https://api.indexnow.org/indexnow` via injectable `http_post` (defaulting to stdlib `urllib.request`, 10s timeout) with graceful error handling so transient network failures never abort `run-daily` or `build-site`.
- **SEO/GEO Auditor (`audit_site_seo_geo(site_dir, articles=None, base_url="")`)**:
  - Inspects `site/robots.txt`, `site/llms.txt`, `site/llms-full.txt`, `site/sitemap.xml`, and every `site/posts/<slug>/index.html`.
  - Validates presence of all 9 crawlers in `robots.txt`, all 4 JSON-LD `@type`s (`TechArticle`, `FAQPage`, `BreadcrumbList`, `Organization`) in every post, OG/Twitter meta tags, visible GEO citation summary + FAQ + internal cluster links, zero `<table>` / nested `<article>` tags (`<article` count `== 1`), and returns a structured pass/fail dictionary for `autopilot.py audit-seo-geo` and automated tests.

#### 2.1.2 Updates to `engine/site_builder.py`
- Extend `_page_shell(...)` to accept single or multiple JSON-LD objects (`json_ld: dict | list[dict]`) and additional `article:modified_time` / `article:section` OG meta tags.
- Update `_render_article_page(...)` so **every** article rendered during `build_static_site(...)` (retrofitting all 24 existing articles `Day 01`–`Day 24` plus every new article) includes the `build_article_seo_geo_payload` JSON-LD blocks, GEO citation summary, FAQ section, and topic-cluster internal links (with zero `<table>` or nested `<article>` tags).
- Update `_build_articles_catalog_json(...)` so each article entry in `site/articles.json` also emits `series_denominator`, `devto_live`, `whop_live`, `patreon_live`, `medium_live`, `substack_live`, `medium_url`, `medium_publication`, `substack_url`, and `whop_site_url` for complete static catalog parity.
- Update `build_static_site(...)` to write `site/robots.txt`, `site/llms.txt`, `site/llms-full.txt`, expanded `site/sitemap.xml`, and optional IndexNow verification file, returning their paths in the build summary dict.

---

### R2. Live Developer & AI-Engineering Trend Research for Existing 3 Pillars (`engine/trend_research.py` + `engine/harvester.py` + `engine/composer.py`)

#### 2.2.1 New Module: `engine/trend_research.py`
Pure-stdlib zero-key developer & AI-engineering trend harvester, 3-pillar scorer, and zero-trend filter:
- **Existing 3-Pillar Profiles (`PILLAR_TREND_PROFILES`)**:
  - Strictly preserves `TopicSignal.pillar` in `{"pillar_a", "pillar_b", "pillar_c"}` (`engine/db.py:376`, `PILLAR_META`, `DESK_LABELS`) and maps live trends exclusively to valid existing `composer.py` / `curriculum_30d.py` `blueprint_key`s and developer DEV.to-safe tags (`python`, `ai`, `sqlite`, `security`, `backend`, `agents`, `api`, `devops`, `sql`, `architecture` — zero `industry` tags):
    - `"pillar_a"` (**Fault-Tolerant AI Agents & LLM Routers**): Circuit breakers, `Retry-After` full jitter, token ceilings & multi-provider failover, streaming SSE watchdogs, hedged tail latency, bulkhead semaphores, AIMD concurrency, canonical prompt caching, DAG tool orchestrators, canary shadow scoring, MCP stdio guards (`pillar_a_*`).
    - `"pillar_b"` (**Transactional SQLite WAL & Zero-Cost Backend Queues**): SQLite WAL job brokers, idempotent cron leases, priority NACK backoff & DLQ replay, token-bucket rate limiters, transactional outbox relays, online backup integrity, FTS5/BM25 hybrid search, sliding-window rollups, CAS optimistic workflows, checkpoint starvation guards, multi-agent WAL coordination (`pillar_b_*`).
    - `"pillar_c"` (**Constant-Time HMAC Webhooks, Double-Entry Ledgers & API Security**): Constant-time HMAC & integer-cent double-entry ledgers, parallel replay-nonce dedup, SQL reconciliation audits, dual-key HMAC rotation, escrow hold-capture ledgers, tiered revenue splits, hash-chained audit logs, out-of-order webhook FSMs, offline license tokens, multi-currency FX settlements, AI API abuse/spend guards (`pillar_c_*`).
- **Zero-Key Public Developer & AI-Engineering Trend Endpoints** (all stdlib `urllib.request`, timeout `<= 8s`, retry/backoff, `USER_AGENT` header, strict JSON/XML parsing):
  1. **Hacker News Algolia** (`https://hn.algolia.com/api/v1/search?tags=story&numericFilters=points>20`)
  2. **Reddit JSON / RSS** across developer & AI engineering communities (`r/Python`, `r/LocalLLaMA`, `r/MachineLearning`, `r/backend`, `r/programming`) via `.json?limit=10` with `.rss` Atom fallback.
  3. **arXiv Atom API** (`https://export.arxiv.org/api/query?search_query=cat:cs.AI+OR+cat:cs.SE+OR+cat:cs.DC&sortBy=submittedDate&sortOrder=descending&max_results=16`)
  4. **GitHub REST Search** (`api.github.com/search/repositories` for Python/AI-agent/SQLite/MCP reliability repos)
  5. **PyPI RSS** (`https://pypi.org/rss/updates.xml`)
  6. **DEV.to API** (`https://dev.to/api/articles?tag=python&top=7`)
  7. **Python Blog RSS** (`https://blog.python.org/feeds/posts/default`)
- **Deterministic Offline Fallback**:
  - Curated `OFFLINE_PILLAR_TREND_SEEDS` mapped cleanly across `pillar_a`, `pillar_b`, and `pillar_c` with realistic developer velocity metrics (points/upvotes/stars/recency) plus explicit valid `composer.py` / `curriculum_30d.py` `blueprint_key`s. When `offline=True` or when live HTTP endpoints fail/timeout, `research_market_trends` transitions cleanly to `"offline"` or `"hybrid"` mode with zero uncaught network exceptions.
- **Scoring, `TopicSignal.score` (`270..400`) Mapping & Zero-Trend Filtering**:
  - `score_trend_candidate(item)` computes:
    - `trend_velocity`: normalized `[0.0, 100.0]` score combining developer engagement (`points`, `upvotes`, `comments`, `stars`, `reactions`) and recency decay (`<= 24h`, `<= 72h`, `<= 7d`). Items with zero velocity signals (`engagement <= 0` and `velocity <= 0`) or stale/empty non-trending markers get `trend_velocity = 0.0` and `is_zero_trend = True`.
    - `pillar_fit`: `[0.0, 1.0]` alignment score measuring keyword/architecture match against `PILLAR_TREND_PROFILES` (`pillar_a`, `pillar_b`, `pillar_c`) and suitability for deterministic Python 3.11+ stdlib verification.
    - `composite_score = round(trend_velocity * pillar_fit, 4)` (`0.0..100.0`).
  - Zero-trend filter drops all items where `is_zero_trend` is `True` or `composite_score <= 0.0`, recording `filtered_zero_trend` count in the return payload.
  - **`TopicSignal.score` Priority Mapping (`270..400`)**: Because `engine/db.py:391-413` (`select_unused_signals(..., prefer_trending=True)`) selects live trends when `source != 'deterministic_seed' AND score >= 265` (while deterministic seeds score `126..260`), every non-zero `composite_score` (`0 < composite_score <= 100`) maps onto `TopicSignal.score` in `270..400` via `270 + round(composite_score * 1.3)`.
- **Trend-to-Pillar Bridging & Signature**:
  - Full signature: `research_market_trends(offline: bool = False, pillar: str | None = None, limit: int = 12, *, http_get: Callable[[str, float], bytes] | None = None, sleeper: Callable[[float], None] | None = None) -> dict[str, Any]` (honoring injectable `http_get` and `sleeper` for outage/rate-limit tests such as `tests/test_db_and_harvester.py:148`, and validating `pillar` against `{None, "pillar_a", "pillar_b", "pillar_c"}`).
  - Bridges top non-zero scored candidates into `TopicSignal` objects with:
    - `pillar` in `{"pillar_a", "pillar_b", "pillar_c"}`,
    - `blueprint_key` chosen strictly from valid existing `composer.py` / `curriculum_30d.py` blueprints matching the signal's domain (preferring unused blueprints when DB context is checked, or highest-affinity valid blueprint so `db.select_unused_signals` continues smoothly past Day 33),
    - concise developer-focused hook title (`<= 96` chars),
    - up to 4 normalized developer tags (`python`, `ai`, `sqlite`, `security`, etc.).

#### 2.2.2 Updates to `engine/harvester.py`
- Keep `DETERMINISTIC_PILLAR_SEEDS` at exactly length **`30`** (`tests/test_omnichannel_and_experiment.py:534` invariant).
- Integrate `research_market_trends(..., http_get=http_get, sleeper=sleeper)` inside `harvest_signals(...)` by appending its 3-pillar developer trend `TopicSignal` output alongside existing `DEV.to`/`HN`/`GitHub`/`PyPI` developer signals and `DETERMINISTIC_PILLAR_SEEDS` (never mutating `DETERMINISTIC_PILLAR_SEEDS`), preserving existing `fetch_devto_trending_signals`, pillar rotation (`db.py:376`), and `test_db_and_harvester.py` offline/outage tests.

#### 2.2.3 Updates to `engine/composer.py` (Existing 3-Pillar Blueprints + Strict `ValueError` Validation)
- **Keep 100% of existing `composer.py` + `curriculum_30d.py` blueprints**: All 33 existing Python & AI Reliability blueprints (9 in `composer.py` + 24 in `curriculum_30d.py::BLUEPRINT_SPECS`) stay intact with `>= 750`–`850` words, `python3 -I` runnable stdlib benchmarks, `<!-- EMPIRICAL_OUTPUT_START --> ... <!-- EMPIRICAL_OUTPUT_END -->`, and `1..2` storefront links (`$0` Mini-Kit / `$6` Code Pack and `$14` Pro Starter Kit).
- **Remove Silent Fallback to `pillar_c_hmac_ledger` (`composer.py:1843`)**:
  - In `_compose_pillar_prose(...)`, replace the implicit `if signal.pillar == "pillar_a": ...`, `if signal.pillar == "pillar_b": ...`, and trailing unconditional fallback to `pillar_c_hmac_ledger` (`composer.py:1380, 1613, 1843`) with explicit matching for `bp == "pillar_a_circuit_breaker_json"`, `bp == "pillar_b_sqlite_wal_queue"`, and `bp == "pillar_c_hmac_ledger"` (alongside `bp in BLUEPRINT_SPECS` and the 6 existing explicit `bp == ...` checks).
  - If `signal.blueprint_key` is unrecognized (not in the valid `composer.py` / `curriculum_30d.py` set), **raise `ValueError(f"Unknown blueprint_key: {bp!r}")`** rather than silently emitting `pillar_c_hmac_ledger` prose.

---

### R3. 3x-Daily Pipeline, Day 25–30 & Day 31+ Generalization, and CLI (`art_catalog.py`, `experiment.py`, `pin_renderer.py`, `whop_client.py`, `patreon_client.py`, `nasio_client.py`, `autopilot.py`)

#### 2.3.1 Eliminating Day 31+ Cover Collisions (`engine/art_catalog.py`)
- Preserve 1:1 mappings for `series_day` `1..30` -> `site/art_plates/day01.jpg`..`day30.jpg` (`DAY_CAPTIONS[1..30]`) per `.agents/rules/omnichannel-brand-and-ordering.md`.
- Remove `(day - 1) % 30 + 1` modulo wraparound for `series_day >= 31` (`art_catalog.py:53`):
  - Implement `resolve_cover_plate(series_day, site_dir=None)` called by `get_article_art_metadata(...)`:
    - For `1 <= series_day <= 30`: returns `art_plates/day{series_day:02d}.jpg` (existing 30 fine-art JPEGs untouched).
    - For `series_day >= 31`: generates a deterministic, unique editorial SVG cover plate `site/art_plates/day{series_day:02d}.svg` (`1200x675` matching `width="1200" height="675"` in `site_builder.py:2045`), seeded by `series_day` (distinct fine-art color palette, architectural/geometric composition, Roman numeral plate badge `Plate XXXI+`, zero text overlap with article HTML overlays), and returns `art_plates/day{series_day:02d}.svg`.
  - Guarantee: every `series_day >= 1` resolves to a distinct, collision-free `plate_id` and `cover_url`.

#### 2.3.2 Removing Clamps & `/30` Hardcodings (Regression-Safe)
- **`engine/experiment.py:48-53`**: Preserve `compute_series_day_for_date(date_str: str, start_date_str: str, *, clamp_30d: bool = True) -> int` defaulting `clamp_30d=True` (`max(1, min(30, raw_day))`) so `tests/test_omnichannel_and_experiment.py:675` (`assertEqual(..., 30)`) stays 100% intact without touching `tests/test_omnichannel_and_experiment.py`; pass `clamp_30d=False` (`max(1, raw_day)`) from `autopilot.py` (`cmd_run_daily`) and `engine/patreon_client.py` (`generate_patreon_weekly_batch`) so Day 31+ calendar progression runs unclamped while keeping `30d` milestone metrics (`30-Day Experiment`) functional.
- **Dynamic Denominator (`models.series_day_denominator(day_num)`)**:
  - Replace hardcoded `/30` strings and 30-day batch breaks in:
    - `engine/pin_renderer.py:311, 408` (`DAY {day_num:02d}/30 SERIES` -> `DAY {day_num:02d}/{denom} SERIES`) and `engine/pin_renderer.py:375` (`30-DAY SERIES` -> `{denom}-DAY SERIES`).
    - `engine/whop_client.py:2037, 2838-2880` (`Day {day_num}/{denom}`, `{series_count}/{denom} lessons live`).
    - `engine/patreon_client.py:189, 747-819` (`DAY {day_num}/{denom}`, `[Day {day_num:02d}/{denom}]`) and `engine/patreon_client.py:696` (`if highest_seen >= 30: break` -> unclamped `highest_seen` using `compute_series_day_for_date(..., clamp_30d=False)` so batch generation continues cleanly past Day 30).
    - `engine/nasio_client.py:485-524` (`Day {day_num}/{denom}`).
    - `engine/exporter.py:151` (comment/metadata).
    - `autopilot.py:324, 783, 1313, 1318, 1477` (using `series_day_denominator(day_num)` consistently).
  - Note: For Days `1..30`, `series_day_denominator(day_num)` returns `30`, preserving 100% backward compatibility with existing tests asserting `[Day NN/30]`.

#### 2.3.3 3x-Daily `run-daily` Pipeline & New CLI Commands (`autopilot.py`)
- **3x-Daily `run-daily` Flow (`30 8,14,20 * * * Asia/Colombo`)**:
  Each scheduled invocation (`autopilot.py run-daily --advance-series --force-devto --json`) executes:
  1. Harvest & score 3-pillar developer & AI-engineering trends (`research_market_trends` via `harvest_signals`, honoring `--offline`).
  2. Pick highest-scoring unused signal (`Day 25..30` then `Day 31+` via `db.next_series_day()` and `compute_series_day_for_date(..., clamp_30d=False)`), compose 3-pillar reliability article (`>= 750` words, `1..2` storefront links) via `composer.py` / `curriculum_30d.py`, and verify via `python3 -I` + `/bin/sh -e` sandbox (`engine/verifier.py`).
  3. Export per-channel bundles + subagent listing/distribution packets (`exports/<slug>/listing_packets.json` & `.md`).
  4. Syndicate to DEV.to, Whop Forum, Patreon, Blogger, Pinterest (honoring channel flags & `PUBLISH_MODE`).
  5. Rebuild static site (`build_static_site`: upgrades all canonical posts + `robots.txt`, `llms.txt`, `llms-full.txt`, expanded `sitemap.xml`, `articles.json`, `curriculum_ledger.json`, 5-page dashboard), trigger offline-safe `submit_indexnow(...)`, and refresh `daily_budget_target` + experiment report.
- **3 New Standalone CLI Subcommands (`autopilot.py`)**:
  1. `autopilot.py research-trends [--pillar {pillar_a,pillar_b,pillar_c}] [--limit N] [--offline] [--json]` — Runs `research_market_trends(...)`, optionally persists top signals to `state/pipeline.db`, and prints/emits scored candidates & filtered zero-trend counts.
  2. `autopilot.py audit-seo-geo [--json]` — Runs `audit_site_seo_geo(config.site_dir, articles=db.list_articles(verified_only=True), base_url=config.canonical_base_url)`, printing itemized pass/fail diagnostics and exiting `0` on pass or `1` on audit failure.
  3. `autopilot.py list-articles [--pillar {pillar_a,pillar_b,pillar_c}] [--day-min N] [--day-max N] [--json]` — Lists verified/all articles in ascending `series_day` order with slug, day/denom, pillar & `pillar_label`, word count, canonical URL, and channel live status.

---

### R4. Subagent Listing & Traffic Workflows (`engine/distribution_packets.py` + `engine/exporter.py` + `.agents/skills/`)

#### 2.4.1 New Module: `engine/distribution_packets.py`
Generates deterministic, anti-spam-compliant distribution and listing packets for every verified Python & AI Reliability article:
- **Enforced Anti-Spam Cap**: `MAX_STOREFRONT_LINKS_PER_ARTICLE = 2`. Every generated text/markdown/HTML packet runs through `_count_storefront_links(...)` (reusing `verifier.py`'s `STOREFRONT_HOSTS` / `STOREFRONT_DOMAIN_SUFFIXES` + configured storefront hosts) and asserts `storefront_links <= 2` before writing.
- **3 Packet Categories in `build_article_distribution_packets(article, config, base_url, seo_geo_payload=None)`**:
  1. **Configured Channels**:
     - `canonical_web_hub` (GitHub Pages + Whop Reader URL, canonical SEO/GEO status)
     - `devto` (Forem payload summary, `<= 4` tags, `series: None`, canonical URL)
     - `whop_forum` (Announcements & Forum drop with `<= 2` storefront links)
     - `patreon` (Public free drop + Paid/Shop pack pointer)
     - `substack` (Table-free newsletter summary + RSS link)
     - `medium` (`https://medium.com/p/import` canonical URL + Medium Reading List / unmetered publication note)
  2. **Search & AI Discovery Signals**:
     - `sitemap` (`{base_url}/sitemap.xml`), `rss` (`{base_url}/feed.xml`, `substack_feed.xml`, `pinterest_feed.xml`), `indexnow` (endpoint + URL payload), `llms` (`{base_url}/llms.txt`), `llms_full` (`{base_url}/llms-full.txt`).
  3. **Developer & AI Engineering Publications and Radar Threads** (ready-to-submit copy, zero auto-scraping/CAPTCHA bypass):
     - **Tech Publications**: *The Repo*, *Stackademic*, *Towards AI*, *Level Up Coding*, *Python in Plain English* (tailored engineering pitch summary, canonical import URL, unmetered compliance checklist, `<= 2` storefront links).
     - **Developer Community Radar Threads**: *Hacker News* (`Show HN` / technical architecture comment angle, 0–1 canonical link), *Reddit* (`r/Python`, `r/LocalLLaMA`, `r/MachineLearning`, `r/backend`, `r/programming` value-first engineering benchmark discussion post with `<= 1` canonical link + zero direct spam).
- **Artifact Writer (`write_distribution_packets(export_dir, packets)`)**:
  - Writes `exports/<slug>/listing_packets.json` (machine-readable for subagents/dashboard) and `exports/<slug>/listing_packets.md` (operator-ready copy kit), wired directly into `engine/exporter.py::export_article_bundle(...)`.

#### 2.4.2 Workspace Subagent Skills (`.agents/skills/`)
Create scoped workspace skills (no bloated global `always_on` rules):
1. `.agents/skills/seo-geo-trend-publishing/SKILL.md`: Workflow for running `research-trends` across `pillar_a`/`pillar_b`/`pillar_c`, verifying `python3 -I` benchmarks, running `build-site` + `audit-seo-geo`, and validating `robots.txt`/`llms.txt`/`llms-full.txt`/`sitemap.xml`.
2. `.agents/skills/subagent-listing-distribution/SKILL.md`: Workflow for consuming `exports/<slug>/listing_packets.json`, dispatching compliant submissions across Canonical Hub, Whop Forum, DEV.to, Substack, Patreon, Medium Reading List, tech publications (*The Repo*, *Stackademic*, *Towards AI*, *Level Up Coding*, *Python in Plain English*), and HN `Show HN` / Reddit dev threads (`r/Python`, `r/LocalLLaMA`, `r/MachineLearning`, `r/backend`, `r/programming`) while enforcing `<= 2` storefront links, zero external desktop Chrome/Playwright/`osascript` Chrome, and zero CAPTCHA bypassing.

---

### R5. 5-Page Dashboard, Sidecars, Learnings & Host Guardrails (`engine/dashboard.py`, `~/.gemini/config/sidecars/`, `learning_proposal.md`)

#### 2.5.1 5-Page Dashboard Updates & `< 110 KB` Size Guarantee (`engine/dashboard.py`)
- **New Telemetry Panels**:
  - Add **SEO & GEO Health** card (post coverage, `robots.txt` crawler count, `llms.txt`/`llms-full.txt`/`sitemap.xml` readiness, schema status) to Overview / Platforms.
  - Add **Live Dev/AI Trend & Subagent Listing Readiness** scorecard (live trend velocity & coverage across `pillar_a`, `pillar_b`, `pillar_c`, plus publication/community listing packet readiness) to Overview / Action Desk / Curriculum.
  - Preserve `$1.00/day` (`3:30 PM -> 3:30 PM Asia/Colombo`) budget banner and telemetry.
- **Explicit Scaling & Hydration Contract for `site/dashboard-curriculum.html` (`78,134 B` = `76.3 KB` -> `< 110 KB`)**:
  - **Root Cause**: Currently `engine/dashboard.py:2512-2538` renders all `ledger_cards_html` statically into `dashboard-curriculum.html` (`~2 KB` per article card, already `76.3 KB` at 24 articles, leaving only `31.8 KB` headroom before breaching `110,000 B` around Day 39–42). Meanwhile `engine/dashboard.py:2585` already sets `embedded_insights = {}` on `curriculum`, so the actual size drivers on `dashboard*.html` are `ledger_cards_html`, `article_options_html`, and `<table class="sr-only">` (`sr_chart_rows_html`).
  - **Solution (Windowed Compact SSR + `site/curriculum_ledger.json` Hydration + `articles.json` Parity)**:
    1. Keep M2 (`site_builder.py`) and M5 (`dashboard.py`) cleanly decoupled while aligned: M2 extends `site/articles.json` (`_build_articles_catalog_json`) with `series_denominator`, `devto_live`, `whop_live`, `patreon_live`, `medium_live`, `substack_live`, `medium_url`, `medium_publication`, `substack_url`, and `whop_site_url`.
    2. In M5 (`engine/dashboard.py::write_static_dashboard`), ALSO write compact **`site/curriculum_ledger.json`** (~350 B/article, zero `html_body`, containing full ascending `curriculum_items` metadata: `slug`, `day_badge`, `series_day`, `series_denominator`, `title`, `pillar`, `pillar_label`, `verify_ms`, `views`, `devto_views`, `whop_views`, `word_count`, `devto_article_id`, `devto_url`, `devto_live`, `whop_post_id`, `whop_live`, `patreon_post_id`, `patreon_url`, `patreon_live`, `medium_url`, `medium_publication`, `medium_live`, `substack_url`, `substack_live`, `whop_site_url`, `canonical_url`).
    3. Keep static SSR cards in `dashboard-curriculum.html` **compact** (essential badges, `Day NN/denom`, pillar badge, link to post + studio, trimmed redundant inline styles moved to `dashboard.css`) AND cap static SSR `ledger_cards_html` in `static_mode=True` to the latest **16 cards** (plus a summary badge showing total verified articles `N`), while `dashboard.js` hydrates/searches/filters (`Pending Substack`, `Pending Medium Import`, `Pending Patreon Post`, `pillar_a`/`pillar_b`/`pillar_c` filters)/paginates (8-per-page) the complete curriculum ledger from `./curriculum_ledger.json` with graceful fallback to SSR DOM cards under `file://` or minimal unit-test DOM mocks.
    4. Cap `sr_chart_rows_html` (and keep `article_options_html` compact) on `dashboard.html` if needed so **all 5 `site/dashboard*.html`** files remain well below `110 KB` (`~35–55 KB`) through Day 150+.
- **Backtick Hygiene**: Continue passing every rendered HTML page through `_strip_backticks_outside_scripts(raw_page)` (`engine/dashboard.py:130-139`) and assert `0` raw backticks outside `<script>` in tests.

#### 2.5.2 Scheduled Sidecar Updates (`~/.gemini/config/sidecars/`)
- **`~/.gemini/config/sidecars/kofi-content-autopilot/sidecar.json`**:
  - Keep schedule `CRON_TZ=Asia/Colombo 30 8,14,20 * * *` and `restart_policy: "always"`.
  - Update prompt steps to include `research-trends --json`, `run-daily --advance-series --force-devto --json` (producing trend-backed 3-pillar Python & AI Reliability articles, SEO/GEO refresh, IndexNow, listing packets), and `audit-seo-geo --json`.
  - Add explicit, non-wildcard `access_grants`: `read_url(export.arxiv.org)` and `execute_url(api.indexnow.org)` alongside existing `hn.algolia.com`, `www.reddit.com`, `api.github.com`, `pypi.org`, `blog.python.org`, `dev.to`, `api.whop.com`, etc. Zero `*` wildcards.
- **`~/.gemini/config/sidecars/faultless-daily-1usd-target/sidecar.json`**:
  - Keep `CRON_TZ=Asia/Colombo 30 15 * * *` (`3:30 PM -> 3:30 PM Asia/Colombo` `$1.00/day` target evaluation & rollover).
  - Validate zero `*` wildcards, `df -Pk >= 4.0 GiB` check, `agy-boost run-capped` unittest gate, `check-daily-target --json`, `radar --json`, and `build-site --json` (adding `audit-seo-geo --json` verification step).
- **Strict Non-Modification Guarantee**: `~/.gemini/config/user_config.json` MUST NOT be read for editing or modified in any way.

#### 2.5.3 Learning Proposal & Host Guardrails
- **`learning_proposal.md`** (created at repo root in M5, reviewed by `plan-artifact-approver`): captures reusable `.agents/skills/` (`seo-geo-trend-publishing`, `subagent-listing-distribution`) and `.agents/rules/` refinements (e.g., updating `.agents/rules/omnichannel-brand-and-ordering.md` to document `Day 31+` `series_day_denominator` scaling and unique SVG cover plates).
- **Host Guardrails**:
  - 100% Python 3.11+ stdlib (`dependencies = []`).
  - Parallel subagent file edits use `workspace: "share"` with strictly disjoint file ownership.
  - Max **1** concurrent local test/build run wrapped in `/Users/tharushanuwansara/.local/bin/agy-boost run-capped`.
  - Zero external desktop Chrome, Playwright Chromium, or `osascript` Chrome launches from scripts or workers; zero CAPTCHA bypassing.

---

## 3. File Ownership & Execution Phases (M1–M5 + E2E Track)

### 3.1 Disjoint File Ownership Matrix

| Phase / Track | Owner | Exclusive Write Scope (Disjoint Files) | Dependencies |
|---|---|---|---|
| **M1: Planning & Architecture Gate** | Planning Worker (`worker_m1_plan_v2`) | `implementation_plan.md` | Surveys 1 & 2 + Follow-up |
| **M2: SEO & GEO Engine + Retrofit** | M2 Implementer | `engine/seo_geo.py` *(new)*, `engine/site_builder.py`, `tests/test_seo_geo.py` *(new)* | M1 approved |
| **M3: 3-Pillar Dev/AI Trend Research & Composer Hardening** | M3 Implementer | `engine/trend_research.py` *(new)*, `engine/harvester.py`, `engine/composer.py`, `tests/test_trend_research.py` *(new)* | M1 approved |
| **M4: Day 31+ Generalization, CLI & Subagent Listing** | M4 Implementer | `engine/art_catalog.py`, `engine/pin_renderer.py`, `engine/experiment.py`, `engine/whop_client.py`, `engine/patreon_client.py`, `engine/nasio_client.py`, `engine/distribution_packets.py` *(new)*, `engine/exporter.py`, `autopilot.py`, `.agents/skills/seo-geo-trend-publishing/SKILL.md` *(new)*, `.agents/skills/subagent-listing-distribution/SKILL.md` *(new)*, `tests/test_distribution_and_day31.py` *(new)* | M2 & M3 |
| **M5: Dashboard, Sidecars, Learnings & Final Build** | M5 Implementer | `engine/dashboard.py`, rebuilt `site/*` (including `site/curriculum_ledger.json`, `site/dashboard*.html`, `site/articles.json`, `site/robots.txt`, `site/llms*.txt`, `site/sitemap.xml`, `site/posts/*`, `site/art_plates/*`), `~/.gemini/config/sidecars/kofi-content-autopilot/sidecar.json`, `~/.gemini/config/sidecars/faultless-daily-1usd-target/sidecar.json`, `learning_proposal.md` *(new)*, `.agents/rules/omnichannel-brand-and-ordering.md` *(if updated)* | M4 & E2E |
| **E2E Track (Parallel)** | E2E Test Author | `TEST_INFRA.md` *(in teamwork state)*, `tests/test_e2e_pipeline.py` *(new)*, `TEST_READY.md` *(in teamwork state)* | M1 approved (runs after M4 merge) |

> **Parallelism Rule**: M2, M3, and E2E Test Authoring have strictly disjoint file ownership (`workspace: "share"`). M4 integrates CLI hooks in `autopilot.py` after M2 (`audit_site_seo_geo`) and M3 (`research_market_trends`) interfaces are in place; `tests/test_omnichannel_and_experiment.py` remains untouched (`clamp_30d: bool = True` preserves line 675). Local test commands run **sequentially (max 1 at a time)** via `/Users/tharushanuwansara/.local/bin/agy-boost run-capped`.

### 3.2 Phase-by-Phase Execution Plan

1. **M1 — Planning & Architecture Gate**:
   - Finalize `implementation_plan.md` (this document).
   - Route through `plan-artifact-approver` and `architecture-arbiter` before any code edit.
2. **M2 — SEO & GEO Engine + Web Hub Retrofit (R1)**:
   - Implement `engine/seo_geo.py` (`AI_CRAWLERS`, `build_article_seo_geo_payload` with zero `<table>` or nested `<article>` tags, `render_robots_txt`, `render_llms_txt`, `render_llms_full_txt`, `render_sitemap_xml`, `submit_indexnow(..., site_dir=..., http_post=...)`, `audit_site_seo_geo`).
   - Update `engine/site_builder.py` to emit all 4 JSON-LD types, OG/Twitter tags, visible GEO citation summaries, FAQs, cluster links, `robots.txt`, `llms.txt`, `llms-full.txt`, expanded `sitemap.xml`, and extend `_build_articles_catalog_json` (`site/articles.json`) with `series_denominator`, `devto_live`, `whop_live`, `patreon_live`, `medium_live`, `substack_live`, `medium_url`, `medium_publication`, `substack_url`, and `whop_site_url`.
   - Write `tests/test_seo_geo.py` verifying all 24 retrofitted posts, `post_html.count("<article") == 1`, zero `<table>` in post HTML, crawler directives, JSON-LD parsing, `llms*.txt`, offline-safe `IndexNow` (with `site_dir` & `http_post` DI), `articles.json` hydration fields, and `audit_site_seo_geo`.
3. **M3 — 3-Pillar Developer Trend Research & Composer Hardening (R2)**:
   - Implement `engine/trend_research.py` (HN Algolia, Reddit JSON/RSS `r/Python`/`r/LocalLLaMA`/`r/MachineLearning`/`r/backend`/`r/programming`, arXiv `cs.AI`/`cs.SE`/`cs.DC`, GitHub REST, PyPI RSS, DEV.to API, Python blog RSS + deterministic offline fallback, `score_trend_candidate` via `Developer Search/Trend Velocity × Fit to Pillar A/B/C`, zero-trend filter, `270..400` `TopicSignal.score` scaling, injectable `http_get`/`sleeper`, `TopicSignal.pillar` kept in `{"pillar_a","pillar_b","pillar_c"}`, and bridging to valid existing `composer.py` / `curriculum_30d.py` blueprints).
   - Wire into `engine/harvester.py` (preserving `len(DETERMINISTIC_PILLAR_SEEDS) == 30`) and harden `engine/composer.py` (removing silent fallback to `pillar_c_hmac_ledger` on unknown `blueprint_key`, raising `ValueError` instead).
   - Write `tests/test_trend_research.py` verifying live-mocked + offline trend scoring, `TopicSignal.score` in `270..400`, zero-trend filtering, strict `ValueError` on unknown `blueprint_key`, valid 3-pillar blueprint bridging, `<= 2` storefront links, and `python3 -I` sandbox execution.
4. **M4 — Day 31+ Generalization, 3x-Daily Pipeline, CLI & Subagent Listing (R3, R4)**:
   - Update `engine/art_catalog.py` (`resolve_cover_plate` generating unique `day31.svg+` plates without `% 30` collision while keeping `day01.jpg..day30.jpg` 1:1).
   - Preserve `compute_series_day_for_date(..., clamp_30d: bool = True)` default `True` in `engine/experiment.py` (pass `clamp_30d=False` from `autopilot.py` `cmd_run_daily` and `engine/patreon_client.py` `generate_patreon_weekly_batch`); replace `/30` hardcodings and `engine/patreon_client.py:696` (`if highest_seen >= 30: break`) with `series_day_denominator(day_num)` / unclamped `highest_seen` across `pin_renderer.py` (`311, 408, 375`), `whop_client.py`, `patreon_client.py`, `nasio_client.py`, `exporter.py`, and `autopilot.py`.
   - Implement `engine/distribution_packets.py` + `write_distribution_packets` wired into `engine/exporter.py`, enforcing `<= 2` storefront links across configured channels, discovery signals, and *The Repo* / *Stackademic* / *Towards AI* / *Level Up Coding* / *Python in Plain English* / HN `Show HN` / Reddit (`r/Python`, `r/LocalLLaMA`, `r/MachineLearning`, `r/backend`, `r/programming`) packets.
   - Add `research-trends`, `audit-seo-geo`, and `list-articles` CLI commands in `autopilot.py` and wire trend research + listing packets + offline-safe IndexNow into `run-daily`.
   - Author `.agents/skills/seo-geo-trend-publishing/SKILL.md` and `.agents/skills/subagent-listing-distribution/SKILL.md`.
   - Write `tests/test_distribution_and_day31.py`.
5. **M5 — 5-Page Dashboard, Sidecars, Learnings & Final Verification (R5)**:
   - Update `engine/dashboard.py` (SEO/GEO + live dev/AI trend telemetry across `pillar_a`/`pillar_b`/`pillar_c` + listing packet readiness panels, `write_static_dashboard` emitting `site/curriculum_ledger.json`, capping SSR `ledger_cards_html` to latest 16 cards in `static_mode=True`, `dashboard.js` hydrating/filtering/paginating from `./curriculum_ledger.json` with SSR DOM fallback under `file://`/minimal mocks, capping `sr_chart_rows_html` if needed so all 5 `site/dashboard*.html` stay `< 110 KB` and 0 backticks outside `<script>`).
   - Rebuild full static `site/` (retrofitting all 24 existing canonical posts + root SEO/GEO files + `site/curriculum_ledger.json` + `site/articles.json` + 5 dashboards) without overwriting live DB with synthetic test posts (use isolated temp dirs in tests).
   - Update `~/.gemini/config/sidecars/kofi-content-autopilot/sidecar.json` (adding `export.arxiv.org` and `api.indexnow.org`) & validate `faultless-daily-1usd-target/sidecar.json` (`CRON_TZ=Asia/Colombo`, zero `*` wildcards, `user_config.json` untouched).
   - Write `learning_proposal.md` at repo root.
   - Run full test suite (`41` existing + new unit + `tests/test_e2e_pipeline.py`) and route through `storage-sentinel-auditor`, `monetization-content-approver`, `automation-schedule-approver`, `qa-responsive-approver`, and `devops-gate-approver`.

---

## 4. Verification Plan

Every milestone and final release MUST pass these concrete checks (max 1 local test command at a time under `/Users/tharushanuwansara/.local/bin/agy-boost run-capped`):

1. **Zero-Dependency & Runtime Verification**:
   ```bash
   python3 --version
   python3 -c "import ast, pathlib, sys; std=sys.stdlib_module_names; loc={'engine','products','autopilot','tests'}; bad=[(str(p),a.name) for p in [*pathlib.Path('engine').glob('*.py'), pathlib.Path('autopilot.py')] for n in ast.walk(ast.parse(p.read_text())) if isinstance(n,ast.Import) for a in n.names if a.name.split('.')[0] not in std|loc]; assert not bad, bad; print('STDLIB_ONLY_OK')"
   ```
2. **Full Unit + E2E Test Suite**:
   ```bash
   /Users/tharushanuwansara/.local/bin/agy-boost run-capped python3 -m unittest discover -s tests -v
   ```
   Expected: all 41 existing tests (including `tests/test_omnichannel_and_experiment.py:675`, `tests/test_db_and_harvester.py:44,148`, `tests/test_publishers_and_cli.py:184,206`) + all new M2/M3/M4/E2E tests pass (`0` failures, `0` errors).
3. **CLI & SEO/GEO Live Smoke Checks (on built `site/` & `--offline`)**:
   ```bash
   python3 autopilot.py build-site --json
   python3 autopilot.py audit-seo-geo --json
   python3 autopilot.py research-trends --offline --json
   python3 autopilot.py list-articles --json
   python3 autopilot.py check-daily-target --json
   ```
   Also confirm `site/curriculum_ledger.json` and `site/articles.json` contain the full curriculum hydration/channel fields (`series_denominator`, `devto_live`, `whop_live`, `patreon_live`, `medium_live`, `substack_live`, `medium_url`, `medium_publication`, `substack_url`, `whop_site_url`), `post_html.count("<article") == 1`, `"<table" not in post_html`, `compute_series_day_for_date("2026-12-25", "2026-11-18") == 30`, and `compute_series_day_for_date("2026-12-25", "2026-11-18", clamp_30d=False) == 38`.
4. **Dashboard Size (`< 110 KB`) & Zero-Backtick Verification**:
   ```bash
   python3 -c "import pathlib, re; files=sorted(pathlib.Path('site').glob('dashboard*.html')); assert len(files)==5; [print(f.name, f.stat().st_size) or (None if f.stat().st_size < 110000 else (_ for _ in ()).throw(AssertionError(f))) or (None if re.sub(r'<script\b[^>]*>.*?</script>','',f.read_text(),flags=re.S|re.I).count('\`')==0 else (_ for _ in ()).throw(AssertionError(f))) for f in files]; print('DASHBOARD_GUARD_OK')"
   ```
5. **Sidecar JSON & Host Guardrail Verification**:
   - Validate JSON syntax, `CRON_TZ=Asia/Colombo`, presence of `export.arxiv.org` and `api.indexnow.org` in `kofi-content-autopilot/sidecar.json`, zero `*` wildcards in `agent_permissions.access_grants`, and clean `git status` (including `site/curriculum_ledger.json` in `site/*` deliverables) / unmodified `~/.gemini/config/user_config.json`.
   - Confirm zero references to external Playwright, `osascript.*Chrome`, or CAPTCHA bypassing across `engine/`, `autopilot.py`, `.agents/skills/`, and `tests/`.
   - Confirm APFS free disk space `>= 4.0 GiB` via `df -Pk /Users/tharushanuwansara/.gemini/antigravity/scratch`.
