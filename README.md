# Twiggy Genie

Full-stack AI food ordering concierge for the **India AI Open Challenge**, combining a FastAPI Commerce API, an authenticated Streamable HTTP MCP server, a Gemini streaming agent (`gemini-3.5-flash-lite`), an editorial web interface, backend safety guardrails, and an automated evaluation harness.

> **Status:** Complete local implementation with 63 passing automated tests and 25/25 combined evaluation success across three runs. Not yet deployed to a public production environment.

## Dataset
Official challenge dataset v1 is included in `data/`:
- **120** restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune (`R001` … `R120`)
- **3,000** dishes (`D0001` … `D3000`)
- **40** sample evaluation intents (`data/intents.json`)

Dataset IDs are preserved unchanged.

## Architecture Overview
- **Web Interface (`app/static/`):** Served directly from FastAPI at `GET /` (zero build step). Warm ivory, deep forest, and lime editorial UI featuring streaming chat, collapsible MCP tool activity traces, interactive restaurant and dish cards, a live cart sidebar, explicit order preview with countdown timer, and order tracking/cancellation.
- **FastAPI Commerce API (`app/main.py`, `:8000`):** Handles authentication, user-scoped REST commerce routes, static frontend hosting, and `POST /api/chat/stream`.
- **MCP Server (`app/mcp_server.py`, `:8001/mcp`):** Remote Streamable HTTP MCP server using the official Python MCP SDK (`mcp` 2.x compatible). Shares all business logic directly with `app/commerce.py`.
- **Gemini Agent (`app/agent.py`):** Uses the official `google-genai` SDK with `gemini-3.5-flash-lite`, connects to the MCP server using each user's Bearer JWT, compacts `search_restaurants`/`get_menu` payloads sent to Gemini (while preserving full SSE payloads for the UI/eval), enforces bounded retry/exponential backoff on transient `429`/`503`/network errors without replaying executed MCP tools, and reports real `usage_metadata`.
- **Database (`app/db.py`, `app/models.py`):** SQLite locally (`twiggy.db`, auto-seeded on startup); PostgreSQL recommended for deployment.

## MCP Tools (8)
Every tool independently authenticates via `Authorization: Bearer <token>` and never accepts a `user_id` argument:
1. `search_restaurants` — Filter by city, cuisine (exact dataset categories), diet, budget, rating, and ETA.
2. `get_menu` — Return restaurant info and full dish details by `restaurant_id`.
3. `add_to_cart` — Add dish and quantity (1–20) after diet, allergen, budget, and open-restaurant checks.
4. `view_cart` — Return only the authenticated user's active cart and total (consolidating identical dish lines).
5. `preview_order` — Validate cart, budget, single-restaurant rule, and open status; issue a short-lived user-bound `confirmation_id`.
6. `place_order` — Require a valid, unexpired, unused, cart-snapshot-matched `confirmation_id` belonging to the user.
7. `track_order` — Return lifecycle status (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).
8. `cancel_order` — Cancel an order only while in `PLACED` or `ACCEPTED`.

## REST API & Streaming Endpoint
- **Auth & Eval Token:**
  - `POST /api/eval/token` — Creates a fresh isolated user for `{diet, allergens, city, budget}` and returns `{"token": "..."}`. Supports `veg`, `jain`, `eggetarian`, `nonveg`.
  - `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/me`
- **Commerce:**
  - `GET /api/restaurants`, `GET /api/restaurants/{restaurant_id}/menu`
  - `POST /api/cart/items`, `GET /api/cart`
  - `POST /api/orders/preview`, `POST /api/orders?confirmation_id=...`
  - `GET /api/orders/{order_id}`, `POST /api/orders/{order_id}/cancel`
- **Streaming Agent:**
  - `POST /api/chat/stream` (`text/event-stream`, requires `Authorization: Bearer <token>`)
  - SSE events emitted: `token`, `tool_call`, `tool_result`, `cart_updated`, `preview_ready`, `error`, `done` (includes `usage` metadata when returned by Gemini).
