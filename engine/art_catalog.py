"""Deterministic 1:1 pure-stdlib catalog mapping every Faultless AI article (Days 01-30 + Day 31+) to a unique cover."""

from __future__ import annotations

import hashlib
import html
from pathlib import Path
from typing import Any

from engine.config import AppConfig
from engine.models import ArticleRecord

DAY_CAPTIONS: dict[int, str] = {
    1: "Plate I — Coastal Signal Navigator · Plein-Air Oil · Faultless AI Collection",
    2: "Plate II — Parallel Canal Artisans · Colored Pencil & Gouache · Faultless AI Collection",
    3: "Plate III — Glass-Domed Loggia Balance · Oil & Gouache · Faultless AI Collection",
    4: "Plate IV — Alpine Mirror-Lake Scullers · Plein-Air Oil · Faultless AI Collection",
    5: "Plate V — Aqueduct Baton Relay · Colored Pencil on Cotton Rag · Faultless AI Collection",
    6: "Plate VI — Sunlit Botanical Conservatory · Gouache & Oil · Faultless AI Collection",
    7: "Plate VII — High-Pass Cartographers · Plein-Air Oil · Faultless AI Collection",
    8: "Plate VIII — Greenhouse Water Conduits · Colored Pencil & Gouache · Faultless AI Collection",
    9: "Plate IX — Mediterranean Quay Tallies · Plein-Air Oil · Faultless AI Collection",
    10: "Plate X — Lantern Gallery Watch · Impasto Oil · Faultless AI Collection",
    11: "Plate XI — Terraced Water-Clock Courtyard · Colored Pencil · Faultless AI Collection",
    12: "Plate XII — Hilltop Rotunda Duet · Oil & Gouache · Faultless AI Collection",
    13: "Plate XIII — Silk Kites in Cumulus Wind · Impasto Oil · Faultless AI Collection",
    14: "Plate XIV — Parisian Skylight Printmakers · Colored Pencil · Faultless AI Collection",
    15: "Plate XV — Monarch & Crystal Equilibrium · Chiaroscuro Oil · Faultless AI Collection",
    16: "Plate XVI — Glass Pavilion Architects · Colored Pencil & Gouache · Faultless AI Collection",
    17: "Plate XVII — Marble Aqueduct Guardians · Plein-Air Oil · Faultless AI Collection",
    18: "Plate XVIII — Tuscan Loggia Luthiers · Impasto Oil · Faultless AI Collection",
    19: "Plate XIX — Cerulean Bay Sailors · Plein-Air Oil · Faultless AI Collection",
    20: "Plate XX — Oculus Rotunda Scholars · Oil & Gouache · Faultless AI Collection",
    21: "Plate XXI — Hillside Veranda Silk Weavers · Colored Pencil · Faultless AI Collection",
    22: "Plate XXII — Sandstone Plateau Balloonists · Plein-Air Oil · Faultless AI Collection",
    23: "Plate XXIII — Lakeside Pavilion Painter · Impasto Oil · Faultless AI Collection",
    24: "Plate XXIV — Mountain Dome Astronomers · Oil & Gouache · Faultless AI Collection",
    25: "Plate XXV — Colonnade Sea Cartographers · Colored Pencil · Faultless AI Collection",
    26: "Plate XXVI — Botanical Pavilion Chess · Colored Pencil & Pastel · Faultless AI Collection",
    27: "Plate XXVII — Stepped Limestone Fountains · Colored Pencil · Faultless AI Collection",
    28: "Plate XXVIII — Skylit Prism Atelier · Oil & Gouache · Faultless AI Collection",
    29: "Plate XXIX — Travertine Keystone Masons · Plein-Air Oil · Faultless AI Collection",
    30: "Plate XXX — Hilltop Glass Pavilion Ensemble · Plein-Air Oil · Faultless AI Collection",
}

