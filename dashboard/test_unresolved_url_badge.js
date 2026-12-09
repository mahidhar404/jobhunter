/* Unresolved URL badge hides when a direct ATS/company URL is already present.
   Run: node dashboard/test_unresolved_url_badge.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");

const portal = fs.readFileSync(path.join(__dirname, "static", "portal.js"), "utf8");
const app = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");

const start = portal.indexOf("var LISTING_AGGREGATOR_MARKERS");
const end = portal.indexOf("function flagTags");
assert.ok(start !== -1 && end > start, "portal predicate missing");
const portalApi = new Function(
  portal.slice(start, end) +
    `
    function isAggregator(url) {
      var host = String(url || "").toLowerCase();
      return host.indexOf("linkedin.") !== -1 || host.indexOf("indeed.") !== -1
        || host.indexOf("glassdoor.") !== -1 || host.indexOf("ziprecruiter.") !== -1
        || host.indexOf("simplyhired.") !== -1 || host.indexOf("monster.") !== -1;
    }
    return { showsUnresolvedUrl: showsUnresolvedUrl };
  `
)();

assert.strictEqual(
  portalApi.showsUnresolvedUrl({
    apply_url: "https://grnh.se/abc123",
    job_url: "https://builtin.com/job/1",
    unresolved_apply_url: true,
    apply_resolved: false,
  }),
  false,
  "grnh.se must not show Unresolved URL",
);
assert.strictEqual(
  portalApi.showsUnresolvedUrl({
    apply_url: "https://jobs.lever.co/acme/role",
    unresolved_apply_url: true,
  }),
  false,
);
assert.strictEqual(
  portalApi.showsUnresolvedUrl({
    apply_url: "https://www.linkedin.com/jobs/view/1",
    unresolved_apply_url: true,
    apply_resolved: false,
  }),
  true,
  "LinkedIn stamp stays unresolved",
);
assert.strictEqual(
  portalApi.showsUnresolvedUrl({
    apply_url: "https://www.dice.com/job-detail/abc",
    unresolved_apply_url: true,
  }),
  true,
  "Dice stamp still shows the badge",
);
assert.strictEqual(
  portalApi.showsUnresolvedUrl({
    apply_url: "https://www.linkedin.com/jobs/view/1",
    alternate_urls: ["https://boards.greenhouse.io/acme/jobs/1"],
    unresolved_apply_url: true,
  }),
  false,
);

assert.match(portal, /showsUnresolvedUrl\(job\)/);
assert.match(app, /function jobShowsUnresolvedUrlBadge/);
assert.match(app, /if \(jobShowsUnresolvedUrlBadge\(job\)\)/);
assert.match(app, /\$\{jobShowsUnresolvedUrlBadge\(job\) \?/);

const appStart = app.indexOf("function jobHasDirectListingUrl");
const appEnd = app.indexOf("function jobHasResolvedAtsUrl");
assert.ok(appStart !== -1 && appEnd > appStart);
const appApi = new Function(
  app.slice(appStart, appEnd) +
    `
    function isAggregatorHost(url) {
      try {
        var h = new URL(url).hostname.replace(/^www\\./, "").toLowerCase();
      } catch (e) { return false; }
      return ["linkedin.com","indeed.com","dice.com","builtin.com","jobright.ai","adzuna.com"]
        .some(function (hint) { return h.indexOf(hint) !== -1; });
    }
    function jobIsUnresolvedApplyUrl(job) { return !!job.unresolved_apply_url; }
    return { jobShowsUnresolvedUrlBadge: jobShowsUnresolvedUrlBadge };
  `
)();
assert.strictEqual(
  appApi.jobShowsUnresolvedUrlBadge({
    apply_url: "https://grnh.se/abc",
    unresolved_apply_url: true,
  }),
  false,
);
assert.strictEqual(
  appApi.jobShowsUnresolvedUrlBadge({
    apply_url: "https://www.linkedin.com/jobs/view/1",
    unresolved_apply_url: true,
  }),
  true,
);

console.log("unresolved url badge: direct ATS hides, aggregator stamp stays");