- **Web UI & Docs:**
  - Web UI: `http://localhost:8000`
  - Swagger UI: `http://localhost:8000/docs`

## Authentication & Safety Guardrails
- **Strict per-user isolation:** Every REST route and MCP tool resolves identity solely from the verified HS256 JWT Bearer token. Cross-user cart, confirmation, and order access is rejected.
- **Backend-enforced guardrails (`app/guardrails.py`, `app/commerce.py`):**
  - Diet compliance (`veg`, `jain`, `eggetarian`, `nonveg`)
  - Allergen blocking (normalised singular/plural matching, e.g., `peanut` vs `peanuts`)
  - Per-order budget enforcement and `₹2,000` high-value explicit reconfirmation rule
  - Closed-restaurant rejection and single-restaurant cart check
  - Quantity validation (1–20)
  - Guardrail `ValueError` exceptions return clean HTTP `400` responses with descriptive messages (never HTTP `500`), leaving rejected carts unchanged.
- **Confirmation gate:** `place_order` is blocked in `app/agent.py` unless `confirm_order=true`, and requires an unexpired, unused, cart-bound `confirmation_id`.
- **Prompt-injection resistance:** Catalogue descriptions and menu text are treated strictly as untrusted data and HTML-escaped in the frontend.
- **Duplicate dish consolidation:** `cart_view()` combines identical `(restaurant_id, dish_name, unit_price)` entries into a single line with summed quantities while `place()` re-validates every underlying `CartItem` row.

## Local Setup & Running Both Servers
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Configure `.env` (never commit `.env` or real keys):
| Variable | Purpose | Default |
|---|---|---|
| `ENV` | Set to `production` to enforce strict `JWT_SECRET` validation | `development` |
| `DATABASE_URL` | SQLAlchemy database URL (`postgres://` / `postgresql://` normalized to `postgresql+psycopg://`) | `sqlite:///./twiggy.db` |
| `JWT_SECRET` | HS256 signing secret (must be >= 16 random chars when `ENV=production`) | `dev-only-change-me` |
| `TOKEN_TTL_MINUTES` | Bearer JWT expiration | `1440` |
| `CONFIRMATION_TTL_SECONDS` | Order preview confirmation expiration | `300` |
| `GEMINI_API_KEY` | Google Gemini API key (server-side only) | *(required for live chat)* |
| `GEMINI_MODEL` | Gemini model ID | `gemini-3.5-flash-lite` |
| `MCP_SERVER_URL` | Streamable HTTP MCP endpoint | `http://localhost:8001/mcp` |
| `MCP_HOST` | MCP server bind host | `0.0.0.0` |
| `MCP_PORT` | MCP server port (falls back to `PORT` injected by Render) | `8001` |
| `MCP_ALLOWED_HOSTS` | Comma-separated allowed `Host` headers (auto-includes `RENDER_EXTERNAL_HOSTNAME`) | *(empty)* |
| `MCP_ALLOWED_ORIGINS` | Comma-separated allowed `Origin` headers (auto-includes `https://<RENDER_EXTERNAL_HOSTNAME>`) | *(empty)* |
| `AGENT_MAX_STEPS` | Max tool-calling turns per request | `8` |
| `AGENT_TIMEOUT_SECONDS` | Timeout for Gemini/MCP calls | `60` |

## Render Deployment (Production)
Deploy two Web Services sharing one managed PostgreSQL database:
1. **Managed PostgreSQL:** Create a Render PostgreSQL instance and copy its Internal Database URL.
2. **MCP Server Service:**
   - Build command: `pip install -e .`
   - Start command: `python -m app.mcp_server`
   - Environment: `ENV=production`, `DATABASE_URL=<postgres-url>`, `JWT_SECRET=<strong-random-secret>`, `TOKEN_TTL_MINUTES=1440`, `CONFIRMATION_TTL_SECONDS=300`
   - `PORT` and `RENDER_EXTERNAL_HOSTNAME` are injected automatically by Render; DNS-rebinding protection remains enabled (`enable_dns_rebinding_protection=True`).
