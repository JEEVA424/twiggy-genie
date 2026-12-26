# Architecture

```mermaid
flowchart TD
  U[Browser User] -->|HTTP + SSE :8000| W[Editorial Web UI<br/>app/static/]
  W -->|POST /api/chat/stream<br/>Bearer JWT| A[FastAPI API :8000<br/>app/main.py]
  A --> G[Gemini Agent<br/>app/agent.py]
  G -->|google-genai SDK| LLM[Gemini<br/>gemini-3.5-flash-lite]
  G -->|Streamable HTTP + Bearer JWT| M[MCP Server :8001/mcp<br/>app/mcp_server.py]
  EXT[MCP Inspector / External Client] -->|Bearer JWT| M
  A --> C[Commerce Domain Services<br/>app/commerce.py]
  M --> C
  C --> GR[Safety Guardrails<br/>app/guardrails.py]
  C --> D[(SQLite local / PostgreSQL prod)]
  E[Eval Harness<br/>eval/run_eval.py] -->|POST /api/eval/token + /api/chat/stream<br/>confirm_order=false| A
```

## Components

### 1. FastAPI Commerce API (`app/main.py`, `:8000`)
- Serves the web UI directly (`GET /` → `app/static/index.html`, static assets at `/static`).
- Exposes authentication (`/api/eval/token`, `/api/auth/signup`, `/api/auth/login`, `/api/me`), catalogue (`/api/restaurants`, `/api/restaurants/{id}/menu`), cart (`/api/cart`, `/api/cart/items`), and order lifecycle endpoints (`/api/orders/preview`, `/api/orders`, `/api/orders/{id}`, `/api/orders/{id}/cancel`).
- Hosts `POST /api/chat/stream`, returning Server-Sent Events (`text/event-stream`) authenticated via `get_current_user` and forwarding the user's Bearer JWT to the agent.

### 2. Shared Commerce & Guardrails (`app/commerce.py`, `app/guardrails.py`)
- Single source of truth used by both REST routes and MCP tools — no duplicate business logic.
- `validate_dish_for_user()` enforces `veg`, `jain`, `eggetarian`, and `nonveg` rules plus singular/plural-normalised allergen checks.
- `enforce_budget()` enforces the user's per-order budget and the `₹2,000` high-value explicit reconfirmation rule.
- Narrow wrappers (`_validate_dish`, `_enforce_budget`) translate guardrail `ValueError` exceptions into HTTP `400` responses with descriptive messages without catching unexpected server errors.
- `cart_view()` consolidates duplicate dataset dish entries matching `(restaurant_id, dish_name, unit_price)` into one cart line with summed quantity and `line_total`, while `place()` re-validates every underlying `CartItem` row before checkout.

### 3. Streamable HTTP MCP Server (`app/mcp_server.py`, `:8001/mcp`)
- Built with the official Python MCP SDK (supporting both `mcp` 2.x `MCPServer` and 1.x `FastMCP`).
- Exposes all 8 typed tools with Pydantic output schemas: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- Independently authenticates every tool call from the `Authorization: Bearer <token>` header; no tool accepts a `user_id` parameter.
- Logs safe auth diagnostics (header presence, scheme, JWT segment count, error type) without ever logging tokens or secrets.

### 4. Gemini Streaming Agent (`app/agent.py`)
- Connects to the MCP server configured by `MCP_SERVER_URL` (default `http://localhost:8001/mcp`) over Streamable HTTP using the authenticated user's Bearer token and dynamically exposes all 8 MCP tools to `gemini-3.5-flash-lite` via `google-genai`.
- Emits structured SSE events: `token`, `tool_call`, `tool_result`, `cart_updated`, `preview_ready`, `error`, and `done` (with real Gemini `usage_metadata`).
- Uses lossless columnar compaction (`fields` + row arrays) for `search_restaurants` and `get_menu` responses sent to Gemini only, preserving every restaurant, dish ID (including duplicate-looking dishes), and safety field while leaving full dict payloads untouched in SSE `tool_result` events.
- Implements bounded retry (max 3 attempts) with exponential backoff, jitter, and `Retry-After` handling for transient `429`, `503`, and temporary network errors — only retrying when no tokens or tool calls have been emitted yet so MCP tools are never replayed.
- Enforces a hard backend confirmation gate blocking `place_order` whenever `confirm_order` is false.

### 5. Web Interface (`app/static/`)
- Lightweight zero-build HTML/CSS/JS frontend (*Editorial Indian Food Concierge*): `index.html`, `styles.css`, `app.js`, `mark.svg`, `favicon.svg`, and local editorial images under `app/static/images/`.
- Parses `POST /api/chat/stream` SSE frames with `fetch` + `ReadableStream`.
- Escapes all untrusted text before rendering markdown, tool traces, and inline restaurant/dish cards.
- Stores only the session Bearer JWT in `sessionStorage`; `GEMINI_API_KEY` stays strictly server-side.
- Keeps preview confirmation explicit (`Confirm & Place Order` with live expiry countdown) and provides order tracking timeline + cancellation.

### 6. Data Model (`app/models.py`, `app/db.py`)
- `User` owns carts, confirmations, and orders; all queries are scoped by the verified token's user ID.
- `Restaurant` (`R001` … `R120`) and `Dish` (`D0001` … `D3000`) preserve official dataset IDs.
- `Cart` / `CartItem` enforce a single restaurant per order on preview.
- `Confirmation` is user-bound, cart-snapshot-fingerprinted, time-limited (`CONFIRMATION_TTL_SECONDS`, default 300s), and single-use.
- `Order` stores an immutable item snapshot and simulates lifecycle progression (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) at 30-second intervals when tracked.

### 7. Evaluation Harness (`eval/run_eval.py`)
- Executes intents from `data/intents.json` (40 intents preserved unchanged) with a fresh isolated user per intent and `confirm_order=false`.
- Checks both tool results and the `orders` table to confirm zero real orders are placed.
- Measures task success rate, guardrail violations, MCP tool call counts, latency (mean/p50/p95/TTFT), real Gemini token usage, and optional cost estimate (reported as `Unavailable` unless explicit rates are provided).
- Redacts JWTs, Bearer headers, and API keys before printing or writing JSON/Markdown reports to `eval/reports/`.

## Trade-offs & Limitations
- SQLite is used for zero-setup local evaluation; managed PostgreSQL (`psycopg` driver) is supported and recommended for Render/production (`postgres://` and `postgresql://` URLs are automatically normalized to `postgresql+psycopg://` with `pool_pre_ping=True`).
- When `ENV=production`, startup refuses missing, default, placeholder, or short (`< 16` char) `JWT_SECRET` values.
- MCP transport security keeps `enable_dns_rebinding_protection=True` in both local and Render deployments, automatically allowing `RENDER_EXTERNAL_HOSTNAME` (and any `MCP_ALLOWED_HOSTS` / `MCP_ALLOWED_ORIGINS`) alongside loopback hosts.
- Travel ETA uses straight-line Haversine distance (or a 20-minute fallback when user coordinates are unset) rather than a live maps API.
- Order lifecycle progression is simulated on poll (one stage per 30 seconds).
- The 25/25 effective evaluation standing was achieved across three runs (`eval_20261226T065950Z`, `eval_20261226T072330Z`, and `eval_20261226T073623Z`) due to transient Gemini API `429` limits during the first unpaced run.
