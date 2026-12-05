"""Deterministic pure-stdlib catalog mapping every current & future Faultless AI article to its fine-art plate."""

from __future__ import annotations

import hashlib
from typing import Any

from engine.config import AppConfig
from engine.models import ArticleRecord

PILLAR_PLATES: dict[str, tuple[tuple[str, str], ...]] = {
    "pillar_a": (
        ("a1", "Plate I — Silk Kites in Cumulus Wind · Oil & Gouache · Faultless AI Collection"),
        ("a2", "Plate II — Coastal Beacon & Golden Swells · Impasto Oil · Faultless AI Collection"),
        ("a3", "Plate III — High-Altitude Brass Astrolabe · Oil & Gouache · Faultless AI Collection"),
    ),
    "pillar_b": (
        ("b1", "Plate IV — Parallel Limestone Canals · Colored Pencil & Gouache · Faultless AI Collection"),
        ("b2", "Plate V — Artisan Loom Threads · Colored Pencil on Cotton Rag · Faultless AI Collection"),
        ("b3", "Plate VI — Terraced Stone Aqueduct · Colored Pencil & Gouache · Faultless AI Collection"),
    ),
    "pillar_c": (
        ("c1", "Plate VII — Studio Brass Balance · 35mm Chiaroscuro Study · Faultless AI Collection"),
        ("c2", "Plate VIII — Chronometer Escapement · Studio Chiaroscuro · Faultless AI Collection"),
        ("c3", "Plate IX — Wax-Sealed Linen Ledger · Studio Chiaroscuro · Faultless AI Collection"),
    ),
}


def get_article_art_metadata(article: ArticleRecord, config: AppConfig) -> dict[str, Any]:
    """Return deterministic gallery thumbnail & magazine-lettered cover URLs for any current or upcoming article."""
    plates = PILLAR_PLATES.get(article.pillar, PILLAR_PLATES["pillar_a"])
    if article.series_day and int(article.series_day) > 0:
        # Each pillar repeats every 3 days (Day 1,4,7... / Day 2,5,8... / Day 3,6,9...), so // 3 cycles 0 -> 1 -> 2
        idx = ((int(article.series_day) - 1) // 3) % len(plates)
    else:
        digest = hashlib.sha256(article.slug.encode("utf-8")).digest()
        idx = digest[0] % len(plates)

    plate_id, caption = plates[idx]
    base = config.canonical_base_url.rstrip("/")
    return {
        "plate_id": plate_id,
        "plate_caption": caption,
        "thumb_rel_root": f"./art_plates/plate_{plate_id}.jpg",
        "thumb_rel_post": f"../../art_plates/plate_{plate_id}.jpg",
        "cover_rel_root": f"./art_plates/cover_{plate_id}.jpg",
        "thumb_url": f"{base}/art_plates/plate_{plate_id}.jpg",
        "cover_url": f"{base}/art_plates/cover_{plate_id}.jpg",
    }
