#!/usr/bin/env python3
"""Live Discovery particles: honest deltas, WRITE metrics, no ambient floaters."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_JS = ROOT / "dashboard" / "static" / "discovery-pipeline.js"
APP_JS = ROOT / "dashboard" / "static" / "app.js"
SERVER_PY = ROOT / "dashboard" / "server.py"
DISCOVERY_ENGINE_PY = ROOT / "dashboard" / "discovery_engine.py"


def test_live_particle_hooks_present() -> None:
    src = PIPELINE_JS.read_text(encoding="utf-8")
    assert "function applyLiveParticleDeltas" in src
    assert "function spawnLiveFromSource" in src
    assert "function divertLiveToDropped" in src
    assert "function settleLiveToOpen" in src
    assert "function nudgeLiveTowardPhase" in src
    # Regression: Live used to skip the canvas entirely.
    assert "if (!state.demoMode) return;" not in src
    assert 'els.canvas.style.opacity = "1"' in src
    assert "Demo + Live both draw job particles" in src
    # Ambient floaters must stay dead.
    assert "LIVE_AMBIENT_MAX" not in src
    assert "Ambient trickle" not in src
    assert "Keep a faint pulse" not in src
    assert "invent particles" in src.lower() or "No ambient" in src
    # SIM badge must not leak through display:inline-flex vs [hidden].
    assert ".dp-live-sim[hidden]" in src
    assert "display: none !important" in src
    # Coverage status dot replaces LIVE badge; LAST FLOW / Demo / caption gone.
    assert 'data-dp="status-dot"' in src
    assert "dp-status-ok" in src and "dp-status-issue" in src and "dp-status-off" in src
    assert 'data-dp="poll-health"' in src
    assert "setPollHealthPanel" in src
    assert "positionPollHealthPanel" in src
    assert "dp-poll-tip-open" in src
    assert "LAST FLOW" not in src
    assert 'data-dp="mode-demo"' not in src
    assert "Continuous poll — source chips pulse" not in src
    assert "dp-toolbar-actions" in src
    # Wider Sources for chips; compact log+pool group centered with Merge→Sink (no 1fr void).
    assert "dp-pool-flow" in src
    assert "minmax(200px, 1.45fr)" in src
    assert "minmax(200px, 1.2fr)" in src
    assert "minmax(312px, 1.62fr)" not in src
    assert "grid-row: 2 / -1" not in src
    assert "justify-content: center" in src
    assert ".dp-pool-stack > .dp-node.dp-pool" in src
    assert "min-height: 72px" in src
    # WRITE mapping + sticky peaks.
    assert "peakSourceIn" in src
    assert "pipelineCounts" in src or "pipeline_counts" in src
    assert "function applyPollDayTotals" in src
    assert "day_totals" in src
    assert "spawnLiveFromRoute" in src
    assert "buildPathForSteps" in src
    assert "effectiveListings" in src
    assert "simulateLiveStatus" in src
    assert "getParticles" in src
    # Edge remeasure hooks: anchors must track node layout (hover, poll, resize).
    assert "function scheduleRemeasureEdges" in src
    assert "function attachPoint" in src
    assert "function flowEdge" in src
    assert "ResizeObserver" in src
    assert "remeasureEdges" in src
    assert "preserveAspectRatio" in src
    # Layout: Fork/Finish/Open center with the pool flow group; Dropped is an aside above Open.
    assert "dp-sink-main" in src
    assert "margin-bottom: 96px" in src
    assert 'attachPoint(anchors.prune, "right", 0.12)' in src
    assert 'attachPoint(dropAnchor, "left", 0.72)' in src
    assert 'attachPoint(anchors.prune, "bottom"' not in src


def test_app_js_forces_live_while_running() -> None:
    src = APP_JS.read_text(encoding="utf-8")
    assert "pushDiscoveryPipelineStatus" in src
    assert 'setMode("live"' in src
    assert "Force Live before ingest" in src
    assert "ingestFromStatus" in src
    # Live mode must be set before ingest (demo mode skips applyLiveMetrics).
    live_idx = src.index('setMode("live", payload)')
    ingest_idx = src.index("_discoveryPipelineHandle.ingestFromStatus(payload)")
    assert live_idx < ingest_idx


def test_server_does_not_clobber_listings_on_write() -> None:
    src = DISCOVERY_ENGINE_PY.read_text(encoding="utf-8")
    assert "Do not clobber a known listing total" in src
    assert 'scrape_phases' in src or "scrape_phases" in src


def _run_node_live_ingest_tests() -> dict:
    """Exercise applyLiveMetrics + mount/simulateLiveStatus in Node."""
    js = r"""
