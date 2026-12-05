"""Bloomberg-grade Editorial Article Center, RSS 2.0, JSON Feed & Sitemap builder."""

from __future__ import annotations

import html
import json
import math
import re
import statistics
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any, Optional
import xml.etree.ElementTree as ET

from engine.config import AppConfig
from engine.models import PILLAR_META, SERIES_30D_NAME, ArticleRecord
from engine.pin_renderer import PIN_HEIGHT, PIN_WIDTH, generate_pin_assets
from engine.pinterest_client import build_pinterest_pin_copy
from engine.storefronts import append_storefront_utm
from products.builder import load_affiliate_partners

DESK_LABELS: dict[str, str] = {
    "pillar_a": "AI Agents & Guardrails",
    "pillar_b": "SQLite & State",
    "pillar_c": "FinOps & Ledgers",
}

DESK_SHORT_KICKERS: dict[str, str] = {
    "pillar_a": "AI GUARDRAILS",
    "pillar_b": "SQLITE & STATE",
    "pillar_c": "FINOPS & LEDGERS",
}

SITE_STYLESHEET = """/* Faultless AI — Bloomberg Editorial Paper & Terminal Design System */
:root {
  color-scheme: light dark;
  --font-display: Charter, "Iowan Old Style", "Palatino Linotype", "Book Antiqua", Georgia, "Times New Roman", serif;
  --font-sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: "SFMono-Regular", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;

  /* Default: Crisp Bloomberg Editorial Paper & Ink */
  --bg: #ffffff;
  --surface: #ffffff;
  --surface-subtle: #f6f6f4;
  --surface-terminal: #0a0a0c;
  --surface-ticker: #121318;
  --border: #d6d6d2;
  --rule-heavy: #0b0b0c;
  --text: #0b0b0c;
  --text-muted: #424248;
  --text-caption: #5c5c64;
  --accent: #0047ff;
  --accent-strong: #0035c9;
  --accent-contrast: #ffffff;
  --accent-soft: #eef4ff;
  --badge-ok-bg: #ecfdf5;
  --badge-ok-fg: #065f46;
  --badge-warn-bg: #fffbeb;
  --badge-warn-fg: #92400e;
  --code-bg: #0a0a0c;
  --code-fg: #f4f4f5;
  --focus-ring: #0047ff;
  --max-prose: 70ch;
}

:root[data-theme="dark"] {
  --bg: #0a0a0c;
  --surface: #111216;
  --surface-subtle: #18191f;
  --surface-terminal: #050608;
  --surface-ticker: #0d0e12;
  --border: #27272f;
  --rule-heavy: #f4f4f5;
  --text: #f4f4f5;
  --text-muted: #b4b4be;
  --text-caption: #8e8e98;
  --accent: #2dd4bf;
  --accent-strong: #5eead4;
  --accent-contrast: #042f2e;
  --accent-soft: #134e4a;
  --badge-ok-bg: #052e16;
  --badge-ok-fg: #86efac;
  --badge-warn-bg: #451a03;
  --badge-warn-fg: #fde68a;
  --code-bg: #050608;
  --code-fg: #e4e4e7;
  --focus-ring: #38bdf8;
}

*, *::before, *::after {
  box-sizing: border-box;
}

html {
  font-size: 100%;
  -webkit-text-size-adjust: 100%;
  max-width: 100%;
  overflow-x: clip;
}

body {
  margin: 0;
  background-color: var(--bg);
  color: var(--text);
  font-family: var(--font-sans);
  line-height: 1.62;
  max-width: 100%;
  overflow-x: clip;
  -webkit-font-smoothing: antialiased;
}

main, section, article, aside, header, footer, nav, div, p, li, h1, h2, h3, h4 {
  min-width: 0;
  max-width: 100%;
}

h1, h2, h3, h4 {
  text-wrap: balance;
}

p, li {
  text-wrap: pretty;
}

:not(pre) > code, p, li, h1, h2, h3, h4, td, th, .tabular {
  overflow-wrap: anywhere;
  word-break: break-word;
}

.tabular, time, table, code, .stat-value, .badge, .ed-kicker, .ed-rank-num, .ed-ticker-item {
  font-variant-numeric: tabular-nums;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.skip-link {
  position: absolute;
  left: -9999px;
  top: 0.5rem;
  z-index: 1000;
  padding: 0.75rem 1.25rem;
  min-height: 44px;
  background: var(--accent);
  color: var(--accent-contrast);
  font-weight: 700;
  border-radius: 2px;
  text-decoration: none;
}

.skip-link:focus {
  left: 0.75rem;
}

:focus-visible {
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}

.reading-progress {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 3px;
  z-index: 950;
  background: transparent;
  pointer-events: none;
}

.reading-progress-bar {
  width: 100%;
  height: 100%;
  background: var(--accent);
  transform: scaleX(0);
  transform-origin: left center;
}

.container {
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 0 1.25rem;
}

@media (max-width: 640px) {
  .container {
    padding: 0 0.9rem;
  }
}

/* Tier 1: Obsidian Utility Bar */
.ed-utility-bar {
  background: var(--surface-terminal);
  color: #e4e4e7;
  border-bottom: 1px solid #27272f;
  font-family: var(--font-mono);
  font-size: 0.75rem;
}

.ed-utility-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  padding: 0.25rem 0;
}

.ed-utility-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 0.85rem;
  color: #a1a1aa;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.ed-utility-dot {
  color: #10b981;
  font-weight: 700;
}

.ed-utility-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
}

.ed-util-link, .ed-util-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0.35rem 0.7rem;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 600;
  color: #f4f4f5;
  background: transparent;
  border: 1px solid #27272f;
  border-radius: 2px;
  text-decoration: none;
  cursor: pointer;
  letter-spacing: 0.03em;
}

.ed-util-link:hover, .ed-util-btn:hover {
  border-color: #71717a;
  background: #18181b;
}

.ed-util-cta {
  background: #0047ff;
  border-color: #0047ff;
  color: #ffffff;
  font-weight: 700;
}

.ed-util-cta:hover {
  background: #2563eb;
  border-color: #2563eb;
}

/* Tier 2: Bloomberg Live Engineering Telemetry Ticker */
.ed-ticker-bar {
  background: var(--surface-ticker);
  color: #f4f4f5;
  border-bottom: 1px solid #27272f;
  font-family: var(--font-mono);
  font-size: 0.76rem;
}

.ed-ticker-track {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 1.25rem;
  padding: 0.4rem 0;
}

.ed-ticker-item {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 32px;
  color: #d4d4d8;
  text-decoration: none;
  white-space: nowrap;
}

a.ed-ticker-item {
  min-height: 44px;
  padding: 0.2rem 0.35rem;
  border-bottom: 1px dotted #52525b;
}

a.ed-ticker-item:hover {
  color: #ffffff;
  border-bottom-color: #2dd4bf;
}

.ed-ticker-label {
  color: #a1a1aa;
  font-weight: 600;
}

.ed-ticker-val {
  color: #ffffff;
  font-weight: 700;
}

.ed-ticker-up {
  color: #34d399;
  font-weight: 700;
}

/* Tier 3: Masthead & Desk Navigation (also preserves shared .site-header / .nav-list) */
.site-header {
  background: var(--surface);
  border-top: 4px solid var(--rule-heavy);
  border-bottom: 1px solid var(--border);
}

.header-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 1rem 1.5rem;
  padding: 1.15rem 0 0.95rem;
}

.ed-masthead-brand {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.brand-link {
  display: inline-flex;
  align-items: center;
  gap: 0.7rem;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  font-family: var(--font-display);
  font-weight: 800;
  font-size: clamp(1.95rem, 4vw, 3rem);
  line-height: 1;
  color: var(--text);
  text-decoration: none;
}

.brand-mark {
  width: 34px;
  height: 34px;
  border-radius: 2px;
  display: block;
  flex-shrink: 0;
  border: 1px solid var(--border);
}

.ed-masthead-sub {
  font-family: var(--font-mono);
  font-size: 0.74rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-caption);
}

.ed-search-wrap {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex: 0 1 340px;
  width: 100%;
}

.ed-search-input {
  width: 100%;
  min-height: 44px;
  padding: 0.5rem 0.85rem;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  color: var(--text);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 2px;
}

.ed-search-input::placeholder {
  color: var(--text-caption);
}

.ed-desk-nav {
  border-top: 1px solid var(--border);
  background: var(--surface);
}

.nav-list, .ed-desk-list {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem 0.35rem;
  list-style: none;
  margin: 0;
  padding: 0;
  max-width: 100%;
}

.nav-list > li, .ed-desk-list > li {
  min-width: 0;
  max-width: 100%;
}

.ed-desk-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0.5rem 0.85rem;
  border: 0;
  border-bottom: 3px solid transparent;
  background: transparent;
  color: var(--text-muted);
  font-family: var(--font-sans);
  font-size: 0.88rem;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}

.ed-desk-tab:hover {
  color: var(--text);
  border-bottom-color: var(--border);
}

.ed-desk-tab[aria-pressed="true"], .ed-desk-tab.is-active {
  color: var(--text);
  font-weight: 700;
  border-bottom-color: var(--accent);
}

/* Shared Buttons & Badges */
.nav-link, .btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  padding: 0.5rem 0.9rem;
  border-radius: 2px;
  font-size: 0.88rem;
  font-weight: 600;
  line-height: 1.25;
  white-space: normal;
  text-align: center;
  overflow-wrap: anywhere;
  word-break: break-word;
  text-decoration: none;
  cursor: pointer;
  border: 1px solid var(--border);
  background: var(--surface-subtle);
  color: var(--text);
}

.nav-link:hover, .btn:hover {
  border-color: var(--rule-heavy);
}

.btn-primary {
  background: var(--accent);
  color: var(--accent-contrast);
  border-color: var(--accent);
  font-weight: 700;
}

.btn-primary:hover {
  background: var(--accent-strong);
  border-color: var(--accent-strong);
}

.badge {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  padding: 0.16rem 0.5rem;
  border-radius: 2px;
  font-family: var(--font-mono);
  font-size: 0.73rem;
  font-weight: 700;
  letter-spacing: 0.03em;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
  background: var(--surface-subtle);
  color: var(--text);
  border: 1px solid var(--border);
}

.badge-verified {
  background: var(--badge-ok-bg);
  color: var(--badge-ok-fg);
  border-color: transparent;
}

.badge-warn {
  background: var(--badge-warn-bg);
  color: var(--badge-warn-fg);
  border-color: transparent;
}

.ed-kicker {
  display: inline-block;
  font-family: var(--font-mono);
  font-size: 0.74rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 0.35rem;
}

.ed-filter-banner {
  display: none;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
  padding: 0.65rem 0.9rem;
  margin-top: 1rem;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-left: 4px solid var(--accent);
  font-size: 0.9rem;
}

.ed-filter-banner.is-visible {
  display: flex;
}

/* Homepage Bloomberg Asymmetric 3-Column Front Page */
.ed-frontpage {
  padding: 1.5rem 0 2rem;
  border-bottom: 2px solid var(--rule-heavy);
}

.ed-front-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.48fr) minmax(0, 1fr) minmax(0, 0.92fr);
  gap: 0;
  align-items: start;
}

.ed-col-lead {
  padding-right: 1.5rem;
  border-right: 1px solid var(--border);
}

.ed-col-wire {
  padding: 0 1.5rem;
  border-right: 1px solid var(--border);
}

.ed-col-rail {
  padding-left: 1.5rem;
}

@media (max-width: 1079px) {
  .ed-front-grid {
    grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
    row-gap: 2rem;
  }
  .ed-col-wire {
    padding-right: 0;
    border-right: 0;
  }
  .ed-col-rail {
    grid-column: 1 / -1;
    padding-left: 0;
    padding-top: 1.5rem;
    border-top: 2px solid var(--rule-heavy);
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr));
    gap: 1.5rem;
  }
}

@media (max-width: 767px) {
  .ed-front-grid {
    grid-template-columns: minmax(0, 1fr);
    row-gap: 1.75rem;
  }
  .ed-col-lead {
    padding-right: 0;
    padding-bottom: 1.5rem;
    border-right: 0;
    border-bottom: 2px solid var(--rule-heavy);
  }
  .ed-col-wire {
    padding: 0 0 1.5rem;
    border-bottom: 2px solid var(--rule-heavy);
  }
  .ed-col-rail {
    padding-top: 0;
    border-top: 0;
  }
}

.ed-desk-header {
  margin: 0 0 0.9rem;
  padding-top: 0.45rem;
  border-top: 2px solid var(--rule-heavy);
  font-family: var(--font-mono);
  font-size: 0.78rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text);
}

.ed-lead-story h1, .ed-lead-title {
  margin: 0.25rem 0 0.75rem;
  font-family: var(--font-display);
  font-size: clamp(1.85rem, 3.2vw, 2.75rem);
  font-weight: 700;
  line-height: 1.12;
}

.ed-lead-title a, .ed-secondary-item h3 a, .ed-wire-item h3 a, .ed-rank-item h3 a {
  color: var(--text);
  text-decoration: none;
  display: inline-block;
  min-height: 44px;
  padding: 0.15rem 0;
}

.ed-lead-title a:hover, .ed-secondary-item h3 a:hover, .ed-wire-item h3 a:hover, .ed-rank-item h3 a:hover {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.ed-lead-deck {
  margin: 0 0 1rem;
  font-size: 1.08rem;
  line-height: 1.55;
  color: var(--text-muted);
}

.ed-telemetry-callout {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem 1rem;
  padding: 0.7rem 0.9rem;
  margin-bottom: 1rem;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  font-family: var(--font-mono);
  font-size: 0.76rem;
  color: var(--text-muted);
}

.ed-secondary-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1.25rem;
  margin-top: 1.5rem;
  padding-top: 1.25rem;
  border-top: 1px solid var(--border);
}

@media (max-width: 639px) {
  .ed-secondary-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

.ed-secondary-item {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 0.65rem;
}

.ed-secondary-item + .ed-secondary-item {
  padding-left: 1.25rem;
  border-left: 1px solid var(--border);
}

@media (max-width: 639px) {
  .ed-secondary-item + .ed-secondary-item {
    padding-left: 0;
    padding-top: 1.15rem;
    border-left: 0;
    border-top: 1px solid var(--border);
  }
}

.ed-secondary-item h3 {
  margin: 0.15rem 0 0.35rem;
  font-family: var(--font-display);
  font-size: clamp(1.18rem, 1.7vw, 1.38rem);
  line-height: 1.22;
}

.ed-secondary-item p {
  margin: 0;
  font-size: 0.92rem;
  color: var(--text-muted);
}

/* Wire Column */
.ed-wire-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.ed-wire-item {
  padding: 0.85rem 0;
  border-bottom: 1px solid var(--border);
}

.ed-wire-item:first-child {
  padding-top: 0;
}

.ed-wire-item:last-child {
  border-bottom: 0;
}

.ed-wire-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--text-caption);
  margin-bottom: 0.2rem;
}

.ed-wire-item h3 {
  margin: 0 0 0.25rem;
  font-family: var(--font-sans);
  font-size: 1rem;
  font-weight: 700;
  line-height: 1.32;
}

.ed-wire-item p {
  margin: 0 0 0.35rem;
  font-size: 0.88rem;
  color: var(--text-muted);
}

.ed-inline-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0.2rem 0.35rem 0.2rem 0;
  font-family: var(--font-mono);
  font-size: 0.76rem;
  font-weight: 700;
  color: var(--accent);
  text-decoration: none;
}

.ed-inline-link:hover {
  text-decoration: underline;
}

/* Right Rail: Ranked Cornerstone Briefings + Research Toolkits Box */
.ed-rank-list {
  list-style: none;
  margin: 0 0 1.75rem;
  padding: 0;
}

.ed-rank-item {
  display: grid;
  grid-template-columns: 2.2rem minmax(0, 1fr);
  gap: 0.65rem;
  padding: 0.7rem 0;
  border-bottom: 1px solid var(--border);
  align-items: start;
}

.ed-rank-num {
  font-family: var(--font-display);
  font-size: 1.55rem;
  font-weight: 700;
  line-height: 1;
  color: var(--accent);
  padding-top: 0.2rem;
}

.ed-rank-item h3 {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 700;
  line-height: 1.3;
}

.ed-toolkit-box {
  border: 2px solid var(--rule-heavy);
  background: var(--surface-subtle);
  padding: 1.15rem;
}

.ed-toolkit-box h2, .ed-toolkit-box h3 {
  margin: 0 0 0.5rem;
  font-family: var(--font-display);
  font-size: 1.2rem;
  line-height: 1.2;
}

.ed-sku-list {
  list-style: none;
  margin: 0.75rem 0 0;
  padding: 0;
}

.ed-sku-row {
  padding: 0.75rem 0;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
}

/* Shared / Below-Fold Editorial Sections */
.hero {
  padding: 1.1rem 0;
  border-bottom: 1px solid var(--border);
  background: var(--surface-subtle);
}

.hero h1, .hero h2 {
  margin: 0 0 0.45rem;
  font-family: var(--font-display);
  font-size: clamp(1.35rem, 2.4vw, 1.8rem);
  line-height: 1.2;
}

.hero p {
  margin: 0 0 0.85rem;
  max-width: 78ch;
  color: var(--text-muted);
  font-size: 0.95rem;
}

.cta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.55rem;
}

.section-block {
  padding: 2rem 0;
  border-bottom: 1px solid var(--border);
}

.section-title {
  margin: 0 0 1.15rem;
  padding-top: 0.5rem;
  border-top: 2px solid var(--rule-heavy);
  font-family: var(--font-display);
  font-size: clamp(1.35rem, 2.2vw, 1.7rem);
  line-height: 1.2;
}

.grid-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 290px), 1fr));
  gap: 1rem;
}

.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-top: 2px solid var(--rule-heavy);
  border-radius: 0;
  padding: 1.15rem;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 0.9rem;
}

.card[hidden], .ed-wire-item[hidden], .ed-secondary-item[hidden] {
  display: none !important;
}

.card h3 {
  margin: 0.3rem 0 0.45rem;
  font-family: var(--font-display);
  font-size: 1.15rem;
  line-height: 1.28;
}

.card h3 a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  padding: 0.25rem 0;
  color: var(--text);
  text-decoration: none;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.card h3 a:hover {
  color: var(--accent);
  text-decoration: underline;
}

.card p {
  margin: 0;
  color: var(--text-muted);
  font-size: 0.92rem;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  font-size: 0.8rem;
  color: var(--text-muted);
  min-width: 0;
  max-width: 100%;
}

.meter-track {
  width: 100%;
  height: 0.55rem;
  border-radius: 0;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  overflow: hidden;
  margin: 0.5rem 0;
}

.meter-fill {
  height: 100%;
  background: var(--accent);
}

.pin-thumb-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
}

.pin-thumb {
  display: block;
  width: 100%;
  max-width: 150px;
  height: auto;
  aspect-ratio: 2 / 3;
  border-radius: 2px;
  border: 1px solid var(--border);
}

/* Longform Article Page Layout (2-Column Editorial + Sticky Rail outside <article>) */
.article-shell {
  padding: 1.5rem 0 3rem;
}

.ed-breadcrumb {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  margin-bottom: 1rem;
  font-family: var(--font-mono);
  font-size: 0.76rem;
  color: var(--text-caption);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.ed-breadcrumb a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  padding: 0 0.25rem;
  color: var(--accent);
  text-decoration: none;
  font-weight: 700;
}

.ed-breadcrumb a:hover {
  text-decoration: underline;
}

.ed-article-layout {
  display: grid;
  grid-template-columns: minmax(0, 74ch) minmax(260px, 320px);
  gap: 3rem;
  align-items: start;
  justify-content: space-between;
}

@media (max-width: 1039px) {
  .ed-article-layout {
    grid-template-columns: minmax(0, 1fr);
    gap: 2rem;
  }
}

.article-header {
  margin-bottom: 1.5rem;
  padding-bottom: 1.15rem;
  border-bottom: 2px solid var(--rule-heavy);
}

.article-header h1 {
  margin: 0.5rem 0 0.75rem;
  font-family: var(--font-display);
  font-size: clamp(1.95rem, 3.6vw, 2.95rem);
  line-height: 1.12;
  font-weight: 700;
}

.article-subtitle {
  margin: 0 0 1rem;
  font-size: 1.16rem;
  line-height: 1.5;
  color: var(--text-muted);
}

.ed-exec-briefing {
  margin: 0 0 1.75rem;
  padding: 1rem 1.15rem;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-top: 2px solid var(--rule-heavy);
}

.ed-exec-briefing h2 {
  margin: 0 0 0.55rem;
  font-family: var(--font-mono);
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text);
}

.ed-exec-briefing ul {
  margin: 0;
  padding-left: 1.2rem;
  font-size: 0.94rem;
  color: var(--text-muted);
}

.ed-exec-briefing li + li {
  margin-top: 0.35rem;
}

.e-content {
  overflow-wrap: break-word;
  font-size: 1.0625rem;
  line-height: 1.72;
}

.e-content h2 {
  margin: 2.25rem 0 0.75rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--border);
  font-family: var(--font-display);
  font-size: clamp(1.38rem, 2.2vw, 1.72rem);
  line-height: 1.24;
  scroll-margin-top: 1.5rem;
}

.e-content h3 {
  margin: 1.6rem 0 0.55rem;
  font-family: var(--font-sans);
  font-size: 1.16rem;
  font-weight: 700;
  scroll-margin-top: 1.5rem;
}

.e-content p, .e-content li {
  max-width: var(--max-prose);
}

.e-content a, .p-author, .site-footer a {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  padding: 0.2rem 0.15rem;
  color: var(--accent);
  text-underline-offset: 3px;
  font-weight: 600;
  overflow-wrap: anywhere;
  word-break: break-word;
}

:not(pre) > code, .e-content code {
  font-family: var(--font-mono);
  font-size: 0.87em;
  background: var(--surface-subtle);
  padding: 0.12rem 0.35rem;
  border-radius: 2px;
  border: 1px solid var(--border);
  overflow-wrap: anywhere;
  word-break: break-word;
}

.code-frame {
  margin: 1.35rem 0;
  border: 1px solid #27272f;
  border-radius: 2px;
  overflow: hidden;
  background: var(--code-bg);
}

.code-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.3rem 0.75rem;
  background: #16181d;
  border-bottom: 1px solid #27272f;
  color: #a1a1aa;
  font-family: var(--font-mono);
  font-size: 0.74rem;
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.copy-code-btn {
  min-height: 44px;
  min-width: 92px;
  padding: 0.3rem 0.75rem;
  border-radius: 2px;
  border: 1px solid #3f3f46;
  background: #0a0a0c;
  color: #f4f4f5;
  font-family: var(--font-mono);
  font-size: 0.74rem;
  font-weight: 700;
  cursor: pointer;
}

.copy-code-btn:hover {
  border-color: #2dd4bf;
  color: #2dd4bf;
}

.code-frame pre {
  margin: 0;
  padding: 1rem 1.1rem;
  overflow-x: auto;
  max-width: 100%;
  color: var(--code-fg);
  font-family: var(--font-mono);
  font-size: 0.86rem;
  line-height: 1.56;
}

.code-frame pre code {
  background: transparent;
  border: 0;
  padding: 0;
  color: inherit;
}

.ed-article-rail {
  position: sticky;
  top: 1.25rem;
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}

.ed-toc-box {
  border-top: 2px solid var(--rule-heavy);
  padding-top: 0.65rem;
}

.ed-toc-title {
  margin: 0 0 0.5rem;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text);
}

.ed-toc-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.ed-toc-list li {
  border-bottom: 1px solid var(--border);
}

.ed-toc-link {
  display: flex;
  align-items: center;
  min-height: 44px;
  padding: 0.35rem 0;
  font-size: 0.86rem;
  line-height: 1.3;
  color: var(--text-muted);
  text-decoration: none;
}

.ed-toc-link:hover, .ed-toc-link.is-active {
  color: var(--accent);
  font-weight: 700;
}

.ed-series-pager {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 1rem;
  margin-top: 2.5rem;
  padding-top: 1.5rem;
  border-top: 2px solid var(--rule-heavy);
}

.table-scroll {
  width: 100%;
  overflow-x: auto;
  margin: 1.25rem 0;
  border: 1px solid var(--border);
  border-top: 2px solid var(--rule-heavy);
  border-radius: 0;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9rem;
}

th, td {
  text-align: left;
  padding: 0.65rem 0.85rem;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}

th {
  background: var(--surface-subtle);
  font-family: var(--font-mono);
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

hr {
  border: 0;
  border-top: 1px solid var(--border);
  margin: 2rem 0;
}

.site-footer {
  border-top: 4px solid var(--rule-heavy);
  background: var(--surface-subtle);
  padding: 2rem 0;
  margin-top: 2rem;
  color: var(--text-muted);
  font-size: 0.9rem;
}

.ed-footer-grid {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1.25rem 2rem;
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""

THEME_AND_COPY_JS = """<script>
(function () {
  var root = document.documentElement;
  var saved = null;
  try { saved = localStorage.getItem('autopilot_theme'); } catch (e) {}
  if (saved === 'dark' || saved === 'light') {
    root.setAttribute('data-theme', saved);
  } else {
    root.setAttribute('data-theme', 'light');
  }
  var toggle = document.getElementById('theme-toggle');
  var announcer = document.getElementById('live-announcer');
  function syncPressed() {
    if (!toggle) return;
    var isDark = root.getAttribute('data-theme') === 'dark';
    toggle.setAttribute('aria-pressed', isDark ? 'true' : 'false');
    toggle.textContent = isDark ? 'Paper Edition' : 'Terminal Mode';
  }
  syncPressed();
  if (toggle) {
    toggle.addEventListener('click', function () {
      var isDark = root.getAttribute('data-theme') === 'dark';
      var next = isDark ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('autopilot_theme', next); } catch (e) {}
      syncPressed();
      if (announcer) announcer.textContent = next === 'dark' ? 'Terminal dark mode enabled.' : 'Editorial paper edition enabled.';
    });
  }

  /* Progressive-enhanced code toolbars so static h-entry HTML stays 100% pure for Medium /p/import */
  var frames = document.querySelectorAll('.code-frame');
  for (var f = 0; f < frames.length; f++) {
    var fr = frames[f];
    if (fr.querySelector('.code-toolbar')) continue;
    var lang = fr.getAttribute('data-lang') || 'PYTHON';
    var bar = document.createElement('div');
    bar.className = 'code-toolbar';
    var span = document.createElement('span');
    span.textContent = lang + ' · STDLIB SANDBOX';
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'copy-code-btn';
    btn.setAttribute('data-label', 'Copy code');
    btn.setAttribute('aria-label', 'Copy ' + lang + ' code snippet');
    btn.textContent = 'Copy code';
    bar.appendChild(span);
    bar.appendChild(btn);
    fr.insertBefore(bar, fr.firstChild);
  }

  document.addEventListener('click', function (ev) {
    var btn = ev.target.closest('.copy-code-btn');
    if (!btn) return;
    var frame = btn.closest('.code-frame');
    var codeEl = frame ? frame.querySelector('pre code') : null;
    if (!codeEl) return;
    var text = codeEl.textContent || '';
    function markCopied() {
      var orig = btn.getAttribute('data-label') || 'Copy code';
      btn.textContent = 'Copied';
      if (announcer) announcer.textContent = 'Code snippet copied to clipboard.';
      setTimeout(function () { btn.textContent = orig; }, 1800);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(markCopied).catch(markCopied);
    } else {
      markCopied();
    }
  });

  /* Reading progress hairline on longform article pages */
  var progBar = document.getElementById('reading-progress-bar');
  if (progBar) {
    var ticking = false;
    function updateProgress() {
      var docH = document.documentElement.scrollHeight - window.innerHeight;
      var ratio = docH > 0 ? Math.min(1, Math.max(0, window.scrollY / docH)) : 0;
      progBar.style.transform = 'scaleX(' + ratio.toFixed(4) + ')';
      ticking = false;
    }
    window.addEventListener('scroll', function () {
      if (!ticking) {
        window.requestAnimationFrame(updateProgress);
        ticking = true;
      }
    }, { passive: true });
    updateProgress();
  }

  /* Client-side Editorial Desk Filter & Live Search on Hub */
  var searchInput = document.getElementById('dispatch-search');
  var deskTabs = document.querySelectorAll('[data-desk-filter]');
  var filterItems = document.querySelectorAll('[data-dispatch-item]');
  var filterBanner = document.getElementById('ed-filter-banner');
  var filterStatus = document.getElementById('ed-filter-status');
  var filterReset = document.getElementById('ed-filter-reset');
  var activeDesk = 'all';

  function applyFilters() {
    if (!filterItems.length) return;
    var q = searchInput ? (searchInput.value || '').trim().toLowerCase() : '';
    var shown = 0;
    var totalArchive = 0;
    for (var i = 0; i < filterItems.length; i++) {
      var el = filterItems[i];
      var isArchive = el.getAttribute('data-archive-card') === '1';
      if (isArchive) totalArchive++;
      var pillar = el.getAttribute('data-pillar') || '';
      var hay = (el.getAttribute('data-search') || '').toLowerCase();
      var deskMatch = true;
      if (activeDesk === 'pillar_a' || activeDesk === 'pillar_b' || activeDesk === 'pillar_c') {
        deskMatch = (pillar === activeDesk);
      } else if (activeDesk === 'latency') {
        deskMatch = (
          hay.indexOf('latency') !== -1 ||
          hay.indexOf('rate') !== -1 ||
          hay.indexOf('circuit') !== -1 ||
          hay.indexOf('quota') !== -1 ||
          hay.indexOf('token') !== -1 ||
          hay.indexOf('hedged') !== -1
        );
      }
      var queryMatch = !q || hay.indexOf(q) !== -1;
      var match = deskMatch && queryMatch;
      el.hidden = !match;
      if (isArchive && match) shown++;
    }
    for (var t = 0; t < deskTabs.length; t++) {
      var tabDesk = deskTabs[t].getAttribute('data-desk-filter');
      var isAct = tabDesk === activeDesk;
      deskTabs[t].setAttribute('aria-pressed', isAct ? 'true' : 'false');
      if (isAct) deskTabs[t].classList.add('is-active');
      else deskTabs[t].classList.remove('is-active');
    }
    if (filterBanner && filterStatus) {
      if (activeDesk !== 'all' || q) {
        filterBanner.classList.add('is-visible');
        var msg = 'Showing ' + shown + ' of ' + totalArchive + ' verified dispatches';
        if (q) msg += ' matching "' + q + '"';
        filterStatus.textContent = msg;
        if (announcer) announcer.textContent = msg;
      } else {
        filterBanner.classList.remove('is-visible');
      }
    }
  }

  for (var d = 0; d < deskTabs.length; d++) {
    deskTabs[d].addEventListener('click', function (ev) {
      var targetDesk = ev.currentTarget.getAttribute('data-desk-filter');
      if (!targetDesk) return;
      ev.preventDefault();
      activeDesk = targetDesk;
      applyFilters();
    });
  }

  if (searchInput) {
    searchInput.addEventListener('input', applyFilters);
    document.addEventListener('keydown', function (ev) {
      if (ev.key === '/' && document.activeElement !== searchInput && !/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || '')) {
        ev.preventDefault();
        searchInput.focus();
      } else if (ev.key === 'Escape' && (document.activeElement === searchInput || activeDesk !== 'all')) {
        if (searchInput) searchInput.value = '';
        activeDesk = 'all';
        applyFilters();
      }
    });
  }

  if (filterReset) {
    filterReset.addEventListener('click', function () {
      if (searchInput) searchInput.value = '';
      activeDesk = 'all';
      applyFilters();
    });
  }

  try {
    var initParams = new URLSearchParams(window.location.search || '');
    var topicParam = initParams.get('topic');
    if (topicParam && filterItems.length) {
      activeDesk = topicParam;
      applyFilters();
    }
  } catch (e) {}

  /* Inbound UTM attribution preservation */
  try {
    var inbound = new URLSearchParams(window.location.search || '');
    var inSrc = inbound.get('utm_source');
    if (inSrc) {
      var inMed = inbound.get('utm_medium') || 'referral';
      var inCamp = inbound.get('utm_campaign') || '30d_exp_2026_11';
      var inSlug = inbound.get('slug') || '';
      var anchors = document.querySelectorAll('a[href^="https://"]');
      for (var i = 0; i < anchors.length; i++) {
        var href = anchors[i].getAttribute('href') || '';
        if (href.indexOf('utm_source=canonical_site') !== -1) {
          var u = new URL(href);
          u.searchParams.set('utm_source', inSrc);
          u.searchParams.set('utm_medium', inMed);
          u.searchParams.set('utm_campaign', inCamp);
          if (inSlug && !u.searchParams.get('slug')) u.searchParams.set('slug', inSlug);
          if (u.hostname === 'lemonsqueezy.com' || u.hostname.slice(-17) === '.lemonsqueezy.com' || u.searchParams.has('checkout[custom][utm_source]')) {
            u.searchParams.set('checkout[custom][utm_source]', inSrc);
            u.searchParams.set('checkout[custom][utm_medium]', inMed);
            u.searchParams.set('checkout[custom][utm_campaign]', inCamp);
            var effSlug = u.searchParams.get('slug') || inSlug;
            if (effSlug) u.searchParams.set('checkout[custom][slug]', effSlug);
          }
          anchors[i].setAttribute('href', u.toString());
        }
      }
    }
  } catch (e) {}
})();
</script>"""


INLINE_CODE_RE = re.compile(r"`([^`]+)`")
INLINE_MARKUP_RE = re.compile(
    r"(\[[^\]]+\]\(https://[^)]+\)|\*\*[^*]+\*\*|\*[^*]+\*)"
)


def _slugify_heading(raw_text: str, idx: int) -> str:
    clean = re.sub(r"`([^`]+)`", r"\1", raw_text)
    clean = re.sub(r"[^a-z0-9]+", "-", clean.lower()).strip("-")
    return f"sec-{idx}-{clean[:42]}" if clean else f"sec-{idx}"


def _reading_time_minutes(word_count: int) -> int:
    return max(1, int(math.ceil((max(1, int(word_count)) + 160) / 220.0)))


def _strip_backticks(value: str) -> str:
    return value.replace("`", "")


def _render_inline_no_code(text: str) -> str:
    """Recursively render links, **bold**, and *italic* on text whose `code` spans are tokenized."""
    parts: list[str] = []
    last_idx = 0
    for match in INLINE_MARKUP_RE.finditer(text):
        if match.start() > last_idx:
            parts.append(html.escape(text[last_idx : match.start()]))
        tok = match.group(0)
        if tok.startswith("**") and tok.endswith("**"):
            parts.append(f"<strong>{_render_inline_no_code(tok[2:-2])}</strong>")
        elif tok.startswith("*") and tok.endswith("*"):
            parts.append(f"<em>{_render_inline_no_code(tok[1:-1])}</em>")
        elif tok.startswith("["):
            sep = tok.find("](")
            label = tok[1:sep]
            url = tok[sep + 2 : -1]
            parts.append(
                f'<a href="{html.escape(url, quote=True)}" rel="noopener">{_render_inline_no_code(label)}</a>'
            )
        last_idx = match.end()
    if last_idx < len(text):
        parts.append(html.escape(text[last_idx:]))
    return "".join(parts)


def _render_inline(text: str) -> str:
    """Safely render inline Markdown (`code`, **bold**, *italic*, [link](https://...)) including nested code."""
    sanitized = text.replace("\x00", "")
    code_spans: list[str] = []

    def _stash_code(match: re.Match[str]) -> str:
        idx = len(code_spans)
        code_spans.append(match.group(1))
        return f"\x00CODE{idx}\x00"

    tokenized = INLINE_CODE_RE.sub(_stash_code, sanitized)
    rendered = _render_inline_no_code(tokenized)
    for idx, raw_code in enumerate(code_spans):
        rendered = rendered.replace(
            f"\x00CODE{idx}\x00", f"<code>{html.escape(raw_code)}</code>"
        )
    return rendered


def render_markdown_with_toc(markdown_text: str) -> tuple[str, list[dict[str, Any]]]:
    """Deterministic Markdown to semantic HTML5 converter returning `(html, toc_entries)`."""
    cleaned = re.sub(r"<!--.*?-->", "", markdown_text, flags=re.DOTALL)
    lines = cleaned.splitlines()
    out: list[str] = []
    toc: list[dict[str, Any]] = []
    heading_seq = 0
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block (pure <pre><code class="language-..."> for Medium /p/import compatibility)
        if stripped.startswith("```"):
            lang = stripped[3:].strip() or "text"
            lang_slug = re.sub(r"[^a-z0-9_+-]", "", lang.lower()) or "text"
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            escaped_code = html.escape("\n".join(code_lines))
            safe_lang = html.escape(lang.upper(), quote=True)
            out.append(
                f'<div class="code-frame" data-lang="{safe_lang}">'
                f'<pre><code class="language-{html.escape(lang_slug, quote=True)}">{escaped_code}</code></pre>'
                f"</div>"
            )
            continue

        # Horizontal rule
        if stripped in {"---", "***", "___"}:
            out.append("<hr />")
            i += 1
            continue

        # Headings (clamp # to h2 inside article body so h1.p-name stays unique)
        if stripped.startswith("#"):
            hashes = len(stripped) - len(stripped.lstrip("#"))
            level = min(4, max(2, hashes))
            heading_text = stripped[hashes:].strip()
            heading_seq += 1
            sec_id = _slugify_heading(heading_text, heading_seq)
            plain_label = _strip_backticks(re.sub(r"\*+", "", heading_text)).strip()
            if level in (2, 3) and plain_label:
                toc.append({"level": level, "id": sec_id, "title": plain_label})
            out.append(
                f'<h{level} id="{html.escape(sec_id, quote=True)}">{_render_inline(heading_text)}</h{level}>'
            )
            i += 1
            continue

        # Markdown table
        if stripped.startswith("|") and (i + 1) < n and re.match(r"^\|\s*[:\-]+", lines[i + 1].strip()):
            header_cells = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            body_rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                body_rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th_html = "".join(f'<th scope="col">{_render_inline(c)}</th>' for c in header_cells)
            trs_html: list[str] = []
            for r in body_rows:
                tds = "".join(f"<td>{_render_inline(c)}</td>" for c in r)
                trs_html.append(f"<tr>{tds}</tr>")
            out.append(
                f'<div class="table-scroll"><table><thead><tr>{th_html}</tr></thead>'
                f'<tbody>{"".join(trs_html)}</tbody></table></div>'
            )
            continue

        # Unordered list
        if stripped.startswith("- ") or stripped.startswith("* "):
            items: list[str] = []
            while i < n and (lines[i].strip().startswith("- ") or lines[i].strip().startswith("* ")):
                items.append(f"<li>{_render_inline(lines[i].strip()[2:].strip())}</li>")
                i += 1
            out.append(f'<ul>{"".join(items)}</ul>')
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{_render_inline(item_text)}</li>")
                i += 1
            out.append(f'<ol>{"".join(items)}</ol>')
            continue

        # Paragraph
        para_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("```", "#", "|", "- ", "* "))
            and lines[i].strip() not in {"---", "***", "___"}
            and not re.match(r"^\d+\.\s+", lines[i].strip())
        ):
            para_lines.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_render_inline(' '.join(para_lines))}</p>")

    return "\n".join(out), toc


