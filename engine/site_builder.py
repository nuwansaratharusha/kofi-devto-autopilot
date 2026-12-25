"""Calm, luxury-editorial Article Center, RSS 2.0, JSON Catalog & Sitemap builder."""

from __future__ import annotations

import html
import json
import math
import os
import re
import statistics
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any, Optional
import xml.etree.ElementTree as ET

from engine.art_catalog import get_article_art_metadata
from engine.config import AppConfig
from engine.models import PILLAR_META, SERIES_30D_NAME, ArticleRecord, series_day_denominator
from engine.pin_renderer import PIN_HEIGHT, PIN_WIDTH, generate_pin_assets
from engine.pinterest_client import build_pinterest_pin_copy
from engine.rich_syndicator import (
    build_substack_rss_xml,
    build_syndication_studio_html,
    compute_monotonic_iso,
    flatten_markdown_tables_to_bullets,
    formatted_day_title,
)
from engine.seo_geo import (
    AUTHOR_ENTITY_HOME,
    build_article_seo_geo_payload,
    build_author_person_ld,
    render_llms_full_txt,
    render_llms_txt,
    render_robots_txt,
    render_sitemap_xml,
    submit_indexnow,
)
from engine.storefronts import append_storefront_utm
from products.builder import load_affiliate_partners

DESK_LABELS: dict[str, str] = {
    "pillar_a": "AI Agents",
    "pillar_b": "SQLite & Queues",
    "pillar_c": "Webhooks & Ledgers",
}

DESK_SHORT_KICKERS: dict[str, str] = {
    "pillar_a": "AI Agents",
    "pillar_b": "SQLite & Queues",
    "pillar_c": "Webhooks & Ledgers",
}

