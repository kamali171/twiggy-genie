"""Dataset integrity, schema validation, and database import tests."""

from __future__ import annotations

import hashlib
from pathlib import Path

from backend.config import DATA_DIR, ORIGINAL_DATASET_DIR
from backend.database import SessionLocal, init_db
from backend.services.dataset_loader import (
    import_dataset_to_db,
    load_raw_dataset,
    validate_dataset,
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def test_working_copy_matches_original_hashes():
    for src in sorted(ORIGINAL_DATASET_DIR.iterdir()):
        if src.is_file():
            dst = DATA_DIR / src.name
            assert dst.exists(), f"Missing working copy: {dst}"
            assert _sha256(src) == _sha256(dst), f"Hash mismatch for {src.name}"


def test_dataset_validation_and_counts():
    restaurants, dishes, intents = load_raw_dataset()
    report = validate_dataset(restaurants, dishes, intents)
    assert report["valid"] is True
    assert report["stats"]["restaurant_count"] == 120
    assert report["stats"]["dish_count"] == 3000
    assert report["stats"]["intent_count"] == 40
    assert report["stats"]["closed_restaurants"] == 9
    assert report["stats"]["unknown_allergen_dishes"] == 875
    assert len(report["stats"]["prompt_injection_restaurant_ids"]) == 8


def test_idempotent_db_import_preserves_ids():
    init_db()
    with SessionLocal() as db:
        summary = import_dataset_to_db(db)
        assert summary["verified"] is True
        assert summary["db_restaurant_count"] == 120
        assert summary["db_dish_count"] == 3000
        # Re-run should not duplicate rows
        summary2 = import_dataset_to_db(db)
        assert summary2["db_restaurant_count"] == 120
        assert summary2["db_dish_count"] == 3000