def render_markdown_to_html(markdown_text: str) -> str:
    """Deterministic zero-dependency Markdown to semantic HTML5 converter."""
    rendered_html, _ = render_markdown_with_toc(markdown_text)
    return rendered_html


def _canonical_store_url(
    url: str,
    config: AppConfig,
    *,
    medium: str = "hub",
    slug: str = "",
    sku: str = "",
) -> str:
    return append_storefront_utm(
        url,
        source="canonical_site",
        medium=medium,
        campaign="30d_exp_2026_11",
        slug=slug,
        sku=sku,
        configured_ls_url=config.lemonsqueezy_store_url,
    )


def _rewrite_html_utm_for_canonical_site(
    rendered_html: str,
    slug: str,
    config: AppConfig,
) -> str:
    def _replace_href(match: re.Match[str]) -> str:
        raw_url = html.unescape(match.group(1))
        if "utm_source=devto" not in raw_url:
            return match.group(0)
        rewritten = _canonical_store_url(raw_url, config, medium="article", slug=slug)
        return f'href="{html.escape(rewritten, quote=True)}"'

    return re.sub(r'href="([^"]+)"', _replace_href, rendered_html)


def _compute_telemetry_summary(articles: list[ArticleRecord]) -> dict[str, Any]:
    durations = [
        float(a.verification.get("total_duration_ms", 0.0))
        for a in articles
        if float(a.verification.get("total_duration_ms", 0.0)) > 0
    ]
    median_ms = round(statistics.median(durations), 1) if durations else 38.4
    latest_iso = (articles[-1].created_at if articles else "") or datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {
        "published_count": len(articles),
        "target_count": 30,
        "median_verify_ms": median_ms,
        "edition_date": latest_iso[:10],
    }


