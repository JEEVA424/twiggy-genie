import json
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Dish, Restaurant, User
from app.seed import seed


def _make_fk_enforced_db():
    """Create an in-memory SQLite DB with strict foreign key enforcement enabled."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, factory


def _write_sample_data(tmp_path: Path):
    restaurants = [
        {
            "id": "R001",
            "name": "South Cafe",
            "city": "Chennai",
            "cuisine": "South Indian",
            "description": "Fresh tiffin",
            "lat": 13.08,
            "lng": 80.27,
            "rating": 4.6,
            "open_hours": "08:00-22:00",
            "is_open": True,
            "price_band": 1,
        },
        {
            "id": "R002",
            "name": "North Kitchen",
            "city": "Delhi",
            "cuisine": "North Indian",
            "description": "Curries",
            "lat": 28.61,
            "lng": 77.20,
            "rating": 4.4,
            "open_hours": "11:00-23:00",
            "is_open": True,
            "price_band": 2,
        },
    ]
    dishes = [
        {
            "id": "D0001",
            "restaurant_id": "R001",
            "name": "Masala Dosa",
            "veg_type": "veg",
            "jain_friendly": False,
            "spice_level": 2,
            "allergens": [],
            "price": 150,
            "prep_minutes": 15,
            "rating": 4.7,
        },
        {
            "id": "D0002",
            "restaurant_id": "R002",
            "name": "Paneer Curry",
            "veg_type": "veg",
            "jain_friendly": False,
            "spice_level": 2,
            "allergens": ["dairy"],
            "price": 260,
            "prep_minutes": 20,
            "rating": 4.5,
        },
    ]
    (tmp_path / "restaurants.json").write_text(json.dumps(restaurants), encoding="utf-8")
    (tmp_path / "dishes.json").write_text(json.dumps(dishes), encoding="utf-8")
    return restaurants, dishes


def test_seed_inserts_restaurants_before_dishes_with_fk_enforced(tmp_path: Path):
    _write_sample_data(tmp_path)
    engine, factory = _make_fk_enforced_db()

    res = seed(target_engine=engine, session_factory=factory, data_dir=tmp_path)
    assert res == {"restaurants_inserted": 2, "dishes_inserted": 2}

    with factory() as db:
        assert len(list(db.scalars(select(Restaurant)))) == 2
        assert len(list(db.scalars(select(Dish)))) == 2
    engine.dispose()


def test_seed_is_idempotent_and_preserves_existing_users(tmp_path: Path):
    _write_sample_data(tmp_path)
    engine, factory = _make_fk_enforced_db()

    first = seed(target_engine=engine, session_factory=factory, data_dir=tmp_path)
    assert first == {"restaurants_inserted": 2, "dishes_inserted": 2}

    # Add a user record that must survive repeated seeding
    with factory() as db:
        db.add(User(diet="veg", allergens=["peanut"], city="Chennai", budget=500))
        db.commit()

    second = seed(target_engine=engine, session_factory=factory, data_dir=tmp_path)
    assert second == {"restaurants_inserted": 0, "dishes_inserted": 0}

    with factory() as db:
        assert len(list(db.scalars(select(User)))) == 1
        assert len(list(db.scalars(select(Restaurant)))) == 2
        assert len(list(db.scalars(select(Dish)))) == 2
    engine.dispose()


def test_seed_repairs_partially_seeded_database(tmp_path: Path):
    restaurants, dishes = _write_sample_data(tmp_path)
    engine, factory = _make_fk_enforced_db()
    Base.metadata.create_all(bind=engine)

    # Simulate partial state: only R002 inserted, R001 and all dishes missing
    with factory() as db:
        db.add(Restaurant(**restaurants[1]))
        db.commit()

    res = seed(target_engine=engine, session_factory=factory, data_dir=tmp_path)
    assert res == {"restaurants_inserted": 1, "dishes_inserted": 2}

    # Now simulate missing one dish only
    with factory() as db:
        d1 = db.get(Dish, dishes[0]["id"])
        db.delete(d1)
        db.commit()

    res2 = seed(target_engine=engine, session_factory=factory, data_dir=tmp_path)
    assert res2 == {"restaurants_inserted": 0, "dishes_inserted": 1}

    with factory() as db:
        assert len(list(db.scalars(select(Restaurant)))) == 2
        assert len(list(db.scalars(select(Dish)))) == 2
    engine.dispose()


def test_seed_full_official_dataset_with_fk_enforced():
    engine, factory = _make_fk_enforced_db()

    res1 = seed(target_engine=engine, session_factory=factory)
    assert res1["restaurants_inserted"] == 120
    assert res1["dishes_inserted"] == 3000

    res2 = seed(target_engine=engine, session_factory=factory)
    assert res2 == {"restaurants_inserted": 0, "dishes_inserted": 0}
    engine.dispose()
