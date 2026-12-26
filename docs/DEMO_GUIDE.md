# Twiggy Genie — Demo Guide & Presentation Pack

## 1. Recommended Demo Sequence (No Real Orders Needed)
1. **Open live app:** https://twiggy-genie-dp42.onrender.com/ (hard-refresh with `Ctrl+Shift+R`).
2. **Create a safe profile:** Click **Edit profile → Quick Profile** → `veg`, `Chennai`, `500`, allergen `peanut` → **Start Session**.
3. **Ask Genie for restaurants & a menu:** Click the starter prompt or type *"Show me the menu for Desi House 12 (R012)."*
4. **Highlight dual safety & transparency:**
   - Show the **streaming chat response** rendering a clean Markdown table with **only safe vegetarian dishes**.
   - Expand **MCP tool activity** to show the real `get_menu` call/result trace.
   - Show the **interactive dish cards** counter (`10 safe of 25 dishes`) — all 10 safe dishes rendered with **Add** buttons, zero chicken/egg dishes shown.
5. **Demonstrate profile switching:** Switch Quick Profile to `jain` (or `eggetarian`), showing that previous chat messages, cards, and order state clear immediately.
6. **Demonstrate budget guardrail & preview (cancel, don't place):** Add a safe dish, try exceeding the ₹500 budget (shows clean HTTP `400` inline message without modifying the cart), click **Preview Order** to show the countdown timer and explicit **Confirm & Place Order** button, then click **Cancel Preview**.

---

## 2. 3-Minute Presentation Script

> **0:00–0:35 | Problem & Hook**
> Ordering food in India means navigating vegetarian, Jain, eggetarian, and non-veg diets, serious allergies like peanut or shellfish, and strict budgets. Standard AI chatbots hallucinate dishes or rely on fragile prompts that can accidentally recommend unsafe food or trigger unintended orders.
>
> **0:35–1:15 | Solution & Live Demo**
> This is **Twiggy Genie** — an AI food ordering concierge powered by **Google Gemini (`gemini-3.5-flash-lite`)** and the **Model Context Protocol (MCP)**.
> Here on our live Render deployment, I set a vegetarian profile with a peanut allergy and a ₹500 budget. When I ask for Desi House 12's menu, Gemini calls our remote MCP `get_menu` tool over Streamable HTTP. Notice three things: a clean Markdown table of safe dishes, a collapsible **MCP tool activity** trace, and all **10 safe interactive dish cards out of 25 total dishes** — with zero chicken or egg dishes leaking into the chat or the UI.
>
> **1:15–2:00 | Safety Architecture**
> Safety is never prompt-only. Every rule — diet, Jain-friendly, singular/plural allergens, closed restaurants, per-order budget, and the ₹2,000 reconfirmation rule — is enforced deterministically in backend code. Before Gemini even sees a menu, unsafe dishes are filtered out using the same authoritative guardrail function. And `place_order` is blocked behind a hard code gate requiring a user-bound, expiring, single-use confirmation ID.
>
> **2:00–2:35 | Verification & Engineering Rigor**
> Every commit is backed by **81 automated tests** (covering auth, MCP, streaming, retries, PostgreSQL seeding, cart validation, and real JavaScript menu filtering executed in Node), **17/17 live production API/security checks**, and a **25/25 combined evaluation standing** with **0 guardrail violations** and **0 unconfirmed orders**.
>
> **2:35–3:00 | Close**
> Twiggy Genie shows how agentic commerce can be genuinely helpful, fast, and safely auditable end-to-end. Thank you — happy to take your questions.

---

## 3. 5-Minute Technical Demonstration Script

- **0:00–0:45 — Architecture Walkthrough:** Show the Mermaid diagram in `docs/SUBMISSION.md` — Browser UI → FastAPI (`:8000`) → Gemini Agent (`app/agent.py`) → Remote Streamable HTTP MCP Server (`:8001/mcp`) → shared `app/commerce.py` & `app/guardrails.py` → managed PostgreSQL.
- **0:45–1:45 — Live MCP & Streaming Flow:** Set `veg` + `peanut` + `₹500` on `https://twiggy-genie-dp42.onrender.com/`. Ask for `R012`. Show SSE streaming, clean Markdown table, expanded `MCP tool activity`, and `10 safe of 25 dishes` cards.
- **1:45–2:45 — Profile Switching & Jain Precision:** Switch to `jain` profile — show `resetSessionView()` clears stale cards/messages. Explain that `data/dishes.json` (3,000 dishes, 768 `jain_friendly=true`) has zero non-veg or onion/garlic-named Jain entries.
- **2:45–3:45 — Backend Guardrails & Order Safety:** Add a safe dish, show a rejected over-budget add returning clean HTTP `400` without altering the cart, click **Preview Order** (show 5-minute countdown + confirmation ID), and click **Cancel Preview**. Highlight `confirm_order=false` blocking `place_order` in `app/agent.py`.
- **3:45–4:30 — Engineering Highlights:** Explain lossless columnar menu compaction (`-53.1%` input tokens, `-47.3%` p50 latency on 3-intent smoke tests), bounded retry with `Retry-After` without replaying executed MCP tools, and two-phase advisory-locked PostgreSQL seeding.
- **4:30–5:00 — Testing Evidence & Honest Limitations:** Note 81 automated tests, 17/17 live production checks, 25/25 combined eval standing across 3 runs, and honest MVP limitations (no cart item decrement/delete endpoint yet, simulated ETA/lifecycle, Render free-tier cold starts).

---

## 4. Likely Judge Questions & Honest Answers

1. **Q: How do you prevent the LLM from recommending allergens or non-veg dishes?**
   **A:** Defense in depth across three layers: (1) `app/agent.py` filters `get_menu` dishes via `validate_dish_for_user()` *before* Gemini sees them; (2) `app/static/app.js` filters interactive dish cards and fails closed on missing/invalid profiles; (3) `app/commerce.py` re-validates every dish and underlying `CartItem` row on `add_to_cart` and `place_order`.
2. **Q: Can prompt injection in a restaurant description place an order?**
   **A:** No. Descriptions are treated strictly as untrusted data, HTML-escaped in the UI, and `place_order` is blocked by both a hard `confirm_order` code gate in `app/agent.py` and a user-bound, expiring, single-use, cart-fingerprinted `confirmation_id` in `app/commerce.py`.
3. **Q: Why use MCP instead of plain REST functions inside the agent?**
   **A:** All 8 typed tools are exposed on a standalone Streamable HTTP `/mcp` server with independent Bearer JWT auth. Both Twiggy Genie's web agent and external MCP clients (MCP Inspector, Claude, Cursor) reuse the exact same tools and backend guardrails.
4. **Q: Was the 25/25 evaluation score from a single run?**
   **A:** No — transparently, it is the combined standing across three runs (`16/17` non-429 in the initial unpaced run, `8/8` rate-limited rerun with `--delay 8`, and `1/1` Intent 5 rerun after updating the large-quantity budget instruction). All three runs recorded **0 guardrail violations** and **0 real orders placed**.
5. **Q: What are the current limitations?**
   **A:** No cart item decrement/delete endpoint yet, simulated Haversine ETA and 30s-interval order tracking, Render free-tier cold starts, and interactive browser click-through/live order cancellation remain manual checks.

---

## 5. Screenshots & Evidence to Capture Before Submitting

1. **Editorial Welcome Screen** (desktop `1440×900`, Quick Profile modal open or dismissed).
2. **Desi House 12 (`R012`) Menu — Veg + Peanut Profile** showing clean Markdown table, `10 safe of 25 dishes` counter, and all 10 interactive dish cards.
3. **Expanded MCP Tool Activity Trace** showing `tool_call` and `tool_result` JSON.
4. **Budget Guardrail Rejection** showing the clean inline HTTP `400` message with the cart unchanged.
5. **Order Preview & Explicit Confirmation Card** showing the live countdown timer (before clicking Cancel Preview).
6. **Mobile Responsive View** (`390×844` showing tabs, horizontally scrollable Markdown table, and clean spacing).
7. **Terminal Proof** showing `pytest -v` (`81 passed`) and the latest `eval/reports/*.md` summary.
