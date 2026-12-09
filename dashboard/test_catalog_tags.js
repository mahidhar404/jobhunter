"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "static");
const ctx = {
  console,
  URL,
  document: {
    readyState: "loading",
    getElementById() { return null; },
    write() {},
    createElement() { return { setAttribute() {}, style: {} }; },
    head: { appendChild() {} },
    body: { appendChild() {} }
  }
};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(root, "filters_snapshot.js"), "utf8"), ctx, { filename: "filters_snapshot.js" });
vm.runInContext(fs.readFileSync(path.join(root, "catalog_tags.js"), "utf8"), ctx, { filename: "catalog_tags.js" });

const region = ctx.catalogRegionForJob;
const match = ctx.jobMatchesCatalogRegion;
const urlFor = ctx.sourceUrlForName;
const mode = ctx.catalogWorkModeFromJd;

assert.equal(region({ location: "Remote Indonesia", region: "unknown" }), "id");
assert.equal(region({ location: "Brno, cz", region: "unknown" }), "cz");
assert.equal(region({ location: "London, gb", region: "unknown" }), "gb");
assert.equal(region({ location: "Paris, France", region: "unknown" }), "fr");
assert.equal(region({ location: "Hyderabad, in", region: "unknown" }), "india");
assert.equal(region({ location: "Indianapolis, IN", region: "unknown" }), "us");
assert.equal(region({ location: "KA, IN", region: "us" }), "india");
assert.equal(region({ location: "TN, IN", region: "us" }), "india");
assert.equal(region({ location: "UL, IN", region: "us" }), "india");
assert.equal(region({ location: "Carmel, IN", region: "us" }), "us");
assert.equal(region({ location: "Fort Wayne, IN", region: "us" }), "us");
assert.equal(region({ location: "Remote, IN", region: "us", job_url: "https://in.indeed.com/viewjob?jk=abc" }), "india");
assert.equal(region({ location: "Remote, IN", region: "us", job_url: "https://www.indeed.com/viewjob?jk=abc" }), "us");
assert.equal(region({ location: "Remote, IN", region: "us" }), "us");
assert.equal(region({ location: "Dublin, CA", region: "unknown" }), "us");
assert.equal(region({ location: "Redondo Beach", region: "unknown" }), "");
assert.equal(region({ location: "Remote", region: "us" }), "us");
assert.equal(ctx.catalogRegionLabel("id"), "Indonesia");
assert.equal(ctx.catalogRegionLabel("cz"), "Czechia");
assert.equal(ctx.catalogRegionLabel("unknown"), "");

assert.equal(match({ location: "Remote Indonesia" }, "us"), false);
assert.equal(match({ location: "Remote Indonesia" }, "id"), true);
assert.equal(match({ location: "Remote", region: "us" }, "us"), true);
assert.equal(match({ location: "Bangalore, India", region: "india" }, "india"), true);
assert.equal(match({ location: "London, UK" }, "india"), false);
assert.equal(match({ location: "Remote" }, "india"), true);

const multi = {
  apply_url: "https://boards.greenhouse.io/acme/jobs/1",
  sources: [
    { name: "greenhouse", apply_url: "https://boards.greenhouse.io/acme/jobs/1" },
    { name: "rippling", apply_url: "https://ats.rippling.com/acme/jobs/9" },
    { name: "ashby", apply_url: "https://jobs.ashbyhq.com/acme/9" }
  ]
};
assert.equal(urlFor(multi, "rippling"), "https://ats.rippling.com/acme/jobs/9");
assert.equal(urlFor(multi, "greenhouse"), "https://boards.greenhouse.io/acme/jobs/1");
assert.equal(urlFor(multi, "ashby"), "https://jobs.ashbyhq.com/acme/9");
assert.equal(urlFor(multi, "breezy"), "https://boards.greenhouse.io/acme/jobs/1");

const only = { apply_url: "https://example.com/jobs/1", source: "pinpoint" };
assert.equal(urlFor(only, "pinpoint"), "https://example.com/jobs/1");

const expresskaam = {
  source: "expresskaam",
  source_names: ["expresskaam"],
  apply_url: "https://apply.deloitte.com/role",
  job_url: "https://apply.deloitte.com/role",
  alternate_urls: ["https://www.linkedin.com/jobs/view/1"]
};
assert.equal(urlFor(expresskaam, "expresskaam"), "https://apply.deloitte.com/role");
assert.equal(urlFor({
  source: "expresskaam_in",
  apply_url: "https://www.expresskaam.com/job/9",
  job_url: "https://apply.example.com/role"
}, "expresskaam_in"), "https://www.expresskaam.com/job/9");

const boards = {
  source_names: ["indeed", "linkedin", "greenhouse", "ashby", "rippling"],
  apply_url: "https://boards.greenhouse.io/acme/jobs/1",
  sources: [
    { name: "indeed", apply_url: "https://www.indeed.com/viewjob?jk=1" },
    { name: "linkedin", apply_url: "https://www.linkedin.com/jobs/view/2" },
    { name: "greenhouse", apply_url: "https://boards.greenhouse.io/acme/jobs/1" },
    { name: "ashby", apply_url: "https://jobs.ashbyhq.com/acme/9" },
    { name: "rippling", apply_url: "https://ats.rippling.com/acme/jobs/9" }
  ]
};
assert.equal(urlFor(boards, "indeed"), "https://www.indeed.com/viewjob?jk=1");
assert.equal(urlFor(boards, "linkedin"), "https://www.linkedin.com/jobs/view/2");
assert.equal(urlFor(boards, "greenhouse"), "https://boards.greenhouse.io/acme/jobs/1");
assert.equal(urlFor(boards, "ashby"), "https://jobs.ashbyhq.com/acme/9");
assert.equal(urlFor(boards, "rippling"), "https://ats.rippling.com/acme/jobs/9");

