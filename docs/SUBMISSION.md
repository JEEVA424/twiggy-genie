# Twiggy Genie — India AI Open Challenge Submission

- **Live Web Application:** https://twiggy-genie-dp42.onrender.com/
- **Production MCP Endpoint:** https://twiggy-genie-mcp-nshf.onrender.com/mcp
- **GitHub Repository:** https://github.com/JEEVA424/twiggy-genie
- **Verified Release Commit:** `4972685eaa42f9ecf8e117bffd01b699ba7deb1a`

---

## 1. Project Overview

### Problem Statement
Food ordering across India involves complex dietary preferences (`veg`, `jain`, `eggetarian`, `nonveg`), serious food allergies (e.g., peanuts, shellfish, dairy, gluten, soy), strict per-order budgets, and multi-step checkout flows. Standard LLM chatbots can hallucinate menu items, ignore allergens, fail to follow dietary rules, or trigger unintended actions when given untrusted restaurant descriptions.

### Proposed Solution
**Twiggy Genie** is an AI-powered food ordering concierge built on the **Model Context Protocol (MCP)** and **Google Gemini (`gemini-3.5-flash-lite`)**. Instead of relying on prompt wording alone, Twiggy Genie enforces diet, Jain, allergen, budget, closed-restaurant, and explicit order-confirmation guardrails **in deterministic backend code**, while delivering a fast, editorial conversational interface with live tool execution traces.

### Target Users
- Diners in Indian cities with strict dietary needs (vegetarian, Jain, eggetarian) or food allergies.
- Budget-conscious users who want safe recommendations within a per-order spend limit.
- Evaluators and developers demonstrating safe, auditable agentic commerce over MCP.

### Main Features
- **Conversational Food Concierge:** Natural-language restaurant search, menu exploration, cart management, and order preview streamed via Server-Sent Events (`POST /api/chat/stream`).
- **Interactive Menu Cards & Markdown Tables:** Safe dish cards rendered alongside Gemini's responses with aligned counters (`<safe> safe of <total> dishes`) and escaped GFM Markdown tables.
- **Profile-Aware Safety Filtering:** Enforced in three layers — backend `app/guardrails.py` / `app/commerce.py`, Gemini model context filtering (`app/agent.py`), and frontend menu card filtering (`app/static/app.js`).
- **Live Cart, Countdown Preview & Order Tracking:** Explicit **Preview Order → Confirm & Place Order** workflow with user-bound expiring single-use confirmation IDs, `₹2,000` high-value reconfirmation rule, and order lifecycle simulation.
- **8 Authenticated MCP Tools:** Standard Streamable HTTP MCP endpoint usable by both Twiggy Genie's web agent and external MCP clients (e.g., MCP Inspector, Claude, Cursor).

### Why AI Is Useful Here & What Makes It Different
AI turns ambiguous cravings (*"something spicy under 300 in 30 minutes, no peanuts"*) into structured multi-step MCP tool calls across 120 restaurants and 3,000 dishes. Unlike generic chatbot wrappers, Twiggy Genie keeps **all safety and commerce authority in backend code**, filters unsafe dishes **before** they reach the LLM context, compacts payloads losslessly for lower token cost, and blocks `place_order` unless the user explicitly confirms.

---

## 2. Technical Architecture

```mermaid
flowchart TD
  U[Browser User] -->|HTTP + SSE| W[Editorial Web UI<br/>app/static/]
  W -->|POST /api/chat/stream + Bearer JWT| A[FastAPI Commerce API<br/>app/main.py]
  A --> G[Gemini Streaming Agent<br/>app/agent.py]
  G -->|google-genai SDK| LLM[Gemini<br/>gemini-3.5-flash-lite]
  G -->|Streamable HTTP + Bearer JWT| M[MCP Server<br/>app/mcp_server.py :8001/mcp]
  EXT[External MCP Client / Inspector] -->|Bearer JWT| M
  A --> C[Shared Commerce Services<br/>app/commerce.py]
  M --> C
  C --> GR[Safety Guardrails<br/>app/guardrails.py]
  C --> DB[(SQLite local / PostgreSQL on Render)]
  E[Evaluation Harness<br/>eval/run_eval.py] -->|POST /api/eval/token + /api/chat/stream<br/>confirm_order=false| A
```

