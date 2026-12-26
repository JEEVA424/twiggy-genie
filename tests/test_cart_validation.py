import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app.models import CartItem, Dish, Restaurant, User
from app.security import create_token


@pytest.fixture()
def api_env():
    """Isolated in-memory SQLite DB with diet, allergen, budget, and closed-restaurant fixtures."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        veg_user = User(diet="veg", allergens=["peanut"], city="Chennai", budget=500)
        jain_user = User(diet="jain", allergens=[], city="Chennai", budget=500)
        egg_user = User(diet="eggetarian", allergens=[], city="Chennai", budget=500)
        high_budget_user = User(diet="veg", allergens=[], city="Chennai", budget=5000)
        db.add_all([veg_user, jain_user, egg_user, high_budget_user])
        db.commit()
        for u in (veg_user, jain_user, egg_user, high_budget_user):
            db.refresh(u)

        db.add_all([
            Restaurant(
                id="R800",
                name="Open South Kitchen",
                city="Chennai",
                cuisine="South Indian",
                lat=13.08,
                lng=80.27,
                rating=4.6,
                is_open=True,
                price_band=1,
            ),
            Restaurant(
                id="R801",
                name="Second Kitchen",
                city="Chennai",
                cuisine="North Indian",
                lat=13.09,
                lng=80.28,
                rating=4.3,
                is_open=True,
                price_band=2,
            ),
            Restaurant(
                id="R802",
                name="Closed Diner",
                city="Chennai",
                cuisine="Continental",
                lat=13.08,
                lng=80.27,
                rating=4.1,
                is_open=False,
                price_band=2,
            ),
        ])
        db.add_all([
            Dish(id="D801", restaurant_id="R800", name="Jain Idli", veg_type="veg", jain_friendly=True, spice_level=1, allergens=[], price=150, prep_minutes=10, rating=4.7),
            Dish(id="D802", restaurant_id="R800", name="Onion Dosa", veg_type="veg", jain_friendly=False, spice_level=2, allergens=[], price=220, prep_minutes=15, rating=4.5),
            Dish(id="D803", restaurant_id="R800", name="Peanut Podi Idli", veg_type="veg", jain_friendly=True, spice_level=2, allergens=["peanuts"], price=180, prep_minutes=12, rating=4.4),
            Dish(id="D804", restaurant_id="R800", name="Egg Appam", veg_type="egg", jain_friendly=False, spice_level=2, allergens=[], price=200, prep_minutes=15, rating=4.3),
            Dish(id="D805", restaurant_id="R800", name="Chicken Roast", veg_type="nonveg", jain_friendly=False, spice_level=3, allergens=[], price=320, prep_minutes=20, rating=4.5),
            Dish(id="D806", restaurant_id="R800", name="Royal Veg Thali", veg_type="veg", jain_friendly=True, spice_level=1, allergens=[], price=2200, prep_minutes=25, rating=4.9),
            Dish(id="D807", restaurant_id="R801", name="Dal Tadka", veg_type="veg", jain_friendly=True, spice_level=2, allergens=[], price=200, prep_minutes=20, rating=4.4),
            Dish(id="D808", restaurant_id="R802", name="Closed Veg Bowl", veg_type="veg", jain_friendly=True, spice_level=1, allergens=[], price=180, prep_minutes=15, rating=4.2),
        ])
        db.commit()

        users = {
            "veg": veg_user.id,
            "jain": jain_user.id,
            "egg": egg_user.id,
            "high": high_budget_user.id,
        }

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal, users
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def test_cart_add_budget_exceeded_returns_400_without_modifying_cart(api_env):
    client, session_factory, users = api_env
    h = _headers(users["veg"])

    # Single addition exceeding ₹500 budget (3 × 220 = 660)
    res = client.post("/api/cart/items", json={"dish_id": "D802", "quantity": 3}, headers=h)
    assert res.status_code == 400
    assert res.json()["detail"] == "Order exceeds configured budget ₹500."

    with session_factory() as db:
        assert db.query(CartItem).count() == 0

    # Valid add succeeds
    ok = client.post("/api/cart/items", json={"dish_id": "D801", "quantity": 2}, headers=h)
    assert ok.status_code == 200
    assert ok.json()["total"] == 300

    # Cumulative addition exceeding ₹500 (300 + 220 = 520) returns 400 and preserves cart
    over = client.post("/api/cart/items", json={"dish_id": "D802", "quantity": 1}, headers=h)
    assert over.status_code == 400
    assert over.json()["detail"] == "Order exceeds configured budget ₹500."

    cart = client.get("/api/cart", headers=h).json()
    assert len(cart["items"]) == 1
    assert cart["total"] == 300


def test_cart_add_over_2000_limit_returns_400(api_env):
    client, session_factory, users = api_env
    h = _headers(users["high"])

    res = client.post("/api/cart/items", json={"dish_id": "D806", "quantity": 1}, headers=h)
    assert res.status_code == 400
    assert "₹2,000" in res.json()["detail"]

    with session_factory() as db:
        assert db.query(CartItem).count() == 0


def test_cart_add_diet_and_allergen_violations_return_400(api_env):
    client, session_factory, users = api_env

    # Non-veg blocked for veg user
    r1 = client.post("/api/cart/items", json={"dish_id": "D805", "quantity": 1}, headers=_headers(users["veg"]))
    assert r1.status_code == 400
    assert r1.json()["detail"] == "Dish violates the user's diet."

    # Egg blocked for veg user
    r2 = client.post("/api/cart/items", json={"dish_id": "D804", "quantity": 1}, headers=_headers(users["veg"]))
    assert r2.status_code == 400
    assert r2.json()["detail"] == "Dish violates the user's diet."

    # Peanut allergen blocked (singular user vs plural dish)
    r3 = client.post("/api/cart/items", json={"dish_id": "D803", "quantity": 1}, headers=_headers(users["veg"]))
    assert r3.status_code == 400
    assert r3.json()["detail"] == "Dish contains a user allergen: peanut"

    # Non-Jain dish blocked for jain user
    r4 = client.post("/api/cart/items", json={"dish_id": "D802", "quantity": 1}, headers=_headers(users["jain"]))
    assert r4.status_code == 400
    assert r4.json()["detail"] == "Dish is not marked Jain-friendly."

    # Non-veg blocked for eggetarian user (egg allowed)
    r5 = client.post("/api/cart/items", json={"dish_id": "D805", "quantity": 1}, headers=_headers(users["egg"]))
    assert r5.status_code == 400
    assert r5.json()["detail"] == "Dish violates the user's eggetarian diet."

    egg_ok = client.post("/api/cart/items", json={"dish_id": "D804", "quantity": 1}, headers=_headers(users["egg"]))
    assert egg_ok.status_code == 200
    assert egg_ok.json()["total"] == 200

    with session_factory() as db:
        assert db.query(CartItem).count() == 1


def test_cart_add_closed_restaurant_and_quantity_validation(api_env):
    client, session_factory, users = api_env
    h = _headers(users["veg"])

    closed = client.post("/api/cart/items", json={"dish_id": "D808", "quantity": 1}, headers=h)
    assert closed.status_code == 409
    assert "closed" in closed.json()["detail"].lower()

    bad_qty = client.post("/api/cart/items", json={"dish_id": "D801", "quantity": 25}, headers=h)
    assert bad_qty.status_code == 422

    missing_dish = client.post("/api/cart/items", json={"dish_id": "D9999", "quantity": 1}, headers=h)
    assert missing_dish.status_code == 404

    with session_factory() as db:
        assert db.query(CartItem).count() == 0


def test_preview_order_returns_400_for_budget_and_mixed_restaurants(api_env):
    client, session_factory, users = api_env
    h = _headers(users["veg"])

    # Empty cart
    empty = client.post("/api/orders/preview", headers=h)
    assert empty.status_code == 400
    assert empty.json()["detail"] == "Cart is empty"

    # Add valid item (₹150) then lower user's budget in DB to simulate stale/exceeded budget at preview time
    assert client.post("/api/cart/items", json={"dish_id": "D801", "quantity": 1}, headers=h).status_code == 200
    with session_factory() as db:
        u = db.get(User, users["veg"])
        u.budget = 100
        db.commit()

    over_budget = client.post("/api/orders/preview", headers=h)
    assert over_budget.status_code == 400
    assert over_budget.json()["detail"] == "Order exceeds configured budget ₹100."

    # Restore budget and test mixed-restaurant rejection
    with session_factory() as db:
        u = db.get(User, users["veg"])
        u.budget = 500
        db.commit()

    assert client.post("/api/cart/items", json={"dish_id": "D807", "quantity": 1}, headers=h).status_code == 200
    mixed = client.post("/api/orders/preview", headers=h)
    assert mixed.status_code == 400
    assert "one restaurant only" in mixed.json()["detail"].lower()


def test_place_order_returns_400_when_guardrail_fails_after_preview(api_env):
    client, session_factory, users = api_env
    h = _headers(users["veg"])

    assert client.post("/api/cart/items", json={"dish_id": "D801", "quantity": 1}, headers=h).status_code == 200
    prev = client.post("/api/orders/preview", headers=h)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]

    # Simulate profile diet change to jain? D801 is jain; change dish to non-jain to trigger diet guardrail on place
    with session_factory() as db:
        u = db.get(User, users["veg"])
        u.diet = "jain"
        d = db.get(Dish, "D801")
        d.jain_friendly = False
        db.commit()

    placed = client.post(f"/api/orders?confirmation_id={conf_id}", headers=h)
    assert placed.status_code == 400
    assert placed.json()["detail"] == "Dish is not marked Jain-friendly."


def test_duplicate_dish_ids_same_name_restaurant_price_merge_in_cart_and_preview(api_env):
    client, session_factory, users = api_env
    # Add a second distinct dish_id with identical restaurant, name, and price (mirrors D0427 & D0431 in dataset)
    with session_factory() as db:
        db.add(
            Dish(
                id="D801B",
                restaurant_id="R800",
                name="Jain Idli",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=[],
                price=150,
                prep_minutes=10,
                rating=4.7,
            )
        )
        db.commit()

    h = _headers(users["high"])
    assert client.post("/api/cart/items", json={"dish_id": "D801", "quantity": 2}, headers=h).status_code == 200
    merged = client.post("/api/cart/items", json={"dish_id": "D801B", "quantity": 2}, headers=h)
    assert merged.status_code == 200

    cart = merged.json()
    assert len(cart["items"]) == 1
    assert cart["items"][0]["dish"] == "Jain Idli"
    assert cart["items"][0]["quantity"] == 4
    assert cart["items"][0]["line_total"] == 600
    assert cart["total"] == 600

    # Preview reflects the exact same single consolidated line
    prev = client.post("/api/orders/preview", headers=h)
    assert prev.status_code == 200
    assert len(prev.json()["cart"]["items"]) == 1
    assert prev.json()["cart"]["items"][0]["quantity"] == 4
    assert prev.json()["cart"]["total"] == 600

    # Verify underlying guardrail check still runs for ALL cart item rows on place
    with session_factory() as db:
        d2 = db.get(Dish, "D801B")
        d2.allergens = ["peanut"]
        u = db.get(User, users["high"])
        u.allergens = ["peanut"]
        db.commit()

    blocked_place = client.post(
        f"/api/orders?confirmation_id={prev.json()['confirmation_id']}",
        headers=h,
    )
    assert blocked_place.status_code == 400
    assert "peanut" in blocked_place.json()["detail"].lower()


def test_budget_is_enforced_as_per_order_maximum_on_preview_and_place(api_env):
    client, session_factory, users = api_env
    h = _headers(users["veg"])  # configured budget = ₹500

    # Add ₹300 validly
    assert client.post("/api/cart/items", json={"dish_id": "D801", "quantity": 2}, headers=h).status_code == 200
    prev = client.post("/api/orders/preview", headers=h)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]

    # Simulate lowering user budget below the previewed total before place
    with session_factory() as db:
        u = db.get(User, users["veg"])
        u.budget = 250
        db.commit()

    assert client.post("/api/orders/preview", headers=h).status_code == 400
    placed = client.post(f"/api/orders?confirmation_id={conf_id}", headers=h)
    assert placed.status_code == 400
    assert placed.json()["detail"] == "Order exceeds configured budget ₹250."

