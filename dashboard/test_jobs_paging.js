/* Per-tab /api/jobs paging + aggregate sidebar counts.
   Run: node dashboard/test_jobs_paging.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");

function extractFunction(name) {
  const token = `function ${name}(`;
  const start = src.indexOf(token);
  if (start === -1) throw new Error(`missing function ${name}`);
  const end = src.indexOf("\nfunction ", start + 1);
  return src.slice(start, end === -1 ? src.length : end);
}

const sizeLine = src.split("\n").find((line) => line.includes("const JOBS_PAGE_SIZE"));
assert.ok(sizeLine, "JOBS_PAGE_SIZE missing");
const pageSize = Number(sizeLine.split("=")[1].replace(/[^0-9]/g, ""));
assert.ok(pageSize >= 50 && pageSize <= 100, `page size ${pageSize} not 50-100`);
assert.ok(src.includes('q.set("queue"') || src.includes("q.set('queue'"));
assert.ok(!src.includes("function fetchRemainingJobPages"));
assert.ok(src.includes("jobsListCounts"));
assert.ok(src.includes("fetchMoreQueueJobs") || src.includes("maybeFetchMoreQueue"));

const ctx = vm.createContext({
  jobs: [
    { id: "o1", status: "discovered" },
    { id: "o2", status: "discovered" },
  ],
  jobsListCounts: { open: 450, applied: 32, ready: 1, stuck: 0, progress: 0, deleted: 10 },
  TEMP_APPLIED_COUNT_OVERRIDE: null,
  LEGACY_SKIPPED_STATUSES: new Set(["skipped_manual"]),
  STUCK_STATUSES: new Set(["stuck", "blocked_captcha"]),
  READY_STATUSES: new Set(["ready_for_review"]),
  PROGRESS_STATUSES: new Set(["filling"]),
  OPEN_STATUSES: new Set(["discovered"]),
  isHiddenUntouchedListing: () => false,
  isNeedsUrlListing: () => false,
  jobMatchesListFiltersForFamily: () => true,
  filterFamilyForBucket: (bucket) => bucket,
  queueBucket: (status) => {
    if (status === "applied") return "applied";
    if (status === "ready_for_review") return "ready";
    if (status === "discovered") return "open";
    return "open";
  },
});

ctx.filterStateActivity = () => 1; // Open default Region=US (and any other filter)
ctx.jobMatchesListFiltersForFamily = () => true;
vm.runInContext(extractFunction("countBucket"), ctx);
assert.strictEqual(ctx.countBucket("applied", true), 32);
assert.strictEqual(ctx.countBucket("open", true), 450);
assert.strictEqual(ctx.countBucket("ready", true), 1);
assert.ok(ctx.jobs.length < 80, "fixture page must be smaller than store-wide Open");
ctx.jobsListCounts = null;
assert.strictEqual(ctx.countBucket("applied", false), 0);
ctx.jobs.push({ id: "a1", status: "applied" });
assert.strictEqual(ctx.countBucket("applied", false), 1);

const mergeCtx = vm.createContext({
  jobs: [
    { id: "a1", status: "applied", company: "Old" },
    { id: "keep", status: "applied", company: "Keep" },
  ],
  mergeJobsPreservingListTags: (rows) => rows,
});
vm.runInContext(extractFunction("applyJobsPage"), mergeCtx);
mergeCtx.applyJobsPage(
  [{ id: "a1", status: "applied", company: "New" }],
  { reset: false },
);
assert.strictEqual(mergeCtx.jobs.length, 2);
assert.ok(mergeCtx.jobs.some((j) => j.id === "keep"));
assert.strictEqual(mergeCtx.jobs.find((j) => j.id === "a1").company, "New");

console.log("ok test_jobs_paging");
