/* Company group + date sort: singles must stay visible and rank like ungrouped.
   Dummy companies only — no applicant PII.
   Run: node dashboard/test_company_group_sort.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const appSrc = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");
const sortSrc = fs.readFileSync(path.join(__dirname, "static", "job_sort.js"), "utf8");

function extractFunction(src, name) {
  const token = `function ${name}(`;
  const start = src.indexOf(token);
  assert.notStrictEqual(start, -1, `${name} missing`);
  const end = src.indexOf("\nfunction ", start + 1);
  return src.slice(start, end === -1 ? src.length : end);
}

const ctx = {
  console,
  Map,
  Set,
  Date,
  Math,
  Number,
  String,
  Array,
  Object,
  JSON,
  Infinity,
  isNaN: Number.isNaN,
  IN_PROGRESS_OR_NEEDS_ATTENTION: [
    "tailoring", "navigating", "filling", "resuming", "resume_ready",
    "stuck", "blocked_captcha",
  ],
  PRIORITY_ORDER: [
    "stuck", "blocked_captcha", "filling", "navigating", "tailoring", "resuming",
    "resume_ready", "ready_for_review", "discovered", "applied",
  ],
};

vm.createContext(ctx);
vm.runInContext(sortSrc, ctx);
for (const name of [
  "normalizeCompanyName",
  "companyKey",
  "groupPriorityStatus",
  "statusPriorityIndex",
  "sortItems",
  "buildSortedGroupEntries",
]) {
  vm.runInContext(extractFunction(appSrc, name), ctx);
}

assert.strictEqual(typeof ctx.buildSortedGroupEntries, "function");

const visible = [
  {
    id: "fieldguide-ai-engineer-2",
    company: "Fieldguide",
    company_key: "fieldguide",
    title: "AI Engineer",
    status: "discovered",
    source: "linkedin",
    date_posted: null,
    date_posted_fallback: "2026-08-27",
    updated_at: "2026-08-27T21:00:00Z",
    created_at: "2026-08-27T17:40:00Z",
  },
  {
    id: "sg-risk",
    company: "seatgeek",
    company_key: "seatgeek",
    title: "Senior Data Analyst, Risk Analytics",
    status: "discovered",
    source: "greenhouse",
    date_posted: "2026-08-26",
    date_posted_fallback: null,
    updated_at: "2026-08-27T12:00:00Z",
    created_at: "2026-08-26T12:00:00Z",
  },
  {
    id: "sg-other",
    company: "seatgeek",
    company_key: "seatgeek",
    title: "Other Analyst",
    status: "discovered",
    source: "greenhouse",
    date_posted: "2026-08-20",
    date_posted_fallback: null,
    updated_at: "2026-08-20T12:00:00Z",
    created_at: "2026-08-20T12:00:00Z",
  },
  {
    id: "fieldai-ml",
    company: "FieldAI",
    company_key: "fieldai",
    title: "Senior Machine Learning Engineer",
    status: "discovered",
    source: "adzuna",
    date_posted: "2026-08-26",
    date_posted_fallback: null,
    updated_at: "2026-08-26T19:00:00Z",
    created_at: "2026-08-26T18:00:00Z",
  },
  {
    id: "fieldai-data",
    company: "Field AI",
    company_key: "fieldai",
    title: "Data Platform Engineer, Infrastructure",
    status: "discovered",
    source: "linkedin",
    date_posted: "2026-08-22",
    date_posted_fallback: null,
    updated_at: "2026-08-24T20:00:00Z",
    created_at: "2026-08-17T09:00:00Z",
  },
  {
    id: "bvt-opt",
    company: "Bright Vision Technologies",
    company_key: "brightvision",
    title: "AI Optimization Engineer",
    status: "discovered",
    source: "builtin",
    date_posted: "2026-08-27",
    date_posted_fallback: null,
    updated_at: "2026-08-27T10:00:00Z",
    created_at: "2026-08-27T09:00:00Z",
  },
];

const groupKeyFn = (j) => ctx.companyKey(j);
const groups = ctx.buildSortedGroupEntries(visible, {
  groupKeyFn,
  sortBy: "date",
});

const keys = groups.map((g) => g.key);
assert.ok(keys.includes("fieldguide"), "single-job Fieldguide group must be present");
assert.ok(keys.includes("fieldai"), "Field AI multi-role group must be present");
assert.ok(keys.includes("seatgeek"), "seatgeek multi-role group must be present");

const fg = groups.find((g) => g.key === "fieldguide");
assert.strictEqual(fg.items.length, 1, "Fieldguide stays a single-role row, not dropped");
assert.strictEqual(fg.items[0].id, "fieldguide-ai-engineer-2");

const fa = groups.find((g) => g.key === "fieldai");
assert.strictEqual(fa.items.length, 2, "Field AI siblings collapse into one company group");

const iFg = keys.indexOf("fieldguide");
const iSg = keys.indexOf("seatgeek");
assert.ok(
  iFg < iSg,
  `Fieldguide (~0d / Aug 27) must rank above seatgeek (Aug 26); got order ${keys.join(",")}`,
);

// Same calendar day: fresher updated_at (Fieldguide) beats older exact same-day peer,
// matching ungrouped compareByPosted — not Map insertion order.
const iBvt = keys.indexOf("brightvision");
assert.ok(
  iFg < iBvt,
  `Fieldguide (newer updated_at) must rank above same-day Bright Vision; got order ${keys.join(",")}`,
);

// Source must wire group date sort through compareByPosted (not bare sortKey subtract).
const listSrc = appSrc.slice(
  appSrc.indexOf("function buildSortedGroupEntries("),
  appSrc.indexOf("\nfunction ", appSrc.indexOf("function buildSortedGroupEntries(") + 1),
);
assert.match(listSrc, /compareByPosted/);
assert.match(listSrc, /compareByPulled/);
assert.match(
  appSrc.slice(appSrc.indexOf("function buildListRowPlan("), appSrc.indexOf("\nfunction listVirtualWindow(")),
  /buildSortedGroupEntries\(/,
);

console.log("OK test_company_group_sort.js");
