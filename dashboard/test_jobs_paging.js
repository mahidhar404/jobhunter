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
assert.ok(src.includes("jobsListTotal"));
assert.ok(src.includes("listFilterMatchTotal"));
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

assert.ok(src.includes("listFiltersNarrowBeyondTabDefault"));
assert.ok(src.includes("todayPresetActive"));

const matchCtx = vm.createContext({
  queue: "open",
  _queueHasMore: true,
  _jobsPagesComplete: false,
  jobsListTotal: 450,
  jobsListCounts: { open: 450, applied: 32 },
  visibleJobs: () => Array.from({ length: 80 }, (_, i) => ({ id: `p${i}` })),
  // Open tab default only (Region=US) — chip uses API total, not page size.
  searchText: "",
  sourceFilter: "",
  workModeFilter: "",
  yoeFilter: "",
  dateFilter: "",
  salaryFilter: "",
  applyFilter: "",
  extrasFilter: "",
  postedAccuracyFilter: "",
  flagsFilter: "",
  deletedReasonFilter: "",
  regionFilter: "us",
  filterFamilyForQueue: (q) => (q === "applied" ? "applied" : "open"),
  defaultFilterStateForFamily: (fam) => (fam === "open" ? { region: "us" } : {}),
});
vm.runInContext(
  extractFunction("filtersToggleChrome") + "\n" + extractFunction("filtersToggleLabel"),
  matchCtx,
);
vm.runInContext(extractFunction("listFiltersNarrowBeyondTabDefault"), matchCtx);
vm.runInContext(extractFunction("listFilterMatchTotal"), matchCtx);
assert.strictEqual(matchCtx.listFiltersNarrowBeyondTabDefault(), false);
assert.strictEqual(matchCtx.listFilterMatchTotal(80), 450, "paged Open must use API total, not page size");
assert.strictEqual(
  matchCtx.filtersToggleLabel(1, matchCtx.listFilterMatchTotal(80)),
  "1 filter · 450 jobs",
);
assert.strictEqual(matchCtx.filtersToggleLabel(2, 450), "2 filters · 450 jobs");
assert.strictEqual(matchCtx.filtersToggleLabel(1, 1), "1 filter · 1 job");
assert.strictEqual(matchCtx.filtersToggleLabel(0, 740), "FILTERS · 740 jobs");
assert.strictEqual(matchCtx.filtersToggleChrome(1, 450).badge, "");
assert.strictEqual(matchCtx.filtersToggleChrome(0, 740).badge, "");
// Mode=Remote: chip must use filtered API total (stable), never loaded visible count.
matchCtx.workModeFilter = "remote";
matchCtx.jobsListTotal = 240;
matchCtx.jobsListCounts = { open: 3828, applied: 32 };
assert.strictEqual(matchCtx.listFiltersNarrowBeyondTabDefault(), true);
assert.strictEqual(
  matchCtx.listFilterMatchTotal(5),
  240,
  "Remote+US must use filtered API total, not visibleJobs (5)",
);
assert.strictEqual(
  matchCtx.listFilterMatchTotal(80),
  240,
  "FILTERS match must stay fixed when more rows load (scroll)",
);
matchCtx.workModeFilter = "";
matchCtx.jobsListTotal = 3828;
assert.strictEqual(matchCtx.listFilterMatchTotal(80), 3828, "Open default uses API total");
matchCtx.jobsListTotal = null;
matchCtx.jobsListCounts = { open: 450, applied: 32 };
assert.strictEqual(matchCtx.listFilterMatchTotal(80), 450, "paged fallback is store-wide counts[queue]");
matchCtx.queue = "applied";
matchCtx.regionFilter = "";  // Applied family default is All regions
assert.strictEqual(matchCtx.listFilterMatchTotal(80), 32);

assert.ok(
  src.includes('q.set("mode"') || src.includes("q.set('mode'") || src.includes('setIf("mode"'),
  "jobsListUrl must send mode filter to /api/jobs",
);
assert.ok(src.includes("refetchJobsForListFilters"), "filter changes must refetch list total");
assert.ok(src.includes("jobsByQueue"));
assert.ok(src.includes("rememberQueueJobs"));
assert.ok(src.includes("POLL_JOBS_TIMEOUT_MS"));
assert.ok(!src.includes("POLL_JOBS_TIMEOUT_MS_IDLE = 90000"));

const filterCountCtx = vm.createContext({
  searchText: "",
  sourceFilter: "",
  groupBy: "none",
  sortBy: "pulled",
  workModeFilter: "",
  yoeFilter: "",
  dateFilter: "",
  salaryFilter: "",
  applyFilter: "",
  extrasFilter: "",
  postedAccuracyFilter: "",
  flagsFilter: "",
  deletedReasonFilter: "",
  regionFilter: "us",
  queue: "open",
  filterFamilyForQueue: (q) => (q === "applied" ? "applied" : "open"),
  defaultFilterStateForFamily: (fam) => (fam === "open" ? { region: "us" } : {}),
});
vm.runInContext(extractFunction("activeFilterCount"), filterCountCtx);
assert.strictEqual(
  filterCountCtx.activeFilterCount(),
  0,
  "default Open Region=US is not an extra FILTERS chip",
);
filterCountCtx.regionFilter = "india";
assert.strictEqual(filterCountCtx.activeFilterCount(), 1);

const countsCtx = vm.createContext({
  jobsListCounts: null,
  jobsListTotal: null,
  renderStats: () => {},
  JOBS_LIST_COUNT_KEYS: [
    "open",
    "ready",
    "stuck",
    "progress",
    "applied",
    "deleted",
  ],
});
vm.runInContext(extractFunction("mergeJobsListCounts"), countsCtx);
vm.runInContext(extractFunction("applyJobsListCounts"), countsCtx);
countsCtx.applyJobsListCounts({ counts: { open: 450, applied: 32 }, total: 450 });
assert.strictEqual(countsCtx.jobsListTotal, 450);
assert.strictEqual(countsCtx.jobsListCounts.open, 450);
countsCtx.applyJobsListCounts({ unchanged: true, jobs: [] });
assert.strictEqual(countsCtx.jobsListTotal, 450, "unchanged poll must keep queue total");
countsCtx.jobsListCounts = { open: 450, applied: 32, deleted: 10 };
vm.runInContext(extractFunction("mergeJobsListCounts"), countsCtx);
countsCtx.mergeJobsListCounts({ open: 0, applied: 0, ready: 1, stuck: 0, progress: 0, deleted: 0 });
assert.strictEqual(countsCtx.jobsListCounts.open, 450, "zeros must not clobber warm open");
assert.strictEqual(countsCtx.jobsListCounts.applied, 32, "zeros must not clobber warm applied");
assert.strictEqual(countsCtx.jobsListCounts.ready, 1, "new non-zero ready still lands");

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