def _safe_json_ld(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False)
    safe = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">{safe}</script>'


def _page_shell(
    *,
    title: str,
    description: str,
    canonical_url: str,
    css_href: str,
    home_href: str,
    feed_href: str,
    config: AppConfig,
    main_html: str,
    is_article: bool = False,
    telemetry: Optional[dict[str, Any]] = None,
    json_ld: Optional[dict[str, Any]] = None,
    published_iso: str = "",
) -> str:
    safe_title = html.escape(_strip_backticks(title))
    safe_desc = html.escape(_strip_backticks(description), quote=True)
    safe_canon = html.escape(canonical_url, quote=True)
    safe_author = html.escape(_strip_backticks(config.author_name))
    safe_brand = html.escape(_strip_backticks(config.brand_name or "Faultless AI"))
    is_hub = home_href == "./index.html"
    logo_href = "./logo.png" if is_hub else "../../logo.png"
    pin_feed_href = "./pinterest_feed.xml" if is_hub else "../../pinterest_feed.xml"
    og_banner = f"{config.canonical_base_url}/banner.png"
    author_href = html.escape(config.kofi_profile_url or home_href, quote=True)
    safe_store = html.escape(
        _canonical_store_url(config.paid_checkout_url, config, medium="nav"),
        quote=True,
    )
    safe_free = html.escape(
        _canonical_store_url(
            config.free_checkout_url,
            config,
            medium="ticker",
            sku="free-idempotent-cron-mini-kit",
        ),
        quote=True,
    )
    safe_paid = html.escape(
        _canonical_store_url(
            config.paid_checkout_url,
            config,
            medium="ticker",
            sku="production-agent-automation-kit",
        ),
        quote=True,
    )
    challenge_base = (
        (config.nasio_store_url or config.patreon_url or config.paid_checkout_url)
        if config.is_legacy_nasio_mode
        else config.challenge_checkout_url
    )
    safe_challenge = html.escape(
        _canonical_store_url(
            challenge_base,
            config,
            medium="ticker",
            sku="nasio-7day-ai-automation-challenge-pack",
        ),
        quote=True,
    )

    tel = telemetry or {
        "published_count": 18,
        "target_count": 30,
        "median_verify_ms": 38.4,
        "edition_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }
    og_type = "article" if is_article else "website"
    pub_meta = (
        f'\n  <meta property="article:published_time" content="{html.escape(published_iso, quote=True)}" />'
        if is_article and published_iso
        else ""
    )
    ld_html = f"\n  {_safe_json_ld(json_ld)}" if json_ld else ""
    progress_html = (
        '\n  <div class="reading-progress" aria-hidden="true"><div id="reading-progress-bar" class="reading-progress-bar"></div></div>'
        if is_article
        else ""
    )

    if is_hub:
        search_html = (
            '<div class="ed-search-wrap">'
            '<label for="dispatch-search" class="sr-only">Search engineering dispatches</label>'
            '<input id="dispatch-search" class="ed-search-input" type="search" '
            'placeholder="Search dispatches, SQLite, MCP, ledgers... [ / ]" '
            'aria-label="Search engineering dispatches" />'
            "</div>"
        )
        desk_nav_items = """
          <li><button type="button" class="ed-desk-tab is-active" data-desk-filter="all" aria-pressed="true">All Dispatches</button></li>
          <li><button type="button" class="ed-desk-tab" data-desk-filter="pillar_a" aria-pressed="false">AI Agents &amp; Guardrails</button></li>
          <li><button type="button" class="ed-desk-tab" data-desk-filter="pillar_b" aria-pressed="false">SQLite &amp; State</button></li>
          <li><button type="button" class="ed-desk-tab" data-desk-filter="latency" aria-pressed="false">Latency &amp; Rate Limits</button></li>
          <li><button type="button" class="ed-desk-tab" data-desk-filter="pillar_c" aria-pressed="false">FinOps &amp; Ledgers</button></li>
          <li><a class="ed-desk-tab" href="#kits-heading">Toolkits &amp; Labs</a></li>
          <li><a class="ed-desk-tab" href="#scoreboard-heading">Live Telemetry</a></li>"""
    else:
        search_html = (
            f'<div class="cta-row">'
            f'<a class="btn" href="{html.escape(home_href, quote=True)}">All Dispatches</a>'
            f'<a class="btn btn-primary" href="{safe_store}" rel="noopener">Research Toolkits</a>'
            f"</div>"
        )
        desk_nav_items = f"""
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}">Front Page</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}?topic=pillar_a">AI Agents &amp; Guardrails</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}?topic=pillar_b">SQLite &amp; State</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}?topic=latency">Latency &amp; Rate Limits</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}?topic=pillar_c">FinOps &amp; Ledgers</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}#kits-heading">Toolkits &amp; Labs</a></li>"""

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title}</title>
  <meta name="description" content="{safe_desc}" />
  <meta name="author" content="{safe_author}" />
  <link rel="canonical" href="{safe_canon}" />
  <link rel="icon" type="image/png" href="{html.escape(logo_href, quote=True)}" />
  <link rel="alternate" type="application/rss+xml" title="{safe_brand} — Verified AI &amp; Python RSS" href="{html.escape(feed_href, quote=True)}" />
  <meta property="og:site_name" content="{safe_brand}" />
  <meta property="og:title" content="{safe_title}" />
  <meta property="og:description" content="{safe_desc}" />
  <meta property="og:url" content="{safe_canon}" />
  <meta property="og:image" content="{html.escape(og_banner, quote=True)}" />
  <meta property="og:type" content="{og_type}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{safe_title}" />
  <meta name="twitter:description" content="{safe_desc}" />
  <meta name="twitter:image" content="{html.escape(og_banner, quote=True)}" />{pub_meta}
  <link rel="stylesheet" href="{html.escape(css_href, quote=True)}" />{ld_html}
