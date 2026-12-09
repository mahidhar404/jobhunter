#!/usr/bin/env node
"use strict";

var drawer = require("./static/filter_drawer.js");
var n = 0;

function check(cond, msg) {
  n += 1;
  if (!cond) {
    console.error("FAIL", n, msg);
    process.exit(1);
  }
}

var base = drawer.defaults();
check(drawer.passes({ title: "Analyst", company: "A" }, base), "defaults keep a job");

var yoe = drawer.defaults();
yoe.yoeMax = 5;
check(!drawer.passes({ min_yoe: 8, title: "Staff ML" }, yoe), "yoe max rejects 8");
check(drawer.passes({ min_yoe: 3, title: "ML" }, yoe), "yoe max keeps 3");
check(drawer.passes({ title: "Unknown yoe" }, base), "unknown yoe passes when the range is any");

var pay = drawer.defaults();
pay.salaryMin = 150;
check(!drawer.passes({ salary_min: 90000, title: "Low" }, pay), "salary floor rejects 90k");
var band = drawer.defaults();
band.salaryMin = 120;
band.salaryMax = 180;
check(
  drawer.passes({ salary_min: 150000, title: "Mid" }, band) &&
  !drawer.passes({ salary_min: 250000, title: "High" }, band),
  "salary band keeps 150k and drops 250k"
);

var now = Date.parse("2026-12-04T00:00:00Z");
var posted = drawer.defaults();
posted.posted = "15d";
var old = new Date(now - 40 * 86400000).toISOString();
check(!drawer.passes({ date_posted: old, title: "Old" }, posted, now), "15 days rejects a 40-day-old post");

var mode = drawer.defaults();
mode.mode = "remote";
check(
  drawer.passes({ work_mode: "Remote", title: "ML" }, mode) &&
  !drawer.passes({ work_mode: "Onsite", title: "ML" }, mode),
  "work mode remote"
);

var clearance = drawer.defaults();
clearance.clearance = "hide";
check(!drawer.passes({ clearance: true, title: "ML" }, clearance), "clearance hide");

var easy = drawer.defaults();
easy.easy = "only";
check(drawer.passes({ easy_apply: true, title: "ML" }, easy) && !drawer.passes({ title: "ML" }, easy), "easy apply only");

var staff = drawer.defaults();
staff.staffing = "hide";
check(!drawer.passes({ staffing_agency: true, title: "ML" }, staff), "staffing hide");

var region = drawer.defaults();
region.regions = ["us"];
check(drawer.passes({ region: "us", title: "ML" }, region) && !drawer.passes({ region: "india", title: "ML" }, region), "region us");

var skill = drawer.defaults();
skill.skills = ["Python"];
check(
  drawer.passes({ title: "ML", skill_tags: ["Python"] }, skill) &&
  !drawer.passes({ title: "Designer", skill_tags: ["Figma"] }, skill),
  "skill python"
);

var legYoe = drawer.defaults();
legYoe.yoeMax = 5;
check(drawer.legacy(legYoe).yoe === "le5", "five years maps to le5");

var legPay = drawer.defaults();
legPay.salaryMin = 150;
check(drawer.legacy(legPay).salary === "ge150", "150k maps to ge150");

var leg3 = drawer.defaults();
leg3.posted = "3d";
var leg15 = drawer.defaults();
leg15.posted = "15d";
check(drawer.legacy(leg3).date === "3d" && drawer.legacy(leg15).date === "", "3 days uses the select; 15 days stays precise");

var mid = drawer.defaults();
mid.salaryMin = 120;
mid.salaryMax = 180;
check(drawer.legacy(mid).salary === "", "mid salary band stays precise (no coarse select)");
var sigA = drawer.signature(mid);
var mid2 = drawer.defaults();
mid2.salaryMin = 130;
mid2.salaryMax = 180;
check(sigA !== drawer.signature(mid2), "signature moves when precise salary moves");

var harvested = drawer.harvestSkills([
  { skill_tags: ["Python", "Rust"] },
  { skill_tags: ["Rust", "dbt"] },
  { skill_tags: ["Kubernetes"] }
]);
check(harvested.indexOf("Rust") !== -1 && harvested.indexOf("Python") !== -1, "harvest pulls catalog skill_tags");
check(drawer.skillsList().length >= 12, "skills list longer than the seed alone or at least seed-sized");

check(drawer.version === "filter-drawer-6", "version stamp filter-drawer-6");
var drawerSrc = require("fs").readFileSync(require("path").join(__dirname, "static", "filter_drawer.js"), "utf8");
check(
  typeof drawer.harvestSkills === "function" &&
    !/skills_extract\.js/.test(drawerSrc) &&
    !/require\(['\"]\.\/skills_extract/.test(drawerSrc),
  "drawer does not load skills_extract"
);
check(
  /harvestKey/.test(drawerSrc) && /key !== harvestKey/.test(drawerSrc),
  "noteCatalog wrap gates harvestSkills on catalog identity"
);

// One source of truth: legacy values adopt per field; an empty region clears the list.
var live = drawer.state;
drawer.reset();
drawer.adoptLegacy({ region: "india" });
check(live.regions.length === 1 && live.regions[0] === "india", "adopt region india");
drawer.adoptLegacy({ region: "" });
check(live.regions.length === 0, "cleared region select empties drawer regions (no comeback)");
live.regions = ["us", "india"];
drawer.adoptLegacy({ region: "", source: "" });
check(live.regions.length === 2, "multi-region survives an agreeing empty legacy region");
drawer.adoptLegacy({ yoe: "le3", hideYoe6: false });
check(live.yoeMax === 3, "le3 wins over hide-yoe6 off");

live.skills = ["Python"];
live.mode = "remote";
live.salaryMin = 120;
var snap = drawer.snapshot();
check(snap && snap.skills[0] === "Python" && snap.mode === "remote" && !("yoeMin" in snap), "snapshot keeps only non-default fields");
drawer.reset();
check(drawer.state === live && live.regions.length === 0 && live.skills.length === 0 && live.mode === "", "reset clears in place");
check(drawer.snapshot() === null, "default state snapshots to null");
drawer.restore(snap);
check(live.skills[0] === "Python" && live.mode === "remote" && live.salaryMin === 120 && live.regions.length === 2, "restore round-trips");
drawer.restore({ yoeMin: "x", regions: [1, "us"], hideNonUs: "yes", mode: 3 });
check(live.yoeMin === 0 && live.regions.join() === "us" && live.hideNonUs === false && live.mode === "", "restore drops bad types");
drawer.reset();

if (n !== 32) {
  console.error("expected 32 assertions, ran", n);
  process.exit(1);
}
console.log("pass", n);