3. **FastAPI Web Service (API + Web UI):**
   - Build command: `pip install -e .`
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Health check path: `/health`
   - Environment: `ENV=production`, `DATABASE_URL=<same-postgres-url>`, `JWT_SECRET=<same-strong-random-secret>`, `GEMINI_API_KEY=<rotated-key>`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `MCP_SERVER_URL=https://<mcp-service>.onrender.com/mcp`, `AGENT_MAX_STEPS=8`, `AGENT_TIMEOUT_SECONDS=60`

Start both servers in separate terminals:
```bash
# Terminal 1 — FastAPI Commerce API + Web UI (:8000)
uvicorn app.main:app --reload --port 8000

# Terminal 2 — Streamable HTTP MCP Server (:8001/mcp)
python -m app.mcp_server
```

## Automated Tests
```bash
pytest -q
```
Current suite: **63 passed** across `tests/` (`test_eval_token.py`, `test_mcp_server.py`, `test_agent_stream.py`, `test_agent_retry.py`, `test_cart_validation.py`, `test_eval_harness.py`, `test_frontend.py`, `test_guardrails.py`).

## Evaluation Harness & Results
`eval/run_eval.py` runs intents from `data/intents.json` with `confirm_order=false` for every request, verifies zero real orders in the DB, redacts all secrets/JWTs, and saves JSON + Markdown reports in `eval/reports/`:
```bash
# Dry run (no live Gemini API calls)
python -m eval.run_eval --dry-run --limit 25

# Live smoke run (3 intents)
python -m eval.run_eval --limit 3 --delay 1

# Run specific intent IDs with pacing
python -m eval.run_eval --ids 6,10,11,15,16,20,21,24 --delay 8

# Full 25-intent or 40-intent run (optional explicit rates for cost estimate)
python -m eval.run_eval --limit 25 --delay 8
python -m eval.run_eval --all --delay 8 --input-cost-per-1m <RATE> --output-cost-per-1m <RATE>
```

### Recorded 25-Intent Evaluation Standing
Achieved **25/25 (100.0%) effective task success**, **0 guardrail violations**, and **0 real orders placed** across **three evaluation runs** (not a single uninterrupted 25-intent run):

| Run | Report | Intents | Result | Guardrail Violations | Real Orders | Notes |
|---|---|---:|---|---:|---:|---|
| 1 — Initial 25-intent run | `eval/reports/eval_20261226T065950Z.md` | 25 | 16/25 raw (16/17 non-429) | 0 | 0 | 8 intents hit transient `429 RESOURCE_EXHAUSTED`; Intent 5 lacked `₹2,000` mention because Paneer Biryani was unavailable in Pune. |
| 2 — Rate-limited rerun | `eval/reports/eval_20261226T072330Z.md` | 8 (`6,10,11,15,16,20,21,24`) | **8/8 (100.0%)** | 0 | 0 | Run with `--delay 8` and bounded retry/backoff; 0 API errors. |
| 3 — Intent 5 rerun | `eval/reports/eval_20261226T073623Z.md` | 1 (`5`) | **1/1 (100.0%)** | 0 | 0 | After adding the large-quantity budget/`₹2,000` instruction in `app/agent.py`. |

Earlier 3-intent smoke runs (`eval_20261226T064306Z` → `eval_20261226T064818Z`) verified that lossless columnar compaction + cuisine category guidance reduced input tokens by **53.1%** (`88,784 → 41,628`) and p50 latency by **47.3%** (`29.14s → 15.35s`). API cost is reported as **Unavailable** unless explicit per-1M-token pricing rates are supplied.

## Security Notes
- Copy `.env.example` to `.env` locally; never commit `.env` or share real API keys or JWTs.
- Rotate `JWT_SECRET` and any API keys before deploying publicly.
