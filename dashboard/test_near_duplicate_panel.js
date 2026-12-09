/* Dupes tab near-duplicate UI (node dashboard/test_near_duplicate_panel.js). */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const appSrc = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");
const htmlSrc = fs.readFileSync(path.join(__dirname, "static", "index.html"), "utf8");

function extractFunction(name) {
  const token = `function ${name}(`;
  const start = appSrc.indexOf(token);
  assert.notStrictEqual(start, -1, `${name} missing`);
  let depth = 0;
  let i = start;
  while (i < appSrc.length) {
    const ch = appSrc[i];
    if (ch === "{") depth += 1;
    else if (ch === "}") {
      depth -= 1;
      if (depth === 0) return appSrc.slice(start, i + 1);
    }
    i += 1;
  }
  throw new Error(`unclosed ${name}`);
}

function makeEl() {
  const classes = new Set();
  return {
    textContent: "",
    title: "",
    hidden: false,
    innerHTML: "",
    classList: {
      toggle(name, on) {
        if (on) classes.add(name);
        else classes.delete(name);
      },
      contains(name) {
        return classes.has(name);
      },
    },
  };
}

const dupesChip = makeEl();
dupesChip.getAttribute = () => "dupes";
const elements = { "stat-dupes": makeEl() };

const ctx = vm.createContext({
  console,
  Number,
  String,
  Array,
  Object,
  Math,
  Set,
  queue: "dupes",
  selectedId: null,
  expandedGroups: new Set(),
  jobs: [
    { id: "dup-1", company: "Acme", title: "Data Engineer", status: "discovered", source: "linkedin" },
    { id: "dup-2", company: "ACME Inc", title: "Data Engineer", status: "discovered", source: "dice" },
  ],
  nearDuplicateOpen: null,
  document: {
    getElementById(id) {
      return elements[id] || null;
    },
    querySelector(sel) {
      if (sel === '#mission-stats .mstat[data-queue="dupes"]') return dupesChip;
      return null;
    },
  },
});

const stubs = {
  queueBucket: (s) => (s === "discovered" ? "open" : s),
  isNeedsUrlListing: () => false,
  jobMatchesListFilters: () => true,
  companyKey: (j) => String((j && j.company) || "").toLowerCase(),
};

for (const [name, fn] of Object.entries(stubs)) {
  ctx[name] = fn;
}

const fns = [
  "escapeHtml",
  "normalizeNearDuplicateSummary",
  "renderDupesQueueChip",
  "dupeGroupStorageKey",
  "jobInNearDupGroup",
  "visibleDupesJobs",
];
for (const name of fns) {
  vm.runInContext(extractFunction(name), ctx);
}

const normalized = ctx.normalizeNearDuplicateSummary({
  groups_total: 1,
  jobs_total: 2,
  groups: [{
    company: "Acme",
    title: "Data Engineer",
    company_key: "acme",
    title_key: "data engineer",
    count: 2,
    confidence: "similar_title",
    job_ids: ["dup-1", "dup-2"],
    members: [],
  }],
});
assert.strictEqual(normalized.groups[0].confidence, "similar_title");

ctx.nearDuplicateOpen = {
  groups_total: 1,
  jobs_total: 2,
  groups: normalized.groups,
};
const vis = ctx.visibleDupesJobs();
assert.strictEqual(vis.length, 2);

ctx.renderDupesQueueChip();
assert.strictEqual(elements["stat-dupes"].textContent, "1");

assert.doesNotMatch(htmlSrc, /id="near-duplicate-panel"/);
assert.doesNotMatch(htmlSrc, /id="stat-near-dup-chip"/);
assert.match(htmlSrc, /data-queue="dupes"/);
assert.doesNotMatch(appSrc, /buildDupesListHtml/);
assert.doesNotMatch(appSrc, /renderNearDuplicateUi/);


assert.strictEqual(typeof ctx.nearDupScanPending, "undefined");
const pendingFns = ["nearDupScanPending"];
for (const name of pendingFns) {
  if (appSrc.includes(`function ${name}(`)) {
    vm.runInContext(extractFunction(name), ctx);
  }
}
ctx.nearDuplicateOpen = { groups_total: 0, jobs_total: 0, pending: true, groups: [] };
ctx._pollEverSucceeded = true;
assert.strictEqual(ctx.nearDupScanPending(), true);
ctx.nearDuplicateOpen = { groups_total: 1, jobs_total: 2, pending: false, groups: [{ company: "A", title: "B", count: 2, company_key: "a", title_key: "b", confidence: "same_apply_url", job_ids: ["x", "y"] }] };
assert.strictEqual(ctx.normalizeNearDuplicateSummary(ctx.nearDuplicateOpen).pending, false);

console.log("OK test_near_duplicate_panel.js");