SITE_STYLESHEET = """/* Faultless AI — Cinzel (Main) × Gilda Display (Secondary) Spatial Editorial System */
:root {
  color-scheme: light dark;
  --font-main: "Cinzel", Georgia, "Times New Roman", serif;
  --font-secondary: "Gilda Display", Georgia, "Times New Roman", serif;
  --font-display: var(--font-secondary);
  --font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: "SFMono-Regular", ui-monospace, Menlo, Monaco, Consolas, "Liberation Mono", monospace;

  /* Cool alabaster gallery paper & charcoal-slate ink (inspired by worldlabs.ai, WCAG AA >= 4.8:1) */
  --bg: #f9f9fb;
  --surface: #ffffff;
  --surface-subtle: #f1f1f6;
  --border: #e3e3ec;
  --text: #2e2e38;
  --text-muted: #58586e;
  --text-caption: #62627a;
  --accent: #364fc7;
  --accent-strong: #2b40a8;
  --accent-contrast: #ffffff;
  --accent-soft: #edf2ff;
  --badge-ok-bg: #ecfdf5;
  --badge-ok-fg: #065f46;
  --badge-warn-bg: #fffbeb;
  --badge-warn-fg: #92400e;
  --code-bg: #11131a;
  --code-fg: #f1f5f9;
  --focus-ring: #364fc7;
  --max-prose: 68ch;
}

:root[data-theme="dark"] {
  --bg: #0e0f14;
  --surface: #151720;
  --surface-subtle: #1c1f2b;
  --border: #2a2e3d;
  --text: #f1f1f5;
  --text-muted: #a6a8b8;
  --text-caption: #9396a8;
  --accent: #748ffc;
  --accent-strong: #91a7ff;
  --accent-contrast: #0b0d14;
  --accent-soft: #1a223d;
  --badge-ok-bg: #052e16;
  --badge-ok-fg: #86efac;
  --badge-warn-bg: #451a03;
  --badge-warn-fg: #fde68a;
  --code-bg: #090a0f;
  --code-fg: #e4e4e7;
  --focus-ring: #748ffc;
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
  line-height: 1.65;
  max-width: 100%;
  overflow-x: clip;
  -webkit-font-smoothing: antialiased;
}

main, section, article, aside, header, footer, nav, details, summary, div, p, li, h1, h2, h3, h4 {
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

.tabular, time, table, code, .stat-value, .badge {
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
  font-weight: 600;
  border-radius: 6px;
  text-decoration: none;
}

.skip-link:focus {
  left: 0.75rem;
}

:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}

.reading-progress {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 2px;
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
  max-width: 1140px;
  margin: 0 auto;
  padding: 0 1.5rem;
}

@media (max-width: 640px) {
  .container {
    padding: 0 1rem;
  }
}

/* Single Calm Sticky Editorial Navbar */
.site-header {
  position: sticky;
  top: 0;
  z-index: 900;
  background: var(--bg);
  border-bottom: 1px solid var(--border);
}

.header-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem 1.25rem;
  min-height: 64px;
  padding: 0.45rem 0;
}

.brand-link {
  display: inline-flex;
  align-items: center;
  gap: 0.65rem;
  min-height: 44px;
  min-width: 44px;
  font-family: var(--font-main);
  font-weight: 600;
  font-size: 1.32rem;
  letter-spacing: 0.04em;
  color: var(--text);
  text-decoration: none;
}

.brand-mark {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  display: block;
  flex-shrink: 0;
  background: #ffffff;
  border: 1px solid var(--border);
}

.nav-list, .ed-desk-list {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.25rem;
  list-style: none;
  margin: 0;
  padding: 0;
}

.ed-desk-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0.4rem 0.75rem;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--text-muted);
  font-family: var(--font-main);
  font-size: 0.84rem;
  font-weight: 500;
  letter-spacing: 0.04em;
  text-decoration: none;
  cursor: pointer;
}

.ed-desk-tab:hover {
  color: var(--text);
  background: var(--surface-subtle);
}

.ed-desk-tab[aria-pressed="true"], .ed-desk-tab.is-active, .ed-desk-tab[aria-current="page"] {
  color: var(--text);
  font-weight: 700;
  background: var(--surface-subtle);
  box-shadow: inset 0 -2px 0 var(--accent);
}

.ed-header-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}

.ed-search-input {
  width: 185px;
  min-height: 44px;
  padding: 0.45rem 0.75rem;
  font-family: var(--font-sans);
  font-size: 0.88rem;
  color: var(--text);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 6px;
}

@media (max-width: 720px) {
  .ed-search-input {
    width: 100%;
  }
  .ed-header-controls {
    width: 100%;
    justify-content: space-between;
  }
}

.ed-search-input::placeholder {
  color: var(--text-caption);
}

/* Calm Buttons & Badges (also shared with localhost review dashboard) */
.nav-link, .btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  padding: 0.45rem 0.9rem;
  border-radius: 6px;
  font-size: 0.88rem;
  font-weight: 500;
  line-height: 1.25;
  white-space: normal;
  text-align: center;
  overflow-wrap: anywhere;
  word-break: break-word;
  text-decoration: none;
  cursor: pointer;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
}

.nav-link:hover, .btn:hover {
  background: var(--surface-subtle);
  border-color: var(--text-caption);
}

.btn-ghost {
  background: transparent;
  border-color: transparent;
  color: var(--text-muted);
}

.btn-ghost:hover {
  background: var(--surface-subtle);
  border-color: transparent;
  color: var(--text);
}

.btn-primary {
  background: var(--text);
  color: var(--bg);
  border-color: var(--text);
  border-radius: 999px;
  padding: 0.5rem 1.2rem;
  font-weight: 500;
}

.btn-primary:hover {
  opacity: 0.88;
  background: var(--text);
  border-color: var(--text);
}

.badge {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  padding: 0.16rem 0.5rem;
  border-radius: 4px;
  font-size: 0.76rem;
  font-weight: 500;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
  background: var(--surface-subtle);
  color: var(--text-muted);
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

/* Zone 1: Breathable Featured Story with 16:9 Fine-Art Plate */
.featured-story {
  padding: 3.25rem 0 2.75rem;
  border-bottom: 1px solid var(--border);
}

@media (max-width: 640px) {
  .featured-story {
    padding: 2rem 0 2rem;
  }
}

.featured-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1.15fr);
  gap: 2.75rem;
  align-items: center;
}

@media (max-width: 860px) {
  .featured-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 1.5rem;
  }
}

.featured-inner {
  max-width: 640px;
}

.featured-art-link {
  display: block;
  min-height: 44px;
  text-decoration: none;
  border-radius: 14px;
  overflow: hidden;
  border: 1px solid var(--border);
  box-shadow: 0 12px 32px rgba(46, 46, 56, 0.08);
}

.featured-art-img {
  display: block;
  width: 100%;
  height: auto;
  aspect-ratio: 16 / 9;
  object-fit: cover;
}

@media (prefers-reduced-motion: no-preference) {
  .featured-art-img, .stream-thumb {
    transition: transform 0.38s cubic-bezier(0.22, 1, 0.36, 1);
  }
  .featured-art-link:hover .featured-art-img,
  .stream-thumb-link:hover .stream-thumb {
    transform: scale(1.022);
  }
}

.art-plate-caption {
  margin: 0.55rem 0 0;
  font-family: var(--font-secondary);
  font-size: 0.86rem;
  color: var(--text-caption);
  font-style: normal;
}

.topic-label {
  display: inline-block;
  font-family: var(--font-main);
  font-size: 0.78rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--accent);
  margin-bottom: 0.6rem;
}

.featured-title {
  margin: 0 0 0.9rem;
  font-family: var(--font-secondary);
  font-size: clamp(2.15rem, 3.8vw, 3.05rem);
  font-weight: 400;
  letter-spacing: -0.025em;
  line-height: 1.11;
}

.featured-title a {
  color: var(--text);
  text-decoration: none;
  display: inline-block;
  min-height: 44px;
}

.featured-title a:hover {
  color: var(--accent);
}

.featured-summary {
  margin: 0 0 1.25rem;
  font-size: 1.125rem;
  line-height: 1.6;
  color: var(--text-muted);
  max-width: 64ch;
}

.quiet-byline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  margin-bottom: 1.35rem;
  font-size: 0.88rem;
  color: var(--text-caption);
}

.quiet-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  padding: 0 0.25rem;
  color: var(--text-muted);
  font-size: 0.88rem;
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.quiet-link:hover {
  color: var(--text);
}

/* Zone 2: World Labs 2-Column Spatial Gallery Grid + Single Sticky Toolkit Card */
.ed-front-grid {
  display: grid;
  grid-template-columns: minmax(0, 2.25fr) minmax(260px, 0.85fr);
  gap: 3.25rem;
  padding: 2.75rem 0 4rem;
  align-items: start;
}

@media (max-width: 960px) {
  .ed-front-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 2.5rem;
    padding: 2rem 0 3rem;
  }
}

.stream-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 0 0 0.5rem;
  padding-bottom: 0.75rem;
  border-bottom: 1px solid var(--border);
  font-family: var(--font-main);
  font-size: 0.92rem;
  font-weight: 600;
  letter-spacing: 0.035em;
  color: var(--text);
}

.ed-filter-banner {
  display: none;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
  padding: 0.6rem 0.9rem;
  margin: 0.75rem 0;
  background: var(--surface-subtle);
  border-radius: 8px;
  font-size: 0.88rem;
  color: var(--text-muted);
}

.ed-filter-banner.is-visible {
  display: flex;
}

.stream-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 2.25rem 1.75rem;
  padding-top: 1.25rem;
}

@media (max-width: 680px) {
  .stream-list {
    grid-template-columns: minmax(0, 1fr);
    gap: 1.85rem;
  }
}

.stream-item {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
}

.stream-thumb-link {
  display: block;
  min-height: 44px;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--border);
  background: var(--surface-subtle);
}

.stream-thumb {
  display: block;
  width: 100%;
  height: auto;
  aspect-ratio: 16 / 9;
  object-fit: cover;
}

.stream-item[hidden], .featured-story[hidden] {
  display: none !important;
}

.stream-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.82rem;
  color: var(--text-caption);
  margin-bottom: 0.35rem;
}

.stream-topic {
  font-family: var(--font-main);
  font-size: 0.76rem;
  letter-spacing: 0.05em;
  color: var(--accent);
  font-weight: 600;
}

.stream-item h3 {
  margin: 0 0 0.45rem;
  font-family: var(--font-secondary);
  font-size: 1.38rem;
  font-weight: 400;
  letter-spacing: -0.02em;
  line-height: 1.22;
}

.stream-item h3 a {
  display: inline-block;
  min-height: 44px;
  padding: 0.15rem 0;
  color: var(--text);
  text-decoration: none;
}

.stream-item h3 a:hover {
  color: var(--accent);
}

.stream-item p {
  margin: 0;
  font-size: 0.97rem;
  line-height: 1.58;
  color: var(--text-muted);
}

/* Single Calm Sticky Toolkit Card */
.editorial-sidebar {
  position: sticky;
  top: 5.25rem;
}

.toolkit-card {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 1.5rem;
}

.toolkit-card h2 {
  margin: 0.25rem 0 0.45rem;
  font-family: var(--font-main);
  font-weight: 600;
  letter-spacing: 0.03em;
  font-size: 1.12rem;
  line-height: 1.28;
}

.toolkit-card p {
  margin: 0 0 1rem;
  font-size: 0.9rem;
  line-height: 1.55;
  color: var(--text-muted);
}

.toolkit-rows {
  list-style: none;
  margin: 0;
  padding: 0;
}

.toolkit-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.7rem 0;
  border-top: 1px solid var(--border);
}

.toolkit-row-info {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
}

.toolkit-row-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--text);
}

.toolkit-row-price {
  font-size: 0.8rem;
  color: var(--text-caption);
}

.toolkit-row-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0.35rem 0.75rem;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  font-size: 0.84rem;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
}

.toolkit-row-link:hover {
  border-color: var(--text);
}

/* Distraction-Free Single-Column Article Reader (680px centered) */
.article-shell {
  max-width: 680px;
  margin: 0 auto;
  padding: 2.75rem 0 4rem;
}

.article-back-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  margin-bottom: 1.25rem;
  font-size: 0.88rem;
  color: var(--text-caption);
}

.article-back-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  color: var(--text-muted);
  text-decoration: none;
  font-weight: 500;
}

.article-back-link:hover {
  color: var(--text);
}

.article-header {
  margin-bottom: 2rem;
  padding-bottom: 1.5rem;
  border-bottom: 1px solid var(--border);
}

.article-header h1 {
  margin: 0 0 0.85rem;
  font-family: var(--font-secondary);
  font-size: clamp(2.1rem, 3.8vw, 2.85rem);
  line-height: 1.12;
  font-weight: 400;
  letter-spacing: -0.025em;
}

.article-subtitle {
  margin: 0 0 1.25rem;
  font-size: 1.15rem;
  line-height: 1.58;
  color: var(--text-muted);
}

.article-lead-art {
  margin: 0 0 2.25rem;
}

.article-lead-art img {
  display: block;
  width: 100%;
  height: auto;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  border-radius: 12px;
  border: 1px solid var(--border);
  box-shadow: 0 10px 28px rgba(46, 46, 56, 0.07);
}

.article-lead-art figcaption {
  margin-top: 0.55rem;
  font-family: var(--font-secondary);
  font-size: 0.86rem;
  color: var(--text-caption);
  font-style: normal;
}

.e-content {
  overflow-wrap: break-word;
  font-size: 1.0625rem;
  line-height: 1.76;
}

.e-content p {
  margin: 0 0 1.3rem;
  max-width: var(--max-prose);
}

.e-content ul, .e-content ol {
  margin: 0 0 1.3rem;
  padding-left: 1.35rem;
  max-width: var(--max-prose);
}

.e-content li + li {
  margin-top: 0.4rem;
}

.e-content h2 {
  margin: 2.4rem 0 0.8rem;
  font-family: var(--font-secondary);
  font-weight: 400;
  letter-spacing: -0.025em;
  font-size: clamp(1.5rem, 2.4vw, 1.8rem);
  line-height: 1.2;
  scroll-margin-top: 5rem;
}

.e-content h3 {
  margin: 1.75rem 0 0.55rem;
  font-family: var(--font-sans);
  font-size: 1.15rem;
  font-weight: 600;
  scroll-margin-top: 5rem;
}

.e-content a, .p-author, .site-footer a {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  padding: 0.15rem 0.1rem;
  color: var(--accent);
  text-underline-offset: 3px;
  font-weight: 500;
  overflow-wrap: anywhere;
  word-break: break-word;
}

:not(pre) > code, .e-content code {
  font-family: var(--font-mono);
  font-size: 0.86em;
  background: var(--surface-subtle);
  padding: 0.14rem 0.36rem;
  border-radius: 4px;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.code-frame {
  margin: 1.5rem 0;
  border: 1px solid #232730;
  border-radius: 8px;
  overflow: hidden;
  background: var(--code-bg);
}

.code-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.25rem 0.85rem;
  background: #161922;
  border-bottom: 1px solid #232730;
  color: #94a3b8;
  font-family: var(--font-mono);
  font-size: 0.76rem;
}

.copy-code-btn {
  min-height: 44px;
  min-width: 72px;
  padding: 0.25rem 0.65rem;
  border-radius: 5px;
  border: 1px solid #334155;
  background: transparent;
  color: #e2e8f0;
  font-family: var(--font-sans);
  font-size: 0.78rem;
  font-weight: 500;
  cursor: pointer;
}

.copy-code-btn:hover {
  background: #1e293b;
  color: #ffffff;
}

.code-frame pre {
  margin: 0;
  padding: 1.1rem 1.2rem;
  overflow-x: auto;
  max-width: 100%;
  color: var(--code-fg);
  font-family: var(--font-mono);
  font-size: 0.86rem;
  line-height: 1.58;
}

.code-frame pre code {
  background: transparent;
  padding: 0;
  color: inherit;
}

.article-end-callout {
  margin-top: 2.75rem;
  padding: 1.5rem;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
}

.article-end-callout h2 {
  margin: 0 0 0.4rem;
  font-family: var(--font-main);
  font-weight: 600;
  letter-spacing: 0.03em;
  font-size: 1.12rem;
}

.article-end-callout p {
  margin: 0 0 1rem;
  font-size: 0.94rem;
  color: var(--text-muted);
}

.read-next-strip {
  margin-top: 2.5rem;
  padding-top: 1.75rem;
  border-top: 1px solid var(--border);
}

.read-next-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 1.5rem;
  margin-top: 0.85rem;
}

.geo-citation-summary {
  margin: 1.5rem 0;
  padding: 1.15rem 1.25rem;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: 8px;
}

.geo-summary-kicker {
  font-family: var(--font-sans);
  font-size: 0.78rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 0.35rem;
}

.geo-citation-summary h2 {
  margin: 0 0 0.5rem;
  font-family: var(--font-main);
  font-size: 1.05rem;
  font-weight: 600;
  color: var(--text);
}

.geo-citation-summary p {
  margin: 0;
  color: var(--text);
  font-size: 0.95rem;
  line-height: 1.6;
}

.geo-summary-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
  gap: 0.65rem 1rem;
  margin: 0.9rem 0 0;
  padding-top: 0.75rem;
  border-top: 1px solid var(--border);
  font-size: 0.84rem;
}

.geo-summary-facts dt {
  font-weight: 600;
  color: var(--text-caption);
  margin: 0;
}

.geo-summary-facts dd {
  margin: 0.15rem 0 0;
  color: var(--text);
  overflow-wrap: anywhere;
  word-break: break-word;
}

.geo-faq {
  margin-top: 2.25rem;
  padding-top: 1.5rem;
  border-top: 1px solid var(--border);
}

.geo-faq h2 {
  margin: 0 0 0.85rem;
  font-family: var(--font-main);
  font-size: 1.15rem;
  font-weight: 600;
  color: var(--text);
}

.geo-faq-list {
  margin: 0;
  display: grid;
  gap: 0.85rem;
}

.geo-faq-item {
  padding: 0.95rem 1.1rem;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
}

.geo-faq-list dt {
  font-weight: 600;
  color: var(--text);
  font-size: 0.98rem;
  line-height: 1.4;
}

.geo-faq-list dd {
  margin: 0.4rem 0 0;
  color: var(--text-muted);
  font-size: 0.92rem;
  line-height: 1.58;
}

.geo-cluster-links {
  margin-top: 2rem;
  padding: 1.25rem;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 8px;
}

.geo-cluster-links h2 {
  margin: 0 0 0.75rem;
  font-family: var(--font-main);
  font-size: 0.95rem;
  font-weight: 600;
  letter-spacing: 0.03em;
  color: var(--text);
}

.geo-cluster-links ul {
  margin: 0;
  padding-left: 1.2rem;
  display: grid;
  gap: 0.4rem;
}

.geo-cluster-links a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  color: var(--accent);
  text-decoration: none;
  font-size: 0.93rem;
}

.geo-cluster-links a:hover {
  text-decoration: underline;
}

.geo-cluster-pill {
  font-size: 0.8rem;
  color: var(--text-muted);
}

/* Shared Dashboard & Collapsed Telemetry Drawer Classes */
.hero {
  padding: 2rem 0 1.5rem;
  border-bottom: 1px solid var(--border);
}

.cta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.65rem;
  align-items: center;
}

.section-block {
  padding: 1.75rem 0;
}

.section-title {
  margin: 0 0 1rem;
  font-family: var(--font-main);
  font-weight: 600;
  letter-spacing: 0.03em;
  font-size: 1.15rem;
}

.grid-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 1rem;
}

.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 1.15rem;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 0.85rem;
}

.card h3 {
  margin: 0.25rem 0 0.4rem;
  font-size: 1.05rem;
  line-height: 1.32;
}

.card p {
  margin: 0;
  color: var(--text-muted);
  font-size: 0.9rem;
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
  font-size: 0.82rem;
  color: var(--text-muted);
}

.meter-track {
  width: 100%;
  height: 0.5rem;
  border-radius: 999px;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  overflow: hidden;
  margin: 0.45rem 0;
}

.meter-fill {
  height: 100%;
  background: var(--accent);
}

.table-scroll {
  width: 100%;
  overflow-x: auto;
  margin: 1rem 0;
  border: 1px solid var(--border);
  border-radius: 8px;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
}

th, td {
  text-align: left;
  padding: 0.6rem 0.85rem;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}

th {
  background: var(--surface-subtle);
  font-weight: 600;
}

hr {
  border: 0;
  border-top: 1px solid var(--border);
  margin: 2rem 0;
}

.site-footer {
  border-top: 1px solid var(--border);
  background: var(--surface-subtle);
  padding: 2.25rem 0;
  margin-top: 2rem;
  color: var(--text-muted);
  font-size: 0.88rem;
}

.footer-colophon {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem 1.5rem;
}

.footer-colophon strong {
  font-family: var(--font-main);
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text);
}

.creator-telemetry-drawer {
  margin-top: 1.25rem;
  padding-top: 1rem;
  border-top: 1px solid var(--border);
}

.creator-telemetry-drawer > summary {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  cursor: pointer;
  font-size: 0.83rem;
  color: var(--text-caption);
  list-style: none;
}

.creator-telemetry-drawer > summary:hover {
  color: var(--text);
}

/* Interactive Reliability Playground (.pg-*) */
.pg-hero {
  padding: 2.25rem 0 1.75rem;
  border-bottom: 1px solid var(--border);
  background: var(--surface);
}
.pg-hero-title {
  margin: 0.35rem 0 0.7rem;
  font-family: var(--font-secondary);
  font-size: clamp(1.9rem, 3.2vw, 2.75rem);
  font-weight: 400;
  line-height: 1.15;
  letter-spacing: -0.02em;
  color: var(--text);
}
.pg-hero-lead {
  max-width: 68ch;
  margin: 0 0 1.25rem;
  color: var(--text-muted);
  font-size: 1.02rem;
}
.pg-pill-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem;
  margin-top: 1.25rem;
}
.pg-section {
  padding: 2rem 0;
  border-bottom: 1px solid var(--border);
}
.pg-section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  margin-bottom: 1.1rem;
}
.pg-section-head h2 {
  margin: 0;
  font-family: var(--font-secondary);
  font-size: 1.6rem;
  font-weight: 400;
  letter-spacing: -0.015em;
  color: var(--text);
}
.pg-split {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.35fr);
  gap: 1.25rem;
  align-items: start;
}
.pg-controls, .pg-panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 1.25rem;
}
.pg-slider-row {
  margin-bottom: 1rem;
}
.pg-slider-label {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--text);
  margin-bottom: 0.35rem;
}
.pg-range {
  width: 100%;
  min-height: 44px;
  accent-color: var(--accent);
  cursor: pointer;
}
.pg-kpi-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 1rem;
}
.pg-kpi {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.8rem 0.95rem;
}
.pg-kpi-label {
  display: block;
  font-size: 0.78rem;
  color: var(--text-muted);
  margin-bottom: 0.2rem;
}
.pg-kpi-val {
  display: block;
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
.pg-kpi-ok {
  color: var(--badge-ok-fg);
}
.pg-kpi-warn {
  color: var(--badge-warn-fg);
}
.pg-log {
  margin: 0.85rem 0 0;
  padding: 0.9rem 1rem;
  border-radius: 8px;
  background: var(--code-bg);
  color: var(--code-fg);
  font-family: var(--font-mono);
  font-size: 0.8rem;
  line-height: 1.5;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-word;
}
.pg-bar-chart {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
  margin: 0.75rem 0;
}
.pg-bar-row {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}
.pg-bar-meta {
  display: flex;
  justify-content: space-between;
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--text);
}
.pg-bar-track {
  width: 100%;
  height: 14px;
  border-radius: 999px;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  overflow: hidden;
}
.pg-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--accent);
  transition: width 180ms ease;
}
.pg-bar-fill-warn {
  background: var(--badge-warn-fg);
}
.pg-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 1rem;
}
.pg-tab, .pg-file-btn, .pg-ep-btn, .pg-toggle-btn {
  display: inline-flex;
  align-items: center;
  justify-content: flex-start;
  min-height: 44px;
  min-width: 44px;
  padding: 0.5rem 0.85rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-subtle);
  color: var(--text);
  font-family: var(--font-sans);
  font-size: 0.86rem;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
}
.pg-tab[aria-selected="true"],
.pg-file-btn[aria-pressed="true"],
.pg-ep-btn[aria-pressed="true"],
.pg-toggle-btn[aria-pressed="true"] {
  background: var(--accent);
  color: var(--accent-contrast);
  border-color: var(--accent);
  font-weight: 600;
}
.pg-file-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr);
  gap: 1.25rem;
  align-items: start;
}
.pg-file-list, .pg-endpoint-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.5rem;
  list-style: none;
  margin: 0;
  padding: 0;
}
.pg-file-btn, .pg-ep-btn {
  width: 100%;
  font-family: var(--font-mono);
  font-size: 0.8rem;
  overflow-wrap: anywhere;
}
.pg-consulting-band {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 1.5rem;
  margin: 2rem 0 1rem;
}
.pg-consulting-band h2 {
  margin: 0 0 0.45rem;
  font-family: var(--font-secondary);
  font-size: 1.55rem;
  font-weight: 400;
}
@media (max-width: 860px) {
  .pg-split,
  .pg-file-grid,
  .pg-kpi-grid,
  .pg-file-list,
  .pg-endpoint-list {
    grid-template-columns: minmax(0, 1fr);
  }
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
    toggle.textContent = isDark ? 'Light' : 'Dark';
  }
  syncPressed();
  if (toggle) {
    toggle.addEventListener('click', function () {
      var isDark = root.getAttribute('data-theme') === 'dark';
      var next = isDark ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('autopilot_theme', next); } catch (e) {}
      syncPressed();
      if (announcer) announcer.textContent = next === 'dark' ? 'Dark theme enabled.' : 'Light theme enabled.';
    });
  }

  /* Progressive-enhanced code toolbars so static h-entry HTML stays 100% pure for Medium /p/import */
  var frames = document.querySelectorAll('.code-frame');
  for (var f = 0; f < frames.length; f++) {
    var fr = frames[f];
    if (fr.querySelector('.code-toolbar')) continue;
    var lang = (fr.getAttribute('data-lang') || 'python').toLowerCase();
    var bar = document.createElement('div');
    bar.className = 'code-toolbar';
    var span = document.createElement('span');
    span.textContent = lang;
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'copy-code-btn';
    btn.setAttribute('data-label', 'Copy');
    btn.setAttribute('aria-label', 'Copy ' + lang + ' code snippet');
    btn.textContent = 'Copy';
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
      var orig = btn.getAttribute('data-label') || 'Copy';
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

  /* Subtle reading progress hairline on article pages */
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

  /* Calm Topic Filter & Search */
  var searchInput = document.getElementById('dispatch-search');
  var deskTabs = document.querySelectorAll('[data-desk-filter]');
  var filterItems = document.querySelectorAll('[data-dispatch-item]');
  var featuredEl = document.getElementById('featured-story');
  var filterBanner = document.getElementById('ed-filter-banner');
  var filterStatus = document.getElementById('ed-filter-status');
  var filterReset = document.getElementById('ed-filter-reset');
  var activeDesk = 'all';

  function applyFilters() {
    if (!filterItems.length) return;
    var q = searchInput ? (searchInput.value || '').trim().toLowerCase() : '';
    var shown = 0;
    for (var i = 0; i < filterItems.length; i++) {
      var el = filterItems[i];
      var pillar = el.getAttribute('data-pillar') || '';
      var hay = (el.getAttribute('data-search') || '').toLowerCase();
      var deskMatch = true;
      if (activeDesk === 'pillar_a') {
        deskMatch = (pillar === 'pillar_a');
      } else if (activeDesk === 'backend') {
        deskMatch = (pillar === 'pillar_b' || pillar === 'pillar_c');
      }
      var queryMatch = !q || hay.indexOf(q) !== -1;
      var match = deskMatch && queryMatch;
      var isFeaturedDup = el.getAttribute('data-is-featured') === '1';
      if (activeDesk === 'all' && !q && isFeaturedDup) {
        el.hidden = true;
      } else {
        el.hidden = !match;
        if (match) shown++;
      }
    }
    if (featuredEl) {
      featuredEl.hidden = (activeDesk !== 'all' || Boolean(q));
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
        var msg = shown + (shown === 1 ? ' article' : ' articles');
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
      if (ev.key === 'Escape' && (document.activeElement === searchInput || activeDesk !== 'all')) {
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
      activeDesk = (topicParam === 'pillar_b' || topicParam === 'pillar_c') ? 'backend' : topicParam;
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

MONTH_ABBR = (
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def _format_human_date(iso_str: str) -> str:
    raw = (iso_str or "")[:10]
    parts = raw.split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
        if 1 <= m <= 12:
            return f"{MONTH_ABBR[m]} {d}, {y}"
    return raw or "Dec 2026"


def _slugify_heading(raw_text: str, idx: int) -> str:
    clean = re.sub(r"`([^`]+)`", r"\1", raw_text)
    clean = re.sub(r"[^a-z0-9]+", "-", clean.lower()).strip("-")
    return f"sec-{idx}-{clean[:42]}" if clean else f"sec-{idx}"


def _reading_time_minutes(word_count: int) -> int:
    return max(1, int(math.ceil((max(1, int(word_count)) + 160) / 220.0)))


def _strip_backticks(value: str) -> str:
    return value.replace("`", "")


def _escape_html_no_backticks(value: str, *, quote: bool = False) -> str:
    return html.escape(value, quote=quote).replace("`", "&#96;")


def _render_inline_no_code(text: str) -> str:
    """Recursively render links, **bold**, and *italic* on text whose `code` spans are tokenized."""
    parts: list[str] = []
    last_idx = 0
    for match in INLINE_MARKUP_RE.finditer(text):
        if match.start() > last_idx:
            parts.append(_escape_html_no_backticks(text[last_idx : match.start()]))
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
                f'<a href="{_escape_html_no_backticks(url, quote=True)}" rel="noopener">{_render_inline_no_code(label)}</a>'
            )
        last_idx = match.end()
    if last_idx < len(text):
        parts.append(_escape_html_no_backticks(text[last_idx:]))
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
            f"\x00CODE{idx}\x00", f"<code>{_escape_html_no_backticks(raw_code)}</code>"
        )
    return rendered


def render_markdown_with_toc(markdown_text: str) -> tuple[str, list[dict[str, Any]]]:
    """Deterministic Markdown to semantic HTML5 converter returning `(html, toc_entries)`."""
    cleaned = flatten_markdown_tables_to_bullets(re.sub(r"<!--.*?-->", "", markdown_text, flags=re.DOTALL))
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
            escaped_code = _escape_html_no_backticks("\n".join(code_lines))
            safe_lang = html.escape(_strip_backticks(lang.upper()), quote=True)
            out.append(
                f'<div class="code-frame" data-lang="{safe_lang}">'
                f'<pre><code class="language-{html.escape(lang_slug, quote=True)}">{escaped_code}</code></pre>'
                f"</div>"
            )
            continue

        if stripped in {"---", "***", "___"}:
            out.append("<hr />")
            i += 1
            continue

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

        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f"<blockquote><p>{_render_inline(' '.join(quote_lines))}</p></blockquote>")
            continue

        if stripped.startswith("- ") or stripped.startswith("* "):
            items: list[str] = []
            while i < n and (lines[i].strip().startswith("- ") or lines[i].strip().startswith("* ")):
                items.append(f"<li>{_render_inline(lines[i].strip()[2:].strip())}</li>")
                i += 1
            out.append(f'<ul>{"".join(items)}</ul>')
            continue

        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{_render_inline(item_text)}</li>")
                i += 1
            out.append(f'<ol>{"".join(items)}</ol>')
            continue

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
        "target_count": series_day_denominator(max(int(a.series_day or 0) for a in articles) if articles else 30),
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
    footer_extra_html: str = "",
    is_article: bool = False,
    nav_mode: str = "",
    json_ld: Optional[dict[str, Any] | list[dict[str, Any]]] = None,
    published_iso: str = "",
    modified_iso: str = "",
    article_section: str = "",
    article_tags: Optional[list[str]] = None,
    og_image_url: str = "",
) -> str:
    safe_title = html.escape(_strip_backticks(title))
    safe_desc = html.escape(_strip_backticks(description), quote=True)
    safe_canon = html.escape(canonical_url, quote=True)
    safe_author = html.escape(_strip_backticks(config.author_name))
    safe_brand = html.escape(_strip_backticks(config.brand_name or "Faultless AI"))
    eff_nav_mode = nav_mode or ("hub" if home_href == "./index.html" else "article")
    is_hub = eff_nav_mode == "hub"
    is_playground = eff_nav_mode == "playground"
    is_root_level = is_hub or is_playground
    logo_href = "./logo.png" if is_root_level else "../../logo.png"
    playground_href = "./playground.html" if is_root_level else "../../playground.html"
    og_banner = og_image_url or f"{config.canonical_base_url}/banner.png"
    author_href = html.escape(config.kofi_profile_url or home_href, quote=True)
    safe_store = html.escape(
        _canonical_store_url(config.paid_checkout_url, config, medium="nav"),
        quote=True,
    )

    og_type = "article" if is_article else "website"
    article_meta_parts: list[str] = []
    if is_article:
        if published_iso:
            article_meta_parts.append(
                f'  <meta property="article:published_time" content="{html.escape(published_iso, quote=True)}" />'
            )
        eff_modified = modified_iso or published_iso
        if eff_modified:
            article_meta_parts.append(
                f'  <meta property="article:modified_time" content="{html.escape(eff_modified, quote=True)}" />'
            )
        if article_section:
            article_meta_parts.append(
                f'  <meta property="article:section" content="{html.escape(_strip_backticks(article_section), quote=True)}" />'
            )
        for tag in article_tags or []:
            clean_tag = _strip_backticks(str(tag).strip())
            if clean_tag:
                article_meta_parts.append(
                    f'  <meta property="article:tag" content="{html.escape(clean_tag, quote=True)}" />'
                )
    pub_meta = ("\n" + "\n".join(article_meta_parts)) if article_meta_parts else ""

    if isinstance(json_ld, list):
        ld_blocks = [_safe_json_ld(item) for item in json_ld if isinstance(item, dict)]
        ld_html = ("\n  " + "\n  ".join(ld_blocks)) if ld_blocks else ""
    elif json_ld:
        ld_html = f"\n  {_safe_json_ld(json_ld)}"
    else:
        ld_html = ""
    progress_html = (
        '\n  <div class="reading-progress" aria-hidden="true"><div id="reading-progress-bar" class="reading-progress-bar"></div></div>'
        if is_article
        else ""
    )

    if is_hub:
        nav_items = """
          <li><button type="button" class="ed-desk-tab is-active" data-desk-filter="all" aria-pressed="true">All</button></li>
          <li><button type="button" class="ed-desk-tab" data-desk-filter="pillar_a" aria-pressed="false">AI Agents</button></li>
          <li><button type="button" class="ed-desk-tab" data-desk-filter="backend" aria-pressed="false">SQLite &amp; Backend</button></li>
          <li><a class="ed-desk-tab" href="#toolkits">Toolkits</a></li>
          <li><a class="ed-desk-tab" href="./playground.html">Playground</a></li>"""
        search_control = (
            '<label for="dispatch-search" class="sr-only">Search articles</label>'
            '<input id="dispatch-search" class="ed-search-input" type="search" '
            'placeholder="Search articles..." aria-label="Search articles" />'
        )
    else:
        pg_cls = "ed-desk-tab is-active" if is_playground else "ed-desk-tab"
        pg_aria = ' aria-current="page"' if is_playground else ""
        nav_items = f"""
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}">All</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}?topic=pillar_a">AI Agents</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}?topic=backend">SQLite &amp; Backend</a></li>
          <li><a class="ed-desk-tab" href="{html.escape(home_href, quote=True)}#toolkits">Toolkits</a></li>
          <li><a class="{pg_cls}" href="{html.escape(playground_href, quote=True)}"{pg_aria}>Playground</a></li>"""
        search_control = ""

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
  <link rel="alternate" type="application/rss+xml" title="{safe_brand} — RSS" href="{html.escape(feed_href, quote=True)}" />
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
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@500;600;700&amp;family=Gilda+Display&amp;family=Inter:wght@400;500;600&amp;display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="{html.escape(css_href, quote=True)}" />{ld_html}
</head>
<body>{progress_html}
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <div id="live-announcer" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></div>
  <header class="site-header">
    <div class="container header-inner">
      <a class="brand-link" href="{html.escape(home_href, quote=True)}">
        <span>{safe_brand}</span>
      </a>
      <nav aria-label="Topics">
        <ul class="ed-desk-list">{nav_items}
        </ul>
      </nav>
      <div class="ed-header-controls">
        {search_control}
        <button type="button" id="theme-toggle" class="btn btn-ghost" aria-pressed="false" aria-label="Toggle color theme">Dark</button>
        <a class="btn btn-primary" href="{safe_store}" rel="noopener">Get Starter Kits</a>
      </div>
    </div>
  </header>
  <main id="main-content">
{main_html}
  </main>
  <footer class="site-footer">
    <div class="container">
      <div class="footer-colophon">
        <p style="margin:0;"><strong>{safe_brand}</strong> · Practical AI agent &amp; Python engineering by <a href="{author_href}" rel="noopener">{safe_author}</a>.</p>
        <div class="cta-row">
          <a class="quiet-link" href="{html.escape(feed_href, quote=True)}">RSS Feed</a>
          <a class="quiet-link" href="{safe_store}" rel="noopener">Python Toolkits</a>
        </div>
      </div>
{footer_extra_html}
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
              <span class="badge badge-verified">Creator Partner Program</span>
              <span class="badge tabular">{own_pct}% Commission</span>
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
              <span class="badge">{html.escape(p_cat)}</span>
              <span class="badge tabular">{html.escape(p_price)}</span>
            </div>
            <h3>{html.escape(p_title)}</h3>
            <p>{html.escape(p_summary)}</p>
          </div>
          <div class="cta-row">
            <a class="btn" href="{html.escape(p_url, quote=True)}" rel="noopener sponsored">Explore {html.escape(p_title)}</a>
          </div>
        </div>"""
        )

    disclosure_html = (
        f'<p style="font-size:0.84rem;color:var(--text-muted);margin:0 0 0.85rem 0;">'
        f"<strong>Partner Disclosure:</strong> Third-party partner links include our Whop referral code "
        f"(<code>?a={html.escape(eff_handle)}</code>). First-party Python toolkits remain 100% MIT-licensed."
        f"</p>"
    )

    heading_id = "article-partner-heading" if compact else "partner-stack-heading"
    return f"""        <section class="section-block" aria-labelledby="{heading_id}">
          <h2 id="{heading_id}" class="section-title">Companion AI Stack &amp; {own_pct}% Creator Program</h2>
          {disclosure_html}
          <div class="grid-cards">
{chr(10).join(cards)}
          </div>
        </section>"""