const fs = require("fs");
const path = require("path");
const vm = require("vm");

// Minimal DOM for DiscoveryPipeline.mount
function el(tag, attrs = {}) {
  const node = {
    tagName: String(tag).toUpperCase(),
    attrs: { ...attrs },
    children: [],
    style: {},
    classList: {
      _c: new Set(),
      add(c) { this._c.add(c); },
      remove(c) { this._c.delete(c); },
      toggle(c, on) { if (on) this._c.add(c); else this._c.delete(c); },
      contains(c) { return this._c.has(c); },
    },
    listeners: {},
    parentNode: null,
    hidden: !!attrs.hidden,
    textContent: "",
    innerHTML: "",
    clientWidth: 960,
    clientHeight: 480,
    getAttribute(k) { return this.attrs[k] != null ? String(this.attrs[k]) : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === "hidden") this.hidden = true; },
    removeAttribute(k) { delete this.attrs[k]; if (k === "hidden") this.hidden = false; },
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; },
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    removeEventListener() {},
    querySelector(sel) {
      return queryAll(this, sel)[0] || null;
    },
    querySelectorAll(sel) {
      return queryAll(this, sel);
    },
    closest() { return null; },
    getBoundingClientRect() {
      return { left: 10, top: 10, width: 80, height: 40, right: 90, bottom: 50 };
    },
  };
  Object.defineProperty(node, "hidden", {
    get() { return !!this._hidden; },
    set(v) {
      this._hidden = !!v;
      if (v) this.attrs.hidden = "";
      else delete this.attrs.hidden;
    },
    configurable: true,
  });
  node._hidden = !!attrs.hidden;
  return node;
}

function parseSelector(sel) {
  // very small subset: [data-dp="x"], [data-n="merge"], .dp-node[data-node], tag
  const out = { attr: null, cls: null, tag: null };
  const mAttr = sel.match(/\[([^=\]]+)(?:="([^"]*)")?\]/);
  if (mAttr) out.attr = { k: mAttr[1], v: mAttr[2] };
  const mCls = sel.match(/\.([a-zA-Z0-9_-]+)/);
  if (mCls) out.cls = mCls[1];
  const mTag = sel.match(/^([a-zA-Z0-9]+)/);
  if (mTag && !sel.startsWith(".") && !sel.startsWith("[")) out.tag = mTag[1].toUpperCase();
  return out;
}

function matches(node, sel) {
  const p = parseSelector(sel);
  if (p.tag && node.tagName !== p.tag) return false;
  if (p.cls && !node.classList.contains(p.cls)) return false;
  if (p.attr) {
    const v = node.getAttribute(p.attr.k);
    if (p.attr.v == null) { if (v == null && !(p.attr.k in node.attrs)) return false; }
    else if (v !== p.attr.v) return false;
  }
  return true;
}

function walk(node, acc) {
  acc.push(node);
  for (const c of node.children || []) walk(c, acc);
  return acc;
}

function queryAll(root, sel) {
  // After innerHTML assignment we rebuild a flat registry from data attributes
  // encoded into a simple parse of the HTML string when set.
  return walk(root, []).filter((n) => matches(n, sel));
}

