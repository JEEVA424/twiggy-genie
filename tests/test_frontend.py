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


def test_frontend_menu_filter_covers_all_diets_and_allergens(web_client):
    import json
    import shutil
    import subprocess

    js_res = web_client.get("/static/app.js")
    assert js_res.status_code == 200
    js = js_res.text
    assert "isDishSafeForProfile" in js
    assert "No dishes on this menu match your current diet and allergen profile." in js

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    # Execute the actual normalizeAllergen and isDishSafeForProfile functions from app.js
    script = f"""
const fs = require("fs");
const src = fs.readFileSync("app/static/app.js", "utf8");
const normMatch = src.match(/function normalizeAllergen\\(s\\) \\{{[\\s\\S]*?\\n  \\}}/);
const filterMatch = src.match(/function isDishSafeForProfile\\(dish, profile\\) \\{{[\\s\\S]*?\\n  \\}}/);
if (!normMatch || !filterMatch) throw new Error("Filter functions not found in app.js");
eval(normMatch[0] + "\\n" + filterMatch[0]);

const dishes = [
  {{ id: "D1", name: "Jain Idli", veg_type: "veg", jain_friendly: true, allergens: [], price: 150 }},
  {{ id: "D2", name: "Masala Dosa", veg_type: "veg", jain_friendly: false, allergens: [], price: 1200 }},
  {{ id: "D3", name: "Lemon Rice", veg_type: "veg", jain_friendly: true, allergens: ["peanuts"], price: 180 }},
  {{ id: "D4", name: "Egg Fried Rice", veg_type: "egg", jain_friendly: false, allergens: [], price: 220 }},
  {{ id: "D5", name: "Chettinad Chicken", veg_type: "nonveg", jain_friendly: false, allergens: [], price: 320 }},
  {{ id: "D6", name: "Prawn Curry", veg_type: "nonveg", jain_friendly: false, allergens: ["shellfish"], price: 420 }},
];

const ids = (profile) => dishes.filter((d) => isDishSafeForProfile(d, profile)).map((d) => d.id);
console.log(JSON.stringify({{
  veg_peanut: ids({{ diet: "veg", allergens: ["peanut"], budget: 500 }}),
  jain_no_allergen: ids({{ diet: "jain", allergens: [], budget: 500 }}),
  egg_peanut: ids({{ diet: "eggetarian", allergens: ["peanut"], budget: 500 }}),
  nonveg_shellfish: ids({{ diet: "nonveg", allergens: ["shellfish"], budget: 500 }}),
  nonveg_none: ids({{ diet: "nonveg", allergens: [], budget: 500 }}),
  all_blocked: ids({{ diet: "jain", allergens: ["peanut"], budget: 500 }}).filter((x) => x === "D3"),
  null_profile: dishes.filter((d) => isDishSafeForProfile(d, null)).map((d) => d.id),
  missing_diet: dishes.filter((d) => isDishSafeForProfile(d, {{ allergens: [] }})).map((d) => d.id),
  invalid_diet: dishes.filter((d) => isDishSafeForProfile(d, {{ diet: "vegan", allergens: [] }})).map((d) => d.id),
  missing_profile_allergens: isDishSafeForProfile({{ id: "X1", veg_type: "veg", jain_friendly: true, allergens: [] }}, {{ diet: "veg" }}),
  missing_dish_allergens: isDishSafeForProfile({{ id: "X2", veg_type: "veg", jain_friendly: true }}, {{ diet: "veg", allergens: ["peanut"] }}),
  missing_veg_type_for_veg: isDishSafeForProfile({{ id: "X3", allergens: [] }}, {{ diet: "veg", allergens: [] }}),
  missing_veg_type_for_jain: isDishSafeForProfile({{ id: "X4", jain_friendly: true, allergens: [] }}, {{ diet: "jain", allergens: [] }}),
}}));
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout.strip())
    # veg + peanut hides D3 (peanuts), D4 (egg), D5 (nonveg), D6 (nonveg); does NOT hide D2 (price 1200)
    assert out["veg_peanut"] == ["D1", "D2"]
    # jain allows only jain_friendly veg dishes
    assert out["jain_no_allergen"] == ["D1", "D3"]
    # eggetarian allows veg + egg, blocks peanut & nonveg
    assert out["egg_peanut"] == ["D1", "D2", "D4"]
    # nonveg + shellfish allows veg/egg/nonveg except shellfish
    assert out["nonveg_shellfish"] == ["D1", "D2", "D3", "D4", "D5"]
    # nonveg + no allergens shows complete menu
    assert out["nonveg_none"] == ["D1", "D2", "D3", "D4", "D5", "D6"]
    assert out["all_blocked"] == []
    # Fail-closed edge cases
    assert out["null_profile"] == []
    assert out["missing_diet"] == []
    assert out["invalid_diet"] == []
    assert out["missing_profile_allergens"] is True
    assert out["missing_dish_allergens"] is True
    assert out["missing_veg_type_for_veg"] is False
    assert out["missing_veg_type_for_jain"] is False


def test_build_menu_cards_renders_all_10_safe_dishes_and_keeps_distinct_ids(web_client):
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    # Verify no .slice(0, 8) cap remains and execute real buildMenuCards() with a minimal DOM stub.
    script = r"""
