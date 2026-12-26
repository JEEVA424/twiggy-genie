"""Idempotent, PostgreSQL-safe database seeding for Twiggy Genie.

Always inserts and commits all restaurants before inserting any dishes so
foreign key constraints (e.g. PostgreSQL dishes_restaurant_id_fkey) are
always satisfied. Uses a PostgreSQL advisory lock to prevent concurrent
startup races across workers or services.
"""
import json
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from .db import Base, SessionLocal, engine
from .models import Dish, Restaurant

DATA = Path(__file__).resolve().parent.parent / "data"
_SEED_ADVISORY_LOCK_ID = 742910421  # Constant 32-bit-safe key for Twiggy seeding


@contextmanager
def _seed_lock(target_engine: Engine):
    """Hold a session-level PostgreSQL advisory lock when running on PostgreSQL."""
    if target_engine.dialect.name != "postgresql":
        yield
        return

    with target_engine.connect() as lock_conn:
        lock_conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": _SEED_ADVISORY_LOCK_ID})
        try:
            yield
        finally:
            lock_conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": _SEED_ADVISORY_LOCK_ID})


def seed(
    target_engine: Engine | None = None,
    session_factory: sessionmaker | None = None,
    data_dir: Path | None = None,
) -> dict[str, int]:
    """Create tables if missing and idempotently seed restaurants then dishes."""
    eng = target_engine or engine
    sess_factory = session_factory or SessionLocal
    base_dir = data_dir or DATA

    restaurants_inserted = 0
    dishes_inserted = 0

    with _seed_lock(eng):
        Base.metadata.create_all(bind=eng)
        db = sess_factory()
        try:
            restaurants = json.loads((base_dir / "restaurants.json").read_text(encoding="utf-8"))
            dishes = json.loads((base_dir / "dishes.json").read_text(encoding="utf-8"))

            # Phase 1: insert and COMMIT all missing restaurants before any dishes.
            existing_rest_ids = set(db.scalars(select(Restaurant.id)))
            new_restaurants = [x for x in restaurants if x["id"] not in existing_rest_ids]
            if new_restaurants:
                for x in new_restaurants:
                    db.add(Restaurant(**x))
                db.commit()
                restaurants_inserted = len(new_restaurants)
                existing_rest_ids.update(x["id"] for x in new_restaurants)

            # Phase 2: insert only missing dishes whose parent restaurant exists.
            existing_dish_ids = set(db.scalars(select(Dish.id)))
            new_dishes = [
                x
                for x in dishes
                if x["id"] not in existing_dish_ids and x["restaurant_id"] in existing_rest_ids
            ]
            if new_dishes:
                for x in new_dishes:
                    db.add(Dish(**x))
                db.commit()
                dishes_inserted = len(new_dishes)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    return {"restaurants_inserted": restaurants_inserted, "dishes_inserted": dishes_inserted}


if __name__ == "__main__":
    seed()
