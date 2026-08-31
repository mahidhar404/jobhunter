/* Discovery Pipeline UI demo — 100% dummy data, no real Discover wiring. */
(function () {
  "use strict";

  const SOURCES = [
    { id: "linkedin", name: "LinkedIn", color: "var(--src-linkedin)", hex: "#3b9eff" },
    { id: "greenhouse", name: "Greenhouse", color: "var(--src-greenhouse)", hex: "#3dbf8a" },
    { id: "lever", name: "Lever", color: "var(--src-lever)", hex: "#e8913a" },
    { id: "himalayas", name: "Himalayas", color: "var(--src-himalayas)", hex: "#c084fc" },
    { id: "builtin", name: "Built In", color: "var(--src-builtin)", hex: "#f472b6" },
  ];

  const STAGES = [
    "Discover",
    "Merge/Dedup",
    "Write",
    "JD",
    "Resolve URL",
    "Tag",
    "Prune",
    "Open",
  ];

  const PRUNE_REASONS = [
    "duplicate",
    "non-US",
    "contract",
    "seniority",
    "closed",
    "spam title",
  ];

  const TICK_MS = 1200;

  /** Per-source counts at Discover (seed), then attrition factors per stage index. */
  const state = {
    tick: 0,
    activeStage: 0,
    sourceIn: Object.fromEntries(SOURCES.map((s, i) => [s.id, 40 + i * 18])),
    stageTotals: STAGES.map(() => 0),
    /** stageIndex -> { sourceId -> count } */
    byStage: [],
    prune: Object.fromEntries(PRUNE_REASONS.map((r) => [r, 0])),
    running: true,
  };

  function clamp(n, lo, hi) {
    return Math.max(lo, Math.min(hi, n));
  }

  function recomputePipeline() {
    const byStage = [];
    // Discover = source intakes (with mild growth each tick)
    const discover = {};
    let total = 0;
    for (const s of SOURCES) {
      const base = state.sourceIn[s.id] || 0;
      discover[s.id] = base;
      total += base;
    }
    byStage.push({ ...discover });

    // Attrition curves (keep ~fraction of previous stage)
    const keep = [1, 0.72, 0.98, 0.91, 0.88, 0.96, 0.78, 0.99];
    for (let i = 1; i < STAGES.length; i++) {
      const prev = byStage[i - 1];
      const next = {};
      for (const s of SOURCES) {
        const k = keep[i] * (0.92 + ((s.id.charCodeAt(0) + i) % 7) * 0.015);
        next[s.id] = Math.max(0, Math.round(prev[s.id] * k));
      }
      byStage.push(next);
    }

    // Prune side exits grow from drop between Tag → Prune and Prune → Open
    const tag = byStage[5];
    const pruneStage = byStage[6];
    const open = byStage[7];
    let dropped = 0;
    for (const s of SOURCES) {
      dropped += Math.max(0, (tag[s.id] || 0) - (open[s.id] || 0));
    }
    // Distribute across reasons with a bit of jitter from tick
    let assigned = 0;
    PRUNE_REASONS.forEach((r, idx) => {
      const share = 0.12 + ((idx * 3 + state.tick) % 5) * 0.04;
      const n = Math.round(dropped * share);
      state.prune[r] = n;
      assigned += n;
    });
    // Fix rounding onto first reason
    state.prune[PRUNE_REASONS[0]] += Math.max(0, dropped - assigned);

    state.byStage = byStage;
    state.stageTotals = byStage.map((row) =>
      SOURCES.reduce((acc, s) => acc + (row[s.id] || 0), 0)
    );
  }

  function bumpTick() {
    state.tick += 1;
    // Grow intakes slowly; cycle active stage
    for (const s of SOURCES) {
      const bump = 1 + ((state.tick + s.id.length) % 4);
      state.sourceIn[s.id] = clamp(state.sourceIn[s.id] + bump, 20, 420);
    }
    state.activeStage = state.tick % STAGES.length;
    // Occasionally "finish" a cycle and soft-reset intakes a bit
    if (state.activeStage === 0 && state.tick > 0) {
      for (const s of SOURCES) {
        state.sourceIn[s.id] = Math.round(state.sourceIn[s.id] * 0.55) + 25;
      }
    }
    recomputePipeline();
    renderAll();
  }

  /* ——— Tabs ——— */
  function initTabs() {
    const tabs = document.querySelectorAll(".tab");
    tabs.forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-tab");
        tabs.forEach((t) => {
          const on = t === btn;
          t.classList.toggle("active", on);
          t.setAttribute("aria-selected", on ? "true" : "false");
        });
        document.querySelectorAll(".panel").forEach((p) => {
          const on = p.getAttribute("data-panel") === id;
          p.classList.toggle("active", on);
          if (on) p.removeAttribute("hidden");
          else p.setAttribute("hidden", "");
        });
        if (id === "c") resizeParticleCanvas();
      });
    });
  }

  /* ——— Approach A ——— */
  function renderA() {
    const sourcesEl = document.getElementById("a-sources");
    const trunkEl = document.getElementById("a-trunk");
    const prunesEl = document.getElementById("a-prunes");
    if (!sourcesEl || !trunkEl || !prunesEl) return;

    const discover = state.byStage[0] || {};
    const maxSrc = Math.max(1, ...SOURCES.map((s) => discover[s.id] || 0));

    sourcesEl.innerHTML = SOURCES.map((s, i) => {
      const n = discover[s.id] || 0;
      const active = state.activeStage === 0 && i === state.tick % SOURCES.length;
      return (
        `<div class="src-card${active ? " active" : ""}" style="border-left:3px solid ${s.hex}">` +
        `<div class="name">${s.name}</div>` +
        `<div class="count">${n}</div>` +
        `</div>`
      );
    }).join("");

    const maxTot = Math.max(1, ...state.stageTotals);
    trunkEl.innerHTML = STAGES.map((name, i) => {
      const tot = state.stageTotals[i] || 0;
      const pct = Math.round((tot / maxTot) * 100);
      let cls = "stage-row";
      if (i === state.activeStage) cls += " active";
      else if (i < state.activeStage) cls += " done";
      return (
        `<div class="${cls}">` +
        `<div class="stage-name">${name}</div>` +
        `<div class="stage-bar-wrap"><div class="stage-bar" style="width:${pct}%"></div></div>` +
        `<div class="stage-total">${tot}</div>` +
        `</div>`
      );
    }).join("");

    // Show prune chips once we've advanced past prune a few times, or always with fade-in
    const showPrune = state.tick > 2;
    prunesEl.innerHTML = PRUNE_REASONS.map((r) => {
      const n = state.prune[r] || 0;
      return (
        `<div class="prune-chip${showPrune ? " visible" : ""}">` +
        `${r} <span class="n">−${n}</span>` +
        `</div>`
      );
    }).join("");
    void maxSrc; // silence unused in some builds
  }

  /* ——— Approach B ——— */
  function renderB() {
    const legend = document.getElementById("b-legend");
    const stages = document.getElementById("b-stages");
    if (!legend || !stages) return;

    legend.innerHTML = SOURCES.map(
      (s) =>
        `<span class="leg"><i style="background:${s.hex}"></i>${s.name}</span>`
    ).join("");

    stages.innerHTML = STAGES.map((name, i) => {
      const row = state.byStage[i] || {};
      const tot = state.stageTotals[i] || 0;
      const segs = SOURCES.map((s) => {
        const n = row[s.id] || 0;
        const grow = Math.max(n, 0.0001);
        return `<div class="sk-seg" style="flex-grow:${grow};background:${s.hex}" title="${s.name}: ${n}"></div>`;
      }).join("");
      const detail = SOURCES.map((s) => {
        const n = row[s.id] || 0;
        return `<span style="color:${s.hex}">${s.name.slice(0, 3)} <b>${n}</b></span>`;
      }).join("");
      const active = i === state.activeStage ? " active" : "";
      return (
        `<div class="sk-stage${active}">` +
        `<div class="sk-stage-head"><span class="nm">${name}</span><span class="tot">${tot} jobs</span></div>` +
        `<div class="sk-bars">${segs}</div>` +
        `<div class="sk-detail">${detail}</div>` +
        `</div>`
      );
    }).join("");
  }

  /* ——— Approach C: particles ——— */
  const particles = [];
  const NODE_FRAC = [
    [0.08, 0.5],
    [0.2, 0.5],
    [0.34, 0.5],
    [0.48, 0.5],
    [0.62, 0.5],
    [0.74, 0.5],
    [0.86, 0.5],
    [0.96, 0.5],
  ];
  let canvas, ctx, rafId = 0;

  function resizeParticleCanvas() {
    const wrap = document.getElementById("particle-wrap");
    canvas = document.getElementById("particle-canvas");
    if (!wrap || !canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const w = wrap.clientWidth;
    const h = wrap.clientHeight;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    ctx = canvas.getContext("2d");
    if (ctx) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    placeLabels(w, h);
  }

  function placeLabels(w, h) {
    const el = document.getElementById("c-labels");
    if (!el) return;
    el.innerHTML = STAGES.map((name, i) => {
      const [fx, fy] = NODE_FRAC[i];
      const active = i === state.activeStage ? " active" : "";
      const tot = state.stageTotals[i] || 0;
      return (
        `<div class="p-node${active}" style="left:${fx * 100}%;top:${fy * 100}%">` +
        `${name}<span class="pc">${tot}</span>` +
        `</div>`
      );
    }).join("");
  }

  function spawnParticles() {
    const wrap = document.getElementById("particle-wrap");
    if (!wrap) return;
    const w = wrap.clientWidth;
    const h = wrap.clientHeight;
    const stage = state.activeStage;
    const from = Math.max(0, stage - 1);
    const to = stage;
    const [fx, fy] = NODE_FRAC[from];
    const [tx, ty] = NODE_FRAC[to];
    const src = SOURCES[state.tick % SOURCES.length];
    const n = 6 + (state.tick % 5);
    for (let i = 0; i < n; i++) {
      particles.push({
        x: fx * w + (Math.random() - 0.5) * 12,
        y: fy * h + (Math.random() - 0.5) * 40,
        tx: tx * w + (Math.random() - 0.5) * 12,
        ty: ty * h + (Math.random() - 0.5) * 40,
        life: 0,
        speed: 0.012 + Math.random() * 0.02,
        r: 1.5 + Math.random() * 2.2,
        color: src.hex,
        dead: false,
      });
    }
    // Cap
    while (particles.length > 180) particles.shift();
  }

  function drawParticles() {
    if (!ctx || !canvas) {
      rafId = requestAnimationFrame(drawParticles);
      return;
    }
    const wrap = document.getElementById("particle-wrap");
    if (!wrap) {
      rafId = requestAnimationFrame(drawParticles);
      return;
    }
    const w = wrap.clientWidth;
    const h = wrap.clientHeight;
    ctx.clearRect(0, 0, w, h);

    // faint rails
    ctx.strokeStyle = "#1a1a1a";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let i = 0; i < NODE_FRAC.length - 1; i++) {
      const [x0, y0] = NODE_FRAC[i];
      const [x1, y1] = NODE_FRAC[i + 1];
      ctx.moveTo(x0 * w, y0 * h);
      ctx.lineTo(x1 * w, y1 * h);
    }
    ctx.stroke();

    for (const p of particles) {
      p.life += p.speed;
      if (p.life >= 1) {
        p.dead = true;
        continue;
      }
      const t = p.life;
      const ease = t * t * (3 - 2 * t);
      const x = p.x + (p.tx - p.x) * ease;
      const y = p.y + (p.ty - p.y) * ease + Math.sin(t * Math.PI) * 8;
      ctx.beginPath();
      ctx.fillStyle = p.color;
      ctx.globalAlpha = 0.35 + 0.55 * (1 - Math.abs(t - 0.5) * 2);
      ctx.arc(x, y, p.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1;
    }
    for (let i = particles.length - 1; i >= 0; i--) {
      if (particles[i].dead) particles.splice(i, 1);
    }
    rafId = requestAnimationFrame(drawParticles);
  }

  function renderC() {
    const wrap = document.getElementById("particle-wrap");
    if (!wrap) return;
    placeLabels(wrap.clientWidth, wrap.clientHeight);
    spawnParticles();
  }

  function renderAll() {
    renderA();
    renderB();
    renderC();
  }

  function init() {
    initTabs();
    recomputePipeline();
    renderAll();
    resizeParticleCanvas();
    window.addEventListener("resize", resizeParticleCanvas);
    rafId = requestAnimationFrame(drawParticles);
    setInterval(bumpTick, TICK_MS);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
