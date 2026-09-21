/* Inclusive list filters: missing metrics and ~approx values pass for
   YOE / pay / date / region / source; work-mode is categorical (Remote
   keeps Remote/~Remote only). Explicit mismatches still fail.
   Dummy jobs only — no applicant PII.
   Run: node dashboard/test_list_filters_inclusive.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { jobPostedDisplay } = require("./static/job_sort.js");

const src = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");
const html = fs.readFileSync(path.join(__dirname, "static", "index.html"), "utf8");

function extractFunction(name) {
  const token = `function ${name}(`;
  const start = src.indexOf(token);
  if (start === -1) return "";
  const end = src.indexOf("\nfunction ", start + 1);
  return src.slice(start, end === -1 ? src.length : end);
}

const NOW = Date.parse("2026-08-18T12:00:00Z");
const DAY = 86400000;

const ctx = vm.createContext({
  jobPostedDisplay,
  URL,
  Date: class extends Date {
    static now() {
      return NOW;
    }
  },
  jdCache: new Map(),
  queue: "open",
  workModeFilter: "",
  yoeFilter: "",
  dateFilter: "",
  postedAccuracyFilter: "",
  salaryFilter: "",
  applyFilter: "",
  flagsFilter: "",
  extrasFilter: "",
  deletedReasonFilter: "",
  sourceFilter: "",
  regionFilter: "",
  LEGACY_SKIPPED_STATUSES: new Set(["skipped_manual", "skipped_easy_apply"]),
  jobWorkModeDisplay(j) {
    return j._mode || { mode: "unknown", approx: false };
  },
  jobMinYoeDisplay(j) {
    return j._yoe || { n: null, approx: false };
  },
  jobSalaryDisplay(j) {
    return j._sal || { min: null, max: null, approx: false };
  },
  jobSourceNames(j) {
    const n = j.source || "";
    return n ? [n] : [];
  },
  applicationHref(j) {
    return j.apply_url || "";
  },
  isAggregatorHost(url) {
    return /linkedin\.com|indeed\.com/.test(String(url || ""));
  },
  isEasyApplyJob(j) {
    return !!(j && j.easy_apply);
  },
  applyUrlNeedsResolution(j) {
    if (!j || ctx.isEasyApplyJob(j)) return false;
    const href = ctx.applicationHref(j);
    return !!(href && ctx.isAggregatorHost(href) && !j.apply_url_resolution);
  },
  isNeedsUrlListing(j) {
    return !!(j && j.needs_url);
  },
  isStaleListing(j) {
    const posted = ctx.jobPostedDisplay(j);
    if (posted.time == null || posted.approx) return false;
    return (NOW - posted.time) / DAY > 10;
  },
  deletedReasonCodes(j) {
    const raw = j && j.deleted_reason;
    if (!raw) return [];
    return String(raw).split(",").map(s => s.trim()).filter(Boolean);
  },
  deletedReasonGroupLabel(key) {
    return key || "No reason";
  },
  deletedReasonGroupSortIndex() {
    return 0;
  },
  regionForLocation(loc) {
    const s = String(loc || "").toLowerCase();
    if (s.includes("india") || s.includes("bangalore")) return "india";
    if (s.includes("new york") || s.includes("ny") || s === "nyc") return "us";
    return "unknown";
  },
  isClearlyNonUsLocation(loc) {
    const s = String(loc || "").toLowerCase();
    return s.includes("london") || s.includes("india") || s.includes("bangalore");
  },
  isIndiaLocation(loc) {
    const s = String(loc || "").toLowerCase();
    return s.includes("india") || s.includes("bangalore");
  },
});

for (const name of [
  "stampedApproxPrefix",
  "listFilterUnsurePasses",
  "jobHasDescription",
  "jobIsIncompleteOrMissingJd",
  "looksTruncatedJd",
  "jobMatchesRegion",
  "jobMatchesWorkModeFilter",
  "jobMatchesYoeFilter",
  "jobMatchesDateFilter",
  "jobMatchesPostedAccuracyFilter",
  "jobMatchesSalaryFilter",
  "normalizeDeletedReasonCode",
  "isClosedPostingReasonKey",
  "isAcceptedApplyHopDestination",
  "jobIsUnresolvedApplyUrl",
  "jobHasResolvedAtsUrl",
  "jobHasAggregatorApplyUrl",
  "jobIsClosedOrDead",
  "jobMatchesApplyFilter",
  "jobMatchesFlagsFilter",
  "jobMatchesDeletedReasonFilter",
  "jobMatchesExtrasFilter",
  "jobMatchesSourceFilter",
]) {
  const body = extractFunction(name);
  assert.ok(body, `${name} missing`);
  vm.runInContext(body, ctx);
}

function withFilter(key, value, fn) {
  const prev = ctx[key];
  ctx[key] = value;
  try {
    return fn();
  } finally {
    ctx[key] = prev;
  }
}

// --- Filter UI structure ---
assert.doesNotMatch(html, /id="status-filter"/);
assert.match(html, /id="apply-filter"/);
assert.match(html, /value="unresolved_url"/);
assert.match(html, /id="flags-filter"/);
assert.match(html, /value="has_jd"/);
assert.match(html, /id="posted-accuracy-filter"/);
assert.match(html, /id="deleted-reason-filter"/);
assert.match(html, /value="lt5"/);
assert.match(html, /&lt;5</);

// --- Work mode (categorical) ---
assert.strictEqual(
  withFilter("workModeFilter", "remote", () => ctx.jobMatchesWorkModeFilter({})),
  false,
);

// --- YOE ---
assert.strictEqual(
  withFilter("yoeFilter", "le5", () => ctx.jobMatchesYoeFilter({})),
  true,
  "missing YOE included in ≤5",
);
assert.strictEqual(
  withFilter("yoeFilter", "le5", () =>
    ctx.jobMatchesYoeFilter({ _yoe: { n: 8, approx: true } })),
  true,
  "~8 YOE included in ≤5",
);
assert.strictEqual(
  withFilter("yoeFilter", "le5", () =>
    ctx.jobMatchesYoeFilter({ _yoe: { n: 8, approx: false } })),
  false,
  "explicit 8 YOE excluded from ≤5",
);
assert.strictEqual(
  withFilter("yoeFilter", "lt5", () =>
    ctx.jobMatchesYoeFilter({ _yoe: { n: 5, approx: false } })),
  false,
  "exact 5 YOE excluded from <5",
);
assert.strictEqual(
  withFilter("yoeFilter", "lt5", () =>
    ctx.jobMatchesYoeFilter({ _yoe: { n: 4, approx: false } })),
  true,
  "exact 4 YOE included in <5",
);
assert.strictEqual(
  withFilter("yoeFilter", "lt5", () =>
    ctx.jobMatchesYoeFilter({ _yoe: { n: 5, approx: true } })),
  true,
  "~5 YOE included in <5 (approx passes)",
);
assert.strictEqual(
  withFilter("yoeFilter", "has", () => ctx.jobMatchesYoeFilter({})),
  false,
);

// --- Posted date + accuracy ---
assert.strictEqual(
  withFilter("dateFilter", "2d", () => ctx.jobMatchesDateFilter({})),
  true,
);
assert.strictEqual(
  withFilter("postedAccuracyFilter", "exact", () =>
    ctx.jobMatchesPostedAccuracyFilter({ date_posted: new Date(NOW - DAY).toISOString() })),
  true,
);
assert.strictEqual(
  withFilter("postedAccuracyFilter", "exact", () =>
    ctx.jobMatchesPostedAccuracyFilter({ date_posted_fallback: new Date(NOW - DAY).toISOString() })),
  false,
);
assert.strictEqual(
  withFilter("postedAccuracyFilter", "approx", () =>
    ctx.jobMatchesPostedAccuracyFilter({ date_posted_fallback: new Date(NOW - DAY).toISOString() })),
  true,
);
assert.strictEqual(
  withFilter("postedAccuracyFilter", "unknown", () => ctx.jobMatchesPostedAccuracyFilter({})),
  true,
);

// --- Apply URL ---
assert.strictEqual(
  withFilter("applyFilter", "unresolved_url", () =>
    ctx.jobMatchesApplyFilter({
      apply_url: "https://www.linkedin.com/jobs/view/1",
      unresolved_apply_url: true,
    })),
  true,
);
assert.strictEqual(
  withFilter("applyFilter", "unresolved_url", () =>
    ctx.jobMatchesApplyFilter({
      apply_url: "https://jobright.ai/jobs/info/1",
      unresolved_apply_url: true,
    })),
  false,
  "Jobright apply hop must not match Unresolved URL",
);
assert.strictEqual(
  withFilter("applyFilter", "unresolved_url", () =>
    ctx.jobMatchesApplyFilter({
      apply_url: "https://www.dice.com/job-detail/abc",
      unresolved_apply_url: true,
    })),
  false,
  "Dice apply hop must not match Unresolved URL",
);
assert.strictEqual(
  withFilter("applyFilter", "resolved_ats", () =>
    ctx.jobMatchesApplyFilter({ apply_url: "https://boards.greenhouse.io/acme/jobs/1" })),
  true,
);
assert.strictEqual(
  withFilter("applyFilter", "aggregator_url", () =>
    ctx.jobMatchesApplyFilter({ apply_url: "https://www.linkedin.com/jobs/view/1" })),
  true,
);
assert.strictEqual(
  withFilter("applyFilter", "easy_apply", () =>
    ctx.jobMatchesApplyFilter({ easy_apply: true })),
  true,
);

// --- Flags ---
assert.strictEqual(
  withFilter("flagsFilter", "no_jd", () =>
    ctx.jobMatchesFlagsFilter({ jd_incomplete: true })),
  true,
);
assert.strictEqual(
  withFilter("flagsFilter", "no_jd", () =>
    ctx.jobMatchesFlagsFilter({ jd_incomplete: false, has_description: true })),
  false,
  "complete JD stamp must not match no_jd",
);
assert.strictEqual(
  withFilter("flagsFilter", "no_jd", () =>
    ctx.jobMatchesFlagsFilter({})),
  true,
  "missing description matches no_jd",
);
assert.strictEqual(
  withFilter("flagsFilter", "has_jd", () =>
    ctx.jobMatchesFlagsFilter({ has_description: true, jd_incomplete: false })),
  true,
);
assert.strictEqual(
  withFilter("flagsFilter", "has_jd", () =>
    ctx.jobMatchesFlagsFilter({ has_description: true, jd_incomplete: true })),
  false,
  "incomplete stub must not match has_jd",
);
assert.strictEqual(
  withFilter("flagsFilter", "stale", () =>
    ctx.jobMatchesFlagsFilter({ date_posted: new Date(NOW - 15 * DAY).toISOString() })),
  true,
);

// Incomplete JD helper + truncated heuristic
assert.strictEqual(ctx.jobIsIncompleteOrMissingJd({ jd_incomplete: false }), false);
assert.strictEqual(ctx.jobIsIncompleteOrMissingJd({ jd_incomplete: true }), true);
assert.strictEqual(ctx.looksTruncatedJd(""), true);
assert.strictEqual(ctx.looksTruncatedJd("short"), true);
const fullJd = "Intro paragraph.\n\nRequirements\n" + ("Python experience. ".repeat(100));
assert.strictEqual(ctx.looksTruncatedJd(fullJd), false);

// Source: empty source must not match a specific source
assert.strictEqual(
  withFilter("sourceFilter", "linkedin", () =>
    ctx.jobMatchesSourceFilter({})),
  false,
  "no-source job excluded from linkedin filter",
);
assert.strictEqual(
  withFilter("sourceFilter", "linkedin", () =>
    ctx.jobMatchesSourceFilter({ source: "linkedin" })),
  true,
);
assert.strictEqual(
  withFilter("sourceFilter", "linkedin", () =>
    ctx.jobMatchesSourceFilter({ source: "adzuna" })),
  false,
);

// Unresolved vs resolved exclusivity
assert.strictEqual(
  withFilter("applyFilter", "unresolved_url", () =>
    ctx.jobMatchesApplyFilter({
      apply_url: "https://boards.greenhouse.io/acme/jobs/1",
    })),
  false,
);
assert.strictEqual(
  withFilter("applyFilter", "resolved_ats", () =>
    ctx.jobMatchesApplyFilter({
      apply_url: "https://www.linkedin.com/jobs/view/1",
      unresolved_apply_url: true,
    })),
  false,
);

// Work mode categorical (hybrid must not match remote)
assert.strictEqual(
  withFilter("workModeFilter", "remote", () =>
    ctx.jobMatchesWorkModeFilter({ _mode: { mode: "hybrid", approx: false } })),
  false,
);
assert.strictEqual(
  withFilter("workModeFilter", "remote", () =>
    ctx.jobMatchesWorkModeFilter({ _mode: { mode: "remote", approx: false } })),
  true,
);

// Region
assert.strictEqual(
  withFilter("regionFilter", "us", () =>
    ctx.jobMatchesRegion({ region: "us" })),
  true,
);
assert.strictEqual(
  withFilter("regionFilter", "us", () =>
    ctx.jobMatchesRegion({ region: "india" })),
  false,
);

// Staffing / C2C flags
assert.strictEqual(
  withFilter("flagsFilter", "staffing_agency", () =>
    ctx.jobMatchesFlagsFilter({ staffing_agency: true })),
  true,
);
assert.strictEqual(
  withFilter("flagsFilter", "c2c", () =>
    ctx.jobMatchesFlagsFilter({ c2c: true })),
  true,
);
assert.strictEqual(
  withFilter("flagsFilter", "staffing_agency", () =>
    ctx.jobMatchesFlagsFilter({ c2c: true })),
  false,
);

// --- Deleted reason ---
assert.strictEqual(
  withFilter("deletedReasonFilter", "unresolved_apply_url", () =>
    ctx.jobMatchesDeletedReasonFilter({ deleted_reason: "unresolved_apply_url" })),
  true,
);
assert.strictEqual(
  withFilter("deletedReasonFilter", "__none__", () =>
    ctx.jobMatchesDeletedReasonFilter({ status: "deleted" })),
  true,
);

// Closed-posting umbrella: concrete dead/closed codes match closed_posting filter.
assert.strictEqual(
  withFilter("deletedReasonFilter", "closed_posting", () =>
    ctx.jobMatchesDeletedReasonFilter({ deleted_reason: "dead/404" })),
  true,
  "dead/404 matches closed_posting filter",
);
assert.strictEqual(
  withFilter("deletedReasonFilter", "closed_posting", () =>
    ctx.jobMatchesDeletedReasonFilter({ deleted_reason: "closed/lever" })),
  true,
  "closed/lever matches closed_posting filter",
);
assert.strictEqual(
  withFilter("deletedReasonFilter", "closed_posting", () =>
    ctx.jobMatchesDeletedReasonFilter({ deleted_reason: "stale_listing" })),
  false,
  "stale_listing does not match closed_posting filter",
);

// Incomplete JD chip markup
assert.match(src, /incomplete-jd/);
assert.match(src, /Incomplete JD/);
assert.match(html, /\.tag\.incomplete-jd/);

console.log("OK test_list_filters_inclusive.js");