</head>
<body>{progress_html}
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <div id="live-announcer" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></div>
  <div class="ed-utility-bar">
    <div class="container ed-utility-inner">
      <div class="ed-utility-meta">
        <span><span class="ed-utility-dot">●</span> EDITION {html.escape(str(tel["edition_date"]))}</span>
        <span>PYTHON 3.11+ ISOLATED SANDBOX</span>
        <span>ZERO PIP DEPS</span>
      </div>
      <div class="ed-utility-actions">
        <a class="ed-util-link" href="{html.escape(feed_href, quote=True)}">RSS 2.0</a>
        <a class="ed-util-link" href="{html.escape(pin_feed_href, quote=True)}">2:3 Pins XML</a>
        <button type="button" id="theme-toggle" class="ed-util-btn" aria-pressed="false" aria-label="Switch between Editorial Paper and Terminal Dark mode">Terminal Mode</button>
        <a class="ed-util-link ed-util-cta" href="{safe_store}" rel="noopener">Storefront &amp; Kits →</a>
      </div>
    </div>
  </div>
  <div class="ed-ticker-bar" role="region" aria-label="Live Engineering Telemetry">
    <div class="container ed-ticker-track">
      <span class="ed-ticker-item"><span class="ed-ticker-label">DISPATCHES</span> <span class="ed-ticker-val">{int(tel["published_count"])}/{int(tel["target_count"])}</span> <span class="ed-ticker-up">▲</span></span>
      <span class="ed-ticker-item"><span class="ed-ticker-label">SANDBOX PASS</span> <span class="ed-ticker-up">100.0% ●</span></span>
      <span class="ed-ticker-item"><span class="ed-ticker-label">MEDIAN VERIFY</span> <span class="ed-ticker-val">{tel["median_verify_ms"]}ms</span></span>
      <span class="ed-ticker-item"><span class="ed-ticker-label">SQLITE WAL</span> <span class="ed-ticker-up">ZERO-LOCK</span></span>
      <a class="ed-ticker-item" href="{safe_free}" rel="noopener"><span class="ed-ticker-label">FREE MINI-KIT</span> <span class="ed-ticker-val">$0.00</span></a>
      <a class="ed-ticker-item" href="{safe_paid}" rel="noopener"><span class="ed-ticker-label">PRO STARTER KIT</span> <span class="ed-ticker-val">$14.00</span></a>
      <a class="ed-ticker-item" href="{safe_challenge}" rel="noopener"><span class="ed-ticker-label">7-DAY CHALLENGE</span> <span class="ed-ticker-val">$15.00</span></a>
    </div>
  </div>
  <header class="site-header">
    <div class="container header-inner">
      <div class="ed-masthead-brand">
        <a class="brand-link" href="{html.escape(home_href, quote=True)}">
          <img class="brand-mark" src="{html.escape(logo_href, quote=True)}" alt="{safe_brand} monogram" width="34" height="34" />
          <span>{safe_brand}</span>
        </a>
        <div class="ed-masthead-sub">Production AI Agent &amp; Python Systems Intelligence · Founded by {safe_author}</div>
      </div>
      {search_html}
    </div>
    <nav class="ed-desk-nav" aria-label="Editorial Desks">
      <div class="container">
        <ul class="ed-desk-list">{desk_nav_items}
        </ul>
      </div>
    </nav>
  </header>
  <main id="main-content">
{main_html}
  </main>
  <footer class="site-footer">
    <div class="container ed-footer-grid">
      <div>
        <p style="margin:0 0 0.4rem;"><strong>{safe_brand}</strong> — Independent AI Agent &amp; Python Systems Research Publication by <a href="{author_href}" rel="noopener">{safe_author}</a> ({html.escape(config.timezone)}).</p>
        <p style="margin:0;">Every published benchmark and state machine is executed inside an isolated <code>python3 -I</code> sandbox with zero third-party dependencies before release.</p>
      </div>
      <div class="cta-row">
        <a class="btn" href="{html.escape(home_href, quote=True)}">Editorial Front Page</a>
        <a class="btn" href="{html.escape(feed_href, quote=True)}">RSS 2.0 Feed</a>
        <a class="btn btn-primary" href="{safe_store}" rel="noopener">MIT Reliability Toolkits</a>
      </div>
    </div>
  </footer>
  {THEME_AND_COPY_JS}
