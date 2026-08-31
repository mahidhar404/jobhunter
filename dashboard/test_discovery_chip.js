/* Discovery chip: last-run jobs added when idle; live progress.added while running.
   Run: node dashboard/test_discovery_chip.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const appSrc = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");
const htmlSrc = fs.readFileSync(path.join(__dirname, "static", "index.html"), "utf8");

function extractFunction(src, name) {
  const token = `function ${name}(`;
  const start = src.indexOf(token);
  assert.notStrictEqual(start, -1, `${name} missing`);
  const end = src.indexOf("\nfunction ", start + 1);
  return src.slice(start, end === -1 ? src.length : end);
}

const ctx = { console, Number, document: { getElementById: () => null } };
vm.createContext(ctx);
for (const name of ["discoveryLastOutcome", "discoveryRunIncomplete", "discoveryJobsAddedCount"]) {
  vm.runInContext(extractFunction(appSrc, name), ctx);
}

const outcome = ctx.discoveryLastOutcome;
const incomplete = ctx.discoveryRunIncomplete;
const count = ctx.discoveryJobsAddedCount;

assert.strictEqual(count(null), null);
assert.strictEqual(count({ running: false }), null);
assert.strictEqual(count({ running: false, last_outcome: "success", last_jobs_added: 12 }), 12);
assert.strictEqual(count({ running: false, last_outcome: "success", last_jobs_added: 0 }), 0);
assert.strictEqual(count({ running: true, progress: { added: 7 } }), 7);
assert.strictEqual(count({ running: true, progress: {} }), 0);
assert.strictEqual(
  count({ running: true, progress: { added: 3 }, last_jobs_added: 99 }),
  3,
  "running uses live added, not last_jobs_added",
);

// Incomplete run: keep last successful count, ignore partial/failed last_jobs_added.
assert.strictEqual(
  count({
    running: false,
    last_outcome: "interrupted",
    last_jobs_added: 0,
    last_successful_jobs_added: 156,
    resume_available: true,
  }),
  156,
  "incomplete shows last_successful_jobs_added, not 0 from failed run",
);
assert.strictEqual(
  count({
    running: false,
    last_outcome: "partial",
    last_jobs_added: 2,
    last_successful_jobs_added: 40,
  }),
  40,
  "partial run keeps prior successful count",
);
assert.strictEqual(
  count({
    running: false,
    last_outcome: "failed",
    last_jobs_added: 0,
    last_successful_jobs_added: 8,
  }),
  8,
);

// Incomplete with no prior success → em dash (null), not misleading 0.
assert.strictEqual(
  count({ running: false, last_outcome: "interrupted", last_jobs_added: 0 }),
  null,
);
assert.strictEqual(
  count({ running: false, resume_available: true, last_jobs_added: 0 }),
  null,
);

assert.strictEqual(outcome({ last_outcome: "success" }), "success");
assert.strictEqual(outcome({ resume_available: true }), "interrupted");
assert.strictEqual(outcome({ ok: true }), "success");
assert.strictEqual(outcome({ ok: false }), "failed");

assert.strictEqual(incomplete({ running: true, last_outcome: "interrupted" }), false);
assert.strictEqual(incomplete({ last_outcome: "success" }), false);
assert.strictEqual(incomplete({ last_outcome: "interrupted" }), true);
assert.strictEqual(incomplete({ resume_available: true }), true);
assert.strictEqual(incomplete({ ok: false }), true);

assert.match(htmlSrc, /discovery-chip-breathe/);
assert.match(htmlSrc, /mstat\.discovery\.running/);
assert.match(htmlSrc, /mstat\.discovery\.incomplete/);
assert.match(appSrc, /function updateDiscoveryChip\(/);
assert.match(appSrc, /updateDiscoveryChip\(\)/);
assert.match(appSrc, /classList\.toggle\("incomplete"/);

console.log("test_discovery_chip.js: ok");
