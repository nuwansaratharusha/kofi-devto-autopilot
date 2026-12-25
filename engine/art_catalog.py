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
    31: "Plate XXXI — Sunlit Fjord Glasshouse Barge · Plein-Air Oil · Faultless AI Collection",
    32: "Plate XXXII — Golden-Hour Windmill Sails · Impasto Oil · Faultless AI Collection",
    33: "Plate XXXIII — Sunbeam Lagoon Glassblowers · Oil & Gouache · Faultless AI Collection",
    34: "Plate XXXIV — Sunlit Canopy Skybridge · Colored Pencil & Gouache · Faultless AI Collection",
    35: "Plate XXXV — Sun-Drenched Salt-Flat Sails · Plein-Air Oil · Faultless AI Collection",
    36: "Plate XXXVI — Cliffside Fresnel Sunburst · Impasto Oil · Faultless AI Collection",
    37: "Plate XXXVII — Sunrise Alpine Funicular · Plein-Air Oil · Faultless AI Collection",
    38: "Plate XXXVIII — Sunbeam Oculus Map Rotunda · Gouache & Oil · Faultless AI Collection",
    39: "Plate XXXIX — Golden-Hour Water Terraces · Colored Pencil & Oil · Faultless AI Collection",
    40: "Plate XL — Sunlit Pier Bronze Chimes · Plein-Air Oil · Faultless AI Collection",
    41: "Plate XLI — Sunbeam Equatorial Sundial · Impasto Oil · Faultless AI Collection",
    42: "Plate XLII — Golden Sunrise River Regatta · Plein-Air Oil · Faultless AI Collection",
    43: "Plate XLIII — Sunlit Pergola Sighting Terrace · Plein-Air Oil · Faultless AI Collection",
    44: "Plate XLIV — Golden-Hour Tidal Sluice Gates · Impasto Oil · Faultless AI Collection",
    45: "Plate XLV — Sunbeam Atrium Bell-Jar Study · Oil & Gouache · Faultless AI Collection",
    46: "Plate XLVI — Sunrise Highland Signal Ridge · Plein-Air Oil · Faultless AI Collection",
    47: "Plate XLVII — Sun-Drenched Courtyard Astrolabe · Colored Pencil & Oil · Faultless AI Collection",
    48: "Plate XLVIII — Morning Canal Lock Equilibrium · Impasto Oil · Faultless AI Collection",
    49: "Plate XLIX — Sunbeam Canyon Bridge Riggers · Plein-Air Oil · Faultless AI Collection",
    50: "Plate L — Sunlit Travertine Acoustic Study · Gouache & Oil · Faultless AI Collection",
    51: "Plate LI — Cliffside Heliograph Sunburst · Plein-Air Oil · Faultless AI Collection",
    52: "Plate LII — Sunlit Orangery Glass Hydrometer · Colored Pencil & Gouache · Faultless AI Collection",
    53: "Plate LIII — Sunrise Tidal Arch Causeway · Impasto Oil · Faultless AI Collection",
    54: "Plate LIV — Alpine Sunrise Observatory Dome · Plein-Air Oil · Faultless AI Collection",
}

_ARCHIVAL_PALETTES: tuple[tuple[str, str, str, str, str], ...] = (
    ("#1d4e89", "#3874b5", "#d97706", "#fde68a", "#ffffff"),  # Sunlit Cerulean & Golden Hour
    ("#1e5b70", "#2f859e", "#ea580c", "#fed7aa", "#fffbeb"),  # Turquoise Fjord & Morning Sunbeam
    ("#25577a", "#4a89b0", "#ca8a04", "#fef08a", "#f8fafc"),  # Alpine Sky & Sunburst Gold
    ("#1f513f", "#34785c", "#d97706", "#fde047", "#fefce8"),  # Canopy Sunshaft Emerald & Amber
    ("#2c4a7c", "#5279b5", "#e11d48", "#fecdd3", "#fff1f2"),  # Sunrise Horizon & Cumulus Glow
    ("#335c67", "#5c8d9c", "#b45309", "#fcd34d", "#fffbeb"),  # Lagoon Daylight & Warm Limestone
)

