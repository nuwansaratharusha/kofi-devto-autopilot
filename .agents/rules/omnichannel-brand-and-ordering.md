---
description: Faultless AI & Tharusha Nuwansara brand typography, pure wordmark header, 1:1 fine-art covers, Day 31+ scaling, and strict ascending Day 01 -> Day N curriculum ordering rules.
trigger: always_on
---

# Faultless AI & Tharusha Nuwansara — Brand, Cover & Ascending Curriculum Rules

1. **Strict Ascending Curriculum Order (`Day 01 -> Day N`) & Complete Structure**:
   - Always publish, stage, and drain backlogs across DEV.to, Medium, Patreon, Substack, and Whop Forum in **strict ascending `series_day` order (`01 -> N`)** — never `reversed(...)`.
   - Prefix syndicated titles as `[Day NN/{denom}] ...` via `series_day_denominator(day_num)` (preserving `[Day NN/30]` for Days `1..30`, `[Day NN/60]` for Days `31..60`, `[Day NN/90]` for Days `61..90`), include the ordered `01 -> N` curriculum navigator (with Forem `"series": None` so DEV.to never scrambles part numbers), and export complete structured tutorials rather than bare link stubs.
   - Keep 100% of the curriculum focused on the 3 Python & AI Reliability pillars (`pillar_a`: Fault-Tolerant AI & API Guardrails, `pillar_b`: Zero-Cost Backend, SQLite WAL Queues & Cron Automation, `pillar_c`: Idempotent Webhooks & Double-Entry Ledger Teardowns).
2. **Typography System (`Cinzel` Main + `Gilda Display` Secondary + `Inter` Prose)**:
   - `--font-main`: `"Cinzel", Georgia, serif` with positive tracking (`+0.03em` to `+0.06em`, never negative) on `Faultless AI`, nav tabs, topic kickers, section headers, and thumbnail Line 1 + brand signature.
   - `--font-secondary`: `"Gilda Display", Georgia, serif` (`font-weight: 400; font-style: normal`) on article headlines, plate captions, and thumbnail Line 2.
3. **Pure Header Wordmark vs. Cover Banner `[F]` Emblem**:
   - Website headers/footers must render ONLY the `Cinzel` wordmark `Faultless AI` with **zero** adjacent `[F]` `<img>` icon (`logo.png` is browser favicon only).
   - Keep the white rounded `[F]` emblem badge on the `1500x500` cover photo (`site/banner.png` & Whop Storefront cover banner).
4. **Creator Identity, X (`x.com`) Threads & Platform Routing**:
   - Operate **DEV.to** (`@tharushanuwansara`), **Medium** (`@nuwansarat`), **Patreon** (`NuwansaraT`), and **X** (`x.com`) as **`Tharusha Nuwansara`** (do not replace Patreon's profile photo). Route Medium drafts exclusively into tech publications (*The Repo*, *Stackademic*, *Towards AI*, *Level Up Coding*, *Python in Plain English*; `<= 3/24h`, unmetered canonical import) and DEV.to posts into Tier-1 tag communities (`<= 3/24h`).
   - Format **X (`x.com`)** packets (`channels["x"]` & `site/studio.html`) strictly as zero-hashtag `<= 280`-character posts: Post `1/2` pairs a `python3 -I` benchmark hook with the canonical URL, and Post `2/2` pairs a takeaway with at most `1` `utm_source=x` storefront URL (`<= 2` storefront links per article, `0` storefront links on HN/Reddit radar threads). Ground all 24h reach, follower, and `$1.00` probability forecasts deterministically in live SQLite `channel_metrics` and active asset counts.
5. **Unique Fine-Art Covers (`day01.jpg..day30.jpg` + Day 31+ `day31.svg+`)**:
   - Use 1:1 fine-art covers `art_plates/day01.jpg..day30.jpg` for Days `1..30`, and deterministic `1200x675` SVG plates `art_plates/day31.svg+` via `engine/art_catalog.py::resolve_cover_plate` for Day `31+` (never `% 30` collision).
   - Never repeat a thumbnail across articles or between the homepage Featured Hero and Gallery Grid, and never place HTML badges over `<img>` containers.
