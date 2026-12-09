/* Discovery architecture flow — DEMO + LIVE particles.
 *
 * Mount via DiscoveryPipeline.mount(el, opts).
 * Used by OmniDex Discovery tab (#discovery) and /pipeline-demo-particles.
 *
 * Topology (matches discovery_sources / discovery_complete / server phases):
 *   Tracker (optional) · Scout ∥ Feeds → PRE_ATS pool
 *   ATS (∥ PRE_ATS when PARALLEL_ATS_WITH_PRE) → ATS pool
 *   → Merge cycle: Dedup listings ⇄ Write
 *   → Dedup jobs → Backfill JD ‖ Resolve URL → Tag → Prune → Open
 *   Prune failures drift off-path to Dropped sink (by_reason)
 *
 * Modes:
 *   Demo — simulated particle counts + motion
 *   Live — /api/status metrics + particles spawned from real deltas
 *          (source count↑, phase move, by_reason↑ → Dropped, added/open↑)
 */
(function (global) {
  "use strict";

  const MODE_STORAGE_KEY = "omnidex-discovery-arch-mode";

  const SOURCE_HEX = {
    indeed: "#3b9eff",
    linkedin: "#5aadff",
    builtin: "#f472b6",
    remoteok: "#fb7185",
    himalayas: "#c084fc",
    remotive: "#2dd4bf",
    jobicy: "#67e8f9",
    rss_feeds: "#a3e635",
    adzuna_us: "#86efac",
    adzuna: "#4ade80",
    expresskaam: "#fbbf24",
    internshala: "#22d3ee",
    greenhouse: "#3dbf8a",
    lever: "#e8913a",
    ashby: "#f5c542",
    recruitee: "#818cf8",
    personio: "#fb923c",
    smartrecruiters: "#4ade80",
    workable: "#34d399",
    rippling: "#22d3ee",
    breezy: "#38bdf8",
    bamboohr: "#84cc16",
    teamtailor: "#f472b6",
    jazzhr: "#a78bfa",
    pinpoint: "#f59e0b",
  };

  const ATS_LANE_IDS = new Set([
    "greenhouse", "lever", "ashby", "recruitee", "personio",
    "smartrecruiters", "workable", "rippling", "breezy", "bamboohr",
    "teamtailor", "jazzhr", "pinpoint",
  ]);

  function laneForSourceId(id) {
    if (id === "indeed" || id === "linkedin") return "scout";
    if (ATS_LANE_IDS.has(id)) return "ats";
    return "feeds";
  }

  function catalogToSources(rows) {
    return (Array.isArray(rows) ? rows : [])
      .filter((r) => r && r.id)
      .map((r) => ({
        id: r.id,
        name: r.label || r.name || r.id,
        hex: r.hex || SOURCE_HEX[r.id] || "#7a828c",
        lane: r.lane || laneForSourceId(r.id),
      }));
  }

  function liveSourceCatalog() {
    const snap = (typeof DISCOVERY_SOURCE_CATALOG !== "undefined" && Array.isArray(DISCOVERY_SOURCE_CATALOG))
      ? DISCOVERY_SOURCE_CATALOG
      : [];
    if (snap.length) return catalogToSources(snap);
    return catalogToSources(Object.keys(SOURCE_HEX).map((id) => ({
      id,
      label: id,
      lane: laneForSourceId(id),
    })));
  }

  let SOURCES = liveSourceCatalog();
  let SOURCE_BY_ID = Object.fromEntries(SOURCES.map((s) => [s.id, s]));

  function refreshSourceCatalog() {
    const next = liveSourceCatalog();
    SOURCES.splice(0, SOURCES.length, ...next);
    for (const key of Object.keys(SOURCE_BY_ID)) delete SOURCE_BY_ID[key];
    for (const src of SOURCES) SOURCE_BY_ID[src.id] = src;
  }

  /**
   * Architecture nodes (not a serial sausage).
   * Particle path uses `path` order; visual layout is parallel lanes + fork.
   */
  const NODES = [
    { id: "tracker", label: "Tracker", kind: "side", hint: "Tracked companies" },
    { id: "scout", label: "Scout", kind: "lane", lane: "scout", hint: "indeed · linkedin" },
    { id: "feeds", label: "Feeds", kind: "lane", lane: "feeds", hint: "builtin · himalayas · remotive · …" },
    { id: "pre_ats", label: "PRE_ATS", kind: "pool", hint: "Listing pool" },
    { id: "ats", label: "ATS", kind: "lane", lane: "ats", hint: "greenhouse · lever · ashby · …" },
    { id: "ats_pool", label: "ATS pool", kind: "pool", hint: "Board listings" },
    {
      id: "merge",
      label: "Merge cycle",
      kind: "loop",
      hint: "Dedup listings ⇄ Write",
      sub: ["Dedup listings", "Write"],
    },
    { id: "dedup_jobs", label: "Dedup jobs", kind: "stage", hint: "Merge duplicate jobs" },
    { id: "backfill_jd", label: "Backfill JD", kind: "fork", fork: "jd", hint: "Auto during Discover" },
    { id: "resolve", label: "Resolve URL", kind: "fork", fork: "resolve", hint: "Manual — Resolve button" },
    { id: "tag", label: "Tag", kind: "stage", hint: "Stamp from JD" },
    { id: "prune", label: "Prune", kind: "stage", hint: "Rule-based filter" },
    { id: "linkedin_enrich", label: "LI enrich", kind: "stage", hint: "New LinkedIn Resolve & Fetch after prune" },
    { id: "adzuna_enrich", label: "Adzuna enrich", kind: "stage", hint: "New Adzuna Resolve & Fetch after prune" },
    { id: "open", label: "Open queue", kind: "sink", hint: "Ready for triage" },
    { id: "dropped", label: "Dropped", kind: "sink", hint: "Off main path" },
  ];

  /** Map server discovery.phase (+ completion_subphase) → architecture node id(s). */
  const PHASE_TO_NODES = {
    starting: ["scout", "feeds", "ats", "pre_ats", "ats_pool"],
    resuming: ["scout", "feeds", "ats", "pre_ats", "ats_pool"],
    // Parallel default overlaps PRE_ATS∥ATS — keep ATS lit during "scraping".
    scraping: ["scout", "feeds", "ats", "pre_ats", "ats_pool"],
    scout: ["scout", "feeds", "ats", "pre_ats", "ats_pool"],
    builtin: ["feeds", "pre_ats"],
    ats: ["ats", "ats_pool"],
    // Tracker often runs while sources are already collecting (parallel path).
    tracker: ["tracker", "scout", "feeds", "ats", "pre_ats", "ats_pool"],
    dedup: ["merge"],
    write: ["merge"],
    merge: ["merge"],
    completing: ["merge", "dedup_jobs"],
    dedup_jobs: ["dedup_jobs"],
    backfill_jd: ["backfill_jd"],
    resolving: ["resolve"],
    resolve: ["resolve"],
    tag: ["tag"],
    tagging: ["tag", "prune"],
    prune: ["prune"],
    linkedin_enrich: ["linkedin_enrich"],
    adzuna_enrich: ["adzuna_enrich"],
    agent_recovery: ["tracker"],
    aborting: [],
  };

  const PRUNE_REASONS = [
    { id: "excessive_yoe", label: "excessive YOE" },
    { id: "management_track", label: "management" },
    { id: "non_us_location", label: "non-US" },
    { id: "clearance_or_intel", label: "clearance" },
    { id: "stale_listing", label: "stale" },
    { id: "citizenship_or_greencard", label: "citizen/GC" },
  ];

  const TICK_MS_DEFAULT = 900;
  const MAX_PARTICLES = 360;
  const DWELL_MS = 200;
  const TRAVEL_MS_BASE = 480;
  /** Live: max new particles per status ingest (all sources). */
  const LIVE_SPAWN_BUDGET = 56;
  /** Live: max new particles per source per ingest. */
  const LIVE_SPAWN_PER_SRC = 14;
  /** Live: max particles to seed from an already-positive count on first Live ingest. */
  const LIVE_SEED_PER_SRC = 8;

  function clamp(n, lo, hi) {
    return Math.max(lo, Math.min(hi, n));
  }

  function easeInOut(t) {
    return t * t * (3 - 2 * t);
  }

  function emptyBySource() {
    return Object.fromEntries(SOURCES.map((s) => [s.id, 0]));
  }

  function sumBySource(row) {
    return Object.keys(row || {}).reduce((acc, k) => acc + (Number(row[k]) || 0), 0);
  }

  function laneEntryNodes(lane) {
    if (lane === "scout") return ["scout", "pre_ats"];
    if (lane === "feeds") return ["feeds", "pre_ats"];
    if (lane === "ats") return ["ats", "ats_pool"];
    return ["scout", "pre_ats"];
  }

  function createState() {
    return {
      tick: 0,
      running: true,
      demoMode: true,
      activePhase: null,
      activeSubphase: null,
      activeNodeIds: [],
      phaseLabel: null,
      sourceIn: Object.fromEntries(SOURCES.map((s, i) => [s.id, 18 + i * 7])),
      /** Peak per-source counts for the current Discover run (sticky when server clears). */
      peakSourceIn: emptyBySource(),
      sourceStatus: {},
      byNode: {},
      nodeDisplay: {},
      prune: Object.fromEntries(PRUNE_REASONS.map((r) => [r.id, 0])),
      openAccum: emptyBySource(),
      openTotal: 0,
      nodePresence: Object.fromEntries(NODES.map((n) => [n.id, emptyBySource()])),
      droppedTotal: 0,
      completion: {},
      pipelineCounts: null,
      recentRoutes: [],
      lastJobsAdded: null,
      liveRunning: false,
      liveRunId: null,
      /** In-flight + recently spawned Live particles. */
      liveParticleCount: 0,
      /** Poll overlay (independent of Discover). */
      continuousPollRunning: false,
      continuousPollActiveSources: [],
      continuousPollBySource: {},
      continuousPollFingerprint: null,
      /** Coverage status dot: ok | off | issue */
      coverageHealth: "off",
      coverageHealthTitle: "Coverage off",
      /** Multi-line POLL hover panel text */
      pollHealthPanel: "Poll health — waiting…",
    };
  }

  function recomputePipeline(state) {
    const byNode = Object.fromEntries(NODES.map((n) => [n.id, emptyBySource()]));

    for (const s of SOURCES) {
      const n = state.sourceIn[s.id] || 0;
      const entry = laneEntryNodes(s.lane);
      byNode.tracker[s.id] = Math.round(n * 0.1);
      byNode[entry[0]][s.id] = n;
      byNode[entry[1]][s.id] = Math.round(n * 0.92);
    }

    // Merge absorbs both pools (cross-source dedup collapse).
    for (const s of SOURCES) {
      const pre = byNode.pre_ats[s.id] || 0;
      const ats = byNode.ats_pool[s.id] || 0;
      byNode.merge[s.id] = Math.round((pre + ats) * 0.55);
    }

    const keep = {
      dedup_jobs: 0.88,
      backfill_jd: 0.47,
      resolve: 0.47,
      tag: 0.96,
      prune: 0.72,
      linkedin_enrich: 0.85,
      adzuna_enrich: 0.85,
      open: 0.98,
    };
    for (const s of SOURCES) {
      const base = byNode.merge[s.id] || 0;
      byNode.dedup_jobs[s.id] = Math.round(base * keep.dedup_jobs);
      const after = byNode.dedup_jobs[s.id];
      byNode.backfill_jd[s.id] = Math.round(after * keep.backfill_jd);
      byNode.resolve[s.id] = Math.round(after * keep.resolve);
      byNode.tag[s.id] = Math.round(
        (byNode.backfill_jd[s.id] + byNode.resolve[s.id]) * keep.tag
      );
      byNode.prune[s.id] = Math.round(byNode.tag[s.id] * keep.prune);
      byNode.open[s.id] = Math.round(byNode.prune[s.id] * keep.open);
    }

    let dropped = 0;
    for (const s of SOURCES) {
      dropped += Math.max(0, (byNode.tag[s.id] || 0) - (byNode.open[s.id] || 0));
    }
    let assigned = 0;
    PRUNE_REASONS.forEach((r, idx) => {
      const share = 0.08 + ((idx * 3 + state.tick) % 5) * 0.03;
      const n = Math.round(dropped * share);
      state.prune[r.id] = n;
      assigned += n;
    });
    state.prune[PRUNE_REASONS[0].id] += Math.max(0, dropped - assigned);
    state.droppedTotal = dropped;
    byNode.dropped = emptyBySource();
    for (const s of SOURCES) {
      byNode.dropped[s.id] = Math.max(
        0,
        (byNode.tag[s.id] || 0) - (byNode.open[s.id] || 0)
      );
    }

    state.byNode = byNode;

    for (const n of NODES) {
      const model = byNode[n.id] || emptyBySource();
      const presence = state.nodePresence[n.id];
      for (const s of SOURCES) {
        const target = model[s.id] || 0;
        const cur = presence[s.id] || 0;
        presence[s.id] = Math.round(cur * 0.5 + target * 0.5);
      }
    }

    const openRow = byNode.open || emptyBySource();
    for (const s of SOURCES) {
      state.openAccum[s.id] = Math.max(state.openAccum[s.id] || 0, openRow[s.id] || 0);
    }
    state.openTotal = sumBySource(state.openAccum);
    state.nodeMetrics = buildNodeMetrics(state);
  }

  function bumpSimulator(state) {
    state.tick += 1;
    for (const s of SOURCES) {
      const bump = 1 + ((state.tick + s.id.length) % 4);
      state.sourceIn[s.id] = clamp((state.sourceIn[s.id] || 0) + bump, 8, 380);
    }
    if (state.tick % 10 === 0) {
      for (const s of SOURCES) {
        state.sourceIn[s.id] = Math.round(state.sourceIn[s.id] * 0.62) + 14;
      }
    }
    recomputePipeline(state);
  }

  function nodesForPhase(phase, subphase) {
    if (!phase) return [];
    const key = String(phase).toLowerCase();
    const sub = subphase ? String(subphase).toLowerCase() : "";
    if (
      (key === "completing" || key === "resuming") &&
      sub &&
      sub !== "completing" &&
      PHASE_TO_NODES[sub]
    ) {
      return PHASE_TO_NODES[sub].slice();
    }
    return PHASE_TO_NODES[key] ? PHASE_TO_NODES[key].slice() : [];
  }

  const SCRAPE_LIKE_PHASES = new Set([
    "starting", "scraping", "scout", "builtin", "ats", "resuming", "tracker",
  ]);

  /** Extra nodes to highlight from live collecting/pending source rows. */
  function nodesForCollectingSources(sources) {
    const out = new Set();
    const rows = Array.isArray(sources) ? sources : [];
    for (const row of rows) {
      if (!row || row.enabled === false) continue;
      const st = String(row.status || "");
      if (st !== "collecting" && st !== "pending") continue;
      const lane = laneForSourceId(row.id);
      for (const n of laneEntryNodes(lane)) out.add(n);
    }
    return [...out];
  }

  function fmtStep(done, total) {
    if (total == null && done == null) return null;
    if (total != null && total > 0) return `${Number(done) || 0}/${Number(total)}`;
    if (done != null) return String(Number(done) || 0);
    return null;
  }

  const NODE_FLOW_HTML =
    `<div class="dp-node-flow">` +
    `<span class="dp-st" data-st="in" title="Processed today (local midnight→midnight)">in <b>0</b></span>` +
    `<span class="dp-st" data-st="fwd" title="Forwarded to next stage today">→ <b>0</b></span>` +
    `<span class="dp-st" data-st="drop" title="Dropped at this stage today">↓ <b>0</b></span>` +
    `</div>` +
    `<div class="dp-node-detail" data-dp="detail">` +
    `<div class="dp-node-detail-body" data-dp="detail-body"></div></div>`;

  function sourceDetailLines(row, statusMap) {
    const lines = [];
    const ids = new Set(SOURCES.map((s) => s.id));
    for (const id of Object.keys(statusMap || {})) ids.add(id);
    for (const id of ids) {
      const n = (row && row[id]) || 0;
      const st = (statusMap && statusMap[id]) || "";
      if (n <= 0 && !st) continue;
      const meta = SOURCE_BY_ID[id] || { name: id };
      lines.push(
        `<span class="dp-det-src" style="--src:${meta.hex || "#7a828c"}">` +
        `${meta.name}: <b>${n}</b>${st ? ` · ${st}` : ""}</span>`
      );
    }
    return lines;
  }

  function pipelineRow(row) {
    if (!row || typeof row !== "object") {
      return { in: 0, fwd: 0, drop: 0, waiting: 0, completed: 0 };
    }
    return {
      in: Number(row.in) || 0,
      fwd: Number(row.fwd) || 0,
      drop: Number(row.drop) || 0,
      waiting: Number(row.waiting) || 0,
      completed: Number(row.completed) || 0,
    };
  }

  function buildPathForSteps(steps) {
    const path = [];
    const laneEntry = ["scout", "pre_ats"];
    path.push(...laneEntry, "merge", "dedup_jobs");
    let fork = "backfill_jd";
    for (const step of steps || []) {
      if (step === "backfill_jd") {
        path.push("backfill_jd");
        fork = "backfill_jd";
      } else if (step === "resolve") {
        path.push("resolve");
        fork = "resolve";
      }
    }
    path.push("tag", "prune", "linkedin_enrich", "adzuna_enrich", "open");
    return { path, fork };
  }

  function buildNodeMetrics(state) {
    const pipe = state.pipelineCounts;
    if (!state.demoMode && pipe && typeof pipe === "object") {
      const mkFromPipe = (id, detailLines) => {
        const r = pipelineRow(pipe[id]);
        return {
          in: r.in,
          fwd: r.fwd,
          drop: r.drop,
          detailHtml: (detailLines || [])
            .map((l) => `<div class="dp-det-row">${l}</div>`)
            .join(""),
        };
      };
      const dropLines = Object.entries(state.prune || {})
        .filter(([, n]) => Number(n) > 0)
        .sort((a, b) => b[1] - a[1])
        .map(([id, n]) => {
          const label = (PRUNE_REASONS.find((r) => r.id === id) || { label: id }).label;
          return `<span class="dp-det-drop">${label}: <b>−${n}</b></span>`;
        });
      const openTotal = Number(state.openTotal) || pipelineRow(pipe.open).completed || 0;
      return {
        tracker: mkFromPipe("tracker", ["Optional tracked-company filter"]),
        scout: mkFromPipe("scout", []),
        feeds: mkFromPipe("feeds", []),
        ats: mkFromPipe("ats", []),
        pre_ats: mkFromPipe("pre_ats", []),
        ats_pool: mkFromPipe("ats_pool", []),
        merge: mkFromPipe("merge", []),
        dedup_jobs: mkFromPipe("dedup_jobs", []),
        backfill_jd: mkFromPipe("backfill_jd", ["Per-job when JD incomplete"]),
        resolve: mkFromPipe("resolve", []),
        tag: mkFromPipe("tag", []),
        prune: mkFromPipe("prune", dropLines),
        open: mkFromPipe("open", [`Open total: <b>${openTotal}</b>`]),
        dropped: mkFromPipe("dropped", dropLines),
      };
    }

    const byNode = state.byNode || {};
    const disp = state.nodeDisplay || {};
    const prune = state.prune || {};
    const statusMap = state.sourceStatus || {};
    const dropped = Number(state.droppedTotal) || 0;
    const openTotal = Number(state.openTotal) || 0;
    const openRow = state.openAccum || emptyBySource();

    const numFromDisp = (id) => {
      const raw = disp[id];
      if (raw == null || raw === "" || raw === "—" || raw === "✓") return null;
      const m = String(raw).match(/(\d+)/);
      return m ? Number(m[1]) : null;
    };
    const sumNode = (id) => {
      const fromDisp = numFromDisp(id);
      if (!state.demoMode && fromDisp != null) return fromDisp;
      return sumBySource(byNode[id] || emptyBySource());
    };

    const scoutN = sumNode("scout");
    const feedsN = sumNode("feeds");
    const atsN = sumNode("ats");
    const preN = Math.max(sumNode("pre_ats"), scoutN + feedsN);
    const atsPoolN = Math.max(sumNode("ats_pool"), atsN);
    const mergeIn = preN + atsPoolN;
    const mergeN = sumNode("merge") || mergeIn;
    const dedupN = sumNode("dedup_jobs");
    const tagN = sumNode("tag");
    const pruneN = sumNode("prune") || dropped;
    const resolveN = numFromDisp("resolve");
    const resolveFmt = disp.resolve;

    const mk = (inn, fwd, drop, detailLines) => ({
      in: Math.max(0, inn || 0),
      fwd: Math.max(0, fwd || 0),
      drop: Math.max(0, drop || 0),
      detailHtml: (detailLines || [])
        .map((l) => `<div class="dp-det-row">${l}</div>`)
        .join(""),
    });

    const pruneDrop = dropped || pruneN;
    const openLines = sourceDetailLines(openRow, statusMap).concat(
      openTotal > 0 && !sourceDetailLines(openRow, statusMap).length
        ? [`<span class="dp-det-note">Total added to Open: <b>${openTotal}</b></span>`]
        : []
    );
    const dropLines = Object.entries(prune)
      .filter(([, n]) => Number(n) > 0)
      .sort((a, b) => b[1] - a[1])
      .map(([id, n]) => {
        const label = (PRUNE_REASONS.find((r) => r.id === id) || { label: id }).label;
        return `<span class="dp-det-drop">${label}: <b>−${n}</b></span>`;
      });

    return {
      tracker: mk(0, 0, 0, ["Optional tracked-company filter"]),
      scout: mk(scoutN, scoutN, 0, sourceDetailLines(byNode.scout, statusMap)),
      feeds: mk(feedsN, feedsN, 0, sourceDetailLines(byNode.feeds, statusMap)),
      ats: mk(atsN, atsN, 0, sourceDetailLines(byNode.ats, statusMap)),
      pre_ats: mk(preN, mergeIn, 0, [
        `Scout+Feeds listings pooled: <b>${preN}</b>`,
        ...sourceDetailLines(byNode.pre_ats, statusMap),
      ]),
      ats_pool: mk(atsPoolN, mergeIn, 0, [
        `ATS board listings: <b>${atsPoolN}</b>`,
        ...sourceDetailLines(byNode.ats_pool, statusMap),
      ]),
      merge: mk(mergeIn, dedupN || mergeN, Math.max(0, mergeIn - (dedupN || mergeN)), [
        `Listings in: <b>${mergeIn}</b>`,
        `After merge/write: <b>${mergeN}</b>`,
      ]),
      dedup_jobs: mk(
        dedupN || mergeN,
        tagN || dedupN,
        Math.max(0, (mergeN || dedupN) - (tagN || dedupN)),
        [`Unique jobs: <b>${dedupN || mergeN}</b>`]
      ),
      backfill_jd: mk(tagN, tagN, 0, ["JD backfill during Discover"]),
      resolve: mk(
        resolveN != null ? resolveN : 0,
        tagN || dedupN,
        0,
        resolveFmt
          ? [`Resolve progress: <b>${resolveFmt}</b>`]
          : ["Manual — Discover → Resolve / per-job Resolve ATS"]
      ),
      tag: mk(tagN || dedupN, pruneN || tagN, 0, [`Tagged: <b>${tagN || dedupN}</b>`]),
      prune: mk(
        tagN || dedupN,
        openTotal,
        pruneDrop,
        dropLines.length ? dropLines : [`Pruned: <b>${pruneDrop}</b>`]
      ),
      open: mk(openTotal, openTotal, 0, openLines.length ? openLines : [`Open total: <b>${openTotal}</b>`]),
      dropped: mk(pruneDrop, 0, pruneDrop, dropLines),
    };
  }

  function renderNodeMetrics(root, state) {
    if (!root) return;
    const metrics = state.nodeMetrics || buildNodeMetrics(state);
    state.nodeMetrics = metrics;
    for (const n of NODES) {
      const node = root.querySelector(`.dp-node[data-node="${n.id}"]`);
      if (!node) continue;
      const m = metrics[n.id] || { in: 0, fwd: 0, drop: 0, detailHtml: "" };
      for (const key of ["in", "fwd", "drop"]) {
        const el = node.querySelector(`[data-st="${key}"] b`);
        if (el) el.textContent = String(m[key] ?? 0);
      }
      const body = node.querySelector('[data-dp="detail-body"]');
      if (body) body.innerHTML = m.detailHtml || "";
    }
  }

  /**
   * Apply live /api/status discovery fields onto architecture counts.
   * Mutates state.nodePresence / sourceIn / prune / open / nodeDisplay.
   */
  function applyLiveMetrics(state, disc, openCount) {
    if (!disc || typeof disc !== "object") return;

    const prog = disc.progress || {};
    const sources = Array.isArray(disc.sources) ? disc.sources : [];
    const completion = disc.completion && typeof disc.completion === "object"
      ? disc.completion
      : {};

    const runId = disc.run_id != null ? String(disc.run_id) : null;
    const wasRunning = !!state.liveRunning;
    state.liveRunning = !!disc.running;
    // New Discover run → clear sticky peaks so stale counts don't linger.
    if (
      (state.liveRunning && !wasRunning) ||
      (runId && runId !== state.liveRunId)
    ) {
      state.peakSourceIn = emptyBySource();
    }
    if (runId) state.liveRunId = runId;

    state.completion = completion;
    state.pipelineCounts =
      prog.pipeline_counts && typeof prog.pipeline_counts === "object"
        ? prog.pipeline_counts
        : null;
    state.recentRoutes = Array.isArray(prog.recent_routes) ? prog.recent_routes : [];
    state.lastJobsAdded =
      disc.last_jobs_added != null ? Number(disc.last_jobs_added) : null;
    state.phaseLabel = disc.phase_label || null;

    // Per-source counts + status (sticky peak while running when server clears counts).
    const sourceIn = emptyBySource();
    const sourceStatus = {};
    const extraPresence = {};
    if (!state.peakSourceIn) state.peakSourceIn = emptyBySource();
    for (const row of sources) {
      const id = row && row.id;
      if (!id) continue;
      const n = Number(row.count) || 0;
      sourceStatus[id] = row.status || (row.enabled === false ? "skipped" : "");
      if (n > (state.peakSourceIn[id] || 0)) state.peakSourceIn[id] = n;
      const displayN =
        n > 0
          ? n
          : state.liveRunning && (state.peakSourceIn[id] || 0) > 0
            ? state.peakSourceIn[id]
            : n;
      if (sourceIn[id] != null) sourceIn[id] = displayN;
      else {
        sourceIn[id] = displayN;
        extraPresence[id] = displayN;
      }
    }
    state.sourceIn = sourceIn;
    state.sourceStatus = sourceStatus;

    const byNode = Object.fromEntries(NODES.map((n) => [n.id, emptyBySource()]));
    const display = {};

    for (const s of SOURCES) {
      const n = sourceIn[s.id] || 0;
      const entry = laneEntryNodes(s.lane);
      byNode.tracker[s.id] = 0;
      byNode[entry[0]][s.id] = n;
      byNode[entry[1]][s.id] = n;
    }
    // Unknown catalog sources (india ATS extras, …) fold into lane totals via display.
    let scoutExtra = 0;
    let feedsExtra = 0;
    let atsExtra = 0;
    for (const [id, n] of Object.entries(extraPresence)) {
      const lane = laneForSourceId(id);
      if (lane === "scout") scoutExtra += n;
      else if (lane === "ats") atsExtra += n;
      else feedsExtra += n;
    }

    const scoutN = sumBySource(byNode.scout) + scoutExtra;
    const feedsN = sumBySource(byNode.feeds) + feedsExtra;
    const atsN = sumBySource(byNode.ats) + atsExtra;
    const preN = scoutN + feedsN;
    const atsPoolN = atsN;

    display.scout = String(scoutN);
    display.feeds = String(feedsN);
    display.ats = String(atsN);
    display.pre_ats = String(preN);
    display.ats_pool = String(atsPoolN);
    display.tracker = "opt";

    const listings = Number(prog.listings) || 0;
    const inputListings = Number(prog.input_listings) || 0;
    const merged = Number(prog.merged) || 0;
    const qualified = Number(prog.qualified) || 0;
    const added = Number(prog.added) || 0;
    const pruned = Number(prog.pruned) || 0;
    const stepDone = prog.step_done;
    const stepTotal = prog.step_total;
    const resolveDone =
      disc.resolve_done != null ? disc.resolve_done : prog.resolve_done;
    const resolveTotal =
      disc.resolve_total != null ? disc.resolve_total : prog.resolve_total;

    const phase = String(disc.phase || "").toLowerCase();
    const sub = String(disc.completion_subphase || "").toLowerCase();
    const mergeStep = fmtStep(stepDone, stepTotal);
    const poolListings = preN + atsPoolN;
    // Prefer progress.listings when sources were cleared after scrape.
    const effectiveListings =
      listings > 0 ? listings : poolListings > 0 ? poolListings : inputListings;

    // Merge cycle / WRITE: never leave the node at 0 when progress has real data.
    if (
      (phase === "write" || phase === "dedup" || phase === "merge" || sub === "merge") &&
      mergeStep
    ) {
      display.merge = mergeStep;
    } else if (
      (phase === "write" || phase === "dedup" || phase === "merge" || sub === "merge") &&
      (added > 0 || merged > 0 || inputListings > 0 || effectiveListings > 0)
    ) {
      if (added > 0 && (merged > 0 || inputListings > 0 || effectiveListings > 0)) {
        const base = merged || inputListings || effectiveListings;
        display.merge = `${base} · +${added}`;
      } else if (added > 0) {
        display.merge = `+${added}`;
      } else if (merged > 0) {
        display.merge = String(merged);
      } else {
        display.merge = String(inputListings || effectiveListings);
      }
    } else if (merged > 0) {
      display.merge = String(merged);
    } else if (inputListings > 0) {
      display.merge = String(inputListings);
    } else if (added > 0 && (phase === "write" || phase === "completing" || sub === "merge")) {
      display.merge = `+${added}`;
    } else {
      display.merge = String(effectiveListings || 0);
    }

    // When pools are empty but progress still has listings (write after scrape),
    // surface that volume on PRE_ATS so the diagram isn't all zeros.
    if (poolListings === 0 && effectiveListings > 0 && state.liveRunning) {
      if (phase === "write" || phase === "dedup" || phase === "merge" ||
          phase === "completing" || phase === "dedup_jobs" || sub === "merge") {
        display.pre_ats = String(effectiveListings);
      }
    }

    if (qualified > 0) display.dedup_jobs = String(qualified);
    else if (added > 0 && (phase === "write" || phase === "dedup_jobs" || phase === "completing")) {
      display.dedup_jobs = `+${added}`;
    } else if (added > 0) display.dedup_jobs = `+${added}`;
    else display.dedup_jobs = completion.dedup_jobs ? "✓" : "0";

    if (phase === "backfill_jd" || sub === "backfill_jd") {
      display.backfill_jd = fmtStep(stepDone, stepTotal) || "…";
    } else if (completion.backfill_jd) {
      display.backfill_jd = "✓";
    } else {
      display.backfill_jd = "—";
    }

    const resolveFmt = fmtStep(resolveDone, resolveTotal);
    if (resolveFmt) display.resolve = resolveFmt;
    else if (phase === "resolving" || sub === "resolve" || disc.resolve_only) {
      display.resolve = completion.resolve ? "✓" : "…";
    } else {
      // Discover auto-path skips resolve (manual Resolve button / resolve-links).
      display.resolve = "—";
    }

    if (phase === "tag" || phase === "tagging" || sub === "tag") {
      display.tag = fmtStep(stepDone, stepTotal) || "…";
    } else if (completion.tag) {
      display.tag = "✓";
    } else {
      display.tag = "0";
    }

    if (phase === "prune" || sub === "prune") {
      display.prune = pruned > 0 ? String(pruned) : fmtStep(stepDone, stepTotal) || "…";
    } else {
      display.prune = String(pruned);
    }

    const openFromStatus =
      prog.jobs_open != null && prog.jobs_open !== ""
        ? Number(prog.jobs_open)
        : null;
    const open =
      openCount != null && openCount !== ""
        ? Number(openCount)
        : openFromStatus != null
          ? openFromStatus
          : added > 0
            ? added
            : state.lastJobsAdded != null
              ? Number(state.lastJobsAdded)
              : 0;
    display.open = String(Math.max(0, open || 0));
    state.openTotal = Math.max(0, open || 0);

    // Server pipeline_counts: honest per-module by-source presence (no estimates).
    const openRow = emptyBySource();
    if (state.pipelineCounts && typeof state.pipelineCounts === "object") {
      for (const n of NODES) {
        const row = state.pipelineCounts[n.id];
        const bySrc = row && row.by_source ? row.by_source : null;
        if (bySrc) {
          for (const [sid, srow] of Object.entries(bySrc)) {
            const v = Number(srow.in || srow.completed || srow.fwd) || 0;
            if (v > 0) openRow[sid] = (openRow[sid] || 0) + (n.id === "open" ? v : 0);
            byNode[n.id][sid] = Number(srow.in || srow.completed) || 0;
          }
        } else if (row) {
          const tot = Number(row.in || row.completed) || 0;
          if (tot > 0 && n.id === "open") {
            const srcTot = Math.max(1, sumBySource(sourceIn));
            for (const s of SOURCES) {
              openRow[s.id] = Math.round((tot * (sourceIn[s.id] || 0)) / srcTot);
            }
          }
        }
      }
      const openPipe = state.pipelineCounts.open;
      if (openPipe && Number(openPipe.completed) > 0) {
        state.openTotal = Number(openPipe.completed);
        display.open = String(state.openTotal);
      }
    } else {
      // Legacy: spread open across sources proportionally (best-effort).
      const srcTot = Math.max(1, sumBySource(sourceIn));
      for (const s of SOURCES) {
        const share = (sourceIn[s.id] || 0) / srcTot;
        openRow[s.id] = Math.round(state.openTotal * share);
        byNode.open[s.id] = openRow[s.id];
      }
    }
    state.openAccum = openRow;

    // Dropped / prune reasons
    const byReason = prog.by_reason || {};
    const prune = Object.fromEntries(PRUNE_REASONS.map((r) => [r.id, 0]));
    let dropped = 0;
    for (const [reason, count] of Object.entries(byReason)) {
      const n = Number(count) || 0;
      dropped += n;
      if (prune[reason] != null) prune[reason] = n;
      else prune[reason] = n;
    }
    if (dropped === 0 && pruned > 0) dropped = pruned;
    state.prune = prune;
    state.droppedTotal = dropped;
    display.dropped = String(dropped);

    // Seed nodePresence for share bars (demo particle code also uses this).
    for (const n of NODES) {
      const presence = state.nodePresence[n.id] || emptyBySource();
      const model = byNode[n.id] || emptyBySource();
      for (const s of SOURCES) {
        presence[s.id] = model[s.id] || 0;
      }
      state.nodePresence[n.id] = presence;
    }
    state.byNode = byNode;
    state.nodeDisplay = display;
    state.nodeMetrics = buildNodeMetrics(state);
  }

  /** Highlight active phase; in Live mode also apply real metrics. */
  function ingestFromStatus(state, status, opts) {
    opts = opts || {};
    if (!status || typeof status !== "object") return false;
    const disc = status.discovery || status;
    const running = !!(disc && disc.running);
    const phase = running ? disc.phase || null : disc.phase || null;
    const sub = disc && disc.completion_subphase ? disc.completion_subphase : null;
    // Prefer completion_subphase when phase is completing/resuming.
    let next = nodesForPhase(phase, sub);
    // Live: always light lanes for collecting/pending sources — even when
    // phase is dedup/write (pre-scrape leftover merges) or scout-only labels.
    if (!state.demoMode && running) {
      const fromSources = nodesForCollectingSources(disc.sources || []);
      if (fromSources.length) {
        next = [...new Set(next.concat(fromSources))];
      }
    }
    // Continuous poll lanes stay lit alongside Discover when both are active.
    if (!state.demoMode && state.continuousPollRunning) {
      const pollRows = (state.continuousPollActiveSources || []).map((id) => ({
        id,
        status: "collecting",
      }));
      const fromPoll = nodesForCollectingSources(pollRows);
      if (fromPoll.length) {
        next = [...new Set(next.concat(fromPoll))];
      }
    }
    const prev = (state.activeNodeIds || []).join(",");
    const prevPhase = state.activePhase;
    state.activePhase = phase;
    state.activeSubphase = sub;
    state.activeNodeIds = next;
    state.phaseLabel = (disc && disc.phase_label) || null;
    state.liveRunning = running;

    let metricsChanged = false;
    if (!state.demoMode) {
      const openCount =
        status.openCount != null
          ? status.openCount
          : opts.openCount != null
            ? opts.openCount
            : null;
      applyLiveMetrics(state, disc || {}, openCount);
      metricsChanged = true;
    }
    return metricsChanged || prev !== next.join(",") || prevPhase !== phase;
  }

  /**
   * Overlay continuous-poll activity onto Live architecture chips/lanes.
   * Does not wipe Discover metrics — only merges active poll sources.
   * When Discover is idle, applies midnight→midnight ``day_totals`` so node
   * big numbers / in→fwd reflect today's poll activity (not a zero tick).
   * @returns {{ changed: boolean, spawnIds: string[] }}
   */
  function applyContinuousPollActivity(state, activity) {
    const out = { changed: false, spawnIds: [] };
    if (!state || !activity || typeof activity !== "object") return out;
    const running = !!activity.running;
    const active = Array.isArray(activity.active_sources)
      ? activity.active_sources.filter(Boolean)
      : [];
    const bySource =
      activity.by_source && typeof activity.by_source === "object"
        ? activity.by_source
        : {};
    const dayTotals =
      activity.day_totals && typeof activity.day_totals === "object"
        ? activity.day_totals
        : null;
    const openPulledToday =
      activity.open_pulled_today != null
        ? Number(activity.open_pulled_today)
        : dayTotals && dayTotals.open_pulled_today != null
          ? Number(dayTotals.open_pulled_today)
          : null;
    const dayFp = dayTotals
      ? [
          dayTotals.day || dayTotals.date || "",
          dayTotals.boards_total || 0,
          dayTotals.relevant_new || 0,
          dayTotals.jobs_new || 0,
          openPulledToday != null && !Number.isNaN(openPulledToday)
            ? openPulledToday
            : "",
          JSON.stringify(dayTotals.by_source || dayTotals.sources || {}),
        ].join("|")
      : "";
    const fp = [
      running ? "1" : "0",
      activity.last_tick_at || "",
      activity.last_unit || "",
      activity.last_outcome || "",
      active.join(","),
      activity.coverage_health || "",
      dayFp,
    ].join("|");
    const prevFp = state.continuousPollFingerprint;
    state.continuousPollRunning = running;
    state.continuousPollActiveSources = active;
    state.continuousPollBySource = bySource;
    state.pollDayTotals = dayTotals;
    state.continuousPollFingerprint = fp;
    if (activity.coverage_health === "ok" || activity.coverage_health === "off" || activity.coverage_health === "issue") {
      state.coverageHealth = activity.coverage_health;
      if (activity.coverage_health_title) {
        state.coverageHealthTitle = String(activity.coverage_health_title);
      }
    }
    if (fp === prevFp) return out;
    out.changed = true;

    if (state.demoMode) return out;

    // Merge poll status into chips without clobbering active Discover collecting.
    if (!state.sourceStatus) state.sourceStatus = {};
    if (!state.sourceIn) state.sourceIn = emptyBySource();
    for (const id of active) {
      const n = Number(bySource[id]) || 1;
      const curSt = state.sourceStatus[id] || "";
      if (!state.liveRunning || !curSt || curSt === "idle" || curSt === "skipped") {
        state.sourceStatus[id] = "collecting";
      }
      if (!state.liveRunning) {
        state.sourceIn[id] = Math.max(Number(state.sourceIn[id]) || 0, n);
      }
      out.spawnIds.push(id);
    }

    const pollRows = active.map((id) => ({ id, status: "collecting" }));
    const fromPoll = nodesForCollectingSources(pollRows);
    if (fromPoll.length) {
      const merged = new Set(state.activeNodeIds || []);
      for (const id of fromPoll) merged.add(id);
      if (!state.liveRunning) {
        // Lean poll path: sources → pools → merge (no full Discover finish pipeline).
        merged.add("merge");
      }
      state.activeNodeIds = [...merged];
    } else if (!state.liveRunning && !running) {
      // Clear poll-only highlights when stopped and Discover idle.
      state.activeNodeIds = [];
    }

    // Idle Discover: show today's poll day totals on the graph (reset at midnight).
    if (!state.liveRunning && dayTotals) {
      applyPollDayTotals(state, dayTotals, {
        openPulledToday:
          openPulledToday != null && !Number.isNaN(openPulledToday)
            ? openPulledToday
            : null,
      });
    }
    return out;
  }

  /**
   * Apply midnight→midnight poll day_totals onto nodeDisplay / presence / flow.
   * Preserves store-wide Open queue size. Does not invent tag/prune/dropped.
   */
  function applyPollDayTotals(state, dayTotals, opts) {
    opts = opts || {};
    if (!state || !dayTotals || typeof dayTotals !== "object") return;

    const useStoredAdds = dayTotals.counts_are === "jobs_stored_et_day"
      && dayTotals.jobs_added_by_source
      && typeof dayTotals.jobs_added_by_source === "object";
    let bySource = {};
    if (useStoredAdds) {
      bySource = dayTotals.jobs_added_by_source;
    } else if (dayTotals.by_source && typeof dayTotals.by_source === "object") {
      bySource = dayTotals.by_source;
    } else if (dayTotals.sources && typeof dayTotals.sources === "object") {
      for (const [sid, row] of Object.entries(dayTotals.sources)) {
        bySource[sid] = Number((row && row.boards) || 0);
      }
    }
    const sourceIn = emptyBySource();
    const extraPresence = {};
    for (const [id, raw] of Object.entries(bySource)) {
      const n = Number(raw) || 0;
      if (sourceIn[id] != null) sourceIn[id] = n;
      else {
        sourceIn[id] = n;
        extraPresence[id] = n;
      }
    }
    state.sourceIn = sourceIn;
    if (!state.sourceStatus) state.sourceStatus = {};

    const byNode = Object.fromEntries(NODES.map((n) => [n.id, emptyBySource()]));
    for (const s of SOURCES) {
      const n = sourceIn[s.id] || 0;
      const entry = laneEntryNodes(s.lane);
      byNode.tracker[s.id] = 0;
      byNode[entry[0]][s.id] = n;
      byNode[entry[1]][s.id] = n;
    }
    let scoutExtra = 0;
    let feedsExtra = 0;
    let atsExtra = 0;
    for (const [id, n] of Object.entries(extraPresence)) {
      const lane = laneForSourceId(id);
      if (lane === "scout") scoutExtra += n;
      else if (lane === "ats") atsExtra += n;
      else feedsExtra += n;
      const entry = laneEntryNodes(lane);
      byNode[entry[0]][id] = n;
      byNode[entry[1]][id] = n;
    }

    const laneBoards = useStoredAdds ? {} : (dayTotals.lane_boards || {});
    const scoutN =
      laneBoards.scout != null
        ? Number(laneBoards.scout) || 0
        : sumBySource(byNode.scout) + scoutExtra;
    const feedsN =
      laneBoards.feeds != null
        ? Number(laneBoards.feeds) || 0
        : sumBySource(byNode.feeds) + feedsExtra;
    const atsN =
      laneBoards.ats != null
        ? Number(laneBoards.ats) || 0
        : sumBySource(byNode.ats) + atsExtra;
    const boardsTotal = useStoredAdds
      ? (Number(dayTotals.jobs_added_today) || scoutN + feedsN + atsN)
      : (Number(dayTotals.boards_total) || scoutN + feedsN + atsN);
    const relevantNew = Number(dayTotals.relevant_new) || 0;
    const pulled =
      opts.openPulledToday != null && !Number.isNaN(Number(opts.openPulledToday))
        ? Math.max(0, Number(opts.openPulledToday))
        : Number(dayTotals.open_pulled_today) || 0;
    const jobsNew = Math.max(
      Number(dayTotals.jobs_added_today) || 0,
      Number(dayTotals.jobs_new) || 0,
      relevantNew,
      pulled
    );

    const display = Object.assign({}, state.nodeDisplay || {});
    display.tracker = "opt";
    display.scout = String(scoutN);
    display.feeds = String(feedsN);
    display.ats = String(atsN);
    display.pre_ats = String(scoutN + feedsN);
    display.ats_pool = String(atsN);
    display.merge = String(boardsTotal);
    display.dedup_jobs = String(jobsNew);
    display.backfill_jd = "—";
    display.resolve = "—";
    // Honest zeros when no day event stream for finish stages.
    if (display.tag == null || display.tag === "✓") display.tag = "0";
    if (display.prune == null) display.prune = "0";
    if (display.dropped == null) display.dropped = "0";
    // Keep store-wide Open (do not replace with today's +N).
    const openKeep =
      state.openTotal != null && state.openTotal !== ""
        ? Number(state.openTotal)
        : Number(display.open) || 0;
    display.open = String(Math.max(0, openKeep || 0));
    state.openTotal = Math.max(0, openKeep || 0);

    const pipeSrc =
      (dayTotals.pipeline_counts && typeof dayTotals.pipeline_counts === "object"
        ? dayTotals.pipeline_counts
        : null) ||
      (dayTotals.nodes && typeof dayTotals.nodes === "object"
        ? dayTotals.nodes
        : null);
    if (pipeSrc) {
      const pipeIn = JSON.parse(JSON.stringify(pipeSrc));
      if (pipeIn.merge) {
        pipeIn.merge.in = boardsTotal;
        pipeIn.merge.fwd = jobsNew;
        pipeIn.merge.completed = jobsNew;
      }
      if (pipeIn.dedup_jobs) {
        pipeIn.dedup_jobs.in = jobsNew;
        pipeIn.dedup_jobs.fwd = jobsNew;
        pipeIn.dedup_jobs.completed = jobsNew;
      }
      if (pipeIn.open) {
        pipeIn.open.in = jobsNew;
        pipeIn.open.fwd = jobsNew;
        pipeIn.open.completed = 0;
      }
      state.pipelineCounts = pipeIn;
    }

    for (const n of NODES) {
      const presence = state.nodePresence[n.id] || emptyBySource();
      const model = byNode[n.id] || emptyBySource();
      for (const s of SOURCES) {
        presence[s.id] = model[s.id] || 0;
      }
      for (const [id, nVal] of Object.entries(model)) {
        if (SOURCE_BY_ID[id]) continue;
        presence[id] = nVal || 0;
      }
      state.nodePresence[n.id] = presence;
    }
    state.byNode = byNode;
    state.nodeDisplay = display;
    state.nodeMetrics = buildNodeMetrics(state);
  }

  function shareSegments(row) {
    const tot = Math.max(1, sumBySource(row));
    return SOURCES.map((s) => {
      const n = row[s.id] || 0;
      return { id: s.id, hex: s.hex, name: s.name, n, pct: Math.round((n / tot) * 100) };
    }).filter((x) => x.n > 0);
  }

  function nodeCount(state, id) {
    return sumBySource(state.nodePresence[id] || emptyBySource()) || 0;
  }

  function buildDom(root, opts) {
    root.classList.add("dp-root");
    root.innerHTML = `
      <div class="dp-toolbar">
        <div class="dp-toolbar-row">
          <div class="dp-badges">
            <span class="dp-status-dot dp-status-off" data-dp="status-dot" role="img" aria-label="Coverage off" title="Coverage off"></span>
            <span class="dp-live-sim" data-dp="sim-badge" hidden><span class="dp-live-dot"></span> <span data-dp="sim-label">SIM RUNNING</span></span>
            <span class="dp-poll-wrap" data-dp="poll-wrap" hidden>
              <span class="dp-live-flow dp-continuous-flow" data-dp="continuous-flow" tabindex="0" aria-describedby="dp-poll-health-tip" title=""><span class="dp-live-dot"></span> <span data-dp="continuous-flow-label">POLL</span></span>
              <div class="dp-poll-health" data-dp="poll-health" id="dp-poll-health-tip" role="tooltip" hidden>
                <pre class="dp-poll-health-pre" data-dp="poll-health-pre">Poll health — waiting…</pre>
              </div>
            </span>
            <span class="dp-phase-badge" data-dp="phase-badge" hidden></span>
          </div>
          <div class="dp-toolbar-spacer" aria-hidden="true"></div>
          <div class="dp-toolbar-actions">
            <div class="dp-run-slot" data-dp="run-slot"></div>
          </div>
        </div>
      </div>
      <div class="dp-body">
        <div class="dp-stage-wrap" data-dp="wrap">
          <canvas class="dp-canvas" data-dp="canvas" aria-hidden="true"></canvas>
          <svg class="dp-edges" data-dp="edges" aria-hidden="true"></svg>
          <div class="dp-topo" data-dp="topo" role="img" aria-label="Discovery architecture topology">
            <div class="dp-lane-col">
              <div class="dp-col-label">Sources (parallel)</div>
              <div class="dp-lane-body">
                <div class="dp-node" data-node="tracker">
                  <div class="dp-node-name">Tracker</div>
                  <div class="dp-node-n" data-n="tracker">0</div>
                  ${NODE_FLOW_HTML}
                  <div class="dp-node-hint">Tracked companies</div>
                </div>
                <div class="dp-node dp-lane scout" data-node="scout">
                  <div class="dp-node-name">Scout lane</div>
                  <div class="dp-node-n" data-n="scout">0</div>
                  ${NODE_FLOW_HTML}
                  <div class="dp-node-hint">indeed · linkedin</div>
                  <div class="dp-lane-srcs" data-lane-srcs="scout" aria-label="Scout sources"></div>
                </div>
                <div class="dp-node dp-lane feeds" data-node="feeds">
                  <div class="dp-node-name">Feeds lane</div>
                  <div class="dp-node-n" data-n="feeds">0</div>
                  ${NODE_FLOW_HTML}
                  <div class="dp-node-hint">builtin · feeds · rss · …</div>
                  <div class="dp-lane-srcs" data-lane-srcs="feeds" aria-label="Feeds sources"></div>
                </div>
                <div class="dp-node dp-lane ats" data-node="ats">
                  <div class="dp-node-name">ATS lane</div>
                  <div class="dp-node-n" data-n="ats">0</div>
                  ${NODE_FLOW_HTML}
                  <div class="dp-node-hint">greenhouse · lever · ashby · …</div>
                  <div class="dp-overlap-note">∥ PRE_ATS · all sources start together</div>
                  <div class="dp-lane-srcs" data-lane-srcs="ats" aria-label="ATS sources"></div>
                </div>
              </div>
            </div>
            <div class="dp-pool-col">
              <div class="dp-col-label">Pools</div>
              <div class="dp-pool-flow">
                <div class="dp-poll-log-host" data-dp="poll-log-host" aria-label="Poll log"></div>
                <div class="dp-pool-stack">
                  <div class="dp-node dp-pool" data-node="pre_ats">
                    <div class="dp-node-name">PRE_ATS</div>
                    <div class="dp-node-n" data-n="pre_ats">0</div>
                    ${NODE_FLOW_HTML}
                    <div class="dp-node-hint">Listings</div>
                    <div class="dp-share" data-share="pre_ats"></div>
                  </div>
                  <div class="dp-node dp-pool" data-node="ats_pool">
                    <div class="dp-node-name">ATS pool</div>
                    <div class="dp-node-n" data-n="ats_pool">0</div>
                    ${NODE_FLOW_HTML}
                    <div class="dp-node-hint">Board listings</div>
                    <div class="dp-share" data-share="ats_pool"></div>
                  </div>
                </div>
              </div>
            </div>
            <div class="dp-merge-col">
              <div class="dp-col-label">Merge</div>
              <div class="dp-col-upper-spacer" aria-hidden="true"></div>
              <div class="dp-pool-peer-slot">
                <div class="dp-node dp-loop" data-node="merge">
                  <div class="dp-node-name">Merge cycle</div>
                  <div class="dp-loop-body">
                    <span class="dp-loop-a">Dedup listings</span>
                    <span class="dp-loop-arrows" aria-hidden="true">⇄</span>
                    <span class="dp-loop-b">Write</span>
                  </div>
                  <div class="dp-node-n" data-n="merge">0</div>
                  ${NODE_FLOW_HTML}
                  <div class="dp-node-hint">Not two serial stages — one loop</div>
                  <div class="dp-share" data-share="merge"></div>
                </div>
              </div>
            </div>
            <div class="dp-mid-col">
              <div class="dp-col-label">Jobs</div>
              <div class="dp-col-upper-spacer" aria-hidden="true"></div>
              <div class="dp-pool-peer-slot">
                <div class="dp-node" data-node="dedup_jobs">
                  <div class="dp-node-name">Dedup jobs</div>
                  <div class="dp-node-n" data-n="dedup_jobs">0</div>
                  ${NODE_FLOW_HTML}
                  <div class="dp-share" data-share="dedup_jobs"></div>
                </div>
              </div>
            </div>
            <div class="dp-fork-col">
              <div class="dp-col-label">Fork (parallel)</div>
              <div class="dp-col-upper-spacer" aria-hidden="true"></div>
              <div class="dp-pool-peer-slot">
                <div class="dp-fork-stack">
                  <div class="dp-node dp-fork jd" data-node="backfill_jd">
                    <div class="dp-node-name">Backfill JD</div>
                    <div class="dp-node-n" data-n="backfill_jd">0</div>
                    ${NODE_FLOW_HTML}
                  </div>
                  <div class="dp-fork-join" aria-hidden="true">‖</div>
                  <div class="dp-node dp-fork resolve" data-node="resolve">
                    <div class="dp-node-name">Resolve URL</div>
                    <div class="dp-node-n" data-n="resolve">0</div>
                    ${NODE_FLOW_HTML}
                  </div>
                </div>
              </div>
            </div>
            <div class="dp-finish-col">
              <div class="dp-col-label">Finish</div>
              <div class="dp-col-upper-spacer" aria-hidden="true"></div>
              <div class="dp-pool-peer-slot">
                <div class="dp-node" data-node="tag">
                  <div class="dp-node-name">Tag</div>
                  <div class="dp-node-n" data-n="tag">0</div>
                  ${NODE_FLOW_HTML}
                </div>
                <div class="dp-node" data-node="prune">
                  <div class="dp-node-name">Prune</div>
                  <div class="dp-node-n" data-n="prune">0</div>
                  ${NODE_FLOW_HTML}
                  <div class="dp-node-hint">Fails drift off-path</div>
                </div>
              </div>
            </div>
            <div class="dp-sink-col">
              <div class="dp-col-label">Sinks</div>
              <div class="dp-col-upper-spacer" aria-hidden="true"></div>
              <div class="dp-pool-peer-slot">
                <div class="dp-sink-main">
                  <div class="dp-node dp-sink-drop" data-node="dropped" data-dp="dropped">
                    <div class="dp-node-name">Dropped <span class="dp-drop-hint">off-path</span></div>
                    <div class="dp-node-n" data-n="dropped">0</div>
                    ${NODE_FLOW_HTML}
                    <div class="dp-prune-chips" data-dp="prunes"></div>
                  </div>
                  <div class="dp-node dp-sink-open" data-node="open" data-dp="open">
                    <div class="dp-node-name">Open queue <span class="dp-open-total" data-dp="open-total">0</span></div>
                    ${NODE_FLOW_HTML}
                    <div class="dp-open-bars" data-dp="open-bars"></div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
    return {
      sources: root.querySelectorAll("[data-lane-srcs]"),
      runSlot: root.querySelector('[data-dp="run-slot"]'),
      pollLogHost: root.querySelector('[data-dp="poll-log-host"]'),
      topo: root.querySelector('[data-dp="topo"]'),
      canvas: root.querySelector('[data-dp="canvas"]'),
      edges: root.querySelector('[data-dp="edges"]'),
      prunes: root.querySelector('[data-dp="prunes"]'),
      openBars: root.querySelector('[data-dp="open-bars"]'),
      openTotal: root.querySelector('[data-dp="open-total"]'),
      pauseBtn: null,
      resetBtn: null,
      dropped: root.querySelector('[data-dp="dropped"]'),
      open: root.querySelector('[data-dp="open"]'),
      wrap: root.querySelector('[data-dp="wrap"]'),
      phaseBadge: root.querySelector('[data-dp="phase-badge"]'),
      simBadge: root.querySelector('[data-dp="sim-badge"]'),
      simLabel: root.querySelector('[data-dp="sim-label"]'),
      liveFlow: null,
      liveFlowLabel: null,
      continuousFlow: root.querySelector('[data-dp="continuous-flow"]'),
      continuousFlowLabel: root.querySelector('[data-dp="continuous-flow-label"]'),
      pollWrap: root.querySelector('[data-dp="poll-wrap"]'),
      pollHealth: root.querySelector('[data-dp="poll-health"]'),
      pollHealthPre: root.querySelector('[data-dp="poll-health-pre"]'),
      demoBadge: null,
      liveBadge: null,
      statusDot: root.querySelector('[data-dp="status-dot"]'),
      caption: null,
      modeDemo: null,
      modeLive: null,
    };
  }

  function renderSources(laneEls, state) {
    if (!laneEls || !laneEls.length) return;
    refreshSourceCatalog();
    const liveExtra = [];
    if (!state.demoMode && state.sourceStatus) {
      for (const id of Object.keys(state.sourceIn || {})) {
        if (!SOURCE_BY_ID[id] && (state.sourceIn[id] || state.sourceStatus[id])) {
          liveExtra.push({
            id,
            name: id,
            hex: "#7a828c",
            lane: laneForSourceId(id),
          });
        }
      }
    }
    const allSources = SOURCES.concat(liveExtra);
    laneEls.forEach((el) => {
      const lane = el.getAttribute("data-lane-srcs");
      const rows = allSources
        .filter((s) => s.lane === lane)
        .map((s) => {
          const n = state.sourceIn[s.id] || 0;
          const st = (state.sourceStatus && state.sourceStatus[s.id]) || "";
          const pollActive = !!(
            state.continuousPollRunning &&
            ((state.continuousPollActiveSources || []).includes(s.id) ||
              (state.continuousPollBySource && state.continuousPollBySource[s.id]))
          );
          const stCls = st ? ` dp-src-${st}` : "";
          const pollCls = pollActive ? " dp-src-polling" : "";
          const canAbort = !state.demoMode && (st === "collecting" || st === "pending") && !pollActive;
          const abortHtml = canAbort
            ? `<button type="button" class="dp-src-abort" data-abort-src="${s.id}" title="Stop ${s.name}">Abort</button>`
            : "";
          const titleExtra = pollActive
            ? (st ? ` · ${st} · poll` : " · poll")
            : (st ? ` · ${st}` : "");
          return (
            `<div class="dp-src${stCls}${pollCls}${canAbort ? " dp-src-abortable" : ""}" data-src="${s.id}" style="--src:${s.hex}" title="${s.name}${titleExtra}">` +
            `<span class="dp-src-dot" style="background:${s.hex}"></span>` +
            `<span class="dp-src-name">${s.name}</span>` +
            `<span class="dp-src-n">${n}</span>` +
            abortHtml +
            `</div>`
          );
        })
        .join("");
      el.innerHTML = rows || `<span class="dp-lane-empty">—</span>`;
    });
  }

  function renderShares(root, state) {
    root.querySelectorAll("[data-share]").forEach((el) => {
      const id = el.getAttribute("data-share");
      const segs = shareSegments(state.nodePresence[id] || emptyBySource());
      el.innerHTML =
        segs.length === 0
          ? ""
          : segs
              .map(
                (g) =>
                  `<span class="dp-share-seg" style="flex:${Math.max(g.n, 0.01)};background:${g.hex}" title="${g.name}: ${g.n}"></span>`
              )
              .join("");
    });
  }

  function renderNodeCounts(root, state) {
    for (const n of NODES) {
      const el = root.querySelector(`[data-n="${n.id}"]`);
      if (!el) continue;
      if (!state.demoMode && state.nodeDisplay && state.nodeDisplay[n.id] != null) {
        el.textContent = String(state.nodeDisplay[n.id]);
      } else {
        el.textContent = String(nodeCount(state, n.id));
      }
    }
    const active = new Set(state.activeNodeIds || []);
    const done = state.completion || {};
    root.querySelectorAll(".dp-node[data-node]").forEach((el) => {
      const id = el.getAttribute("data-node");
      el.classList.toggle("dp-active", active.has(id));
      // Completion checkmarks for finish pipeline nodes.
      const compKey =
        id === "merge"
          ? "merge"
          : id === "resolve"
            ? "resolve"
            : id === "backfill_jd"
              ? "backfill_jd"
              : id === "dedup_jobs"
                ? "dedup_jobs"
                : id === "tag"
                  ? "tag"
                  : id === "prune"
                    ? "prune"
                    : null;
      el.classList.toggle(
        "dp-done",
        !state.demoMode && !!compKey && !!done[compKey] && !active.has(id)
      );
    });
    renderNodeMetrics(root, state);
  }

  function renderPrunes(el, state) {
    if (!el) return;
    const reasons = { ...Object.fromEntries(PRUNE_REASONS.map((r) => [r.id, r.label])) };
    // Live may include extra by_reason keys.
    for (const id of Object.keys(state.prune || {})) {
      if (!reasons[id]) reasons[id] = id.replace(/_/g, " ");
    }
    const chips = Object.keys(reasons)
      .map((id) => {
        const n = state.prune[id] || 0;
        if (!state.demoMode && n <= 0) return "";
        const label = reasons[id] || id;
        return `<span class="dp-chip">${label} <b>−${n}</b></span>`;
      })
      .filter(Boolean);
    el.innerHTML =
      chips.join("") ||
      (state.demoMode ? "" : `<span class="dp-chip dp-chip-empty">no drops yet</span>`);
  }

  function renderOpen(els, state) {
    if (!els.openBars || !els.openTotal) return;
    els.openTotal.textContent = String(state.openTotal);
    const segs = shareSegments(state.openAccum);
    els.openBars.innerHTML =
      `<div class="dp-share dp-share-tall">${segs
        .map(
          (g) =>
            `<span class="dp-share-seg" style="flex:${Math.max(g.n, 0.01)};background:${g.hex}" title="${g.name}: ${g.n}"></span>`
        )
        .join("")}</div>` +
      `<div class="dp-open-legend">${SOURCES.concat(
        Object.keys(state.sourceIn || {})
          .filter((id) => !SOURCE_BY_ID[id])
          .map((id) => ({ id, name: id, hex: "#7a828c" }))
      )
        .map((s) => {
          const n = state.openAccum[s.id] || 0;
          if (!state.demoMode && n <= 0 && !(state.liveRunning && state.sourceIn[s.id])) return "";
          return `<span title="${s.name}: ${n} to Open"><i style="background:${s.hex}"></i>${s.name.slice(0, 4)} ${n}</span>`;
        })
        .filter(Boolean)
        .join("")}</div>`;
  }

  function renderPhaseBadge(els, state) {
    if (!els.phaseBadge) return;
    if (state.activePhase) {
      els.phaseBadge.hidden = false;
      const sub =
        state.activeSubphase && state.activeSubphase !== state.activePhase
          ? ` · ${state.activeSubphase}`
          : "";
      const label = state.phaseLabel ? ` · ${state.phaseLabel}` : "";
      els.phaseBadge.textContent = `${state.demoMode ? "PHASE" : "LIVE PHASE"} · ${state.activePhase}${sub}`;
      els.phaseBadge.title = label ? String(state.phaseLabel) : "";
    } else {
      els.phaseBadge.hidden = true;
      els.phaseBadge.textContent = "";
    }
  }

  function renderModeChrome(els, state, opts) {
    const live = !state.demoMode;
    if (els.demoBadge) els.demoBadge.hidden = live;
    if (els.liveBadge) els.liveBadge.hidden = true;
    if (els.modeDemo) {
      els.modeDemo.hidden = true;
    }
    if (els.modeLive) {
      els.modeLive.hidden = true;
    }
    if (els.simBadge) {
      // Demo UI removed — keep SIM badge for tests but hide in Live (default).
      els.simBadge.hidden = live;
      if (!live) {
        els.simBadge.classList.toggle("dp-paused", !state.running);
        if (els.simLabel) {
          els.simLabel.textContent = state.running ? "SIM RUNNING" : "SIM PAUSED";
        }
      }
    }
    // Discover/job-flow pill removed from toolbar (POLL chip remains).
    if (els.liveFlow) els.liveFlow.hidden = true;
    if (els.pollWrap || els.continuousFlow) {
      const showCont = live && !!state.continuousPollRunning;
      if (els.pollWrap) els.pollWrap.hidden = !showCont;
      if (els.continuousFlow) els.continuousFlow.hidden = !showCont;
      if (showCont && els.continuousFlowLabel) {
        els.continuousFlowLabel.textContent = "POLL";
      }
      if (!showCont && els.pollHealth) {
        els.pollHealth.hidden = true;
        els.pollHealth.classList.remove("dp-open");
      }
    }
    renderPollHealthPanel(els, state);
    if (els.pauseBtn) els.pauseBtn.hidden = true;
    if (els.resetBtn) els.resetBtn.hidden = true;
    if (els.caption) {
      els.caption.hidden = true;
      els.caption.textContent = "";
    }
    renderCoverageStatusDot(els, state);
    // Keep canvas fully visible in Live — particles ARE the live signal.
    if (els.canvas) els.canvas.style.opacity = "1";
  }

  function renderCoverageStatusDot(els, state) {
    if (!els.statusDot) return;
    const live = !state.demoMode;
    els.statusDot.hidden = !live;
    let level = state.coverageHealth || "off";
    if (level !== "ok" && level !== "issue" && level !== "off") level = "off";
    // Fallback when health not pushed yet: poll running → ok, else off.
    if (!state.coverageHealth && state.continuousPollRunning) level = "ok";
    els.statusDot.classList.remove("dp-status-ok", "dp-status-off", "dp-status-issue");
    const cls =
      level === "ok" ? "dp-status-ok" : level === "issue" ? "dp-status-issue" : "dp-status-off";
    els.statusDot.classList.add(cls);
    const title =
      state.coverageHealthTitle ||
      (level === "ok"
        ? "Coverage / poll running"
        : level === "issue"
          ? "Coverage issue"
          : "Coverage off");
    els.statusDot.title = title;
    els.statusDot.setAttribute("aria-label", title);
  }

  function renderPollHealthPanel(els, state) {
    if (!els.pollHealthPre) return;
    const text = state.pollHealthPanel || "Poll health — waiting…";
    els.pollHealthPre.textContent = text;
  }

  function positionPollHealthPanel(els) {
    if (!els.pollHealth || !els.pollWrap) return;
    const anchor = els.continuousFlow && !els.continuousFlow.hidden
      ? els.continuousFlow
      : els.pollWrap;
    const r = anchor.getBoundingClientRect();
    const width = Math.min(520, Math.max(320, Math.min(520, window.innerWidth - 24)));
    let left = r.left;
    if (left + width > window.innerWidth - 12) {
      left = Math.max(12, window.innerWidth - width - 12);
    }
    if (left < 12) left = 12;
    const top = Math.min(r.bottom + 8, window.innerHeight - 80);
    const maxH = Math.max(120, Math.min(420, window.innerHeight - top - 12));
    els.pollHealth.style.top = `${Math.round(Math.max(8, top))}px`;
    els.pollHealth.style.left = `${Math.round(left)}px`;
    els.pollHealth.style.right = "auto";
    els.pollHealth.style.bottom = "auto";
    els.pollHealth.style.width = `${Math.round(width)}px`;
    els.pollHealth.style.maxHeight = `${Math.round(maxH)}px`;
  }

  function setPollHealthPanelOpen(els, open) {
    if (!els.pollHealth) return;
    if (open) {
      positionPollHealthPanel(els);
      els.pollHealth.hidden = false;
      els.pollHealth.classList.add("dp-open");
      if (els.pollWrap) els.pollWrap.classList.add("dp-poll-tip-open");
    } else {
      els.pollHealth.hidden = true;
      els.pollHealth.classList.remove("dp-open");
      if (els.pollWrap) els.pollWrap.classList.remove("dp-poll-tip-open");
    }
  }

  /** Soft hint for chrome (legacy): source activity, not Open queue size. */
  function particlesCountHint(state) {
    if (!state) return 0;
    return (
      sumBySource(state.sourceIn) +
      (state.droppedTotal || 0) +
      (state.liveParticleCount || 0)
    );
  }

  function resolveInitialDemoMode(opts) {
    // Demo UI removed from the flow toolbar — default Live unless tests force demo.
    if (opts && opts.demoMode === true) return true;
    if (opts && opts.demoMode === false) return false;
    try {
      const stored = sessionStorage.getItem(MODE_STORAGE_KEY);
      if (stored === "demo") return false; // ignore legacy demo preference
      if (stored === "live") return false;
    } catch (_) { /* ignore */ }
    return false;
  }

  function persistMode(demoMode) {
    try {
      sessionStorage.setItem(MODE_STORAGE_KEY, demoMode ? "demo" : "live");
    } catch (_) { /* ignore */ }
  }

  function mount(root, opts) {
    opts = opts || {};
    if (!root) return null;

    const state = createState();
    state.demoMode = resolveInitialDemoMode(opts);
    const els = buildDom(root, opts);
    const particles = [];
    let ctx = null;
    let rafId = 0;
    /** When false, cancel the RAF loop (hidden tab / Cases view / demo Pause). */
    let animationActive = true;
    let tickId = 0;
    let destroyed = false;
    let lastTs = 0;
    let lastStatusPayload = null;
    /** @type {ReturnType<typeof emptyLiveSnap> | null} */
    let liveSnap = null;
    const tickMs = opts.tickMs || TICK_MS_DEFAULT;
    /** @type {Record<string, {left:number,top:number,right:number,bottom:number,cx:number,cy:number,w:number,h:number}>} */
    let anchors = {};
    let dropAnchor = { left: 0, top: 0, right: 0, bottom: 0, cx: 0, cy: 0 };
    let openAnchor = { x: 0, y: 0 };
    let wrapRect = { w: 0, h: 0 };
    let remeasureRaf = 0;

    // POLL chip (+ adjacent status dot): fixed hover panel.
    // Must be position:fixed — .dp-toolbar-row overflow-x:auto clips absolute popovers
    // (same fix as Discovery settings / prune flyouts).
    if (els.pollWrap && els.continuousFlow) {
      let closeTimer = 0;
      const openTip = () => {
        if (els.pollWrap && els.pollWrap.hidden) return;
        if (closeTimer) {
          clearTimeout(closeTimer);
          closeTimer = 0;
        }
        renderPollHealthPanel(els, state);
        setPollHealthPanelOpen(els, true);
      };
      const scheduleCloseTip = () => {
        if (closeTimer) clearTimeout(closeTimer);
        closeTimer = setTimeout(() => {
          closeTimer = 0;
          setPollHealthPanelOpen(els, false);
        }, 140);
      };
      const closeTipNow = () => {
        if (closeTimer) {
          clearTimeout(closeTimer);
          closeTimer = 0;
        }
        setPollHealthPanelOpen(els, false);
      };
      els.pollWrap.addEventListener("mouseenter", openTip);
      els.pollWrap.addEventListener("mouseleave", scheduleCloseTip);
      // Panel is position:fixed (outside wrap) — keep open while pointer is on it.
      if (els.pollHealth) {
        els.pollHealth.addEventListener("mouseenter", openTip);
        els.pollHealth.addEventListener("mouseleave", scheduleCloseTip);
      }
      // Status dot sits beside POLL; expand hit area so "green coverage" hover works.
      if (els.statusDot) {
        els.statusDot.addEventListener("mouseenter", openTip);
        els.statusDot.addEventListener("mouseleave", scheduleCloseTip);
      }
      els.continuousFlow.addEventListener("focus", openTip);
      els.continuousFlow.addEventListener("blur", scheduleCloseTip);
      els.continuousFlow.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") closeTipNow();
      });
      window.addEventListener("resize", () => {
        if (els.pollHealth && els.pollHealth.classList.contains("dp-open")) {
          positionPollHealthPanel(els);
        }
      });
    }

    function nodeRelRect(node, wr) {
      const r = node.getBoundingClientRect();
      const left = r.left - wr.left;
      const top = r.top - wr.top;
      return {
        left,
        top,
        right: left + r.width,
        bottom: top + r.height,
        cx: left + r.width / 2,
        cy: top + r.height / 2,
        w: r.width,
        h: r.height,
      };
    }

    /** Edge attachment for left-to-right flow (right-center → left-center by default). */
    function attachPoint(rect, side, yRatio) {
      if (!rect) return null;
      const y = rect.top + rect.h * (yRatio != null ? yRatio : 0.45);
      switch (side) {
        case "left":
          return { x: rect.left, y };
        case "right":
          return { x: rect.right, y };
        case "top":
          return { x: rect.cx, y: rect.top };
        case "bottom":
          return { x: rect.cx, y: rect.bottom };
        default:
          return { x: rect.cx, y: rect.cy };
      }
    }

    function scheduleRemeasureEdges() {
      if (destroyed) return;
      if (remeasureRaf) cancelAnimationFrame(remeasureRaf);
      remeasureRaf = requestAnimationFrame(() => {
        remeasureRaf = requestAnimationFrame(() => {
          remeasureRaf = 0;
          measureAnchors();
        });
      });
    }

    function measureAnchors() {
      const wrap = els.wrap;
      if (!wrap) return;
      const wr = wrap.getBoundingClientRect();
      const w = Math.max(1, wrap.clientWidth || wr.width);
      const h = Math.max(1, wrap.clientHeight || wr.height);
      wrapRect = { w, h };
      anchors = {};
      wrap.querySelectorAll(".dp-node[data-node]").forEach((node) => {
        const id = node.getAttribute("data-node");
        anchors[id] = nodeRelRect(node, wr);
      });
      if (els.dropped) {
        const rect = nodeRelRect(els.dropped, wr);
        dropAnchor = rect;
      }
      if (els.open) {
        const rect = nodeRelRect(els.open, wr);
        openAnchor = {
          x: rect.cx,
          y: rect.top + Math.min(22, rect.h * 0.35),
        };
      }
      drawEdgeSvg();
    }

    function edgePath(from, to, bend) {
      if (!from || !to) return "";
      const mx = (from.x + to.x) / 2;
      const my = (from.y + to.y) / 2 + (bend || 0);
      return `M ${from.x} ${from.y} Q ${mx} ${my} ${to.x} ${to.y}`;
    }

    function flowEdge(fromId, toId, bend, opts) {
      opts = opts || {};
      const a = anchors[fromId];
      const b = anchors[toId];
      if (!a || !b) return "";
      const from = attachPoint(a, opts.from || "right", opts.fromY);
      const to = attachPoint(b, opts.to || "left", opts.toY);
      return edgePath(from, to, bend);
    }

    function drawEdgeSvg() {
      const svg = els.edges;
      if (!svg || !wrapRect.w) return;
      svg.setAttribute("viewBox", `0 0 ${wrapRect.w} ${wrapRect.h}`);
      svg.setAttribute("width", String(wrapRect.w));
      svg.setAttribute("height", String(wrapRect.h));
      svg.setAttribute("preserveAspectRatio", "none");
      const pairs = [
        ["scout", "pre_ats", -8, { fromY: 0.42, toY: 0.38 }],
        ["feeds", "pre_ats", 8, { fromY: 0.55, toY: 0.52 }],
        ["ats", "ats_pool", 0, { fromY: 0.45, toY: 0.45 }],
        ["pre_ats", "merge", -12, { fromY: 0.4, toY: 0.42 }],
        ["ats_pool", "merge", 12, { fromY: 0.55, toY: 0.55 }],
        ["merge", "dedup_jobs", 0],
        ["dedup_jobs", "backfill_jd", -18, { fromY: 0.38, toY: 0.45 }],
        ["dedup_jobs", "resolve", 18, { fromY: 0.55, toY: 0.55 }],
        ["backfill_jd", "tag", -10, { fromY: 0.42, toY: 0.38 }],
        ["resolve", "tag", 10, { fromY: 0.58, toY: 0.55 }],
        ["tag", "prune", 0],
        ["prune", "open", 0, { fromY: 0.35, toY: 0.45 }],
      ];
      const lines = pairs
        .map(([a, b, bend, opts]) => {
          const d = flowEdge(a, b, bend, opts);
          if (!d) return "";
          return `<path class="dp-edge" d="${d}" fill="none"/>`;
        })
        .join("");
      let overlap = "";
      if (anchors.ats && anchors.pre_ats) {
        overlap = `<path class="dp-edge dp-edge-overlap" d="${flowEdge("ats", "pre_ats", 40, { fromY: 0.35, toY: 0.62 })}" fill="none"/>`;
      }
      let drop = "";
      if (anchors.prune && dropAnchor.cx) {
        // Dropped sits above Open queue (off-path aside); arc up from Prune.
        drop = `<path class="dp-edge dp-edge-drop" d="${edgePath(
          attachPoint(anchors.prune, "right", 0.12),
          attachPoint(dropAnchor, "left", 0.72),
          -36
        )}" fill="none"/>`;
      }
      let loop = "";
      if (anchors.merge) {
        const m = anchors.merge;
        loop = `<path class="dp-edge dp-edge-loop" d="M ${m.cx - 28} ${m.cy - 10} A 18 14 0 1 1 ${m.cx - 27} ${m.cy + 10}" fill="none"/>`;
      }
      svg.innerHTML =
        `<defs>
          <marker id="dp-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M0,0 L8,4 L0,8 Z" fill="#2a3544"/>
          </marker>
        </defs>` +
        lines +
        overlap +
        drop +
        loop;
    }

    function sourceSpawnPoint(srcId) {
      const wrap = els.wrap;
      const srcEl =
        (els.topo && els.topo.querySelector(`[data-src="${srcId}"]`)) ||
        (els.wrap && els.wrap.querySelector(`[data-src="${srcId}"]`));
      if (!wrap || !srcEl) {
        return { x: 8, y: wrapRect.h * 0.35 };
      }
      const wr = wrap.getBoundingClientRect();
      const r = srcEl.getBoundingClientRect();
      return {
        x: clamp(r.left - wr.left + r.width * 0.85, 8, wrapRect.w * 0.35),
        y: clamp(r.top - wr.top + r.height / 2, 24, wrapRect.h - 40),
      };
    }

    function stagePoint(stageId, fork) {
      const a = anchors[stageId];
      if (!a) return { x: wrapRect.w * 0.5, y: wrapRect.h * 0.35 };
      return {
        x: a.cx + (Math.random() - 0.5) * Math.min(14, a.w * 0.28),
        y: a.cy + (Math.random() - 0.5) * 8,
      };
    }

    function bezierPoint(p0, p1, p2, t) {
      const u = 1 - t;
      return {
        x: u * u * p0.x + 2 * u * t * p1.x + t * t * p2.x,
        y: u * u * p0.y + 2 * u * t * p1.y + t * t * p2.y,
      };
    }

    function resize() {
      const canvas = els.canvas;
      const wrap = els.wrap;
      if (!canvas || !wrap) return;
      const dpr = window.devicePixelRatio || 1;
      const w = wrap.clientWidth;
      const h = Math.max(320, wrap.clientHeight);
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      canvas.style.width = w + "px";
      canvas.style.height = h + "px";
      ctx = canvas.getContext("2d");
      if (ctx) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      measureAnchors();
    }

    function buildPathForSource(srcLaneOrSrc) {
      const lane =
        typeof srcLaneOrSrc === "string"
          ? srcLaneOrSrc
          : (srcLaneOrSrc && srcLaneOrSrc.lane) || "scout";
      const entry = laneEntryNodes(lane);
      const fork = "backfill_jd";
      const path = [...entry, "merge", "dedup_jobs", fork, "tag", "prune", "open"];
      // Demo-only flavor: occasional tracker hop. Live stays on the real lane path.
      if (state.demoMode && Math.random() < 0.12) path.unshift("tracker");
      return { path, fork };
    }

    function sourceMeta(srcId) {
      const known = SOURCE_BY_ID[srcId];
      if (known) return known;
      const lane = laneForSourceId(srcId);
      const hex =
        lane === "ats" ? "#3dbf8a" : lane === "feeds" ? "#c084fc" : "#3b9eff";
      return { id: srcId, name: srcId, hex, lane };
    }

    function trimParticles() {
      while (particles.length > MAX_PARTICLES) {
        // Prefer dropping settled/dead first
        const settledIdx = particles.findIndex((p) => p.settled || p.dead);
        if (settledIdx >= 0) particles.splice(settledIdx, 1);
        else particles.shift();
      }
    }

    function makeParticle(srcId, opts) {
      opts = opts || {};
      const meta = sourceMeta(srcId);
      const { path, fork } = opts.path
        ? { path: opts.path, fork: opts.fork || "backfill_jd" }
        : buildPathForSource(meta.lane);
      const spawn = opts.spawn || sourceSpawnPoint(srcId);
      const pathIdx = opts.pathIdx != null ? opts.pathIdx : 0;
      const p = {
        srcId,
        color: meta.hex,
        path,
        pathIdx,
        fork,
        phase: "travel",
        progress: 0,
        dwellLeft: 0,
        travelMs: TRAVEL_MS_BASE * (0.75 + Math.random() * 0.55),
        r: 1.7 + Math.random() * 2.0,
        x: spawn.x,
        y: spawn.y,
        from: spawn,
        to: stagePoint(path[pathIdx], fork),
        ctrl: null,
        dropped: false,
        settled: false,
        reason: null,
        dropProgress: 0,
        live: !state.demoMode,
      };
      p.ctrl = {
        x: (p.from.x + p.to.x) / 2,
        y: (p.from.y + p.to.y) / 2 + (Math.random() - 0.5) * 28,
      };
      return p;
    }

    function spawnBurst() {
      if (!els.wrap || !state.running || !state.demoMode) return;
      measureAnchors();
      const batch = 2 + (state.tick % 3);
      for (let b = 0; b < batch; b++) {
        const src = SOURCES[(state.tick + b * 3) % SOURCES.length];
        const n = 2 + ((state.tick + b) % 3);
        for (let i = 0; i < n; i++) {
          particles.push(makeParticle(src.id));
        }
      }
      trimParticles();
    }

    /** Live: spawn from server recent_routes (honest module routing). */
    function spawnLiveFromRoute(route) {
      if (state.demoMode || !route || typeof route !== "object") return 0;
      const srcId = route.source_id || route.sourceId;
      const mod = route.module;
      if (!srcId || !mod) return 0;
      measureAnchors();
      const meta = sourceMeta(srcId);
      const steps = [];
      if (mod === "backfill_jd") steps.push("backfill_jd");
      else if (mod === "resolve") steps.push("resolve");
      else if (mod === "tag") steps.push("tag");
      else if (mod === "prune") steps.push("prune");
      else if (mod === "open") steps.push("open");
      else if (mod === "dropped") {
        const p = makeParticle(srcId, {
          path: ["prune", "open"],
          pathIdx: 0,
          spawn: stagePoint("prune"),
        });
        p.dropped = true;
        p.reason = route.reason || null;
        p.phase = "drop";
        p.dropProgress = 0;
        particles.push(p);
        trimParticles();
        return 1;
      }
      const built = buildPathForSteps(steps);
      let pathIdx = built.path.indexOf(mod);
      if (pathIdx < 0) pathIdx = 0;
      particles.push(
        makeParticle(srcId, {
          path: built.path,
          fork: built.fork,
          pathIdx,
          spawn: mod === "merge" ? stagePoint("merge") : sourceSpawnPoint(srcId),
        })
      );
      trimParticles();
      return 1;
    }

    /** Live: spawn N particles of a source into its Scout/Feeds/ATS lane. */
    function spawnLiveFromSource(srcId, count) {
      if (state.demoMode || count <= 0) return 0;
      measureAnchors();
      let n = Math.min(Math.floor(count), LIVE_SPAWN_PER_SRC);
      let made = 0;
      for (let i = 0; i < n; i++) {
        particles.push(makeParticle(srcId));
        made += 1;
      }
      trimParticles();
      return made;
    }

    /** Live: divert particles (or spawn near prune) into Dropped sink. */
    function divertLiveToDropped(reason, count) {
      if (state.demoMode || count <= 0) return 0;
      measureAnchors();
      let need = Math.min(Math.floor(count), 28);
      let done = 0;
      const candidates = particles.filter(
        (p) =>
          !p.dead &&
          !p.settled &&
          !p.dropped &&
          (p.path[p.pathIdx] === "prune" ||
            p.path[p.pathIdx] === "tag" ||
            p.pathIdx >= Math.max(0, p.path.length - 3))
      );
      for (const p of candidates) {
        if (done >= need) break;
        p.dropped = true;
        p.reason = reason || null;
        p.phase = "drop";
        p.dropProgress = 0;
        p.from = { x: p.x, y: p.y };
        p.to = {
          x: dropAnchor.cx + (Math.random() - 0.5) * 40,
          y: dropAnchor.cy + (Math.random() - 0.5) * 24,
        };
        p.ctrl = {
          x: p.from.x + 20 + Math.random() * 30,
          y: (p.from.y + p.to.y) / 2 + 40,
        };
        done += 1;
      }
      while (done < need) {
        const srcId = pickLiveSourceId();
        const p = makeParticle(srcId, {
          path: ["prune", "open"],
          pathIdx: 0,
          spawn: stagePoint("prune"),
        });
        p.dropped = true;
        p.reason = reason || null;
        p.phase = "drop";
        p.dropProgress = 0;
        p.from = { x: p.x, y: p.y };
        p.to = {
          x: dropAnchor.cx + (Math.random() - 0.5) * 40,
          y: dropAnchor.cy + (Math.random() - 0.5) * 24,
        };
        p.ctrl = {
          x: p.from.x + 20 + Math.random() * 30,
          y: (p.from.y + p.to.y) / 2 + 40,
        };
        particles.push(p);
        done += 1;
      }
      trimParticles();
      return done;
    }

    /** Live: send particles to Open sink (jobs_added / jobs_open↑). */
    function settleLiveToOpen(count) {
      if (state.demoMode || count <= 0) return 0;
      measureAnchors();
      let need = Math.min(Math.floor(count), 28);
      let done = 0;
      const candidates = particles.filter(
        (p) =>
          !p.dead &&
          !p.settled &&
          !p.dropped &&
          (p.path[p.pathIdx] === "prune" ||
            p.path[p.pathIdx] === "tag" ||
            p.pathIdx >= Math.max(0, p.path.length - 2))
      );
      for (const p of candidates) {
        if (done >= need) break;
        p.pathIdx = p.path.length - 1;
        p.phase = "travel";
        p.progress = 0;
        beginSegment(p, null, "open");
        p.from = { x: p.x, y: p.y };
        done += 1;
      }
      while (done < need) {
        const srcId = pickLiveSourceId();
        const p = makeParticle(srcId, {
          path: ["prune", "open"],
          pathIdx: 1,
          spawn: stagePoint("prune"),
        });
        beginSegment(p, "prune", "open");
        particles.push(p);
        done += 1;
      }
      trimParticles();
      return done;
    }

    /**
     * Live: when phase advances, retarget in-flight particles toward that stage.
     * Does NOT invent particles — Live particles only come from real count deltas.
     */
    function nudgeLiveTowardPhase(phase, subphase) {
      if (state.demoMode || !phase) return;
      const targets = nodesForPhase(phase, subphase);
      if (!targets.length) return;
      const target = targets[targets.length - 1];
      let nudged = 0;
      for (const p of particles) {
        if (p.dead || p.settled || p.dropped || p.phase === "drop") continue;
        if (nudged >= 40) break;
        const idx = p.path.indexOf(target);
        if (idx < 0) continue;
        if (p.pathIdx >= idx) continue;
        // Skip ahead toward the active phase node.
        const fromId = p.path[p.pathIdx];
        p.pathIdx = idx;
        beginSegment(p, fromId, target);
        nudged += 1;
      }
    }

    function pickLiveSourceId() {
      // Prefer sources that actually contributed listings this run.
      const peaks = state.peakSourceIn || {};
      const ranked = Object.keys(peaks)
        .filter((id) => (peaks[id] || 0) > 0)
        .sort((a, b) => (peaks[b] || 0) - (peaks[a] || 0));
      if (ranked.length) return ranked[0];
      const withCount = Object.keys(state.sourceIn || {}).filter(
        (id) => (state.sourceIn[id] || 0) > 0
      );
      if (withCount.length) return withCount[0];
      return SOURCES[0].id;
    }

    function emptyLiveSnap() {
      return {
        sourceCounts: {},
        byReason: {},
        phase: null,
        openMetric: null,
        addedMetric: null,
        lastRouteIdx: 0,
        seeded: false,
      };
    }

    function syncLiveParticleCount() {
      state.liveParticleCount = particles.filter(
        (p) => !p.dead && (p.live || !state.demoMode)
      ).length;
    }

    /**
     * Drive Live particles from /api/status discovery deltas.
     * Each particle = one listing/job unit from a real positive delta.
     * No ambient / invented floaters.
     * @returns {{ spawned: number, dropped: number, opened: number }}
     */
    function applyLiveParticleDeltas(disc) {
      const out = { spawned: 0, dropped: 0, opened: 0 };
      if (state.demoMode || !disc || typeof disc !== "object") return out;
      if (!liveSnap) liveSnap = emptyLiveSnap();

      const sources = Array.isArray(disc.sources) ? disc.sources : [];
      const prog = disc.progress || {};
      let budget = LIVE_SPAWN_BUDGET;

      // First Live ingest: seed only from already-positive counts (1:1 capped).
      // Never invent floaters for collecting/pending sources with count 0.
      if (!liveSnap.seeded) {
        liveSnap.seeded = true;
        let seedBudget = 36;
        for (const row of sources) {
          if (seedBudget <= 0) break;
          const id = row && row.id;
          if (!id) continue;
          const n = Number(row.count) || 0;
          liveSnap.sourceCounts[id] = n;
          if (n <= 0) continue;
          const k = Math.min(
            LIVE_SEED_PER_SRC,
            seedBudget,
            n,
            Math.max(1, Math.ceil(Math.log2(n + 1)))
          );
          out.spawned += spawnLiveFromSource(id, k);
          seedBudget -= k;
        }
        for (const [reason, count] of Object.entries(prog.by_reason || {})) {
          liveSnap.byReason[reason] = Number(count) || 0;
        }
        liveSnap.phase = disc.phase || null;
        const openN =
          prog.jobs_open != null ? Number(prog.jobs_open) : null;
        liveSnap.openMetric = openN;
        liveSnap.addedMetric = Number(prog.added) || 0;
        if (disc.phase) nudgeLiveTowardPhase(disc.phase, disc.completion_subphase);
        syncLiveParticleCount();
        return out;
      }

      for (const row of sources) {
        const id = row && row.id;
        if (!id) continue;
        const n = Number(row.count) || 0;
        const prev = liveSnap.sourceCounts[id] || 0;
        const delta = n - prev;
        liveSnap.sourceCounts[id] = n;
        if (delta > 0 && budget > 0) {
          const k = Math.min(LIVE_SPAWN_PER_SRC, delta, budget);
          // Sample large jumps so a 500-count merge doesn't flood the canvas.
          const spawnN =
            delta > LIVE_SPAWN_PER_SRC
              ? Math.min(k, Math.max(4, Math.ceil(Math.log2(delta + 1) * 2)))
              : k;
          out.spawned += spawnLiveFromSource(id, spawnN);
          budget -= spawnN;
        }
      }

      const phase = disc.phase || null;
      if (phase && phase !== liveSnap.phase) {
        nudgeLiveTowardPhase(phase, disc.completion_subphase);
      }
      liveSnap.phase = phase;

      const byReason = prog.by_reason || {};
      for (const [reason, count] of Object.entries(byReason)) {
        const n = Number(count) || 0;
        const prev = liveSnap.byReason[reason] || 0;
        const delta = n - prev;
        liveSnap.byReason[reason] = n;
        if (delta > 0) {
          out.dropped += divertLiveToDropped(reason, Math.min(delta, 24));
        }
      }

      // Prefer jobs_open delta; fall back to progress.added during WRITE when
      // jobs_open isn't populated yet.
      const openN =
        prog.jobs_open != null ? Number(prog.jobs_open) : null;
      const addedN = Number(prog.added) || 0;
      if (openN != null && liveSnap.openMetric != null && openN > liveSnap.openMetric) {
        out.opened += settleLiveToOpen(
          Math.min(openN - liveSnap.openMetric, 24)
        );
      } else if (
        liveSnap.addedMetric != null &&
        addedN > liveSnap.addedMetric &&
        (String(phase || "").toLowerCase() === "write" ||
          String(phase || "").toLowerCase() === "completing")
      ) {
        out.opened += settleLiveToOpen(
          Math.min(addedN - liveSnap.addedMetric, 24)
        );
      }
      if (openN != null) liveSnap.openMetric = openN;
      liveSnap.addedMetric = addedN;

      const routes =
        (Array.isArray(disc.recent_routes) && disc.recent_routes) ||
        (Array.isArray(prog.recent_routes) && prog.recent_routes) ||
        [];
      const routeStart = liveSnap.lastRouteIdx || 0;
      for (let ri = routeStart; ri < routes.length && budget > 0; ri++) {
        const route = routes[ri];
        if (route && route.action === "enter") {
          out.spawned += spawnLiveFromRoute(route);
          budget -= 1;
        }
      }
      liveSnap.lastRouteIdx = routes.length;

      // No ambient trickle — Live particles only from real deltas above.
      state.tick += 1;
      syncLiveParticleCount();
      return out;
    }

    function beginSegment(p, fromId, toId) {
      p.from = fromId ? stagePoint(fromId, p.fork) : { x: p.x, y: p.y };
      p.to = stagePoint(toId, p.fork);
      let midX = (p.from.x + p.to.x) / 2;
      let midY = (p.from.y + p.to.y) / 2;
      if (toId === "backfill_jd" || fromId === "backfill_jd") midY -= 12;
      if (toId === "resolve" || fromId === "resolve") midY += 12;
      if (fromId === "merge" || toId === "merge") {
        midY += (Math.random() - 0.5) * 24;
        midX += (Math.random() - 0.5) * 16;
      }
      p.ctrl = {
        x: midX,
        y: midY + (Math.random() - 0.5) * 14,
      };
      p.progress = 0;
      p.phase = "travel";
      p.travelMs = TRAVEL_MS_BASE * (0.7 + Math.random() * 0.5);
    }

    function bumpPresence(stageId, srcId, delta) {
      const presence = state.nodePresence[stageId];
      if (!presence) return;
      presence[srcId] = Math.max(0, (presence[srcId] || 0) + delta);
    }

    function advanceParticle(p, dt) {
      if (p.settled || p.dead) return;

      if (p.phase === "drop") {
        p.dropProgress = Math.min(1, p.dropProgress + dt / 900);
        const t = easeInOut(p.dropProgress);
        const pt = bezierPoint(p.from, p.ctrl, p.to, t);
        p.x = pt.x;
        p.y = pt.y;
        if (p.dropProgress >= 1) {
          p.dead = true;
          // Demo owns prune counters; Live metrics come from /api/status.
          if (state.demoMode) {
            state.droppedTotal += 1;
            if (p.reason && state.prune[p.reason] != null) {
              state.prune[p.reason] = (state.prune[p.reason] || 0) + 1;
            }
          }
        }
        return;
      }

      if (p.phase === "dwell") {
        p.dwellLeft -= dt;
        p.x += (Math.random() - 0.5) * 0.35;
        p.y += (Math.random() - 0.5) * 0.35;
        if (p.dwellLeft > 0) return;

        const curId = p.path[p.pathIdx];
        // Random prune divert is Demo-only; Live drops come from by_reason deltas.
        if (curId === "prune" && state.demoMode && Math.random() < 0.34) {
          const reason = PRUNE_REASONS[Math.floor(Math.random() * PRUNE_REASONS.length)];
          p.dropped = true;
          p.reason = reason.id;
          p.phase = "drop";
          p.dropProgress = 0;
          p.from = { x: p.x, y: p.y };
          p.to = {
            x: dropAnchor.cx + (Math.random() - 0.5) * 40,
            y: dropAnchor.cy + (Math.random() - 0.5) * 24,
          };
          p.ctrl = {
            x: p.from.x + 20 + Math.random() * 30,
            y: (p.from.y + p.to.y) / 2 + 40,
          };
          bumpPresence("prune", p.srcId, -1);
          return;
        }

        if (p.pathIdx >= p.path.length - 1) {
          p.settled = true;
          p.phase = "settled";
          if (state.demoMode) {
            state.openAccum[p.srcId] = (state.openAccum[p.srcId] || 0) + 1;
            state.openTotal = sumBySource(state.openAccum);
          }
          p.to = openAnchor;
          return;
        }

        const nextId = p.path[p.pathIdx + 1];
        bumpPresence(curId, p.srcId, -1);
        p.pathIdx += 1;
        beginSegment(p, curId, nextId);
        return;
      }

      p.progress = Math.min(1, p.progress + dt / p.travelMs);
      const t = easeInOut(p.progress);
      const pt = bezierPoint(p.from, p.ctrl || p.to, p.to, t);
      p.x = pt.x;
      p.y = pt.y;
      if (p.progress >= 1) {
        const arrived = p.path[p.pathIdx];
        bumpPresence(arrived, p.srcId, 1);
        p.phase = "dwell";
        p.dwellLeft = DWELL_MS * (0.7 + Math.random() * 0.8);
        p.x = p.to.x;
        p.y = p.to.y;
      }
    }

    function stopAnimationLoop() {
      animationActive = false;
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
    }

    function startAnimationLoop() {
      if (destroyed) return;
      animationActive = true;
      if (typeof document !== "undefined" && document.hidden) return;
      if (!rafId) {
        lastTs = 0;
        rafId = requestAnimationFrame(draw);
      }
    }

    function draw(ts) {
      if (destroyed) return;
      if (
        !animationActive
        || (typeof document !== "undefined" && document.hidden)
      ) {
        rafId = 0;
        return;
      }
      rafId = requestAnimationFrame(draw);
      if (!ctx || !els.wrap) return;
      const dt = lastTs ? Math.min(48, ts - lastTs) : 16;
      lastTs = ts;

      const w = wrapRect.w || els.wrap.clientWidth;
      const h = wrapRect.h || Math.max(320, els.wrap.clientHeight);
      ctx.clearRect(0, 0, w, h);

      // Demo + Live both draw job particles (Live used to early-return → blank canvas).
      for (const p of particles) {
        // Live always animates; Demo respects Pause.
        const moving = state.demoMode ? state.running : true;
        if (moving && !p.settled && !p.dead) {
          advanceParticle(p, dt);
        } else if (p.settled && (state.running || !state.demoMode)) {
          p.x += ((openAnchor.x || p.x) - p.x) * 0.04;
          p.y += ((openAnchor.y || p.y) - p.y) * 0.04;
        }

        let alpha = 0.9;
        if (p.settled) alpha = 0.4;
        if (p.phase === "drop") alpha = Math.max(0.15, 0.9 - p.dropProgress * 0.75);

        ctx.globalAlpha = alpha;
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
        if (p.phase === "travel" || p.phase === "drop") {
          ctx.globalAlpha = alpha * 0.35;
          ctx.beginPath();
          ctx.arc(p.x - 3, p.y, Math.max(0.8, p.r * 0.55), 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      }

      for (let i = particles.length - 1; i >= 0; i--) {
        if (particles[i].dead) particles.splice(i, 1);
      }
    }

    function renderAll() {
      renderModeChrome(els, state, opts);
      renderSources(els.sources, state);
      renderNodeCounts(els.topo || root, state);
      renderShares(els.topo || root, state);
      renderPrunes(els.prunes, state);
      renderOpen(els, state);
      renderPhaseBadge(els, state);
      scheduleRemeasureEdges();
    }

    function stopDemoTicks() {
      if (tickId) {
        clearInterval(tickId);
        tickId = 0;
      }
    }

    function startDemoTicks() {
      stopDemoTicks();
      if (!state.demoMode || destroyed) return;
      tickId = setInterval(onTick, tickMs);
    }

    function onTick() {
      if (!state.running || destroyed || !state.demoMode) return;
      bumpSimulator(state);
      spawnBurst();
      renderAll();
      if (els.pauseBtn) els.pauseBtn.textContent = "Pause";
    }

    function pause() {
      state.running = false;
      stopAnimationLoop();
      if (els.pauseBtn) els.pauseBtn.textContent = "Resume";
      if (els.simBadge) els.simBadge.classList.add("dp-paused");
      renderModeChrome(els, state, opts);
    }

    function resume() {
      state.running = true;
      if (els.pauseBtn) els.pauseBtn.textContent = "Pause";
      if (els.simBadge) els.simBadge.classList.remove("dp-paused");
      lastTs = 0;
      resize();
      startAnimationLoop();
      renderModeChrome(els, state, opts);
    }

    function reset() {
      const phase = state.activePhase;
      const sub = state.activeSubphase;
      const nodes = state.activeNodeIds.slice();
      const wasDemo = state.demoMode;
      Object.assign(state, createState());
      state.demoMode = wasDemo;
      state.activePhase = phase;
      state.activeSubphase = sub;
      state.activeNodeIds = nodes;
      particles.length = 0;
      liveSnap = null;
      if (wasDemo) recomputePipeline(state);
      else if (lastStatusPayload) {
        ingestFromStatus(state, lastStatusPayload, opts);
        const disc = lastStatusPayload.discovery || lastStatusPayload;
        applyLiveParticleDeltas(disc);
      }
      renderAll();
      if (wasDemo) spawnBurst();
    }

    function setMode(mode, statusPayload) {
      const wantDemo = mode !== "live";
      if (state.demoMode === wantDemo && !statusPayload) {
        renderModeChrome(els, state, opts);
        return state.demoMode ? "demo" : "live";
      }
      state.demoMode = wantDemo;
      persistMode(wantDemo);
      if (wantDemo) {
        particles.length = 0;
        liveSnap = null;
        // Restore demo simulator seed counts.
        Object.assign(state, {
          ...createState(),
          demoMode: true,
          activePhase: state.activePhase,
          activeSubphase: state.activeSubphase,
          activeNodeIds: state.activeNodeIds.slice(),
          phaseLabel: state.phaseLabel,
          running: true,
        });
        recomputePipeline(state);
        startDemoTicks();
        spawnBurst();
      } else {
        stopDemoTicks();
        particles.length = 0;
        liveSnap = null;
        state.running = true;
        const payload = statusPayload || lastStatusPayload;
        if (payload) {
          ingestFromStatus(state, payload, opts);
          const disc = payload.discovery || payload;
          applyLiveParticleDeltas(disc);
        }
      }
      renderAll();
      resize();
      return state.demoMode ? "demo" : "live";
    }

    function destroy() {
      destroyed = true;
      state.running = false;
      stopDemoTicks();
      stopAnimationLoop();
      if (remeasureRaf) cancelAnimationFrame(remeasureRaf);
      if (resizeObs) resizeObs.disconnect();
      window.removeEventListener("resize", resize);
      root.classList.remove("dp-root");
      root.innerHTML = "";
    }

    function applyStatus(status) {
      if (status && typeof status === "object") {
        lastStatusPayload = status;
      }
      const openCount =
        status && status.openCount != null
          ? status.openCount
          : typeof opts.getOpenCount === "function"
            ? opts.getOpenCount()
            : null;
      const payload =
        openCount != null && status
          ? Object.assign({}, status, { openCount })
          : status;
      if (payload && openCount != null) lastStatusPayload = payload;
      const changed = ingestFromStatus(state, payload, {
        openCount,
      });
      if (!state.demoMode && payload) {
        const disc = payload.discovery || payload;
        applyLiveParticleDeltas(disc);
        renderAll();
        return true;
      }
      if (changed) renderAll();
      return changed;
    }

    /** Live overlay from /api/continuous-poll/activity (does not replace Discover). */
    function applyContinuousPoll(activity) {
      if (!activity || typeof activity !== "object") return false;
      const wasDemo = state.demoMode;
      // Auto-switch to Live when continuous poll is running and Discover is idle.
      if (activity.running && state.demoMode && !state.liveRunning) {
        setMode("live", lastStatusPayload);
      }
      const result = applyContinuousPollActivity(state, activity);
      if (state.demoMode) {
        renderModeChrome(els, state, opts);
        return result.changed;
      }
      if (result.changed && result.spawnIds && result.spawnIds.length) {
        // A few particles so the flow visibly moves when poll hits boards.
        let budget = 10;
        for (const id of result.spawnIds) {
          if (budget <= 0) break;
          const n = Math.min(2, budget, Number((activity.by_source || {})[id]) || 1);
          const made = spawnLiveFromSource(id, n);
          budget -= made;
        }
        syncLiveParticleCount();
      }
      if (result.changed || wasDemo !== state.demoMode) {
        renderAll();
        return true;
      }
      renderModeChrome(els, state, opts);
      return false;
    }

    els.pauseBtn?.addEventListener("click", () => {
      if (state.running) pause();
      else resume();
    });
    els.resetBtn?.addEventListener("click", reset);
    els.modeDemo?.addEventListener("click", () => setMode("demo"));
    els.modeLive?.addEventListener("click", () => setMode("live", lastStatusPayload));

    // Per-source Abort on lane chips (POST /api/discover/abort { source_id }).
    root.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-abort-src]");
      if (!btn) return;
      e.preventDefault();
      e.stopPropagation();
      const sid = btn.getAttribute("data-abort-src");
      if (!sid) return;
      if (typeof global.abortDiscoverSource === "function") {
        global.abortDiscoverSource(sid);
      } else if (typeof global.abortDiscover === "function") {
        if (confirm(`Stop source "${sid}"? (falls back to Abort all if per-source unavailable)`)) {
          global.abortDiscover();
        }
      }
    });

    if (state.demoMode) {
      recomputePipeline(state);
    }
    if (els.topo) {
      els.topo.addEventListener("click", (e) => {
        const node = e.target.closest(".dp-node[data-node]");
        if (!node || e.target.closest(".dp-src-abort")) return;
        if (window.matchMedia("(hover: hover)").matches) return;
        node.classList.toggle("dp-expanded");
        scheduleRemeasureEdges();
      });
      // Re-measure when hover expand/collapse shifts node boxes (desktop + touch).
      els.topo.addEventListener("mouseover", (e) => {
        if (e.target.closest(".dp-node[data-node]")) scheduleRemeasureEdges();
      });
      els.topo.addEventListener("mouseout", (e) => {
        if (e.target.closest(".dp-node[data-node]")) scheduleRemeasureEdges();
      });
      els.topo.addEventListener("transitionend", (e) => {
        if (e.target.closest(".dp-node[data-node]")) scheduleRemeasureEdges();
      });
    }
    let resizeObs = null;
    if (typeof ResizeObserver !== "undefined" && els.wrap) {
      resizeObs = new ResizeObserver(() => scheduleRemeasureEdges());
      resizeObs.observe(els.wrap);
      if (els.topo) resizeObs.observe(els.topo);
    }
    renderAll();
    resize();
    window.addEventListener("resize", resize);
    scheduleRemeasureEdges();
    startAnimationLoop();
    if (opts.autoStart !== false && state.demoMode) {
      spawnBurst();
      startDemoTicks();
    }

    if (typeof opts.onReady === "function") {
      try { opts.onReady({ runSlot: els.runSlot, root }); } catch (_) { /* ignore */ }
    }

    return {
      pause,
      resume,
      reset,
      destroy,
      setAnimationActive(on) {
        if (on) startAnimationLoop();
        else stopAnimationLoop();
        return animationActive;
      },
      setMode,
      getMode() {
        return state.demoMode ? "demo" : "live";
      },
      getRunSlot() {
        return els.runSlot;
      },
      /** Phase highlight + Live metrics when mode=live. */
      ingestFromStatus(status) {
        return applyStatus(status);
      },
      /** Continuous poll activity → source pulse + POLL badge. */
      ingestContinuousPoll(activity) {
        return applyContinuousPoll(activity);
      },
      /** Coverage status dot: ok | off | issue */
      setCoverageHealth(level, title) {
        const next =
          level === "ok" || level === "issue" || level === "off" ? level : "off";
        const changed =
          state.coverageHealth !== next ||
          (title != null && state.coverageHealthTitle !== String(title));
        state.coverageHealth = next;
        if (title != null) state.coverageHealthTitle = String(title);
        if (changed) renderCoverageStatusDot(els, state);
        return state.coverageHealth;
      },
      /** Multi-line POLL hover panel (orch / pid / ticks / Adzuna / why-dot). */
      setPollHealthPanel(text) {
        const next = text != null ? String(text) : "";
        const changed = state.pollHealthPanel !== next;
        state.pollHealthPanel = next || "Poll health — waiting…";
        if (changed) renderPollHealthPanel(els, state);
        return state.pollHealthPanel;
      },
      setActivePhase(phase) {
        return applyStatus({ discovery: { running: !!phase, phase } });
      },
      getState() {
        return state;
      },
      /** Test/debug: live particle snapshot (srcId + color). */
      getParticles() {
        return particles
          .filter((p) => !p.dead)
          .map((p) => ({
            srcId: p.srcId,
            color: p.color,
            pathIdx: p.pathIdx,
            phase: p.phase,
            settled: !!p.settled,
            live: !!p.live,
          }));
      },
      /** Test hook: force edge remeasure after layout changes. */
      remeasureEdges: scheduleRemeasureEdges,
      /** Test hook: force Live and ingest a synthetic status payload. */
      simulateLiveStatus(discovery, openCount) {
        const payload = {
          discovery: discovery || {},
          openCount: openCount != null ? openCount : 0,
        };
        setMode("live", payload);
        return applyStatus(payload);
      },
    };
  }

  function ensureStyles() {
    const existing = document.getElementById("discovery-pipeline-css");
    if (existing) existing.remove();
    const style = document.createElement("style");
    style.id = "discovery-pipeline-css";
    style.textContent = `
.dp-root {
  display: flex; flex-direction: column; min-height: 0; height: 100%;
  color: #d2d6dc; font-family: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;
  background: #000;
}
.dp-toolbar {
  display: flex; flex-direction: column; gap: 4px;
  padding: 8px 12px 6px; border-bottom: 1px solid #222; flex-shrink: 0;
  position: relative; z-index: 40; overflow: visible;
}
.dp-toolbar-row {
  display: flex; align-items: center; gap: 8px; flex-wrap: nowrap;
  min-width: 0; overflow-x: auto; -webkit-overflow-scrolling: touch;
  width: 100%;
}
.dp-toolbar-left { min-width: 0; }
.dp-toolbar-spacer { flex: 1 1 auto; min-width: 8px; }
.dp-toolbar-actions {
  display: flex; gap: 8px; flex-shrink: 0; align-items: center;
  flex-wrap: nowrap; justify-content: flex-end; margin-left: auto;
}
.dp-toolbar-right { display: flex; gap: 8px; flex-shrink: 0; align-items: center; flex-wrap: wrap; justify-content: flex-end; }
.dp-badges { display: flex; align-items: center; gap: 6px; flex-wrap: nowrap; flex-shrink: 0; margin-bottom: 0; }
.dp-poll-wrap {
  position: relative; display: inline-flex; align-items: center;
  /* Enlarge hit area around the POLL pill so hover is easy to find. */
  padding: 4px 2px; margin: -4px -2px; cursor: help;
}
.dp-poll-wrap[hidden] { display: none !important; }
.dp-poll-wrap.dp-poll-tip-open::after {
  /* Invisible bridge from chip down toward the fixed panel. */
  content: "";
  position: absolute; left: 0; right: 0; top: 100%; height: 14px;
  z-index: 81;
}
.dp-poll-health {
  /* fixed: .dp-toolbar-row overflow-x:auto clips position:absolute below toolbar */
  position: fixed; z-index: 220;
  min-width: 320px; max-width: min(520px, 92vw);
  padding: 10px 12px; border-radius: 8px;
  background: #0c0e12; border: 1px solid #2a3140;
  box-shadow: 0 12px 28px #000000aa;
  overflow: auto;
  pointer-events: auto;
}
.dp-poll-health[hidden] { display: none !important; }
.dp-poll-health.dp-open { display: block; }
.dp-poll-health-pre {
  margin: 0; white-space: pre-wrap; word-break: break-word;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px; line-height: 1.45; color: #c6cbd4;
}
.dp-status-dot {
  width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0;
  cursor: help;
  background: #e05555; box-shadow: 0 0 6px #e0555588;
}
.dp-status-dot.dp-status-ok {
  background: #3dbf8a; box-shadow: 0 0 8px #3dbf8a;
  animation: dp-pulse 1.2s ease-in-out infinite;
}
.dp-status-dot.dp-status-issue {
  background: #e8913a; box-shadow: 0 0 8px #e8913a99;
  animation: none;
}
.dp-status-dot.dp-status-off {
  background: #e05555; box-shadow: 0 0 6px #e0555588;
  animation: none;
}
.dp-status-dot[hidden] { display: none !important; }
.dp-demo-badge {
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 11px; font-weight: 700;
  letter-spacing: .1em; color: #0a0a0a; background: #f5c542; border: 1px solid #c9a020;
  border-radius: 4px; padding: 3px 8px;
}
.dp-live-badge {
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 11px; font-weight: 700;
  letter-spacing: .1em; color: #0a0a0a; background: #3dbf8a; border: 1px solid #2a9a6a;
  border-radius: 4px; padding: 3px 8px;
}
.dp-live-sim, .dp-live-flow {
  display: inline-flex; align-items: center; gap: 6px;
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 11px;
  color: #3dbf8a; background: #3dbf8a1a; border: 1px solid #1a4030;
  border-radius: 999px; padding: 3px 10px;
}
.dp-continuous-flow {
  color: #86efac; background: #14532d44; border-color: #166534;
}
/* display:inline-flex above would otherwise override the HTML [hidden] UA rule */
.dp-live-sim[hidden], .dp-live-flow[hidden],
.dp-demo-badge[hidden], .dp-live-badge[hidden], .dp-phase-badge[hidden] {
  display: none !important;
}
.dp-live-sim.dp-paused, .dp-live-flow.dp-paused { color: #7a828c; border-color: #333; background: #111; }
.dp-live-sim.dp-paused .dp-live-dot, .dp-live-flow.dp-paused .dp-live-dot { animation: none; background: #525860; box-shadow: none; }
.dp-live-dot {
  width: 7px; height: 7px; border-radius: 50%; background: #3dbf8a;
  box-shadow: 0 0 8px #3dbf8a; animation: dp-pulse 1.2s ease-in-out infinite;
}
.dp-continuous-flow .dp-live-dot {
  background: #86efac; box-shadow: 0 0 8px #86efac;
}
.dp-phase-badge {
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 10px; font-weight: 650;
  letter-spacing: .06em; color: #3b9eff; background: #3b9eff22; border: 1px solid #3b9eff55;
  border-radius: 4px; padding: 3px 8px; text-transform: uppercase;
}
@keyframes dp-pulse { 0%,100%{opacity:1} 50%{opacity:.35} }
.dp-caption { display: none; margin: 0; font-size: 11px; color: #7a828c; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dp-mode-toggle { display: none; }
.dp-mode-btn {
  appearance: none; border: none; background: #0a0a0a; color: #7a828c;
  font: inherit; font-size: 11px; font-weight: 650; padding: 6px 10px; cursor: pointer;
}
.dp-mode-btn.active { background: #f5c54222; color: #f5c542; }
.dp-mode-btn[data-dp="mode-live"].active { background: #3dbf8a22; color: #3dbf8a; }
.dp-mode-btn:hover:not(.active) { color: #d2d6dc; background: #111; }
.dp-btn {
  appearance: none; border: 1px solid #333; background: #0a0a0a; color: #d2d6dc;
  font: inherit; font-size: 12px; font-weight: 600; padding: 6px 12px;
  border-radius: 6px; cursor: pointer;
}
.dp-btn:hover { border-color: #3b9eff; background: #3b9eff1a; color: #fff; }
.dp-body {
  flex: 1; min-height: 0; display: flex; flex-direction: column;
}
.dp-lane-srcs {
  display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px;
}
.dp-lane-empty { font-size: 9px; color: #525860; }
.dp-src {
  position: relative;
  display: inline-flex; align-items: center; gap: 4px;
  border: 1px solid #222; border-left: 2px solid var(--src, #3b9eff);
  border-radius: 5px; padding: 2px 6px 2px 5px; background: #050505;
  max-width: 100%;
}
.dp-src-dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
.dp-src-name {
  font-size: 9px; color: #7a828c; max-width: 7.5em;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.dp-src-n {
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 9px;
  color: #fff; font-variant-numeric: tabular-nums;
}
.dp-src-collecting { border-color: #3b9eff55; background: #0a1520; }
.dp-src-polling {
  border-color: #86efac66; background: #052e1688;
  box-shadow: 0 0 0 1px #14532d inset;
  animation: dp-poll-pulse 1.6s ease-in-out infinite;
}
@keyframes dp-poll-pulse {
  0%,100% { border-color: #86efac44; }
  50% { border-color: #86efacaa; }
}
.dp-src-completed, .dp-src-merged { border-color: #1a4030; }
.dp-src-failed { border-color: #5a2828; }
.dp-src-stopped { border-color: #525860; opacity: .75; }
.dp-src-abort {
  display: none;
  appearance: none; border: 1px solid #e0555555; background: #2a1010;
  color: #ff8a8a; font: inherit; font-size: 9px; font-weight: 650;
  padding: 1px 5px; border-radius: 4px; cursor: pointer; margin-left: 2px;
}
.dp-src-abortable:hover .dp-src-abort,
.dp-src-abortable:focus-within .dp-src-abort { display: inline-flex; }
.dp-src-abort:hover { background: #3a1515; border-color: #e05555; color: #fff; }
.dp-run-slot { display: flex; align-items: center; gap: 6px; flex-wrap: nowrap; flex: 0 1 auto; min-width: 0; overflow: visible; }
.dp-chip-empty { color: #525860 !important; background: #111 !important; border-color: #222 !important; }
.dp-chip-empty b { display: none; }
.dp-stage-wrap {
  position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column;
  background:
    radial-gradient(ellipse at 10% 20%, #0a1520 0%, transparent 45%),
    radial-gradient(ellipse at 85% 80%, #1a1008 0%, transparent 40%),
    #030303;
}
.dp-canvas, .dp-edges {
  position: absolute; inset: 0;
  width: 100%; height: 100%; pointer-events: none; z-index: 1;
}
.dp-edges { z-index: 1; }
.dp-canvas { z-index: 3; }
.dp-edge { stroke: #1e2833; stroke-width: 1.75; marker-end: url(#dp-arrow); opacity: .9; }
.dp-edge-overlap {
  stroke: #3b9eff66; stroke-width: 1.25; stroke-dasharray: 5 4; marker-end: none;
}
.dp-edge-drop {
  stroke: #5a2828; stroke-width: 1.5; stroke-dasharray: 4 5; marker-end: none;
}
.dp-edge-loop {
  stroke: #e8913a88; stroke-width: 1.5; marker-end: none;
}
.dp-topo {
  position: relative; z-index: 2; flex: 1; min-height: 0;
  display: grid;
  /* Wider Sources for chips; Pools only as wide as the compact log+pool group needs. */
  grid-template-columns: minmax(200px, 1.45fr) minmax(200px, 1.2fr) minmax(130px, 1.05fr) minmax(100px, .85fr) minmax(120px, .95fr) minmax(100px, .85fr) minmax(150px, 1.1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 10px 14px;
  padding: 20px 16px 22px;
  align-items: stretch;
  overflow: hidden;
}
@media (max-width: 900px) {
  .dp-toolbar {
    flex-direction: column;
    align-items: stretch;
    gap: 6px;
    padding: 8px 10px calc(8px + env(safe-area-inset-bottom, 0px));
  }
  .dp-toolbar-row {
    flex-wrap: wrap;
    gap: 6px;
    overflow-x: hidden;
  }
  .dp-toolbar-actions {
    flex-wrap: wrap;
    width: 100%;
    margin-left: 0;
    justify-content: flex-start;
  }
  .dp-run-actions {
    flex-wrap: wrap;
    width: 100%;
    max-width: 100%;
  }
  .dp-toolbar-left { width: 100%; }
  .dp-toolbar-right {
    width: 100%;
    justify-content: flex-start;
    gap: 6px;
  }
  .dp-run-slot {
    flex: 1 1 100%;
    width: 100%;
    flex-wrap: wrap;
  }
  .dp-caption { display: none; }
  .dp-badges { margin-bottom: 0; gap: 6px; }
  .dp-mode-btn,
  .dp-btn {
    min-height: 36px;
    padding: 8px 12px;
    font-size: 12px;
  }
  .dp-stage-wrap { min-height: min(52vh, 420px); }
  .dp-topo {
    grid-template-columns: 1fr 1fr !important;
    grid-template-rows: none;
    overflow-x: auto;
    overflow-y: hidden;
    -webkit-overflow-scrolling: touch;
    padding: 12px 8px 14px;
    gap: 12px 10px;
    align-content: center;
  }
  .dp-node { padding: 10px 8px; }
  .dp-node-name { font-size: 12px; }
  .dp-node-n { font-size: 14px; }
  .dp-node-hint { white-space: normal; }
  .dp-lane-col, .dp-pool-col, .dp-merge-col, .dp-mid-col, .dp-fork-col, .dp-finish-col, .dp-sink-col {
    gap: 12px;
  }
  .dp-lane-body { flex: 0 0 auto; }
  .dp-lane-body > .dp-node { flex: 0 0 auto; }
  .dp-pool-flow { flex: 0 0 auto; justify-content: flex-start; }
  .dp-poll-log-host { flex: 0 0 auto; max-height: 120px; }
  .dp-pool-peer-slot { flex: 0 0 auto; }
  .dp-sink-main > .dp-sink-drop {
    position: static;
    margin-bottom: 0;
  }
  .dp-settings-panel, .dp-prune-panel {
    position: fixed !important;
    left: 0 !important;
    right: 0 !important;
    bottom: 0 !important;
    top: auto !important;
    width: 100% !important;
    max-width: none !important;
    max-height: min(90dvh, calc(100dvh - 48px - env(safe-area-inset-top, 0px))) !important;
    border-radius: 16px 16px 0 0;
    z-index: 120;
  }
}
.dp-col-label {
  font-size: 9px; letter-spacing: .1em; text-transform: uppercase;
  color: #525860; margin-bottom: 0; font-weight: 650;
  flex: 0 0 auto;
}
/* One flex column per stage — no subgrid / display:contents void between log and pools. */
.dp-lane-col, .dp-pool-col, .dp-merge-col, .dp-mid-col, .dp-fork-col, .dp-finish-col, .dp-sink-col {
  display: flex; flex-direction: column; gap: 10px; min-width: 0; min-height: 0;
}
.dp-lane-body {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
  min-width: 0;
}
.dp-lane-body > .dp-node {
  flex: 1 1 0;
  min-height: 0;
  overflow: auto;
}
/* Log + PRE_ATS/ATS pack as one group and share vertical center with Merge→Sink. */
.dp-pool-flow {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  justify-content: center;
  min-height: 0;
  min-width: 0;
}
.dp-poll-log-host {
  flex: 0 1 auto;
  width: 100%;
  min-width: 0;
  min-height: 72px;
  max-height: min(42%, 200px);
  display: flex;
  flex-direction: column;
}
.dp-poll-log-host:empty,
.dp-poll-log-host:has(> [hidden]) {
  display: none;
}
.dp-pool-stack {
  flex: 0 0 auto;
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.dp-pool-stack > .dp-node.dp-pool {
  width: 100%;
  min-height: 72px;
  padding: 10px 12px;
  box-sizing: border-box;
}
.dp-pool-stack > .dp-node.dp-pool .dp-node-n {
  font-size: 15px;
}
.dp-col-upper-spacer {
  display: none !important;
  pointer-events: none;
}
.dp-pool-peer-slot {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 12px;
  min-width: 0;
  min-height: 0;
}
.dp-finish-col > .dp-pool-peer-slot { gap: 14px; }
.dp-sink-col > .dp-pool-peer-slot { overflow: visible; }
/* Dropped floats ~1in above Open so it reads as an off-path aside, not a stage. */
.dp-sink-main {
  position: relative;
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.dp-sink-main > .dp-sink-drop {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 100%;
  margin-bottom: 96px;
  z-index: 4;
}
.dp-node {
  border: 1px solid #222; border-radius: 8px; background: #000000e6;
  padding: 8px 8px 7px; min-width: 0;
  box-shadow: 0 0 0 1px #ffffff05 inset;
  transition: border-color .2s, box-shadow .2s, background .2s, transform .18s ease;
  position: relative;
}
.dp-node:hover, .dp-node.dp-expanded {
  transform: scale(1.03);
  z-index: 12;
  border-color: #3b9eff88;
  box-shadow: 0 0 0 1px #3b9eff44 inset, 0 8px 28px #000a;
}
.dp-node-flow {
  display: flex; flex-wrap: wrap; gap: 6px 10px; margin: 5px 0 4px;
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 9px;
  color: #7a828c;
}
.dp-node-flow .dp-st b { color: #d2d6dc; font-weight: 650; }
.dp-node-flow [data-st="fwd"] b { color: #3dbf8a; }
.dp-node-flow [data-st="drop"] b { color: #e05555; }
.dp-node-detail {
  display: none; margin-top: 6px; padding-top: 6px;
  border-top: 1px dashed #2a3544;
  font-size: 9px; line-height: 1.45; color: #9aa3ad;
}
.dp-node:hover .dp-node-detail, .dp-node.dp-expanded .dp-node-detail { display: block; }
.dp-det-row { margin-bottom: 3px; }
.dp-det-src { display: inline-block; margin-right: 8px; }
.dp-det-src::before {
  content: ""; display: inline-block; width: 6px; height: 6px; border-radius: 2px;
  background: var(--src, #7a828c); margin-right: 4px; vertical-align: middle;
}
.dp-det-drop { color: #e05555; margin-right: 8px; }
.dp-node-n {
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 13px;
  color: #fff; margin: 3px 0 2px;
}
.dp-node.dp-active {
  border-color: #3b9eff;
  box-shadow: 0 0 0 1px #3b9eff66 inset, 0 0 18px #3b9eff33;
  background: #0a1520ee;
}
.dp-node.dp-done {
  border-color: #1a4030;
  box-shadow: 0 0 0 1px #3dbf8a33 inset;
}
.dp-node.dp-done .dp-node-name::after {
  content: " ✓";
  color: #3dbf8a;
  font-size: 10px;
}
.dp-node.dp-lane.scout { border-left: 3px solid #3b9eff; }
.dp-node.dp-lane.feeds { border-left: 3px solid #c084fc; }
.dp-node.dp-lane.ats { border-left: 3px solid #3dbf8a; }
.dp-node.dp-pool { border-color: #2a3544; }
.dp-node.dp-loop {
  border-color: #e8913a55;
  background: linear-gradient(160deg, #1a1008ee 0%, #000000ee 70%);
}
.dp-node.dp-fork { border-color: #2a3544; }
.dp-node.dp-sink-open { border-color: #1a4030; }
.dp-node.dp-sink-drop {
  border-color: #5a2828;
  background: radial-gradient(ellipse at 30% 40%, #2a1010 0%, #050505 65%);
}
.dp-node-name {
  font-size: 11px; font-weight: 650; color: #d2d6dc;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.dp-node-hint {
  font-size: 9px; color: #525860; line-height: 1.3;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.dp-overlap-note {
  margin-top: 4px; font-size: 8px; color: #3b9eff99;
  font-family: ui-monospace, SF Mono, Menlo, monospace; line-height: 1.25;
}
.dp-loop-body {
  display: flex; align-items: center; justify-content: center; gap: 6px;
  margin: 4px 0 2px; font-size: 10px; color: #e8913a;
  font-family: ui-monospace, SF Mono, Menlo, monospace;
}
.dp-loop-arrows { color: #f5c542; font-size: 14px; }
.dp-fork-stack { display: flex; flex-direction: column; gap: 4px; width: 100%; }
.dp-fork-join {
  text-align: center; color: #525860; font-size: 14px;
  font-family: ui-monospace, SF Mono, Menlo, monospace; line-height: 1;
}
.dp-share {
  display: flex; height: 6px; border-radius: 999px; overflow: hidden;
  background: #111; border: 1px solid #222; margin-top: 5px;
}
.dp-share-tall { height: 10px; }
.dp-share-seg { min-width: 0; }
.dp-open-total {
  font-family: ui-monospace, SF Mono, Menlo, monospace; color: #3dbf8a; margin-left: 4px;
}
.dp-drop-hint {
  font-weight: 500; text-transform: none; letter-spacing: 0; color: #8a5050; margin-left: 4px;
  font-size: 9px;
}
.dp-prune-chips { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
.dp-chip {
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 9px;
  color: #e05555; background: #e0555528; border: 1px solid #5a2020;
  border-radius: 4px; padding: 2px 6px;
}
.dp-chip b { color: #ff8a8a; font-weight: 600; }
.dp-open-legend {
  display: flex; flex-wrap: wrap; gap: 4px 8px; margin-top: 6px;
  font-family: ui-monospace, SF Mono, Menlo, monospace; font-size: 9px; color: #7a828c;
}
.dp-open-legend i {
  display: inline-block; width: 7px; height: 7px; border-radius: 2px; margin-right: 3px;
  vertical-align: middle;
}
`;
    document.head.appendChild(style);
  }

  ensureStyles();

  // Back-compat aliases for older callers / tests expecting STAGES.
  const STAGES = NODES.filter((n) => n.id !== "dropped").map((n) => ({
    id: n.id,
    label: n.label,
    kind: n.kind,
  }));
  const STAGE_IDS = STAGES.map((s) => s.id);

  global.DiscoveryPipeline = {
    SOURCES,
    NODES,
    STAGES,
    STAGE_IDS,
    PRUNE_REASONS,
    PHASE_TO_NODES,
    MODE_STORAGE_KEY,
    mount,
    ensureStyles,
    nodesForPhase,
    nodesForCollectingSources,
    SCRAPE_LIKE_PHASES,
    applyLiveMetrics,
    applyContinuousPollActivity,
    applyPollDayTotals,
    buildNodeMetrics,
    renderNodeMetrics,
    // Exported for unit tests / console debugging.
    emptyBySource,
    fmtStep,
    LIVE_SPAWN_BUDGET,
    LIVE_SPAWN_PER_SRC,
    LIVE_SEED_PER_SRC,
  };
})(typeof window !== "undefined" ? window : globalThis);
