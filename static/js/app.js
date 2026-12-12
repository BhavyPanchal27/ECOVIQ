const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

/* Mobile navigation */
const menu = $("#menu-toggle"), nav = $("#nav");
if (menu && nav) {
  menu.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    menu.setAttribute("aria-expanded", open);
  });
  nav.querySelectorAll("a").forEach(a => a.addEventListener("click", () => {
    nav.classList.remove("open"); menu.setAttribute("aria-expanded", "false");
  }));
}

/* Quote list (only on the main page) */
const drawer = $("#cart-drawer");
if (drawer) {
  const shade = $("#shade");
  let cart = [];
  try { cart = JSON.parse(localStorage.getItem("ecoviq-cart") || "[]"); if (!Array.isArray(cart)) cart = []; } catch { cart = []; }
  const persist = () => { try { localStorage.setItem("ecoviq-cart", JSON.stringify(cart)); } catch {} };
  const payload = () => JSON.stringify(cart.map(({product_id, quantity, size}) => ({product_id, quantity, size})));
  const openCart = () => { drawer.classList.add("open"); shade.classList.add("open"); };
  const closeCart = () => { drawer.classList.remove("open"); shade.classList.remove("open"); };

  function updateSummary() {
    $("#selected-summary").textContent = cart.length
      ? cart.map(x => `${x.name} × ${x.quantity}${x.size ? " (" + x.size + ")" : ""}`).join(" · ")
      : "No products selected yet. Use “Add to quote” on any product above.";
    $("#cart-json").value = payload();
  }
  function renderCart() {
    const area = $("#cart-lines");
    $("#cart-count").textContent = cart.length;
    updateSummary();
    if (!cart.length) { area.innerHTML = '<p class="empty-list">Your quote list is empty. Add a product to begin.</p>'; return; }
    area.innerHTML = cart.map((item, i) => `
      <div class="cart-line">
        <div class="cart-line-top"><b>${esc(item.name)}</b><button type="button" data-remove="${i}">Remove</button></div>
        <div class="cart-line-controls">
          <input type="number" min="1" max="100000" value="${Number(item.quantity) || 1}" data-qty="${i}" aria-label="Quantity">
          <input class="size" value="${esc(item.size)}" data-size="${i}" placeholder="Size / variant" aria-label="Size" maxlength="80">
        </div>
      </div>`).join("");
    area.querySelectorAll("[data-remove]").forEach(b => b.addEventListener("click", () => { cart.splice(+b.dataset.remove, 1); persist(); renderCart(); }));
    area.querySelectorAll("[data-qty]").forEach(b => b.addEventListener("change", () => { cart[+b.dataset.qty].quantity = Math.max(1, Math.min(100000, +b.value || 1)); persist(); updateSummary(); }));
    area.querySelectorAll("[data-size]").forEach(b => b.addEventListener("change", () => { cart[+b.dataset.size].size = b.value; persist(); updateSummary(); }));
  }
  renderCart();

  $("#open-cart").addEventListener("click", openCart);
  $("#close-cart").addEventListener("click", closeCart);
  shade.addEventListener("click", closeCart);
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeCart(); });

  document.querySelectorAll("[data-id]").forEach(btn => btn.addEventListener("click", () => {
    const id = Number(btn.dataset.id), name = btn.dataset.name;
    const item = cart.find(x => x.product_id === id);
    if (item) item.quantity += 1; else cart.push({product_id: id, name, quantity: 1, size: ""});
    persist(); renderCart();
    const label = btn.querySelector("span"), original = label.textContent;
    btn.classList.add("added"); label.textContent = "Added ✓";
    setTimeout(() => { btn.classList.remove("added"); label.textContent = original; }, 1400);
    openCart();
  }));

  $("#go-contact").addEventListener("click", () => {
    closeCart();
    if (cart.length) $("#contact").scrollIntoView({behavior: "smooth"});
  });
  $("#order-form").addEventListener("submit", e => {
    if (!cart.length) { e.preventDefault(); alert("Please add at least one product to your quote list."); return; }
    $("#cart-json").value = payload();
  });

  /* Custom branding toggle */
  const check = $("#custom-branding-check"), extra = $("#branding-extra");
  const toggleBranding = () => extra.classList.toggle("visible", check.checked);
  check.addEventListener("change", toggleBranding); toggleBranding();
}
