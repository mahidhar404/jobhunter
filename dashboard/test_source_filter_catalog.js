/* Source filter + Discover Settings catalog: always full wired list.
   Loading more stamp pages must NOT grow / shrink option rows.
   Dummy jobs only — no applicant PII.
   Run: node dashboard/test_source_filter_catalog.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const snap = fs.readFileSync(path.join(__dirname, "static", "filters_snapshot.js"), "utf8");
const app = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");

function extractFunction(name) {
  const token = `function ${name}(`;
  const start = app.indexOf(token);
  if (start === -1) throw new Error(`missing function ${name}`);
  const brace = app.indexOf("{", start);
  if (brace === -1) throw new Error(`missing body for ${name}`);
  let depth = 0;
  for (let i = brace; i < app.length; i++) {
    const ch = app[i];
    if (ch === "{") depth++;
    else if (ch === "}") {
      depth--;
      if (depth === 0) return app.slice(start, i + 1);
    }
  }
  throw new Error(`unclosed function ${name}`);
}

function catalogIdsFromSnap() {
  const start = snap.indexOf("var DISCOVERY_SOURCE_CATALOG = ");
  assert.ok(start >= 0, "filters_snapshot must declare DISCOVERY_SOURCE_CATALOG");
  const block = snap.slice(start, snap.indexOf("];", start) + 2);
  const ids = [];
  for (const line of block.split(/\r?\n/)) {
    const m = line.match(/"id":\s*"([^"]+)"/);
    if (m) ids.push(m[1]);
  }
  return ids;
}

const EXPECTED_IDS = catalogIdsFromSnap();
assert.ok(EXPECTED_IDS.length >= 25, `catalog length ${EXPECTED_IDS.length} < 25`);
assert.ok(!EXPECTED_IDS.includes("hirist") && !EXPECTED_IDS.includes("cutshort"));

// Static contract: populateSourceFilter must not derive options from jobs.flatMap.
assert.ok(
  !/jobs\.flatMap\s*\(\s*j\s*=>\s*jobSourceNames/.test(extractFunction("populateSourceFilter")),
  "populateSourceFilter must not build options from loaded jobs",
);
assert.ok(
  app.includes("function discoverySourceFilterEntries"),
  "missing discoverySourceFilterEntries helper",
);
assert.ok(
  app.includes("function mergedDiscoverySourceCatalog"),
  "Settings merge helper missing",
);
assert.ok(
  /data-catalog-count="\$\{catalog\.length\}"/.test(app),
  "Settings discover-src-list should stamp catalog length",
);

const documentStub = {
  _sel: null,
  getElementById(id) {
    if (id !== "source-filter") return null;
    if (!this._sel) {
      this._sel = {
        innerHTML: "",
        value: "",
        dataset: {},
        options: [],
        insertAdjacentHTML(_pos, html) {
          this.innerHTML += html;
        },
      };
    }
    return this._sel;
  },
};

const ctx = vm.createContext({
  window: {},
  document: documentStub,
  jobs: [],
  sourceFilter: "",
  escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  },
  jobSourceNames(job) {
    const names = [];
    if (job && job.source) names.push(job.source);
    if (job && Array.isArray(job.source_names)) names.push(...job.source_names);
    return names;
  },
});

vm.runInContext(snap, ctx);
vm.runInContext(
  "var DISCOVERY_SOURCE_CATALOG = Array.isArray(window.DISCOVERY_SOURCE_CATALOG)\n"
  + "  ? window.DISCOVERY_SOURCE_CATALOG\n"
  + "  : (typeof DISCOVERY_SOURCE_CATALOG !== 'undefined' ? DISCOVERY_SOURCE_CATALOG : []);",
  ctx,
);
// Snapshot already set global DISCOVERY_SOURCE_CATALOG via var.
vm.runInContext(
  "DISCOVERY_SOURCE_CATALOG = Array.isArray(DISCOVERY_SOURCE_CATALOG) ? DISCOVERY_SOURCE_CATALOG : [];",
  ctx,
);
vm.runInContext(extractFunction("discoverySourceFilterEntries"), ctx);
vm.runInContext(extractFunction("populateSourceFilter"), ctx);
vm.runInContext(extractFunction("mergedDiscoverySourceCatalog"), ctx);

assert.strictEqual(
  ctx.DISCOVERY_SOURCE_CATALOG.length,
  EXPECTED_IDS.length,
  "runtime catalog length",
);

const entries = ctx.discoverySourceFilterEntries();
assert.strictEqual(entries.length, EXPECTED_IDS.length);
assert.deepStrictEqual([...entries.map((e) => e.id)], EXPECTED_IDS);

function optionValues() {
  const sel = documentStub.getElementById("source-filter");
  const html = sel.innerHTML;
  const vals = [];
  const re = /value="([^"]*)"/g;
  let m;
  while ((m = re.exec(html))) vals.push(m[1]);
  return vals;
}

// Page 1: only two sources present in loaded jobs.
ctx.jobs = [
  { id: "a", source: "linkedin" },
  { id: "b", source: "linkedin" },
  { id: "c", source: "greenhouse" },
];
ctx.populateSourceFilter();
const before = optionValues();
const beforeCount = Number(documentStub.getElementById("source-filter").dataset.catalogCount);
assert.strictEqual(beforeCount, EXPECTED_IDS.length);
assert.strictEqual(before[0], "");
assert.strictEqual(before.length - 1, EXPECTED_IDS.length, "options = All + full catalog");
assert.ok(before.includes("remoteok"), "catalog source present before its jobs load");
assert.ok(before.includes("internshala"), "india catalog source present even with no india jobs");

// Page 2+: many more sources appear on stamps — option list must stay the same length/ids.
ctx.jobs = ctx.jobs.concat([
  { id: "d", source: "remoteok" },
  { id: "e", source: "adzuna_us" },
  { id: "f", source: "teamtailor" },
  { id: "g", source: "expresskaam" },
  { id: "h", source: "internshala" },
  { id: "i", source: "unknown_board_xyz" }, // orphan on job — must not add a catalog row
]);
ctx.populateSourceFilter();
const after = optionValues();
assert.strictEqual(after.length, before.length, "scroll/load-more must not change option count");
assert.deepStrictEqual([...after], [...before], "option values stable across stamp pages");
assert.ok(!after.includes("unknown_board_xyz"), "job-only orphan must not gate/add filter rows");

// Counts annotate labels only.
assert.ok(
  documentStub.getElementById("source-filter").innerHTML.includes("LinkedIn (2)")
    || documentStub.getElementById("source-filter").innerHTML.includes("linkedin"),
  "loaded-job counts may annotate labels",
);

// Settings merge: short disc.sources / empty catalog must not shrink.
const merged = ctx.mergedDiscoverySourceCatalog({
  sources: [{ id: "linkedin", label: "LinkedIn" }],
  source_catalog: [{ id: "linkedin", label: "LinkedIn" }],
});
assert.strictEqual(merged.length, EXPECTED_IDS.length);
assert.deepStrictEqual([...merged.map((r) => r.id)], EXPECTED_IDS);

console.log(`ok: source filter catalog stable at ${EXPECTED_IDS.length} (load-more does not grow list)`);
