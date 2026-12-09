/* List-row location tags: city, state, country. Detail keeps the full address.
   Dummy strings only — no applicant PII.
   Run: node dashboard/test_location_tags.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const portal = fs.readFileSync(path.join(__dirname, "static", "portal.js"), "utf8");
const start = portal.indexOf("/* list-place-tags:start");
const end = portal.indexOf("/* list-place-tags:end */");
assert.ok(start !== -1 && end > start, "list-place-tags block");
const foldAt = portal.indexOf("function foldPlace(");
assert.ok(foldAt !== -1 && foldAt < start, "foldPlace before the tag block");
const block = portal.slice(foldAt, end);
const ctx = vm.createContext({});
vm.runInContext(block + "\nthis.listPlaceTags = listPlaceTags;", ctx);

function tags(raw) {
  return Array.from(ctx.listPlaceTags(raw));
}

assert.deepStrictEqual(tags("Reston, VA, USA"), ["Reston, VA, USA"]);
assert.deepStrictEqual(tags("Plymouth Meeting, PA"), ["Plymouth Meeting, PA, USA"]);
assert.deepStrictEqual(tags("135 W 26th Street, New York, NY 10001"), ["New York, NY, USA"]);
assert.deepStrictEqual(tags("New York City"), ["New York, NY, USA"]);
assert.deepStrictEqual(tags("NYC"), ["New York, NY, USA"]);
assert.deepStrictEqual(tags("San Francisco or Palo Alto"), ["San Francisco, CA, USA", "Palo Alto, CA, USA"]);
assert.deepStrictEqual(tags("Palo Alto, CA, USA"), ["Palo Alto, CA, USA"]);
assert.deepStrictEqual(tags("665 Clyde Avenue, Mountain View,  CA, USA"), ["Mountain View, CA, USA"]);
assert.deepStrictEqual(tags("New York, New York, United States"), ["New York, NY, USA"]);
assert.deepStrictEqual(tags("Washington, D.C."), ["Washington, DC, USA"]);
assert.deepStrictEqual(tags("Indianapolis, IN"), ["Indianapolis, IN, USA"]);
assert.deepStrictEqual(tags("Carmel, IN"), ["Carmel, IN, USA"]);
assert.deepStrictEqual(tags("KA, IN"), ["Karnataka, India"]);
assert.deepStrictEqual(tags("UL, IN"), ["UL, India"]);
assert.deepStrictEqual(tags("TN, IN"), ["Tamil Nadu, India"]);
assert.deepStrictEqual(tags("Bengaluru, KA, in"), ["Bengaluru, Karnataka, India"]);
assert.deepStrictEqual(tags("Remote"), []);
assert.deepStrictEqual(tags("Remote, IN"), []);
assert.deepStrictEqual(tags("United States"), []);
assert.deepStrictEqual(tags("Office Location or Remote - USA"), []);
assert.deepStrictEqual(
  tags("Addison, TX (Hybrid); Bellevue, WA (Hybrid)"),
  ["Addison, TX, USA", "Bellevue, WA, USA"],
);
assert.deepStrictEqual(
  tags("Hybrid - Palo Alto or San Francisco"),
  ["Palo Alto, CA, USA", "San Francisco, CA, USA"],
);
assert.deepStrictEqual(
  tags("Charlotte, North Carolina, USA / Atlanta, Georgia, USA"),
  ["Charlotte, NC, USA", "Atlanta, GA, USA"],
);
assert.deepStrictEqual(tags("Ann Arbor, United States"), ["Ann Arbor, MI, USA"]);
assert.deepStrictEqual(tags("Irving Texas United States"), ["Irving, TX, USA"]);
assert.deepStrictEqual(tags("London, gb"), ["London, UK"]);
assert.deepStrictEqual(tags("Berlin, Germany"), ["Berlin, Germany"]);
assert.deepStrictEqual(tags("San Francisco, CA | New York City, NY"), ["San Francisco, CA, USA", "New York, NY, USA"]);
assert.deepStrictEqual(tags("Wall Street, Manhattan"), ["New York, NY, USA"]);
assert.deepStrictEqual(
  tags("1668 S. Garfield Ave. 2nd Floor, Alhambra, CA 91801"),
  ["Alhambra, CA, USA"],
);
assert.deepStrictEqual(tags("Houston,TX-Richmond Ave, Texas, United States"), ["Houston, TX, USA"]);
assert.deepStrictEqual(tags("US / Redmond, WA, US / San Francisco, CA, US"), ["Redmond, WA, USA", "San Francisco, CA, USA"]);
assert.deepStrictEqual(tags("St. Louis, MO"), ["St. Louis, MO, USA"]);

const detail = portal.slice(portal.indexOf("function renderDetail("), portal.indexOf("function jdCopyPayload("));
assert.match(detail, /capCountry\(job\.location\)/);
assert.doesNotMatch(detail, /listPlaceTags/);

console.log("ok: location tags");
