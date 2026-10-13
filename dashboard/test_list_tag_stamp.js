/* List chips vs full-JD cache: stamp the loaded job id, not selectedId.
   Dummy jobs / fixture JD only — no applicant PII.
   Run: node dashboard/test_list_tag_stamp.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");
const snap = fs.readFileSync(path.join(__dirname, "static", "filters_snapshot.js"), "utf8");

function extractFunction(name) {
  const token = `function ${name}(`;
  const start = src.indexOf(token);
  if (start === -1) throw new Error(`missing function ${name}`);
  const end = src.indexOf("\nfunction ", start + 1);
  return src.slice(start, end === -1 ? src.length : end);
}

function extractConstThrough(startName, endNameExclusive) {
  const startTok = `const ${startName} = `;
  const start = src.indexOf(startTok);
  if (start === -1) throw new Error(`missing const ${startName}`);
  const endTok = `const ${endNameExclusive} = `;
  const end = src.indexOf(endTok, start + 1);
  if (end === -1) throw new Error(`missing trailing const ${endNameExclusive}`);
  return src.slice(start, end);
}

function extractFrom(startTok, endTok) {
  const start = src.indexOf(startTok);
  if (start === -1) throw new Error(`missing ${startTok}`);
  const end = src.indexOf(endTok, start + 1);
  if (end === -1) throw new Error(`missing ${endTok}`);
  return src.slice(start, end);
}

const ctx = vm.createContext({
  MAX_ACCEPTABLE_MIN_YOE: 5,
  jdCache: new Map(),
  jobs: [],
  selectedId: null,
});

vm.runInContext(snap, ctx);
vm.runInContext(
  extractConstThrough("CLEARANCE_REQUIREMENT_RE", "INTEL_AGENCY_COMPANY_RE"),
  ctx,
);
vm.runInContext(
  extractFrom("const INTEL_AGENCY_COMPANY_RE = ", "\nconst YOE_OF_EXP = "),
  ctx,
);
vm.runInContext(
  extractConstThrough("INDIA_LOCATION_RE", "GEORGIA_COUNTRY_CITY_RE"),
  ctx,
);
vm.runInContext(
  extractConstThrough("YOE_OF_EXP", "CITIZENSHIP_OR_GC_REQUIREMENT_RE"),
  ctx,
);
vm.runInContext(
  extractFrom("const CITIZENSHIP_OR_GC_REQUIREMENT_RE = ", "\nfunction foldAccents("),
  ctx,
);

for (const name of [
  // requiresUsPerson extract ends at looksLikeStaffing and includes STAFFING_* consts
  "requiresUsPerson",
  "looksLikeStaffing",
  "looksLikeC2c",
  "salarySane",
  "salaryIsHourly",
  "salaryIsFundingNoise",
  "salaryPairFromAmounts",
  "salaryBlob",
  "extractSalaryScan",
  "extractSalary",
  "extractSalaryFallback",
  "isIntelAgencyEmployer",
  "requiresSecurityClearance",
  "extractMinRequiredYoeWith",
  "extractMinRequiredYoe",
  "extractMinRequiredYoeFallback",
  "detectWorkModeWith",
  "detectWorkMode",
  "detectWorkModeFallback",
  "jobDescriptionText",
  "jobMinYoe",
  "jobMinYoeDisplay",
  "jobWorkModeDisplay",
  "jobSalaryDisplay",
  "yoeMatchIsEducationEquivalent",
  "formatWorkMode",
  "resolveListWorkMode",
  "looksTruncatedJd",
  "detectVisaSponsorship",
  "stampListTagsFromCachedJd",
  "isDeterminedWorkMode",
  "mergeJobsPreservingListTags",
]) {
  vm.runInContext(extractFunction(name), ctx);
}

const FULL_JD = [
  "Dummy ML Engineer at Fixture Co.",
  "Compensation: $166,000 per year.",
  "3+ years of experience required.",
  "This is a fully remote role.",
  "U.S. Person status is required as this position needs to access export controlled data.",
].join("\n");

function test_live_extract_needs_full_jd_not_slim_preview() {
  const job = {
    id: "pay-hidden",
    title: "Dummy ML Engineer",
    salary_min: null,
    job_description: "",
  };
  ctx.jdCache.clear();
  assert.strictEqual(ctx.jobSalaryDisplay(job).min, null);
  ctx.jdCache.set("pay-hidden", { loading: false, text: FULL_JD, error: null });
  // Stamped salary_min: null stays null — list does not re-parse JD.
  assert.strictEqual(ctx.jobSalaryDisplay(job).min, null);
}

function test_stamp_uses_loaded_job_id_not_selectedId() {
  const loaded = {
    id: "job-a",
    title: "Dummy ML Engineer",
    company: "Fixture Co",
    salary_min: null,
    salary_max: null,
    min_yoe: null,
    work_mode: "unknown",
    clearance: false,
    us_person: false,
  };
  const other = {
    id: "job-b",
    title: "Other Dummy Role",
    salary_min: null,
    min_yoe: null,
    work_mode: "unknown",
    clearance: false,
    us_person: false,
  };
  ctx.jobs = [loaded, other];
  ctx.selectedId = "job-b";
  ctx.jdCache = new Map([
    ["job-a", { loading: false, text: FULL_JD, error: null }],
  ]);
  const changed = ctx.stampListTagsFromCachedJd("job-a");
  assert.strictEqual(changed, true);
  // Full JD upgrades undetermined chips (preview often truncates #LI-Remote).
  assert.strictEqual(loaded.salary_min, 166000);
  assert.strictEqual(loaded.min_yoe, 3);
  assert.strictEqual(loaded.work_mode, "remote");
  assert.strictEqual(loaded.us_person, true);
  assert.strictEqual(other.salary_min, null);
  assert.strictEqual(other.min_yoe, null);
  assert.strictEqual(other.work_mode, "unknown");
  assert.strictEqual(other.us_person, false);
}

function test_stamp_upgrades_li_remote_hashtag() {
  const job = {
    id: "cap-li-remote",
    title: "Data Engineer with AI skills",
    company: "Fixture Capgemini",
    location: "Bogota, CO",
    work_mode: "unknown",
    work_mode_fallback: "unknown",
    min_yoe: null,
    salary_min: null,
    clearance: false,
    us_person: false,
  };
  ctx.jobs = [job];
  ctx.jdCache = new Map([
    ["cap-li-remote", {
      loading: false,
      text: "Build pipelines.\n#LI-DC10 #LI-Remote\nCapgemini is global.",
      error: null,
    }],
  ]);
  assert.strictEqual(ctx.stampListTagsFromCachedJd("cap-li-remote"), true);
  assert.strictEqual(job.work_mode, "remote");
  assert.strictEqual(ctx.jobWorkModeDisplay(job).mode, "remote");
}

function test_loadJobDescription_refreshes_row_for_fetched_id() {
  const loadFn = extractFunction("loadJobDescription");
  assert.match(loadFn, /stampListTagsFromCachedJd\(jobId\)/);
  assert.match(loadFn, /refreshJobListRow\(jobId\)/);
  assert.doesNotMatch(loadFn, /stampListTagsFromCachedJd\(selectedId\)/);
}

function test_list_chip_uses_api_work_mode_without_jd_cache() {
  const job = {
    id: "jack-jill-api",
    title: "AI Research Engineer at BluePill AI",
    company: "Jack & Jill",
    location: "Seattle, WA",
    work_mode: "remote",
    job_description: "",
  };
  ctx.jdCache.clear();
  assert.strictEqual(ctx.jobWorkModeDisplay(job).mode, "remote");
  assert.strictEqual(ctx.formatWorkMode("remote"), "Remote");
  assert.strictEqual(ctx.formatWorkMode("onsite"), "In-person");
}

function test_poll_merge_preserves_local_work_mode_stamp() {
  ctx.jobs = [
    {
      id: "job-a",
      work_mode: "remote",
      salary_min: 166000,
      min_yoe: 3,
      clearance: false,
      us_person: true,
    },
  ];
  const incoming = [
    {
      id: "job-a",
      work_mode: "unknown",
      salary_min: null,
      min_yoe: null,
      clearance: false,
      us_person: false,
    },
  ];
  const merged = ctx.mergeJobsPreservingListTags(incoming);
  assert.strictEqual(merged[0].work_mode, "remote");
  assert.strictEqual(merged[0].salary_min, 166000);
  assert.strictEqual(merged[0].min_yoe, 3);
  assert.strictEqual(merged[0].us_person, true);
}

test_live_extract_needs_full_jd_not_slim_preview();
test_stamp_uses_loaded_job_id_not_selectedId();
test_loadJobDescription_refreshes_row_for_fetched_id();
test_list_chip_uses_api_work_mode_without_jd_cache();
test_poll_merge_preserves_local_work_mode_stamp();

function test_stamped_unknown_work_mode_ignores_remote_location() {
  const job = {
    id: "wm-unknown",
    title: "Dummy Engineer",
    location: "Remote, US",
    work_mode: "unknown",
    job_description: "",
  };
  ctx.jdCache.clear();
  assert.strictEqual(ctx.jobWorkModeDisplay(job).mode, "unknown");
  assert.strictEqual(ctx.jobWorkModeDisplay(job).approx, false);
}

function test_stamped_null_yoe_ignores_title_years() {
  const job = {
    id: "yoe-null",
    title: "Dummy Engineer (10+ years)",
    min_yoe: null,
    job_description: "",
  };
  ctx.jdCache.clear();
  assert.strictEqual(ctx.jobMinYoe(job), null);
  assert.strictEqual(ctx.jobMinYoeDisplay(job).n, null);
}

function test_extract_yoe_uses_lower_bound_only() {
  const ex = ctx.extractMinRequiredYoe;
  assert.strictEqual(ex(null, "", "3-5 years of experience"), 3);
  assert.strictEqual(ex(null, "", "3 to 5 years of experience"), 3);
  assert.strictEqual(ex(null, "", "3-5+ years of experience"), 3);
  assert.strictEqual(ex(null, "", "4+ years of experience"), 4);
  assert.strictEqual(ex(null, "", "5+2 years of experience"), 5);
  assert.strictEqual(ex(null, "", "3+2 years of experience"), 3);
  assert.strictEqual(ex(null, "", "6+ years of experience"), 6);
  assert.strictEqual(ex(null, "", "4-6 years of experience"), 4);
  assert.notStrictEqual(ex(null, "", "3-5 years of experience"), 5);
  assert.notStrictEqual(ex(null, "", "3+2 years of experience"), 5);
  const lillyish = [
    "Basic Requirements:",
    "3+ years of experience in data engineering or data analytics.",
    "Preferred Qualifications:",
    "5+ years of experience in data engineering or data analytics.",
  ].join("\n");
  assert.strictEqual(ex(null, "", lillyish), 3);
  const highPref = [
    "Basic Requirements: 3+ years of experience.",
    "Preferred Qualifications: 8+ years of experience.",
  ].join("\n");
  assert.strictEqual(ex(null, "", highPref), 3);
}

test_stamped_unknown_work_mode_ignores_remote_location();
test_stamped_null_yoe_ignores_title_years();
test_extract_yoe_uses_lower_bound_only();
test_stamp_upgrades_li_remote_hashtag();
console.log("OK test_list_tag_stamp");