function hydrateFromHTML(root, html) {
  // Pull data-dp / data-node / data-n / data-lane-srcs / data-share elements.
  root.children = [];
  const re = /<([a-z0-9]+)([^>]*)>/gi;
  let m;
  const created = [];
  while ((m = re.exec(html))) {
    const tag = m[1];
    const attrStr = m[2] || "";
    const attrs = {};
    const cls = [];
    attrStr.replace(/([a-zA-Z0-9_:.-]+)(?:=(?:"([^"]*)"|'([^']*)'))?/g, (_, k, v1, v2) => {
      if (k === "class") cls.push(...String(v1 || v2 || "").split(/\s+/).filter(Boolean));
      else attrs[k] = v1 != null ? v1 : (v2 != null ? v2 : "");
      return "";
    });
    if (!attrs["data-dp"] && !attrs["data-node"] && !attrs["data-n"] &&
        !attrs["data-lane-srcs"] && !attrs["data-share"] && tag !== "canvas" && tag !== "svg") {
      continue;
    }
    const node = el(tag, attrs);
    for (const c of cls) node.classList.add(c);
    if (tag.toLowerCase() === "canvas") {
      node.width = 960;
      node.height = 480;
      node.getContext = () => ({
        clearRect() {},
        beginPath() {},
        arc() {},
        fill() {},
        setTransform() {},
        scale() {},
        save() {},
        restore() {},
        globalAlpha: 1,
        fillStyle: "#000",
      });
    }
    if (tag.toLowerCase() === "svg") {
      node.setAttribute = (k, v) => { node.attrs[k] = String(v); };
    }
    // Approximate layout positions by node id for particle travel.
    const id = attrs["data-node"] || attrs["data-dp"] || "";
    const idx = created.length;
    node.getBoundingClientRect = () => ({
      left: 40 + idx * 36,
      top: 60 + (idx % 5) * 20,
      width: 70,
      height: 36,
      right: 110 + idx * 36,
      bottom: 96 + (idx % 5) * 20,
    });
    root.appendChild(node);
    created.push(node);
  }
  // Also keep a wrap with size.
  let wrap = created.find((n) => n.getAttribute("data-dp") === "wrap");
  if (!wrap) {
    wrap = el("div", { "data-dp": "wrap" });
    wrap.clientWidth = 960;
    wrap.clientHeight = 480;
    root.appendChild(wrap);
  }
  return root;
}

const origEl = el;
function makeRoot() {
  const root = origEl("div", { id: "discovery-pipeline-root" });
  let _html = "";
  Object.defineProperty(root, "innerHTML", {
    get() { return _html; },
    set(v) {
      _html = String(v);
      hydrateFromHTML(root, _html);
    },
    configurable: true,
  });
  root.classList = {
    _c: new Set(),
    add(c) { this._c.add(c); },
    remove(c) { this._c.delete(c); },
    toggle(c, on) { if (on) this._c.add(c); else this._c.delete(c); },
    contains(c) { return this._c.has(c); },
  };
  return root;
}

const code = fs.readFileSync(path.resolve(process.argv[2]), "utf8");
const sandbox = {
  console,
  setInterval: () => 0,
  clearInterval: () => {},
  requestAnimationFrame: (fn) => { sandbox.__raf = fn; return 1; },
  cancelAnimationFrame: () => {},
  devicePixelRatio: 1,
  sessionStorage: {
    _m: {},
    getItem(k) { return this._m[k] ?? null; },
    setItem(k, v) { this._m[k] = String(v); },
  },
  document: {
    getElementById() { return null; },
    head: { appendChild() {} },
    createElement(tag) { return el(tag); },
  },
  addEventListener() {},
  removeEventListener() {},
  HTMLElement: function () {},
  Node: function () {},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox);
const DP = sandbox.DiscoveryPipeline;
if (!DP) throw new Error("DiscoveryPipeline missing");

function assert(cond, msg) {
  if (!cond) throw new Error(msg || "assert failed");
}

