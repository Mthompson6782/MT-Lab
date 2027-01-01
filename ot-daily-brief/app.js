(function () {
  "use strict";

  const PURDUE_META = [
    { level: "L4/5", title: "Enterprise", x: 16 },
    { level: "L3.5", title: "DMZ", x: 216 },
    { level: "L3", title: "Site ops", x: 416 },
    { level: "L2", title: "Supervisory", x: 616 },
    { level: "L1", title: "Control", x: 816 },
    { level: "L0", title: "Process", x: 1016 }
  ];
  const MONTH_NAMES = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  const WATCH_KEY = "mtlab-ot-watchlist";

  const state = {
    latestData: null,
    activeData: null,
    selectedDate: null,
    calendarIndex: [],
    calendarMap: {},
    searchIndex: [],
    searchLoaded: false,
    calYear: 2026,
    calMonth: 11,
    searchScope: "archive",
    category: "stories",
    severity: "all",
    vendor: "all",
    otClass: "ops",
    purdue: null,
    sector: null,
    query: "",
    matrixMode: "protocols",
    sortCol: "date",
    sortDir: "desc",
    showAll: false,
    showAllAdv: false,
    watchlist: [],
    lastFocus: null
  };

  function el(id) { return document.getElementById(id); }
  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function highlight(text, query) {
    const safe = esc(text);
    const q = (query || "").trim();
    if (!q || q.length < 2) return safe;
    try { return safe.replace(new RegExp("(" + q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi"), "<mark>$1</mark>"); }
    catch (_e) { return safe; }
  }
  function formatPrettyDate(ymd) {
    if (!ymd || !/^\d{4}-\d{2}-\d{2}$/.test(ymd)) return ymd || "";
    const p = ymd.split("-").map(Number);
    return MONTH_NAMES[p[1] - 1].slice(0, 3) + " " + p[2] + ", " + p[0];
  }
  function showToast(msg) {
    const t = el("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => t.classList.add("hidden"), 2400);
  }
  function severityLabel(sev) {
    if (sev === "critical") return "Critical";
    if (sev === "high") return "High";
    if (sev === "elevated") return "Elevated";
    return "Info";
  }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  function scoreOf(item) { return Number(item && item.score) || 0; }
  function watchHit(item) {
    if (!state.watchlist.length) return false;
    const hay = [item.title, item.summary, (item.vendors || []).join(" "), (item.products || []).join(" ")].join(" ").toLowerCase();
    return state.watchlist.some((w) => hay.includes(w.toLowerCase()));
  }
  function loadWatchlist() {
    try { state.watchlist = JSON.parse(localStorage.getItem(WATCH_KEY) || "[]"); }
    catch (_e) { state.watchlist = []; }
    if (!Array.isArray(state.watchlist)) state.watchlist = [];
  }
  function saveWatchlist() { localStorage.setItem(WATCH_KEY, JSON.stringify(state.watchlist)); }

  function setUrlDate(dateStr) {
    const url = new URL(window.location.href);
    if (dateStr) url.searchParams.set("date", dateStr);
    else url.searchParams.delete("date");
    history.replaceState({}, "", url);
  }

  function ensureSearchIndex() {
    if (state.searchLoaded) return Promise.resolve(state.searchIndex);
    return fetch("data/search-index.json")
      .then((r) => r.json())
      .then((idx) => {
        state.searchIndex = Array.isArray(idx) ? idx : [];
        state.searchLoaded = true;
        el("search-index-count").textContent = state.searchIndex.length + " archived";
        return state.searchIndex;
      })
      .catch(() => {
        state.searchIndex = [];
        state.searchLoaded = true;
        return state.searchIndex;
      });
  }

  function hydrateInitialData(latest, calIdx) {
    state.latestData = latest;
    state.activeData = latest;
    state.calendarIndex = Array.isArray(calIdx) ? calIdx : [];
    state.calendarMap = {};
    state.calendarIndex.forEach((c) => { state.calendarMap[c.date] = c; });
    const newestDate = (state.calendarIndex[0] && state.calendarIndex[0].date) || latest.brief_date_ct;
    if (newestDate && /^\d{4}-\d{2}-\d{2}$/.test(newestDate)) {
      const p = newestDate.split("-").map(Number);
      state.calYear = p[0];
      state.calMonth = p[1] - 1;
    }
    const params = new URLSearchParams(window.location.search);
    const dateParam = params.get("date");
    renderAll();
    if (dateParam && /^\d{4}-\d{2}-\d{2}$/.test(dateParam)) selectDate(dateParam, true);
  }

  function initData() {
    loadWatchlist();
    renderWatchlist();
    if (window.__OT_BRIEF_DATA__) {
      hydrateInitialData(window.__OT_BRIEF_DATA__, window.__OT_CALENDAR_INDEX__ || []);
      return;
    }
    Promise.all([
      fetch("data/latest.json").then((r) => r.json()),
      fetch("data/calendar-index.json").then((r) => r.json()).catch(() => [])
    ]).then(([latest, calIdx]) => hydrateInitialData(latest, calIdx))
      .catch(() => { el("brief-meta").textContent = "No briefing data found. Run the collector first."; });
  }

  function selectDate(dateStr, skipToast) {
    state.showAll = false;
    state.showAllAdv = false;
    if (!dateStr) {
      state.selectedDate = null;
      state.activeData = state.latestData;
      setUrlDate(null);
      renderAll();
      if (!skipToast) showToast("Showing today’s brief");
      return;
    }
    const parts = dateStr.split("-").map(Number);
    state.calYear = parts[0];
    state.calMonth = parts[1] - 1;
    state.selectedDate = dateStr;
    setUrlDate(dateStr);
    fetch("data/archive/" + encodeURIComponent(dateStr) + ".json")
      .then((r) => { if (!r.ok) throw new Error("missing"); return r.json(); })
      .then((dayData) => {
        state.activeData = dayData;
        renderAll();
        if (!skipToast) showToast("Showing archive for " + formatPrettyDate(dateStr));
      })
      .catch(() => {
        ensureSearchIndex().then(() => {
          const items = state.searchIndex.filter((i) => i.published_date_ct === dateStr);
          state.activeData = {
            brief_date_ct: dateStr,
            generated_at_ct: formatPrettyDate(dateStr),
            headline: formatPrettyDate(dateStr) + " archive",
            summary: plural(items.filter((i) => i.kind === "story").length, "story", "stories"),
            takeaways: [],
            threat_level: (state.calendarMap[dateStr] || {}).threat_level || "GUARDED",
            threat_index: (state.calendarMap[dateStr] || {}).threat_index || 20,
            threat_drivers: [],
            stats: {
              story_count: items.filter((i) => i.kind === "story").length,
              advisories_count: items.filter((i) => i.kind === "advisory").length,
              kev_count: items.filter((i) => i.is_kev).length,
              sources_online: (state.latestData.stats || {}).sources_online || 0,
              sources_total: (state.latestData.stats || {}).sources_total || 0
            },
            stories: items.filter((i) => i.kind === "story"),
            advisories: items.filter((i) => i.kind === "advisory"),
            top_stories: items.filter((i) => i.kind === "story").slice(0, 5),
            priority_advisories: items.filter((i) => i.kind === "advisory").slice(0, 5),
            it_items: items.filter((i) => i.ot_class === "it"),
            source_health: state.latestData.source_health || [],
            velocity_14d: state.latestData.velocity_14d || [],
            purdue_counts: [],
            sector_counts: [],
            protocol_counts: [],
            mitre_counts: []
          };
          renderAll();
        });
      });
  }

  function archiveDatesAsc() { return state.calendarIndex.map((c) => c.date).sort(); }
  function stepArchiveDay(delta) {
    const dates = archiveDatesAsc();
    if (!dates.length) return;
    if (!state.selectedDate) {
      if (delta < 0) selectDate(dates[dates.length - 1]);
      return;
    }
    const idx = dates.indexOf(state.selectedDate);
    const next = idx + delta;
    if (next >= 0 && next < dates.length) selectDate(dates[next]);
    else if (next >= dates.length) selectDate(null);
  }

  function updateStepperUI() {
    const dates = archiveDatesAsc();
    if (!state.selectedDate) {
      el("edition-label").textContent = "Today";
      el("prev-day-btn").disabled = dates.length === 0;
      el("next-day-btn").disabled = true;
      el("jump-latest-btn").classList.add("hidden");
    } else {
      el("edition-label").textContent = formatPrettyDate(state.selectedDate);
      const idx = dates.indexOf(state.selectedDate);
      el("prev-day-btn").disabled = idx <= 0;
      el("next-day-btn").disabled = false;
      el("jump-latest-btn").classList.remove("hidden");
    }
  }

  function renderBanner() {
    const d = state.latestData || {};
    const banner = el("stale-banner");
    const health = d.source_health || [];
    const stale = health.filter((h) => h.stale).map((h) => h.name);
    const errors = health.filter((h) => h.status !== "ok").map((h) => h.name);
    const notes = [];
    if (d.stale_data) notes.push("This brief is older than 36 hours.");
    if (stale.length) notes.push("Stale feeds: " + stale.join(", ") + ".");
    if (errors.length) notes.push("Failed feeds: " + errors.join(", ") + ".");
    if (!notes.length) { banner.classList.add("hidden"); banner.textContent = ""; return; }
    banner.classList.remove("hidden");
    banner.textContent = notes.join(" ");
  }

  function renderMasthead() {
    const d = state.activeData;
    if (!d) return;
    const isLatest = !state.selectedDate;
    el("brief-kicker").textContent = isLatest ? "Daily OT cybersecurity brief" : "Archive edition";
    el("brief-title").textContent = isLatest ? "What matters today" : "OT brief for " + formatPrettyDate(state.selectedDate);
    el("brief-meta").textContent = "Updated " + (d.generated_at_ct || "") + (d.previous_brief_date_ct ? " · new since " + formatPrettyDate(d.previous_brief_date_ct) : "");
    el("brief-headline").textContent = d.headline || "";
    el("brief-summary").textContent = d.summary || "";
    const drivers = d.threat_drivers || [];
    el("driver-list").innerHTML = drivers.length
      ? drivers.map((drv) => "<li><strong>" + esc(drv.reason) + ":</strong> " + esc(drv.title) + "</li>").join("")
      : "<li>No high-weight drivers in the last 72 hours.</li>";
    const stats = d.stats || {};
    el("stat-stories").textContent = String(stats.story_count || 0);
    el("stat-advisories").textContent = String(stats.advisories_count || 0);
    el("stat-kev").textContent = String(stats.kev_count || 0);
    el("stat-sources").textContent = (stats.sources_online || 0) + "/" + (stats.sources_total || 0);
    renderGauge(d.threat_index, d.threat_level, d.threat_delta);
    updateStepperUI();
    renderBanner();
  }

  function renderGauge(score, level, delta) {
    const arc = el("gauge-arc");
    const totalLen = arc.getTotalLength();
    const clamped = Math.max(0, Math.min(100, Number(score) || 0));
    arc.style.strokeDasharray = String(totalLen);
    arc.style.strokeDashoffset = String(totalLen * (1 - clamped / 100));
    const color = level === "CRITICAL" ? "#e35d6a" : level === "HIGH" ? "#e0a14a" : level === "ELEVATED" ? "#d4af37" : "#6fbf8a";
    arc.setAttribute("stroke", color);
    el("gauge-score").textContent = String(clamped);
    const lvl = el("gauge-level");
    lvl.textContent = level || "GUARDED";
    lvl.setAttribute("fill", color);
    if (delta == null) el("gauge-delta").textContent = "72-hour meter";
    else if (delta > 0) el("gauge-delta").textContent = "Up " + delta + " from yesterday";
    else if (delta < 0) el("gauge-delta").textContent = "Down " + Math.abs(delta) + " from yesterday";
    else el("gauge-delta").textContent = "Unchanged from yesterday";
  }

  function renderWatchlist() {
    el("watch-list").innerHTML = state.watchlist.map((w) =>
      '<li><button type="button" data-watch="' + esc(w) + '" aria-label="Remove ' + esc(w) + '">' + esc(w) + " ×</button></li>"
    ).join("") || "<li class='section-note'>No saved assets yet.</li>";
    el("watch-list").querySelectorAll("button[data-watch]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.watchlist = state.watchlist.filter((w) => w !== btn.getAttribute("data-watch"));
        saveWatchlist();
        renderWatchlist();
        renderFeed();
        renderAdvisoryTable();
      });
    });
  }

  function renderCalendar() {
    el("cal-month-label").textContent = MONTH_NAMES[state.calMonth] + " " + state.calYear;
    const firstDay = new Date(state.calYear, state.calMonth, 1).getDay();
    const daysInMonth = new Date(state.calYear, state.calMonth + 1, 0).getDate();
    let html = "";
    for (let i = 0; i < firstDay; i++) html += '<div class="cal-day empty" aria-hidden="true"></div>';
    for (let day = 1; day <= daysInMonth; day++) {
      const ymd = state.calYear + "-" + String(state.calMonth + 1).padStart(2, "0") + "-" + String(day).padStart(2, "0");
      const info = state.calendarMap[ymd];
      if (info && info.total_count > 0) {
        html += '<button type="button" class="cal-day has-data' + (state.selectedDate === ymd ? " selected" : "") + '" data-date="' + ymd + '"><span>' + day + "</span></button>";
      } else {
        html += '<div class="cal-day"><span>' + day + "</span></div>";
      }
    }
    el("cal-grid").innerHTML = html;
    el("cal-grid").querySelectorAll("button.cal-day").forEach((btn) => {
      btn.addEventListener("click", () => selectDate(btn.getAttribute("data-date")));
    });
  }

  function populateVendorSelect() {
    const sel = el("vendor-select");
    const prev = state.vendor;
    const vendSet = new Set();
    const pool = getActivePool();
    pool.forEach((it) => (it.vendors || []).forEach((v) => vendSet.add(v)));
    const list = Array.from(vendSet).sort();
    sel.innerHTML = '<option value="all">All vendors</option>';
    list.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v; opt.textContent = v; sel.appendChild(opt);
    });
    sel.value = list.includes(prev) ? prev : "all";
    state.vendor = sel.value;
  }

  function getActivePool() {
    if (state.query.trim() && state.searchScope === "archive") return state.searchIndex;
    const d = state.activeData || {};
    return [...(d.stories || []), ...(d.advisories || []), ...(d.it_items || [])];
  }

  function classOk(item) {
    const cls = item.ot_class || "core_ot";
    if (state.otClass === "all") return true;
    if (state.otClass === "ops") return cls !== "it";
    return cls === state.otClass;
  }

  function applyFilters(pool, ignoreCategory) {
    const q = state.query.trim().toLowerCase();
    return pool.filter((s) => {
      if (!classOk(s)) return false;
      if (!ignoreCategory) {
        if (state.category === "stories" && s.kind !== "story") return false;
        if (state.category === "advisories" && s.kind !== "advisory") return false;
        if (["incidents", "threat-intel", "standards"].includes(state.category) && s.category !== state.category) return false;
      }
      if (state.severity === "critical" && s.severity !== "critical") return false;
      if (state.severity === "high" && s.severity !== "critical" && s.severity !== "high") return false;
      if (state.severity === "elevated" && s.severity === "info") return false;
      if (state.vendor !== "all" && !(s.vendors || []).includes(state.vendor)) return false;
      if (state.purdue && !(s.purdue_levels || []).includes(state.purdue)) return false;
      if (state.sector && !(s.sectors || []).includes(state.sector)) return false;
      if (q) {
        const hay = [s.title, s.summary, s.source, s.advisory_id, (s.cves || []).join(" "), (s.vendors || []).join(" "), (s.products || []).join(" ")].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderActiveFilters() {
    const bar = el("active-filters");
    const parts = [];
    if (state.selectedDate) parts.push("Date: " + formatPrettyDate(state.selectedDate));
    if (state.vendor !== "all") parts.push("Vendor: " + state.vendor);
    if (state.severity !== "all") parts.push("Severity: " + state.severity);
    if (state.otClass !== "ops") parts.push("Class: " + state.otClass);
    if (state.query.trim()) parts.push('Search: "' + state.query.trim() + '"');
    if (!parts.length) { bar.classList.add("hidden"); bar.innerHTML = ""; return; }
    bar.classList.remove("hidden");
    bar.innerHTML = "<span>Active filters: <strong>" + esc(parts.join(" | ")) + '</strong></span><button type="button" class="text-action" id="reset-all-filters">Reset all</button>';
    el("reset-all-filters").addEventListener("click", () => {
      state.severity = "all";
      state.vendor = "all";
      state.otClass = "ops";
      state.purdue = null;
      state.sector = null;
      state.query = "";
      state.showAll = false;
      state.showAllAdv = false;
      el("severity-select").value = "all";
      el("vendor-select").value = "all";
      el("ot-class-select").value = "ops";
      el("search-input").value = "";
      el("clear-search-btn").classList.add("hidden");
      renderAll();
    });
  }

  function metaHtml(s) {
    const parts = [
      '<span>' + esc(s.published_ct_short || s.published_date_ct || "") + "</span>",
      "<span>" + esc(s.source) + "</span>",
      '<span class="sev-' + esc(s.severity) + '">' + esc(severityLabel(s.severity)) + "</span>"
    ];
    if (s.ot_class === "boundary") parts.push("<span>IT/OT boundary</span>");
    if (s.cvss != null) parts.push("<span>CVSS " + Number(s.cvss).toFixed(1) + "</span>");
    if (s.is_kev) parts.push('<span class="sev-critical">KEV</span>');
    if (watchHit(s)) parts.push("<span>Watchlist</span>");
    return parts.join(" · ");
  }

  function cardHtml(s, featured) {
    const cls = (featured ? "lead-feature" : "story-card") + (watchHit(s) ? " watch-hit" : "");
    return '<article class="' + cls + '" data-id="' + esc(s.id) + '" tabindex="0" role="button">' +
      '<div class="meta-line">' + metaHtml(s) + "</div>" +
      '<h3 class="' + (featured ? "lead-feature-title" : "story-title") + '">' + highlight(s.title, state.query) + "</h3>" +
      '<p class="' + (featured ? "lead-feature-summary" : "story-summary") + '">' + highlight(s.summary, state.query) + "</p>" +
      '<p class="means-line"><strong>What it means for us. </strong>' + esc(s.what_it_means || "Review the source for operational relevance.") + "</p>" +
      '<div class="story-footer"><a href="' + esc(s.url) + '" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">Open source</a><span class="story-action-link">Details</span></div>' +
      "</article>";
  }

  function bindCards(root) {
    root.querySelectorAll("[data-id]").forEach((card) => {
      const open = () => openDrawer(card.getAttribute("data-id"));
      card.addEventListener("click", open);
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
      });
    });
  }

  function renderFeed() {
    const items = applyFilters(getActivePool(), false).filter((s) => s.kind === "story" || state.category !== "stories");
    items.sort((a, b) => scoreOf(b) - scoreOf(a) || String(b.published_iso || "").localeCompare(String(a.published_iso || "")));
    const defaultDaily = !state.selectedDate && !state.query.trim() && state.category === "stories";
    el("feed-heading").textContent = state.query.trim() ? "Search results" : (state.selectedDate ? "Stories on " + formatPrettyDate(state.selectedDate) : "Top stories");
    el("results-count").textContent = plural(items.length, "item", "items");
    const quiet = el("quiet-day");
    if (!items.length) {
      quiet.classList.toggle("hidden", !(state.activeData && state.activeData.quiet_day && defaultDaily));
      el("lead-grid").innerHTML = "";
      el("stream-grid").innerHTML = items.length ? "" : '<div class="empty-state">No stories match this view.</div>';
      el("show-more-wrap").classList.add("hidden");
      return;
    }
    quiet.classList.add("hidden");
    const cap = defaultDaily && !state.showAll ? 5 : (state.showAll ? items.length : 12);
    const visible = items.slice(0, cap);
    const lead = visible[0];
    const side = visible.slice(1, 5);
    const rest = visible.slice(5);
    el("lead-grid").innerHTML = cardHtml(lead, true) + '<div class="lead-stack">' + side.map((s) => cardHtml(s, false)).join("") + "</div>";
    el("stream-grid").innerHTML = rest.map((s) => cardHtml(s, false)).join("");
    if (items.length > visible.length) {
      el("show-more-wrap").classList.remove("hidden");
      el("show-more-btn").textContent = "Show more stories (" + (items.length - visible.length) + " remaining)";
    } else el("show-more-wrap").classList.add("hidden");
    bindCards(document);
  }

  function renderItList() {
    const items = ((state.activeData && state.activeData.it_items) || []);
    el("it-list").innerHTML = items.length ? items.map((s) => cardHtml(s, false)).join("") : '<div class="empty-state">No optional IT items in this view.</div>';
    bindCards(el("it-list"));
  }

  function renderPurdue() {
    const svg = el("purdue-svg");
    const counts = {};
    ((state.activeData && state.activeData.purdue_counts) || []).forEach((p) => { counts[p.level] = p; });
    let out = "";
    PURDUE_META.forEach((m) => {
      const stat = counts[m.level] || { count: 0, critical: 0 };
      out += '<g class="purdue-node" data-purdue="' + m.level + '" tabindex="0" role="button">' +
        '<rect x="' + m.x + '" y="36" width="168" height="170" rx="10" fill="#1b1f26" stroke="' + (stat.critical ? "#e35d6a" : "#3d4452") + '"/>' +
        '<text x="' + (m.x + 16) + '" y="68" fill="#d4af37" font-size="16" font-family="IBM Plex Sans, sans-serif">' + m.level + "</text>" +
        '<text x="' + (m.x + 16) + '" y="96" fill="#f3efe6" font-size="18" font-family="IBM Plex Sans, sans-serif">' + m.title + "</text>" +
        '<text x="' + (m.x + 16) + '" y="140" fill="#f3efe6" font-size="28" font-family="IBM Plex Sans, sans-serif">' + stat.count + "</text>" +
        '<text x="' + (m.x + 16) + '" y="168" fill="#b7b1a4" font-size="14" font-family="IBM Plex Sans, sans-serif">' + plural(stat.count, "item", "items").replace(/^\d+\s/, "") + "</text>" +
        "</g>";
    });
    svg.innerHTML = out;
    svg.querySelectorAll(".purdue-node").forEach((node) => {
      node.addEventListener("click", () => {
        const lvl = node.getAttribute("data-purdue");
        state.purdue = state.purdue === lvl ? null : lvl;
        renderFeed();
        renderAdvisoryTable();
      });
    });
  }

  function renderVelocity() {
    const series = ((state.activeData && state.activeData.velocity_14d) || []);
    if (!series.length) { el("velocity-chart").innerHTML = '<div class="empty-state">No trend data yet.</div>'; return; }
    const maxVal = Math.max(1, ...series.map((s) => Math.max(s.stories || 0, s.advisories || 0)));
    el("velocity-chart").innerHTML = '<div class="bar-list">' + series.slice(-7).map((s) => {
      const pct = Math.round(((s.stories || 0) / maxVal) * 100);
      return '<div class="bar-row"><span>' + esc(s.label) + '</span><span>' + (s.stories || 0) + '</span><span class="bar-track"><span class="bar-fill" style="width:' + pct + '%;background:#d4af37;"></span></span></div>';
    }).join("") + "</div>";
  }

  function renderBars(target, rows, color) {
    if (!rows.length) { el(target).innerHTML = '<div class="empty-state">No tags for this view.</div>'; return; }
    const max = Math.max(1, ...rows.map((r) => r.count));
    el(target).innerHTML = '<div class="bar-list">' + rows.slice(0, 6).map((r) => {
      const pct = Math.max(6, Math.round((r.count / max) * 100));
      return '<button type="button" class="bar-row" data-sector="' + esc(r.name) + '"><span>' + esc(r.name) + '</span><span>' + r.count + '</span><span class="bar-track"><span class="bar-fill" style="width:' + pct + '%;background:' + color + ';"></span></span></button>';
    }).join("") + "</div>";
  }

  function renderAdvisoryTable() {
    const pool = (state.query.trim() && state.searchScope === "archive")
      ? state.searchIndex.filter((i) => i.kind === "advisory")
      : ((state.activeData && state.activeData.advisories) || []);
    const items = applyFilters(pool, true);
    const dir = state.sortDir === "asc" ? 1 : -1;
    items.sort((a, b) => {
      switch (state.sortCol) {
        case "id": return String(a.advisory_id || "").localeCompare(String(b.advisory_id || "")) * dir;
        case "title": return a.title.localeCompare(b.title) * dir;
        case "vendor": return String((a.vendors || [])[0] || "").localeCompare(String((b.vendors || [])[0] || "")) * dir;
        case "cvss": return ((Number(a.cvss) || -1) - (Number(b.cvss) || -1)) * dir;
        case "kev": return (((a.is_kev ? 1 : 0) - (b.is_kev ? 1 : 0)) * dir);
        case "status": return String(a.advisory_status || "").localeCompare(String(b.advisory_status || "")) * dir;
        default: return String(a.updated_iso || a.published_iso || "").localeCompare(String(b.updated_iso || b.published_iso || "")) * dir;
      }
    });
    el("advisory-count").textContent = plural(items.length, "advisory", "advisories");
    const defaultDaily = !state.selectedDate && !state.query.trim();
    const cap = defaultDaily && !state.showAllAdv ? 5 : items.length;
    const visible = items.slice(0, cap);
    if (!visible.length) {
      el("adv-tbody").innerHTML = '<tr><td colspan="7">No advisories match this view.</td></tr>';
      el("adv-cards").innerHTML = '<div class="empty-state">No advisories match this view.</div>';
    } else {
      el("adv-tbody").innerHTML = visible.map((s) => {
        const aid = s.advisory_id || ((s.cves || [])[0]) || "Advisory";
        const vendor = (s.vendors || []).slice(0, 2).join(", ") || "Unspecified";
        const cvss = s.cvss != null ? Number(s.cvss).toFixed(1) : "N/A";
        return '<tr data-adv-id="' + esc(s.id) + '" tabindex="0" role="button">' +
          '<td class="adv-id-cell">' + esc(aid) + "</td>" +
          "<td>" + highlight(s.title, state.query) + "</td>" +
          "<td>" + esc(vendor) + "</td>" +
          "<td>" + esc(cvss) + "</td>" +
          "<td>" + (s.is_kev ? "Yes" : "No") + "</td>" +
          "<td>" + esc(s.advisory_status || "new") + "</td>" +
          "<td>" + esc(s.updated_ct || s.published_date_label || s.published_ct_short || "") + "</td></tr>";
      }).join("");
      el("adv-cards").innerHTML = visible.map((s) =>
        '<article class="adv-card' + (watchHit(s) ? " watch-hit" : "") + '" data-id="' + esc(s.id) + '" tabindex="0" role="button">' +
        '<div class="meta-line">' + metaHtml(s) + "</div>" +
        '<h3 class="story-title">' + highlight(s.title, state.query) + "</h3>" +
        "<p class=\"story-summary\">" + esc((s.vendors || []).join(", ") || "Vendor unspecified") +
        (s.cvss != null ? " · CVSS " + Number(s.cvss).toFixed(1) : "") +
        (s.epss != null ? " · EPSS " + Number(s.epss).toFixed(2) : "") + "</p>" +
        '<p class="means-line"><strong>What it means for us. </strong>' + esc(s.what_it_means || "") + "</p></article>"
      ).join("");
    }
    if (items.length > visible.length) {
      el("adv-more-wrap").classList.remove("hidden");
      el("adv-more-btn").textContent = "Show more advisories (" + (items.length - visible.length) + " remaining)";
    } else el("adv-more-wrap").classList.add("hidden");

    document.querySelectorAll("#adv-tbody tr[data-adv-id]").forEach((tr) => {
      const open = () => openDrawer(tr.getAttribute("data-adv-id"));
      tr.addEventListener("click", open);
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    });
    bindCards(el("adv-cards"));
  }

  function renderHealth() {
    const sources = (state.latestData && state.latestData.source_health) || [];
    const ok = sources.filter((h) => h.status === "ok" && !h.stale).length;
    el("health-summary").textContent = ok + " / " + sources.length + " healthy";
    el("health-grid").innerHTML = sources.map((h) => {
      const label = h.status !== "ok" ? "Error" : (h.stale ? "Stale" : "Online");
      const cls = h.status !== "ok" ? "health-err" : (h.stale ? "health-stale" : "health-ok");
      const meta = h.status !== "ok" ? (h.error || "Fetch failed") : ((h.ot_count || 0) + " kept / " + (h.raw_count || 0) + " raw · newest " + (h.newest_item_ct || "n/a"));
      return '<div class="health-cell"><div class="health-top"><span>' + esc(h.name) + '</span><span class="' + cls + '">' + label + '</span></div><div class="health-meta">' + esc(meta) + "</div></div>";
    }).join("");
  }

  function findItemById(id) {
    const pools = [state.searchIndex, (state.activeData && state.activeData.stories) || [], (state.activeData && state.activeData.advisories) || [], (state.activeData && state.activeData.it_items) || []];
    for (const pool of pools) {
      const hit = pool.find((x) => x.id === id);
      if (hit) return hit;
    }
    return null;
  }

  function openDrawer(id) {
    const s = findItemById(id);
    if (!s) return;
    state.lastFocus = document.activeElement;
    el("drawer-source").textContent = s.source + " · " + (s.kind === "advisory" ? "Advisory" : "Story");
    el("drawer-title").textContent = s.title;
    el("drawer-meta").innerHTML = metaHtml(s);
    el("drawer-means").textContent = s.what_it_means || "";
    el("drawer-summary").textContent = s.summary || "";
    const facts = [
      ["First published", s.first_published_ct || s.published_date_ct || "Unknown"],
      ["Updated", s.updated_ct || s.published_date_ct || "Unknown"],
      ["CVSS / EPSS", (s.cvss != null ? Number(s.cvss).toFixed(1) : "N/A") + " / " + (s.epss != null ? Number(s.epss).toFixed(2) : "N/A")],
      ["Vendor / product", [(s.vendors || []).join(", "), (s.products || []).join(", ")].filter(Boolean).join(" · ") || "Unspecified"],
      ["Fix / control", (s.fixed_versions || []).join(" ") || "See source advisory"],
      ["Purdue", ((s.purdue_levels || []).join(", ") || "Unknown") + (s.purdue_inferred ? " (unknown)" : "")],
      ["ATT&CK ICS", ((s.mitre_ics_tactics || []).join(", ") || "None inferred") + (s.mitre_inferred ? " (inferred)" : "")]
    ];
    el("drawer-facts").innerHTML = facts.map((pair) => '<div><span class="fact-label">' + esc(pair[0]) + '</span><span class="fact-val">' + esc(pair[1]) + "</span></div>").join("");
    if (s.cves && s.cves.length) {
      el("drawer-cves-block").classList.remove("hidden");
      el("drawer-cves").innerHTML = s.cves.map((c) => '<a class="cve-link" href="https://nvd.nist.gov/vuln/detail/' + encodeURIComponent(c) + '" target="_blank" rel="noopener noreferrer">' + esc(c) + "</a>").join("");
    } else el("drawer-cves-block").classList.add("hidden");
    if (s.corroborated_by && s.corroborated_by.length) {
      el("drawer-corrob-block").classList.remove("hidden");
      el("drawer-corrob").textContent = s.corroborated_by.join(", ");
    } else el("drawer-corrob-block").classList.add("hidden");
    el("drawer-external").href = s.url;
    el("drawer-backdrop").classList.remove("hidden");
    const drawer = el("inspector-drawer");
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    drawer.removeAttribute("inert");
    document.body.style.overflow = "hidden";
    el("drawer-close").focus();
  }

  function closeDrawer() {
    el("drawer-backdrop").classList.add("hidden");
    const drawer = el("inspector-drawer");
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    drawer.setAttribute("inert", "");
    document.body.style.overflow = "";
    if (state.lastFocus && state.lastFocus.focus) state.lastFocus.focus();
  }

  function exportBrief() {
    const d = state.activeData;
    if (!d) return;
    const lines = [
      "# MT-Lab OT Daily Brief (" + (state.selectedDate || d.brief_date_ct) + ")",
      "",
      "Threat: " + d.threat_level + " (" + d.threat_index + "/100)",
      "",
      d.headline || "",
      "",
      "## Top stories"
    ];
    (d.top_stories || d.stories || []).slice(0, 5).forEach((s) => {
      lines.push("- [" + s.title + "](" + s.url + ")");
      lines.push("  " + (s.what_it_means || s.summary || ""));
    });
    lines.push("", "## Priority advisories");
    (d.priority_advisories || d.advisories || []).slice(0, 5).forEach((s) => {
      lines.push("- [" + s.title + "](" + s.url + ")");
      lines.push("  " + (s.what_it_means || s.summary || ""));
    });
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "mt-lab-ot-brief-" + (state.selectedDate || d.brief_date_ct) + ".md";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function renderAll() {
    renderMasthead();
    renderCalendar();
    populateVendorSelect();
    renderActiveFilters();
    renderFeed();
    renderItList();
    renderPurdue();
    renderVelocity();
    renderBars("sector-chart", ((state.activeData && state.activeData.sector_counts) || []), "#d4af37");
    renderBars("matrix-chart", state.matrixMode === "protocols" ? ((state.activeData && state.activeData.protocol_counts) || []) : ((state.activeData && state.activeData.mitre_counts) || []), "#e0a14a");
    renderAdvisoryTable();
    renderHealth();
    renderWatchlist();
    window.dispatchEvent(new CustomEvent("otbrief:datechange", {
      detail: { date: state.selectedDate || (state.activeData && state.activeData.brief_date_ct) || "" }
    }));
  }

  function bindEvents() {
    el("prev-day-btn").addEventListener("click", () => stepArchiveDay(-1));
    el("next-day-btn").addEventListener("click", () => stepArchiveDay(1));
    el("jump-latest-btn").addEventListener("click", () => selectDate(null));
    el("cal-latest-btn").addEventListener("click", () => selectDate(null));
    el("cal-prev-month").addEventListener("click", () => {
      state.calMonth -= 1; if (state.calMonth < 0) { state.calMonth = 11; state.calYear -= 1; } renderCalendar();
    });
    el("cal-next-month").addEventListener("click", () => {
      state.calMonth += 1; if (state.calMonth > 11) { state.calMonth = 0; state.calYear += 1; } renderCalendar();
    });
    el("search-input").addEventListener("focus", () => { ensureSearchIndex(); });
    el("search-input").addEventListener("input", (e) => {
      state.query = e.target.value || "";
      el("clear-search-btn").classList.toggle("hidden", !state.query.trim());
      const go = () => { populateVendorSelect(); renderActiveFilters(); renderFeed(); renderAdvisoryTable(); };
      if (state.query.trim() && state.searchScope === "archive") ensureSearchIndex().then(go);
      else go();
    });
    el("clear-search-btn").addEventListener("click", () => {
      el("search-input").value = ""; state.query = ""; el("clear-search-btn").classList.add("hidden"); renderAll();
    });
    document.querySelectorAll("#scope-tabs .seg-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("#scope-tabs .seg-tab").forEach((t) => { t.classList.remove("active"); t.setAttribute("aria-selected", "false"); });
        tab.classList.add("active"); tab.setAttribute("aria-selected", "true");
        state.searchScope = tab.getAttribute("data-scope");
        renderFeed(); renderAdvisoryTable();
      });
    });
    document.querySelectorAll("#category-tabs .seg-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("#category-tabs .seg-tab").forEach((t) => { t.classList.remove("active"); t.setAttribute("aria-selected", "false"); });
        tab.classList.add("active"); tab.setAttribute("aria-selected", "true");
        state.category = tab.getAttribute("data-cat");
        state.showAll = true;
        renderFeed();
      });
    });
    el("severity-select").addEventListener("change", (e) => { state.severity = e.target.value; renderActiveFilters(); renderFeed(); renderAdvisoryTable(); });
    el("vendor-select").addEventListener("change", (e) => { state.vendor = e.target.value; renderActiveFilters(); renderFeed(); renderAdvisoryTable(); });
    el("ot-class-select").addEventListener("change", (e) => { state.otClass = e.target.value; renderActiveFilters(); renderFeed(); renderAdvisoryTable(); });
    document.querySelectorAll("[data-matrix]").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("[data-matrix]").forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        state.matrixMode = tab.getAttribute("data-matrix");
        renderBars("matrix-chart", state.matrixMode === "protocols" ? ((state.activeData && state.activeData.protocol_counts) || []) : ((state.activeData && state.activeData.mitre_counts) || []), "#e0a14a");
      });
    });
    el("show-more-btn").addEventListener("click", () => { state.showAll = true; renderFeed(); });
    el("adv-more-btn").addEventListener("click", () => { state.showAllAdv = true; renderAdvisoryTable(); });
    document.querySelectorAll(".sort-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const col = btn.getAttribute("data-sort");
        if (state.sortCol === col) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        else { state.sortCol = col; state.sortDir = "desc"; }
        renderAdvisoryTable();
      });
    });
    el("watch-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const val = (el("watch-input").value || "").trim();
      if (!val) return;
      if (!state.watchlist.includes(val)) state.watchlist.push(val);
      el("watch-input").value = "";
      saveWatchlist();
      renderWatchlist();
      renderFeed();
      renderAdvisoryTable();
    });
    el("export-btn").addEventListener("click", exportBrief);
    el("drawer-close").addEventListener("click", closeDrawer);
    el("drawer-backdrop").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeDrawer();
      if (e.key === "/" && document.activeElement !== el("search-input") && !["INPUT", "TEXTAREA", "SELECT"].includes((document.activeElement || {}).tagName)) {
        e.preventDefault(); el("search-input").focus();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => { bindEvents(); initData(); });
})();
