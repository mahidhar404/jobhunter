/* Discovery chip: last-run jobs added when idle; live progress.added while running.
   Coverage merge mode shows ON/OFF · +N (open_pulled_today, ET).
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

const ctx = {
  console,
  Number,
  String,
  Array,
  Date,
  Intl,
  Set,
  document: { getElementById: () => null },
  LEGACY_SKIPPED_STATUSES: new Set([
    "skipped_manual",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
  ]),
  OPEN_STATUSES: new Set(["discovered"]),
  STUCK_STATUSES: new Set(["stuck", "blocked_captcha"]),
  READY_STATUSES: new Set(["ready_for_review"]),
  PROGRESS_STATUSES: new Set([
    "tailoring",
    "navigating",
    "filling",
    "resuming",
    "resume_ready",
  ]),
  isNeedsUrlListing(job) {
    if (!job) return false;
    if (job.needs_url === true) return true;
    if (String(job.source || "").toLowerCase() !== "recovered") return false;
    return !(job.apply_url || job.job_url);
  },
  isHiddenUntouchedListing() {
    return false;
  },
};
ctx.queueBucket = function queueBucket(status) {
  if (status === "deleted" || ctx.LEGACY_SKIPPED_STATUSES.has(status)) return "deleted";
  if (ctx.STUCK_STATUSES.has(status)) return "stuck";
  if (ctx.READY_STATUSES.has(status)) return "ready";
  if (ctx.PROGRESS_STATUSES.has(status)) return "progress";
  if (ctx.OPEN_STATUSES.has(status)) return "open";
  if (status === "cancelled") return "open";
  if (status === "applied") return "applied";
  return "open";
};

vm.createContext(ctx);
for (const name of [
  "discoveryLastOutcome",
  "discoveryRunIncomplete",
  "discoveryJobsAddedCount",
  "etCalendarDateKey",
  "jobIngestIso",
  "countOpenPulledToday",
  "formatCoverageChipPrimary",
]) {
  if (name === "discoveryJobsAddedCount") {
    vm.runInContext(extractFunction(appSrc, "discoveryPipelineActive"), ctx);
  }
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

assert.strictEqual(ctx.formatCoverageChipPrimary("ON", 42), "ON · +42");
assert.strictEqual(ctx.formatCoverageChipPrimary("OFF", 0), "OFF · +0");
assert.strictEqual(ctx.formatCoverageChipPrimary("3d", 7), "3d · +7");

const now = new Date("2026-08-17T02:30:00Z");
assert.strictEqual(ctx.etCalendarDateKey(now), "2026-08-16");
assert.strictEqual(
  ctx.countOpenPulledToday(
    [
      { id: "a", status: "discovered", created_at: "2026-08-16T20:00:00Z" },
      { id: "b", status: "cancelled", discovered_at: "2026-08-16T10:00:00-04:00" },
      { id: "c", status: "discovered", created_at: "2026-08-17T01:00:00Z" },
      { id: "d", status: "discovered", created_at: "2026-08-17T06:00:00Z" },
      { id: "e", status: "ready_for_review", created_at: "2026-08-16T18:00:00Z" },
      { id: "f", status: "discovered", created_at: "2026-08-16T18:00:00Z", needs_url: true },
      { id: "g", status: "deleted", created_at: "2026-08-16T18:00:00Z" },
    ],
    now,
  ),
  3,
);

assert.match(htmlSrc, /discovery-chip-breathe/);
assert.match(htmlSrc, /mstat\.discovery\.running/);
assert.match(htmlSrc, /mstat\.discovery\.incomplete/);
assert.match(appSrc, /function updateDiscoveryChip\(/);
assert.match(appSrc, /updateDiscoveryChip\(\)/);
assert.match(appSrc, /classList\.toggle\("incomplete"/);
assert.match(appSrc, /formatCoverageChipPrimary\(/);
assert.match(appSrc, /countOpenPulledToday\(/);

console.log("test_discovery_chip.js: ok");