// --- applyLiveMetrics: WRITE with cleared sources still shows progress ---
const state = {
  demoMode: false,
  liveRunning: false,
  liveRunId: null,
  peakSourceIn: DP.emptyBySource(),
  sourceIn: DP.emptyBySource(),
  sourceStatus: {},
  nodePresence: Object.fromEntries(DP.NODES.map((n) => [n.id, DP.emptyBySource()])),
  prune: {},
  openAccum: DP.emptyBySource(),
  openTotal: 0,
  completion: {},
  lastJobsAdded: null,
  nodeDisplay: {},
  byNode: {},
  liveParticleCount: 0,
};
DP.applyLiveMetrics(state, {
  running: true,
  phase: "write",
  run_id: "run-1",
  phase_label: "Writing jobs…",
  sources: [
    { id: "indeed", status: "merged", count: 0 },
    { id: "greenhouse", status: "merged", count: 0 },
    { id: "linkedin", status: "merged", count: 0 },
  ],
  progress: {
    step_done: 40,
    step_total: 200,
    added: 12,
    merged: 0,
    listings: 180,
    input_listings: 0,
    qualified: 0,
    pruned: 0,
    jobs_open: 0,
    by_reason: {},
  },
}, 2410);
assert(state.nodeDisplay.merge === "40/200", "write merge should show step " + state.nodeDisplay.merge);
assert(state.nodeDisplay.open === "2410", "open from openCount");
assert(state.nodeDisplay.pre_ats === "180", "pre_ats from progress.listings when sources cleared");
assert(state.nodeDisplay.dedup_jobs === "+12", "dedup_jobs shows added during write");

// Sticky peak: scrape then clear
DP.applyLiveMetrics(state, {
  running: true,
  phase: "scout",
  run_id: "run-1",
  sources: [
    { id: "indeed", status: "collecting", count: 55 },
    { id: "greenhouse", status: "collecting", count: 30 },
  ],
  progress: { listings: 85, added: 0, by_reason: {} },
}, 2410);
assert(state.sourceIn.indeed === 55, "indeed count");
DP.applyLiveMetrics(state, {
  running: true,
  phase: "write",
  run_id: "run-1",
  sources: [
    { id: "indeed", status: "merged", count: 0 },
    { id: "greenhouse", status: "merged", count: 0 },
  ],
  progress: {
    step_done: 10, step_total: 85, added: 3, listings: 85, by_reason: {},
  },
}, 2410);
assert(state.sourceIn.indeed === 55, "sticky peak indeed while running");
assert(state.nodeDisplay.merge === "10/85", "write step after sticky");

// --- mount + particle deltas ---
const root = makeRoot();
const handle = DP.mount(root, { autoStart: false, demoMode: false, discoveryRunning: true });
assert(handle.getMode() === "live", "starts live");

const simBadge = root.querySelector('[data-dp="sim-badge"]');
assert(simBadge, "sim badge exists");
assert(simBadge.hidden === true, "SIM badge hidden in Live");

// First ingest with zeros → no particles
handle.simulateLiveStatus({
  running: true,
  phase: "scout",
  run_id: "t1",
  sources: [
    { id: "indeed", status: "collecting", count: 0 },
    { id: "greenhouse", status: "pending", count: 0 },
  ],
  progress: { listings: 0, added: 0, by_reason: {} },
}, 100);
let parts = handle.getParticles();
assert(parts.length === 0, "no ambient spawn on zero counts, got " + parts.length);

// Delta +12 indeed → spawn indeed-colored particles
handle.ingestFromStatus({
  discovery: {
    running: true,
    phase: "scout",
    run_id: "t1",
    sources: [
      { id: "indeed", status: "collecting", count: 12 },
      { id: "greenhouse", status: "pending", count: 0 },
    ],
    progress: { listings: 12, added: 0, by_reason: {} },
  },
  openCount: 100,
});
parts = handle.getParticles();
assert(parts.length > 0, "spawned on indeed delta");
assert(parts.every((p) => p.srcId === "indeed"), "all particles from indeed");
const indeedHex = DP.SOURCES.find((s) => s.id === "indeed").hex;
assert(parts.every((p) => p.color === indeedHex), "indeed color");

