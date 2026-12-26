from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import mcp_server
from app.config import JWT_SECRET
from app.db import Base, get_db
from app.main import app
from app.models import Dish, Restaurant, User


@pytest.fixture()
def test_env(monkeypatch):
    """Provide an isolated in-memory SQLite database for each test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    # Seed one restaurant and veg dish so cart isolation tests work without touching twiggy.db
    with TestingSessionLocal() as db:
        db.add(
            Restaurant(
                id="R999",
                name="Test Kitchen",
                city="Chennai",
                cuisine="South Indian",
                lat=13.0827,
                lng=80.2707,
                rating=4.5,
                is_open=True,
                price_band=1,
            )
        )
        db.add(
            Dish(
                id="D9999",
                restaurant_id="R999",
                name="Plain Dosa",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=[],
                price=120,
                prep_minutes=15,
                rating=4.5,
            )
        )
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(mcp_server, "SessionLocal", TestingSessionLocal)

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _make_mcp_ctx(authorization: str | None = None):
    headers = {}
    if authorization is not None:
        headers["authorization"] = authorization
    return SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(headers=headers)))


def test_eval_token_exact_contract_and_profile(test_env):
    client, _ = test_env
    payload = {
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Chennai",
        "budget": 500,
    }
    res = client.post("/api/eval/token", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert list(body.keys()) == ["token"]
    assert isinstance(body["token"], str) and len(body["token"]) > 0

    decoded = jwt.decode(body["token"], JWT_SECRET, algorithms=["HS256"])
    assert "sub" in decoded and "exp" in decoded

    me_res = client.get("/api/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me_res.status_code == 200
    me = me_res.json()
    assert me["id"] == int(decoded["sub"])
    assert me["diet"] == "veg"
    assert me["allergens"] == ["peanut"]
    assert me["city"] == "Chennai"
    assert me["budget"] == 500


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_token_supports_all_four_diets(test_env, diet):
    client, _ = test_env
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": ["dairy"], "city": "Mumbai", "budget": 750},
    )
    assert res.status_code == 200
    token = res.json()["token"]

    me_res = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["diet"] == diet


def test_eval_token_defaults_allergens_and_budget(test_env):
    client, _ = test_env
    res = client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"})
    assert res.status_code == 200
    token = res.json()["token"]

    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["allergens"] == []
    assert me["budget"] == 500


def test_eval_token_creates_fresh_isolated_users(test_env):
    client, session_factory = test_env
    payload = {
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Chennai",
        "budget": 500,
    }
    res1 = client.post("/api/eval/token", json=payload)
    res2 = client.post("/api/eval/token", json=payload)
    assert res1.status_code == 200 and res2.status_code == 200

    token1 = res1.json()["token"]
    token2 = res2.json()["token"]
    assert token1 != token2

    headers1 = {"Authorization": f"Bearer {token1}"}
    headers2 = {"Authorization": f"Bearer {token2}"}
    me1 = client.get("/api/me", headers=headers1).json()
    me2 = client.get("/api/me", headers=headers2).json()
    assert me1["id"] != me2["id"]

    # Adding an item to user 1's cart must not affect user 2's cart
    add_res = client.post("/api/cart/items", json={"dish_id": "D9999", "quantity": 1}, headers=headers1)
    assert add_res.status_code == 200
    assert len(client.get("/api/cart", headers=headers1).json()["items"]) == 1
    assert client.get("/api/cart", headers=headers2).json()["items"] == []

    with session_factory() as db:
        assert db.query(User).count() == 2


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"diet": "vegan", "allergens": [], "city": "Chennai", "budget": 500},
        {"diet": "VEG", "allergens": [], "city": "Chennai", "budget": 500},
        {"allergens": [], "city": "Chennai", "budget": 500},
        {"diet": "veg", "allergens": [], "budget": 500},
        {"diet": "veg", "allergens": [], "city": "", "budget": 500},
        {"diet": "veg", "allergens": [], "city": "   ", "budget": 500},
        {"diet": "veg", "allergens": [], "city": "Chennai", "budget": 0},
        {"diet": "veg", "allergens": [], "city": "Chennai", "budget": -100},
        {"diet": "veg", "allergens": "peanut", "city": "Chennai", "budget": 500},
        {"diet": "veg", "allergens": [123], "city": "Chennai", "budget": 500},
    ],
)
def test_eval_token_rejects_invalid_profiles(test_env, bad_payload):
    client, _ = test_env
    res = client.post("/api/eval/token", json=bad_payload)
    assert res.status_code == 422


def test_api_auth_rejects_missing_or_invalid_token(test_env):
    client, _ = test_env
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer invalid.token.here"}).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Basic abc123"}).status_code == 401


def test_eval_token_authenticates_mcp_server(test_env):
    client, session_factory = test_env
    res = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["peanut"], "city": "Chennai", "budget": 500},
    )
    assert res.status_code == 200
    token = res.json()["token"]

    with session_factory() as db:
        user = mcp_server.resolve_user(_make_mcp_ctx(f"Bearer {token}"), db)
        assert user.diet == "jain"
        assert user.allergens == ["peanut"]
        assert user.city == "Chennai"
        assert user.budget == 500

        with pytest.raises(ValueError, match="Bearer token required"):
            mcp_server.resolve_user(_make_mcp_ctx(None), db)

        with pytest.raises(ValueError, match="Invalid or expired bearer token"):
            mcp_server.resolve_user(_make_mcp_ctx("Bearer not-a-real-jwt"), db)
