import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import config
from app.db import Base, get_db
from app.main import app
from app.models import Dish, Restaurant


@pytest.fixture()
def web_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        db.add(
            Restaurant(
                id="R700",
                name="Green Bowl",
                city="Chennai",
                cuisine="South Indian",
                lat=13.08,
                lng=80.27,
                rating=4.6,
                is_open=True,
                price_band=1,
            )
        )
        db.add(
            Dish(
                id="D701",
                restaurant_id="R700",
                name="Steamed Idli",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=[],
                price=120,
                prep_minutes=12,
                rating=4.7,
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
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_index_serves_html(web_client):
    res = web_client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    html = res.text
    assert "Twiggy" in html and "Genie" in html
    assert "/static/favicon.svg" in html
    assert "/static/styles.css" in html
    assert "/static/app.js" in html
    assert "/static/images/hero-table.jpg" in html
    assert "Confirm &amp; Place Order" in html
    assert "Preview Order" in html
    assert "starter-btn" in html


def test_static_assets_served_properly(web_client):
    css_res = web_client.get("/static/styles.css")
    assert css_res.status_code == 200
    assert "text/css" in css_res.headers["content-type"]
    assert "--ivory:" in css_res.text
    assert "--forest:" in css_res.text
    assert "--lime:" in css_res.text

    js_res = web_client.get("/static/app.js")
    assert js_res.status_code == 200
    assert "javascript" in js_res.headers["content-type"]
    js = js_res.text
    # Verify POST SSE parsing via fetch + ReadableStream
    assert "/api/chat/stream" in js
    assert "getReader()" in js
    assert "TextDecoder" in js
    # Verify XSS escaping & collapsible tool trace events
    assert "escapeHtml" in js
    assert "tool_call" in js and "tool_result" in js
    assert "cart_updated" in js and "preview_ready" in js
    # Verify interactive restaurant/menu cards use .jpg assets
    assert "/static/images/hero-table.jpg" in js
    assert "/static/images/cuisine-south.jpg" in js
    assert "/static/images/cuisine-north.jpg" in js
    assert "/static/images/cuisine-healthy.jpg" in js
    # Verify explicit confirmation endpoint and no automatic place_order
    assert "/api/orders?confirmation_id=" in js
    assert "confirm_order: false" in js


def test_brand_and_image_assets_served(web_client):
    for svg_path in ("/static/mark.svg", "/static/favicon.svg"):
        res = web_client.get(svg_path)
        assert res.status_code == 200
        assert "svg" in res.headers["content-type"]

    for img_path in (
        "/static/images/hero-table.jpg",
        "/static/images/cuisine-south.jpg",
        "/static/images/cuisine-north.jpg",
        "/static/images/cuisine-healthy.jpg",
    ):
        res = web_client.get(img_path)
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("image/jpeg")
        assert len(res.content) > 10_000


def test_no_secrets_exposed_in_frontend_assets(web_client):
    for path in ("/", "/static/styles.css", "/static/app.js", "/static/mark.svg", "/static/favicon.svg"):
        body = web_client.get(path).text
        if config.GEMINI_API_KEY:
            assert config.GEMINI_API_KEY not in body
        if config.JWT_SECRET:
            assert config.JWT_SECRET not in body
        assert re.search(r"(AIza[0-9A-Za-z_-]{30,}|AQ\.[0-9A-Za-z_-]{25,})", body) is None


def test_frontend_auth_cart_preview_confirm_cancel_flow(web_client):
    # Quick profile token
    tok_res = web_client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 500},
    )
    assert tok_res.status_code == 200
    headers = {"Authorization": f"Bearer {tok_res.json()['token']}"}

    # Session load
    me = web_client.get("/api/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["city"] == "Chennai"

    # Cart add + live view
    added = web_client.post("/api/cart/items", json={"dish_id": "D701", "quantity": 2}, headers=headers)
    assert added.status_code == 200
    assert added.json()["total"] == 240

    cart = web_client.get("/api/cart", headers=headers)
    assert cart.status_code == 200
    assert len(cart.json()["items"]) == 1

    # Explicit preview
    preview = web_client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200
    conf_id = preview.json()["confirmation_id"]

    # Explicit confirm & place order
    placed = web_client.post(f"/api/orders?confirmation_id={conf_id}", headers=headers)
    assert placed.status_code == 200
    order_id = placed.json()["order_id"]
    assert placed.json()["status"] == "PLACED"

    # Order track & cancel
    tracked = web_client.get(f"/api/orders/{order_id}", headers=headers)
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "PLACED"

    cancelled = web_client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
