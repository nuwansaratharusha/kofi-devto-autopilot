# Faultless AI — Zero-Ban Developer Community & Medium Publication Kit

## 1. Live Syndicated Links & Publication Submissions (`2026-12-05`)

- **Medium Day 18 Submission (`Stackademic` — `88K` followers, `Pending review`):**
  - Editor Draft: https://medium.com/p/3ec6c55d7310/edit
  - Shareable Draft Link: https://medium.com/@nuwansarat/zero-repeat-ai-agent-regressions-deterministic-shadow-eval-scoring-in-python-3ec6c55d7310
  - Canonical Source: https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/zero-repeat-ai-agent-regressions-deterministic-shadow-eval-scoring-in-2ab304/
- **Medium Story #1 (`@nuwansarat` — Approved & Live in `The Repo`, `27` claps):**
  https://medium.com/@nuwansarat/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-python-guardrails-7d76912ee351
- **Medium Story #2 (`@nuwansarat` — SQLite WAL Job Queue Cornerstone):**
  https://medium.com/@nuwansarat/replacing-redis-queue-with-a-180-line-transactional-sqlite-wal-job-broker-dead-letter-cli-ead2051ba51e
- **DEV.to (`Faultless AI` Org `#16720`):**
  https://dev.to/faultlessai/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-python-guardrails-3l4p
- **DEV.to Comment Engagement (`#5149751` reply to `@novarouter`):**
  https://dev.to/tharushanuwansara/comment/3nnbp
- **Patreon Public Post (`NuwansaraT` — emailed to all 29 followers):**
  https://www.patreon.com/NuwansaraT/posts/what-happens-ai-177201825

---

## 2. Medium Publication Status for `@nuwansarat` (`$0` Free / Un-Paywalled Funnel)

### Unlocked & Ready Inside Medium's `Submit to a publication -> Following` Menu
1. **Stackademic (`88K+` followers):** Followed & unlocked. Day 18 (*Zero Repeat AI Agent Regressions: Deterministic Shadow-Eval Scoring in Python*) is currently **Pending review**.
2. **CodeX (`medium.com/codex`):** Followed & unlocked for direct draft submission inside Medium (`Following -> Accepting submissions`). Optional backup email route: `codexsubmission@gmail.com` (`Subject: Article Submission`).
3. **The Repo (`medium.com/the-repo`):** Approved! Story #1 is already live inside `The Repo` (`16` presentations, `5` views, `27` claps).

### Optional 60-Second Manual Forms (Require Your Own Google/OAuth Login)
1. **Dev Genius (`blog.devgenius.io`):** Followed on Medium; external writer Google Form (`https://forms.gle/HXRRVFc7PDYiSbjr9`) requires Google sign-in (`accounts.google.com`):
   - Name: `Tharusha Nuwansara` | Handle: `@nuwansarat` | Email: `nuwansarat@gmail.com`
   - Profile: `https://medium.com/@nuwansarat`
   - Sample / Draft Link: `https://medium.com/@nuwansarat/zero-repeat-ai-agent-regressions-deterministic-shadow-eval-scoring-in-python-3ec6c55d7310`
2. **Towards AI (`120K+` AI engineers):** `https://contribute.towardsai.net`
3. **Level Up Coding / gitconnected (`200K+` developers):** Email `submit@gitconnected.com` (`Subject: Writer Request — @nuwansarat (Faultless AI)`).

---

## 3. Ready-to-Paste Reddit & Hacker News Posts (100% Anti-Spam Compliant)

> **Golden Rule for `r/Python`, `r/LLMDevs`, and Hacker News:** Never post a bare store link. Post the **actual engineering teardown + runnable benchmark numbers** first, with 1 clean link to the full benchmark at the bottom.

### A. `r/Python` / `r/LLMDevs` Text Post
**Title:**
`What happens when scripts farm multi-account free-tier AI quotas (and stopping it in ~95 lines of stdlib Python + SQLite WAL)`

**Body:**
```markdown
When you ship a public LLM endpoint or free playground, two bugs drain API budgets fast:

1. **Check-then-deduct race conditions:** Reading `credits >= cost` in Python before `UPDATE` lets parallel bursts overspend a single free tier by 5x–10x.
2. **Sybil account rotation on shared subnets:** Per-user quotas miss scripts spinning up 20–50 throwaway accounts across a single `/24` IPv4 block.

Instead of adding Redis + Lua scripts on a single-node backend, I benchmarked an atomic SQLite `WAL` + `BEGIN IMMEDIATE` spend guard using only Python 3.11+ stdlib (`sqlite3`, `ipaddress`, `hashlib`):

- Hashes `(user_id, req_id)` into an idempotent `request_ledger` so retried POSTs return cached verdicts without double-billing.
- Enforces both per-user free caps and `/24` CIDR hourly ceilings inside one atomic write transaction (`0.4–1.2 ms` total latency, `0` overdrafts under burst simulation).

Full runnable Python 3.11+ code & benchmark teardown (MIT-licensed, zero pip dependencies):
https://dev.to/faultlessai/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-python-guardrails-3l4p
```

### B. Hacker News (`https://news.ycombinator.com/submit`)
- **Title:** `Stopping Multi-Account AI Quota Farming with Atomic SQLite /24 Ledgers in Python`
- **URL:** `https://nuwansaratharusha.github.io/kofi-devto-autopilot/posts/what-happens-when-scripts-farm-multi-account-ai-quotas-pure-5a532c/`
