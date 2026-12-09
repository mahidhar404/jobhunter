#!/usr/bin/env node
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname);
const geo = require(path.join(root, "static", "jobs_geo.js"));
let checks = 0;
function ok(cond, msg) {
  assert.ok(cond, msg);
  checks += 1;
}
function near(n, target, slop, msg) {
  assert.ok(Math.abs(n - target) <= slop, msg + " got " + n);
  checks += 1;
}

const austin = geo.locateJob({ location: "Austin, TX", region: "us", title: "Dummy role" });
ok(austin && austin.precision === "city", "austin is a city hit");
near(austin.lat, 30.27, 0.2, "austin lat");
near(austin.lon, -97.74, 0.2, "austin lon");

const remote = geo.locateJob({ location: "Remote, US", region: "us" });
ok(remote && remote.precision === "country", "remote US is a country centroid");
near(remote.lat, 39.8, 0.6, "US centroid lat");

const indiaCity = geo.locateJob({ location: "Bengaluru, India", region: "india" });
ok(indiaCity && indiaCity.precision === "city", "bengaluru is a city hit");
near(indiaCity.lat, 12.97, 0.2, "bengaluru lat");

const stamped = geo.locateJob({ location: "", region: "india" });
ok(stamped && stamped.precision === "country" && stamped.place === "India", "region stamp uses country centroid");

const missing = geo.locateJob({ location: "Nowhereville", region: "unknown" });
ok(missing === null, "unknown place is unlocated");
ok(geo.locateJob({ location: "Nowhereville" }) === null, "blank region stays unlocated");
ok(geo.locateJob({ location: "", region: "" }) === null, "empty job stays unlocated");

const exact = geo.locateJob({ lat: 47.61, lon: -122.33, location: "" });
ok(exact && exact.precision === "exact", "explicit lat/lon wins");
near(exact.lat, 47.61, 0.01, "explicit lat");
ok(geo.locateJob({ lat: 0, lon: 0, location: "Nope" }) === null, "null island is not a pin");
ok(geo.locateJob({ lat: 120, lon: 10 }) === null, "out of range lat is unlocated");

const text = geo.locateJob({ location: "HQ 37.77490, -122.41940" });
ok(text && text.precision === "exact", "coordinates in the location text are exact");

const frankfurt = geo.locateJob({ location: "Frankfurt, DE", region: "de" });
ok(frankfurt && frankfurt.precision === "city" && frankfurt.lon > 0, "Frankfurt stays in Germany");
ok(geo.locateJob({ location: "Frankfurt, DE", region: "" }) && geo.locateJob({ location: "Frankfurt, DE" }).lon > 0, "Frankfurt city does not fall through to Delaware");

const albany = geo.locateJob({ location: "Albany, NY", region: "us" });
ok(albany && albany.precision === "state", "unlisted US city with a state code uses the state centroid");
near(albany.lon, -75.5, 1, "NY state lon");

const filtered = [
  { id: "keep", title: "Keep me", company: "Acme", location: "Seattle, WA", region: "us" },
  { id: "drop", title: "Drop me", company: "Other", location: "Seattle, WA", region: "us" },
  { id: "lost", title: "Lost", company: "Acme", location: "Nowhereville", region: "unknown" },
].filter((job) => job.company === "Acme");
const plotted = geo.plotJobs(filtered);
ok(plotted.total === 2, "filter is applied before plot");
ok(plotted.located.length === 1 && plotted.located[0].job.id === "keep", "only the filtered city job is plotted");
ok(plotted.unlocated === 1, "filtered unknown job is unlocated");
ok(!("lat" in (filtered[1] || {})), "unlocated job object gains no lat");

