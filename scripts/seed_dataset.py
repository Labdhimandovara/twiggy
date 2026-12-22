"""Reproducible, idempotent dataset seed script for Twiggy Genie (v1).

Imports all 120 restaurants (R001-R120) and 3,000 dishes (D0001-D3000)
into PostgreSQL using INSERT ... ON CONFLICT DO NOTHING so repeated runs
never create duplicates or silently alter existing records.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.models import Dish, Restaurant  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402

DEFAULT_DATA_DIR = ROOT_DIR / "data" / "raw" / "twiggy_genie_v1"


def seed_database(db: Session, data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, int]:
    """Seed restaurants and dishes idempotently from JSON files.

    Treats all raw strings (descriptions, names) strictly as data.
    Preserves original IDs R001-R120 and D0001-D3000.
    """
    restaurants_path = data_dir / "restaurants.json"
    dishes_path = data_dir / "dishes.json"

    with restaurants_path.open("r", encoding="utf-8") as f:
        restaurants_data = json.load(f)
    with dishes_path.open("r", encoding="utf-8") as f:
        dishes_data = json.load(f)

    before_restaurants = int(db.scalar(select(func.count()).select_from(Restaurant)) or 0)
    before_dishes = int(db.scalar(select(func.count()).select_from(Dish)) or 0)

    r_stmt = pg_insert(Restaurant).values(restaurants_data).on_conflict_do_nothing(index_elements=["id"])
    db.execute(r_stmt)

    # Batch dishes insert in chunks of 500 for clean PostgreSQL parameter limits
    chunk_size = 500
    for idx in range(0, len(dishes_data), chunk_size):
        chunk = dishes_data[idx : idx + chunk_size]
        d_stmt = pg_insert(Dish).values(chunk).on_conflict_do_nothing(index_elements=["id"])
        db.execute(d_stmt)

    db.commit()

    total_restaurants = int(db.scalar(select(func.count()).select_from(Restaurant)) or 0)
    total_dishes = int(db.scalar(select(func.count()).select_from(Dish)) or 0)

    return {
        "restaurants_inserted": total_restaurants - before_restaurants,
        "dishes_inserted": total_dishes - before_dishes,
        "total_restaurants": total_restaurants,
        "total_dishes": total_dishes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Twiggy Genie PostgreSQL database.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Path to twiggy_genie_v1")
    args = parser.parse_args()

    with SessionLocal() as db:
        summary = seed_database(db, data_dir=args.data_dir)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