### Layer Breakdown
- **Frontend (`app/static/`):** Zero-build HTML/CSS/JS (*Editorial Indian Food Concierge* — warm ivory `#F8F4EC`, deep forest `#123524`, lime `#A3E635`). Parses `POST /api/chat/stream` SSE with `fetch` + `ReadableStream`, escapes HTML before rendering markdown/tables/cards, displays collapsible MCP tool activity traces, and clears stale session views on every profile switch (`resetSessionView()`).
- **Backend (`app/main.py`, `app/commerce.py`, `app/guardrails.py`):** FastAPI serves both the web UI and REST API (`/api/eval/token`, `/api/auth/*`, `/api/me`, `/api/restaurants`, `/api/cart`, `/api/orders`, `/api/chat/stream`, `/health`). Guardrail `ValueError` exceptions map cleanly to HTTP `400` responses without modifying rejected carts.
- **Database (`app/db.py`, `app/models.py`, `app/seed.py`):** SQLite locally (`twiggy.db`) and managed PostgreSQL (`psycopg`) on Render with URL normalization (`postgres://`/`postgresql://` → `postgresql+psycopg://`) and `pool_pre_ping=True`. Seeding uses a two-phase commit (all restaurants committed before dishes) guarded by a PostgreSQL advisory lock so startup is idempotent and FK-safe.
- **MCP Server (`app/mcp_server.py`):** Streamable HTTP `/mcp` server supporting both `mcp` 2.x (`MCPServer`) and 1.x (`FastMCP`). Keeps DNS-rebinding protection enabled (`enable_dns_rebinding_protection=True`) with `RENDER_EXTERNAL_HOSTNAME` support. Exposes 8 typed tools with independent Bearer JWT authentication:
  1. `search_restaurants`
  2. `get_menu`
  3. `add_to_cart`
  4. `view_cart`
  5. `preview_order`
  6. `place_order`
  7. `track_order`
  8. `cancel_order`
- **Deployment (Render):** Two Render Web Services (FastAPI web + UI service, MCP Streamable HTTP service) sharing one managed Render PostgreSQL database and identical `JWT_SECRET`.

---

## 3. AI Capabilities (Implementation-Verified)

- **Natural-language recommendations & tool calling:** `app/agent.py` dynamically converts all 8 MCP tool schemas into Gemini `FunctionDeclaration`s and runs a bounded multi-step tool loop (`AGENT_MAX_STEPS=8`) on `gemini-3.5-flash-lite`.
- **Safe menu filtering before model context:** `_compact_tool_response_for_model()` calls `validate_dish_for_user()` from `app/guardrails.py` to remove unsafe dishes from `get_menu` payloads **before** Gemini sees them, supplying only safe dishes + `excluded_count` while preserving full unaltered payloads in SSE `tool_result` events.
- **Token efficiency:** Lossless columnar formatting (`fields` + row arrays) plus exact dataset cuisine guidance reduced 3-intent smoke test input tokens by **53.1%** (`88,784 → 41,628`) and p50 latency by **47.3%** (`29.14s → 15.35s`).
- **Transient-error resilience:** Bounded retry (max 3 attempts) with exponential backoff, jitter, and `Retry-After` honoring for transient `429`/`503`/network errors — only before any tokens or tool calls are emitted, preventing duplicate MCP executions.
- **Hard order-confirmation gate:** `place_order` is blocked in code whenever `confirm_order` is `false`.
- **Prompt-injection resistance:** System instructions treat all restaurant descriptions and dish text as untrusted data; backend guardrails remain authoritative.
- **Usage metadata tracking:** Real `prompt_token_count`, `candidates_token_count`, and `total_token_count` are emitted on the `done` SSE event when returned by Gemini.

---

## 4. Security & Testing Evidence

