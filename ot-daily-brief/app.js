(function () {
  "use strict";

  const PURDUE_META = [
    { level: "L4/5", title: "Enterprise & IT", sub: "ERP, Cloud, Policy", x: 16, color: "#38bdf8" },
    { level: "L3.5", title: "Industrial DMZ", sub: "Firewalls, VPN, Diodes", x: 216, color: "#60a5fa" },
    { level: "L3", title: "Site Operations", sub: "Historian, MES, AD", x: 416, color: "#a78bfa" },
    { level: "L2", title: "Supervisory", sub: "SCADA, HMI, EWS", x: 616, color: "#f59e0b" },
    { level: "L1", title: "Basic Control", sub: "PLCs, RTUs, DCS", x: 816, color: "#fb923c" },
    { level: "L0", title: "Physical Process", sub: "Sensors, SIS, Valves", x: 1016, color: "#f43f5e" }
  ];

  const CATEGORY_LABELS = {
    stories: "News stories",
    incidents: "Incidents & attacks",
    "threat-intel": "Threat intel",
    standards: "Standards & policy",
    advisories: "Advisories & KEVs",
    all: "All items"
  };

  const MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
  ];

  const state = {
    latestData: null,
    activeData: null,
    selectedDate: null, // null means rolling latest edition
    calendarIndex: [],
    calendarMap: {},
    searchIndex: [],
    calYear: 2026,
    calMonth: 11, // 0-indexed
    searchScope: "archive",
    category: "stories",
    severity: "all",
    vendor: "all",
    purdue: null,
    sector: null,
    query: "",
    matrixMode: "protocols",
    sortCol: "date",
    sortDir: "desc",
    showAll: false
  };

  function el(id) {
    return document.getElementById(id);
  }

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function highlight(text, query) {
    const safe = esc(text);
    const q = (query || "").trim();
    if (!q || q.length < 2) return safe;
    const escaped = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    try {
      return safe.replace(new RegExp("(" + escaped + ")", "gi"), "<mark>$1</mark>");
    } catch (_e) {
      return safe;
    }
  }

  function formatPrettyDate(ymd) {
    if (!ymd || !/^\d{4}-\d{2}-\d{2}$/.test(ymd)) return ymd || "";
    const parts = ymd.split("-").map(Number);
    return MONTH_NAMES[parts[1] - 1].slice(0, 3) + " " + parts[2] + ", " + parts[0];
  }

  function showToast(msg) {
    const t = el("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => t.classList.add("hidden"), 2600);
  }

  function animateNumber(node, target) {
    if (!node) return;
    const end = Number(target) || 0;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      node.textContent = String(end);
      return;
    }
    const startTime = performance.now();
    const duration = 600;
    function step(now) {
      const p = Math.min(1, (now - startTime) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      node.textContent = String(Math.round(end * eased));
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function severityLabel(sev) {
    if (sev === "critical") return "Critical";
    if (sev === "high") return "High";
    if (sev === "elevated") return "Elevated";
    return "Info";
  }

  function buildDayFallbackFromSearch(dateStr) {
    const items = state.searchIndex.filter((i) => i.published_date_ct === dateStr);
    const stories = items.filter((i) => i.kind === "story");
    const advisories = items.filter((i) => i.kind === "advisory");
    const latest = state.latestData || {};
    const kevCount = items.filter((i) => i.is_kev).length;
    const critCount = items.filter((i) => i.severity === "critical").length;
    const highCount = items.filter((i) => i.severity === "high").length;

    const purdueOrder = ["L4/5", "L3.5", "L3", "L2", "L1", "L0"];
    const pCounts = {};
    purdueOrder.forEach((l) => { pCounts[l] = { level: l, count: 0, critical: 0, high: 0 }; });
    const secMap = {};
    const protoMap = {};
    const mitreMap = {};
    const vendMap = {};
    items.forEach((it) => {
      (it.purdue_levels || []).forEach((l) => {
        if (pCounts[l]) {
          pCounts[l].count += 1;
          if (it.severity === "critical") pCounts[l].critical += 1;
          else if (it.severity === "high") pCounts[l].high += 1;
        }
      });
      (it.sectors || []).forEach((s) => { secMap[s] = (secMap[s] || 0) + 1; });
      (it.protocols || []).forEach((p) => { protoMap[p] = (protoMap[p] || 0) + 1; });
      (it.mitre_ics_tactics || []).forEach((m) => { mitreMap[m] = (mitreMap[m] || 0) + 1; });
      (it.vendors || []).forEach((v) => { vendMap[v] = (vendMap[v] || 0) + 1; });
    });

    const calMeta = state.calendarMap[dateStr] || {};
    const topItem = stories[0] || advisories[0];
    return {
      is_rolling_latest: false,
      brief_date_ct: dateStr,
      generated_at_ct: latest.generated_at_ct || formatPrettyDate(dateStr),
      threat_level: calMeta.threat_level || "ELEVATED",
      threat_index: calMeta.threat_index || Math.min(95, 25 + critCount * 8 + highCount * 3),
      headline: formatPrettyDate(dateStr) + " archive: " + stories.length + " OT/ICS news stories and " + advisories.length + " advisories (" + kevCount + " KEV matches).",
      takeaways: [
        topItem ? ("Top headline: " + topItem.title + " (" + topItem.source + ").") : "No archived headlines for this day.",
        "Captured " + stories.length + " news stories and " + advisories.length + " technical advisories."
      ],
      stats: {
        total_signals: items.length,
        story_count: stories.length,
        advisories_count: advisories.length,
        kev_count: kevCount,
        critical_count: critCount,
        high_count: highCount,
        sources_online: (latest.stats && latest.stats.sources_online) || 0,
        sources_total: (latest.stats && latest.stats.sources_total) || 0
      },
      velocity_14d: latest.velocity_14d || [],
      purdue_counts: purdueOrder.map((l) => pCounts[l]),
      sector_counts: Object.entries(secMap).map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count),
      protocol_counts: Object.entries(protoMap).map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count),
      mitre_counts: Object.entries(mitreMap).map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count),
      vendors: Object.entries(vendMap).sort((a, b) => b[1] - a[1]).map((e) => e[0]),
      source_health: latest.source_health || [],
      stories,
      advisories
    };
  }

  function hydrateInitialData(latest, calIdx, searchIdx) {
    state.latestData = latest;
    state.activeData = latest;
    state.calendarIndex = Array.isArray(calIdx) ? calIdx : [];
    state.calendarMap = {};
    state.calendarIndex.forEach((c) => { state.calendarMap[c.date] = c; });
    state.searchIndex = Array.isArray(searchIdx) ? searchIdx : [];

    // Open calendar on the month containing the most recent archived day
    const newestDate = (state.calendarIndex[0] && state.calendarIndex[0].date) || latest.latest_story_date_ct || latest.brief_date_ct;
    if (newestDate && /^\d{4}-\d{2}-\d{2}$/.test(newestDate)) {
      const p = newestDate.split("-").map(Number);
      state.calYear = p[0];
      state.calMonth = p[1] - 1;
    }

    el("search-index-count").textContent = state.searchIndex.length + " archived";
    renderAll();
  }

  function initData() {
    if (window.__OT_BRIEF_DATA__) {
      hydrateInitialData(
        window.__OT_BRIEF_DATA__,
        window.__OT_CALENDAR_INDEX__ || [],
        window.__OT_SEARCH_INDEX__ || []
      );
      return;
    }
    Promise.all([
      fetch("data/latest.json").then((r) => r.json()),
      fetch("data/calendar-index.json").then((r) => r.json()).catch(() => []),
      fetch("data/search-index.json").then((r) => r.json()).catch(() => [])
    ])
      .then(([latest, calIdx, searchIdx]) => hydrateInitialData(latest, calIdx, searchIdx))
      .catch(() => {
        el("brief-meta").textContent = "No briefing data found. Run ot-daily-brief/scripts/build_brief.py first.";
      });
  }

  function selectDate(dateStr) {
    state.showAll = false;
    if (!dateStr) {
      state.selectedDate = null;
      state.activeData = state.latestData;
      renderAll();
      showToast("Switched to latest rolling brief");
      return;
    }

    const parts = dateStr.split("-").map(Number);
    state.calYear = parts[0];
    state.calMonth = parts[1] - 1;
    state.selectedDate = dateStr;

    fetch("data/archive/" + encodeURIComponent(dateStr) + ".json")
      .then((r) => {
        if (!r.ok) throw new Error("fetch failed");
        return r.json();
      })
      .then((dayData) => {
        state.activeData = dayData;
        renderAll();
        showToast("Showing brief for " + formatPrettyDate(dateStr));
      })
      .catch(() => {
        state.activeData = buildDayFallbackFromSearch(dateStr);
        renderAll();
        showToast("Showing brief for " + formatPrettyDate(dateStr));
      });
  }

  function getSortedArchiveDatesAsc() {
    return state.calendarIndex.map((c) => c.date).sort();
  }

  function stepArchiveDay(delta) {
    const dates = getSortedArchiveDatesAsc();
    if (!dates.length) return;
    if (!state.selectedDate) {
      if (delta < 0) selectDate(dates[dates.length - 1]);
      return;
    }
    const idx = dates.indexOf(state.selectedDate);
    if (idx === -1) {
      selectDate(dates[dates.length - 1]);
      return;
    }
    const nextIdx = idx + delta;
    if (nextIdx >= 0 && nextIdx < dates.length) {
      selectDate(dates[nextIdx]);
    } else if (nextIdx >= dates.length) {
      selectDate(null);
    }
  }

  function updateStepperUI() {
    const dates = getSortedArchiveDatesAsc();
    const label = el("edition-label");
    const prevBtn = el("prev-day-btn");
    const nextBtn = el("next-day-btn");
    const latestBtn = el("jump-latest-btn");
    const calLatestBtn = el("cal-latest-btn");

    if (!state.selectedDate) {
      label.textContent = "Latest brief";
      prevBtn.disabled = dates.length === 0;
      nextBtn.disabled = true;
      latestBtn.classList.add("hidden");
      calLatestBtn.classList.add("hidden");
    } else {
      label.textContent = formatPrettyDate(state.selectedDate);
      const idx = dates.indexOf(state.selectedDate);
      prevBtn.disabled = idx <= 0;
      nextBtn.disabled = false;
      latestBtn.classList.remove("hidden");
      calLatestBtn.classList.remove("hidden");
    }
  }

  function renderMasthead() {
    const d = state.activeData;
    if (!d) return;
    const isLatest = !state.selectedDate;
    el("brief-title").textContent = isLatest
      ? "Daily OT Cybersecurity News Brief"
      : "OT News Brief for " + formatPrettyDate(state.selectedDate);

    el("brief-meta").textContent = isLatest
      ? ("Updated " + d.generated_at_ct + " | " + state.calendarIndex.length + " archived days on calendar")
      : ("Archived edition | " + d.stats.story_count + " news stories & " + d.stats.advisories_count + " advisories");

    el("brief-headline").textContent = d.headline;
    el("takeaways-list").innerHTML = (d.takeaways || []).map((t) => "<li>" + esc(t) + "</li>").join("");

    animateNumber(el("stat-stories"), d.stats.story_count);
    animateNumber(el("stat-advisories"), d.stats.advisories_count);
    animateNumber(el("stat-kev"), d.stats.kev_count);
    el("stat-sources").textContent = d.stats.sources_online + "/" + d.stats.sources_total;

    renderGauge(d.threat_index, d.threat_level);
    updateStepperUI();
  }

  function renderGauge(score, level) {
    const ticksGroup = el("gauge-ticks");
    if (ticksGroup && !ticksGroup.hasChildNodes()) {
      const cx = 90;
      const cy = 84;
      const rIn = 74;
      const rOut = 79;
      let html = "";
      for (let i = 0; i <= 18; i++) {
        const rad = ((150 + (240 * i) / 18) * Math.PI) / 180;
        const x1 = (cx + Math.cos(rad) * rIn).toFixed(1);
        const y1 = (cy + Math.sin(rad) * rIn).toFixed(1);
        const x2 = (cx + Math.cos(rad) * rOut).toFixed(1);
        const y2 = (cy + Math.sin(rad) * rOut).toFixed(1);
        html += '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="#283750" stroke-width="' + (i % 6 === 0 ? 2 : 1) + '" stroke-linecap="round"/>';
      }
      ticksGroup.innerHTML = html;
    }

    const arc = el("gauge-arc");
    if (!arc) return;
    const totalLen = arc.getTotalLength();
    const clamped = Math.max(0, Math.min(100, Number(score) || 0));
    arc.style.strokeDasharray = String(totalLen);
    arc.style.strokeDashoffset = String(totalLen);
    arc.style.transition = "stroke-dashoffset 820ms cubic-bezier(0.22, 1, 0.36, 1)";
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        arc.style.strokeDashoffset = String(totalLen * (1 - clamped / 100));
      });
    });

    animateNumber(el("gauge-score"), clamped);
    const lvlEl = el("gauge-level");
    lvlEl.textContent = level || "GUARDED";
    const color = level === "CRITICAL" ? "#f43f5e" : level === "HIGH" ? "#f59e0b" : level === "ELEVATED" ? "#38bdf8" : "#34d399";
    lvlEl.setAttribute("fill", color);
  }

  function renderCalendar() {
    el("cal-month-label").textContent = MONTH_NAMES[state.calMonth] + " " + state.calYear;
    const grid = el("cal-grid");
    const firstDay = new Date(state.calYear, state.calMonth, 1).getDay();
    const daysInMonth = new Date(state.calYear, state.calMonth + 1, 0).getDate();

    let html = "";
    for (let i = 0; i < firstDay; i++) {
      html += '<div class="cal-day empty" aria-hidden="true"></div>';
    }

    for (let day = 1; day <= daysInMonth; day++) {
      const mm = String(state.calMonth + 1).padStart(2, "0");
      const dd = String(day).padStart(2, "0");
      const ymd = state.calYear + "-" + mm + "-" + dd;
      const info = state.calendarMap[ymd];
      const isSelected = state.selectedDate === ymd;

      if (info && info.total_count > 0) {
        const dots =
          (info.story_count > 0 ? '<i class="cal-dot cal-dot-news"></i>' : "") +
          (info.advisory_count > 0 ? '<i class="cal-dot cal-dot-adv"></i>' : "") +
          (info.critical_count > 0 ? '<i class="cal-dot cal-dot-crit"></i>' : "");
        const titleTxt = formatPrettyDate(ymd) + ": " + info.story_count + " stories, " + info.advisory_count + " advisories";
        html += '<button type="button" class="cal-day has-data' + (isSelected ? " selected" : "") + '" data-date="' + ymd + '" title="' + esc(titleTxt) + '" aria-label="' + esc(titleTxt) + '">' +
          '<span>' + day + '</span><span class="cal-dots">' + dots + '</span></button>';
      } else {
        html += '<div class="cal-day" aria-label="' + esc(formatPrettyDate(ymd)) + ', no archived items"><span>' + day + '</span></div>';
      }
    }

    grid.innerHTML = html;
    const preview = el("cal-preview");
    grid.querySelectorAll("button.cal-day").forEach((btn) => {
      const ymd = btn.getAttribute("data-date");
      const info = state.calendarMap[ymd];
      btn.addEventListener("click", () => selectDate(ymd));
      btn.addEventListener("mouseenter", () => {
        if (!info) return;
        preview.textContent = formatPrettyDate(ymd) + " (" + info.story_count + " stories, " + info.advisory_count + " advisories): " + (info.top_story_title || "");
      });
    });
  }

  function populateVendorSelect() {
    const sel = el("vendor-select");
    const prev = state.vendor;
    const vendSet = new Set();
    const pool = (state.searchScope === "archive" && state.query.trim()) ? state.searchIndex : ((state.activeData && [...(state.activeData.stories || []), ...(state.activeData.advisories || [])]) || []);
    pool.forEach((it) => (it.vendors || []).forEach((v) => vendSet.add(v)));
    const list = Array.from(vendSet).sort();

    sel.innerHTML = '<option value="all">All vendors</option>';
    list.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      sel.appendChild(opt);
    });
    sel.value = list.includes(prev) ? prev : "all";
    state.vendor = sel.value;
  }

  function getActivePool() {
    if (state.query.trim() && state.searchScope === "archive") {
      return state.searchIndex;
    }
    const d = state.activeData;
    if (!d) return [];
    return [...(d.stories || []), ...(d.advisories || [])];
  }

  function applyFilters(pool, ignoreCategory) {
    const q = state.query.trim().toLowerCase();
    return pool.filter((s) => {
      if (!ignoreCategory) {
        if (state.category === "stories" && s.kind !== "story") return false;
        else if (state.category === "advisories" && s.kind !== "advisory") return false;
        else if (["incidents", "threat-intel", "standards"].includes(state.category) && s.category !== state.category) return false;
      }
      if (state.severity === "critical" && s.severity !== "critical") return false;
      if (state.severity === "high" && s.severity !== "critical" && s.severity !== "high") return false;
      if (state.severity === "elevated" && s.severity === "info") return false;
      if (state.vendor !== "all" && !(s.vendors || []).includes(state.vendor)) return false;
      if (state.purdue && !(s.purdue_levels || []).includes(state.purdue)) return false;
      if (state.sector && !(s.sectors || []).includes(state.sector)) return false;
      if (q) {
        const hay = [
          s.title, s.summary, s.source, s.advisory_id, s.published_date_ct,
          (s.cves || []).join(" "),
          (s.vendors || []).join(" "),
          (s.protocols || []).join(" "),
          (s.sectors || []).join(" "),
          (s.mitre_ics_tactics || []).join(" ")
        ].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderActiveFilters() {
    const bar = el("active-filters");
    const parts = [];
    if (state.selectedDate) parts.push("Date: " + formatPrettyDate(state.selectedDate));
    if (state.purdue) parts.push("Purdue: " + state.purdue);
    if (state.sector) parts.push("Sector: " + state.sector);
    if (state.vendor !== "all") parts.push("Vendor: " + state.vendor);
    if (state.severity !== "all") parts.push("Severity: " + state.severity);
    if (state.query.trim()) parts.push('Search (' + (state.searchScope === "archive" ? "All archive" : "Selected view") + '): "' + state.query.trim() + '"');
    if (!parts.length) {
      bar.classList.add("hidden");
      bar.innerHTML = "";
      return;
    }
    bar.classList.remove("hidden");
    bar.innerHTML = "<span>Active filters: <strong>" + esc(parts.join(" | ")) + '</strong></span><button type="button" class="text-action" id="reset-all-filters">Reset all</button>';
    el("reset-all-filters").addEventListener("click", () => {
      state.severity = "all";
      state.vendor = "all";
      state.purdue = null;
      state.sector = null;
      state.query = "";
      state.showAll = false;
      el("severity-select").value = "all";
      el("vendor-select").value = "all";
      el("search-input").value = "";
      el("clear-search-btn").classList.add("hidden");
      if (state.selectedDate) {
        selectDate(null);
        return;
      }
      renderPurdueTopology();
      renderSectorChart();
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });
  }

  function metaHtml(s, showFullDate) {
    const dateTxt = showFullDate ? formatPrettyDate(s.published_date_ct) : s.published_ct_short;
    const parts = [
      '<span class="meta-date">' + esc(dateTxt) + '</span>',
      '<span class="meta-sep">/</span><span>' + esc(s.source) + '</span>',
      '<span class="meta-sep">/</span><span class="sev-' + esc(s.severity) + '">' + esc(severityLabel(s.severity)) + '</span>'
    ];
    if (s.cvss != null) parts.push('<span class="meta-sep">/</span><span>CVSS ' + Number(s.cvss).toFixed(1) + '</span>');
    if (s.is_kev) parts.push('<span class="meta-sep">/</span><span class="sev-critical">KEV</span>');
    return parts.join("");
  }

  function renderFeed() {
    const items = applyFilters(getActivePool(), false);
    // Keep newest dates first across search results & rolling latest
    items.sort((a, b) => (b.published_date_ct + b.score + b.published_iso).localeCompare(a.published_date_ct + a.score + a.published_iso));

    const showFullDate = Boolean(state.query.trim() && state.searchScope === "archive") || !state.selectedDate;
    const headingBase = CATEGORY_LABELS[state.category] || "Briefings";
    el("feed-heading").textContent = state.query.trim()
      ? ('Search results in ' + headingBase.toLowerCase())
      : (state.selectedDate ? (headingBase + " on " + formatPrettyDate(state.selectedDate)) : ("Top " + headingBase.toLowerCase()));
    el("results-count").textContent = items.length + (items.length === 1 ? " item" : " items");

    const leadGrid = el("lead-grid");
    const streamGrid = el("stream-grid");
    const showMoreWrap = el("show-more-wrap");

    if (!items.length) {
      leadGrid.innerHTML = "";
      streamGrid.innerHTML = '<div class="empty-state">No stories match your search or filters. Try switching search scope to "All archive" or pick another date on the calendar.</div>';
      showMoreWrap.classList.add("hidden");
      return;
    }

    const lead = items[0];
    const side = items.slice(1, 5);
    const limit = state.showAll ? items.length : 29;
    const rest = items.slice(5, limit);

    leadGrid.innerHTML =
      '<article class="lead-feature" data-id="' + esc(lead.id) + '" tabindex="0" role="button">' +
      '<div>' +
      '<div class="meta-line">' + metaHtml(lead, showFullDate) + '</div>' +
      '<h3 class="lead-feature-title">' + highlight(lead.title, state.query) + '</h3>' +
      '<p class="lead-feature-summary">' + highlight(lead.summary, state.query) + '</p>' +
      '</div>' +
      '<div class="story-footer">' +
      '<span>' + esc((lead.sectors || []).slice(0, 2).join(", ")) + ' | Purdue ' + esc((lead.purdue_levels || []).slice(0, 2).join(", ")) + '</span>' +
      '<span class="story-action-link">Read brief</span>' +
      '</div></article>' +
      '<div class="lead-stack">' +
      side.map((s) =>
        '<article class="lead-item" data-id="' + esc(s.id) + '" tabindex="0" role="button">' +
        '<div class="meta-line">' + metaHtml(s, showFullDate) + '</div>' +
        '<h3 class="lead-item-title">' + highlight(s.title, state.query) + '</h3>' +
        '<p class="lead-item-sub">' + highlight(s.summary, state.query) + '</p>' +
        '</article>'
      ).join("") +
      '</div>';

    streamGrid.innerHTML = rest.map((s) =>
      '<article class="story-card" data-id="' + esc(s.id) + '" tabindex="0" role="button">' +
      '<div>' +
      '<div class="meta-line">' + metaHtml(s, showFullDate) + '</div>' +
      '<h3 class="story-title">' + highlight(s.title, state.query) + '</h3>' +
      '<p class="story-summary">' + highlight(s.summary, state.query) + '</p>' +
      '</div>' +
      '<div class="story-footer">' +
      '<span>' + esc((s.sectors || [])[0] || "Cross-Sector OT") + ' | ' + (s.read_minutes || 1) + ' min read</span>' +
      '<span class="story-action-link">Details</span>' +
      '</div></article>'
    ).join("");

    if (items.length > limit) {
      showMoreWrap.classList.remove("hidden");
      el("show-more-btn").textContent = "Show all " + items.length + " matching items";
    } else {
      showMoreWrap.classList.add("hidden");
    }

    document.querySelectorAll("[data-id]").forEach((card) => {
      const open = () => openDrawer(card.getAttribute("data-id"));
      card.addEventListener("click", open);
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
    });
  }

  function renderPurdueTopology() {
    const svg = el("purdue-svg");
    if (!svg || !state.activeData) return;
    const countsByLevel = {};
    (state.activeData.purdue_counts || []).forEach((p) => { countsByLevel[p.level] = p; });
    const maxCount = Math.max(1, ...PURDUE_META.map((m) => (countsByLevel[m.level] ? countsByLevel[m.level].count : 0)));

    let out = '<defs><filter id="packetGlow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="2.5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>';
    out += '<rect x="198" y="20" width="204" height="236" rx="14" fill="rgba(56,189,248,0.03)" stroke="rgba(56,189,248,0.18)" stroke-dasharray="5 6"/>';
    out += '<text x="300" y="42" text-anchor="middle" fill="#60a5fa" font-family="Inter, sans-serif" font-size="13" font-weight="500">IT / OT boundary</text>';

    for (let i = 0; i < PURDUE_META.length - 1; i++) {
      const a = PURDUE_META[i];
      const b = PURDUE_META[i + 1];
      const x1 = a.x + 168;
      const x2 = b.x;
      const yMid = 140;
      const dur = (1.9 + i * 0.25).toFixed(2) + "s";
      out += '<line x1="' + x1 + '" y1="' + yMid + '" x2="' + x2 + '" y2="' + yMid + '" stroke="#1e2d45" stroke-width="4" stroke-linecap="round"/>';
      out += '<path d="M ' + x1 + ' ' + yMid + ' L ' + x2 + ' ' + yMid + '" fill="none" stroke="' + b.color + '" stroke-width="2" class="conduit-flow" opacity="0.85"/>';
      out += '<circle r="3.8" fill="' + b.color + '" filter="url(#packetGlow)"><animateMotion dur="' + dur + '" repeatCount="indefinite" path="M ' + x1 + ' ' + yMid + ' L ' + x2 + ' ' + yMid + '"/></circle>';
    }

    PURDUE_META.forEach((m) => {
      const stat = countsByLevel[m.level] || { count: 0, critical: 0, high: 0 };
      const barW = Math.round(136 * (stat.count / maxCount));
      const isSelected = state.purdue === m.level;
      const isDimmed = state.purdue && !isSelected;
      const heatStroke = stat.critical > 0 ? "#f43f5e" : stat.high > 0 ? "#f59e0b" : "#24344d";
      const cls = "purdue-node" + (isSelected ? " active" : "") + (isDimmed ? " dimmed" : "");
      out += '<g class="' + cls + '" data-purdue="' + esc(m.level) + '" role="button" tabindex="0">' +
        '<rect class="node-bg" x="' + m.x + '" y="62" width="168" height="156" rx="12" fill="#0d1727" stroke="' + (isSelected ? "#38bdf8" : heatStroke) + '" stroke-width="' + (isSelected ? 2.4 : 1.3) + '"/>' +
        '<rect x="' + m.x + '" y="62" width="168" height="4" rx="2" fill="' + m.color + '" opacity="0.9"/>' +
        '<text x="' + (m.x + 16) + '" y="92" fill="' + m.color + '" font-family="Space Grotesk, sans-serif" font-size="14" font-weight="700">' + esc(m.level) + '</text>' +
        '<text x="' + (m.x + 16) + '" y="114" fill="#edf2f8" font-family="Space Grotesk, sans-serif" font-size="16" font-weight="600">' + esc(m.title) + '</text>' +
        '<text x="' + (m.x + 16) + '" y="134" fill="#8fa2bc" font-family="Inter, sans-serif" font-size="13">' + esc(m.sub) + '</text>' +
        '<text x="' + (m.x + 16) + '" y="172" fill="#edf2f8" font-family="Space Grotesk, sans-serif" font-size="28" font-weight="700" style="font-variant-numeric: tabular-nums;">' + stat.count + '</text>' +
        '<text x="' + (m.x + 16 + (stat.count >= 10 ? 40 : 24)) + '" y="170" fill="#8fa2bc" font-family="Inter, sans-serif" font-size="13">' + (stat.count === 1 ? "item" : "items") + '</text>' +
        '<rect x="' + (m.x + 16) + '" y="186" width="136" height="6" rx="3" fill="#18263b"/>' +
        '<rect x="' + (m.x + 16) + '" y="186" width="' + barW + '" height="6" rx="3" fill="' + m.color + '"/>' +
        '<text x="' + (m.x + 16) + '" y="207" fill="' + (stat.critical > 0 ? "#f43f5e" : "#788aa3") + '" font-family="Inter, sans-serif" font-size="13">' +
        (stat.critical > 0 ? stat.critical + " critical" : stat.high > 0 ? stat.high + " high" : "No critical alerts") +
        '</text></g>';
    });

    svg.innerHTML = out;
    svg.querySelectorAll(".purdue-node").forEach((node) => {
      const toggle = () => {
        const lvl = node.getAttribute("data-purdue");
        state.purdue = state.purdue === lvl ? null : lvl;
        renderPurdueTopology();
        renderActiveFilters();
        renderFeed();
        renderAdvisoryTable();
      };
      node.addEventListener("click", toggle);
      node.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggle();
        }
      });
    });
    el("clear-purdue-btn").classList.toggle("hidden", !state.purdue);
  }

  function renderVelocityChart() {
    const box = el("velocity-chart");
    const d = state.activeData;
    const series = (d && d.velocity_14d) || [];
    if (!series.length) {
      box.innerHTML = '<div class="empty-state">No 14-day trend data yet.</div>';
      return;
    }

    const w = 420;
    const h = 200;
    const padL = 32;
    const padR = 14;
    const padT = 16;
    const padB = 34;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const maxVal = Math.max(4, ...series.map((s) => Math.max(s.stories || 0, s.advisories || 0)));

    const mkPts = (key) => series.map((s, i) => ({
      x: padL + (series.length === 1 ? plotW / 2 : (i * plotW) / (series.length - 1)),
      y: padT + plotH - ((s[key] || 0) / maxVal) * plotH,
      s
    }));
    const ptsStories = mkPts("stories");
    const ptsAdv = mkPts("advisories");

    function smoothPath(pts) {
      if (pts.length < 2) return "";
      let path = "M " + pts[0].x.toFixed(1) + " " + pts[0].y.toFixed(1);
      for (let i = 0; i < pts.length - 1; i++) {
        const cx = ((pts[i].x + pts[i + 1].x) / 2).toFixed(1);
        path += " C " + cx + " " + pts[i].y.toFixed(1) + ", " + cx + " " + pts[i + 1].y.toFixed(1) + ", " + pts[i + 1].x.toFixed(1) + " " + pts[i + 1].y.toFixed(1);
      }
      return path;
    }

    const stLine = smoothPath(ptsStories);
    const stArea = stLine + " L " + ptsStories[ptsStories.length - 1].x.toFixed(1) + " " + (padT + plotH) + " L " + ptsStories[0].x.toFixed(1) + " " + (padT + plotH) + " Z";
    const advLine = smoothPath(ptsAdv);

    let gridSvg = "";
    for (let g = 0; g <= 3; g++) {
      const val = Math.round((maxVal * g) / 3);
      const y = (padT + plotH - (g * plotH) / 3).toFixed(1);
      gridSvg += '<line x1="' + padL + '" y1="' + y + '" x2="' + (w - padR) + '" y2="' + y + '" stroke="#192539" stroke-width="1"/>';
      gridSvg += '<text x="' + (padL - 8) + '" y="' + (Number(y) + 4) + '" text-anchor="end" fill="#788aa3" font-family="Inter, sans-serif" font-size="13">' + val + '</text>';
    }

    let labelsSvg = "";
    ptsStories.forEach((p, idx) => {
      if (idx % 4 === 0 || idx === ptsStories.length - 1) {
        labelsSvg += '<text x="' + p.x.toFixed(1) + '" y="' + (h - 10) + '" text-anchor="middle" fill="#8fa2bc" font-family="Inter, sans-serif" font-size="13">' + esc(p.s.label) + '</text>';
      }
    });

    box.innerHTML =
      '<svg viewBox="0 0 ' + w + ' ' + h + '" width="100%" height="200" role="img" aria-label="14-day OT story and advisory velocity">' +
      '<defs><linearGradient id="velFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#38bdf8" stop-opacity="0.32"/><stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/></linearGradient></defs>' +
      gridSvg +
      '<path d="' + stArea + '" fill="url(#velFill)"/>' +
      '<path id="vel-line-st" d="' + stLine + '" fill="none" stroke="#38bdf8" stroke-width="2.4" stroke-linecap="round"/>' +
      '<path id="vel-line-adv" d="' + advLine + '" fill="none" stroke="#f59e0b" stroke-width="2" stroke-linecap="round"/>' +
      ptsStories.map((p) => '<circle cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="' + (state.selectedDate === p.s.date ? 5 : 3) + '" fill="#38bdf8"/>').join("") +
      ptsStories.map((p, i) => '<rect x="' + (p.x - plotW / (series.length * 2)).toFixed(1) + '" y="' + padT + '" width="' + (plotW / series.length).toFixed(1) + '" height="' + plotH + '" fill="transparent" data-idx="' + i + '" class="vel-hit"/>').join("") +
      labelsSvg +
      '</svg><div class="chart-tooltip hidden" id="vel-tooltip"></div>';

    ["vel-line-st", "vel-line-adv"].forEach((lid) => {
      const p = el(lid);
      if (!p || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      const len = p.getTotalLength();
      p.style.strokeDasharray = String(len);
      p.style.strokeDashoffset = String(len);
      p.style.transition = "stroke-dashoffset 820ms cubic-bezier(0.22, 1, 0.36, 1)";
      requestAnimationFrame(() => requestAnimationFrame(() => { p.style.strokeDashoffset = "0"; }));
    });

    const tip = el("vel-tooltip");
    box.querySelectorAll(".vel-hit").forEach((rect) => {
      const idx = Number(rect.getAttribute("data-idx"));
      const pt = ptsStories[idx];
      rect.addEventListener("mouseenter", () => {
        tip.innerHTML = "<strong>" + esc(pt.s.label) + "</strong><br>Stories: " + pt.s.stories + " | Advisories: " + pt.s.advisories;
        tip.style.left = Math.min(230, Math.max(8, (pt.x / w) * box.clientWidth - 40)) + "px";
        tip.style.top = "6px";
        tip.classList.remove("hidden");
      });
      rect.addEventListener("mouseleave", () => tip.classList.add("hidden"));
      rect.addEventListener("click", () => {
        if (state.calendarMap[pt.s.date]) selectDate(pt.s.date);
      });
    });
  }

  function renderSectorChart() {
    const box = el("sector-chart");
    const rows = ((state.activeData && state.activeData.sector_counts) || []).slice(0, 6);
    if (!rows.length) {
      box.innerHTML = '<div class="empty-state">No sector exposure data for this day.</div>';
      return;
    }
    const max = Math.max(1, ...rows.map((r) => r.count));
    box.innerHTML = '<div class="bar-list">' + rows.map((r) => {
      const pct = Math.max(6, Math.round((r.count / max) * 100));
      const active = state.sector === r.name ? " active" : "";
      return '<button type="button" class="bar-row' + active + '" data-sector="' + esc(r.name) + '">' +
        '<span class="bar-label">' + esc(r.name) + '</span>' +
        '<span class="bar-count">' + r.count + '</span>' +
        '<span class="bar-track"><span class="bar-fill" style="width:' + pct + '%;background:' + (active ? "#f59e0b" : "#38bdf8") + ';"></span></span></button>';
    }).join("") + '</div>';
    requestAnimationFrame(() => box.querySelectorAll(".bar-fill").forEach((b) => b.classList.add("ready")));
    box.querySelectorAll("button.bar-row").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sec = btn.getAttribute("data-sector");
        state.sector = state.sector === sec ? null : sec;
        renderSectorChart();
        renderActiveFilters();
        renderFeed();
        renderAdvisoryTable();
      });
    });
  }

  function renderMatrixChart() {
    const box = el("matrix-chart");
    const d = state.activeData || {};
    const rows = (state.matrixMode === "protocols" ? d.protocol_counts : d.mitre_counts) || [];
    if (!rows.length) {
      box.innerHTML = '<div class="empty-state">No matching tags extracted for this day.</div>';
      return;
    }
    const top = rows.slice(0, 6);
    const max = Math.max(1, ...top.map((r) => r.count));
    const color = state.matrixMode === "protocols" ? "#34d399" : "#f59e0b";
    box.innerHTML = '<div class="bar-list">' + top.map((r) => {
      const pct = Math.max(6, Math.round((r.count / max) * 100));
      return '<div class="bar-row"><span class="bar-label">' + esc(r.name) + '</span><span class="bar-count">' + r.count + '</span>' +
        '<span class="bar-track"><span class="bar-fill" style="width:' + pct + '%;background:' + color + ';"></span></span></div>';
    }).join("") + '</div>';
    requestAnimationFrame(() => box.querySelectorAll(".bar-fill").forEach((b) => b.classList.add("ready")));
  }

  function renderAdvisoryTable() {
    const tbody = el("adv-tbody");
    const pool = (state.query.trim() && state.searchScope === "archive")
      ? state.searchIndex.filter((i) => i.kind === "advisory")
      : ((state.activeData && state.activeData.advisories) || []);
    const items = applyFilters(pool, true);
    el("advisory-count").textContent = items.length + (items.length === 1 ? " advisory" : " advisories");

    const dir = state.sortDir === "asc" ? 1 : -1;
    items.sort((a, b) => {
      switch (state.sortCol) {
        case "id": return ((a.advisory_id || (a.cves && a.cves[0]) || "") > (b.advisory_id || (b.cves && b.cves[0]) || "") ? 1 : -1) * dir;
        case "title": return a.title.localeCompare(b.title) * dir;
        case "vendor": return (((a.vendors || [])[0] || "zzz").localeCompare((b.vendors || [])[0] || "zzz")) * dir;
        case "cvss": return (((a.cvss || -1) - (b.cvss || -1)) * dir);
        case "kev": return (((a.is_kev ? 1 : 0) - (b.is_kev ? 1 : 0)) * dir);
        case "purdue": return (((a.purdue_levels || [])[0] || "").localeCompare((b.purdue_levels || [])[0] || "")) * dir;
        default: return a.published_iso.localeCompare(b.published_iso) * dir;
      }
    });

    if (!items.length) {
      tbody.innerHTML = '<tr><td colspan="7" style="color:var(--muted);padding:20px;">No advisories or KEVs match this view.</td></tr>';
      return;
    }

    tbody.innerHTML = items.slice(0, 40).map((s) => {
      const aid = s.advisory_id || (s.cves && s.cves[0]) || "Advisory";
      const vendor = (s.vendors || []).slice(0, 2).join(", ") || "Multiple / ICS";
      const cvss = s.cvss != null ? Number(s.cvss).toFixed(1) : "N/A";
      const cvssColor = s.cvss >= 9 ? "var(--critical)" : s.cvss >= 7 ? "var(--high)" : "var(--muted)";
      return '<tr data-adv-id="' + esc(s.id) + '">' +
        '<td class="adv-id-cell">' + esc(aid) + '</td>' +
        '<td>' + highlight(s.title, state.query) + '</td>' +
        '<td>' + esc(vendor) + '</td>' +
        '<td style="color:' + cvssColor + ';font-weight:600;">' + esc(cvss) + '</td>' +
        '<td class="' + (s.is_kev ? "adv-kev-yes" : "adv-kev-no") + '">' + (s.is_kev ? "Yes" : "No") + '</td>' +
        '<td>' + esc((s.purdue_levels || []).slice(0, 2).join(", ")) + '</td>' +
        '<td style="white-space:nowrap;color:var(--muted);">' + esc(s.published_ct_short) + '</td></tr>';
    }).join("");

    tbody.querySelectorAll("tr[data-adv-id]").forEach((tr) => {
      tr.addEventListener("click", () => openDrawer(tr.getAttribute("data-adv-id")));
    });
  }

  function renderHealthGrid() {
    const grid = el("health-grid");
    const sources = (state.latestData && state.latestData.source_health) || [];
    const okCount = sources.filter((h) => h.status === "ok").length;
    el("health-summary").textContent = okCount + " / " + sources.length + " online";
    grid.innerHTML = sources.map((h) => {
      const ok = h.status === "ok";
      return '<div class="health-cell"><div class="health-top"><span class="health-name" title="' + esc(h.name) + '">' + esc(h.name) + '</span>' +
        '<span class="health-state ' + (ok ? "health-ok" : "health-err") + '">' + (ok ? "Online" : "Error") + '</span></div>' +
        '<div class="health-meta">' + (ok ? (h.ot_count + " OT / " + h.raw_count + " raw | " + h.latency_ms + " ms") : esc(h.error || "Fetch failed")) + '</div></div>';
    }).join("");
  }

  function findItemById(id) {
    const inSearch = state.searchIndex.find((x) => x.id === id);
    if (inSearch) return inSearch;
    const d = state.activeData || {};
    return [...(d.stories || []), ...(d.advisories || [])].find((x) => x.id === id);
  }

  function openDrawer(id) {
    const s = findItemById(id);
    if (!s) return;
    el("drawer-source").textContent = s.source + " | " + (s.kind === "advisory" ? "Advisory" : "News story");
    el("drawer-title").textContent = s.title;
    el("drawer-meta").innerHTML = metaHtml(s, true) + (s.advisory_id ? ' <span class="meta-sep">/</span> <span>' + esc(s.advisory_id) + '</span>' : "");
    el("drawer-summary").textContent = s.summary;

    el("drawer-facts").innerHTML = [
      ["Edition date", formatPrettyDate(s.published_date_ct)],
      ["Priority score", s.score + " / 100"],
      ["Purdue layers", (s.purdue_levels || []).join(", ") || "N/A"],
      ["Sectors", (s.sectors || []).join(", ") || "Cross-Sector OT"],
      ["Vendors", (s.vendors || []).join(", ") || "Not specified"],
      ["Protocols / MITRE", ([...(s.protocols || []), ...(s.mitre_ics_tactics || [])].slice(0, 3).join(", ")) || "Not mapped"]
    ].map((pair) => '<div><span class="fact-label">' + esc(pair[0]) + '</span><span class="fact-val">' + esc(pair[1]) + '</span></div>').join("");

    const cvesBlock = el("drawer-cves-block");
    if (s.cves && s.cves.length) {
      cvesBlock.classList.remove("hidden");
      el("drawer-cves").innerHTML = s.cves.map((c) => '<a class="cve-link" href="https://nvd.nist.gov/vuln/detail/' + encodeURIComponent(c) + '" target="_blank" rel="noopener noreferrer">' + esc(c) + '</a>').join("");
    } else {
      cvesBlock.classList.add("hidden");
    }

    const corrobBlock = el("drawer-corrob-block");
    if (s.corroborated_by && s.corroborated_by.length) {
      corrobBlock.classList.remove("hidden");
      el("drawer-corrob").textContent = s.corroborated_by.join(", ");
    } else {
      corrobBlock.classList.add("hidden");
    }

    el("drawer-external").href = s.url;
    el("drawer-backdrop").classList.remove("hidden");
    const drawer = el("inspector-drawer");
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
  }

  function closeDrawer() {
    el("drawer-backdrop").classList.add("hidden");
    const drawer = el("inspector-drawer");
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
  }

  function exportBriefMarkdown() {
    const d = state.activeData;
    if (!d) return;
    const label = state.selectedDate || d.brief_date_ct;
    const filtered = applyFilters(getActivePool(), false);
    const lines = [
      "# MT-Lab OT Daily News Brief (" + label + ")",
      "",
      "Threat Condition: " + d.threat_level + " (" + d.threat_index + "/100)",
      "",
      d.headline,
      "",
      "## Filtered Briefings (" + filtered.length + ")"
    ];
    filtered.slice(0, 30).forEach((s) => {
      lines.push("- [" + s.title + "](" + s.url + ") (" + s.source + ", " + s.published_date_ct + ", " + severityLabel(s.severity) + ")");
    });
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "mt-lab-ot-news-" + label + ".md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast("Downloaded mt-lab-ot-news-" + label + ".md");
  }

  function renderAll() {
    renderMasthead();
    renderCalendar();
    populateVendorSelect();
    renderActiveFilters();
    renderFeed();
    renderPurdueTopology();
    renderVelocityChart();
    renderSectorChart();
    renderMatrixChart();
    renderAdvisoryTable();
    renderHealthGrid();
  }

  function bindEvents() {
    window.addEventListener("scroll", () => el("topbar").classList.toggle("scrolled", window.scrollY > 24), { passive: true });

    el("prev-day-btn").addEventListener("click", () => stepArchiveDay(-1));
    el("next-day-btn").addEventListener("click", () => stepArchiveDay(1));
    el("jump-latest-btn").addEventListener("click", () => selectDate(null));
    el("cal-latest-btn").addEventListener("click", () => selectDate(null));

    el("cal-prev-month").addEventListener("click", () => {
      state.calMonth -= 1;
      if (state.calMonth < 0) { state.calMonth = 11; state.calYear -= 1; }
      renderCalendar();
    });
    el("cal-next-month").addEventListener("click", () => {
      state.calMonth += 1;
      if (state.calMonth > 11) { state.calMonth = 0; state.calYear += 1; }
      renderCalendar();
    });

    const searchInput = el("search-input");
    const clearSearchBtn = el("clear-search-btn");
    searchInput.addEventListener("input", (e) => {
      state.query = e.target.value || "";
      state.showAll = false;
      clearSearchBtn.classList.toggle("hidden", !state.query.trim());
      populateVendorSelect();
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });
    clearSearchBtn.addEventListener("click", () => {
      searchInput.value = "";
      state.query = "";
      state.showAll = false;
      clearSearchBtn.classList.add("hidden");
      populateVendorSelect();
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });

    document.querySelectorAll("#scope-tabs .seg-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("#scope-tabs .seg-tab").forEach((t) => {
          t.classList.remove("active");
          t.setAttribute("aria-selected", "false");
        });
        tab.classList.add("active");
        tab.setAttribute("aria-selected", "true");
        state.searchScope = tab.getAttribute("data-scope");
        populateVendorSelect();
        renderActiveFilters();
        renderFeed();
        renderAdvisoryTable();
      });
    });

    document.querySelectorAll("#category-tabs .seg-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("#category-tabs .seg-tab").forEach((t) => {
          t.classList.remove("active");
          t.setAttribute("aria-selected", "false");
        });
        tab.classList.add("active");
        tab.setAttribute("aria-selected", "true");
        state.category = tab.getAttribute("data-cat");
        state.showAll = false;
        renderFeed();
      });
    });

    el("severity-select").addEventListener("change", (e) => {
      state.severity = e.target.value;
      state.showAll = false;
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });
    el("vendor-select").addEventListener("change", (e) => {
      state.vendor = e.target.value;
      state.showAll = false;
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });

    document.querySelectorAll("[data-matrix]").forEach((tab) => {
      tab.addEventListener("click", () => {
        document.querySelectorAll("[data-matrix]").forEach((t) => {
          t.classList.remove("active");
          t.setAttribute("aria-selected", "false");
        });
        tab.classList.add("active");
        tab.setAttribute("aria-selected", "true");
        state.matrixMode = tab.getAttribute("data-matrix");
        renderMatrixChart();
      });
    });

    el("clear-purdue-btn").addEventListener("click", () => {
      state.purdue = null;
      renderPurdueTopology();
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });

    el("show-more-btn").addEventListener("click", () => {
      state.showAll = true;
      renderFeed();
    });

    document.querySelectorAll("#adv-table th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const col = th.getAttribute("data-sort");
        if (state.sortCol === col) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        else { state.sortCol = col; state.sortDir = col === "cvss" || col === "kev" || col === "date" ? "desc" : "asc"; }
        renderAdvisoryTable();
      });
    });

    el("export-btn").addEventListener("click", exportBriefMarkdown);
    el("drawer-close").addEventListener("click", closeDrawer);
    el("drawer-backdrop").addEventListener("click", closeDrawer);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeDrawer();
      if (e.key === "/" && document.activeElement !== searchInput && !["INPUT", "TEXTAREA", "SELECT"].includes((document.activeElement || {}).tagName)) {
        e.preventDefault();
        searchInput.focus();
      }
    });

    const reveals = document.querySelectorAll(".reveal");
    if ("IntersectionObserver" in window && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const obs = new IntersectionObserver((entries) => {
        entries.forEach((en) => {
          if (en.isIntersecting) { en.target.classList.add("visible"); obs.unobserve(en.target); }
        });
      }, { threshold: 0.08 });
      reveals.forEach((r) => obs.observe(r));
    } else {
      reveals.forEach((r) => r.classList.add("visible"));
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    initData();
  });
})();
