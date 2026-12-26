# Twiggy Genie

Full-stack AI food ordering concierge for the **India AI Open Challenge**, combining a FastAPI Commerce API, a remote Streamable HTTP MCP server, a Gemini streaming agent (`gemini-3.5-flash-lite`), an editorial web interface, deterministic backend safety guardrails, and an automated evaluation harness.

- **Live Application:** https://twiggy-genie-dp42.onrender.com/
- **MCP Endpoint:** https://twiggy-genie-mcp-nshf.onrender.com/mcp
- **GitHub Repository:** https://github.com/JEEVA424/twiggy-genie
- **Verified App Commit:** `4972685eaa42f9ecf8e117bffd01b699ba7deb1a`
- **Latest Docs Commit:** `f8db4fdc39dd9bcfb99ea666e4ba49958331f22b`

## Test Login & Evaluator Access
No pre-seeded demo account exists in the database (`app/seed.py` seeds only restaurants and dishes). Evaluators can access the app immediately in three supported ways:

1. **Quick Profile (recommended, no password required):**
   - Open https://twiggy-genie-dp42.onrender.com/ in a browser.
   - Click **Quick Profile** (top-right / welcome screen).
   - Choose a **diet** (`veg`, `jain`, `eggetarian`, or `nonveg`), **city** (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, or Pune), **budget** (e.g., `500`), and any **allergens** (e.g., `peanut`).
   - Submit to create a fresh, isolated user session powered by `POST /api/eval/token` (Bearer JWT stored only in `sessionStorage`).
2. **Sign Up (email + password):**
   - Choose **Sign Up** to create your own account (`POST /api/auth/signup`, password required; profile defaults to your chosen diet, allergens, city, and budget).
3. **Sign In:**
   - Return to an account you created using **Sign In** (`POST /api/auth/login`).
   - Switching profiles or logging in clears previous messages, menu cards, order cards, and polling state via `resetSessionView()`.

For automated or API/MCP evaluation, generate an isolated Bearer token directly:
```bash
curl -X POST https://twiggy-genie-dp42.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Chennai","budget":500}'
# Returns: {"token":"<bearer_jwt>"}
```

## Feature Status