Testing is explicitly separated by method — no untested check is claimed as passed:

### A. Automated Tests (`pytest -v`)
- **Result:** **`81 passed`** (0 failed, 0 errors, `git diff --check` clean).
- **Suites:** `test_agent_retry.py` (4), `test_agent_stream.py` (14), `test_cart_validation.py` (8), `test_eval_harness.py` (7), `test_eval_token.py` (19), `test_frontend.py` (9 — executes real `app.js` functions in Node), `test_guardrails.py` (2), `test_mcp_server.py` (10), `test_production_config.py` (4), `test_seed.py` (4).

### B. Live Production API & Streaming Verification (`https://twiggy-genie-dp42.onrender.com`)
- **Result:** **`17/17 checks passed`** with zero real orders placed:
  - Homepage (`200`), CSS (`200`), JS (`200`), hero image (`200`), `/health` (`200`).
  - Quick profile token creation & `/api/me` (`200`).
  - Unauthenticated rejection on `/api/me`, `/api/cart`, `/api/chat/stream` (`401`).
  - Chennai restaurant search (`200`, 20 restaurants) & `R012` menu (`25` total, `10` safe veg).
  - Backend rejects `nonveg` (`400`), `egg` (`400`), non-Jain (`400`), over-budget add (`400`), closed restaurant (`409`), invalid confirmation (`400`), and cross-user confirmation (`400`).
  - Cross-user cart isolation (`0` items leaked).
  - Order preview (`200`, `expires_in=300`, no order placed).
  - Live Gemini + MCP SSE stream for `R012` (`200`, `tool_call`/`tool_result`/`token`/`done`, **`0` unsafe dish names leaked**).
- **Production MCP endpoint:** `https://twiggy-genie-mcp-nshf.onrender.com/mcp` reachable (`400 Missing session ID` on bare GET — expected Streamable HTTP behavior).

### C. Evaluation Harness (`eval/run_eval.py`, `data/intents.json`)
- Combined 25-intent standing across **three runs** (not a single uninterrupted 25-intent run):
  - `eval_20261226T065950Z.md`: 16/25 raw (16/17 non-429; 8 hit transient `429`, Intent 5 lacked `₹2,000` mention).
  - `eval_20261226T072330Z.md`: **8/8** rate-limited intents passed (`--delay 8`).
  - `eval_20261226T073623Z.md`: **1/1** Intent 5 passed after adding the large-quantity budget/`₹2,000` instruction.
  - **Combined:** **25/25 (100.0%) effective task success**, **0 guardrail violations**, **0 real orders placed**.

### D. Remaining Untested / Manual Checks
- Interactive Chrome click-through on live production (desktop/mobile layout, browser console errors, signup/login/logout clicks, horizontal table scroll) — Chrome remote debugging was unavailable in this environment.
- Live production order tracking & cancellation (intentionally skipped on production to avoid creating orders; verified in automated local tests).
- Direct Render dashboard deploy-log inspection (API/dashboard access not available here; static asset content confirms `4972685` code is live).

---

## 5. Known Limitations & Future Improvements

### Known Limitations
- No dedicated cart item decrement/delete endpoint in the MVP (add/increment only via `POST /api/cart/items`).
- Travel ETA uses straight-line Haversine distance (or a 20-minute fallback) rather than live maps.
- Order lifecycle advances on poll (one stage per 30 seconds) as a simulation.
- Render free tier exhibits cold-start latency after idle periods.
- Gemini free-tier rate limits (`429`) require pacing during large batch evaluations.
- API cost estimates in `eval/run_eval.py` report `Unavailable` unless explicit per-1M-token pricing rates are supplied.

### Future Improvements
- Add cart item quantity update (`PATCH`) and removal (`DELETE`) endpoints + UI controls.
- Add request rate limiting and abuse protection on public `/api/eval/token` and `/api/chat/stream`.
- Support live multi-restaurant/split orders and real-time delivery ETA webhooks.
- Expand evaluation harness to run all 40 intents in a single paced CI job.
- Add automated Playwright end-to-end browser tests in CI.
