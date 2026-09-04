/* Sidebar row: plain green "seen" on the right when dossier was opened.
   Fixture jobs only — no applicant PII.
   Run: node dashboard/test_list_seen_label.js */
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

const ctx = vm.createContext({
  selectedId: null,
  searchText: "",
  seenIds: new Set(),
  isJobSeen: (id) => ctx.seenIds.has(id),
  jobWorkModeDisplay: () => ({ mode: "unknown", approx: false }),
  jobMinYoeDisplay: () => ({ n: null, approx: false }),
  jobSalaryDisplay: () => ({ min: null, max: null, approx: false }),
  jobPostedDisplay: () => ({ time: null, iso: null, approx: false }),
  jobListDateLines: () => ({
    posted: "Posted 08/30/26 · 2d",
    pulled: "Pulled 09/01/26 6:15 AM · 2h 14m",
  }),
  jobPulledDisplayParts: () => ({
    abs: "09/01/26 6:15 AM",
    rel: "2h 14m",
    relSuffix: "",
  }),
  jobPostedDisplayParts: () => ({
    abs: "08/30/26",
    rel: "2d",
    relSuffix: "",
  }),
  jobListTrailingAgeLabel: () => "2h 14m",
  formatDate: () => "",
  formatWorkMode: (m) => m,
  formatYoeLabel: () => "",
  formatSalaryLabel: () => "",
  jobActivityDot: () => "",
  fillOutcome: () => "",
  postedAgeLabel: () => "~3d",
  statusLabel: (s) => s,
  queueBucket: () => "open",
  companyApplyCountBadgeHtml: () => "",
  sourceChipsHtml: () => "",
  escapeAttr: (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;"),
  escapeHtml: (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;"),
  highlightSearchInText: (text) => String(text == null ? "" : text),
  deletedReasonCodes: () => [],
});

vm.runInContext(
  [
    extractFunction("pushUniqueListTag"),
    extractFunction("jobDatesTrailingHtml"),
    extractFunction("renderJobRow"),
  ].join("\n"),
  ctx,
);

const job = {
  id: "fixture-seen",
  company: "Fixture Co",
  title: "Dummy ML Engineer",
  status: "discovered",
};

function test_unseen_row_has_no_seen_label() {
  ctx.seenIds.clear();
  const html = ctx.renderJobRow(job, {});
  assert.doesNotMatch(html, /seen-label/);
  assert.doesNotMatch(html, />seen</);
  assert.match(html, /class="job-age-rel"[^>]*>2h 14m<\/span>/);
}

function test_seen_row_shows_plain_green_seen() {
  ctx.seenIds.add("fixture-seen");
  const html = ctx.renderJobRow(job, {});
  assert.match(html, /class="seen-label">seen<\/span>/);
  assert.match(html, /class="row-trailing"/);
  // Compact posted-age crumbs at top-right; no Pulled/Posted absolute lines on list.
  assert.match(html, /class="job-age-rel"[^>]*>2h 14m<\/span>/);
  assert.doesNotMatch(html, /job-dates/);
  assert.doesNotMatch(html, /Pulled /);
  assert.doesNotMatch(html, /Posted /);
  assert.doesNotMatch(html, /seen-label[^>]*border/);
  assert.doesNotMatch(html, /badge.*seen/);
}

function test_selectJob_marks_seen() {
  assert.match(src, /markJobSeen\(id\)/);
  assert.match(src, /function markJobSeen\(/);
  assert.match(src, /SEEN_JOBS_STORAGE_KEY/);
}

test_unseen_row_has_no_seen_label();
test_seen_row_shows_plain_green_seen();
test_selectJob_marks_seen();
console.log("OK test_list_seen_label");