const bulk = [];
for (let i = 0; i < 4000; i++) {
  const lost = i % 5 === 0;
  bulk.push({
    id: "b" + i,
    title: "Role " + i,
    company: "Co",
    location: lost ? "Nowhereville" : (i % 2 ? "Austin, TX" : "Bengaluru, India"),
    region: lost ? "unknown" : (i % 2 ? "us" : "india"),
  });
}
const t0 = Date.now();
const bulkPlot = geo.plotJobs(bulk);
const ms = Date.now() - t0;
ok(bulkPlot.unlocated === 800, "bulk unlocated count");
ok(bulkPlot.located.length === 3200, "bulk located count");
ok(ms < 500, "4000 locates finished in " + ms + "ms");
const same = bulkPlot.located.filter((row) => row.job.location === "Austin, TX");
ok(same.length > 100 && same.every((row) => row.geo.lat === same[0].geo.lat), "same city shares one coordinate for clustering");

const portal = fs.readFileSync(path.join(root, "static", "portal.html"), "utf8");
const omni = fs.readFileSync(path.join(root, "static", "index.html"), "utf8");
const portalJs = fs.readFileSync(path.join(root, "static", "portal.js"), "utf8");
const appJs = fs.readFileSync(path.join(root, "static", "app.js"), "utf8");
const mapJs = fs.readFileSync(path.join(root, "static", "jobs_map.js"), "utf8");
const auth = fs.readFileSync(path.join(root, "dashboard_auth.py"), "utf8");