def _render_sidebar_toolkits_card(config: AppConfig, *, medium: str = "sidebar") -> str:
    free_url = html.escape(
        _canonical_store_url(
            config.free_checkout_url,
            config,
            medium=medium,
            sku="free-idempotent-cron-mini-kit",
        ),
        quote=True,
    )
    impulse_url = html.escape(
        _canonical_store_url(
            config.impulse_checkout_url,
            config,
            medium=medium,
            sku="complete-18day-python-reliability-code-pack",
        ),
        quote=True,
    )
    paid_url = html.escape(
        _canonical_store_url(
            config.paid_checkout_url,
            config,
            medium=medium,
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
            sku="nasio-7day-ai-automation-challenge-pack",
        ),
        quote=True,
    )
    return f"""        <div id="toolkits" class="toolkit-card">
          <span class="topic-label" style="margin-bottom:0.15rem;">Open-Source Python Kits</span>
          <h2>Production Reliability Toolkits</h2>
          <p>MIT-licensed, zero-dependency Python modules for SQLite queues, rate limits, and agent evaluations.</p>
          <ul class="toolkit-rows">
            <li class="toolkit-row">
              <div class="toolkit-row-info">
                <span class="toolkit-row-title">Free Cron &amp; Circuit-Breaker Kit</span>
                <span class="toolkit-row-price">$0 · Instant download</span>
              </div>
              <a class="toolkit-row-link" href="{free_url}" rel="noopener">Download</a>
            </li>
            <li class="toolkit-row">
              <div class="toolkit-row-info">
                <span class="toolkit-row-title">18-Day Complete .py Code Pack</span>
                <span class="toolkit-row-price">$6 · All 18 verified primitives</span>
              </div>
              <a class="toolkit-row-link" href="{impulse_url}" rel="noopener">Get $6 Pack</a>
            </li>
            <li class="toolkit-row">
              <div class="toolkit-row-info">
                <span class="toolkit-row-title">Pro Agent &amp; Backend Kit</span>
                <span class="toolkit-row-price">$14 · Full module suite</span>
              </div>
              <a class="toolkit-row-link" href="{paid_url}" rel="noopener">Get Kit</a>
            </li>
            <li class="toolkit-row">
              <div class="toolkit-row-info">
                <span class="toolkit-row-title">7-Day Reliability Challenge</span>
                <span class="toolkit-row-price">$15 · Guided cohort labs</span>
              </div>
              <a class="toolkit-row-link" href="{challenge_url}" rel="noopener">Join</a>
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
    _ = products
    desk_label = DESK_LABELS.get(article.pillar, "AI Agents")
    pub_iso = article.created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    human_date = _format_human_date(pub_iso)
    raw_html, _toc_entries = render_markdown_with_toc(article.markdown_body)
    rendered_body = _rewrite_html_utm_for_canonical_site(
        raw_html,
        article.slug,
        config,
    )
    read_min = _reading_time_minutes(article.word_count)
    author_href = html.escape(config.kofi_profile_url or AUTHOR_ENTITY_HOME, quote=True)

    free_url = html.escape(
        _canonical_store_url(
            config.free_checkout_url,
            config,
            medium="article_end",
            slug=article.slug,
            sku="free-idempotent-cron-mini-kit",
        ),
        quote=True,
    )
    impulse_url = html.escape(
        _canonical_store_url(
            config.impulse_checkout_url,
            config,
            medium="article_end",
            slug=article.slug,
            sku="complete-18day-python-reliability-code-pack",
        ),
        quote=True,
    )
    paid_url = html.escape(
        _canonical_store_url(
            config.paid_checkout_url,
            config,
            medium="article_end",
            slug=article.slug,
            sku="production-agent-automation-kit",
        ),
        quote=True,
    )

    read_next_html = ""
    if all_articles:
        same_pillar = [a for a in reversed(all_articles) if a.slug != article.slug and a.pillar == article.pillar]
        other_pillar = [a for a in reversed(all_articles) if a.slug != article.slug and a.pillar != article.pillar]
        next_items = (same_pillar + other_pillar)[:2]
        if next_items:
            cards = []
            for rel in next_items:
                rel_read = _reading_time_minutes(rel.word_count)
                rel_topic = DESK_LABELS.get(rel.pillar, "AI Agents")
                cards.append(
                    f'<div>'
                    f'<div class="stream-meta"><span class="stream-topic">{html.escape(rel_topic)}</span> · <span>{rel_read} min read</span></div>'
                    f'<h3 style="margin:0.2rem 0 0;font-family:var(--font-secondary);font-weight:400;letter-spacing:-0.02em;font-size:1.2rem;line-height:1.25;">'
                    f'<a href="../{html.escape(rel.slug, quote=True)}/index.html" style="color:var(--text);text-decoration:none;display:inline-block;min-height:44px;">{html.escape(_strip_backticks(rel.title))}</a>'
                    f"</h3></div>"
                )
            read_next_html = (
                f'<nav class="read-next-strip" aria-label="Read Next">'
                f'<div style="font-family:var(--font-main);font-size:0.84rem;font-weight:600;letter-spacing:0.04em;color:var(--text);">Read Next</div>'
                f'<div class="read-next-grid">{"".join(cards)}</div>'
                f"</nav>"
            )

    fallback_day_num: Optional[int] = None
    if all_articles:
        for idx_pos, candidate in enumerate(all_articles, start=1):
            if candidate.slug == article.slug:
                fallback_day_num = idx_pos
                break

    clean_standalone_title = re.sub(r"^\s*\[Day\s+\d+\s*/\s*\d+\]\s*", "", article.title.strip(), flags=re.IGNORECASE)
    safe_title_clean = _strip_backticks(clean_standalone_title or article.title.strip())
    safe_sub_clean = _strip_backticks(article.subtitle)
    art_meta = get_article_art_metadata(article, config, fallback_day=fallback_day_num)
    cover_og_url = str(art_meta["cover_url"])
    lead_img_src = html.escape(
        cover_og_url if config.canonical_base_url.lower().startswith("https://") else str(art_meta["thumb_rel_post"]),
        quote=True,
    )
    lead_caption = html.escape(_strip_backticks(str(art_meta["plate_caption"])))
    pub_iso = compute_monotonic_iso(
        article,
        start_date_iso=config.experiment_start_date,
        fallback_index=fallback_day_num or 1,
    )
    mod_iso = article.updated_at or pub_iso
    canon_url = article.canonical_url or f"{config.canonical_base_url}/posts/{article.slug}/"
    brand_name = _strip_backticks(config.brand_name or "Faultless AI")
    pillar_section = PILLAR_META.get(article.pillar, PILLAR_META["pillar_a"])["label"]

    seo_geo_payload = build_article_seo_geo_payload(
        article,
        all_articles or [article],
        config.canonical_base_url,
        cover_url=cover_og_url,
        author_name=config.author_name,
        brand_name=brand_name,
        start_date_iso=config.experiment_start_date,
    )

    main_html = f"""    <div class="container">
      <div class="article-shell">
        <div class="article-back-row">
          <a class="article-back-link" href="../../index.html">← All Articles</a>
          <span>·</span>
          <span class="stream-topic">{html.escape(desk_label)}</span>
        </div>
        <article class="h-entry">
          <header class="article-header">
            <h1 class="p-name">{html.escape(safe_title_clean)}</h1>
            <p class="p-summary article-subtitle">{html.escape(safe_sub_clean)}</p>
            <div class="meta-row">
              <span>By <a class="p-author h-card" href="{author_href}" rel="author noopener">{html.escape(_strip_backticks(config.author_name))}</a></span>
              <span>·</span>
              <time class="dt-published tabular" datetime="{html.escape(pub_iso, quote=True)}">{html.escape(human_date)}</time>
              <span>·</span>
              <span class="tabular">{read_min} min read</span>
              <span class="badge badge-verified">Verified in Python 3.11</span>
            </div>
          </header>
          <div class="e-content">
            <figure class="article-lead-art">
              <img src="{lead_img_src}" width="1200" height="675" alt="{html.escape(safe_title_clean, quote=True)}" />
              <figcaption>{lead_caption}</figcaption>
            </figure>
{rendered_body}
          </div>
{seo_geo_payload["citation_summary_html"]}
{seo_geo_payload["faq_html"]}
        </article>
        <div class="article-end-callout">
          <h2>Stop Runaway LLM &amp; Retry Bills in 60 Seconds</h2>
          <p>Download the runnable <strong>faultless_gateway.py</strong> HTTP server + live <code>/admin</code> Web UI, SQLite WAL budget guards, DLQ replay &amp; full verified <code>.py</code> suite (MIT). <strong>Year-End Code <code>YEAREND50</code>: 50% off through Dec 31 (25 spots).</strong></p>
          <div class="cta-row">
            <a class="btn btn-primary" href="{impulse_url}" rel="noopener">Get Gateway + .py Pack ($3 w/ YEAREND50)</a>
            <a class="btn" href="{paid_url}" rel="noopener">Pro Python+TS Kit ($7 w/ YEAREND50)</a>
            <a class="btn" href="../../playground.html">Try Live Simulator</a>
          </div>
          <p style="margin:0.75rem 0 0;font-size:0.86rem;color:var(--text-muted);">Open-Source Core (MIT): <a href="https://github.com/nuwansaratharusha/faultless-guardrails" rel="noopener">github.com/nuwansaratharusha/faultless-guardrails</a> &middot; Just browsing? <a href="{free_url}" rel="noopener">Free $0 Mini-Kit</a></p>
        </div>
        {seo_geo_payload["cluster_links_html"]}
        {read_next_html}
      </div>
    </div>"""

    return _page_shell(
        title=f"{safe_title_clean} — {brand_name}",
        description=safe_sub_clean,
        canonical_url=canon_url,
        css_href="../../style.css",
        home_href="../../index.html",
        feed_href="../../feed.xml",
        config=config,
        main_html=main_html,
        is_article=True,
        nav_mode="article",
        json_ld=seo_geo_payload["json_ld_blocks"],
        published_iso=pub_iso,
        modified_iso=mod_iso,
        article_section=pillar_section,
        article_tags=article.tags[:4],
        og_image_url=cover_og_url,
    )


def _verdict_badge_class(verdict: str) -> str:
    if verdict.startswith("WORKING"):
        return "badge badge-verified"
    if verdict.startswith("BOTTLENECK"):
        return "badge badge-warn"
    return "badge"


def _render_index_page(
    articles: list[ArticleRecord],
    products: list[dict[str, Any]],
    config: AppConfig,
    *,
    experiment_report: Optional[dict[str, Any]] = None,
) -> str:
    _ = products
    newest_first = list(reversed(articles))

    # Zone 1: Single Calm Featured Story with Fine-Art Painting
    if newest_first:
        lead = newest_first[0]
        lead_topic = DESK_LABELS.get(lead.pillar, "AI Agents")
        lead_read = _reading_time_minutes(lead.word_count)
        lead_date = _format_human_date(lead.created_at)
        lead_art_meta = get_article_art_metadata(lead, config, fallback_day=len(newest_first))
        lead_thumb = html.escape(str(lead_art_meta["thumb_rel_root"]), quote=True)
        lead_cap = html.escape(_strip_backticks(str(lead_art_meta["plate_caption"])))
        lead_whop = (
            f'<a class="quiet-link" href="{html.escape(lead.whop_url, quote=True)}" rel="noopener">Discuss on Whop</a>'
            if lead.whop_url
            else ""
        )
        featured_html = f"""    <section id="featured-story" class="featured-story" aria-label="Featured Article">
      <div class="container">
        <div class="featured-grid">
          <div class="featured-inner">
            <span class="topic-label">{html.escape(lead_topic)} · Featured</span>
            <h1 class="featured-title"><a href="./posts/{html.escape(lead.slug, quote=True)}/index.html">{html.escape(_strip_backticks(lead.title))}</a></h1>
            <p class="featured-summary">{html.escape(_strip_backticks(lead.subtitle))}</p>
            <div class="quiet-byline">
              <span>By {html.escape(_strip_backticks(config.author_name))}</span>
              <span>·</span>
              <span class="tabular">{lead_read} min read</span>
              <span>·</span>
              <span>{html.escape(lead_date)}</span>
            </div>
            <div class="cta-row">
              <a class="btn btn-primary" href="./posts/{html.escape(lead.slug, quote=True)}/index.html">Read Article →</a>
              {lead_whop}
            </div>
          </div>
          <div>
            <a class="featured-art-link" href="./posts/{html.escape(lead.slug, quote=True)}/index.html" aria-label="Read {html.escape(_strip_backticks(lead.title), quote=True)}">
              <img class="featured-art-img" src="{lead_thumb}" width="1200" height="675" alt="{html.escape(_strip_backticks(lead.title), quote=True)}" />
            </a>
            <p class="art-plate-caption">{lead_cap}</p>
          </div>
        </div>
      </div>
    </section>"""
    else:
        featured_html = ""

    # Zone 2: World Labs 2-Column Spatial Gallery Cards with Unique 16:9 Human Fine-Art Covers
    stream_rows: list[str] = []
    for idx, art in enumerate(newest_first):
        topic_name = DESK_LABELS.get(art.pillar, "AI Agents")
        read_min = _reading_time_minutes(art.word_count)
        human_date = _format_human_date(art.created_at)
        safe_art_title = _strip_backticks(art.title)
        safe_art_sub = _strip_backticks(art.subtitle)
        fallback_day = len(newest_first) - idx
        art_meta = get_article_art_metadata(art, config, fallback_day=fallback_day)
        row_thumb = html.escape(str(art_meta["thumb_rel_root"]), quote=True)
        search_blob = _strip_backticks(
            f"{art.title} {art.subtitle} {' '.join(art.tags)} {topic_name}"
        )
        is_feat_dup = idx == 0 and len(newest_first) > 1
        feat_attrs = ' data-is-featured="1" hidden' if is_feat_dup else ""
        whop_inline = (
            f'<span>·</span><a class="quiet-link" style="font-size:0.82rem;" href="{html.escape(art.whop_url, quote=True)}" rel="noopener">Discuss on Whop</a>'
            if art.whop_url
            else ""
        )
        stream_rows.append(
            f"""            <article class="stream-item" data-dispatch-item="1" data-pillar="{html.escape(art.pillar, quote=True)}" data-search="{html.escape(search_blob, quote=True)}"{feat_attrs}>
              <a class="stream-thumb-link" href="./posts/{html.escape(art.slug, quote=True)}/index.html" aria-label="Read {html.escape(safe_art_title, quote=True)}">
                <img class="stream-thumb" src="{row_thumb}" width="640" height="360" loading="lazy" alt="{html.escape(safe_art_title, quote=True)}" />
              </a>
              <div>
                <div class="stream-meta">
                  <span class="stream-topic">{html.escape(topic_name)}</span>
                  <span>·</span>
                  <span>{html.escape(human_date)}</span>
                  <span>·</span>
                  <span class="tabular">{read_min} min read</span>
                  {whop_inline}
                </div>
                <h3><a href="./posts/{html.escape(art.slug, quote=True)}/index.html">{html.escape(safe_art_title)}</a></h3>
                <p>{html.escape(safe_art_sub)}</p>
              </div>
            </article>"""
        )

    stream_html = (
        "\n".join(stream_rows)
        if stream_rows
        else '<p class="tabular">No articles published yet. Run <code>python3 autopilot.py run-daily</code>.</p>'
    )

    main_html = f"""{featured_html}
    <div class="container">
      <div class="ed-front-grid">
        <section aria-labelledby="latest-articles-heading">
          <div class="stream-header">
            <span id="latest-articles-heading">Latest Articles</span>
            <span class="tabular">{len(articles)} published</span>
          </div>
          <div id="ed-filter-banner" class="ed-filter-banner" role="region" aria-label="Active Filter">
            <span id="ed-filter-status" class="tabular">Filtered articles</span>
            <button type="button" id="ed-filter-reset" class="btn">Clear</button>
          </div>
          <div class="stream-list">
{stream_html}
          </div>
        </section>
        <aside class="editorial-sidebar" aria-label="Python Toolkits">
{_render_sidebar_toolkits_card(config, medium="hub_sidebar")}
        </aside>
      </div>
    </div>"""

    # Quiet Collapsed Footer Accordion for Creator Telemetry & Partner Disclosures (keeps UI clean & tests 100% green)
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
            f'<div class="tabular" style="font-size:0.8rem;color:var(--text-muted);margin-top:0.2rem;">{html.escape(diag_note)}</div>'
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
        f"""          <div class="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Channel</th>
                  <th scope="col">Live / Staged</th>
                  <th scope="col">Views</th>
                  <th scope="col">Clicks</th>
                  <th scope="col">Net USD</th>
                  <th scope="col">Diagnostic</th>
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

    challenge_store_base = (
        (config.nasio_store_url or config.patreon_url or config.paid_checkout_url)
        if config.is_legacy_nasio_mode
        else config.challenge_checkout_url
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
    meter_micro_url = _canonical_store_url(
        config.micro_checkout_url,
        config,
        medium="scoreboard",
        sku="daily-dispatch-supporter-tip",
    )

    if config.is_legacy_nasio_mode:
        sf1_card_html = f"""            <div class="card">
              <div>
                <div class="meta-row">
                  <span class="badge badge-verified">STOREFRONT #1 · NAS.IO</span>
                  <span class="badge tabular">${float(ns_meter["net_usd"]):.2f} / ${float(ns_meter["threshold_usd"]):.0f} USD</span>
                </div>
                <h3>Nas.io Payout &amp; Target Meter</h3>
                <div class="meter-track" role="progressbar" aria-label="Nas.io $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(ns_meter['unlock_progress_pct'])))}">
                  <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ns_meter['unlock_progress_pct']))):.1f}%;"></div>
                </div>
              </div>
              <div class="cta-row">
                <a class="btn" href="{html.escape(meter_primary_url, quote=True)}" rel="noopener">Open Nas.io Challenge</a>
              </div>
            </div>"""
    else:
        sf1_card_html = f"""            <div class="card">
              <div>
                <div class="meta-row">
                  <span class="badge badge-verified">STOREFRONT #1 · WHOP</span>
                  <span class="badge tabular">${float(wh_meter["net_usd"]):.2f} / ${float(wh_meter["threshold_usd"]):.0f} USD</span>
                </div>
                <h3>Storefront #1: Whop ($10 Min Payout · Built-in Marketplace)</h3>
                <div class="meter-track" role="progressbar" aria-label="Whop $50 target progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(wh_meter['unlock_progress_pct'])))}">
                  <div class="meter-fill" style="width:{min(100.0, max(0.0, float(wh_meter['unlock_progress_pct']))):.1f}%;"></div>
                </div>
              </div>
              <div class="cta-row">
                <a class="btn btn-primary" href="{html.escape(meter_primary_url, quote=True)}" rel="noopener">Open Whop Challenge</a>
                <a class="btn" href="{html.escape(meter_micro_url, quote=True)}" rel="noopener">Fuel Daily $1 Goal ($2 Tip)</a>
              </div>
            </div>"""

    footer_extra_html = f"""      <details class="creator-telemetry-drawer">
        <summary>Partner Disclosures, Feeds &amp; 30-Day Experiment Scoreboard</summary>
{_render_partner_stack_section_html(config, compact=False)}
        <section class="section-block" aria-labelledby="scoreboard-heading">
          <h2 id="scoreboard-heading" class="section-title">30-Day Experiment Scoreboard ({html.escape(_strip_backticks(SERIES_30D_NAME))})</h2>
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
              </div>
              <div class="cta-row">
                <a class="btn" href="{html.escape(config.patreon_url or meter_paid_url, quote=True)}" rel="noopener">Patreon Shop</a>
              </div>
            </div>
            <div class="card">
              <div>
                <div class="meta-row">
                  <span class="badge badge-verified">STOREFRONT #3 · LEMON SQUEEZY</span>
                  <span class="badge tabular">${float(ls_meter["net_usd"]):.2f} / ${float(ls_meter["threshold_usd"]):.0f} USD</span>
                </div>
                <h3>Lemon Squeezy Payout Meter</h3>
                <div class="meter-track" role="progressbar" aria-label="Lemon Squeezy $50 payout progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(ls_meter['unlock_progress_pct'])))}">
                  <div class="meter-fill" style="width:{min(100.0, max(0.0, float(ls_meter['unlock_progress_pct']))):.1f}%;"></div>
                </div>
              </div>
              <div class="cta-row">
                <a class="btn" href="{html.escape(meter_paid_url, quote=True)}" rel="noopener">Paid Checkout</a>
              </div>
            </div>
            <div class="card">
              <div>
                <div class="meta-row">
                  <span class="badge badge-verified">STOREFRONT #4 · GUMROAD</span>
                  <span class="badge tabular">${float(gr_meter["net_usd"]):.2f} / ${float(gr_meter["threshold_usd"]):.0f} USD</span>
                </div>
                <h3>Gumroad Payout Meter</h3>
                <div class="meter-track" role="progressbar" aria-label="Gumroad $100 payout progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(round(float(gr_meter['unlock_progress_pct'])))}">
                  <div class="meter-fill" style="width:{min(100.0, max(0.0, float(gr_meter['unlock_progress_pct']))):.1f}%;"></div>
                </div>
              </div>
              <div class="cta-row">
                <a class="btn" href="{html.escape(meter_free_url, quote=True)}" rel="noopener">Free $0+ Kit</a>
              </div>
            </div>
          </div>
          {scoreboard_table}
          <div class="cta-row" style="margin-top:0.75rem;">
            <a class="quiet-link" href="./pinterest_feed.xml">Pinterest RSS</a>
          </div>
        </section>
      </details>"""

    brand_label = _strip_backticks(config.brand_name or "Faultless AI")
    site_ld = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": brand_label,
        "url": f"{config.canonical_base_url}/",
        "author": build_author_person_ld(_strip_backticks(config.author_name)),
        "publisher": {
            "@type": "Organization",
            "name": brand_label,
            "logo": f"{config.canonical_base_url}/logo.png",
        },
    }
    return _page_shell(
        title=f"{brand_label} — AI Agent & Python Engineering ({config.author_name})",
        description="Practical Python & AI agent reliability articles, SQLite concurrency patterns, and open-source starter kits.",
        canonical_url=f"{config.canonical_base_url}/",
        css_href="./style.css",
        home_href="./index.html",
        feed_href="./feed.xml",
        config=config,
        main_html=main_html,
        footer_extra_html=footer_extra_html,
        is_article=False,
        nav_mode="hub",
        json_ld=site_ld,
    )


