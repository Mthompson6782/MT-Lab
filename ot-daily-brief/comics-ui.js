(function () {
  "use strict";

  const state = {
    issues: [],
    cast: null,
    items: [], // issues + optional cast at the end
    spotlightIdx: 0,
    lbIdx: 0,
    lbOpen: false,
    zoomed: false,
    query: ""
  };

  function el(id) { return document.getElementById(id); }

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(msg) {
    const t = el("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => t.classList.add("hidden"), 2400);
  }

  function dateHashIndex(dateStr, count) {
    if (!count) return 0;
    const key = dateStr || new Date().toISOString().slice(0, 10);
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(key);
    if (m) {
      const days = Math.floor(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) / 86400000);
      return ((days % count) + count) % count;
    }
    let h = 0;
    for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
    return h % count;
  }

  function renderSpotlight() {
    if (!state.items.length) return;
    const item = state.items[state.spotlightIdx] || state.items[0];
    const img = el("comic-spot-img");
    img.src = item.image;
    img.alt = item.label + ": " + item.title;
    el("comic-spot-kicker").textContent = item.issue
      ? ("Strip of the day · " + item.label + " of " + state.issues.length)
      : "Series reference · Character Cast";
    el("comic-spot-title").textContent = item.title;
    renderGridHighlight();
  }

  function renderGridHighlight() {
    const active = state.items[state.spotlightIdx];
    const activeId = active ? active.id : "";
    document.querySelectorAll("#comics-grid .comic-card").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-comic-id") === activeId);
    });
  }

  function filteredItems() {
    const q = state.query.trim().toLowerCase();
    if (!q) return state.issues;
    return state.issues.filter((it) => {
      const hay = [
        it.label,
        String(it.issue),
        it.title,
        (it.tags || []).join(" ")
      ].join(" ").toLowerCase();
      return hay.includes(q);
    });
  }

  function renderGrid() {
    const grid = el("comics-grid");
    const list = filteredItems();
    el("comics-count").textContent = state.issues.length + (state.issues.length === 1 ? " issue" : " issues");
    el("comic-filter-count").textContent = state.query.trim()
      ? ("Showing " + list.length + " of " + state.issues.length)
      : ("All " + state.issues.length + " issues");

    if (!list.length) {
      grid.innerHTML = '<div class="empty-state">No comics match that search.</div>';
      return;
    }

    const active = state.items[state.spotlightIdx];
    const activeId = active ? active.id : "";
    grid.innerHTML = list.map((it) =>
      '<button type="button" class="comic-card' + (it.id === activeId ? " active" : "") + '" data-comic-id="' + esc(it.id) + '" aria-label="Read ' + esc(it.label + " " + it.title) + '">' +
      '<div class="comic-thumb-wrap"><img src="' + esc(it.thumb) + '" alt="' + esc(it.label + ": " + it.title) + '" loading="lazy" decoding="async"></div>' +
      '<div class="comic-card-body">' +
      '<span class="comic-card-label">' + esc(it.label) + '</span>' +
      '<span class="comic-card-title">' + esc(it.title) + '</span>' +
      '</div></button>'
    ).join("");

    grid.querySelectorAll(".comic-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-comic-id");
        const idx = state.items.findIndex((x) => x.id === id);
        if (idx >= 0) {
          state.spotlightIdx = idx;
          renderSpotlight();
          openLightbox(idx);
        }
      });
    });
  }

  function renderLightbox() {
    const item = state.items[state.lbIdx];
    if (!item) return;
    const img = el("comic-lb-img");
    img.src = item.image;
    img.alt = item.label + ": " + item.title;
    el("comic-lb-kicker").textContent = item.issue
      ? (item.label + " of " + state.issues.length)
      : "Series Reference";
    el("comic-lb-title").textContent = item.title;
    el("comic-lb-stage").classList.toggle("zoomed", state.zoomed);
    el("comic-lb-zoom").textContent = state.zoomed ? "Fit screen" : "Zoom";
  }

  function openLightbox(idx) {
    if (!state.items.length) return;
    state.lbIdx = ((idx % state.items.length) + state.items.length) % state.items.length;
    state.zoomed = false;
    state.lbOpen = true;
    renderLightbox();
    const lb = el("comic-lightbox");
    lb.classList.remove("hidden");
    lb.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    el("comic-lb-close").focus();
  }

  function closeLightbox() {
    if (!state.lbOpen) return;
    state.lbOpen = false;
    const lb = el("comic-lightbox");
    lb.classList.add("hidden");
    lb.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
  }

  function stepSpotlight(delta) {
    if (!state.issues.length) return;
    const cur = state.spotlightIdx < state.issues.length ? state.spotlightIdx : 0;
    state.spotlightIdx = ((cur + delta) % state.issues.length + state.issues.length) % state.issues.length;
    renderSpotlight();
  }

  function stepLightbox(delta) {
    if (!state.items.length) return;
    state.lbIdx = ((state.lbIdx + delta) % state.items.length + state.items.length) % state.items.length;
    state.zoomed = false;
    renderLightbox();
  }

  function copyComicLink() {
    const item = state.items[state.lbIdx];
    if (!item) return;
    const url = new URL(window.location.href);
    url.searchParams.set("comic", item.issue ? String(item.issue) : "cast");
    url.hash = "comics";
    const text = url.toString();
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text)
        .then(() => toast("Copied link to " + item.label))
        .catch(() => toast(text));
    } else {
      toast(text);
    }
  }

  function applyDeepLink() {
    const params = new URLSearchParams(window.location.search);
    let target = params.get("comic");
    if (!target && window.location.hash.startsWith("#comic=")) {
      target = window.location.hash.slice("#comic=".length);
    }
    if (!target) return;
    let idx = -1;
    if (target.toLowerCase() === "cast" && state.cast) {
      idx = state.items.findIndex((x) => x.id === "character-cast");
    } else {
      const n = Number(target);
      if (Number.isFinite(n)) idx = state.items.findIndex((x) => x.issue === n);
    }
    if (idx >= 0) {
      state.spotlightIdx = idx;
      renderSpotlight();
      openLightbox(idx);
    }
  }

  function hydrate(data) {
    if (!data || !Array.isArray(data.issues) || !data.issues.length) {
      el("comic-spot-title").textContent = "No comics loaded yet";
      return;
    }
    state.issues = data.issues;
    state.cast = data.character_cast || null;
    state.items = state.cast ? state.issues.concat([state.cast]) : state.issues.slice();

    const params = new URLSearchParams(window.location.search);
    const activeDate = params.get("date") || new Date().toISOString().slice(0, 10);
    state.spotlightIdx = dateHashIndex(activeDate, state.issues.length);

    renderSpotlight();
    renderGrid();
    applyDeepLink();
  }

  function bindEvents() {
    el("comic-prev-btn").addEventListener("click", () => stepSpotlight(-1));
    el("comic-next-btn").addEventListener("click", () => stepSpotlight(1));
    el("comic-random-btn").addEventListener("click", () => {
      if (state.issues.length < 2) return;
      let next = Math.floor(Math.random() * state.issues.length);
      if (next === state.spotlightIdx) next = (next + 1) % state.issues.length;
      state.spotlightIdx = next;
      renderSpotlight();
    });
    el("comic-cast-btn").addEventListener("click", () => {
      const idx = state.items.findIndex((x) => x.id === "character-cast");
      if (idx >= 0) {
        state.spotlightIdx = idx;
        renderSpotlight();
        openLightbox(idx);
      } else {
        toast("Character cast sheet not loaded.");
      }
    });
    el("comic-zoom-open-btn").addEventListener("click", () => openLightbox(state.spotlightIdx));
    el("comic-spotlight-media").addEventListener("click", () => openLightbox(state.spotlightIdx));
    el("comic-spotlight-media").addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openLightbox(state.spotlightIdx);
      }
    });

    el("comic-search-input").addEventListener("input", (e) => {
      state.query = e.target.value || "";
      renderGrid();
    });

    el("comic-lb-close").addEventListener("click", closeLightbox);
    el("comic-lb-backdrop").addEventListener("click", closeLightbox);
    el("comic-lb-prev").addEventListener("click", () => stepLightbox(-1));
    el("comic-lb-next").addEventListener("click", () => stepLightbox(1));
    el("comic-lb-zoom").addEventListener("click", () => {
      state.zoomed = !state.zoomed;
      renderLightbox();
    });
    el("comic-lb-copy").addEventListener("click", copyComicLink);

    document.addEventListener("keydown", (e) => {
      if (!state.lbOpen) return;
      if (e.key === "Escape") closeLightbox();
      else if (e.key === "ArrowLeft") stepLightbox(-1);
      else if (e.key === "ArrowRight") stepLightbox(1);
    });

    window.addEventListener("otbrief:datechange", (e) => {
      const d = (e && e.detail && e.detail.date) || "";
      if (!d || !state.issues.length) return;
      state.spotlightIdx = dateHashIndex(d, state.issues.length);
      renderSpotlight();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    if (window.__OT_COMICS__) {
      hydrate(window.__OT_COMICS__);
      return;
    }
    fetch("comics/comics.json")
      .then((r) => r.json())
      .then(hydrate)
      .catch(() => {
        el("comic-spot-title").textContent = "Comic manifest unavailable";
      });
  });
})();
