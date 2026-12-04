"""Idempotent demo database seeding script for AgentPass."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly as `python scripts/seed_data.py` from `backend/`
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, init_db, utc_now
from app.models import Item
from app.schemas import rupees_to_paise

DEMO_ITEMS: list[dict[str, object]] = [
    {
        "id": "item_1",
        "name": "Notebook",
        "description": "Hardcover ruled notebook for everyday notes",
        "price_rupees": 200,
        "category": "stationery",
        "available_stock": 100,
    },
    {
        "id": "item_2",
        "name": "Laptop",
        "description": "Lightweight developer laptop (sandbox catalog item)",
        "price_rupees": 900,
        "category": "electronics",
        "available_stock": 50,
    },
    {
        "id": "item_3",
        "name": "Keyboard",
        "description": "Compact wireless mechanical keyboard",
        "price_rupees": 400,
        "category": "electronics",
        "available_stock": 75,
    },
    {
        "id": "item_4",
        "name": "Pen Pack",
        "description": "Smooth gel pen set for office and study",
        "price_rupees": 50,
        "category": "stationery",
        "available_stock": 200,
    },
    {
        "id": "item_5",
        "name": "Mouse",
        "description": "Ergonomic optical wireless mouse",
        "price_rupees": 250,
        "category": "electronics",
        "available_stock": 100,
    },
    {
        "id": "item_6",
        "name": "Headphones",
        "description": "Noise-isolating studio headphones",
        "price_rupees": 500,
        "category": "audio",
        "available_stock": 60,
    },
]


def seed_items(db: Session) -> tuple[int, int]:
    """Insert demo items idempotently without creating duplicates."""
    inserted = 0
    existing = 0

    for item_spec in DEMO_ITEMS:
        name = str(item_spec["name"])
        item_id = str(item_spec["id"])
        price_paise = rupees_to_paise(float(item_spec["price_rupees"]))  # type: ignore[arg-type]

        found = db.scalar(select(Item).where((Item.id == item_id) | (Item.name == name)))
        if found is None:
            db.add(
                Item(
                    id=item_id,
                    name=name,
                    description=str(item_spec["description"]),
                    price=price_paise,
                    category=str(item_spec["category"]),
                    available_stock=int(item_spec["available_stock"]),  # type: ignore[arg-type]
                    created_at=utc_now(),
                )
            )
            inserted += 1
        else:
            existing += 1

    db.commit()
    return inserted, existing


def main() -> None:
    """Initialize tables and seed demo store products."""
    init_db()
    with SessionLocal() as db:
        inserted, existing = seed_items(db)
    print(f"AgentPass seed complete: {inserted} inserted, {existing} already present.")


if __name__ == "__main__":
    main()