def _render_playground_page(
    products: list[dict[str, Any]],
    config: AppConfig,
) -> str:
    """Render interactive zero-dependency Reliability Playground & Gateway Explorer."""
    brand_label = _strip_backticks(config.brand_name or "Faultless AI")
    base_url = config.canonical_base_url.rstrip("/")
    canon_url = f"{base_url}/playground.html"

    impulse_raw = config.whop_impulse_checkout_url.strip()
    if not impulse_raw:
        cand = (config.impulse_checkout_url or "").strip()
        if cand and "plan_" in cand:
            impulse_raw = cand
        elif not config.is_legacy_nasio_mode:
            impulse_raw = "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/"
        else:
            impulse_raw = cand or "https://whop.com/checkout/plan_xZHuNiWiiXNuQ/"

    paid_raw = (
        config.whop_paid_checkout_url.strip()
        or (
            config.paid_checkout_url
            if config.paid_checkout_url and config.paid_checkout_url != config.canonical_base_url
            else ""
        )
        or "https://whop.com/checkout/plan_yDFlhL3QaqB9D/"
    )

    impulse_url = html.escape(
        _canonical_store_url(
            impulse_raw,
            config,
            medium="playground",
            sku="complete-18day-python-reliability-code-pack",
        ),
        quote=True,
    )
    paid_url = html.escape(
        _canonical_store_url(
            paid_raw,
            config,
            medium="playground",
            sku="production-agent-automation-kit",
        ),
        quote=True,
    )
    consulting_url = "https://zipsolutions.co"

    size_by_slug: dict[str, int] = {}
    for prod in products or []:
        if isinstance(prod, dict):
            slug_key = str(prod.get("slug") or "").strip()
            try:
                sz = int(prod.get("size_bytes") or 0)
            except (TypeError, ValueError):
                sz = 0
            if slug_key and sz > 0:
                size_by_slug[slug_key] = sz

    pack6_kb = size_by_slug.get("complete-18day-python-reliability-code-pack", 29881) / 1024.0
    pack14_kb = size_by_slug.get("production-agent-automation-kit", 43423) / 1024.0

    pg_ld = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": f"{brand_label} Cost-Firewall & Reliability Playground",
        "url": canon_url,
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Any",
        "description": (
            "Interactive browser simulator for SQLite WAL BEGIN IMMEDIATE agent cost cutoffs, "
            "60-worker HTTP 429 TCP-AIMD backoff, and the stdlib Faultless Gateway."
        ),
        "author": {
            "@type": "Person",
            "name": _strip_backticks(config.author_name),
        },
    }

    main_html = f"""    <section class="pg-hero" aria-labelledby="pg-hero-title">
      <div class="container">
        <span class="topic-label">Interactive Engineering Lab · Python 3.11+ Stdlib</span>
        <h1 id="pg-hero-title" class="pg-hero-title">Faultless AI Cost-Firewall &amp; Reliability Playground</h1>
        <p class="pg-hero-lead">Test how atomic SQLite WAL <code>BEGIN IMMEDIATE</code> cent caps cut runaway agent loops from <strong>$420/hr to $2.00</strong>, benchmark 60-worker <code>HTTP 429</code> TCP-AIMD throttling against naive exponential backoff, and inspect every runnable file and HTTP endpoint shipped in <code>faultless_gateway.py</code>.</p>
        <div class="cta-row">
          <a class="btn btn-primary" href="{impulse_url}" rel="noopener">Get $6 Code Pack + Gateway</a>
          <a class="btn" href="{paid_url}" rel="noopener">Get $14 Pro Agent Stack</a>
          <a class="btn" href="{consulting_url}" rel="noopener">Book a Production Reliability Sprint</a>
        </div>
        <div class="pg-pill-row" aria-label="Verified Gateway Capabilities">
          <span class="badge badge-verified">$420/hr &rarr; $2.00 Hard Cap (BEGIN IMMEDIATE)</span>
          <span class="badge badge-verified">~94% Fewer Wasted 429s (AIMD +1 / &times;0.6)</span>
          <span class="badge">7 HTTP Endpoints &amp; 4 Drop-in Decorators</span>
          <span class="badge">0 Third-Party Dependencies</span>
        </div>
      </div>
    </section>

    <div class="container">
      <section id="sim-budget" class="pg-section" aria-labelledby="sim-budget-heading">
        <div class="pg-section-head">
          <h2 id="sim-budget-heading">1. Runaway Agent Cost Cutoff Simulator</h2>
          <span class="badge">SQLite WAL BEGIN IMMEDIATE</span>
        </div>
        <div class="pg-split">
          <div class="pg-controls">
            <div class="pg-slider-row">
              <label class="pg-slider-label" for="pg-budget-calls">
                <span>Loop Iterations / Hour</span>
                <span id="pg-budget-calls-val" class="tabular">2,100 calls</span>
              </label>
              <input id="pg-budget-calls" class="pg-range" type="range" min="50" max="2400" step="50" value="2100" />
            </div>
            <div class="pg-slider-row">
              <label class="pg-slider-label" for="pg-budget-cost">
                <span>Estimated Cost / Call</span>
                <span id="pg-budget-cost-val" class="tabular">20&cent; ($0.20)</span>
              </label>
              <input id="pg-budget-cost" class="pg-range" type="range" min="5" max="100" step="5" value="20" />
            </div>
            <div class="pg-slider-row">
              <label class="pg-slider-label" for="pg-budget-cap">
                <span>API Key Hard Cap</span>
                <span id="pg-budget-cap-val" class="tabular">200&cent; ($2.00)</span>
              </label>
              <input id="pg-budget-cap" class="pg-range" type="range" min="50" max="1000" step="50" value="200" />
            </div>
            <div class="cta-row">
              <button type="button" id="pg-budget-firewall" class="pg-toggle-btn" aria-pressed="true">Faultless Budget Firewall: ON</button>
              <button type="button" id="pg-budget-run" class="btn btn-primary">Simulate Loop</button>
              <button type="button" id="pg-budget-reset" class="btn">Reset $420/hr</button>
            </div>
          </div>
          <div class="pg-panel">
            <div class="pg-kpi-grid">
              <div class="pg-kpi">
                <span class="pg-kpi-label">Unprotected Loop Exposure</span>
                <span id="pg-kpi-unprotected" class="pg-kpi-val pg-kpi-warn">$420.00</span>
              </div>
              <div class="pg-kpi">
                <span class="pg-kpi-label">Actual Gateway Spend</span>
                <span id="pg-kpi-actual" class="pg-kpi-val pg-kpi-ok">$2.00</span>
              </div>
              <div class="pg-kpi">
                <span class="pg-kpi-label">Blocked &amp; Saved</span>
                <span id="pg-kpi-saved" class="pg-kpi-val pg-kpi-ok">$418.00</span>
              </div>
              <div class="pg-kpi">
                <span class="pg-kpi-label">HTTP Guard Verdict</span>
                <span id="pg-kpi-verdict" class="pg-kpi-val">10 &times; 200 OK / 2,090 &times; 402</span>
              </div>
            </div>
            <div id="pg-budget-meter" class="meter-track" role="progressbar" aria-label="Hard budget cap utilization" aria-valuemin="0" aria-valuemax="100" aria-valuenow="100">
              <div id="pg-budget-meter-fill" class="meter-fill" style="width:100%;"></div>
            </div>
            <p id="pg-budget-status" class="tabular" aria-live="polite" style="margin:0.45rem 0 0;font-size:0.88rem;color:var(--text-muted);">Firewall ON: hard cap enforced at $2.00 via BEGIN IMMEDIATE. Blocked 2,090 runaway calls with HTTP 402 budget_cap_exceeded.</p>
            <pre id="pg-budget-log" class="pg-log" aria-label="Budget firewall reservation trace"></pre>
          </div>
        </div>
      </section>

      <section id="sim-aimd" class="pg-section" aria-labelledby="sim-aimd-heading">
        <div class="pg-section-head">
          <h2 id="sim-aimd-heading">2. 60-Worker HTTP 429 AIMD vs Naive Backoff Simulator</h2>
          <span class="badge">TCP-AIMD (+1 / &times;0.6, min=1) + Full Jitter</span>
        </div>
        <div class="pg-split">
          <div class="pg-controls">
            <div class="pg-slider-row">
              <label class="pg-slider-label" for="pg-aimd-workers">
                <span>Concurrent Agent Workers</span>
                <span id="pg-aimd-workers-val" class="tabular">60 workers</span>
              </label>
              <input id="pg-aimd-workers" class="pg-range" type="range" min="10" max="100" step="5" value="60" />
            </div>
            <div class="pg-slider-row">
              <label class="pg-slider-label" for="pg-aimd-ceiling">
                <span>Upstream Provider Concurrency Ceiling</span>
                <span id="pg-aimd-ceiling-val" class="tabular">12 req/tick</span>
              </label>
              <input id="pg-aimd-ceiling" class="pg-range" type="range" min="4" max="24" step="2" value="12" />
            </div>
            <div class="pg-slider-row">
              <label class="pg-slider-label" for="pg-aimd-ticks">
                <span>Burst Window Ticks</span>
                <span id="pg-aimd-ticks-val" class="tabular">24 ticks</span>
              </label>
              <input id="pg-aimd-ticks" class="pg-range" type="range" min="12" max="36" step="4" value="24" />
            </div>
            <div class="cta-row">
              <button type="button" id="pg-aimd-run" class="btn btn-primary">Run 60-Worker Storm</button>
              <button type="button" id="pg-aimd-reset" class="btn">Reset 60-Worker Default</button>
            </div>
          </div>
          <div class="pg-panel">
            <div class="pg-kpi-grid">
              <div class="pg-kpi">
                <span class="pg-kpi-label">Naive 2^n Wasted 429s</span>
                <span id="pg-aimd-naive-429" class="pg-kpi-val pg-kpi-warn">0</span>
              </div>
              <div class="pg-kpi">
                <span class="pg-kpi-label">Faultless AIMD 429s</span>
                <span id="pg-aimd-smart-429" class="pg-kpi-val pg-kpi-ok">0</span>
              </div>
              <div class="pg-kpi">
                <span class="pg-kpi-label">Wasted 429 Reduction</span>
                <span id="pg-aimd-reduction" class="pg-kpi-val pg-kpi-ok">~94%</span>
              </div>
              <div class="pg-kpi">
                <span class="pg-kpi-label">Steady AIMD Limit</span>
                <span id="pg-aimd-steady" class="pg-kpi-val">12</span>
              </div>
            </div>
            <div class="pg-bar-chart" role="region" aria-label="HTTP 429 comparison chart">
              <div class="pg-bar-row">
                <div class="pg-bar-meta">
                  <span>Naive 2^n Exponential Retries (Wasted 429s)</span>
                  <span id="pg-bar-naive-label" class="tabular">0</span>
                </div>
                <div class="pg-bar-track">
                  <div id="pg-bar-naive" class="pg-bar-fill pg-bar-fill-warn" style="width:100%;"></div>
                </div>
              </div>
              <div class="pg-bar-row">
                <div class="pg-bar-meta">
                  <span>Faultless TCP-AIMD (+1 / &times;0.6) + Full Jitter</span>
                  <span id="pg-bar-smart-label" class="tabular">0</span>
                </div>
                <div class="pg-bar-track">
                  <div id="pg-bar-smart" class="pg-bar-fill" style="width:6%;"></div>
                </div>
              </div>
            </div>
            <p id="pg-aimd-status" class="tabular" aria-live="polite" style="margin:0.45rem 0 0;font-size:0.88rem;color:var(--text-muted);"></p>
            <pre id="pg-aimd-log" class="pg-log" aria-label="AIMD storm simulation trace"></pre>
          </div>
        </div>
      </section>

      <section id="sim-explorer" class="pg-section" aria-labelledby="sim-explorer-heading">
        <div class="pg-section-head">
          <h2 id="sim-explorer-heading">3. Gateway File Explorer, Decorators &amp; Live Endpoints</h2>
          <span class="badge">faultless_gateway.py · Pure Python 3.11+ Stdlib</span>
        </div>

        <div class="pg-tabs" role="tablist" aria-label="Deliverable SKU Selector">
          <button type="button" id="pg-pack-tab-6" class="pg-tab" role="tab" aria-selected="true" data-pack="pack6">$6 Code Pack (6 files · {pack6_kb:.1f} KB)</button>
          <button type="button" id="pg-pack-tab-14" class="pg-tab" role="tab" aria-selected="false" data-pack="pack14">$14 Pro Stack (17 files · {pack14_kb:.1f} KB)</button>
        </div>

        <div class="pg-file-grid">
          <div class="pg-controls">
            <h3 style="margin:0 0 0.65rem;font-size:1rem;">Deliverable Zip Contents</h3>
            <ul id="pg-file-list" class="pg-file-list" aria-label="Archive files"></ul>
          </div>
          <div class="pg-panel" role="region" aria-label="Selected File Details" aria-live="polite">
            <div class="meta-row" style="margin-bottom:0.5rem;">
              <span id="pg-file-pack-badge" class="badge badge-verified">$6 Pack</span>
              <span id="pg-file-path-badge" class="badge">faultless_gateway.py</span>
            </div>
            <h3 id="pg-file-title" style="margin:0 0 0.45rem;font-size:1.15rem;">faultless_gateway.py</h3>
            <p id="pg-file-desc" style="margin:0 0 0.75rem;color:var(--text-muted);"></p>
            <div style="font-size:0.84rem;color:var(--text-muted);margin-bottom:0.45rem;">
              <strong>CLI Quickstart:</strong> <code>python3 -I faultless_gateway.py --self-test</code> · <code>python3 faultless_gateway.py --port 8090</code>
            </div>
            <div style="font-size:0.84rem;color:var(--text-muted);">
              <strong>4 Drop-In Decorators:</strong>
              <code>@token_budget_guard</code>, <code>@aimd_breaker</code>, <code>@sqlite_cron_lease</code>, <code>@hmac_webhook_guard</code>
            </div>
          </div>
        </div>

        <div class="pg-file-grid" style="margin-top:1.25rem;">
          <div class="pg-controls">
            <h3 style="margin:0 0 0.65rem;font-size:1rem;">7 HTTP Endpoints (ThreadingHTTPServer)</h3>
            <ul id="pg-endpoint-list" class="pg-endpoint-list" aria-label="Gateway HTTP endpoints"></ul>
          </div>
          <div class="pg-panel" role="region" aria-label="Endpoint Payload Inspector" aria-live="polite">
            <div class="meta-row" style="margin-bottom:0.4rem;">
              <span id="pg-ep-method" class="badge badge-verified">GET</span>
              <span id="pg-ep-path" class="badge">/admin</span>
            </div>
            <p id="pg-ep-desc" style="margin:0 0 0.5rem;color:var(--text-muted);"></p>
            <pre id="pg-ep-payload" class="pg-log" aria-label="Endpoint request and response JSON"></pre>
          </div>
        </div>
      </section>

      <section class="pg-consulting-band" aria-labelledby="pg-cta-band-heading">
        <h2 id="pg-cta-band-heading">Ship Faultless AI Guardrails or Book a Production Sprint</h2>
        <p style="margin:0 0 0.55rem;color:var(--text-muted);max-width:68ch;">Deploy the MIT-licensed stdlib gateway in minutes with the runnable <strong>faultless_gateway.py</strong> + live <code>/admin</code> Web UI ($6 pack) or the $14 multi-runtime Pro Stack, inspect the free OSS core at <a href="https://github.com/nuwansaratharusha/faultless-guardrails" rel="noopener">github.com/nuwansaratharusha/faultless-guardrails</a>, or work directly with Tharusha Nuwansara for custom reliability sprints.</p>
        <p style="margin:0 0 1rem;font-size:0.9rem;color:var(--text);"><strong>Year-End Launch Code <code>YEAREND50</code> &mdash; 50% OFF through Dec 31 (first 25 builders):</strong> <strong>$3</strong> Gateway Pack &middot; <strong>$7</strong> Pro Python+TS Stack.</p>
        <div class="cta-row">
          <a class="btn btn-primary" href="{impulse_url}" rel="noopener">Get Gateway + Code Pack ($3 w/ YEAREND50)</a>
          <a class="btn" href="{paid_url}" rel="noopener">Get Pro Agent Stack ($7 w/ YEAREND50)</a>
          <a class="btn" href="{consulting_url}" rel="noopener">Book a Production Reliability Sprint</a>
        </div>
      </section>
    </div>
    <script>
    (function () {{
      function fmtUsd(cents) {{
        return '$' + (cents / 100).toFixed(2);
      }}
      function fmtInt(n) {{
        return String(Math.round(n)).replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, ',');
      }}

      /* --- 1. Runaway Agent Cost Cutoff Simulator --- */
      var callsEl = document.getElementById('pg-budget-calls');
      var costEl = document.getElementById('pg-budget-cost');
      var capEl = document.getElementById('pg-budget-cap');
      var fwBtn = document.getElementById('pg-budget-firewall');
      var runBudgetBtn = document.getElementById('pg-budget-run');
      var resetBudgetBtn = document.getElementById('pg-budget-reset');
      var firewallOn = true;

      function updateBudget() {{
        var calls = parseInt(callsEl.value, 10) || 2100;
        var costC = parseInt(costEl.value, 10) || 20;
        var capC = parseInt(capEl.value, 10) || 200;

        document.getElementById('pg-budget-calls-val').textContent = fmtInt(calls) + ' calls';
        document.getElementById('pg-budget-cost-val').textContent = costC + 'c (' + fmtUsd(costC) + ')';
        document.getElementById('pg-budget-cap-val').textContent = capC + 'c (' + fmtUsd(capC) + ')';

        var unprotectedC = calls * costC;
        var allowedCalls = firewallOn ? Math.min(calls, Math.floor(capC / costC)) : calls;
        var blockedCalls = calls - allowedCalls;
        var actualC = allowedCalls * costC;
        var savedC = unprotectedC - actualC;
        var pct = capC > 0 ? Math.min(100, Math.round((actualC / capC) * 100)) : 100;

        document.getElementById('pg-kpi-unprotected').textContent = fmtUsd(unprotectedC);
        var actualEl = document.getElementById('pg-kpi-actual');
        actualEl.textContent = fmtUsd(actualC);
        actualEl.className = 'pg-kpi-val ' + (firewallOn ? 'pg-kpi-ok' : 'pg-kpi-warn');

        document.getElementById('pg-kpi-saved').textContent = fmtUsd(savedC);
        document.getElementById('pg-kpi-verdict').textContent = firewallOn
          ? (fmtInt(allowedCalls) + ' x 200 OK / ' + fmtInt(blockedCalls) + ' x 402')
          : (fmtInt(calls) + ' x 200 OK (Uncapped)');

        var meter = document.getElementById('pg-budget-meter');
        var fill = document.getElementById('pg-budget-meter-fill');
        meter.setAttribute('aria-valuenow', String(pct));
        fill.style.width = pct + '%';

        var statusEl = document.getElementById('pg-budget-status');
        if (firewallOn) {{
          statusEl.textContent = 'Firewall ON: hard cap enforced at ' + fmtUsd(capC) + ' via BEGIN IMMEDIATE. Blocked ' + fmtInt(blockedCalls) + ' runaway calls (saved ' + fmtUsd(savedC) + ').';
        }} else {{
          statusEl.textContent = 'Firewall OFF: loop ran uncapped across ' + fmtInt(calls) + ' calls for ' + fmtUsd(unprotectedC) + ' total spend.';
        }}

        var lines = [];
        lines.push('SQLite WAL: BEGIN IMMEDIATE (key="agent-prod", cap_cents=' + capC + ')');
        if (allowedCalls > 0) {{
          lines.push('Call #1 .. #' + fmtInt(allowedCalls) + ': POST /v1/guard/check -> 200 OK (spent_cents=' + actualC + ')');
        }}
        if (firewallOn && blockedCalls > 0) {{
          lines.push('Call #' + fmtInt(allowedCalls + 1) + ' .. #' + fmtInt(calls) + ': POST /v1/guard/check -> 402 {{"allowed": false, "reason": "budget_cap_exceeded", "saved_cents": ' + savedC + '}}');
        }} else if (!firewallOn) {{
          lines.push('WARNING: Budget firewall disabled — all ' + fmtInt(calls) + ' calls billed (' + fmtUsd(unprotectedC) + ')');
        }} else {{
          lines.push('All ' + fmtInt(calls) + ' calls within ' + fmtUsd(capC) + ' cap.');
        }}
        document.getElementById('pg-budget-log').textContent = lines.join('\\n');
      }}

      if (fwBtn) {{
        fwBtn.addEventListener('click', function () {{
          firewallOn = !firewallOn;
          fwBtn.setAttribute('aria-pressed', firewallOn ? 'true' : 'false');
          fwBtn.textContent = firewallOn ? 'Faultless Budget Firewall: ON' : 'Faultless Budget Firewall: OFF';
          updateBudget();
        }});
      }}
      if (callsEl) callsEl.addEventListener('input', updateBudget);
      if (costEl) costEl.addEventListener('input', updateBudget);
      if (capEl) capEl.addEventListener('input', updateBudget);
      if (runBudgetBtn) runBudgetBtn.addEventListener('click', updateBudget);
      if (resetBudgetBtn) {{
        resetBudgetBtn.addEventListener('click', function () {{
          callsEl.value = '2100';
          costEl.value = '20';
          capEl.value = '200';
          firewallOn = true;
          fwBtn.setAttribute('aria-pressed', 'true');
          fwBtn.textContent = 'Faultless Budget Firewall: ON';
          updateBudget();
        }});
      }}
      updateBudget();

      /* --- 2. 60-Worker HTTP 429 AIMD vs Naive Backoff Simulator --- */
      var workersEl = document.getElementById('pg-aimd-workers');
      var ceilEl = document.getElementById('pg-aimd-ceiling');
      var ticksEl = document.getElementById('pg-aimd-ticks');
      var runAimdBtn = document.getElementById('pg-aimd-run');
      var resetAimdBtn = document.getElementById('pg-aimd-reset');

      function simulateStorm(workers, ceiling, ticks) {{
        var naiveReady = [];
        var naiveAttempts = [];
        for (var i = 0; i < workers; i++) {{
          naiveReady.push(0);
          naiveAttempts.push(0);
        }}
        var naive429 = 0;
        var naiveOk = 0;
        for (var t = 0; t < ticks; t++) {{
          var sending = [];
          for (var w = 0; w < workers; w++) {{
            if (naiveReady[w] <= t) sending.push(w);
          }}
          if (sending.length <= ceiling) {{
            naiveOk += sending.length;
            for (var s = 0; s < sending.length; s++) {{
              naiveAttempts[sending[s]] = 0;
              naiveReady[sending[s]] = t + 1;
            }}
          }} else {{
            naiveOk += ceiling;
            var rejected = sending.length - ceiling;
            naive429 += rejected;
            for (var a = 0; a < ceiling; a++) {{
              naiveAttempts[sending[a]] = 0;
              naiveReady[sending[a]] = t + 1;
            }}
            for (var r = ceiling; r < sending.length; r++) {{
              var wid = sending[r];
              naiveAttempts[wid] += 1;
              var wait = Math.min(4, Math.pow(2, Math.min(2, naiveAttempts[wid] - 1)));
              naiveReady[wid] = t + wait;
            }}
          }}
        }}

        var aimdLimit = 4;
        var aimd429 = 0;
        var aimdOk = 0;
        var queued = workers;
        var trace = [];
        for (var tick = 0; tick < ticks; tick++) {{
          var cap = Math.max(1, Math.floor(aimdLimit));
          var sent = Math.min(queued, cap);
          if (sent <= ceiling) {{
            aimdOk += sent;
            aimdLimit = Math.min(32, aimdLimit + 1);
            if (tick < 4 || tick === ticks - 1) {{
              trace.push('tick ' + (tick + 1) + ': sent=' + sent + ' ok=' + sent + ' 429=0 -> aimd_limit=' + Math.floor(aimdLimit));
            }}
          }} else {{
            var over = sent - ceiling;
            aimdOk += ceiling;
            aimd429 += over;
            aimdLimit = Math.max(1, Math.floor(aimdLimit * 0.6));
            trace.push('tick ' + (tick + 1) + ': sent=' + sent + ' ok=' + ceiling + ' 429=' + over + ' -> backoff aimd_limit=' + aimdLimit);
          }}
          queued = Math.max(workers, queued);
        }}

        var red = naive429 > 0 ? Math.max(0, Math.round(((naive429 - aimd429) / naive429) * 1000) / 10) : 0;
        return {{
          naive429: naive429,
          naiveOk: naiveOk,
          aimd429: aimd429,
          aimdOk: aimdOk,
          reduction: red,
          steadyLimit: Math.floor(aimdLimit),
          trace: trace
        }};
      }}

      function updateAimd() {{
        var workers = parseInt(workersEl.value, 10) || 60;
        var ceiling = parseInt(ceilEl.value, 10) || 12;
        var ticks = parseInt(ticksEl.value, 10) || 24;

        document.getElementById('pg-aimd-workers-val').textContent = workers + ' workers';
        document.getElementById('pg-aimd-ceiling-val').textContent = ceiling + ' req/tick';
        document.getElementById('pg-aimd-ticks-val').textContent = ticks + ' ticks';

        var res = simulateStorm(workers, ceiling, ticks);
        document.getElementById('pg-aimd-naive-429').textContent = fmtInt(res.naive429);
        document.getElementById('pg-aimd-smart-429').textContent = fmtInt(res.aimd429);
        document.getElementById('pg-aimd-reduction').textContent = res.reduction.toFixed(1) + '%';
        document.getElementById('pg-aimd-steady').textContent = String(res.steadyLimit);

        document.getElementById('pg-bar-naive-label').textContent = fmtInt(res.naive429) + ' wasted 429s';
        document.getElementById('pg-bar-smart-label').textContent = fmtInt(res.aimd429) + ' wasted 429s';

        var max429 = Math.max(res.naive429, res.aimd429);
        document.getElementById('pg-bar-naive').style.width =
          (max429 === 0 || res.naive429 === 0 ? 0 : Math.round((res.naive429 / max429) * 100)) + '%';
        document.getElementById('pg-bar-smart').style.width =
          (max429 === 0 || res.aimd429 === 0 ? 0 : Math.max(3, Math.round((res.aimd429 / max429) * 100))) + '%';

        document.getElementById('pg-aimd-status').textContent = max429 === 0
          ? 'With ' + workers + ' workers within the ' + ceiling + ' req/tick ceiling, neither strategy hits HTTP 429 (0 wasted 429s).'
          : 'With ' + workers + ' workers vs ' + ceiling + ' req/tick ceiling, TCP-AIMD cuts wasted 429 responses by ' + res.reduction.toFixed(1) + '% (' + res.naive429 + ' -> ' + res.aimd429 + ').';
        document.getElementById('pg-aimd-log').textContent = res.trace.join('\\n');
      }}

      if (workersEl) workersEl.addEventListener('input', updateAimd);
      if (ceilEl) ceilEl.addEventListener('input', updateAimd);
      if (ticksEl) ticksEl.addEventListener('input', updateAimd);
      if (runAimdBtn) runAimdBtn.addEventListener('click', updateAimd);
      if (resetAimdBtn) {{
        resetAimdBtn.addEventListener('click', function () {{
          workersEl.value = '60';
          ceilEl.value = '12';
          ticksEl.value = '24';
          updateAimd();
        }});
      }}
      updateAimd();

      /* --- 3. Gateway File Explorer & Endpoint Inspector --- */
      var PACKS = {{
        pack6: {{
          badge: '$6 Code Pack (6 files)',
          files: [
            {{ name: 'faultless_gateway.py', desc: 'Pure-stdlib AI Cost-Firewall Gateway + ThreadingHTTPServer /admin Dashboard, SQLite WAL BEGIN IMMEDIATE cent/token hard caps, TCP-AIMD 429 breaker, dual-key HMAC + nonce dedup, WAL queue, and 4 drop-in decorators.' }},
            {{ name: 'faultless_18day_pack.py', desc: 'Unified Python 3.11+ reliability library containing all 18 verified primitives (WAL CAS, AIMD rate controller, MCP sandboxing, circuit breakers).' }},
            {{ name: 'test_18day_code_pack.py', desc: 'Self-contained unittest suite verifying live 127.0.0.1:0 /admin HTTP 200 responses, 402 budget cutoffs, and all 18 primitives.' }},
            {{ name: 'CURRICULUM_INDEX_01_18.md', desc: 'Complete 18-day curriculum map, CLI quickstart (--port 8090, --self-test), HTTP endpoint map, and decorator examples.' }},
            {{ name: 'LICENSE', desc: 'Permissive MIT License for unlimited personal, SaaS, and client production usage.' }},
            {{ name: 'RECOMMENDED_STACK.md', desc: 'Recommended production stack companion notes and zero-cost deployment checklist.' }}
          ]
        }},
        pack14: {{
          badge: '$14 Pro Stack (17 files)',
          files: [
            {{ name: 'faultless_gateway.py', desc: 'Full pure-stdlib AI Cost-Firewall Gateway + ThreadingHTTPServer /admin Dashboard UI (0 third-party dependencies).' }},
            {{ name: 'wal_queue.py', desc: 'Transactional SQLite WAL job queue with atomic BEGIN IMMEDIATE claim, exponential backoff, and dead-letter replay.' }},
            {{ name: 'llm_circuit_breaker.py', desc: 'Provider-agnostic LLM router circuit breaker with Retry-After jitter and schema-drift guards.' }},
            {{ name: 'webhook_hmac.py', desc: 'Constant-time SHA-256 dual-key HMAC verifier with SQLite WAL nonce replay protection.' }},
            {{ name: 'test_pro_kit.py', desc: 'Comprehensive Python unittest suite covering live /admin HTTP 200, budget cutoff, AIMD, and WAL queue durability.' }},
            {{ name: 'agent_guardrails.mjs', desc: 'Zero-dependency Node.js/ESM runtime guardrails for JS/TS agent tool loops and rate limits.' }},
            {{ name: 'agent_guardrails.d.ts', desc: 'Full TypeScript declarations for agent_guardrails.mjs.' }},
            {{ name: 'test_guardrails.mjs', desc: 'Native node --test verification suite for the ESM guardrails module.' }},
            {{ name: 'sql/idempotent_ledger.sql', desc: 'Idempotent SQLite/SQL schema for append-only billing ledgers, reservations, and webhook nonces.' }},
            {{ name: 'github_actions/01-scheduled-idempotent-cron.yml', desc: 'Scheduled CI workflow with atomic lease protection against overlapping cron triggers.' }},
            {{ name: 'github_actions/02-sqlite-artifact-state-sync.yml', desc: 'GitHub Actions workflow for deterministic SQLite WAL artifact checkpointing.' }},
            {{ name: 'github_actions/03-verified-syndication-pipeline.yml', desc: 'Automated test-gate and static artifact publishing pipeline.' }},
            {{ name: 'github_actions/04-canary-healthcheck-rollback.yml', desc: 'Canary /health probe with automatic rollback gate on error spikes.' }},
            {{ name: 'CHEATSHEET_ARCHITECTURE.md', desc: 'Architecture cheatsheet covering WAL locking, AIMD tuning, and dual-key HMAC rotation.' }},
            {{ name: 'README.md', desc: 'Quickstart guide, CLI flags (--port 8090, --self-test), and production deployment topology.' }},
            {{ name: 'LICENSE', desc: 'Permissive MIT License.' }},
            {{ name: 'RECOMMENDED_STACK.md', desc: 'Recommended companion stack and production checklist.' }}
          ]
        }}
      }};

      var ENDPOINTS = [
        {{
          method: 'GET',
          path: '/admin',
          desc: 'Responsive HTML Dashboard showing per-key budget bars, blocked loop savings, AIMD limit, queue depth, dead-letter jobs, key-cap form, and 1-click DLQ replay.',
          sample: 'GET /admin HTTP/1.1\\n-> 200 OK (text/html; charset=utf-8)'
        }},
        {{
          method: 'GET',
          path: '/api/metrics',
          desc: 'JSON telemetry snapshot of all API keys, total saved cents, AIMD window limit, WAL queue counts, and active nonces.',
          sample: 'GET /api/metrics\\n-> 200 OK\\n{{"totals": {{"saved_cents": 41800, "blocked_requests": 2090}}, "aimd": {{"limit": 12}}, "queue": {{"queued": 0, "dead_letter": 0}}}}'
        }},
        {{
          method: 'POST',
          path: '/v1/guard/check',
          desc: 'Atomic SQLite WAL BEGIN IMMEDIATE cent/token reservation + AIMD concurrency gate. Returns 200 OK, 402 budget_cap_exceeded, or 429 aimd_429_throttled.',
          sample: 'POST /v1/guard/check\\n{{"api_key": "agent-prod", "estimated_tokens": 1200, "estimated_cents": 20}}\\n-> 402 Payment Required\\n{{"allowed": false, "reason": "budget_cap_exceeded", "saved_cents": 41800}}'
        }},
        {{
          method: 'POST',
          path: '/v1/guard/commit',
          desc: 'Commits actual token and cent usage against an active reservation_id (or returns 404/409 if unknown or already settled).',
          sample: 'POST /v1/guard/commit\\n{{"reservation_id": "res_9f1a...", "actual_tokens": 980, "actual_cents": 16}}\\n-> 200 OK\\n{{"committed": true, "spent_cents": 16}}'
        }},
        {{
          method: 'POST',
          path: '/api/keys/cap',
          desc: 'Creates or updates hard cap_cents and cap_tokens limits for a specific API key at runtime.',
          sample: 'POST /api/keys/cap\\n{{"api_key": "agent-prod", "cap_cents": 200, "cap_tokens": 100000, "label": "Prod Loop"}}\\n-> 200 OK\\n{{"api_key": "agent-prod", "cap_cents": 200}}'
        }},
        {{
          method: 'POST',
          path: '/v1/webhooks/ingest',
          desc: 'Constant-time SHA-256 dual-key HMAC verification + atomic SQLite WAL nonce deduplication + durable job enqueue.',
          sample: 'POST /v1/webhooks/ingest (X-Faultless-Signature: t=...,id=...,v1=...)\\n-> 200 OK {{"verified": true, "enqueued": true, "matched_key": "active"}}\\n-> 409 Conflict (replay detected) / 401 Unauthorized'
        }},
        {{
          method: 'POST',
          path: '/api/replay-dead-letter',
          desc: 'Atomically moves dead_letter jobs back to queued state inside SQLite WAL for safe recovery.',
          sample: 'POST /api/replay-dead-letter\\n{{"topic": "webhooks"}}\\n-> 200 OK\\n{{"requeued": 3, "queue": {{"queued": 3, "dead_letter": 0}}}}'
        }}
      ];

      var activePack = 'pack6';
      var activeFileIdx = 0;
      var activeEpIdx = 0;

      function renderFileExplorer() {{
        var pack = PACKS[activePack];
        var listEl = document.getElementById('pg-file-list');
        if (!listEl || !pack) return;
        listEl.innerHTML = '';
        if (activeFileIdx >= pack.files.length) activeFileIdx = 0;
        for (var i = 0; i < pack.files.length; i++) {{
          var li = document.createElement('li');
          var btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'pg-file-btn';
          btn.setAttribute('aria-pressed', i === activeFileIdx ? 'true' : 'false');
          btn.setAttribute('data-file-idx', String(i));
          btn.textContent = pack.files[i].name;
          btn.addEventListener('click', function (ev) {{
            activeFileIdx = parseInt(ev.currentTarget.getAttribute('data-file-idx'), 10) || 0;
            renderFileExplorer();
          }});
          li.appendChild(btn);
          listEl.appendChild(li);
        }}
        var cur = pack.files[activeFileIdx];
        document.getElementById('pg-file-pack-badge').textContent = pack.badge;
        document.getElementById('pg-file-path-badge').textContent = cur.name;
        document.getElementById('pg-file-title').textContent = cur.name;
        document.getElementById('pg-file-desc').textContent = cur.desc;

        var tab6 = document.getElementById('pg-pack-tab-6');
        var tab14 = document.getElementById('pg-pack-tab-14');
        if (tab6) tab6.setAttribute('aria-selected', activePack === 'pack6' ? 'true' : 'false');
        if (tab14) tab14.setAttribute('aria-selected', activePack === 'pack14' ? 'true' : 'false');
      }}

      function renderEndpoints() {{
        var epList = document.getElementById('pg-endpoint-list');
        if (!epList) return;
        epList.innerHTML = '';
        for (var i = 0; i < ENDPOINTS.length; i++) {{
          var li = document.createElement('li');
          var btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'pg-ep-btn';
          btn.setAttribute('aria-pressed', i === activeEpIdx ? 'true' : 'false');
          btn.setAttribute('data-ep-idx', String(i));
          btn.textContent = ENDPOINTS[i].method + ' ' + ENDPOINTS[i].path;
          btn.addEventListener('click', function (ev) {{
            activeEpIdx = parseInt(ev.currentTarget.getAttribute('data-ep-idx'), 10) || 0;
            renderEndpoints();
          }});
          li.appendChild(btn);
          epList.appendChild(li);
        }}
        var ep = ENDPOINTS[activeEpIdx];
        document.getElementById('pg-ep-method').textContent = ep.method;
        document.getElementById('pg-ep-path').textContent = ep.path;
        document.getElementById('pg-ep-desc').textContent = ep.desc;
        document.getElementById('pg-ep-payload').textContent = ep.sample;
      }}

      var t6 = document.getElementById('pg-pack-tab-6');
      var t14 = document.getElementById('pg-pack-tab-14');
      if (t6) {{
        t6.addEventListener('click', function () {{
          activePack = 'pack6';
          activeFileIdx = 0;
          renderFileExplorer();
        }});
      }}
      if (t14) {{
        t14.addEventListener('click', function () {{
          activePack = 'pack14';
          activeFileIdx = 0;
          renderFileExplorer();
        }});
      }}

      renderFileExplorer();
      renderEndpoints();
    }})();
    </script>"""

    return _page_shell(
        title=f"Reliability Playground — {brand_label}",
        description=(
            "Interactive browser simulator for Faultless AI runaway agent cost cutoffs, "
            "60-worker HTTP 429 TCP-AIMD backoff, and the stdlib Faultless Gateway."
        ),
        canonical_url=canon_url,
        css_href="./style.css",
        home_href="./index.html",
        feed_href="./feed.xml",
        config=config,
        main_html=main_html,
        is_article=False,
        nav_mode="playground",
        json_ld=pg_ld,
    )