| Feature | Status | Notes / Limitations |
|---|---|---|
| User profiles & dietary preferences | Implemented | Supports `veg`, `jain`, `eggetarian`, `nonveg`, allergens, city, and per-order budget via Quick Profile (`POST /api/eval/token`), Sign Up, and Sign In. |
| Restaurant discovery | Implemented | Filters by city, cuisine, veg flag, max price, min rating, and max ETA (`GET /api/restaurants` and MCP `search_restaurants`). |
| Menu retrieval | Implemented | Full 25-dish menus returned by API/MCP; frontend renders all safe dishes without an 8-card cap while keeping duplicate dish names with distinct IDs separate. |
| Vegetarian, Jain, egg & allergen filtering | Implemented | Enforced in three layers: backend guardrails (`app/guardrails.py`), Gemini pre-context filtering (`app/agent.py`), and fail-closed UI card filtering (`app/static/app.js`). |
| Budget & ₹2,000 reconfirmation enforcement | Implemented | Per-order budget enforced on add, preview, and place; totals `> ₹2,000` trigger explicit high-value reconfirmation rules. |
| Gemini conversational recommendations | Implemented | Uses `google-genai` (`gemini-3.5-flash-lite`) streaming over SSE (`POST /api/chat/stream`) with XSS-safe Markdown table rendering and bounded retry/backoff. |
| MCP tool integration | Implemented | 8 independently authenticated Streamable HTTP tools at `/mcp` (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`). |
| Cart management | Partially Implemented | Supports adding/incrementing (`POST /api/cart/items`), single-restaurant rule, and duplicate line consolidation in view/preview; **no item decrement/delete endpoint yet**. |
| Order preview & explicit confirmation | Implemented | Returns expiring, user-bound, cart-fingerprinted single-use confirmation ID; `place_order` is blocked whenever `confirm_order` is false. |
| Order tracking & cancellation | Partially Implemented | Works via API/MCP/UI with lifecycle cancellation rules; **order progression is simulated on poll** (one stage per 30 seconds). |
| Delivery ETA estimation | Partially Implemented | **Simulated** using straight-line Haversine distance (or 20-minute fallback when user coordinates are unset), not live maps/traffic. |
| Responsive web UI | Implemented | Desktop & mobile CSS layouts built with zero-build HTML/CSS/JS; 6 desktop screenshots included (mobile screenshot not yet captured). |
| Automated evaluation harness | Implemented | `eval/run_eval.py` runs intents from `data/intents.json` with `confirm_order=false`, tracking success, guardrails, tool calls, latency, and `usage_metadata`. |
| Rate limiting on public endpoints | Planned | Not yet added to `/api/eval/token` or `/api/chat/stream`. |
| Playwright browser CI tests | Planned | Live interactive browser click-through and mobile screenshot capture are not yet automated in CI. |

## AI Usage Log

### In-App AI Functionality
| Area | Model / Technology | What AI Handles | Deterministic Guardrail / Backend Control |
|---|---|---|---|
| Conversational concierge & recommendations | Google Gen AI SDK (`google-genai`), `gemini-3.5-flash-lite` | Interprets natural-language requests, chooses MCP tools, summarises restaurants/menus in Markdown tables, explains budget/unavailable-dish trade-offs | `POST /api/chat/stream` requires a valid Bearer JWT and caps steps (`AGENT_MAX_STEPS`) & timeout (`AGENT_TIMEOUT_SECONDS`). |
| MCP tool orchestration | Official Python MCP SDK (`mcp`, Streamable HTTP) | Calls the 8 exposed tools dynamically using the user's Bearer JWT | Every MCP tool independently authenticates via JWT; no tool accepts a `user_id` parameter. |
| Pre-context menu safety | `app/agent.py` + `app/guardrails.py` | Only receives safe dishes + `excluded_count` and lossless columnar compaction (`fields` + row arrays) | Unsafe dishes are stripped using `validate_dish_for_user()` **before** Gemini sees `get_menu` output; full original payloads remain in SSE `tool_result` for auditability. |
| Order placement & safety enforcement | Hard backend gate (`app/agent.py`, `app/commerce.py`) | Never trusted to enforce diet, allergen, budget, or confirmation rules on its own | `place_order` is blocked unless `confirm_order` is explicitly true and a valid, unexpired, single-use, cart-matched confirmation ID is supplied; diet, Jain, allergen, budget, and closed-restaurant checks run server-side. |
| Token & cost telemetry | Gemini `usage_metadata` | Real prompt/output token counts reported in SSE `done` events and `eval/reports/` | Cost estimates are reported as `Unavailable` unless explicit pricing rates are supplied (no invented token counts). |
| Transient API resilience | Bounded retry in `app/agent.py` | Retries only `429`, `503`, and temporary network errors (max 3 attempts, backoff + jitter, `Retry-After`) | Never retries after tokens or tool calls are emitted, preventing duplicate MCP tool execution. |

### AI-Assisted Development Note
AI coding assistance was used during development to help inspect code, draft implementation changes, write regression tests, and audit documentation. All claimed test counts, live API checks, Git-history secret checks, and screenshots are based on actual repository artifacts and executed verification commands.

## Features
- **Conversational Food Concierge:** Natural-language restaurant search and menu exploration streamed over Server-Sent Events (`POST /api/chat/stream`) with rendered Markdown tables and collapsible MCP tool traces.
- **Three-Layer Safety Filtering:** Authoritative backend checks (`app/guardrails.py`, `app/commerce.py`), pre-context filtering for Gemini (`app/agent.py`), and fail-closed frontend card filtering (`app/static/app.js`) across `veg`, `jain`, `eggetarian`, and `nonveg` diets plus singular/plural-normalised allergens.
- **8 Authenticated MCP Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` — each independently authenticated via Bearer JWT.
- **Budget & Confirmation Safety:** Per-order budget enforcement, `₹2,000` explicit reconfirmation rule, closed-restaurant blocking, single-restaurant cart rule, duplicate dish consolidation in cart/preview, and expiring user-bound single-use confirmation IDs.
- **Editorial Web UI:** Zero-build responsive HTML/CSS/JS frontend with profile switching (`resetSessionView()`), live cart, order preview countdown, and order lifecycle tracker.

## Screenshots

### 1. Editorial Welcome Screen & Active Diner Profile
![Twiggy Genie editorial welcome screen and active diner profile](docs/screenshots/Screenshot%202026-12-26%20194748.png)

### 2. Quick Profile & Dietary Setup Modal
![Quick Profile modal for diet, city, budget, and allergens](docs/screenshots/Screenshot%202026-12-26%20194718.png)

### 3. Restaurant Discovery & Safe Interactive Menu Cards
![Restaurant recommendations and Masala Junction 18 safe menu cards (18 safe of 25 dishes)](docs/screenshots/Screenshot%202026-12-26%20194903.png)

### 4. Expanded MCP Tool Activity Trace
![Expanded MCP tool activity showing search_restaurants and get_menu traces](docs/screenshots/Screenshot%202026-12-26%20194932.png)

### 5. Live Cart, Order Preview & Explicit Confirmation
![Order preview with live countdown timer and Confirm & Place Order button](docs/screenshots/Screenshot%202026-12-26%20195015.png)

### 6. Live Cart State with Cancelled Preview (No Order Placed)
![Cart preserved after cancelling order preview without placing an order](docs/screenshots/Screenshot%202026-12-26%20195025.png)

> *Note: 6 genuine desktop screenshots are included above. A dedicated mobile viewport (`390×844`) screenshot has not been captured yet.*

## Architecture
```mermaid
flowchart TD
  U[Browser User] -->|HTTP + SSE| W[Editorial Web UI<br/>app/static/]
  W -->|POST /api/chat/stream + Bearer JWT| A[FastAPI API<br/>app/main.py]
  A --> G[Gemini Agent<br/>app/agent.py]
  G -->|google-genai SDK| LLM[Gemini<br/>gemini-3.5-flash-lite]
  G -->|Streamable HTTP + Bearer JWT| M[MCP Server<br/>app/mcp_server.py :8001/mcp]
  EXT[MCP Inspector / External Client] -->|Bearer JWT| M
  A --> C[Commerce Services<br/>app/commerce.py]
  M --> C
  C --> GR[Safety Guardrails<br/>app/guardrails.py]
  C --> D[(SQLite local / PostgreSQL on Render)]
```
See [ARCHITECTURE.md](ARCHITECTURE.md) for the full architecture diagram, data model (`app/models.py`), and design trade-offs, and [docs/SUBMISSION.md](docs/SUBMISSION.md) for the complete submission report.

## Tech Stack
- **Backend:** Python `>=3.11` (verified on `3.12.10`), FastAPI, Uvicorn, SQLAlchemy 2.0, Pydantic v2, `psycopg[binary]`, `python-jose`, `passlib[bcrypt]`
- **AI & Protocol:** Google Gen AI SDK (`google-genai`, `gemini-3.5-flash-lite`), official Python MCP SDK (`mcp`, Streamable HTTP)
- **Frontend:** Vanilla HTML5, CSS3, ES6+ JavaScript (`fetch` + `ReadableStream` SSE, XSS-safe Markdown table renderer)
- **Database:** SQLite (local) / Managed PostgreSQL (Render)
- **Testing & Eval:** `pytest`, `httpx`, Node.js (runs production JS checks), custom `eval/run_eval.py` harness

## Dataset
Official challenge dataset v1 in `data/`:
- **120** restaurants across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune (`R001` … `R120`)
- **3,000** dishes (`D0001` … `D3000`, `768` `jain_friendly=true`)
- **40** sample evaluation intents (`data/intents.json`)

## Local Installation & Running
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Copy `.env.example` to `.env` and fill in your values (never commit `.env` or real keys). All configuration variables in `.env.example`:
- `ENV`, `DATABASE_URL`, `JWT_SECRET`, `TOKEN_TTL_MINUTES`, `CONFIRMATION_TTL_SECONDS`
- `GEMINI_API_KEY`, `GEMINI_MODEL`
- `MCP_SERVER_URL`, `MCP_HOST`, `MCP_PORT`, `MCP_ALLOWED_HOSTS`, `MCP_ALLOWED_ORIGINS`
- `AGENT_MAX_STEPS`, `AGENT_TIMEOUT_SECONDS`

Start both servers in separate terminals:
```bash
# Terminal 1 — FastAPI API + Web UI (http://localhost:8000)
uvicorn app.main:app --reload --port 8000

# Terminal 2 — Streamable HTTP MCP Server (http://localhost:8001/mcp)
python -m app.mcp_server
```

Swagger UI: `http://localhost:8000/docs` · Health check: `http://localhost:8000/health`

## Testing & Evaluation
```bash
# Complete automated test suite (81 tests)
pytest -v

# Safe evaluation harness (always sends confirm_order=false)
python -m eval.run_eval --dry-run --limit 25
python -m eval.run_eval --limit 25 --delay 8
```

### Verified Results
- **Automated tests:** **`81 passed`** (`git diff --check` clean).
- **Live production API & security checks:** **`17/17 passed`** (including live Gemini + MCP SSE streaming with 0 unsafe dishes leaked on `R012`).
- **Evaluation harness (25 intents across 3 runs):** **25/25 (100.0%)** effective task success, **0 guardrail violations**, **0 real orders placed** (`eval_20261226T065950Z`, `eval_20261226T072330Z`, `eval_20261226T073623Z`).
- **Token optimization (3-intent smoke tests):** `-53.1%` input tokens (`88,784 → 41,628`), `-47.3%` p50 latency (`29.14s → 15.35s`).

## Render Production Deployment
Two Web Services sharing one managed PostgreSQL instance (`ENV=production` enforces strong `JWT_SECRET`, `postgres://`/`postgresql://` URLs normalize to `postgresql+psycopg://`, and MCP keeps DNS-rebinding protection enabled):
- **MCP Service:** Build `pip install -e .` · Start `python -m app.mcp_server`
- **FastAPI Web Service:** Build `pip install -e .` · Start `uvicorn app.main:app --host 0.0.0.0 --port $PORT` · Health check `/health`

## Known Limitations
- Cart supports adding/incrementing via `POST /api/cart/items`; no item decrement/delete endpoint yet.
- Travel ETA uses Haversine distance (or 20-min fallback) rather than live maps.
- Order lifecycle progression is simulated on poll (30-second intervals).
- Render free tier experiences cold-start delay after idle.
- Interactive live browser click-through and live order tracking/cancellation were not executed in the automated verification pass.

## Future Improvements
- Cart item decrement/delete endpoints and UI controls.
- Rate limiting on public `/api/eval/token` and `/api/chat/stream`.
- Live delivery ETA integration and Playwright CI browser tests.
- Single uninterrupted 40-intent evaluation job in CI.

## Documentation
- [docs/SUBMISSION.md](docs/SUBMISSION.md) — Complete India AI Open Challenge submission report
- [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) — 3-min & 5-min demo scripts, judge Q&A, screenshot checklist
- [ARCHITECTURE.md](ARCHITECTURE.md) — Detailed technical architecture
