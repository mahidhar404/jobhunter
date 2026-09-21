/* Deleted sidebar: reason categories collapse by default; expand shows nested jobs.
   Dummy fixture jobs only — no applicant PII.
   Run: node dashboard/test_deleted_sidebar_collapse.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");
const html = fs.readFileSync(path.join(__dirname, "static", "index.html"), "utf8");

function extractFunction(name) {
  const token = `function ${name}(`;
  const start = src.indexOf(token);
  if (start === -1) throw new Error(`missing function ${name}`);
  const end = src.indexOf("\nfunction ", start + 1);
  return src.slice(start, end === -1 ? src.length : end);
}

// --- Source contracts ---
assert.match(src, /let expandedDeletedReasons = new Set/);
assert.match(src, /function isDeletedReasonExpanded\(/);
assert.match(src, /function toggleDeletedReason\(/);
assert.match(src, /expandedDeletedReasons\.has\(k\)/);
assert.match(src, /aria-expanded="\$\{expanded \? "true" : "false"\}"/);
assert.match(src, /if \(expanded\) \{\s*for \(const job of groupItems\)/);
assert.match(src, /deletedCollapsedIdle/);
assert.match(src, /isDeletedReasonExpanded\(key\)/);
assert.doesNotMatch(
  src.split("list.querySelectorAll(\".job-row.reason-header[data-reason-key]\")")[1]
    .split("\nfunction ")[0],
  /deletedReasonFilter = next/,
);
assert.match(html, /\.job-row\.reason-header \{[\s\S]*?cursor: pointer/);
const reasonCss = html.split(".job-row.reason-header {")[1].split("#queue-pane.deleted-theme")[0];
assert.doesNotMatch(reasonCss, /pointer-events:\s*none/);
assert.match(html, /\.job-row\.reason-header \.expand-icon/);

const LIST_ROW_EST_JOB = 52;
const LIST_ROW_EST_REASON = 48;

const ctx = vm.createContext({
  queue: "deleted",
  sortBy: "date",
  selectedId: null,
  deletedReasonFilter: "",
  expandedDeletedReasons: new Set(),
  deletedReasonCounts: {
    excessive_yoe: 2,
    not_relevant: 1,
  },
  HIDDEN_FROM_DELETED_UI_REASONS: new Set(["management_track", "non_us_location", "stale_listing"]),
  LIST_ROW_EST_JOB,
  LIST_ROW_EST_REASON,
  escapeHtml: (s) => String(s == null ? "" : s),
  escapeAttr: (s) => String(s == null ? "" : s),
  jsStringEscape: (s) => String(s).replace(/\\/g, "\\\\").replace(/'/g, "\\'"),
  deletedReasonGroupKey(j) {
    return String((j && j.deleted_reason) || "");
  },
  deletedReasonGroupLabel(key) {
    return key === "excessive_yoe" ? "Excessive YOE" : key === "not_relevant" ? "Not AI/ML/data" : key;
  },
  deletedReasonGroupSortIndex(key) {
    return key === "excessive_yoe" ? 0 : 1;
  },
  deletedReasonGroupTotal(key) {
    const n = ctx.deletedReasonCounts[key];
    return n == null ? null : Number(n);
  },
  isHiddenFromDeletedUi: () => false,
  sortItems() {},
  renderJobRow(job) {
    return `<div class="job-row" data-id="${job.id}"></div>`;
  },
  isDeletedReasonExpanded(key) {
    const k = key == null ? "" : String(key);
    if (ctx.expandedDeletedReasons.has(k)) return true;
    if (!ctx.deletedReasonFilter) return false;
    if (ctx.deletedReasonFilter === "__none__") return k === "";
    return ctx.deletedReasonFilter === k;
  },
});

vm.runInContext(extractFunction("buildListRowPlan"), ctx);

const fixtures = [
  { id: "d1", status: "deleted", deleted_reason: "excessive_yoe", title: "ML Eng A" },
  { id: "d2", status: "deleted", deleted_reason: "excessive_yoe", title: "ML Eng B" },
  { id: "d3", status: "deleted", deleted_reason: "not_relevant", title: "PM Role" },
];

function test_collapsed_by_default_headers_only() {
  ctx.expandedDeletedReasons = new Set();
  ctx.deletedReasonFilter = "";
  const rows = ctx.buildListRowPlan(fixtures);
  assert.strictEqual(rows.filter((r) => r.kind === "reason").length, 2);
  assert.strictEqual(rows.filter((r) => r.kind === "job").length, 0);
  assert.ok(rows.every((r) => r.html.includes("aria-expanded=\"false\"")));
  assert.ok(rows.every((r) => r.html.includes("▸")));
}

function test_expand_one_category_shows_jobs() {
  ctx.expandedDeletedReasons = new Set(["excessive_yoe"]);
  ctx.deletedReasonFilter = "";
  const rows = ctx.buildListRowPlan(fixtures);
  const jobs = rows.filter((r) => r.kind === "job");
  assert.strictEqual(jobs.length, 2);
  assert.ok(jobs.every((r) => r.jobId === "d1" || r.jobId === "d2"));
  const yoeHeader = rows.find((r) => r.kind === "reason" && r.reasonKey === "excessive_yoe");
  assert.ok(yoeHeader.html.includes("aria-expanded=\"true\""));
  assert.ok(yoeHeader.html.includes("▾"));
  const other = rows.find((r) => r.kind === "reason" && r.reasonKey === "not_relevant");
  assert.ok(other.html.includes("aria-expanded=\"false\""));
}

function test_multi_open() {
  ctx.expandedDeletedReasons = new Set(["excessive_yoe", "not_relevant"]);
  const rows = ctx.buildListRowPlan(fixtures);
  assert.strictEqual(rows.filter((r) => r.kind === "job").length, 3);
}

function test_filter_forces_open_without_mutating_set() {
  ctx.expandedDeletedReasons = new Set();
  ctx.deletedReasonFilter = "not_relevant";
  const rows = ctx.buildListRowPlan(fixtures);
  assert.strictEqual(rows.filter((r) => r.kind === "job").length, 1);
  assert.ok(rows.some((r) => r.jobId === "d3"));
  assert.strictEqual(ctx.expandedDeletedReasons.size, 0);
}

function test_deletedCategoryNeedsMoreFetch_skips_collapsed() {
  const fetchCtx = vm.createContext({
    queue: "deleted",
    deletedReasonFilter: "",
    _queueHasMore: true,
    deletedReasonCounts: { excessive_yoe: 50, not_relevant: 3, repost: 12 },
    jobs: fixtures.slice(0, 1),
    expandedDeletedReasons: new Set(),
    HIDDEN_FROM_DELETED_UI_REASONS: new Set(),
    DELETED_REASON_ORDER: ["excessive_yoe", "not_relevant"],
    isHiddenFromDeletedUi: () => false,
    deletedReasonGroupKey: (j) => j.deleted_reason,
    deletedReasonGroupTotal: (k) => fetchCtx.deletedReasonCounts[k],
    isDeletedReasonExpanded: (k) => fetchCtx.expandedDeletedReasons.has(k),
  });
  vm.runInContext(extractFunction("deletedCategoryNeedsMoreFetch"), fetchCtx);
  const list = { scrollHeight: 100, clientHeight: 400, scrollTop: 0, querySelectorAll: () => [] };
  assert.strictEqual(fetchCtx.deletedCategoryNeedsMoreFetch(list), false);
  fetchCtx.expandedDeletedReasons.add("excessive_yoe");
  assert.strictEqual(fetchCtx.deletedCategoryNeedsMoreFetch(list), true);
  assert.strictEqual(fetchCtx._deletedCategoryFetchKey, "excessive_yoe");
  // Count key outside DELETED_REASON_ORDER (repost) must still be fetched.
  fetchCtx.expandedDeletedReasons = new Set(["repost"]);
  assert.strictEqual(fetchCtx.deletedCategoryNeedsMoreFetch(list), true);
  assert.strictEqual(fetchCtx._deletedCategoryFetchKey, "repost");
  // Empty key is the No reason group. A truthy focus check must not skip it.
  fetchCtx.deletedReasonCounts[""] = 495;
  fetchCtx.deletedCategoryFocus = "";
  fetchCtx.expandedDeletedReasons = new Set([""]);
  assert.strictEqual(fetchCtx.deletedCategoryNeedsMoreFetch(list), true);
  assert.strictEqual(fetchCtx._deletedCategoryFetchKey, "");
}

function test_expand_empty_category_shows_placeholder() {
  ctx.expandedDeletedReasons = new Set(["repost"]);
  ctx.deletedReasonCounts = { excessive_yoe: 2, not_relevant: 1, repost: 454 };
  ctx.deletedReasonGroupTotal = (key) => {
    const n = ctx.deletedReasonCounts[key];
    return n == null ? null : Number(n);
  };
  ctx.deletedReasonGroupLabel = (key) => (key === "repost" ? "Repost" : key);
  ctx.deletedCategoryPending = "repost";
  const rows = ctx.buildListRowPlan(fixtures);
  const jobs = rows.filter((r) => r.kind === "job" && r.job && r.job.deleted_reason === "repost");
  assert.strictEqual(jobs.length, 0);
  const more = rows.find((r) => r.kind === "reason-more" && r.reasonKey === "repost");
  assert.ok(more, "empty category with a count must not expand to nothing");
  assert.match(more.html, /Loading Repost/);
  assert.match(more.html, /data-reason-more="repost"/);
  ctx.deletedCategoryPending = "";
  const idle = ctx.buildListRowPlan(fixtures).find(
    (r) => r.kind === "reason-more" && r.reasonKey === "repost",
  );
  assert.match(idle.html, /Couldn't load Repost/);
  assert.doesNotMatch(idle.html, /Loading Repost/);
}

test_collapsed_by_default_headers_only();
test_expand_one_category_shows_jobs();
test_multi_open();
test_filter_forces_open_without_mutating_set();
test_deletedCategoryNeedsMoreFetch_skips_collapsed();
test_expand_empty_category_shows_placeholder();
console.log("OK test_deleted_sidebar_collapse");
