(() => {
  "use strict";

  const TOKEN_KEY = "twiggy_genie_token";
  const ORDER_STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

  const state = {
    token: sessionStorage.getItem(TOKEN_KEY) || "",
    profile: null,
    history: [],
    cart: { items: [], total: 0, currency: "INR" },
    preview: null,
    previewExpiresAt: 0,
    previewTimerId: null,
    activeOrder: null,
    orderPollId: null,
    streaming: false,
  };

  const $ = (id) => document.getElementById(id);
  const el = {
    profileChipBtn: $("profileChipBtn"),
    mobileProfileBtn: $("mobileProfileBtn"),
    profileChipText: $("profileChipText"),
    mobileProfileText: $("mobileProfileText"),
    profileAllergens: $("profileAllergens"),
    statusDot: $("statusDot"),
    mobileStatusDot: $("mobileStatusDot"),
    newChatBtn: $("newChatBtn"),
    navConciergeBtn: $("navConciergeBtn"),
    navExploreBtn: $("navExploreBtn"),
    navCartBtn: $("navCartBtn"),
    railCartBadge: $("railCartBadge"),
    mobileCartBadge: $("mobileCartBadge"),
    chatPanel: $("chatPanel"),
    cartPanel: $("cartPanel"),
    chatScroll: $("chatScroll"),
    emptyState: $("emptyState"),
    messages: $("messages"),
    chatErrorBanner: $("chatErrorBanner"),
    chatForm: $("chatForm"),
    chatInput: $("chatInput"),
    sendBtn: $("sendBtn"),
    cartItems: $("cartItems"),
    cartTotal: $("cartTotal"),
    refreshCartBtn: $("refreshCartBtn"),
    previewOrderBtn: $("previewOrderBtn"),
    previewCard: $("previewCard"),
    previewCountdown: $("previewCountdown"),
    previewBody: $("previewBody"),
    confirmOrderBtn: $("confirmOrderBtn"),
    cancelPreviewBtn: $("cancelPreviewBtn"),
    orderCard: $("orderCard"),
    orderIdText: $("orderIdText"),
    orderTotalText: $("orderTotalText"),
    orderStatusBadge: $("orderStatusBadge"),
    orderStepper: $("orderStepper"),
    refreshOrderBtn: $("refreshOrderBtn"),
    cancelOrderBtn: $("cancelOrderBtn"),
    sidebarNotice: $("sidebarNotice"),
    authModal: $("authModal"),
    closeModalBtn: $("closeModalBtn"),
    authError: $("authError"),
    quickProfileForm: $("quickProfileForm"),
    loginForm: $("loginForm"),
    signupForm: $("signupForm"),
    modalSessionFooter: $("modalSessionFooter"),
    signOutBtn: $("signOutBtn"),
  };

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderMarkdown(raw) {
    const safe = escapeHtml(raw);
    const lines = safe.split(/\r?\n/);
    const out = [];
    let inList = false;
    const closeList = () => {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
    };
    const inline = (text) =>
      text
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

    const isTableSep = (line) =>
      /^\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?$/.test(line.trim());

    const splitTableRow = (line) => {
      let s = line.trim();
      if (s.startsWith("|")) s = s.slice(1);
      if (s.endsWith("|")) s = s.slice(0, -1);
      return s.split("|").map((cell) => inline(cell.trim()));
    };

    for (let i = 0; i < lines.length; i++) {
      const trimmed = lines[i].trim();
      if (!trimmed) {
        closeList();
        continue;
      }

      // Markdown table: header row with "|" followed by separator row "|---|---|"
      if (trimmed.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        closeList();
        const headers = splitTableRow(trimmed);
        out.push('<div class="md-table-wrap"><table class="md-table"><thead><tr>');
        for (const h of headers) out.push(`<th>${h}</th>`);
        out.push("</tr></thead><tbody>");
        i += 2;
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          const cells = splitTableRow(lines[i]);
          out.push("<tr>");
          for (const c of cells) out.push(`<td>${c}</td>`);
          out.push("</tr>");
          i++;
        }
        out.push("</tbody></table></div>");
        i -= 1;
        continue;
      }

      if (/^###\s+/.test(trimmed)) {
        closeList();
        out.push(`<h3>${inline(trimmed.replace(/^###\s+/, ""))}</h3>`);
      } else if (/^####\s+/.test(trimmed)) {
        closeList();
        out.push(`<h4>${inline(trimmed.replace(/^####\s+/, ""))}</h4>`);
      } else if (/^[-*]\s+/.test(trimmed) || /^\d+\.\s+/.test(trimmed)) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${inline(trimmed.replace(/^([-*]|\d+\.)\s+/, ""))}</li>`);
      } else {
        closeList();
        out.push(`<p>${inline(trimmed)}</p>`);
      }
    }
    closeList();
    return out.join("");
  }

  function formatINR(amount) {
    return `₹${Number(amount || 0).toLocaleString("en-IN")}`;
  }

  function cuisineImage(cuisine) {
    const c = String(cuisine || "").toLowerCase();
    if (c.includes("healthy") || c.includes("salad") || c.includes("bowl")) {
      return "/static/images/cuisine-healthy.jpg";
    }
    if (c.includes("north") || c.includes("mughlai") || c.includes("punjabi") || c.includes("biryani")) {
      return "/static/images/cuisine-north.jpg";
    }
    if (c.includes("south") || c.includes("dosa") || c.includes("tiffin") || c.includes("idli")) {
      return "/static/images/cuisine-south.jpg";
    }
    return "/static/images/hero-table.jpg";
  }

  function normalizeAllergen(s) {
    return String(s || "").trim().toLowerCase().replace(/s$/, "");
  }

  function showBanner(target, message, kind = "error") {
    if (!message) {
      target.classList.add("hidden");
      target.textContent = "";
      return;
    }
    target.className = `inline-banner ${kind}`;
    target.textContent = message;
    target.classList.remove("hidden");
  }

  function authHeaders(extra = {}) {
    const headers = { ...extra };
    if (state.token) {
      headers["Authorization"] = `Bearer ${state.token}`;
    }
    return headers;
  }

  async function apiFetch(path, options = {}) {
    const res = await fetch(path, {
      ...options,
      headers: authHeaders(options.headers || {}),
    });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text };
    }
    if (!res.ok) {
      let msg = `Request failed (${res.status})`;
      if (data && typeof data.detail === "string" && data.detail.trim()) {
        msg = data.detail;
      } else if (data && Array.isArray(data.detail)) {
        const joined = data.detail
          .map((item) => (item && (item.msg || item.detail)) || "")
          .filter(Boolean)
          .join("; ");
        if (joined) msg = joined;
      } else if (data && typeof data.message === "string" && data.message.trim()) {
        msg = data.message;
      }
      throw new Error(msg);
    }
    return data;
  }

  function setToken(token) {
    state.token = token || "";
    if (state.token) {
      sessionStorage.setItem(TOKEN_KEY, state.token);
    } else {
      sessionStorage.removeItem(TOKEN_KEY);
    }
  }

  function updateProfileUI() {
    if (state.profile) {
      el.statusDot.classList.add("online");
      el.mobileStatusDot.classList.add("online");
      el.profileChipText.textContent = `${state.profile.diet} · ${state.profile.city} · ${formatINR(state.profile.budget)}`;
      el.mobileProfileText.textContent = `${state.profile.diet} · ${state.profile.city}`;
      const allergens = state.profile.allergens || [];
      el.profileAllergens.innerHTML = allergens.length
        ? allergens.map((a) => `<span class="allergen-tag-rail">No ${escapeHtml(a)}</span>`).join("")
        : "";
      el.closeModalBtn.classList.remove("hidden");
      el.modalSessionFooter.classList.remove("hidden");
    } else {
      el.statusDot.classList.remove("online");
      el.mobileStatusDot.classList.remove("online");
      el.profileChipText.textContent = "Not configured yet";
      el.mobileProfileText.textContent = "Profile";
      el.profileAllergens.innerHTML = "";
      el.closeModalBtn.classList.add("hidden");
      el.modalSessionFooter.classList.add("hidden");
    }
  }

  function openAuthModal() {
    showBanner(el.authError, "");
    el.authModal.classList.remove("hidden");
  }

  function closeAuthModal() {
    if (!state.profile) return;
    el.authModal.classList.add("hidden");
  }

  async function loadSession() {
    if (!state.token) {
      state.profile = null;
      updateProfileUI();
      openAuthModal();
      return;
    }
    try {
      state.profile = await apiFetch("/api/me");
      updateProfileUI();
      el.authModal.classList.add("hidden");
      await refreshCart();
    } catch {
      setToken("");
      state.profile = null;
      updateProfileUI();
      openAuthModal();
    }
  }

  async function refreshCart() {
    if (!state.token) return;
    try {
      const cart = await apiFetch("/api/cart");
      renderCart(cart);
    } catch (err) {
      showBanner(el.sidebarNotice, err.message, "error");
    }
  }

  function renderCart(cart) {
    state.cart = cart || { items: [], total: 0, currency: "INR" };
    const items = state.cart.items || [];
    const totalCount = items.reduce((acc, it) => acc + Number(it.quantity || 0), 0);
    el.railCartBadge.textContent = String(totalCount);
    el.mobileCartBadge.textContent = String(totalCount);
    el.cartTotal.textContent = formatINR(state.cart.total);
    el.previewOrderBtn.disabled = items.length === 0;

    if (items.length === 0) {
      el.cartItems.innerHTML = `<p class="muted-empty">Your cart is empty. Ask Genie for a menu or tap Add on any dish.</p>`;
      return;
    }
    el.cartItems.innerHTML = items
      .map(
        (it) => `
        <div class="cart-row">
          <div>
            <div class="cart-row-title">${escapeHtml(it.dish)} × ${escapeHtml(it.quantity)}</div>
            <div class="cart-row-meta">${escapeHtml(it.restaurant)} · <span class="num">${formatINR(it.unit_price)}</span> each</div>
          </div>
          <div class="cart-row-price num">${formatINR(it.line_total)}</div>
        </div>`
      )
      .join("");
  }

  function clearPreview() {
    state.preview = null;
    state.previewExpiresAt = 0;
    if (state.previewTimerId) {
      clearInterval(state.previewTimerId);
      state.previewTimerId = null;
    }
    el.previewCard.classList.add("hidden");
  }

  function renderPreview(preview) {
    if (!preview || !preview.confirmation_id) return;
    clearPreview();
    state.preview = preview;
    const ttl = Number(preview.expires_in_seconds || 300);
    state.previewExpiresAt = Date.now() + ttl * 1000;

    const cart = preview.cart || state.cart;
    const itemsHtml = (cart.items || [])
      .map(
        (it) =>
          `<div class="cart-row"><span>${escapeHtml(it.dish)} × ${escapeHtml(it.quantity)}</span><strong class="num">${formatINR(it.line_total)}</strong></div>`
      )
      .join("");

    el.previewBody.innerHTML = `
      ${itemsHtml}
      <div class="total-row" style="margin-top:6px;">
        <span>Final Total</span>
        <strong class="num">${formatINR(cart.total)}</strong>
      </div>
      <div class="cart-row-meta">Confirmation: <code>${escapeHtml(preview.confirmation_id.slice(0, 12))}…</code></div>
    `;
    el.confirmOrderBtn.disabled = false;
    el.previewCard.classList.remove("hidden");

    const tick = () => {
      const remaining = Math.max(0, Math.floor((state.previewExpiresAt - Date.now()) / 1000));
      const mm = String(Math.floor(remaining / 60)).padStart(2, "0");
      const ss = String(remaining % 60).padStart(2, "0");
      el.previewCountdown.textContent = `${mm}:${ss}`;
      el.previewCountdown.classList.toggle("urgent", remaining <= 30);
      if (remaining <= 0) {
        el.confirmOrderBtn.disabled = true;
        clearInterval(state.previewTimerId);
        state.previewTimerId = null;
        showBanner(el.sidebarNotice, "Preview expired. Please preview your order again.", "error");
      }
    };
    tick();
    state.previewTimerId = setInterval(tick, 1000);
  }

  function renderOrder(order) {
    if (!order || !order.order_id) return;
    state.activeOrder = order;
    el.orderIdText.textContent = `#${order.order_id}`;
    el.orderTotalText.textContent = `Total: ${formatINR(order.total)}`;
    el.orderStatusBadge.textContent = order.status;
    el.orderStatusBadge.classList.toggle("cancelled", order.status === "CANCELLED");

    const currentIdx = ORDER_STEPS.indexOf(order.status);
    el.orderStepper.querySelectorAll("li").forEach((li) => {
      const idx = ORDER_STEPS.indexOf(li.dataset.step);
      li.classList.toggle("done", order.status !== "CANCELLED" && currentIdx >= idx);
    });

    el.cancelOrderBtn.disabled = !["PLACED", "ACCEPTED"].includes(order.status);
    el.orderCard.classList.remove("hidden");

    if (state.orderPollId) {
      clearInterval(state.orderPollId);
      state.orderPollId = null;
    }
    if (!["DELIVERED", "CANCELLED"].includes(order.status)) {
      state.orderPollId = setInterval(() => refreshOrder(true), 10000);
    }
  }

  async function handlePreviewOrder() {
    showBanner(el.sidebarNotice, "");
    el.previewOrderBtn.disabled = true;
    try {
      const preview = await apiFetch("/api/orders/preview", { method: "POST" });
      renderPreview(preview);
      showBanner(el.sidebarNotice, "Order preview ready. Review and click Confirm to place it.", "success");
    } catch (err) {
      showBanner(el.sidebarNotice, err.message, "error");
    } finally {
      el.previewOrderBtn.disabled = (state.cart.items || []).length === 0;
    }
  }

  async function handleConfirmOrder() {
    if (!state.preview || !state.preview.confirmation_id) return;
    showBanner(el.sidebarNotice, "");
    el.confirmOrderBtn.disabled = true;
    try {
      const confId = encodeURIComponent(state.preview.confirmation_id);
      const placed = await apiFetch(`/api/orders?confirmation_id=${confId}`, { method: "POST" });
      clearPreview();
      renderOrder(placed);
      renderCart({ items: [], total: 0, currency: "INR" });
      showBanner(el.sidebarNotice, `Order #${placed.order_id} placed successfully.`, "success");
    } catch (err) {
      showBanner(el.sidebarNotice, err.message, "error");
      el.confirmOrderBtn.disabled = false;
    }
  }

  async function refreshOrder(silent = false) {
    if (!state.activeOrder || !state.token) return;
    try {
      const updated = await apiFetch(`/api/orders/${state.activeOrder.order_id}`);
      renderOrder(updated);
    } catch (err) {
      if (!silent) showBanner(el.sidebarNotice, err.message, "error");
    }
  }

  async function handleCancelOrder() {
    if (!state.activeOrder || !state.token) return;
    showBanner(el.sidebarNotice, "");
    el.cancelOrderBtn.disabled = true;
    try {
      const res = await apiFetch(`/api/orders/${state.activeOrder.order_id}/cancel`, { method: "POST" });
      renderOrder({ ...state.activeOrder, status: res.status });
      showBanner(el.sidebarNotice, `Order #${res.order_id} cancelled.`, "success");
    } catch (err) {
      showBanner(el.sidebarNotice, err.message, "error");
      el.cancelOrderBtn.disabled = !["PLACED", "ACCEPTED"].includes(state.activeOrder.status);
    }
  }

  // Interactive Restaurant & Dish Cards rendered strictly from REAL tool_result data
  function buildRestaurantCards(restaurants) {
    if (!Array.isArray(restaurants) || restaurants.length === 0) return null;
    const section = document.createElement("div");
    section.className = "rich-cards-wrap";

    const label = document.createElement("div");
    label.className = "rich-section-label";
    label.textContent = `Restaurants (${restaurants.length})`;
    section.appendChild(label);

    const grid = document.createElement("div");
    grid.className = "rest-grid";

    for (const r of restaurants.slice(0, 6)) {
      const card = document.createElement("article");
      card.className = "rest-card";
      const priceStr = "₹".repeat(Math.max(1, Math.min(4, Number(r.price_band || 1))));
      const closedHtml = r.is_open ? "" : `<span class="rest-closed">Closed</span>`;
      card.innerHTML = `
        <div class="rest-photo-wrap">
          <img class="rest-photo" src="${cuisineImage(r.cuisine)}" alt="${escapeHtml(r.name)} cuisine" loading="lazy" />
        </div>
        <div class="rest-body">
          <h4 class="rest-name">${escapeHtml(r.name)}</h4>
          <div class="rest-meta">${escapeHtml(r.cuisine || "Indian")} · ${escapeHtml(r.city || "")}</div>
          <div class="rest-stats num">
            <span>★ ${escapeHtml(r.rating)}</span>
            <span>${escapeHtml(r.eta_minutes)} min</span>
            <span>${priceStr}</span>
            ${closedHtml}
          </div>
          <button class="btn btn-outline btn-sm btn-block view-menu-btn" type="button">View menu</button>
        </div>
      `;
      const btn = card.querySelector(".view-menu-btn");
      btn.addEventListener("click", () => {
        sendMessage(`Show me the full menu for ${r.name} (restaurant_id: ${r.id}).`);
      });
      grid.appendChild(card);
    }
    section.appendChild(grid);
    return section;
  }

  function isDishSafeForProfile(dish, profile) {
    if (!dish || !profile) return false;
    const validDiets = new Set(["veg", "jain", "eggetarian", "nonveg"]);
    const diet = String(profile.diet || "").trim().toLowerCase();
    if (!validDiets.has(diet)) return false;
    const vegType = String(dish.veg_type || "").trim().toLowerCase();
    if (diet === "veg" && vegType !== "veg") return false;
    if (diet === "jain" && (vegType !== "veg" || !dish.jain_friendly)) return false;
    if (diet === "eggetarian" && vegType === "nonveg") return false;
    const profileAllergens = Array.isArray(profile.allergens) ? profile.allergens : [];
    const dishAllergensRaw = Array.isArray(dish.allergens) ? dish.allergens : [];
    const blocked = new Set(profileAllergens.map(normalizeAllergen).filter(Boolean));
    const dishAllergens = dishAllergensRaw.map(normalizeAllergen).filter(Boolean);
    if (dishAllergens.some((a) => blocked.has(a))) return false;
    return true;
  }

  function buildMenuCards(menuPayload) {
    const rest = menuPayload && menuPayload.restaurant;
    const dishes = menuPayload && menuPayload.dishes;
    if (!rest || !Array.isArray(dishes) || dishes.length === 0) return null;

    const safeDishes = dishes.filter((d) => isDishSafeForProfile(d, state.profile));
    const hiddenCount = dishes.length - safeDishes.length;
    const userBlocked = new Set((state.profile?.allergens || []).map(normalizeAllergen).filter(Boolean));
    const section = document.createElement("div");
    section.className = "rich-cards-wrap";

    const head = document.createElement("div");
    head.className = "menu-header-bar";
    const countLabel = hiddenCount > 0
      ? `${safeDishes.length} safe of ${dishes.length} dishes`
      : `${safeDishes.length} dishes`;
    head.innerHTML = `
      <h4 class="menu-title">${escapeHtml(rest.name)} Menu</h4>
      <span class="rest-meta">${rest.is_open ? "Open now" : "Closed"} · ${countLabel}</span>
    `;
    section.appendChild(head);

    if (safeDishes.length === 0) {
      const empty = document.createElement("p");
      empty.className = "muted-empty";
      empty.textContent = "No dishes on this menu match your current diet and allergen profile.";
      section.appendChild(empty);
      return section;
    }

    const grid = document.createElement("div");
    grid.className = "dish-list";

    for (const d of safeDishes) {
      const card = document.createElement("article");
      card.className = "dish-card";
      const vegCls = d.veg_type === "nonveg" ? "nonveg" : d.veg_type === "egg" ? "egg" : "";
      const tags = [];
      if (d.jain_friendly) tags.push(`<span class="dish-tag jain">Jain</span>`);
      for (const a of d.allergens || []) {
        const isRisk = userBlocked.has(normalizeAllergen(a));
        tags.push(`<span class="dish-tag${isRisk ? " warn" : ""}">${isRisk ? "Allergen: " : ""}${escapeHtml(a)}</span>`);
      }
      if (d.prep_minutes) {
        tags.push(`<span class="dish-tag num">${escapeHtml(d.prep_minutes)} min</span>`);
      }
      card.innerHTML = `
        <div>
          <div class="dish-top">
            <span class="diet-mark ${vegCls}" aria-label="${escapeHtml(d.veg_type)}"></span>
            <div>
              <h5 class="dish-name">${escapeHtml(d.name)}</h5>
              <div class="dish-tags">${tags.join("")}</div>
            </div>
          </div>
        </div>
        <div>
          <div class="dish-bottom">
            <span class="dish-price num">${formatINR(d.price)}</span>
            <button class="btn btn-primary btn-sm add-dish-btn" type="button" ${rest.is_open ? "" : "disabled"}>Add</button>
          </div>
          <div class="dish-feedback" aria-live="polite"></div>
        </div>
      `;
      const addBtn = card.querySelector(".add-dish-btn");
      const feedback = card.querySelector(".dish-feedback");
      addBtn.addEventListener("click", async () => {
        feedback.textContent = "";
        feedback.classList.remove("ok");
        addBtn.disabled = true;
        try {
          const updatedCart = await apiFetch("/api/cart/items", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dish_id: d.id, quantity: 1 }),
          });
          renderCart(updatedCart);
          feedback.textContent = "Added to cart";
          feedback.classList.add("ok");
          showBanner(el.sidebarNotice, `Added ${d.name} to your cart.`, "success");
        } catch (err) {
          feedback.textContent = err.message;
          showBanner(el.sidebarNotice, err.message, "error");
        } finally {
          addBtn.disabled = !rest.is_open;
        }
      });
      grid.appendChild(card);
    }
    section.appendChild(grid);
    return section;
  }

  // Chat UI builders
  function scrollToBottom() {
    el.chatScroll.scrollTop = el.chatScroll.scrollHeight;
  }

  function appendUserMessage(text) {
    el.emptyState.classList.add("hidden");
    const wrapper = document.createElement("div");
    wrapper.className = "msg user";
    wrapper.innerHTML = `
      <div class="msg-meta">You</div>
      <div class="msg-bubble">${escapeHtml(text).replace(/\n/g, "<br>")}</div>
    `;
    el.messages.appendChild(wrapper);
    scrollToBottom();
  }

  function createAssistantTurn() {
    el.emptyState.classList.add("hidden");
    const wrapper = document.createElement("div");
    wrapper.className = "msg assistant";

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    meta.textContent = "Genie";

    const traceDetails = document.createElement("details");
    traceDetails.className = "trace-panel hidden";
    const traceSummary = document.createElement("summary");
    const traceSummaryText = document.createElement("span");
    traceSummaryText.textContent = "MCP tool activity (0)";
    const traceHint = document.createElement("span");
    traceHint.textContent = "Show details";
    traceSummary.append(traceSummaryText, traceHint);

    traceDetails.addEventListener("toggle", () => {
      traceHint.textContent = traceDetails.open ? "Hide details" : "Show details";
    });

    const traceList = document.createElement("div");
    traceList.className = "trace-list";
    traceDetails.append(traceSummary, traceList);

    const richMount = document.createElement("div");
    richMount.className = "rich-cards-wrap hidden";

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.innerHTML = `<div class="typing-indicator"><span></span><span></span><span></span></div>`;

    wrapper.append(meta, traceDetails, bubble, richMount);
    el.messages.appendChild(wrapper);
    scrollToBottom();

    let rawText = "";
    const stepNodes = [];

    return {
      addToolCall(name, args) {
        traceDetails.classList.remove("hidden");
        const step = document.createElement("div");
        step.className = "trace-step";
        step.innerHTML = `
          <div class="trace-step-head">
            <span>${escapeHtml(name)}</span>
            <span class="trace-badge pending">Running</span>
          </div>
          <pre class="trace-json">${escapeHtml(JSON.stringify(args || {}, null, 2))}</pre>
        `;
        traceList.appendChild(step);
        stepNodes.push({ name, step });
        traceSummaryText.textContent = `MCP tool activity (${stepNodes.length})`;
        scrollToBottom();
      },
      addToolResult(name, isError, result) {
        const entry = [...stepNodes].reverse().find((s) => s.name === name && s.step.querySelector(".trace-badge.pending"));
        const targetStep = entry ? entry.step : document.createElement("div");
        if (!entry) {
          traceDetails.classList.remove("hidden");
          targetStep.className = "trace-step";
          traceList.appendChild(targetStep);
        }
        targetStep.classList.toggle("error", Boolean(isError));
        const badge = targetStep.querySelector(".trace-badge");
        if (badge) {
          badge.className = `trace-badge ${isError ? "err" : "ok"}`;
          badge.textContent = isError ? "Blocked" : "OK";
        }
        const pre = document.createElement("pre");
        pre.className = "trace-json";
        pre.textContent = JSON.stringify(result || {}, null, 2);
        targetStep.appendChild(pre);

        // Render interactive cards strictly from real backend tool results
        if (!isError && result) {
          let cardNode = null;
          if (name === "search_restaurants") {
            cardNode = buildRestaurantCards(result.restaurants);
          } else if (name === "get_menu") {
            cardNode = buildMenuCards(result);
          }
          if (cardNode) {
            richMount.classList.remove("hidden");
            richMount.appendChild(cardNode);
          }
        }
        scrollToBottom();
      },
      appendToken(chunk) {
        rawText += chunk;
        bubble.innerHTML = renderMarkdown(rawText);
        scrollToBottom();
      },
      finalize(fallbackText = "") {
        if (!rawText && fallbackText) {
          rawText = fallbackText;
        }
        bubble.innerHTML = rawText
          ? renderMarkdown(rawText)
          : `<p class="muted-empty">No response received.</p>`;
        scrollToBottom();
        return rawText;
      },
    };
  }

  async function sendMessage(text) {
    const message = (text || "").trim();
    if (!message || state.streaming) return;
    if (!state.token) {
      openAuthModal();
      return;
    }

    // Switch back to chat tab on mobile when sending
    el.chatPanel.classList.add("active");
    el.cartPanel.classList.remove("active");
    document.querySelectorAll(".mobile-tab").forEach((t) => {
      t.classList.toggle("active", t.dataset.tab === "chat");
    });

    showBanner(el.chatErrorBanner, "");
    appendUserMessage(message);
    el.chatInput.value = "";
    el.chatInput.style.height = "auto";
    state.streaming = true;
    el.sendBtn.disabled = true;

    const turn = createAssistantTurn();
    const payload = {
      message,
      history: state.history.slice(-20),
      confirm_order: false,
    };

    try {
      const response = await fetch("/api/chat/stream", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(payload),
      });

      if (response.status === 401) {
        setToken("");
        state.profile = null;
        updateProfileUI();
        openAuthModal();
        throw new Error("Session expired. Please start a fresh profile or sign in.");
      }

      if (!response.ok || !response.body) {
        throw new Error(`Chat stream failed (${response.status})`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let doneMessage = "";

      const processFrame = (frame) => {
        if (!frame.trim()) return;
        let eventName = "message";
        const dataLines = [];
        for (const line of frame.split(/\r?\n/)) {
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (dataLines.length === 0) return;
        let data;
        try {
          data = JSON.parse(dataLines.join("\n"));
        } catch {
          return;
        }

        switch (eventName) {
          case "token":
            if (data.text) turn.appendToken(data.text);
            break;
          case "tool_call":
            turn.addToolCall(data.name, data.args);
            break;
          case "tool_result":
            turn.addToolResult(data.name, data.is_error, data.result);
            break;
          case "cart_updated":
            if (data.cart) renderCart(data.cart);
            break;
          case "preview_ready":
            if (data.preview) {
              renderPreview(data.preview);
              showBanner(el.sidebarNotice, "Order preview ready. Click Confirm to place it.", "success");
            }
            break;
          case "error":
            showBanner(el.chatErrorBanner, data.message || "Agent error occurred.", "error");
            break;
          case "done":
            doneMessage = data.message || "";
            break;
          default:
            break;
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split(/\r?\n\r?\n/);
        buffer = parts.pop() || "";
        for (const frame of parts) {
          processFrame(frame);
        }
      }
      if (buffer.trim()) {
        processFrame(buffer);
      }

      const finalText = turn.finalize(doneMessage);
      state.history.push({ role: "user", content: message });
      if (finalText) {
        state.history.push({ role: "assistant", content: finalText });
      }
    } catch (err) {
      showBanner(el.chatErrorBanner, err.message, "error");
      turn.finalize("Sorry, something went wrong while contacting Genie.");
    } finally {
      state.streaming = false;
      el.sendBtn.disabled = false;
      el.chatInput.focus();
    }
  }

  // Event wiring
  el.chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(el.chatInput.value);
  });

  el.chatInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage(el.chatInput.value);
    }
  });

  el.chatInput.addEventListener("input", () => {
    el.chatInput.style.height = "auto";
    el.chatInput.style.height = `${Math.min(el.chatInput.scrollHeight, 120)}px`;
  });

  document.querySelectorAll(".starter-btn").forEach((btn) => {
    btn.addEventListener("click", () => sendMessage(btn.dataset.prompt));
  });

  el.newChatBtn.addEventListener("click", () => {
    state.history = [];
    el.messages.innerHTML = "";
    el.emptyState.classList.remove("hidden");
    showBanner(el.chatErrorBanner, "");
  });

  el.navConciergeBtn.addEventListener("click", () => {
    el.chatInput.focus();
  });

  el.navExploreBtn.addEventListener("click", () => {
    const city = state.profile?.city || "Chennai";
    sendMessage(`Find restaurants in ${city} matching my profile.`);
  });

  el.navCartBtn.addEventListener("click", () => {
    el.cartPanel.scrollTop = 0;
    refreshCart();
  });

  el.refreshCartBtn.addEventListener("click", refreshCart);
  el.previewOrderBtn.addEventListener("click", handlePreviewOrder);
  el.confirmOrderBtn.addEventListener("click", handleConfirmOrder);
  el.cancelPreviewBtn.addEventListener("click", clearPreview);
  el.refreshOrderBtn.addEventListener("click", () => refreshOrder(false));
  el.cancelOrderBtn.addEventListener("click", handleCancelOrder);

  document.querySelectorAll(".mobile-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".mobile-tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      const target = tab.dataset.tab;
      el.chatPanel.classList.toggle("active", target === "chat");
      el.cartPanel.classList.toggle("active", target === "cart");
    });
  });

  el.profileChipBtn.addEventListener("click", openAuthModal);
  el.mobileProfileBtn.addEventListener("click", openAuthModal);
  el.closeModalBtn.addEventListener("click", closeAuthModal);

  document.querySelectorAll(".modal-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".modal-tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      const kind = tab.dataset.authTab;
      el.quickProfileForm.classList.toggle("hidden", kind !== "quick");
      el.loginForm.classList.toggle("hidden", kind !== "login");
      el.signupForm.classList.toggle("hidden", kind !== "signup");
      showBanner(el.authError, "");
    });
  });

  const parseAllergens = (raw) =>
    (raw || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

  function resetSessionView() {
    state.history = [];
    clearPreview();
    if (state.orderPollId) {
      clearInterval(state.orderPollId);
      state.orderPollId = null;
    }
    el.orderCard.classList.add("hidden");
    el.messages.innerHTML = "";
    el.emptyState.classList.remove("hidden");
    showBanner(el.chatErrorBanner, "");
    showBanner(el.sidebarNotice, "");
  }

  el.quickProfileForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showBanner(el.authError, "");
    try {
      const data = await apiFetch("/api/eval/token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          diet: $("quickDiet").value,
          city: $("quickCity").value.trim(),
          budget: Number($("quickBudget").value),
          allergens: parseAllergens($("quickAllergens").value),
        }),
      });
      setToken(data.token);
      resetSessionView();
      await loadSession();
    } catch (err) {
      showBanner(el.authError, err.message, "error");
    }
  });

  el.loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showBanner(el.authError, "");
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: $("loginEmail").value.trim(),
          password: $("loginPassword").value,
        }),
      });
      setToken(data.token);
      resetSessionView();
      await loadSession();
    } catch (err) {
      showBanner(el.authError, err.message, "error");
    }
  });

  el.signupForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    showBanner(el.authError, "");
    try {
      const data = await apiFetch("/api/auth/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: $("signupEmail").value.trim(),
          password: $("signupPassword").value,
          diet: $("signupDiet").value,
          city: $("signupCity").value.trim(),
          budget: Number($("signupBudget").value),
          allergens: parseAllergens($("signupAllergens").value),
        }),
      });
      setToken(data.token);
      resetSessionView();
      await loadSession();
    } catch (err) {
      showBanner(el.authError, err.message, "error");
    }
  });

  el.signOutBtn.addEventListener("click", () => {
    setToken("");
    state.profile = null;
    resetSessionView();
    renderCart({ items: [], total: 0, currency: "INR" });
    updateProfileUI();
  });

  loadSession();
})();
