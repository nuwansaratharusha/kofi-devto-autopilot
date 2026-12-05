"""Deterministic 1:1 pure-stdlib catalog mapping every Faultless AI article (Days 01-30) to a unique human fine-art cover."""

from __future__ import annotations

import hashlib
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


def get_article_art_metadata(
    article: ArticleRecord,
    config: AppConfig,
    *,
    fallback_day: int | None = None,
) -> dict[str, Any]:
    """Return a 1:1 unique human-centered cover & thumbnail URL for every article (Days 01-30)."""
    if article.series_day and int(article.series_day) > 0:
        day_idx = ((int(article.series_day) - 1) % 30) + 1
    elif fallback_day is not None and int(fallback_day) > 0:
        day_idx = ((int(fallback_day) - 1) % 30) + 1
    else:
        digest = hashlib.sha256(article.slug.encode("utf-8")).digest()
        day_idx = (int.from_bytes(digest[:2], "big") % 30) + 1

    plate_key = f"day{day_idx:02d}"
    caption = DAY_CAPTIONS.get(day_idx, f"Plate {day_idx} · Faultless AI Collection")
    base = config.canonical_base_url.rstrip("/")
    rel_file = f"art_plates/{plate_key}.jpg"
    return {
        "plate_id": plate_key,
        "plate_caption": caption,
        "thumb_rel_root": f"./{rel_file}",
        "thumb_rel_post": f"../../{rel_file}",
        "cover_rel_root": f"./{rel_file}",
        "thumb_url": f"{base}/{rel_file}",
        "cover_url": f"{base}/{rel_file}",
    }