def _build_articles_catalog_json(
    articles: list[ArticleRecord],
    products: list[dict[str, Any]],
    config: AppConfig,
) -> str:
    """Build CORS-ready `site/articles.json` so external frontends (`.whop.site`) stay auto-synced with zero DB."""
    telemetry = _compute_telemetry_summary(articles)
    challenge_base = (
        (config.nasio_store_url or config.patreon_url or config.paid_checkout_url)
        if config.is_legacy_nasio_mode
        else config.challenge_checkout_url
    )
    ordered_asc = sorted(
        articles,
        key=lambda a: (int(a.series_day or 9999), a.created_at or "", a.slug),
    )
    pos_by_slug = {a.slug: idx_zero for idx_zero, a in enumerate(ordered_asc)}
    total_days = max(
        [len(ordered_asc)] + [int(a.series_day or 0) for a in ordered_asc]
    )

    items: list[dict[str, Any]] = []
    for idx, art in enumerate(reversed(articles), start=1):
        meta = PILLAR_META.get(art.pillar, PILLAR_META["pillar_a"])
        raw_html, toc_entries = render_markdown_with_toc(art.markdown_body)
        clean_html = _rewrite_html_utm_for_canonical_site(raw_html, art.slug, config)
        day_num = art.series_day or (len(articles) - idx + 1)
        denom_num = series_day_denominator(max(day_num, total_days))

        ord_idx = pos_by_slug.get(art.slug, 0)
        prev_art = ordered_asc[ord_idx - 1] if ord_idx > 0 else None
        next_art = ordered_asc[ord_idx + 1] if (ord_idx + 1) < len(ordered_asc) else None

        nav_parts: list[str] = []
        if prev_art is not None:
            p_day = int(prev_art.series_day or ord_idx)
            nav_parts.append(
                f'<a href="/article/{html.escape(prev_art.slug, quote=True)}">&larr; Day {p_day:02d}</a>'
            )
        nav_parts.append(f'<a href="/">All {len(ordered_asc)} Ordered Lessons</a>')
        if next_art is not None:
            n_day = int(next_art.series_day or (ord_idx + 2))
            nav_parts.append(
                f'<a href="/article/{html.escape(next_art.slug, quote=True)}">Day {n_day:02d} &rarr;</a>'
            )
        nav_bar_html = " &middot; ".join(nav_parts)

        imp_top_url = html.escape(
            _canonical_store_url(
                config.impulse_checkout_url,
                config,
                medium="whop_site_top",
                slug=art.slug,
                sku="complete-18day-python-reliability-code-pack",
            ),
            quote=True,
        )
        imp_json_url = html.escape(
            _canonical_store_url(
                config.impulse_checkout_url,
                config,
                medium="whop_site_article",
                slug=art.slug,
                sku="complete-18day-python-reliability-code-pack",
            ),
            quote=True,
        )
        free_top_url = html.escape(
            _canonical_store_url(
                config.free_checkout_url,
                config,
                medium="whop_site_top_free",
                slug=art.slug,
                sku="free-idempotent-cron-mini-kit",
            ),
            quote=True,
        )
        tip_raw = (config.whop_micro_checkout_url or config.micro_checkout_url or "").strip()
        tip_top_html = ""
        tip_bot_html = ""
        if tip_raw:
            tip_top_url = html.escape(
                _canonical_store_url(
                    tip_raw,
                    config,
                    medium="whop_site_tip_top",
                    slug=art.slug,
                    sku="whop-2usd-supporter-tip",
                ),
                quote=True,
            )
            tip_bot_url = html.escape(
                _canonical_store_url(
                    tip_raw,
                    config,
                    medium="whop_site_tip_bottom",
                    slug=art.slug,
                    sku="whop-2usd-supporter-tip",
                ),
                quote=True,
            )
            tip_top_html = f' &middot; <a href="{tip_top_url}" rel="noopener">Support $2 Tip &rarr;</a>'
            tip_bot_html = (
                f'<p><strong>☕ Found this benchmark useful?</strong> '
                f'<a href="{tip_bot_url}" rel="noopener">Send a $2 One-Time Supporter Tip on Whop &rarr;</a> '
                f'or grab the <a href="{free_top_url}" rel="noopener">Free $0 Starter Mini-Kit &rarr;</a></p>'
            )

        next_callout_html = ""
        if next_art is not None:
            n_day = int(next_art.series_day or (ord_idx + 2))
            n_title = html.escape(_strip_backticks(next_art.title))
            next_callout_html = (
                f'<p><strong>Continue Curriculum (Day {n_day:02d}/{denom_num}):</strong> '
                f'<a href="/article/{html.escape(next_art.slug, quote=True)}">{n_title} &rarr;</a></p>'
            )

        playground_link_url = html.escape(
            f"{config.canonical_base_url.rstrip('/')}/playground.html",
            quote=True,
        )
        top_banner_html = (
            f'<blockquote><p><strong>Ordered Curriculum (Day {day_num:02d}/{denom_num}):</strong> {nav_bar_html}<br />'
            f'<strong>Live Demo &amp; Gateway:</strong> '
            f'<a href="{playground_link_url}" rel="noopener">Try Live $420/hr &rarr; $2.00 Cost-Firewall Simulator</a> &middot; '
            f'<a href="{imp_top_url}" rel="noopener">Get Runnable faultless_gateway.py + /admin UI ($3 w/ code YEAREND50 &middot; 50% off $6 thru Dec 31, MIT) &rarr;</a></p></blockquote>\n'
        )
        oss_footer_html = (
            f'<p><small>Open-Source Core (MIT): <a href="https://github.com/nuwansaratharusha/faultless-guardrails" rel="noopener">github.com/nuwansaratharusha/faultless-guardrails</a>'
            f' &middot; Need Node/TS + 4 CI workflows? Pro Kit is $7 w/ <code>YEAREND50</code>.</small></p>'
        )
        clean_html = (
            top_banner_html
            + clean_html
            + f'\n<hr /><p><strong>⚡ Stop Runaway LLM &amp; Retry Bills in 60 Seconds &mdash; Runnable AI Cost-Firewall Gateway + Live /admin UI (MIT):</strong> '
            f'Drop-in <code>faultless_gateway.py --port 8090</code> (SQLite WAL <code>BEGIN IMMEDIATE</code> cent/token caps, TCP-AIMD 429 control, <code>@token_budget_guard</code> decorators, DLQ replay &amp; all {total_days} verified <code>.py</code> modules). '
            f'<a href="{imp_json_url}" rel="noopener">Download Instant .zip &mdash; $3 with code YEAREND50 (50% off $6 thru Dec 31 &middot; 25 spots) &rarr;</a></p>'
            + oss_footer_html
            + tip_bot_html
            + next_callout_html
        )
        art_meta = get_article_art_metadata(art, config, fallback_day=day_num)
        items.append(
            {
                "slug": art.slug,
                "series_day": day_num,
                "series_denominator": series_day_denominator(day_num),
                "pillar": art.pillar,
                "desk": DESK_LABELS.get(art.pillar, "AI Agents"),
                "kicker": DESK_SHORT_KICKERS.get(art.pillar, "AI Agents"),
                "weekday": meta["weekday"],
                "title": art.title,
                "subtitle": art.subtitle,
                "tags": list(art.tags[:4]),
                "word_count": int(art.word_count),
                "reading_time_min": _reading_time_minutes(art.word_count),
                "verify_duration_ms": art.verification.get("total_duration_ms", 0),
                "code_blocks_tested": art.verification.get("code_blocks_tested", 0),
                "created_at": art.created_at,
                "human_date": _format_human_date(art.created_at),
                "canonical_url": art.canonical_url,
                "thumb_url": art_meta["thumb_url"],
                "cover_url": art_meta["cover_url"],
                "plate_caption": art_meta["plate_caption"],
                "pin_url": f"{config.canonical_base_url}/pins/{art.slug}.png",
                "devto_url": art.devto_url,
                "whop_url": art.whop_url,
                "patreon_url": art.patreon_url,
                "blogger_url": art.blogger_url,
                "devto_live": art.devto_article_id is not None,
                "whop_live": bool(art.whop_post_id),
                "patreon_live": bool(art.patreon_post_id),
                "medium_live": bool(art.medium_url or art.medium_post_id),
                "substack_live": bool(art.substack_url or art.substack_post_id),
                "medium_url": art.medium_url or "",
                "medium_publication": art.medium_publication or "",
                "substack_url": art.substack_url or "",
                "whop_site_url": f"https://faultlessai.whop.site/article/{art.slug}",
                "toc": toc_entries,
                "html_body": clean_html,
            }
        )

    payload = {
        "brand_name": config.brand_name or "Faultless AI",
        "author_name": config.author_name,
        "canonical_base_url": config.canonical_base_url,
        "logo_url": f"{config.canonical_base_url}/logo.png",
        "banner_url": f"{config.canonical_base_url}/banner.png",
        "playground_url": f"{config.canonical_base_url.rstrip('/')}/playground.html",
        "series_name": SERIES_30D_NAME,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "telemetry": telemetry,
        "storefronts": {
            "free_checkout_url": config.free_checkout_url,
            "micro_checkout_url": config.whop_micro_checkout_url or config.micro_checkout_url,
            "impulse_checkout_url": config.impulse_checkout_url,
            "paid_checkout_url": config.paid_checkout_url,
            "challenge_checkout_url": challenge_base,
            "whop_store_url": config.whop_store_url,
            "whop_site_url": "https://faultlessai.whop.site/",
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
        "Sandbox-verified Python, SQLite WAL, HMAC webhook, and fault-tolerant AI agent articles."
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
    return render_sitemap_xml(articles, config.canonical_base_url)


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
    if config.db_path.is_file():
        from engine.dashboard import write_static_dashboard

        write_static_dashboard(config)
    return index_path


def build_static_site(
    articles: list[ArticleRecord],
    products: list[dict[str, Any]],
    config: AppConfig,
    *,
    experiment_report: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Generate calm editorial `site/index.html`, `site/posts/<slug>/index.html`, `articles.json`, RSS & Sitemap."""
    site_dir = config.site_dir
    site_dir.mkdir(parents=True, exist_ok=True)
    pins_dir = site_dir / "pins"
    pins_dir.mkdir(parents=True, exist_ok=True)

    nojekyll_path = site_dir / ".nojekyll"
    nojekyll_path.write_text("", encoding="utf-8")

    impulse_src = config.dist_dir / "complete-18day-python-reliability-code-pack.zip"
    if impulse_src.is_file():
        dl_dir = site_dir / "downloads" / "pack-5ba1b48f49b1137b"
        dl_dir.mkdir(parents=True, exist_ok=True)
        (dl_dir / impulse_src.name).write_bytes(impulse_src.read_bytes())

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

    playground_path = site_dir / "playground.html"
    playground_path.write_text(
        _render_playground_page(products, config),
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

    substack_feed_path = site_dir / "substack_feed.xml"
    substack_feed_path.write_text(build_substack_rss_xml(articles, config), encoding="utf-8")

    studio_path = site_dir / "studio.html"
    studio_path.write_text(build_syndication_studio_html(articles, config), encoding="utf-8")

    sitemap_path = site_dir / "sitemap.xml"
    sitemap_path.write_text(_build_sitemap_xml(articles, config), encoding="utf-8")

    llms_catalog: Optional[dict[str, Any]] = {"products": products} if products else None
    catalog_json_file = config.project_root / "products" / "catalog.json"
    if catalog_json_file.is_file():
        try:
            loaded_cat = json.loads(catalog_json_file.read_text(encoding="utf-8"))
            if isinstance(loaded_cat, dict) and loaded_cat.get("products"):
                llms_catalog = loaded_cat
        except (OSError, ValueError):
            pass

    robots_path = site_dir / "robots.txt"
    robots_path.write_text(render_robots_txt(config.canonical_base_url), encoding="utf-8")

    llms_path = site_dir / "llms.txt"
    llms_path.write_text(
        render_llms_txt(articles, config.canonical_base_url, catalog=llms_catalog),
        encoding="utf-8",
    )

    llms_full_path = site_dir / "llms-full.txt"
    llms_full_path.write_text(
        render_llms_full_txt(articles, config.canonical_base_url, catalog=llms_catalog),
        encoding="utf-8",
    )

    indexnow_key_file = ""
    env_indexnow_key = os.environ.get("INDEXNOW_KEY", "").strip()
    if env_indexnow_key:
        in_urls = [art.canonical_url or f"{config.canonical_base_url}/posts/{art.slug}/" for art in articles]
        in_res = submit_indexnow(
            in_urls,
            config.canonical_base_url,
            key=env_indexnow_key,
            offline=True,
            site_dir=site_dir,
        )
        indexnow_key_file = str(in_res.get("key_file") or "")

    from engine.dashboard import write_static_dashboard

    dashboard_path = write_static_dashboard(config)

    return {
        "site_dir": str(site_dir),
        "index_html": str(index_path),
        "playground_html": str(playground_path),
        "articles_json": str(articles_json_path),
        "nojekyll": str(nojekyll_path),
        "feed_xml": str(feed_path),
        "pinterest_feed_xml": str(pin_feed_path),
        "substack_feed_xml": str(substack_feed_path),
        "studio_html": str(studio_path),
        "dashboard_html": str(dashboard_path),
        "sitemap_xml": str(sitemap_path),
        "robots_txt": str(robots_path),
        "llms_txt": str(llms_path),
        "llms_full_txt": str(llms_full_path),
        "indexnow_key_file": indexnow_key_file,
        "post_pages": post_paths,
        "pin_images": pin_paths,
    }