_STYLE_TITLES: tuple[str, ...] = (
    "Horological Escapement Blueprint",
    "Chiaroscuro Hourglass Governor",
    "Specimen Bell-Jar Containment",
    "Optical Prism Card-Catalog",
    "Desynchronized Metronome Study",
    "Risograph Apothecary Matrix",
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
    archetype = (day_num + digest[0]) % 6
    bg_dark, bg_mid, accent_deep, accent_bright, ink_light = _ARCHIVAL_PALETTES[
        archetype % len(_ARCHIVAL_PALETTES)
    ]

    cx = 600 + (int(digest[1] % 56) - 28)
    cy = 337 + (int(digest[2] % 44) - 22)
    r_main = 148 + (digest[3] % 42)
    r_inner = max(54, r_main // 2 + (digest[4] % 22))
    angle = int(digest[5] % 180)
    grid_step = 56 + (digest[7] % 20)

    grid_lines: list[str] = []
    for x in range(300, 920, grid_step):
        grid_lines.append(
            f'<line x1="{x}" y1="72" x2="{x}" y2="603" stroke="{ink_light}" stroke-opacity="0.08" stroke-width="1" />'
        )
    for y in range(96, 590, grid_step):
        grid_lines.append(
            f'<line x1="270" y1="{y}" x2="930" y2="{y}" stroke="{ink_light}" stroke-opacity="0.08" stroke-width="1" />'
        )

    if archetype == 0:  # Horological Escapement Gears (center-framed 1:1)
        motif = (
            f'<circle cx="{cx}" cy="{cy}" r="{r_main}" fill="none" stroke="{accent_bright}" stroke-width="3" stroke-dasharray="10 6" />'
            f'<circle cx="{cx - 92}" cy="{cy + 68}" r="74" fill="none" stroke="{ink_light}" stroke-opacity="0.55" stroke-width="2.5" stroke-dasharray="8 5" />'
            f'<circle cx="{cx + 96}" cy="{cy + 62}" r="68" fill="none" stroke="{accent_bright}" stroke-opacity="0.7" stroke-width="2.5" stroke-dasharray="7 5" />'
            f'<circle cx="{cx}" cy="{cy}" r="{r_inner}" fill="{accent_deep}" fill-opacity="0.22" stroke="{ink_light}" stroke-width="2" />'
            f'<circle cx="{cx}" cy="{cy}" r="14" fill="{accent_bright}" />'
        )
    elif archetype == 1:  # Chiaroscuro Hourglass & Brass Governor Valve
        motif = (
            f'<polygon points="{cx - 98},{cy - 165} {cx + 98},{cy - 165} {cx + 16},{cy} {cx - 16},{cy}" fill="{accent_bright}" fill-opacity="0.18" stroke="{ink_light}" stroke-opacity="0.68" stroke-width="2.5" />'
            f'<polygon points="{cx - 16},{cy} {cx + 16},{cy} {cx + 104},{cy + 168} {cx - 104},{cy + 168}" fill="{accent_deep}" fill-opacity="0.26" stroke="{ink_light}" stroke-opacity="0.68" stroke-width="2.5" />'
            f'<rect x="{cx - 64}" y="{cy - 14}" width="128" height="28" rx="6" fill="{accent_bright}" stroke="{bg_dark}" stroke-width="2" />'
            f'<circle cx="{cx - 76}" cy="{cy}" r="14" fill="{accent_bright}" />'
            f'<circle cx="{cx + 76}" cy="{cy}" r="14" fill="{accent_bright}" />'
        )
    elif archetype == 2:  # Specimen Bell-Jar Containment Dome
        motif = (
            f'<path d="M {cx - 120} {cy + 130} L {cx - 120} {cy - 30} A 120 120 0 0 1 {cx + 120} {cy - 30} L {cx + 120} {cy + 130} Z" fill="{accent_bright}" fill-opacity="0.12" stroke="{ink_light}" stroke-opacity="0.75" stroke-width="3" />'
            f'<rect x="{cx - 148}" y="{cy + 130}" width="296" height="32" rx="8" fill="{accent_deep}" stroke="{accent_bright}" stroke-width="2" />'
            f'<polygon points="{cx},{cy - 92} {cx + 58},{cy + 14} {cx},{cy + 88} {cx - 58},{cy + 14}" fill="none" stroke="{accent_bright}" stroke-width="2.5" />'
            f'<circle cx="{cx}" cy="{cy - 10}" r="24" fill="{accent_bright}" fill-opacity="0.85" />'
        )
    elif archetype == 3:  # Optical Prism Refraction Study
        motif = (
            f'<line x1="{cx - 220}" y1="{cy + 40}" x2="{cx - 46}" y2="{cy - 10}" stroke="{ink_light}" stroke-opacity="0.7" stroke-width="3" />'
            f'<polygon points="{cx},{cy - 128} {cx + 118},{cy + 86} {cx - 118},{cy + 86}" fill="{accent_bright}" fill-opacity="0.18" stroke="{ink_light}" stroke-width="3" />'
            f'<line x1="{cx + 54}" y1="{cy - 12}" x2="{cx + 230}" y2="{cy - 68}" stroke="{accent_bright}" stroke-width="3.5" />'
            f'<line x1="{cx + 62}" y1="{cy + 8}" x2="{cx + 230}" y2="{cy + 16}" stroke="{accent_deep}" stroke-width="3.5" />'
            f'<line x1="{cx + 70}" y1="{cy + 28}" x2="{cx + 230}" y2="{cy + 96}" stroke="{ink_light}" stroke-opacity="0.65" stroke-width="2.5" />'
        )
    elif archetype == 4:  # Desynchronized Metronome Equilibrium
        motif = (
            f'<polygon points="{cx - 95},{cy + 150} {cx + 95},{cy + 150} {cx + 34},{cy - 145} {cx - 34},{cy - 145}" fill="{accent_deep}" fill-opacity="0.24" stroke="{ink_light}" stroke-opacity="0.72" stroke-width="2.5" />'
            f'<line x1="{cx}" y1="{cy + 126}" x2="{cx + 78}" y2="{cy - 112}" stroke="{accent_bright}" stroke-width="4" />'
            f'<polygon points="{cx + 56},{cy - 62} {cx + 76},{cy - 48} {cx + 62},{cy - 28} {cx + 42},{cy - 42}" fill="{accent_bright}" />'
            f'<path d="M 320 {cy + 170} Q {cx} {cy + 115} 880 {cy + 170}" fill="none" stroke="{accent_bright}" stroke-opacity="0.55" stroke-width="2.5" />'
        )
    else:  # Risograph Twelve-Cube Apothecary Matrix
        cells: list[str] = []
        for row_i in range(3):
            for col_i in range(3):
                bx = cx - 132 + col_i * 92
                by = cy - 132 + row_i * 92
                c_fill = accent_bright if (row_i + col_i + day_num) % 3 == 0 else accent_deep
                c_op = "0.78" if (row_i == 1 and col_i == 1) else "0.28"
                cells.append(
                    f'<rect x="{bx}" y="{by}" width="76" height="76" rx="6" fill="{c_fill}" fill-opacity="{c_op}" stroke="{ink_light}" stroke-opacity="0.55" stroke-width="2" />'
                    f'<circle cx="{bx + 38}" cy="{by + 38}" r="9" fill="none" stroke="{ink_light}" stroke-opacity="0.75" stroke-width="2" />'
                )
        motif = "".join(cells)

    safe_aria = html.escape(f"Plate {roman_label} — {style_title}")

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 675" width="1200" height="675" role="img" aria-label="{safe_aria}">
  <defs>
    <linearGradient id="bgGrad-{day_num}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{bg_dark}" />
      <stop offset="65%" stop-color="{bg_mid}" />
      <stop offset="100%" stop-color="{bg_dark}" />
    </linearGradient>
  </defs>
  <rect width="1200" height="675" fill="url(#bgGrad-{day_num})" />
  {''.join(grid_lines)}
  <circle cx="{cx}" cy="{cy}" r="{r_main + 64}" fill="none" stroke="{ink_light}" stroke-opacity="0.14" stroke-width="1.5" transform="rotate({angle} {cx} {cy})" />
  {motif}
</svg>
"""


def resolve_cover_plate(
    series_day: int,
    site_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Resolve deterministic 1:1 cover plate for Days 1..30 (JPG), upcoming pre-painted sunlit Day 31+ JPGs, and SVG fallback."""
    day_num = max(1, int(series_day))
    plate_key = f"day{day_num:02d}"
    jpg_rel = f"art_plates/{plate_key}.jpg"
    if day_num <= 30 or (site_dir is not None and (Path(site_dir) / jpg_rel).is_file()):
        roman_fb = _to_roman(day_num)
        caption = DAY_CAPTIONS.get(
            day_num,
            f"Plate {roman_fb} — Sunlit Plein-Air Study · Oil & Gouache · Faultless AI Collection",
        )
        return {
            "day": day_num,
            "plate_id": plate_key,
            "plate_caption": caption,
            "rel_file": jpg_rel,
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