_ARCHIVAL_PALETTES: tuple[tuple[str, str, str, str, str], ...] = (
    ("#0f172a", "#1e293b", "#0f766e", "#2dd4bf", "#f8fafc"),
    ("#1c1917", "#292524", "#b45309", "#f59e0b", "#fafaf9"),
    ("#0c1a2b", "#16304d", "#1d4ed8", "#60a5fa", "#f8fafc"),
    ("#14261c", "#1f3a2c", "#15803d", "#4ade80", "#f8fafc"),
    ("#22182b", "#352445", "#7e22ce", "#c084fc", "#faf5ff"),
    ("#2b1518", "#442228", "#be123c", "#fb7185", "#fff1f2"),
    ("#18222d", "#243546", "#0369a1", "#38bdf8", "#f0f9ff"),
    ("#232016", "#383222", "#a16207", "#eab308", "#fefce8"),
)

_STYLE_TITLES: tuple[str, ...] = (
    "Meridian Rotunda Geometry",
    "Archival Astrolabe Grid",
    "Tessellated Loggia Study",
    "Cobalt Horizon Cadence",
    "Monolith Equilibrium Plate",
    "Verdigris Aqueduct Arc",
    "Saffron Cantilever Lattice",
    "Ochre Skylight Quadrant",
)


def _to_roman(num: int) -> str:
    n = max(1, int(num))
    table = (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    )
    parts: list[str] = []
    for val, sym in table:
        while n >= val:
            parts.append(sym)
            n -= val
    return "".join(parts)