const st = handle.getState();
assert(st.nodeDisplay.scout === "12" || Number(st.sourceIn.indeed) === 12, "scout/indeed label");

// delta=0 → no additional ambient growth beyond trim/settle
const before = handle.getParticles().length;
handle.ingestFromStatus({
  discovery: {
    running: true,
    phase: "scout",
    run_id: "t1",
    sources: [
      { id: "indeed", status: "collecting", count: 12 },
      { id: "greenhouse", status: "pending", count: 0 },
    ],
    progress: { listings: 12, added: 0, by_reason: {} },
  },
  openCount: 100,
});
const after = handle.getParticles().length;
assert(after <= before + 0, "no spawn when delta=0 (before=" + before + " after=" + after + ")");

// WRITE progress labels with cleared sources
handle.ingestFromStatus({
  discovery: {
    running: true,
    phase: "write",
    run_id: "t1",
    sources: [
      { id: "indeed", status: "merged", count: 0 },
      { id: "greenhouse", status: "merged", count: 0 },
    ],
    progress: {
      step_done: 5,
      step_total: 12,
      added: 2,
      listings: 12,
      by_reason: {},
    },
  },
  openCount: 102,
});
assert(handle.getState().nodeDisplay.merge === "5/12", "live write merge label");

handle.destroy();
console.log(JSON.stringify({
  ok: true,
  merge: state.nodeDisplay.merge,
  stickyIndeed: state.sourceIn.indeed,
  spawned: parts.length,
  indeedHex,
}));
"""
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False) as tmp:
        # argv[1] = pipeline path; script path is the runner itself via -e? Use stdin file.
        pass
    runner = ROOT / "dashboard" / ".tmp_live_particle_test.js"
    runner.write_text(js, encoding="utf-8")
    try:
        proc = subprocess.run(
            ["node", str(runner), str(PIPELINE_JS)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            sys.stderr.write(proc.stdout)
            sys.stderr.write(proc.stderr)
            raise AssertionError(
                f"node live particle test failed (exit {proc.returncode}): {proc.stderr[-2000:]}"
            )
        # Last JSON line
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
        assert lines, f"no JSON result from node test; stdout={proc.stdout!r} stderr={proc.stderr!r}"
        return json.loads(lines[-1])
    finally:
        try:
            runner.unlink()
        except OSError:
            pass


def test_live_ingest_from_status_node() -> None:
    result = _run_node_live_ingest_tests()
    assert result.get("ok") is True
    assert result.get("spawned", 0) > 0


def test_server_listings_enrich_preserves_on_write() -> None:
    sys.path.insert(0, str(ROOT / "dashboard"))
    sys.path.insert(0, str(ROOT / "scripts"))
    import server as srv  # noqa: WPS433

    with srv._discovery_lock:
        srv._discovery_state.update({
            "running": True,
            "phase": "write",
            "progress": {
                **srv._discovery_progress_defaults(),
                "listings": 180,
                "added": 4,
                "step_done": 10,
                "step_total": 180,
            },
            "sources": [
                {"id": "indeed", "enabled": True, "status": "merged", "count": 0},
                {"id": "greenhouse", "enabled": True, "status": "merged", "count": 0},
            ],
        })
        srv._enrich_discovery_progress_from_sources_unlocked()
        prog = srv._discovery_state["progress"]
        assert int(prog.get("listings") or 0) == 180, prog


if __name__ == "__main__":
    test_live_particle_hooks_present()
    test_app_js_forces_live_while_running()
    test_server_does_not_clobber_listings_on_write()
    test_server_listings_enrich_preserves_on_write()
    test_live_ingest_from_status_node()
    print("ok: live particles honest deltas + WRITE metrics")