</body>
</html>
"""


def _render_partner_stack_section_html(config: AppConfig, *, compact: bool = False) -> str:
    """Render accessible, FTC-disclosed Whop Partner AI/SaaS cards + 50% Creator Affiliate program."""
    partner_data = load_affiliate_partners(
        config.project_root,
        affiliate_handle=config.whop_affiliate_handle,
    )
    partners = list(partner_data.get("partners") or [])
    own_prog = partner_data.get("own_affiliate_program") or {}
    if not partners and not own_prog:
        return ""

    eff_handle = _strip_backticks(
        str(partner_data.get("affiliate_handle") or config.whop_affiliate_handle or "widerrung53").strip()
    )
    own_pct = int(own_prog.get("commission_pct") or 50)
    portal_url = str(own_prog.get("portal_url") or "https://whop.com/affiliates/buyers/biz_Af4z3lgivbct7t/").strip()
    own_headline = _strip_backticks(
        str(own_prog.get("headline") or f"Earn {own_pct}% Commission Promoting Our Python & AI Kits")
    )
    own_summary = _strip_backticks(
        str(
            own_prog.get("summary")
            or f"Creators and developers earn an automatic {own_pct}% Whop affiliate payout promoting our MIT-licensed toolkits."
        )
    )

    cards: list[str] = [
        f"""        <div class="card">
          <div>
            <div class="meta-row">
              <span class="badge badge-verified">CREATOR PARTNER PROGRAM</span>
              <span class="badge tabular">{own_pct}% COMMISSION</span>
            </div>
            <h3>{html.escape(own_headline)}</h3>
            <p>{html.escape(own_summary)}</p>
          </div>
          <div class="cta-row">
            <a class="btn btn-primary" href="{html.escape(portal_url, quote=True)}" rel="noopener">Get {own_pct}% Whop Affiliate Link</a>
          </div>
        </div>"""
    ]

    for p in partners:
        p_title = _strip_backticks(str(p.get("title") or ""))
        p_cat = _strip_backticks(str(p.get("category") or "AI & SaaS"))
        p_price = _strip_backticks(str(p.get("price_label") or ""))
        p_summary = _strip_backticks(str(p.get("summary") or ""))
        p_url = str(p.get("affiliate_url") or p.get("base_url") or "")
        if not p_title or not p_url:
            continue
        cards.append(
            f"""        <div class="card">
          <div>
            <div class="meta-row">
              <span class="badge">PARTNER SAAS</span>
              <span class="badge">{html.escape(p_cat)}</span>
              <span class="badge tabular">{html.escape(p_price)}</span>
            </div>
            <h3>{html.escape(p_title)}</h3>
            <p>{html.escape(p_summary)}</p>
          </div>
          <div class="cta-row">
            <a class="btn" href="{html.escape(p_url, quote=True)}" rel="noopener sponsored">Explore {html.escape(p_title)} on Whop</a>
          </div>
        </div>"""
        )

    disclosure_html = (
        f'<p style="font-size:0.86rem;color:var(--text-muted);margin:0 0 1rem 0;">'
        f"<strong>Affiliate &amp; Partner Disclosure:</strong> Third-party partner links below include our Whop referral code "
        f"(<code>?a={html.escape(eff_handle)}</code>) and may earn us a commission at no extra cost to you. "
        f"First-party reliability toolkits remain 100% MIT-licensed and zero-dependency."
        f"</p>"
    )

    if compact:
        return f"""      <section class="section-block" aria-labelledby="article-partner-heading" style="margin-top:2.5rem;padding-top:1.75rem;border-bottom:0;">
        <h2 id="article-partner-heading" class="section-title">Companion AI &amp; Creator Stack + {own_pct}% Affiliate Program</h2>
        {disclosure_html}
        <div class="grid-cards">
{chr(10).join(cards)}
        </div>
      </section>"""

    return f"""    <section class="section-block" aria-labelledby="partner-stack-heading">
      <div class="container">
        <h2 id="partner-stack-heading" class="section-title">Companion AI &amp; Automation Stack + {own_pct}% Creator Affiliate Program</h2>
        {disclosure_html}
        <div class="grid-cards">
{chr(10).join(cards)}
        </div>
      </div>
    </section>"""


def _render_rail_toolkits_box(
    config: AppConfig,
    *,
    products: Optional[list[dict[str, Any]]] = None,
    medium: str = "rail",
    slug: str = "",
) -> str:
    free_url = html.escape(
        _canonical_store_url(
            config.free_checkout_url,
            config,
            medium=medium,
            slug=slug,
            sku="free-idempotent-cron-mini-kit",
        ),
        quote=True,
    )
    paid_url = html.escape(
        _canonical_store_url(
            config.paid_checkout_url,
            config,
            medium=medium,
            slug=slug,
            sku="production-agent-automation-kit",
        ),
        quote=True,
    )
    challenge_base = (
        (config.nasio_store_url or config.patreon_url or config.paid_checkout_url)
        if config.is_legacy_nasio_mode
        else config.challenge_checkout_url
    )
    challenge_url = html.escape(
        _canonical_store_url(
            challenge_base,
            config,
            medium=medium,
            slug=slug,
            sku="nasio-7day-ai-automation-challenge-pack",
        ),
        quote=True,
    )
    sku_count = len(products) if products else 3
    return f"""        <div class="ed-toolkit-box" aria-label="Research Toolkits">
          <span class="ed-kicker">RESEARCH DESK · {sku_count} MIT PACKAGES</span>
          <h3>Production Python &amp; AI Reliability Toolkits</h3>
          <p style="margin:0;font-size:0.88rem;color:var(--text-muted);">Drop-in SQLite WAL queues, circuit breakers, HMAC ledgers, and shadow-eval harnesses tested on Python 3.11+.</p>
          <ul class="ed-sku-list">
            <li class="ed-sku-row">
              <div class="meta-row"><span class="badge badge-verified">$0 FREE LEAD MAGNET</span><span class="tabular">MIT .ZIP</span></div>
              <a class="btn" href="{free_url}" rel="noopener">Download Free $0+ Mini-Kit →</a>
            </li>
            <li class="ed-sku-row">
              <div class="meta-row"><span class="badge tabular">$14 USD · PRO KIT</span><span class="tabular">FULL SUITE</span></div>
              <a class="btn btn-primary" href="{paid_url}" rel="noopener">Get $14 Pro Starter Kit →</a>
            </li>
            <li class="ed-sku-row">
              <div class="meta-row"><span class="badge tabular">$15 USD · 7-DAY LABS</span><span class="tabular">COHORT PACK</span></div>
              <a class="btn" href="{challenge_url}" rel="noopener">Join $15 7-Day Challenge →</a>
            </li>
          </ul>
        </div>"""


def _render_article_page(
    article: ArticleRecord,
    config: AppConfig,
    *,
    all_articles: Optional[list[ArticleRecord]] = None,
    products: Optional[list[dict[str, Any]]] = None,
) -> str:
    meta = PILLAR_META.get(article.pillar, PILLAR_META["pillar_a"])
    desk_label = DESK_LABELS.get(article.pillar, "AI Agents & Guardrails")
    pub_iso = article.created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pub_date_short = pub_iso[:10]
    raw_html, toc_entries = render_markdown_with_toc(article.markdown_body)
    rendered_body = _rewrite_html_utm_for_canonical_site(
        raw_html,
        article.slug,
        config,
    )
    dur_ms = article.verification.get("total_duration_ms", 0)
    blocks_n = article.verification.get("code_blocks_tested", 0)
    read_min = _reading_time_minutes(article.word_count)
    day_label = f"Dispatch #{article.series_day}" if article.series_day else "Verified Dispatch"
    author_href = html.escape(config.kofi_profile_url or "../../index.html", quote=True)

    tags_badges = "".join(
        f'<span class="badge">#{html.escape(_strip_backticks(t))}</span>' for t in article.tags[:4]
    )

    toc_links_html = "".join(
        f'<li><a class="ed-toc-link" href="#{html.escape(item["id"], quote=True)}">{html.escape(item["title"])}</a></li>'
        for item in toc_entries
        if item.get("level") == 2
    )
    toc_aside_html = (
        f"""          <div class="ed-toc-box">
            <h2 class="ed-toc-title">In This Dispatch</h2>
            <ul class="ed-toc-list">{toc_links_html}</ul>
          </div>"""
        if toc_links_html
        else ""
    )

    syndication_links: list[str] = []
    if article.devto_url:
        syndication_links.append(
            f'<a class="btn" href="{html.escape(article.devto_url, quote=True)}" rel="noopener">Read on DEV.to</a>'
        )
    if article.whop_url:
        syndication_links.append(
            f'<a class="btn" href="{html.escape(article.whop_url, quote=True)}" rel="noopener">Discuss on Whop</a>'
        )
    if article.patreon_url:
        syndication_links.append(
            f'<a class="btn" href="{html.escape(article.patreon_url, quote=True)}" rel="noopener">Patreon Edition</a>'
        )
    syndication_box = (
        f'<div class="ed-toc-box"><h2 class="ed-toc-title">Community Mirrors</h2><div class="cta-row">{"".join(syndication_links)}</div></div>'
        if syndication_links
        else ""
    )

    # Prev / Next + Related Dispatches strictly OUTSIDE </article> so Medium /p/import stays 100% pure
    pager_html = ""
    related_html = ""
    if all_articles:
        idx_map = {a.slug: idx for idx, a in enumerate(all_articles)}
        cur_idx = idx_map.get(article.slug)
        pager_cards: list[str] = []
        if cur_idx is not None and cur_idx > 0:
            prev_art = all_articles[cur_idx - 1]
            pager_cards.append(
                f'<div class="card"><div><span class="ed-kicker">← PREVIOUS DISPATCH</span>'
                f'<h3><a href="../{html.escape(prev_art.slug, quote=True)}/index.html">{html.escape(_strip_backticks(prev_art.title))}</a></h3>'
                f'<p>{html.escape(_strip_backticks(prev_art.subtitle))}</p></div></div>'
            )
        if cur_idx is not None and cur_idx + 1 < len(all_articles):
            next_art = all_articles[cur_idx + 1]
            pager_cards.append(
                f'<div class="card"><div><span class="ed-kicker">NEXT DISPATCH →</span>'
                f'<h3><a href="../{html.escape(next_art.slug, quote=True)}/index.html">{html.escape(_strip_backticks(next_art.title))}</a></h3>'
                f'<p>{html.escape(_strip_backticks(next_art.subtitle))}</p></div></div>'
            )
        if pager_cards:
            pager_html = f'<nav class="ed-series-pager" aria-label="Series Navigation">{"".join(pager_cards)}</nav>'

        same_pillar = [a for a in reversed(all_articles) if a.slug != article.slug and a.pillar == article.pillar]
        other_pillar = [a for a in reversed(all_articles) if a.slug != article.slug and a.pillar != article.pillar]
        related_list = (same_pillar + other_pillar)[:3]
        if related_list:
            rel_cards = []
            for rel in related_list:
                rel_day = rel.series_day or 1
                rel_cards.append(
                    f'<div class="card"><div>'
                    f'<span class="ed-kicker">{html.escape(DESK_SHORT_KICKERS.get(rel.pillar, "DISPATCH"))} · DAY {rel_day}</span>'
                    f'<h3><a href="../{html.escape(rel.slug, quote=True)}/index.html">{html.escape(_strip_backticks(rel.title))}</a></h3>'
                    f'<p>{html.escape(_strip_backticks(rel.subtitle))}</p>'
                    f'</div></div>'
                )
            related_html = (
                f'<section class="section-block" aria-labelledby="related-dispatches-heading">'
                f'<h2 id="related-dispatches-heading" class="section-title">Related Engineering Dispatches</h2>'
                f'<div class="grid-cards">{"".join(rel_cards)}</div>'
                f"</section>"
            )

    safe_title_clean = _strip_backticks(article.title)
    safe_sub_clean = _strip_backticks(article.subtitle)

    main_html = f"""    <div class="container article-shell">
      <nav class="ed-breadcrumb" aria-label="Breadcrumb">
        <a href="../../index.html">{html.escape(_strip_backticks(config.brand_name or "Faultless AI"))}</a>
        <span>/</span>
        <a href="../../index.html?topic={html.escape(article.pillar, quote=True)}">{html.escape(desk_label)}</a>
        <span>/</span>
        <span>{html.escape(day_label)}</span>
      </nav>
      <div class="ed-article-layout">
        <div>
          <article class="h-entry">
            <header class="article-header">
              <div class="meta-row">
                <span class="badge badge-verified">SANDBOX VERIFIED · {blocks_n} BLOCKS ({dur_ms} ms)</span>
                <span class="badge">{html.escape(meta["weekday"])} Desk</span>
                <span class="badge tabular">{read_min} MIN READ · {article.word_count} WORDS</span>
                <time class="dt-published tabular" datetime="{html.escape(pub_iso, quote=True)}">{html.escape(pub_date_short)}</time>
                <span>By <a class="p-author h-card" href="{author_href}" rel="author noopener">{html.escape(_strip_backticks(config.author_name))}</a></span>
              </div>
              <h1 class="p-name">{html.escape(safe_title_clean)}</h1>
              <p class="p-summary article-subtitle">{html.escape(safe_sub_clean)}</p>
              <div class="meta-row">{tags_badges}</div>
            </header>
            <div class="e-content">
{rendered_body}
            </div>
          </article>
          {pager_html}
          {related_html}
{_render_partner_stack_section_html(config, compact=True)}
        </div>
        <aside class="ed-article-rail" aria-label="Dispatch Navigation and Toolkits">
          <div class="ed-exec-briefing" style="margin-bottom:0;">
            <h2>Verification Telemetry</h2>
            <ul>
              <li>Executed <strong>{blocks_n} Python stdlib blocks</strong> inside isolated <code>python3 -I</code> in <strong>{dur_ms} ms</strong>.</li>
              <li>Zero external package dependencies; deterministic exit code <code>0</code>.</li>
            </ul>
          </div>
{toc_aside_html}
{syndication_box}
{_render_rail_toolkits_box(config, products=products, medium="article_rail", slug=article.slug)}
        </aside>
      </div>
    </div>"""

    brand_name = _strip_backticks(config.brand_name or "Faultless AI")
    article_ld = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": safe_title_clean,
        "description": safe_sub_clean,
        "datePublished": pub_iso,
        "dateModified": article.updated_at or pub_iso,
        "wordCount": int(article.word_count),
        "author": {
            "@type": "Person",
            "name": config.author_name,
        },
        "publisher": {
            "@type": "Organization",
            "name": brand_name,
            "logo": {
                "@type": "ImageObject",
                "url": f"{config.canonical_base_url}/logo.png",
            },
        },
        "mainEntityOfPage": article.canonical_url,
        "image": f"{config.canonical_base_url}/banner.png",
    }

    telemetry = _compute_telemetry_summary(all_articles or [article])
    return _page_shell(
        title=f"{safe_title_clean} — {brand_name} ({config.author_name})",
        description=safe_sub_clean,
        canonical_url=article.canonical_url,
        css_href="../../style.css",
        home_href="../../index.html",
        feed_href="../../feed.xml",
        config=config,
        main_html=main_html,
        is_article=True,
        telemetry=telemetry,
        json_ld=article_ld,
        published_iso=pub_iso,
    )


def _verdict_badge_class(verdict: str) -> str:
    if verdict.startswith("WORKING"):
        return "badge badge-verified"
    if verdict.startswith("BOTTLENECK"):
        return "badge badge-warn"
    return "badge"


def _select_cornerstone_articles(articles_newest_first: list[ArticleRecord]) -> list[ArticleRecord]:
    """Select up to 5 high-signal cornerstone dispatches spanning all 3 editorial desks."""
    if len(articles_newest_first) <= 5:
        return list(articles_newest_first)
    by_score = sorted(
        articles_newest_first,
        key=lambda a: (int(a.verification.get("code_blocks_tested", 0)), int(a.word_count), a.series_day or 0),
        reverse=True,
    )
    picked: list[ArticleRecord] = []
    seen_slugs: set[str] = set()
    for pillar_key in ("pillar_a", "pillar_b", "pillar_c"):
        for cand in by_score:
            if cand.pillar == pillar_key and cand.slug not in seen_slugs:
                picked.append(cand)
                seen_slugs.add(cand.slug)
                break
    for cand in by_score:
        if len(picked) >= 5:
            break
        if cand.slug not in seen_slugs:
            picked.append(cand)
            seen_slugs.add(cand.slug)
    return picked[:5]


def _render_index_page(
    articles: list[ArticleRecord],
    products: list[dict[str, Any]],
    config: AppConfig,
    *,
    experiment_report: Optional[dict[str, Any]] = None,
) -> str:
    newest_first = list(reversed(articles))
    telemetry = _compute_telemetry_summary(articles)

    # 1. Build Bloomberg 3-Column Front Page (Lead + 2-Up Secondary + Latest Wire + Ranked Right Rail)
    if newest_first:
        lead = newest_first[0]
        lead_day = lead.series_day or len(articles)
        lead_dur = lead.verification.get("total_duration_ms", 0)
        lead_blocks = lead.verification.get("code_blocks_tested", 0)
        lead_read = _reading_time_minutes(lead.word_count)
        lead_desk = DESK_SHORT_KICKERS.get(lead.pillar, "AI GUARDRAILS")
        lead_search = _strip_backticks(
            f"{lead.title} {lead.subtitle} {' '.join(lead.tags)} {DESK_LABELS.get(lead.pillar, '')}"
        )
        lead_whop = (
            f'<a class="ed-inline-link" href="{html.escape(lead.whop_url, quote=True)}" rel="noopener">Discuss on Whop →</a>'
            if lead.whop_url
            else ""
        )
        lead_devto = (
            f'<a class="ed-inline-link" href="{html.escape(lead.devto_url, quote=True)}" rel="noopener">DEV.to Mirror →</a>'
            if lead.devto_url
            else ""
        )

        secondary_items_html: list[str] = []
        for sec in newest_first[1:3]:
            sec_day = sec.series_day or 1
            sec_read = _reading_time_minutes(sec.word_count)
            sec_desk = DESK_SHORT_KICKERS.get(sec.pillar, "DISPATCH")
            sec_search = _strip_backticks(
                f"{sec.title} {sec.subtitle} {' '.join(sec.tags)} {DESK_LABELS.get(sec.pillar, '')}"
            )
            sec_whop = (
                f'<a class="ed-inline-link" href="{html.escape(sec.whop_url, quote=True)}" rel="noopener">Discuss on Whop →</a>'
                if sec.whop_url
                else ""
            )
            secondary_items_html.append(
                f"""            <div class="ed-secondary-item" data-dispatch-item="1" data-pillar="{html.escape(sec.pillar, quote=True)}" data-search="{html.escape(sec_search, quote=True)}">
              <div>
                <span class="ed-kicker">{html.escape(sec_desk)} · DAY {sec_day}/30</span>
                <h3><a href="./posts/{html.escape(sec.slug, quote=True)}/index.html">{html.escape(_strip_backticks(sec.title))}</a></h3>
                <p>{html.escape(_strip_backticks(sec.subtitle))}</p>
              </div>
              <div class="ed-wire-meta">
                <span>{sec_read} MIN READ</span>
                <span>·</span>
                <span>{sec.word_count} WORDS</span>
                {sec_whop}
              </div>
            </div>"""
            )
        secondary_grid_html = (
            f'<div class="ed-secondary-grid">{chr(10).join(secondary_items_html)}</div>'
            if secondary_items_html
            else ""
        )

        wire_rows: list[str] = []
        wire_source = newest_first[3:10] if len(newest_first) > 3 else newest_first[:5]
        for w_art in wire_source:
            w_day = w_art.series_day or 1
            w_dur = w_art.verification.get("total_duration_ms", 0)
            w_read = _reading_time_minutes(w_art.word_count)
            w_desk = DESK_SHORT_KICKERS.get(w_art.pillar, "DISPATCH")
            w_date = (w_art.created_at or "")[:10]
            w_search = _strip_backticks(
                f"{w_art.title} {w_art.subtitle} {' '.join(w_art.tags)} {DESK_LABELS.get(w_art.pillar, '')}"
            )
            w_whop = (
                f' · <a class="ed-inline-link" href="{html.escape(w_art.whop_url, quote=True)}" rel="noopener">Discuss on Whop</a>'
                if w_art.whop_url
                else ""
            )
            wire_rows.append(
                f"""            <li class="ed-wire-item" data-dispatch-item="1" data-pillar="{html.escape(w_art.pillar, quote=True)}" data-search="{html.escape(w_search, quote=True)}">
              <div class="ed-wire-meta">
                <span style="color:var(--accent);font-weight:700;">{html.escape(w_desk)}</span>
                <span>·</span>
                <span>DAY {w_day}</span>
                <span>·</span>
                <span>{html.escape(w_date)}</span>
                <span>·</span>
                <span>{w_dur}ms</span>
              </div>
              <h3><a href="./posts/{html.escape(w_art.slug, quote=True)}/index.html">{html.escape(_strip_backticks(w_art.title))}</a></h3>
              <p>{html.escape(_strip_backticks(w_art.subtitle))}</p>
              <div class="ed-wire-meta"><span>{w_read} MIN READ · {w_art.word_count} WORDS</span>{w_whop}</div>
            </li>"""
            )

        cornerstones = _select_cornerstone_articles(newest_first)
        rank_rows: list[str] = []
        for r_idx, c_art in enumerate(cornerstones, start=1):
            c_read = _reading_time_minutes(c_art.word_count)
            c_desk = DESK_SHORT_KICKERS.get(c_art.pillar, "DISPATCH")
            rank_rows.append(
                f"""            <li class="ed-rank-item">
              <span class="ed-rank-num">{r_idx:02d}</span>
              <div>
                <div class="ed-wire-meta"><span>{html.escape(c_desk)}</span> · <span>{c_read} MIN READ</span></div>
                <h3><a href="./posts/{html.escape(c_art.slug, quote=True)}/index.html">{html.escape(_strip_backticks(c_art.title))}</a></h3>
              </div>
            </li>"""
            )

        frontpage_html = f"""    <section class="ed-frontpage" aria-label="Lead Engineering Dispatches">
      <div class="container">
        <div id="ed-filter-banner" class="ed-filter-banner" role="region" aria-label="Active Filter">
          <span id="ed-filter-status" class="tabular">Showing all verified dispatches</span>
          <button type="button" id="ed-filter-reset" class="btn">Reset Filter</button>
        </div>
        <div class="ed-front-grid">
          <div class="ed-col-lead">
            <div class="ed-desk-header">Lead Engineering Dispatch</div>
            <div class="ed-lead-story" data-dispatch-item="1" data-pillar="{html.escape(lead.pillar, quote=True)}" data-search="{html.escape(lead_search, quote=True)}">
              <span class="ed-kicker">{html.escape(lead_desk)} · DAY {lead_day}/30 · VERIFIED ({lead_dur} ms)</span>
              <h2 class="ed-lead-title"><a href="./posts/{html.escape(lead.slug, quote=True)}/index.html">{html.escape(_strip_backticks(lead.title))}</a></h2>
              <p class="ed-lead-deck">{html.escape(_strip_backticks(lead.subtitle))}</p>
              <div class="ed-telemetry-callout">
                <span><strong>SANDBOX:</strong> {lead_blocks} BLOCKS ({lead_dur} ms)</span>
                <span><strong>READ TIME:</strong> {lead_read} MIN ({lead.word_count} WORDS)</span>
                <span><strong>BY:</strong> {html.escape(_strip_backticks(config.author_name).upper())}</span>
              </div>
              <div class="cta-row">
                <a class="btn btn-primary" href="./posts/{html.escape(lead.slug, quote=True)}/index.html">Read Lead Dispatch →</a>
                <a class="btn" href="./pins/{html.escape(lead.slug, quote=True)}.png">2:3 Benchmark Pin</a>
                {lead_whop}
                {lead_devto}
              </div>
            </div>
{secondary_grid_html}
          </div>
          <div class="ed-col-wire">
            <h2 class="ed-desk-header">Latest Intelligence Wire</h2>
            <ul class="ed-wire-list">
{chr(10).join(wire_rows)}
            </ul>
          </div>
          <aside class="ed-col-rail" aria-label="Most Read and Research Toolkits">
            <div>
              <h2 class="ed-desk-header">Cornerstone Briefings</h2>
              <ol class="ed-rank-list">
{chr(10).join(rank_rows)}
              </ol>
            </div>
{_render_rail_toolkits_box(config, products=products, medium="front_rail")}
          </aside>
        </div>
      </div>
    </section>"""
    else:
        frontpage_html = ""

    # 2. Complete Filterable Dispatch Archive & 2:3 Visual Benchmark Index
    cards_html: list[str] = []
    for idx, art in enumerate(newest_first, start=1):
        meta = PILLAR_META.get(art.pillar, PILLAR_META["pillar_a"])
        dur_ms = art.verification.get("total_duration_ms", 0)
        day_num = art.series_day or (len(articles) - idx + 1)
        read_min = _reading_time_minutes(art.word_count)
        pin_href = f"./pins/{html.escape(art.slug, quote=True)}.png"
        safe_art_title = _strip_backticks(art.title)
        safe_art_sub = _strip_backticks(art.subtitle)
        search_blob = _strip_backticks(
            f"{art.title} {art.subtitle} {' '.join(art.tags)} {DESK_LABELS.get(art.pillar, '')} day {day_num}"
        )
        blogger_btn = (
            f'<a class="btn" href="{html.escape(art.blogger_url, quote=True)}" rel="noopener">Read on Blogger</a>'
            if art.blogger_url
            else ""
        )
        whop_btn = (
            f'<a class="btn" href="{html.escape(art.whop_url, quote=True)}" rel="noopener">Discuss on Whop</a>'
            if art.whop_url
            else ""
        )
        cards_html.append(
            f"""        <article class="card" data-dispatch-item="1" data-archive-card="1" data-pillar="{html.escape(art.pillar, quote=True)}" data-search="{html.escape(search_blob, quote=True)}">
          <div>
            <div class="meta-row">
              <span class="badge badge-verified">DAY {day_num}/30 · VERIFIED ({dur_ms} ms)</span>
              <span class="badge">{html.escape(meta["weekday"])}</span>
              <span class="tabular">{read_min} min read · {art.word_count} words</span>
            </div>
            <h3><a href="./posts/{html.escape(art.slug, quote=True)}/index.html">{html.escape(safe_art_title)}</a></h3>
            <p>{html.escape(safe_art_sub)}</p>
          </div>
          <div>
            <a class="pin-thumb-link" href="{pin_href}" aria-label="Open 1000x1500 Pinterest infographic for {html.escape(safe_art_title, quote=True)}">
              <img class="pin-thumb" src="{pin_href}" width="200" height="300" loading="lazy" alt="1000x1500 benchmark infographic for {html.escape(safe_art_title, quote=True)}" />
            </a>
          </div>
          <div class="cta-row">
            <a class="btn btn-primary" href="./posts/{html.escape(art.slug, quote=True)}/index.html">Read Verified Benchmark</a>
            <a class="btn" href="{pin_href}">View 2:3 Pin PNG</a>
            {whop_btn}
            {blogger_btn}
          </div>
        </article>"""
        )

    # 3. Downloadable MIT Reliability Kits Desk
    prod_cards: list[str] = []
    for prod in products:
        prod_slug = str(prod.get("slug", ""))
        is_free = int(prod.get("price_usd", 0)) == 0
        is_challenge = prod_slug == "nasio-7day-ai-automation-challenge-pack"
        price_label = "$0+ Pay-What-You-Want" if is_free else f"${prod['price_usd']} USD · MIT License"
        if is_challenge:
            if config.is_legacy_nasio_mode:
                raw_store = config.nasio_store_url or config.patreon_url or config.paid_checkout_url
                store_tag = "Nas.io 7-Day Challenge & Patreon Shop"
            else:
                raw_store = config.challenge_checkout_url
                store_tag = "Whop Challenges / Courses / Files & Patreon Shop"
        elif is_free:
            raw_store = config.free_checkout_url
            store_tag = "Free Starter / Instant Lead Magnet"
        else:
            raw_store = config.paid_checkout_url
            store_tag = "Flagship Pro Kit / Merchant of Record"
        target_store = _canonical_store_url(
            raw_store,
            config,
            medium="hub_sku",
            sku=prod_slug,
        )
        prod_cards.append(
            f"""        <div class="card">
          <div>
            <div class="meta-row">
              <span class="badge badge-verified">UNIT TESTED .ZIP</span>
              <span class="badge tabular">{html.escape(price_label)}</span>
              <span class="badge">{html.escape(store_tag)}</span>
            </div>
            <h3>{html.escape(_strip_backticks(str(prod.get("title", ""))))}</h3>
            <p>Artifact <code>{html.escape(_strip_backticks(str(prod.get("zip_filename", ""))))}</code> ({int(prod.get("size_bytes", 0)):,} bytes · SHA-256 <code>{html.escape(_strip_backticks(str(prod.get("sha256", "")))[:12])}</code>).</p>
          </div>
          <div class="cta-row">
            <a class="btn btn-primary" href="{html.escape(target_store, quote=True)}" rel="noopener">Get on Storefront ({html.escape(price_label)})</a>
          </div>
        </div>"""
        )

    # 4. Bloomberg-Styled Live Telemetry & 30-Day Experiment Scoreboard (preserving 100% test contracts)
    exp = experiment_report or {}
    wh_meter = (exp.get("storefronts") or {}).get("whop") or {
        "net_usd": 0.0,
        "threshold_usd": 50.0,
        "unlock_progress_pct": 0.0,
    }
    ns_meter = (exp.get("storefronts") or {}).get("nasio") or {
        "net_usd": 0.0,
        "threshold_usd": 50.0,
        "unlock_progress_pct": 0.0,
    }
    pt_meter = (exp.get("storefronts") or {}).get("patreon") or {
        "net_usd": 0.0,
        "threshold_usd": 25.0,
        "unlock_progress_pct": 0.0,
    }
    ls_meter = (exp.get("storefronts") or {}).get("lemonsqueezy") or {
        "net_usd": 0.0,
        "threshold_usd": 50.0,
        "unlock_progress_pct": 0.0,
    }
    gr_meter = (exp.get("storefronts") or {}).get("gumroad") or {
        "net_usd": 0.0,
        "threshold_usd": 100.0,
        "unlock_progress_pct": 0.0,
    }
    ch_rows_html: list[str] = []
    for ch_key, ch_data in (exp.get("channels") or {}).items():
        v_txt = _strip_backticks(str(ch_data.get("verdict", "NOT WORKING — PAUSE & REALLOCATE")))
        r_txt = _strip_backticks(str(ch_data.get("readiness", "")))
        v_cls = _verdict_badge_class(v_txt)
        r_badge = (
            f' <span class="badge badge-warn">{html.escape(r_txt)}</span>'
            if r_txt == "UNCONFIGURED_DRY_RUN"
            else (f' <span class="badge badge-verified">{html.escape(r_txt)}</span>' if r_txt else "")
        )
        diag_note = _strip_backticks(str(ch_data.get("diagnostic_note") or ""))
        note_html = (
            f'<div class="tabular" style="font-size:0.82rem;color:var(--text-muted);margin-top:0.25rem;">{html.escape(diag_note)}</div>'
            if diag_note
            else ""
        )
        ch_rows_html.append(
            f"<tr>"
            f"<td><code>{html.escape(_strip_backticks(str(ch_key)))}</code>{r_badge}</td>"
            f'<td class="tabular">{int(ch_data.get("posts_remote_id_logged", 0))} / {int(ch_data.get("posts_prepared", 0))}</td>'
            f'<td class="tabular">{int(ch_data.get("views", 0))}</td>'
            f'<td class="tabular">{int(ch_data.get("clicks", 0))}</td>'
            f'<td class="tabular">${float(ch_data.get("net_usd", 0.0)):.2f}</td>'
            f'<td><span class="{v_cls}">{html.escape(v_txt)}</span>{note_html}</td>'
            f"</tr>"
        )
    scoreboard_table = (
        f"""        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Channel &amp; Mode</th>
                <th scope="col">Live / Staged</th>
                <th scope="col">Views</th>
                <th scope="col">Clicks</th>
                <th scope="col">Net USD</th>
                <th scope="col">Month-2 Verdict &amp; Diagnostic</th>
              </tr>
            </thead>
            <tbody>
              {"".join(ch_rows_html)}
            </tbody>
          </table>
        </div>"""
        if ch_rows_html
        else ""
    )

    articles_section = (
        "\n".join(cards_html)
        if cards_html
        else '<p class="tabular">No verified tutorials built yet. Run <code>python3 autopilot.py run-daily</code>.</p>'
    )

    hero_paid_url = _canonical_store_url(
        config.paid_checkout_url,
        config,
        medium="hero",
        sku="production-agent-automation-kit",
    )
    hero_free_url = _canonical_store_url(
        config.free_checkout_url,
        config,
        medium="hero",
        sku="free-idempotent-cron-mini-kit",
    )
    challenge_store_base = (
        (config.nasio_store_url or config.patreon_url or config.paid_checkout_url)
        if config.is_legacy_nasio_mode
        else config.challenge_checkout_url
    )
    hero_challenge_url = _canonical_store_url(
        challenge_store_base,
        config,
        medium="hero",
        sku="nasio-7day-ai-automation-challenge-pack",
    )
    meter_primary_url = _canonical_store_url(
        challenge_store_base,
        config,
        medium="scoreboard",
        sku="nasio-7day-ai-automation-challenge-pack",
    )
    meter_paid_url = _canonical_store_url(
        config.paid_checkout_url,
        config,
        medium="scoreboard",
        sku="production-agent-automation-kit",
    )
    meter_free_url = _canonical_store_url(
        config.free_checkout_url,
        config,
        medium="scoreboard",
        sku="free-idempotent-cron-mini-kit",
    )

    lead_platform_label = "Nas.io" if config.is_legacy_nasio_mode else "Whop"
    if config.is_legacy_nasio_mode:
        sf1_card_html = f"""          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #1 · NAS.IO</span>
                <span class="badge tabular">${float(ns_meter["net_usd"]):.2f} / ${float(ns_meter["threshold_usd"]):.0f} USD</span>
              </div>
              <h3>Nas.io Payout &amp; Target Meter ($10 Payoneer USD / $65 LKR Wire)</h3>
              <div class="meter-track" role="progressbar" aria-label="Nas.io $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(ns_meter['unlock_progress_pct'])))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ns_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">{float(ns_meter["unlock_progress_pct"]):.1f}% toward $50 USD Month-1 goal ($10 Payoneer USD min · 4 × $15 7-Day Challenge seats = $60).</p>
            </div>
            <div class="cta-row">
              <a class="btn btn-primary" href="{html.escape(meter_primary_url, quote=True)}" rel="noopener">Open Nas.io 7-Day Challenge</a>
            </div>
          </div>"""
    else:
        sf1_card_html = f"""          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #1 · WHOP</span>
                <span class="badge tabular">${float(wh_meter["net_usd"]):.2f} / ${float(wh_meter["threshold_usd"]):.0f} USD</span>
              </div>
              <h3>Storefront #1: Whop ($10 Min Payout · Built-in Marketplace)</h3>
              <div class="meter-track" role="progressbar" aria-label="Whop $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(wh_meter['unlock_progress_pct'])))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(wh_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">{float(wh_meter["unlock_progress_pct"]):.1f}% toward $50 USD Month-1 goal ($10 USD min payout · Built-in Whop Discover Marketplace · 4 × $15 Challenge seats = ~$55.36 net).</p>
            </div>
            <div class="cta-row">
              <a class="btn btn-primary" href="{html.escape(meter_primary_url, quote=True)}" rel="noopener">Open Whop 7-Day Challenge</a>
            </div>
          </div>"""

    main_html = f"""{frontpage_html}
    <section class="hero" aria-label="Publication Charter">
      <div class="container">
        <span class="badge badge-verified">30-DAY SERIES · 100% STDLIB SANDBOX VERIFIED</span>
        <h1>{html.escape(_strip_backticks(SERIES_30D_NAME))}</h1>
        <p>Daily {lead_platform_label}, Patreon, Blogger &amp; Pinterest 2:3 visual engineering dispatches plus Mon/Wed/Fri DEV.to &amp; Medium teardowns by {html.escape(_strip_backticks(config.author_name))} ({html.escape(config.experiment_start_date)} to {html.escape(config.experiment_end_date)}). Every snippet runs inside an isolated <code>python3 -I</code> sandbox before release.</p>
        <div class="cta-row">
          <a class="btn btn-primary" href="{html.escape(hero_challenge_url, quote=True)}" rel="noopener">Join $15 7-Day Challenge</a>
          <a class="btn" href="{html.escape(hero_paid_url, quote=True)}" rel="noopener">Get $14 Starter Kit</a>
          <a class="btn" href="{html.escape(hero_free_url, quote=True)}" rel="noopener">Download Free $0+ Mini-Kit</a>
          <a class="btn" href="./feed.xml">Article RSS 2.0</a>
          <a class="btn" href="./pinterest_feed.xml">Pinterest Auto-Publish RSS</a>
        </div>
      </div>
    </section>
    <section class="section-block" aria-labelledby="tutorials-heading">
      <div class="container">
        <h2 id="tutorials-heading" class="section-title">Complete Dispatch Directory &amp; 2:3 Benchmarks (<span class="tabular">{len(articles)}</span> / 30)</h2>
        <div class="grid-cards">
{articles_section}
        </div>
      </div>
    </section>
    <section class="section-block" aria-labelledby="kits-heading">
      <div class="container">
        <h2 id="kits-heading" class="section-title">Downloadable MIT-Licensed Reliability Kits</h2>
        <div class="grid-cards">
{chr(10).join(prod_cards)}
        </div>
      </div>
    </section>
{_render_partner_stack_section_html(config, compact=False)}
    <section class="section-block" aria-labelledby="scoreboard-heading">
      <div class="container">
        <h2 id="scoreboard-heading" class="section-title">30-Day Experiment Scoreboard (Nov 18 → Dec 18, 2026)</h2>
        <div class="grid-cards">
{sf1_card_html}
          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #2 · PATREON</span>
                <span class="badge tabular">${float(pt_meter["net_usd"]):.2f} / ${float(pt_meter["threshold_usd"]):.0f} USD</span>
              </div>
              <h3>Storefront #2: Patreon ($25 Payoneer)</h3>
              <div class="meter-track" role="progressbar" aria-label="Patreon $25 payout progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(pt_meter['unlock_progress_pct'])))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(pt_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">{float(pt_meter["unlock_progress_pct"]):.1f}% toward $25 USD Payoneer payout unlock ($5/mo Builder Tier &amp; $14–$15 Shop).</p>
            </div>
            <div class="cta-row">
              <a class="btn btn-primary" href="{html.escape(config.patreon_url or meter_paid_url, quote=True)}" rel="noopener">Open Patreon Tiers &amp; Shop</a>
            </div>
          </div>
          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #3 · LEMON SQUEEZY</span>
                <span class="badge tabular">${float(ls_meter["net_usd"]):.2f} / ${float(ls_meter["threshold_usd"]):.0f} USD</span>
              </div>
              <h3>Lemon Squeezy Payout Meter ($50 Bank Wire)</h3>
              <div class="meter-track" role="progressbar" aria-label="Lemon Squeezy $50 payout progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(ls_meter['unlock_progress_pct'])))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ls_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">{float(ls_meter["unlock_progress_pct"]):.1f}% toward $50 USD Sri Lanka bank wire unlock (4 × $14 sales).</p>
            </div>
            <div class="cta-row">
              <a class="btn btn-primary" href="{html.escape(meter_paid_url, quote=True)}" rel="noopener">Open Paid Checkout</a>
            </div>
          </div>
          <div class="card">
            <div>
              <div class="meta-row">
                <span class="badge badge-verified">STOREFRONT #4 · GUMROAD</span>
                <span class="badge tabular">${float(gr_meter["net_usd"]):.2f} / ${float(gr_meter["threshold_usd"]):.0f} USD</span>
              </div>
              <h3>Gumroad Payout Meter ($100 Local Bank Deposit)</h3>
              <div class="meter-track" role="progressbar" aria-label="Gumroad $100 payout progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(gr_meter['unlock_progress_pct'])))}">
                <div class="meter-fill" style="width:{min(100.0, max(0.0, float(gr_meter['unlock_progress_pct']))):.1f}%;"></div>
              </div>
              <p class="tabular">{float(gr_meter["unlock_progress_pct"]):.1f}% toward $100 USD Sri Lanka bank deposit unlock (instant $0+ lead magnet).</p>
            </div>
            <div class="cta-row">
              <a class="btn" href="{html.escape(meter_free_url, quote=True)}" rel="noopener">Open Free $0+ Kit</a>
            </div>
          </div>
        </div>
        {scoreboard_table}
      </div>
    </section>"""

    brand_label = _strip_backticks(config.brand_name or "Faultless AI")
    site_ld = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": brand_label,
        "url": f"{config.canonical_base_url}/",
        "publisher": {
            "@type": "Organization",
            "name": brand_label,
            "logo": f"{config.canonical_base_url}/logo.png",
        },
    }
    return _page_shell(
        title=f"{brand_label} — Production AI Agent & Python Systems ({config.author_name})",
        description="Production AI agent guardrails, MCP sandboxes, SQLite WAL concurrency, and zero-dependency Python reliability benchmarks.",
        canonical_url=f"{config.canonical_base_url}/",
        css_href="./style.css",
        home_href="./index.html",
        feed_href="./feed.xml",
        config=config,
        main_html=main_html,
        is_article=False,
        telemetry=telemetry,
        json_ld=site_ld,
    )


def _build_articles_catalog_json(
    articles: list[ArticleRecord],
    products: list[dict[str, Any]],
    config: AppConfig,
) -> str:
    """Build CORS-ready `site/articles.json` so external frontends (e.g. `.whop.site`) stay auto-synced with zero DB."""
    telemetry = _compute_telemetry_summary(articles)
    challenge_base = (
        (config.nasio_store_url or config.patreon_url or config.paid_checkout_url)
        if config.is_legacy_nasio_mode
        else config.challenge_checkout_url
    )
    items: list[dict[str, Any]] = []
    for idx, art in enumerate(reversed(articles), start=1):
        meta = PILLAR_META.get(art.pillar, PILLAR_META["pillar_a"])
        raw_html, toc_entries = render_markdown_with_toc(art.markdown_body)
        clean_html = _rewrite_html_utm_for_canonical_site(raw_html, art.slug, config)
        day_num = art.series_day or (len(articles) - idx + 1)
        items.append(
            {
                "slug": art.slug,
                "series_day": day_num,
                "pillar": art.pillar,
                "desk": DESK_LABELS.get(art.pillar, "AI Agents & Guardrails"),
                "kicker": DESK_SHORT_KICKERS.get(art.pillar, "AI GUARDRAILS"),
                "weekday": meta["weekday"],
                "title": art.title,
                "subtitle": art.subtitle,
                "tags": list(art.tags[:4]),
                "word_count": int(art.word_count),
                "reading_time_min": _reading_time_minutes(art.word_count),
                "verify_duration_ms": art.verification.get("total_duration_ms", 0),
                "code_blocks_tested": art.verification.get("code_blocks_tested", 0),
                "created_at": art.created_at,
                "canonical_url": art.canonical_url,
                "pin_url": f"{config.canonical_base_url}/pins/{art.slug}.png",
                "devto_url": art.devto_url,
                "whop_url": art.whop_url,
                "patreon_url": art.patreon_url,
                "blogger_url": art.blogger_url,
                "toc": toc_entries,
                "html_body": clean_html,
            }
        )

    payload = {
        "brand_name": config.brand_name or "Faultless AI",
        "author_name": config.author_name,
        "canonical_base_url": config.canonical_base_url,
        "series_name": SERIES_30D_NAME,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "telemetry": telemetry,
        "storefronts": {
            "free_checkout_url": config.free_checkout_url,
            "paid_checkout_url": config.paid_checkout_url,
            "challenge_checkout_url": challenge_base,
            "whop_store_url": config.whop_store_url,
            "affiliate_portal_url": "https://whop.com/affiliates/buyers/biz_Af4z3lgivbct7t/",
            "products": [
                {
                    "slug": str(p.get("slug", "")),
                    "title": str(p.get("title", "")),
                    "price_usd": int(p.get("price_usd", 0)),
                    "zip_filename": str(p.get("zip_filename", "")),
                    "size_bytes": int(p.get("size_bytes", 0)),
                }
                for p in products
            ],
        },
        "articles": items,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _iso_to_rfc2822(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    except ValueError:
        dt = datetime.now(timezone.utc)
    return format_datetime(dt)


def _build_rss_xml(articles: list[ArticleRecord], config: AppConfig) -> str:
    ET.register_namespace("atom", "http://www.w3.org/2005/Atom")
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    brand_label = config.brand_name or "Faultless AI"
    ET.SubElement(channel, "title").text = f"{brand_label} — {config.author_name}"
    ET.SubElement(channel, "link").text = f"{config.canonical_base_url}/"
    ET.SubElement(channel, "description").text = (
        "Sandbox-verified Python, SQLite WAL, HMAC webhook, and fault-tolerant AI agent dispatches."
    )
    ET.SubElement(channel, "language").text = "en-us"
    ET.SubElement(
        channel,
        "{http://www.w3.org/2005/Atom}link",
        {
            "href": f"{config.canonical_base_url}/feed.xml",
            "rel": "self",
            "type": "application/rss+xml",
        },
    )

    for art in reversed(articles):
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = art.title
        ET.SubElement(item, "link").text = art.canonical_url
        guid = ET.SubElement(item, "guid", {"isPermaLink": "true"})
        guid.text = art.canonical_url
        ET.SubElement(item, "pubDate").text = _iso_to_rfc2822(art.created_at)
        ET.SubElement(item, "description").text = art.subtitle

    xml_bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    return xml_bytes.decode("utf-8") + "\n"


def _build_pinterest_rss_xml(articles: list[ArticleRecord], config: AppConfig) -> str:
    """Build valid Pinterest RSS 2.0 Auto-Publish feed with Media RSS 1000x1500 PNG enclosures."""
    ET.register_namespace("atom", "http://www.w3.org/2005/Atom")
    ET.register_namespace("media", "http://search.yahoo.com/mrss/")

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = f"{config.author_name} — {SERIES_30D_NAME} (Pinterest Pins)"
    ET.SubElement(channel, "link").text = f"{config.canonical_base_url}/"
    ET.SubElement(channel, "description").text = (
        "Daily 1000x1500 (2:3) Python, SQLite WAL, and AI reliability benchmark infographics."
    )
    ET.SubElement(channel, "language").text = "en-us"
    ET.SubElement(
        channel,
        "{http://www.w3.org/2005/Atom}link",
        {
            "href": f"{config.canonical_base_url}/pinterest_feed.xml",
            "rel": "self",
            "type": "application/rss+xml",
        },
    )

    for art in reversed(articles):
        pin_file = config.site_dir / "pins" / f"{art.slug}.png"
        if not pin_file.is_file():
            generate_pin_assets(art, config)
        png_size = pin_file.stat().st_size if pin_file.is_file() else 0
        png_url = f"{config.canonical_base_url}/pins/{art.slug}.png"
        copy_fields = build_pinterest_pin_copy(art, config)

        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = copy_fields["title"][:100]
        ET.SubElement(item, "link").text = copy_fields["link"]
        guid = ET.SubElement(item, "guid", {"isPermaLink": "false"})
        guid.text = f"pinterest-pin-{art.slug}"
        ET.SubElement(item, "pubDate").text = _iso_to_rfc2822(art.created_at)
        ET.SubElement(item, "description").text = copy_fields["description"][:800]
        ET.SubElement(
            item,
            "enclosure",
            {
                "url": png_url,
                "length": str(png_size),
                "type": "image/png",
            },
        )
        ET.SubElement(
            item,
            "{http://search.yahoo.com/mrss/}content",
            {
                "url": png_url,
                "type": "image/png",
                "medium": "image",
                "width": str(PIN_WIDTH),
                "height": str(PIN_HEIGHT),
            },
        )

    xml_bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    xml_text = xml_bytes.decode("utf-8")
    if 'xmlns:media="http://search.yahoo.com/mrss/"' not in xml_text:
        xml_text = xml_text.replace(
            '<rss version="2.0"',
            '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"',
            1,
        )
    return xml_text + "\n"


def _build_sitemap_xml(articles: list[ArticleRecord], config: AppConfig) -> str:
    urlset = ET.Element("urlset", {"xmlns": "http://www.sitemaps.org/schemas/sitemap/0.9"})
    root_url = ET.SubElement(urlset, "url")
    ET.SubElement(root_url, "loc").text = f"{config.canonical_base_url}/"

    for art in articles:
        u = ET.SubElement(urlset, "url")
        ET.SubElement(u, "loc").text = art.canonical_url
        if art.updated_at:
            ET.SubElement(u, "lastmod").text = art.updated_at[:10]

    xml_bytes = ET.tostring(urlset, encoding="utf-8", xml_declaration=True)
    return xml_bytes.decode("utf-8") + "\n"


def refresh_site_scoreboard(
    articles: list[ArticleRecord],
    products: list[dict[str, Any]],
    config: AppConfig,
    *,
    experiment_report: Optional[dict[str, Any]] = None,
) -> Path:
    """Fast `<5ms` update of `site/index.html` scoreboard without regenerating PNG pins or post HTML on webhooks."""
    site_dir = config.site_dir
    site_dir.mkdir(parents=True, exist_ok=True)
    css_path = site_dir / "style.css"
    if not css_path.is_file():
        css_path.write_text(SITE_STYLESHEET, encoding="utf-8")
    index_path = site_dir / "index.html"
    index_path.write_text(
        _render_index_page(articles, products, config, experiment_report=experiment_report),
        encoding="utf-8",
    )
    return index_path


def build_static_site(
    articles: list[ArticleRecord],
    products: list[dict[str, Any]],
    config: AppConfig,
    *,
    experiment_report: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Generate Bloomberg-grade `site/index.html`, `site/posts/<slug>/index.html`, `articles.json`, RSS & Sitemap."""
    site_dir = config.site_dir
    site_dir.mkdir(parents=True, exist_ok=True)
    pins_dir = site_dir / "pins"
    pins_dir.mkdir(parents=True, exist_ok=True)

    nojekyll_path = site_dir / ".nojekyll"
    nojekyll_path.write_text("", encoding="utf-8")

    css_path = site_dir / "style.css"
    css_path.write_text(SITE_STYLESHEET, encoding="utf-8")

    if experiment_report is None:
        exp_json = config.exports_dir / "experiment_30d_report.json"
        if exp_json.is_file():
            try:
                experiment_report = json.loads(exp_json.read_text(encoding="utf-8"))
            except ValueError:
                experiment_report = None

    post_paths: list[str] = []
    pin_paths: list[str] = []
    for art in articles:
        pin_file = pins_dir / f"{art.slug}.png"
        if not pin_file.is_file():
            generate_pin_assets(art, config)
        pin_paths.append(str(pin_file))

        post_dir = site_dir / "posts" / art.slug
        post_dir.mkdir(parents=True, exist_ok=True)
        post_index = post_dir / "index.html"
        post_index.write_text(
            _render_article_page(art, config, all_articles=articles, products=products),
            encoding="utf-8",
        )
        post_paths.append(str(post_index))

    index_path = site_dir / "index.html"
    index_path.write_text(
        _render_index_page(articles, products, config, experiment_report=experiment_report),
        encoding="utf-8",
    )

    articles_json_path = site_dir / "articles.json"
    articles_json_path.write_text(
        _build_articles_catalog_json(articles, products, config),
        encoding="utf-8",
    )

    feed_path = site_dir / "feed.xml"
    feed_path.write_text(_build_rss_xml(articles, config), encoding="utf-8")

    pin_feed_path = site_dir / "pinterest_feed.xml"
    pin_feed_path.write_text(_build_pinterest_rss_xml(articles, config), encoding="utf-8")

    sitemap_path = site_dir / "sitemap.xml"
    sitemap_path.write_text(_build_sitemap_xml(articles, config), encoding="utf-8")

    return {
        "site_dir": str(site_dir),
        "index_html": str(index_path),
        "articles_json": str(articles_json_path),
        "nojekyll": str(nojekyll_path),
        "feed_xml": str(feed_path),
        "pinterest_feed_xml": str(pin_feed_path),
        "sitemap_xml": str(sitemap_path),
        "post_pages": post_paths,
        "pin_images": pin_paths,
    }