function toolbarChunk(html) {
  const start = html.indexOf('id="filters-toggle"');
  const search = html.indexOf('class="list-search"', start);
  return html.slice(start, search === -1 ? start + 12000 : search);
}
const portalMapAt = portal.indexOf('id="map-toggle"');
const portalOpenAt = portal.indexOf('data-queue="open"');
ok(portalMapAt !== -1 && portalMapAt < portalOpenAt, "portal map button sits left of Open");
ok(!toolbarChunk(portal).includes('id="map-toggle"'), "portal map button is not in the filters toolbar");
ok(portal.includes('title="Map"') && portal.includes('aria-label="Map"'), "portal map tooltip is Map");
const omniChunk = toolbarChunk(omni);
ok(omniChunk.includes('id="map-toggle"'), "omnidex map button stays in the filters toolbar");
ok(omniChunk.includes('title="Map"'), "omnidex tooltip is Map");
const settingsAt = portal.indexOf('id="portal-settings"');
const bodyAt = portal.indexOf('id="ops-body"');
ok(settingsAt !== -1 && bodyAt > settingsAt, "portal settings and job body exist");
ok(!portal.slice(settingsAt, bodyAt).includes("map-toggle"), "map button is not inside Settings");
ok(portalJs.includes("/jobs_map.js"), "portal loads the map");
ok(omni.includes("/jobs_map.js"), "omnidex loads the map");
ok(portalJs.includes("syncPortalMap(res.list)"), "portal map uses the filtered list");
ok(appJs.includes("syncOmniMap(visible)") && appJs.includes("syncOmniMap([])"), "omnidex map uses the filtered list");
ok(mapJs.includes("markerClusterGroup"), "markers cluster");
ok(mapJs.includes("zoomToBoundsOnClick: false"), "cluster click is handled by the map, not the default zoom-only path");
ok(mapJs.includes("worldCopyJump: false"), "the map does not jump between world copies");
ok(mapJs.includes("noWrap: true"), "tiles do not repeat horizontally");
ok(mapJs.includes('target="_blank"'), "a job opens in a new tab");
ok(mapJs.includes("/portal?job="), "the new tab is the portal job link");
ok(portalJs.includes('get("job")'), "portal selects the job from the query");
const mapCss = fs.readFileSync(path.join(root, "static", "jobs_map.css"), "utf8");
ok(mapCss.includes("body.jobs-map-open .leaflet-container"), "the map stacking context is explicit");
ok(mapCss.includes("inset: 0"), "the map pane is full bleed");
ok(portalJs.includes("jobs_map.js?v=jobs-map-17") && omni.includes("jobs_map.js?v=jobs-map-17"), "map script cache-bust is jobs-map-17");
ok(portalJs.includes("jobs_map.css?v=jobs-map-17") && omni.includes("jobs_map.css?v=jobs-map-17"), "map css cache-bust is jobs-map-17");
ok(mapJs.includes("toggle();") && !mapJs.includes("if (!opened) openMap();"), "globe button toggles the map closed");
ok(portalJs.includes("JHFilterDrawer.defaults") && portalJs.includes("indexInFiltered"), "job deep-link relaxes filters when the pin is hidden");
ok(mapCss.includes("-webkit-line-clamp: 2") && mapJs.includes('jobs-map-card-meta" title="'), "location subtitle clamps to two lines");
ok(portalJs.includes("fetchCatalog()") && portalJs.includes("That job is not in the Open list."), "job link retries the full catalog");
ok(portal.includes('width="18" height="18"'), "idle globe svg has width and height");
ok(portal.includes("min-width:35px") && portal.includes("border-radius:8px") && portal.includes("#map-toggle svg"), "idle globe is a rounded square in the portal document");
const portalCss = fs.readFileSync(path.join(root, "static", "portal.css"), "utf8");
ok(portalCss.includes("#map-toggle svg"), "idle globe is styled in portal.css");
ok(mapJs.includes('add("yoe"') && mapJs.includes('add("salary"') && mapJs.includes('add("apply-direct"'), "hover chips use list tag classes");
ok(mapJs.includes("function placePopup"), "hover card flips into open space");
ok(!mapJs.includes('id="jobs-map-close"'), "map close button is gone");
ok(mapJs.includes("padding: [48, 48], maxZoom: 10"), "fitBounds uses marker edges");
ok(mapJs.includes("zoomSnap: 0.1"), "fractional zoom can sit between world levels");
ok(mapJs.includes("wheelPxPerZoomLevel: 32") && mapJs.includes("touchZoom: true") && mapJs.includes("zoomDelta: 1"), "pinch and wheel zoom take a shorter gesture");
ok(mapJs.includes("lastPaintKey"), "unchanged job sets do not rebuild markers");
ok(mapJs.includes("function refreshVisible") && mapJs.includes("refreshVisible();"), "reopen invalidates and refits after a same-set paint");
ok(mapCss.includes("calc(100vw - 24px)"), "hover card width caps to the phone viewport");
ok(!mapJs.includes("maxZoom: 6") && !mapJs.includes("maxBoundsViscosity"), "world zoom cap and world clamp are gone");
ok(mapJs.includes('data-queue") || "") !== "open"'), "Open leaves the map; other queues do not");
ok(mapJs.includes("view=list are the Open list"), "view=list stays on the list");
ok(!mapJs.includes("on the map") && !mapJs.includes("offline estimates"), "the map status line is gone");
ok(mapCss.includes("z-index: 80"), "filters stack above the map");
ok(mapJs.includes("var PAGE = 8"), "hover pages eight jobs at a time");
ok(mapJs.includes("Load more"), "hover can load the next page");
ok(mapJs.includes("Direct apply") && mapJs.includes("Incomplete JD"), "hover chips use catalog flags");
ok(mapJs.includes("min_yoe") && mapJs.includes("apply_resolved"), "hover chips read YOE and direct apply");
ok(!mapJs.includes("Click the cluster to zoom"), "the dead more-line is gone");
ok(mapJs.includes("tile.openstreetmap.org"), "tiles are OpenStreetMap");
ok(!/mapbox|maps\.googleapis|graphhopper|locationiq|cartocdn/i.test(mapJs), "no paid or keyed geo host");
ok(auth.includes("tile.openstreetmap.org"), "CSP allows the tile host");
ok(!auth.includes("cartocdn"), "CSP does not allow the keyed CARTO host");

console.log("checks", checks, "bulk_ms", ms);
