/* Non-US location heuristics (keep in sync with scripts/discovery_filters.py).
   Dummy locations only — no applicant PII.
   Run: node dashboard/test_non_us_location.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const appSrc = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");
const snapSrc = fs.readFileSync(
  path.join(__dirname, "static", "filters_snapshot.js"),
  "utf8"
);

const SNAP_CONSTS = new Set([
  "NON_US_LOCATION_RE",
  "US_LOCATION_STRONG_RE",
  "US_STATE_ABBREV_RE",
  "CA_PROVINCE_ABBREV_RE",
  "US_LOCATION_RE",
  "US_STATE_ABBREVS",
  "NON_US_ISO2_CODES",
  "INDIA_ADMIN_CODES",
]);

function extractConst(name, src) {
  const token = `const ${name} =`;
  const start = src.indexOf(token);
  if (start === -1) throw new Error(`missing const ${name}`);
  const end = src.indexOf("\nconst ", start + 1);
  return src.slice(start, end === -1 ? src.length : end);
}

function extractFunction(name) {
  const token = `function ${name}(`;
  const start = appSrc.indexOf(token);
  if (start === -1) throw new Error(`missing function ${name}`);
  const end = appSrc.indexOf("\nfunction ", start + 1);
  return appSrc.slice(start, end === -1 ? appSrc.length : end);
}

const ctx = vm.createContext({});
for (const name of [
  "NON_US_LOCATION_RE",
  "US_LOCATION_STRONG_RE",
  "US_STATE_ABBREV_RE",
  "CA_PROVINCE_ABBREV_RE",
  "US_LOCATION_RE",
  "US_STATE_ABBREVS",
  "NON_US_ISO2_CODES",
  "INDIA_ADMIN_CODES",
  "INDIA_LOCATION_RE",
  "INDIA_REMOTE_RE",
  "GEORGIA_COUNTRY_CITY_RE",
]) {
  const src = SNAP_CONSTS.has(name) ? snapSrc : appSrc;
  vm.runInContext(extractConst(name, src), ctx);
}
vm.runInContext(extractFunction("foldAccents"), ctx);
vm.runInContext(extractFunction("indiaAdminCodeLocation"), ctx);
vm.runInContext(extractFunction("workmodeInTail"), ctx);
vm.runInContext(extractFunction("isIndiaLocation"), ctx);
vm.runInContext(extractFunction("isClearlyNonUsLocation"), ctx);
vm.runInContext(extractFunction("locationMatchesRegions"), ctx);
vm.runInContext(extractFunction("regionForLocation"), ctx);
vm.runInContext(extractFunction("stampedApproxPrefix"), ctx);
vm.runInContext(extractFunction("jobMatchesRegion"), ctx);
vm.runInContext("var regionFilter = 'us';", ctx);

const { isClearlyNonUsLocation, locationMatchesRegions, jobMatchesRegion } = ctx;

assert.strictEqual(
  isClearlyNonUsLocation("Rotterdam, Zuid-Holland, Nederland"),
  true,
  "Recruitee Dutch endonym must be non-US",
);
assert.strictEqual(isClearlyNonUsLocation("Nederland"), true);
assert.strictEqual(isClearlyNonUsLocation("Rotterdam"), true);
assert.strictEqual(isClearlyNonUsLocation("The Hague"), true);
assert.strictEqual(isClearlyNonUsLocation("Holland, MI"), false, "US Holland, MI stays");
assert.strictEqual(locationMatchesRegions("Rotterdam, Nederland", ["us"]), false);
assert.strictEqual(locationMatchesRegions("Seattle, WA, USA", ["us"]), true);

assert.strictEqual(
  jobMatchesRegion({ location: "Rotterdam, Nederland", region: "unknown" }),
  false,
  "Region=US filter hides NL",
);
assert.strictEqual(
  jobMatchesRegion({ location: "Remote, US", region: "us" }),
  true,
);

// Canadian province abbrevs + uniquely Canadian cities (precision tagging).
assert.strictEqual(isClearlyNonUsLocation("Markham, ON"), true);
assert.strictEqual(isClearlyNonUsLocation("Markham"), true);
assert.strictEqual(isClearlyNonUsLocation("Burnaby, BC"), true);
assert.strictEqual(isClearlyNonUsLocation("Hamilton, ON"), true);
assert.strictEqual(isClearlyNonUsLocation("Waterloo, ON"), true);
assert.strictEqual(isClearlyNonUsLocation("Hamilton, OH"), false, "US Hamilton, OH stays");
assert.strictEqual(isClearlyNonUsLocation("Waterloo, IA"), false, "US Waterloo, IA stays");
assert.strictEqual(isClearlyNonUsLocation("Ontario, CA"), false, "Ontario, CA stays US");
assert.strictEqual(
  isClearlyNonUsLocation("Markham, CA"),
  false,
  "Ambiguous Markham, CA left untagged as non-US (precision)",
);
assert.strictEqual(
  isClearlyNonUsLocation("Markham, Ontario, Canada, CA"),
  true,
  "Explicit Canada + ISO CA tail is non-US",
);
assert.strictEqual(
  isClearlyNonUsLocation("Montreal, Quebec, Canada, CA"),
  true,
  "Explicit Canada + ISO CA tail is non-US",
);
assert.strictEqual(isClearlyNonUsLocation("KA, IN"), true, "KA, IN is India");
assert.strictEqual(isClearlyNonUsLocation("Indianapolis, IN"), false);
assert.strictEqual(ctx.isIndiaLocation("KA, IN"), true);
assert.strictEqual(ctx.isIndiaLocation("Remote, IN"), false);
assert.strictEqual(ctx.regionForLocation("KA, IN"), "india");
assert.strictEqual(ctx.regionForLocation("Indianapolis, IN"), "us");
assert.strictEqual(ctx.regionForLocation("Remote, IN"), "unknown");

console.log("ok: non-US location (Nederland / Recruitee NL + CA provinces)");