const models = ctx.sourceChipModels(expresskaam);
assert.equal(models.length, 1);
assert.equal(models[0].url, "https://apply.deloitte.com/role");

/* Residual: multi-source + many unmatched URLs used to leave a dead chip. */
const listingFallback = ctx.sourceChipModels({
  source_names: ["expresskaam", "greenhouse"],
  apply_url: "https://boards.greenhouse.io/acme/jobs/1"
});
assert.equal(
  listingFallback.find(c => c.label === "expresskaam").url,
  "https://boards.greenhouse.io/acme/jobs/1"
);
assert.equal(
  listingFallback.find(c => c.label === "greenhouse").url,
  "https://boards.greenhouse.io/acme/jobs/1"
);
const manyUnmatched = {
  source_names: ["expresskaam", "linkedin"],
  apply_url: "https://careers.acme.com/jobs/1",
  alternate_urls: ["https://jobs.acme.com/role/9", "https://apply.acme.com/x"]
};
assert.equal(urlFor(manyUnmatched, "expresskaam"), "https://careers.acme.com/jobs/1");
assert.equal(urlFor(manyUnmatched, "linkedin"), "https://careers.acme.com/jobs/1");
const pathHit = {
  source_names: ["expresskaam", "other"],
  apply_url: "https://careers.acme.com/other/jobs/2",
  alternate_urls: ["https://careers.acme.com/expresskaam/jobs/1"]
};
assert.equal(urlFor(pathHit, "expresskaam"), "https://careers.acme.com/expresskaam/jobs/1");
const queryHit = {
  source_names: ["linkedin", "direct"],
  apply_url: "https://careers.acme.com/jobs/9?utm_source=linkedin"
};
assert.equal(urlFor(queryHit, "linkedin"), "https://careers.acme.com/jobs/9?utm_source=linkedin");
const zeroUrls = ctx.sourceChipModels({ source_names: ["expresskaam", "greenhouse"] });
assert.equal(zeroUrls.find(c => c.label === "expresskaam").url, "");
assert.equal(zeroUrls.find(c => c.label === "expresskaam").title, "No listing URL for expresskaam");

const chip = ctx.renderSourceChip("expresskaam", "https://apply.deloitte.com/role", "source-chip", "expresskaam");
assert.ok(chip.includes('href="https://apply.deloitte.com/role"'));
assert.ok(chip.includes('class="source-chip"'));
assert.ok(chip.includes('target="_blank"'));
assert.ok(!chip.includes("data-open-brave"));
const dead = ctx.renderSourceChip("breezy", "", "tag source", "breezy");
assert.ok(dead.startsWith("<span"));
assert.ok(dead.includes('title="No listing URL for breezy"'));
assert.ok(!dead.includes("href="));
const fallbackChip = ctx.renderSourceChip(
  "expresskaam",
  "https://boards.greenhouse.io/acme/jobs/1",
  "source-chip",
  "expresskaam"
);
assert.ok(fallbackChip.startsWith("<a"));
assert.ok(fallbackChip.includes('target="_blank"'));
assert.ok(fallbackChip.includes('href="https://boards.greenhouse.io/acme/jobs/1"'));

const anchor = {
  getAttribute(name) { return name === "href" ? "https://apply.deloitte.com/role" : ""; }
};
const ev = {
  target: { closest(sel) { return String(sel).includes("source") ? anchor : null; } },
  preventDefault() { this.pd = true; },
  stopPropagation() { this.sp = true; },
  stopImmediatePropagation() { this.si = true; }
};
assert.equal(ctx.openSourceChipFromEvent(ev), "https://apply.deloitte.com/role");
assert.equal(ev.pd, undefined);
assert.equal(ev.sp, true);
assert.equal(ev.si, true);
const chipHtml = ctx.renderSourceChip("expresskaam", "https://example.com/source-chip-click-test", "source-chip", "expresskaam");
assert.ok(chipHtml.includes('target="_blank"'));
assert.equal(ctx.openSourceChipFromEvent({ target: { closest() { return null; } } }), "");

const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const dossier = app.split("function dossierSourceChipsHtml")[1].split("\nfunction ")[0];
assert.ok(!dossier.includes("safeExternalAnchor"));
assert.ok(dossier.includes("renderSourceChip"));
const portal = fs.readFileSync(path.join(root, "portal.js"), "utf8");
assert.ok(portal.includes("sourceChipModels"));
assert.ok(portal.includes("renderSourceChip"));
const safe = app.split("function safeExternalAnchor(")[1].split("\nfunction ", 1)[0];
assert.ok(safe.includes('data-open-brave="1"'));

assert.equal(mode("Intern", "Willing and able to work on-site in Redondo Beach, CA"), "onsite");
assert.equal(mode("Stat", "Joint Base, VA, On-Site. Day Shift."), "onsite");
assert.equal(mode("Eng", "Remote or on-site available depending on team."), "");
assert.equal(mode("Eng", "This role is fully remote. An in-person interview is required."), "remote");

console.log("OK test_catalog_tags.js");