const fs = require("fs");
const src = fs.readFileSync("app/static/app.js", "utf8");
const normMatch = src.match(/function normalizeAllergen\(s\) \{[\s\S]*?\n  \}/);
const escapeMatch = src.match(/function escapeHtml\(value\) \{[\s\S]*?\n  \}/);
const formatMatch = src.match(/function formatINR\(amount\) \{[\s\S]*?\n  \}/);
const filterMatch = src.match(/function isDishSafeForProfile\(dish, profile\) \{[\s\S]*?\n  \}/);
const buildMatch = src.match(/function buildMenuCards\(menuPayload\) \{[\s\S]*?\n  \}/);
if (!normMatch || !escapeMatch || !formatMatch || !filterMatch || !buildMatch) {
  throw new Error("Required functions not found in app.js");
}

function makeEl(tag) {
  return {
    tagName: tag.toUpperCase(),
    className: "",
    textContent: "",
    innerHTML: "",
    children: [],
    appendChild(child) {
      this.children.push(child);
      return child;
    },
    querySelector(sel) {
      if (sel === ".add-dish-btn") return { disabled: false, addEventListener() {} };
      if (sel === ".dish-feedback") return { textContent: "", classList: { remove() {}, add() {} } };
      return null;
    },
  };
}
const document = { createElement: makeEl };
const state = { profile: { diet: "veg", allergens: ["peanut"], city: "Chennai", budget: 500 } };
const el = { sidebarNotice: {} };
const apiFetch = async () => ({ items: [], total: 0 });
const renderCart = () => {};
const showBanner = () => {};

eval([
  normMatch[0],
  escapeMatch[0],
  formatMatch[0],
  filterMatch[0],
  buildMatch[0],
].join("\n"));

// 25 dishes total: 10 safe veg peanut-free (including two distinct IDs with the same name),
// 10 nonveg, 3 egg, and 2 veg with peanuts.
const safeDishes = Array.from({ length: 10 }, (_, i) => ({
  id: `D_SAFE_${i + 1}`,
  name: i < 2 ? "Rava Upma" : `Veg Dish ${i + 1}`,
  veg_type: "veg",
  jain_friendly: true,
  allergens: [],
  price: 150 + i * 10,
  prep_minutes: 15,
}));
const unsafeDishes = [
  ...Array.from({ length: 10 }, (_, i) => ({ id: `D_NV_${i + 1}`, name: `Chicken ${i + 1}`, veg_type: "nonveg", jain_friendly: false, allergens: [], price: 250 })),
  ...Array.from({ length: 3 }, (_, i) => ({ id: `D_EGG_${i + 1}`, name: `Egg ${i + 1}`, veg_type: "egg", jain_friendly: false, allergens: [], price: 200 })),
  ...Array.from({ length: 2 }, (_, i) => ({ id: `D_PN_${i + 1}`, name: `Peanut Dish ${i + 1}`, veg_type: "veg", jain_friendly: true, allergens: ["peanuts"], price: 180 })),
];

const nodeResult = buildMenuCards({
  restaurant: { id: "R012", name: "Desi House 12", city: "Chennai", is_open: true },
  dishes: [...safeDishes, ...unsafeDishes],
});
const head = nodeResult.children[0];
const grid = nodeResult.children[1];
const renderedNames = grid.children.map((card) => {
  const m = card.innerHTML.match(/<h5 class="dish-name">([^<]+)<\/h5>/);
  return m ? m[1] : null;
});
console.log(JSON.stringify({
  headHtml: head.innerHTML,
  cardCount: grid.children.length,
  ravaCount: renderedNames.filter((n) => n === "Rava Upma").length,
  hasUnsafe: renderedNames.some((n) => /Chicken|Egg|Peanut/.test(n || "")),
}));
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout.strip())
    assert "10 safe of 25 dishes" in out["headHtml"]
    assert out["cardCount"] == 10
    assert out["ravaCount"] == 2
    assert out["hasUnsafe"] is False


def test_markdown_table_rendering_and_xss_escaping(web_client):
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    script = r"""
const fs = require("fs");
const src = fs.readFileSync("app/static/app.js", "utf8");
const escMatch = src.match(/function escapeHtml\(value\) \{[\s\S]*?\n  \}/);
const mdMatch = src.match(/function renderMarkdown\(raw\) \{[\s\S]*?\n  \}/);
if (!escMatch || !mdMatch) throw new Error("Markdown functions not found in app.js");
eval(escMatch[0] + "\n" + mdMatch[0]);

const md = [
  "| Dish | Price |",
  "|---|---|",
  "| **Idli** | ₹120 |",
  "| <script>alert(1)</script> | ₹150 |",
].join("\n");
const html = renderMarkdown(md);
console.log(html);
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True)
    html = proc.stdout
    assert "<table class=\"md-table\">" in html
    assert "<th>Dish</th>" in html
    assert "<th>Price</th>" in html
    assert "<strong>Idli</strong>" in html
    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_all_profile_switch_handlers_call_reset_session_view(web_client):
    js = web_client.get("/static/app.js").text
    assert "function resetSessionView()" in js
    # Quick Profile, Sign In, Sign Up, and Sign Out must all clear stale menu cards/chat/orders
    assert js.count("resetSessionView();") >= 4
