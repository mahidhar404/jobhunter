/* Posted date stays on the detail meta line and is not repeated as a chip.
   Fixture-free source check — no applicant PII.
   Run: node dashboard/test_posted_tag_dedupe.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");

const portal = fs.readFileSync(path.join(__dirname, "static", "portal.js"), "utf8");
const app = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");

function sliceFn(src, startName, endName) {
  const start = src.indexOf("function " + startName);
  const end = src.indexOf("function " + endName, start + 1);
  assert.ok(start !== -1, "missing " + startName);
  assert.ok(end !== -1, "missing " + endName);
  return src.slice(start, end);
}

const badges = sliceFn(portal, "detailBadges", "skillsSectionHtml");
const detail = sliceFn(portal, "renderDetail", "jdCopyPayload");
const dossierTags = sliceFn(app, "dossierOpenTagsHtml", "dossierSkillsHtml");

assert.strictEqual(
  (badges.match(/pushTag\(tags, "posted"/g) || []).length,
  0,
  "detail badges must not emit a Posted chip",
);
assert.strictEqual(
  (portal.match(/pushTag\(tags, "posted"/g) || []).length,
  0,
  "portal.js must not emit a Posted chip anywhere",
);
assert.match(detail, /metaParts\.push\("Posted "/, "meta line must still include Posted");
assert.match(badges, /pushTag\(tags, "salary"/);
assert.match(badges, /pushTag\(tags, "region"/);
assert.match(portal, /pushTag\(tags, "unresolved-url", "Unresolved URL"/);
assert.doesNotMatch(dossierTags, /class="tag posted"|pushTag\(tags, "posted"/);
assert.match(app, /class="meta-posted"/);

console.log("posted tag dedupe: chip emit 0, meta Posted kept");
