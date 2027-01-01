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
    all: "All briefings",
    advisories: "Advisories & KEVs",
    "threat-intel": "Threat intel",
    incidents: "Incidents",
    standards: "Standards",
    research: "Research"
  };

  const state = {
    data: null,
    archiveIndex: [],
    category: "all",
    severity: "all",
    vendor: "all",
    purdue: null,
    sector: null,
    query: "",
    matrixMode: "protocols",
    sortCol: "date",
    sortDir: "desc"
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

  function showToast(msg) {
    const t = el("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => t.classList.add("hidden"), 2600);
  }

  function animateNumber(node, target, suffix) {
    if (!node) return;
    const end = Number(target) || 0;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      node.textContent = String(end) + (suffix || "");
      return;
    }
    const startTime = performance.now();
    const duration = 680;
    function step(now) {
      const p = Math.min(1, (now - startTime) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      node.textContent = String(Math.round(end * eased)) + (suffix || "");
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

  function severityColor(sev) {
    if (sev === "critical") return "#f43f5e";
    if (sev === "high") return "#f59e0b";
    if (sev === "elevated") return "#38bdf8";
    return "#98a9c0";
  }

  function initData() {
    if (window.__OT_BRIEF_DATA__) {
      state.data = window.__OT_BRIEF_DATA__;
      state.archiveIndex = Array.isArray(window.__OT_ARCHIVE_INDEX__) ? window.__OT_ARCHIVE_INDEX__ : [];
      populateArchiveSelect();
      renderAll();
      return;
    }
    fetch("data/latest.json")
      .then((r) => r.json())
      .then((d) => {
        state.data = d;
        return fetch("data/index.json").then((r) => r.json()).catch(() => []);
      })
      .then((idx) => {
        state.archiveIndex = Array.isArray(idx) ? idx : [];
        populateArchiveSelect();
        renderAll();
      })
      .catch(() => {
        el("brief-meta").textContent = "No briefing data found. Run ot-daily-brief/scripts/build_brief.py first.";
      });
  }

  function populateArchiveSelect() {
    const sel = el("archive-select");
    if (!sel || !state.data) return;
    sel.innerHTML = "";
    const latestOpt = document.createElement("option");
    latestOpt.value = "latest";
    latestOpt.textContent = "Latest (" + state.data.brief_date_ct + ")";
    sel.appendChild(latestOpt);

    state.archiveIndex.forEach((entry) => {
      if (entry.date === state.data.brief_date_ct) return;
      const opt = document.createElement("option");
      opt.value = entry.date;
      opt.textContent = entry.date + " (" + entry.threat_level + ")";
      sel.appendChild(opt);
    });
  }

  function populateVendorSelect() {
    const sel = el("vendor-select");
    if (!sel || !state.data) return;
    const prev = state.vendor;
    sel.innerHTML = '<option value="all">All vendors</option>';
    (state.data.vendors || []).forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      sel.appendChild(opt);
    });
    sel.value = (state.data.vendors || []).includes(prev) ? prev : "all";
    state.vendor = sel.value;
  }

  function renderSituation() {
    const d = state.data;
    if (!d) return;
    el("brief-meta").textContent = "Generated " + d.generated_at_ct + " | " + d.stats.sources_online + " of " + d.stats.sources_total + " sources online";
    el("brief-headline").textContent = d.headline;

    const tkList = el("takeaways-list");
    tkList.innerHTML = (d.takeaways || []).map((t) => "<li>" + esc(t) + "</li>").join("");

    animateNumber(el("stat-total"), d.stats.total_signals);
    animateNumber(el("stat-advisories"), d.stats.advisories_count);
    animateNumber(el("stat-kev"), d.stats.kev_count);
    el("stat-sources").textContent = d.stats.sources_online + "/" + d.stats.sources_total;

    renderGauge(d.threat_index, d.threat_level);
  }

  function renderGauge(score, level) {
    const ticksGroup = el("gauge-ticks");
    if (ticksGroup && !ticksGroup.hasChildNodes()) {
      const cx = 130;
      const cy = 126;
      const rIn = 114;
      const rOut = 121;
      const startDeg = 152;
      const spanDeg = 236;
      let html = "";
      for (let i = 0; i <= 24; i++) {
        const rad = ((startDeg + (spanDeg * i) / 24) * Math.PI) / 180;
        const x1 = (cx + Math.cos(rad) * rIn).toFixed(1);
        const y1 = (cy + Math.sin(rad) * rIn).toFixed(1);
        const x2 = (cx + Math.cos(rad) * rOut).toFixed(1);
        const y2 = (cy + Math.sin(rad) * rOut).toFixed(1);
        html += '<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="#283750" stroke-width="' + (i % 6 === 0 ? 2.2 : 1.2) + '" stroke-linecap="round"/>';
      }
      ticksGroup.innerHTML = html;
    }

    const arc = el("gauge-arc");
    const lvlEl = el("gauge-level");
    const scoreEl = el("gauge-score");
    if (!arc) return;

    const totalLen = arc.getTotalLength();
    const clamped = Math.max(0, Math.min(100, Number(score) || 0));
    const offset = totalLen * (1 - clamped / 100);
    arc.style.strokeDasharray = String(totalLen);
    arc.style.strokeDashoffset = String(totalLen);
    arc.style.transition = "stroke-dashoffset 950ms cubic-bezier(0.22, 1, 0.36, 1)";
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        arc.style.strokeDashoffset = String(offset);
      });
    });

    animateNumber(scoreEl, clamped);
    lvlEl.textContent = level || "GUARDED";
    const color = level === "CRITICAL" ? "#f43f5e" : level === "HIGH" ? "#f59e0b" : level === "ELEVATED" ? "#38bdf8" : "#34d399";
    lvlEl.setAttribute("fill", color);
  }

  function renderPurdueTopology() {
    const svg = el("purdue-svg");
    if (!svg || !state.data) return;
    const countsByLevel = {};
    (state.data.purdue_counts || []).forEach((p) => {
      countsByLevel[p.level] = p;
    });
    const maxCount = Math.max(1, ...PURDUE_META.map((m) => (countsByLevel[m.level] ? countsByLevel[m.level].count : 0)));

    let out = '<defs>' +
      '<filter id="packetGlow" x="-60%" y="-60%" width="220%" height="220%">' +
      '<feGaussianBlur stdDeviation="2.5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>' +
      '</filter></defs>';

    // Zone boundary divider hint behind L3.5
    out += '<rect x="198" y="20" width="204" height="236" rx="14" fill="rgba(56,189,248,0.03)" stroke="rgba(56,189,248,0.18)" stroke-dasharray="5 6"/>';
    out += '<text x="300" y="42" text-anchor="middle" fill="#60a5fa" font-family="Inter, sans-serif" font-size="13" font-weight="500">IT / OT boundary</text>';

    // Animated conduit paths + traveling signal packets
    for (let i = 0; i < PURDUE_META.length - 1; i++) {
      const a = PURDUE_META[i];
      const b = PURDUE_META[i + 1];
      const x1 = a.x + 168;
      const x2 = b.x;
      const yMid = 140;
      const pathId = "conduit-path-" + i;
      const dur = (1.9 + i * 0.25).toFixed(2) + "s";

      out += '<line x1="' + x1 + '" y1="' + yMid + '" x2="' + x2 + '" y2="' + yMid + '" stroke="#1e2d45" stroke-width="4" stroke-linecap="round"/>';
      out += '<path id="' + pathId + '" d="M ' + x1 + ' ' + yMid + ' L ' + x2 + ' ' + yMid + '" fill="none" stroke="' + b.color + '" stroke-width="2" class="conduit-flow" opacity="0.85"/>';
      out += '<circle r="3.8" fill="' + b.color + '" filter="url(#packetGlow)">' +
        '<animateMotion dur="' + dur + '" repeatCount="indefinite" path="M ' + x1 + ' ' + yMid + ' L ' + x2 + ' ' + yMid + '"/>' +
        '</circle>';
    }

    // Layer nodes
    PURDUE_META.forEach((m) => {
      const stat = countsByLevel[m.level] || { count: 0, critical: 0, high: 0 };
      const ratio = stat.count / maxCount;
      const barW = Math.round(136 * ratio);
      const isSelected = state.purdue === m.level;
      const isDimmed = state.purdue && !isSelected;
      const heatStroke = stat.critical > 0 ? "#f43f5e" : stat.high > 0 ? "#f59e0b" : "#24344d";
      const cls = "purdue-node" + (isSelected ? " active" : "") + (isDimmed ? " dimmed" : "");

      out += '<g class="' + cls + '" data-purdue="' + esc(m.level) + '" role="button" tabindex="0" aria-label="Filter by Purdue ' + esc(m.level) + ' ' + esc(m.title) + ', ' + stat.count + ' signals">' +
        '<rect class="node-bg" x="' + m.x + '" y="62" width="168" height="156" rx="12" fill="#0d1727" stroke="' + (isSelected ? "#38bdf8" : heatStroke) + '" stroke-width="' + (isSelected ? 2.4 : 1.3) + '"/>' +
        '<rect x="' + m.x + '" y="62" width="168" height="4" rx="2" fill="' + m.color + '" opacity="0.9"/>' +
        '<text x="' + (m.x + 16) + '" y="92" fill="' + m.color + '" font-family="Space Grotesk, sans-serif" font-size="14" font-weight="700">' + esc(m.level) + '</text>' +
        '<text x="' + (m.x + 16) + '" y="114" fill="#edf2f8" font-family="Space Grotesk, sans-serif" font-size="16" font-weight="600">' + esc(m.title) + '</text>' +
        '<text x="' + (m.x + 16) + '" y="134" fill="#8fa2bc" font-family="Inter, sans-serif" font-size="13">' + esc(m.sub) + '</text>' +
        '<text x="' + (m.x + 16) + '" y="172" fill="#edf2f8" font-family="Space Grotesk, sans-serif" font-size="28" font-weight="700" style="font-variant-numeric: tabular-nums;">' + stat.count + '</text>' +
        '<text x="' + (m.x + 16 + (stat.count >= 10 ? 40 : 24)) + '" y="170" fill="#8fa2bc" font-family="Inter, sans-serif" font-size="13">' + (stat.count === 1 ? "signal" : "signals") + '</text>' +
        '<rect x="' + (m.x + 16) + '" y="186" width="136" height="6" rx="3" fill="#18263b"/>' +
        '<rect x="' + (m.x + 16) + '" y="186" width="' + barW + '" height="6" rx="3" fill="' + m.color + '"/>' +
        '<text x="' + (m.x + 16) + '" y="207" fill="' + (stat.critical > 0 ? "#f43f5e" : "#788aa3") + '" font-family="Inter, sans-serif" font-size="13">' +
        (stat.critical > 0 ? stat.critical + " critical" : stat.high > 0 ? stat.high + " high" : "No critical alerts") +
        '</text>' +
        '</g>';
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

    const clearBtn = el("clear-purdue-btn");
    clearBtn.classList.toggle("hidden", !state.purdue);
  }

  function renderVelocityChart() {
    const box = el("velocity-chart");
    if (!box || !state.data) return;
    const series = state.data.velocity_7d || [];
    if (!series.length) {
      box.innerHTML = '<div class="empty-state">No 7-day trend data yet.</div>';
      return;
    }

    const w = 420;
    const h = 210;
    const padL = 32;
    const padR = 16;
    const padT = 16;
    const padB = 34;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const maxVal = Math.max(4, ...series.map((s) => s.total));

    const ptsTotal = series.map((s, i) => ({
      x: padL + (series.length === 1 ? plotW / 2 : (i * plotW) / (series.length - 1)),
      y: padT + plotH - (s.total / maxVal) * plotH,
      s
    }));
    const ptsCrit = series.map((s, i) => ({
      x: padL + (series.length === 1 ? plotW / 2 : (i * plotW) / (series.length - 1)),
      y: padT + plotH - (s.critical_high / maxVal) * plotH,
      s
    }));

    function smoothPath(pts) {
      if (pts.length < 2) return "";
      let d = "M " + pts[0].x.toFixed(1) + " " + pts[0].y.toFixed(1);
      for (let i = 0; i < pts.length - 1; i++) {
        const p0 = pts[i];
        const p1 = pts[i + 1];
        const cx = ((p0.x + p1.x) / 2).toFixed(1);
        d += " C " + cx + " " + p0.y.toFixed(1) + ", " + cx + " " + p1.y.toFixed(1) + ", " + p1.x.toFixed(1) + " " + p1.y.toFixed(1);
      }
      return d;
    }

    const totalLine = smoothPath(ptsTotal);
    const totalArea = totalLine + " L " + ptsTotal[ptsTotal.length - 1].x.toFixed(1) + " " + (padT + plotH) + " L " + ptsTotal[0].x.toFixed(1) + " " + (padT + plotH) + " Z";
    const critLine = smoothPath(ptsCrit);

    let gridSvg = "";
    for (let g = 0; g <= 3; g++) {
      const val = Math.round((maxVal * g) / 3);
      const y = (padT + plotH - (g * plotH) / 3).toFixed(1);
      gridSvg += '<line x1="' + padL + '" y1="' + y + '" x2="' + (w - padR) + '" y2="' + y + '" stroke="#192539" stroke-width="1"/>';
      gridSvg += '<text x="' + (padL - 8) + '" y="' + (Number(y) + 4) + '" text-anchor="end" fill="#788aa3" font-family="Inter, sans-serif" font-size="13">' + val + '</text>';
    }

    let labelsSvg = "";
    ptsTotal.forEach((p, idx) => {
      if (idx % 2 === 0 || idx === ptsTotal.length - 1) {
        labelsSvg += '<text x="' + p.x.toFixed(1) + '" y="' + (h - 10) + '" text-anchor="middle" fill="#8fa2bc" font-family="Inter, sans-serif" font-size="13">' + esc(p.s.label) + '</text>';
      }
    });

    box.innerHTML =
      '<svg viewBox="0 0 ' + w + ' ' + h + '" width="100%" height="210" role="img" aria-label="Seven-day OT signal velocity chart">' +
      '<defs>' +
      '<linearGradient id="velFill" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="#38bdf8" stop-opacity="0.34"/>' +
      '<stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>' +
      '</linearGradient></defs>' +
      gridSvg +
      '<path d="' + totalArea + '" fill="url(#velFill)"/>' +
      '<path id="vel-line-total" d="' + totalLine + '" fill="none" stroke="#38bdf8" stroke-width="2.5" stroke-linecap="round"/>' +
      '<path id="vel-line-crit" d="' + critLine + '" fill="none" stroke="#f59e0b" stroke-width="2" stroke-linecap="round"/>' +
      ptsTotal.map((p) => '<circle cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="3.5" fill="#38bdf8"/>').join("") +
      ptsCrit.map((p) => '<circle cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="3" fill="#f59e0b"/>').join("") +
      ptsTotal.map((p, i) => '<rect x="' + (p.x - plotW / (series.length * 2)).toFixed(1) + '" y="' + padT + '" width="' + (plotW / series.length).toFixed(1) + '" height="' + plotH + '" fill="transparent" data-idx="' + i + '" class="vel-hit"/>').join("") +
      labelsSvg +
      '</svg><div class="chart-tooltip hidden" id="vel-tooltip"></div>';

    // Stroke draw animation
    ["vel-line-total", "vel-line-crit"].forEach((lid) => {
      const p = el(lid);
      if (!p || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      const len = p.getTotalLength();
      p.style.strokeDasharray = String(len);
      p.style.strokeDashoffset = String(len);
      p.style.transition = "stroke-dashoffset 880ms cubic-bezier(0.22, 1, 0.36, 1)";
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          p.style.strokeDashoffset = "0";
        });
      });
    });

    const tip = el("vel-tooltip");
    box.querySelectorAll(".vel-hit").forEach((rect) => {
      rect.addEventListener("mouseenter", () => {
        const idx = Number(rect.getAttribute("data-idx"));
        const pt = ptsTotal[idx];
        tip.innerHTML = "<strong>" + esc(pt.s.label) + "</strong><br>Total: " + pt.s.total + " | High/Crit: " + pt.s.critical_high;
        tip.style.left = Math.min(250, Math.max(8, (pt.x / w) * box.clientWidth - 40)) + "px";
        tip.style.top = "8px";
        tip.classList.remove("hidden");
      });
      rect.addEventListener("mouseleave", () => tip.classList.add("hidden"));
    });
  }

  function renderSectorChart() {
    const box = el("sector-chart");
    if (!box || !state.data) return;
    const rows = (state.data.sector_counts || []).slice(0, 6);
    if (!rows.length) {
      box.innerHTML = '<div class="empty-state">No sector exposure data.</div>';
      return;
    }
    const max = Math.max(1, ...rows.map((r) => r.count));
    box.innerHTML = '<div class="bar-list">' + rows.map((r) => {
      const pct = Math.max(6, Math.round((r.count / max) * 100));
      const active = state.sector === r.name ? " active" : "";
      const color = active ? "#f59e0b" : "#38bdf8";
      return '<button type="button" class="bar-row' + active + '" data-sector="' + esc(r.name) + '">' +
        '<span class="bar-label">' + esc(r.name) + '</span>' +
        '<span class="bar-count">' + r.count + '</span>' +
        '<span class="bar-track"><span class="bar-fill" style="width:' + pct + '%;background:' + color + ';"></span></span>' +
        '</button>';
    }).join("") + '</div>';

    requestAnimationFrame(() => {
      box.querySelectorAll(".bar-fill").forEach((b) => b.classList.add("ready"));
    });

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
    if (!box || !state.data) return;
    const rows = (state.matrixMode === "protocols" ? state.data.protocol_counts : state.data.mitre_counts) || [];
    if (!rows.length) {
      box.innerHTML = '<div class="empty-state">No matching tags extracted in this snapshot.</div>';
      return;
    }
    const top = rows.slice(0, 6);
    const max = Math.max(1, ...top.map((r) => r.count));
    const fillColor = state.matrixMode === "protocols" ? "#34d399" : "#f59e0b";
    box.innerHTML = '<div class="bar-list">' + top.map((r) => {
      const pct = Math.max(6, Math.round((r.count / max) * 100));
      return '<div class="bar-row">' +
        '<span class="bar-label">' + esc(r.name) + '</span>' +
        '<span class="bar-count">' + r.count + '</span>' +
        '<span class="bar-track"><span class="bar-fill" style="width:' + pct + '%;background:' + fillColor + ';"></span></span>' +
        '</div>';
    }).join("") + '</div>';

    requestAnimationFrame(() => {
      box.querySelectorAll(".bar-fill").forEach((b) => b.classList.add("ready"));
    });
  }

  function getFilteredStories() {
    if (!state.data) return [];
    const q = state.query.trim().toLowerCase();
    return (state.data.stories || []).filter((s) => {
      if (state.category !== "all" && s.category !== state.category) return false;
      if (state.severity === "critical" && s.severity !== "critical") return false;
      if (state.severity === "high" && s.severity !== "critical" && s.severity !== "high") return false;
      if (state.severity === "elevated" && s.severity === "info") return false;
      if (state.vendor !== "all" && !(s.vendors || []).includes(state.vendor)) return false;
      if (state.purdue && !(s.purdue_levels || []).includes(state.purdue)) return false;
      if (state.sector && !(s.sectors || []).includes(state.sector)) return false;
      if (q) {
        const hay = [
          s.title, s.summary, s.source, s.advisory_id,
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
    if (state.purdue) parts.push("Purdue: " + state.purdue);
    if (state.sector) parts.push("Sector: " + state.sector);
    if (state.vendor !== "all") parts.push("Vendor: " + state.vendor);
    if (state.severity !== "all") parts.push("Severity: " + state.severity);
    if (state.query.trim()) parts.push('Search: "' + state.query.trim() + '"');
    if (state.category !== "all") parts.push("Category: " + (CATEGORY_LABELS[state.category] || state.category));

    if (!parts.length) {
      bar.classList.add("hidden");
      bar.innerHTML = "";
      return;
    }
    bar.classList.remove("hidden");
    bar.innerHTML = "<span>Active filters: <strong>" + esc(parts.join(" | ")) + '</strong></span><button type="button" class="text-action" id="reset-all-filters">Reset all</button>';
    el("reset-all-filters").addEventListener("click", () => {
      state.category = "all";
      state.severity = "all";
      state.vendor = "all";
      state.purdue = null;
      state.sector = null;
      state.query = "";
      el("severity-select").value = "all";
      el("vendor-select").value = "all";
      el("search-input").value = "";
      document.querySelectorAll("#category-tabs .seg-tab").forEach((t) => {
        const isAll = t.getAttribute("data-cat") === "all";
        t.classList.toggle("active", isAll);
        t.setAttribute("aria-selected", String(isAll));
      });
      renderPurdueTopology();
      renderSectorChart();
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });
  }

  function metaHtml(s) {
    const parts = [
      '<span class="sev-' + esc(s.severity) + '">' + esc(severityLabel(s.severity)) + '</span>',
      '<span class="meta-sep">/</span><span>' + esc(s.source) + '</span>',
      '<span class="meta-sep">/</span><span>' + esc(s.published_ct_short) + '</span>'
    ];
    if (s.cvss != null) {
      parts.push('<span class="meta-sep">/</span><span>CVSS ' + Number(s.cvss).toFixed(1) + '</span>');
    }
    if (s.is_kev) {
      parts.push('<span class="meta-sep">/</span><span class="sev-critical">KEV</span>');
    }
    return parts.join("");
  }

  function renderFeed() {
    const items = getFilteredStories();
    const leadGrid = el("lead-grid");
    const streamGrid = el("stream-grid");
    el("results-count").textContent = items.length + (items.length === 1 ? " item" : " items");

    if (!items.length) {
      leadGrid.innerHTML = "";
      streamGrid.innerHTML = '<div class="empty-state">No briefings match the current filters. Reset filters or broaden your search query.</div>';
      return;
    }

    const lead = items[0];
    const side = items.slice(1, 5);
    const rest = items.slice(5, 35);

    leadGrid.innerHTML =
      '<article class="lead-feature" data-id="' + esc(lead.id) + '" tabindex="0" role="button">' +
      '<div>' +
      '<div class="meta-line">' + metaHtml(lead) + '</div>' +
      '<h3 class="lead-feature-title" style="margin-top:12px;">' + esc(lead.title) + '</h3>' +
      '<p class="lead-feature-summary">' + esc(lead.summary) + '</p>' +
      '</div>' +
      '<div class="story-footer">' +
      '<span>Purdue ' + esc((lead.purdue_levels || []).join(", ")) + ((lead.vendors || []).length ? " | " + esc(lead.vendors.slice(0, 2).join(", ")) : "") + '</span>' +
      '<span class="story-score">Priority ' + lead.score + '</span>' +
      '</div></article>' +
      '<div class="lead-stack">' +
      side.map((s) =>
        '<article class="lead-item" data-id="' + esc(s.id) + '" tabindex="0" role="button">' +
        '<div class="meta-line">' + metaHtml(s) + '</div>' +
        '<h3 class="lead-item-title">' + esc(s.title) + '</h3>' +
        '<p class="lead-item-sub">' + esc(s.summary) + '</p>' +
        '</article>'
      ).join("") +
      '</div>';

    streamGrid.innerHTML = rest.map((s) =>
      '<article class="story-card" data-id="' + esc(s.id) + '" tabindex="0" role="button">' +
      '<div>' +
      '<div class="meta-line">' + metaHtml(s) + '</div>' +
      '<h3 class="story-title">' + esc(s.title) + '</h3>' +
      '<p class="story-summary">' + esc(s.summary) + '</p>' +
      '</div>' +
      '<div class="story-footer">' +
      '<span>' + esc((s.purdue_levels || []).slice(0, 2).join(", ")) + '</span>' +
      '<span class="story-score">' + s.score + '</span>' +
      '</div></article>'
    ).join("");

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

  function renderAdvisoryTable() {
    const tbody = el("adv-tbody");
    const items = getFilteredStories().filter((s) => s.category === "advisories" || s.advisory_id || (s.cves && s.cves.length));
    el("advisory-count").textContent = items.length + (items.length === 1 ? " advisory" : " advisories");

    const dir = state.sortDir === "asc" ? 1 : -1;
    items.sort((a, b) => {
      switch (state.sortCol) {
        case "id":
          return ((a.advisory_id || a.cves[0] || "") > (b.advisory_id || b.cves[0] || "") ? 1 : -1) * dir;
        case "title":
          return a.title.localeCompare(b.title) * dir;
        case "vendor":
          return (((a.vendors || [])[0] || "zzz").localeCompare((b.vendors || [])[0] || "zzz")) * dir;
        case "cvss":
          return (((a.cvss || -1) - (b.cvss || -1)) * dir);
        case "kev":
          return (((a.is_kev ? 1 : 0) - (b.is_kev ? 1 : 0)) * dir);
        case "purdue":
          return (((a.purdue_levels || [])[0] || "").localeCompare((b.purdue_levels || [])[0] || "")) * dir;
        default:
          return a.published_iso.localeCompare(b.published_iso) * dir;
      }
    });

    if (!items.length) {
      tbody.innerHTML = '<tr><td colspan="7" style="color:var(--muted);padding:20px;">No advisories or CVEs match the active filters.</td></tr>';
      return;
    }

    tbody.innerHTML = items.slice(0, 40).map((s) => {
      const aid = s.advisory_id || (s.cves && s.cves[0]) || "Advisory";
      const vendor = (s.vendors || []).slice(0, 2).join(", ") || "Multiple / ICS";
      const cvss = s.cvss != null ? Number(s.cvss).toFixed(1) : "N/A";
      const cvssColor = s.cvss >= 9 ? "var(--critical)" : s.cvss >= 7 ? "var(--high)" : "var(--muted)";
      return '<tr data-adv-id="' + esc(s.id) + '">' +
        '<td class="adv-id-cell">' + esc(aid) + '</td>' +
        '<td>' + esc(s.title) + '</td>' +
        '<td>' + esc(vendor) + '</td>' +
        '<td style="color:' + cvssColor + ';font-weight:600;">' + esc(cvss) + '</td>' +
        '<td class="' + (s.is_kev ? "adv-kev-yes" : "adv-kev-no") + '">' + (s.is_kev ? "Yes" : "No") + '</td>' +
        '<td>' + esc((s.purdue_levels || []).slice(0, 2).join(", ")) + '</td>' +
        '<td style="white-space:nowrap;color:var(--muted);">' + esc(s.published_ct_short) + '</td>' +
        '</tr>';
    }).join("");

    tbody.querySelectorAll("tr[data-adv-id]").forEach((tr) => {
      tr.addEventListener("click", () => openDrawer(tr.getAttribute("data-adv-id")));
    });
  }

  function renderHealthGrid() {
    const grid = el("health-grid");
    const sources = (state.data && state.data.source_health) || [];
    const okCount = sources.filter((h) => h.status === "ok").length;
    el("health-summary").textContent = okCount + " / " + sources.length + " online";

    grid.innerHTML = sources.map((h) => {
      const ok = h.status === "ok";
      return '<div class="health-cell">' +
        '<div class="health-top">' +
        '<span class="health-name" title="' + esc(h.name) + '">' + esc(h.name) + '</span>' +
        '<span class="health-state ' + (ok ? "health-ok" : "health-err") + '">' + (ok ? "Online" : "Error") + '</span>' +
        '</div>' +
        '<div class="health-meta">' +
        (ok ? (h.ot_count + " OT / " + h.raw_count + " raw | " + h.latency_ms + " ms") : esc(h.error || "Fetch failed")) +
        '</div></div>';
    }).join("");
  }

  function openDrawer(id) {
    if (!state.data) return;
    const s = (state.data.stories || []).find((x) => x.id === id);
    if (!s) return;

    el("drawer-source").textContent = s.source + " | " + s.pillar;
    el("drawer-title").textContent = s.title;
    el("drawer-meta").innerHTML = metaHtml(s) + (s.advisory_id ? ' <span class="meta-sep">/</span> <span>' + esc(s.advisory_id) + '</span>' : "");
    el("drawer-summary").textContent = s.summary;

    el("drawer-facts").innerHTML = [
      ["Priority score", s.score + " / 100"],
      ["Purdue layers", (s.purdue_levels || []).join(", ") || "N/A"],
      ["Sectors", (s.sectors || []).join(", ") || "Cross-Sector OT"],
      ["Vendors", (s.vendors || []).join(", ") || "Not specified"],
      ["Protocols", (s.protocols || []).join(", ") || "Not specified"],
      ["MITRE ATT&CK ICS", (s.mitre_ics_tactics || []).join(", ") || "Not mapped"]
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
    const d = state.data;
    if (!d) return;
    const lines = [
      "# MT-Lab OT Daily Brief (" + d.brief_date_ct + ")",
      "",
      "Generated: " + d.generated_at_ct + " | Threat Condition: " + d.threat_level + " (" + d.threat_index + "/100)",
      "",
      d.headline,
      "",
      "## Executive Takeaways"
    ];
    (d.takeaways || []).forEach((t) => lines.push("- " + t));
    lines.push("", "## Filtered Priority Briefings");
    getFilteredStories().slice(0, 20).forEach((s) => {
      lines.push("- [" + s.title + "](" + s.url + ") (" + s.source + ", " + s.published_ct_short + ", " + severityLabel(s.severity) + ")");
    });

    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "mt-lab-ot-brief-" + d.brief_date_ct + ".md";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast("Downloaded mt-lab-ot-brief-" + d.brief_date_ct + ".md");
  }

  function renderAll() {
    populateVendorSelect();
    renderSituation();
    renderPurdueTopology();
    renderVelocityChart();
    renderSectorChart();
    renderMatrixChart();
    renderActiveFilters();
    renderFeed();
    renderAdvisoryTable();
    renderHealthGrid();
  }

  function bindEvents() {
    window.addEventListener("scroll", () => {
      el("topbar").classList.toggle("scrolled", window.scrollY > 24);
    }, { passive: true });

    el("search-input").addEventListener("input", (e) => {
      state.query = e.target.value || "";
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });

    el("severity-select").addEventListener("change", (e) => {
      state.severity = e.target.value;
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });

    el("vendor-select").addEventListener("change", (e) => {
      state.vendor = e.target.value;
      renderActiveFilters();
      renderFeed();
      renderAdvisoryTable();
    });

    el("archive-select").addEventListener("change", (e) => {
      const val = e.target.value;
      if (val === "latest" && window.__OT_BRIEF_DATA__) {
        state.data = window.__OT_BRIEF_DATA__;
        renderAll();
        return;
      }
      fetch("data/archive/" + encodeURIComponent(val) + ".json")
        .then((r) => {
          if (!r.ok) throw new Error("Archive unavailable");
          return r.json();
        })
        .then((d) => {
          state.data = d;
          renderAll();
          showToast("Loaded archive for " + val);
        })
        .catch(() => {
          showToast("Archive loading requires HTTP server or GitHub Pages.");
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
        renderActiveFilters();
        renderFeed();
        renderAdvisoryTable();
      });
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

    document.querySelectorAll("#adv-table th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const col = th.getAttribute("data-sort");
        if (state.sortCol === col) {
          state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.sortCol = col;
          state.sortDir = col === "cvss" || col === "kev" || col === "date" ? "desc" : "asc";
        }
        renderAdvisoryTable();
      });
    });

    el("export-btn").addEventListener("click", exportBriefMarkdown);
    el("drawer-close").addEventListener("click", closeDrawer);
    el("drawer-backdrop").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeDrawer();
    });

    // Reveal animations
    const reveals = document.querySelectorAll(".reveal");
    if ("IntersectionObserver" in window && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const obs = new IntersectionObserver((entries) => {
        entries.forEach((en) => {
          if (en.isIntersecting) {
            en.target.classList.add("visible");
            obs.unobserve(en.target);
          }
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
