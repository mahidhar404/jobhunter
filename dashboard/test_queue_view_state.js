/* Per-bucket sidebar view: selection, scrollTop, expanded groups survive tab switch.
   Dummy fixture jobs only — no applicant PII.
   Run: node dashboard/test_queue_view_state.js */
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

// Source-level wiring: setQueue must save/restore, not only clear selection.
assert.match(src, /queueViewStateByQueue/);
assert.match(src, /function saveQueueViewState\(/);
assert.match(src, /function applyQueueViewState\(/);
assert.match(src, /function restoreJobListScrollTop\(/);
const setQueueBody = src.split("function setQueue(next)")[1].split("\nfunction ")[0];
assert.match(setQueueBody, /saveQueueViewState\(queue\)/);
assert.match(setQueueBody, /applyQueueViewState\(next\)/);
assert.match(setQueueBody, /restoreJobListScrollTop/);
assert.match(setQueueBody, /swapQueueFilterState/);
assert.match(setQueueBody, /rememberQueueJobs\(queue\)/);
assert.match(setQueueBody, /restoreQueueJobs\(next\)/);
assert.match(src, /function rememberQueueJobs\(/);
assert.match(src, /function restoreQueueJobs\(/);
assert.match(src, /const jobsByQueue/);
assert.doesNotMatch(setQueueBody, /invalidateJobsListCache\(\)/);
assert.doesNotMatch(setQueueBody, /jobs = \[\]/);
// Discovery chip must still go through setMainView, not setQueue.
const bindOps = src.split("function bindOpsChrome()")[1].split("\nfunction ")[0];
assert.match(bindOps, /data-main-view"\) === "discovery"/);
assert.match(bindOps, /setMainView\("discovery"\)/);

const listEl = { scrollTop: 0, id: "job-list" };
const ctx = vm.createContext({
  selectedId: null,
  activityEvents: [],
  expandedGroups: new Set(),
  expandedDeletedReasons: new Set(),
  queueViewStateByQueue: Object.create(null),
  jobs: [
    { id: "open-1", status: "discovered", company: "Fixture Open Co" },
    { id: "applied-1", status: "applied", company: "Fixture Applied Co" },
    { id: "progress-1", status: "filling", company: "Fixture Progress Co" },
  ],
  queue: "open",
  document: {
    getElementById: (id) => (id === "job-list" ? listEl : null),
  },
  Object,
  Set,
  Array,
  Number,
  String,
  requestAnimationFrame: (fn) => fn(),
  setTimeout: (fn) => fn(),
  synthesizeTimelineFromJob: (job) => (job ? [{ id: `tl-${job.id}` }] : []),
  jobMatchesQueue(j) {
    const b = ({ discovered: "open", applied: "applied", filling: "progress" })[j.status];
    return b === ctx.queue;
  },
});

vm.runInContext(
  [
    extractFunction("saveQueueViewState"),
    extractFunction("applyQueueViewState"),
    extractFunction("restoreJobListScrollTop"),
  ].join("\n"),
  ctx,
);

function test_round_trip_selection_scroll_groups() {
  ctx.queue = "open";
  ctx.selectedId = "open-1";
  ctx.expandedGroups = new Set(["fixture-open-co"]);
  listEl.scrollTop = 420;
  ctx.saveQueueViewState("open");

  // Leave for Applied: clear like a first visit would.
  ctx.queue = "applied";
  ctx.selectedId = null;
  ctx.expandedGroups = new Set();
  listEl.scrollTop = 0;

  ctx.queue = "open";
  const scroll = ctx.applyQueueViewState("open");
  assert.strictEqual(scroll, 420);
  assert.strictEqual(ctx.selectedId, "open-1");
  assert.ok(ctx.expandedGroups.has("fixture-open-co"));
  assert.deepStrictEqual(ctx.activityEvents, [{ id: "tl-open-1" }]);

  ctx.restoreJobListScrollTop(scroll);
  assert.strictEqual(listEl.scrollTop, 420);
}

function test_stale_selection_cleared_when_job_left_bucket() {
  ctx.queue = "open";
  ctx.selectedId = "open-1";
  ctx.expandedGroups = new Set(["keep-me"]);
  listEl.scrollTop = 10;
  ctx.saveQueueViewState("open");

  // Job moved out of Open (e.g. now applied) — restore must drop selection
  // but still restore scroll + expanded groups.
  ctx.jobs = [
    { id: "open-1", status: "applied", company: "Fixture Open Co" },
    { id: "applied-1", status: "applied", company: "Fixture Applied Co" },
  ];
  ctx.selectedId = null;
  ctx.expandedGroups = new Set();
  const scroll = ctx.applyQueueViewState("open");
  assert.strictEqual(scroll, 10);
  assert.strictEqual(ctx.selectedId, null);
  assert.ok(ctx.expandedGroups.has("keep-me"));
}

function test_per_bucket_isolation() {
  ctx.jobs = [
    { id: "open-1", status: "discovered", company: "Fixture Open Co" },
    { id: "applied-1", status: "applied", company: "Fixture Applied Co" },
  ];
  ctx.queue = "open";
  ctx.selectedId = "open-1";
  ctx.expandedGroups = new Set(["open-group"]);
  listEl.scrollTop = 100;
  ctx.saveQueueViewState("open");

  ctx.queue = "applied";
  ctx.selectedId = "applied-1";
  ctx.expandedGroups = new Set(["applied-group"]);
  listEl.scrollTop = 250;
  ctx.saveQueueViewState("applied");

  ctx.queue = "open";
  ctx.applyQueueViewState("open");
  assert.strictEqual(ctx.selectedId, "open-1");
  assert.ok(ctx.expandedGroups.has("open-group"));
  assert.ok(!ctx.expandedGroups.has("applied-group"));

  ctx.queue = "applied";
  const appliedScroll = ctx.applyQueueViewState("applied");
  assert.strictEqual(appliedScroll, 250);
  assert.strictEqual(ctx.selectedId, "applied-1");
  assert.ok(ctx.expandedGroups.has("applied-group"));
}

test_round_trip_selection_scroll_groups();
test_stale_selection_cleared_when_job_left_bucket();
test_per_bucket_isolation();

function test_last_good_jobs_by_queue() {
  const memCtx = vm.createContext({
    jobsByQueue: Object.create(null),
    jobs: [{ id: "open-1", status: "discovered" }],
    lastJobsEtag: '"etag-open"',
    lastJobsRevision: 9,
    jobsListTotal: 450,
    _queueHasMore: true,
    _jobsPagesComplete: false,
    lastJobsJSON: "[open]",
    fillHoldActive: false,
    jobsListCounts: { open: 450 },
    deletedReasonCounts: null,
    Object,
    Array,
    Number,
  });
  vm.runInContext(
    [extractFunction("rememberQueueJobs"), extractFunction("restoreQueueJobs")].join("\n"),
    memCtx,
  );
  memCtx.rememberQueueJobs("open");
  memCtx.jobs = [{ id: "applied-1", status: "applied" }];
  memCtx.jobsListTotal = 32;
  memCtx.lastJobsEtag = '"etag-applied"';
  memCtx.restoreQueueJobs("open");
  assert.strictEqual(memCtx.jobs[0].id, "open-1");
  assert.strictEqual(memCtx.jobsListTotal, 450, "tab switch must keep last-good total");
  assert.strictEqual(memCtx.lastJobsEtag, '"etag-open"');
}

test_last_good_jobs_by_queue();

function test_deleted_reason_expand_round_trip() {
  ctx.jobs = [
    { id: "del-1", status: "deleted", company: "Fixture Deleted Co", deleted_reason: "excessive_yoe" },
  ];
  ctx.jobMatchesQueue = (j) => j.status === "deleted" && ctx.queue === "deleted";
  ctx.queue = "deleted";
  ctx.selectedId = "del-1";
  ctx.expandedGroups = new Set();
  ctx.expandedDeletedReasons = new Set(["excessive_yoe"]);
  listEl.scrollTop = 88;
  ctx.saveQueueViewState("deleted");

  ctx.queue = "open";
  ctx.selectedId = null;
  ctx.expandedDeletedReasons = new Set();
  listEl.scrollTop = 0;

  ctx.queue = "deleted";
  const scroll = ctx.applyQueueViewState("deleted");
  assert.strictEqual(scroll, 88);
  assert.strictEqual(ctx.selectedId, "del-1");
  assert.ok(ctx.expandedDeletedReasons.has("excessive_yoe"));
}

test_deleted_reason_expand_round_trip();
console.log("OK test_queue_view_state");