def _render_archival_svg_plate(day_num: int, roman_label: str, style_title: str) -> str:
    digest = hashlib.sha256(f"faultless-plate-{day_num}".encode("utf-8")).digest()
    bg_dark, bg_mid, accent_deep, accent_bright, ink_light = _ARCHIVAL_PALETTES[
        digest[0] % len(_ARCHIVAL_PALETTES)
    ]

    cx = 420 + (digest[1] % 360)
    cy = 240 + (digest[2] % 195)
    r_main = 150 + (digest[3] % 95)
    r_inner = max(56, r_main // 2 + (digest[4] % 28))
    angle = (digest[5] % 180)
    bar_offset = 140 + (digest[6] % 220)
    grid_step = 48 + (digest[7] % 24)

    grid_lines: list[str] = []
    for x in range(120, 1100, grid_step):
        grid_lines.append(
            f'<line x1="{x}" y1="48" x2="{x}" y2="627" stroke="{ink_light}" stroke-opacity="0.06" stroke-width="1" />'
        )
    for y in range(72, 610, grid_step):
        grid_lines.append(
            f'<line x1="60" y1="{y}" x2="1140" y2="{y}" stroke="{ink_light}" stroke-opacity="0.06" stroke-width="1" />'
        )

    orbit_nodes: list[str] = []
    for idx in range(5):
        nx = 180 + ((digest[(8 + idx) % len(digest)] * 4 + idx * 170) % 840)
        ny = 120 + ((digest[(14 + idx) % len(digest)] * 3 + idx * 95) % 430)
        nr = 10 + (digest[(20 + idx) % len(digest)] % 18)
        fill = accent_bright if idx % 2 == 0 else ink_light
        opacity = "0.85" if idx % 2 == 0 else "0.45"
        orbit_nodes.append(
            f'<circle cx="{nx}" cy="{ny}" r="{nr}" fill="{fill}" fill-opacity="{opacity}" />'
        )

    safe_label = html.escape(f"PLATE {roman_label} · DAY {day_num:02d}")
    safe_style = html.escape(style_title.upper())

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 675" width="1200" height="675" role="img" aria-label="{safe_label} — {safe_style}">
  <defs>
    <linearGradient id="bgGrad-{day_num}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{bg_dark}" />
      <stop offset="55%" stop-color="{bg_mid}" />
      <stop offset="100%" stop-color="{accent_deep}" />
    </linearGradient>
  </defs>
  <rect width="1200" height="675" fill="url(#bgGrad-{day_num})" />
  {''.join(grid_lines)}
  <rect x="40" y="40" width="1120" height="595" rx="14" fill="none" stroke="{accent_bright}" stroke-opacity="0.32" stroke-width="2" />
  <path d="M 80 {bar_offset + 180} Q {cx} {cy - r_main} 1120 {675 - bar_offset}" fill="none" stroke="{accent_bright}" stroke-opacity="0.45" stroke-width="3" />
  <g transform="rotate({angle} {cx} {cy})">
    <rect x="{cx - r_main}" y="{cy - r_main}" width="{r_main * 2}" height="{r_main * 2}" rx="18" fill="none" stroke="{ink_light}" stroke-opacity="0.22" stroke-width="2" />
    <polygon points="{cx},{cy - r_main} {cx + r_main},{cy} {cx},{cy + r_main} {cx - r_main},{cy}" fill="{accent_deep}" fill-opacity="0.24" stroke="{accent_bright}" stroke-opacity="0.55" stroke-width="2" />
  </g>
  <circle cx="{cx}" cy="{cy}" r="{r_main}" fill="none" stroke="{accent_bright}" stroke-width="3" stroke-opacity="0.72" />
  <circle cx="{cx}" cy="{cy}" r="{r_inner}" fill="{bg_dark}" fill-opacity="0.55" stroke="{ink_light}" stroke-width="2" stroke-opacity="0.48" />
  {''.join(orbit_nodes)}
  <rect x="76" y="544" width="420" height="56" rx="8" fill="{bg_dark}" fill-opacity="0.78" stroke="{accent_bright}" stroke-opacity="0.45" stroke-width="1.5" />
  <text x="98" y="579" fill="{ink_light}" font-family="Georgia, serif" font-size="22" letter-spacing="2">{safe_label}</text>
  <text x="1120" y="582" text-anchor="end" fill="{accent_bright}" font-family="sans-serif" font-size="16" font-weight="700" letter-spacing="2">{safe_style}</text>
</svg>
"""


def resolve_cover_plate(
    series_day: int,
    site_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Resolve deterministic 1:1 cover plate for Days 1..30 (JPG) and Day 31+ (unique SVG, no % 30 collision)."""
    day_num = max(1, int(series_day))
    plate_key = f"day{day_num:02d}"
    if day_num <= 30:
        rel_file = f"art_plates/{plate_key}.jpg"
        caption = DAY_CAPTIONS[day_num]
        return {
            "day": day_num,
            "plate_id": plate_key,
            "plate_caption": caption,
            "rel_file": rel_file,
            "is_svg": False,
        }

    digest = hashlib.sha256(f"faultless-plate-{day_num}".encode("utf-8")).digest()
    roman_label = _to_roman(day_num)
    style_title = _STYLE_TITLES[digest[1] % len(_STYLE_TITLES)]
    caption = (
        f"Plate {roman_label} — {style_title} · Geometric Archival Plate · Faultless AI Collection"
    )
    rel_file = f"art_plates/{plate_key}.svg"

    if site_dir is not None:
        out_path = Path(site_dir) / rel_file
        out_path.parent.mkdir(parents=True, exist_ok=True)
        svg_text = _render_archival_svg_plate(day_num, roman_label, style_title)
        if not out_path.is_file() or out_path.read_text(encoding="utf-8") != svg_text:
            out_path.write_text(svg_text, encoding="utf-8")

    return {
        "day": day_num,
        "plate_id": plate_key,
        "plate_caption": caption,
        "rel_file": rel_file,
        "is_svg": True,
    }


def get_article_art_metadata(
    article: ArticleRecord,
    config: AppConfig,
    *,
    fallback_day: int | None = None,
) -> dict[str, Any]:
    """Return a 1:1 unique cover & thumbnail URL for every article (Days 01-30 JPG, Day 31+ SVG)."""
    if article.series_day and int(article.series_day) > 0:
        raw_day = int(article.series_day)
    elif fallback_day is not None and int(fallback_day) > 0:
        raw_day = int(fallback_day)
    else:
        digest = hashlib.sha256(article.slug.encode("utf-8")).digest()
        raw_day = (int.from_bytes(digest[:2], "big") % 30) + 1

    plate = resolve_cover_plate(raw_day, site_dir=config.site_dir)
    base = config.canonical_base_url.rstrip("/")
    rel_file = str(plate["rel_file"])
    return {
        "plate_id": str(plate["plate_id"]),
        "plate_caption": str(plate["plate_caption"]),
        "thumb_rel_root": f"./{rel_file}",
        "thumb_rel_post": f"../../{rel_file}",
        "cover_rel_root": f"./{rel_file}",
        "thumb_url": f"{base}/{rel_file}",
        "cover_url": f"{base}/{rel_file}",
    }
