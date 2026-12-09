/* Sidebar snappiness: stamp-only rows, virtual window, neighbor JD prefetch.
   Dummy fixture ids only — no applicant PII.
   Run: node dashboard/test_list_snappy.js */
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

function constInt(name) {
  const line = src.split("\n").find((ln) => ln.includes(`const ${name}`));
  assert.ok(line, `${name} missing`);
  const n = Number(String(line.split("=")[1]).replace(/[^0-9]/g, ""));
  assert.ok(Number.isFinite(n), `${name} not an int`);
  return n;
}

const LIST_ROW_EST_JOB = constInt("LIST_ROW_EST_JOB");
const LIST_VIRTUAL_OVERSCAN = constInt("LIST_VIRTUAL_OVERSCAN");
const LIST_VIRTUAL_THRESHOLD = constInt("LIST_VIRTUAL_THRESHOLD");
const JD_PREFETCH_AHEAD = constInt("JD_PREFETCH_AHEAD");
const JD_PREFETCH_BEHIND = constInt("JD_PREFETCH_BEHIND");
const JD_PREFETCH_MAX = constInt("JD_PREFETCH_MAX");
const JOBS_PAGE_SIZE = constInt("JOBS_PAGE_SIZE");

assert.ok(JOBS_PAGE_SIZE >= 50 && JOBS_PAGE_SIZE <= 100);
assert.ok(LIST_VIRTUAL_THRESHOLD <= JOBS_PAGE_SIZE, "virtualize by the first extra page");
assert.strictEqual(JD_PREFETCH_AHEAD, 1);
assert.strictEqual(JD_PREFETCH_BEHIND, 0);
assert.ok(JD_PREFETCH_MAX <= 2, `prefetch cap ${JD_PREFETCH_MAX} too wide`);
assert.ok(src.includes("listWindowJobIds("));
assert.ok(src.includes("paintVirtualListIfNeeded("));
assert.ok(src.includes("jdNeighborIds("));
assert.match(src, /kind:\s*"job"/);
assert.match(src, /jobId:\s*job && job\.id/);
assert.doesNotMatch(
  src.slice(src.indexOf("const pushJob"), src.indexOf("function listVirtualWindow")),
  /html:\s*renderJobRow/,
);
assert.match(
  src.slice(src.indexOf("async function warmJdCacheForVisible"), src.indexOf("function prefetchJdNeighbors")),
  /Do not prefetch the viewport/,
);
assert.doesNotMatch(
  src.slice(src.indexOf("async function warmJdCacheForVisible"), src.indexOf("function prefetchJdNeighbors")),
  /listWindowJobIds\(/,
);
assert.match(
  src.slice(src.indexOf("function bindJobListScroll"), src.indexOf("function queueListStillLoading")),
  /scheduleJdCacheWarm\(\)/,
);
assert.match(
  src.slice(src.indexOf("async function fetchMoreQueueJobs"), src.indexOf("function filteredListStillShortOfTotal")),
  /renderList\(\)/,
);

const ctx = vm.createContext({
  LIST_ROW_EST_JOB,
  LIST_VIRTUAL_OVERSCAN,
  LIST_VIRTUAL_THRESHOLD,
  JD_PREFETCH_AHEAD,
  JD_PREFETCH_BEHIND,
  renderJobRow(job, opts = {}) {
    const nested = opts.nested ? " nested" : "";
    return `<div class="job-row${nested}" data-id="${job.id}"></div>`;
  },
});

for (const name of [
  "listVirtualWindow",
  "listVirtualWindowKey",
  "rowPlanHtml",
  "listWindowJobIds",
  "jdNeighborIds",
]) {
  vm.runInContext(extractFunction(name), ctx);
}

function jobRows(n) {
  return Array.from({ length: n }, (_, i) => ({
    kind: "job",
    est: LIST_ROW_EST_JOB,
    jobId: `j${i}`,
    job: { id: `j${i}`, title: `Role ${i}` },
    opts: {},
  }));
}

function test_virtual_window_does_not_cover_all_rows() {
  const rows = jobRows(400);
  const win = ctx.listVirtualWindow(rows, 0, 480);
  assert.ok(win.endIdx < 80, `top window too wide: ${win.endIdx}`);
  assert.strictEqual(win.startIdx, 0);
  assert.ok(win.bottomPad > 0);
  const mid = ctx.listVirtualWindow(rows, 2000, 480);
  assert.ok(mid.startIdx > 0);
  assert.ok(mid.endIdx < 400);
  assert.ok(mid.endIdx - mid.startIdx < 50);
}

function test_small_scroll_keeps_same_window_key() {
  const rows = jobRows(400);
  const a = ctx.listVirtualWindow(rows, 520, 480);
  const b = ctx.listVirtualWindow(rows, 530, 480);
  assert.strictEqual(
    ctx.listVirtualWindowKey(a, rows.length),
    ctx.listVirtualWindowKey(b, rows.length),
  );
}

function test_window_job_ids_include_lookahead() {
  const rows = jobRows(200);
  const ids = ctx.listWindowJobIds(rows, 0, 480, 8, 2);
  assert.ok(ids.includes("j0"));
  assert.ok(ids.length >= 8);
  assert.ok(ids.length < 80, `idle prefetch too wide: ${ids.length}`);
  const last = ids[ids.length - 1];
  const lastN = Number(String(last).slice(1));
  const vis = ctx.listVirtualWindow(rows, 0, 480);
  assert.ok(lastN >= vis.endIdx - 1);
  assert.ok(lastN < vis.endIdx + 8);
}

function test_neighbor_prefetch_policy() {
  const ordered = Array.from({ length: 20 }, (_, i) => `j${i}`);
  const ids = Array.from(ctx.jdNeighborIds("j5", ordered));
  assert.strictEqual(ids.join(","), "j6");
  assert.strictEqual(ids.length, JD_PREFETCH_BEHIND + JD_PREFETCH_AHEAD);
  assert.strictEqual(Array.from(ctx.jdNeighborIds("missing", ordered)).join(","), "");
}

function test_lazy_row_html_only_on_paint() {
  const row = jobRows(1)[0];
  assert.strictEqual(row.html, undefined);
  const html = ctx.rowPlanHtml(row);
  assert.match(html, /data-id="j0"/);
  assert.strictEqual(row.html, html);
  assert.strictEqual(ctx.rowPlanHtml(row), html);
}

test_virtual_window_does_not_cover_all_rows();
test_small_scroll_keeps_same_window_key();
test_window_job_ids_include_lookahead();
test_neighbor_prefetch_policy();
test_lazy_row_html_only_on_paint();
console.log("OK test_list_snappy");
