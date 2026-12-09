// Pins the floating list pills: what the live chip counts, what × does, and when it resets.
// Runs the real portal.js "Live chip model" block in a sandbox; no DOM, no network.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "static", "portal.js"), "utf8");
const block = src.split("// ---- Live chip model (pure; pinned by test_portal_pills.js) ----")[1].split("// ---- end live chip model ----")[0];
const ctx = {};
vm.runInNewContext(block + "\nthis.api = {liveFreshIds, liveChipCovered};", ctx);
const M = ctx.api;

function fnBody(name) {
  const start = src.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " exists");
  let depth = 0;
  for (let i = src.indexOf("{", start); i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) return src.slice(start, i + 1);
  }
  throw new Error("unbalanced " + name);
}

{
  // Count: arrivals not in the list that the current view shows; never a listed job.
  const inList = (id) => id === "a";
  const shown = (job) => job.region !== "india";
  const ids = M.liveFreshIds(
    [{ id: "a" }, { id: "b" }, { id: "c", region: "india" }, null, { id: "d" }],
    inList,
    shown
  );
  assert.deepStrictEqual(Array.from(ids), ["b", "d"], "listed and filtered-out arrivals are not counted");
  assert.deepStrictEqual(Array.from(M.liveFreshIds([], inList, shown)), []);
  // Only arrivals that Show puts at the top count; a resurfaced older job is placed by date silently.
  const newest = "2026-12-07T14:00:00+00:00";
  const top = M.liveFreshIds(
    [
      { id: "now", created_at: "2026-12-07T14:48:00+00:00" },
      { id: "same", created_at: newest },
      { id: "old", created_at: "2026-11-20T10:00:00+00:00" },
      { id: "nodate" },
    ],
    () => false,
    () => true,
    newest
  );
  assert.deepStrictEqual(Array.from(top), ["now", "same"], "older and undated arrivals are not called new");
  assert.deepStrictEqual(Array.from(M.liveFreshIds([{ id: "x" }], () => false, () => true, "")), ["x"], "empty list: no floor");
  assert.ok(/state\.catalog\[0\]\.created_at/.test(fnBody("newVisibleIds")), "floor = the list's newest row");
}

{
  // × hides the chip for what it showed; a job it did not show brings it back.
  assert.strictEqual(M.liveChipCovered(null, ["b"]), false, "nothing dismissed: chip shows");
  const gone = { b: true, d: true };
  assert.strictEqual(M.liveChipCovered(gone, ["b", "d"]), true, "same arrivals after ×: stays hidden");
  assert.strictEqual(M.liveChipCovered(gone, ["d"]), true, "one of them deleted: still hidden");
  assert.strictEqual(M.liveChipCovered(gone, ["b", "d", "e"]), false, "a new arrival: chip returns");
  assert.strictEqual(M.liveChipCovered({}, []), true, "dismissed 'List updated' stays hidden until a new job");
}

{
  // × never lands the jobs; Show and Refresh do.
  const dismiss = fnBody("dismissLiveChip");
  assert.ok(!/applyPendingLive|applyCatalogDelta|fetchCatalog/.test(dismiss), "× does not apply or refetch anything");
  assert.ok(/liveDismissed\s*=\s*Object\.create\(null\)/.test(dismiss), "× remembers what it hid");
  assert.ok(/liveDismissedRev\s*=\s*liveInvalidRev/.test(dismiss), "'Job list changed' × stays keyed by revision");
  const paint = fnBody("paintLiveChip");
  assert.ok(/liveChipCovered\(liveDismissed,/.test(paint), "paint honours the dismissal");
  assert.ok(/liveDismissed = null;/.test(fnBody("applyCatalogDelta")), "landing the jobs clears the dismissal");
  assert.ok(/if \(act === "show"\) applyPendingLive\(\);/.test(src), "Show lands the pending jobs");
}

{
  // Sign-out, expired session and user switch all go through resetPortalLists.
  const reset = fnBody("resetPortalLists");
  ["liveDelta = null", "liveRefresh = false", "liveDismissed = null", "liveDismissedRev = null", "liveInvalidRev = null", "paintLiveChip()"]
    .forEach((s) => assert.ok(reset.indexOf(s) >= 0, "resetPortalLists clears " + s));
  const signout = src.split('$("portal-signout").addEventListener("click"')[1].split("});\n  });")[0];
  assert.ok(/resetPortalLists\(\)/.test(signout), "sign-out resets the lists (and so the live chip)");
}

{
  // Tab back in view: the server may still serve the old stamp, so recheck soon (2 s, 6 s) before idling.
  assert.ok(/var LIVE_RETURN_RECHECK_MS = \[2000, 6000\];/.test(src));
  const vis = src.split('document.addEventListener("visibilitychange", function () {\n    if (!state.user) return;')[1].split("});")[0];
  ["liveSyncStaleStreak = 0", "liveSyncDelay = LIVE_SYNC_MS", "liveReturnStep = 0", "runLiveSync()"]
    .forEach((s) => assert.ok(vis.indexOf(s) >= 0, "return to visible: " + s));
  assert.ok(vis.indexOf("liveReturnStep = 0") < vis.indexOf("runLiveSync()"), "burst armed before the poll");
  const sync = fnBody("runLiveSync");
  assert.ok(/res\.changed === false && liveReturnStep < LIVE_RETURN_RECHECK_MS\.length\) \{\s*scheduleLiveSync\(LIVE_RETURN_RECHECK_MS\[liveReturnStep\+\+\]\);/.test(sync),
    "unchanged stamp during the burst: quick recheck, no idle backoff");
  assert.ok(/liveReturnStep = LIVE_RETURN_RECHECK_MS\.length;\s*if \(!res \|\| !res\.ok\)/.test(sync), "a change or an error ends the burst");
  assert.ok(/liveReturnStep = LIVE_RETURN_RECHECK_MS\.length;/.test(fnBody("armLiveSync")), "sign-in starts without a burst");
}

{
  // "N new since last visit" never carries one account's mark (or ×) into the next.
  const X = require("./static/portal_extras.js");
  const cat = [{ id: "n1", created_at: "2026-12-07T10:00:00+00:00" }, { id: "o1", created_at: "2026-11-01T10:00:00+00:00" }];
  X.start({ userId: () => "u1" });
  X._setSince(Date.parse("2026-12-01T00:00:00Z"));
  assert.strictEqual(X.freshTotal(cat), 1, "user1 sees their 1 new job");
  X.start({ userId: () => "u1" });
  assert.strictEqual(X.freshTotal(cat), 1, "same user re-entering keeps the mark");
  X.start({ userId: () => "u2" });
  assert.strictEqual(X.freshTotal(cat), 0, "user2 starts with no mark until their bundle loads");
  const extrasSrc = fs.readFileSync(path.join(__dirname, "static", "portal_extras.js"), "utf8");
  const startBody = extrasSrc.slice(extrasSrc.indexOf("function start(nextBridge)"), extrasSrc.indexOf("// Bind shortcuts before chrome mount"));
  assert.ok(/bannerDismissed = false;/.test(startBody) && /removeChild\(stale\)/.test(startBody),
    "a user switch drops the previous account's dismissal and notice element");
  // Counts read with a thousands separator.
  assert.strictEqual(X.bannerModel(1204, 1204, false, false).count, "1,204 new");
  assert.strictEqual(X.bannerModel(1204, 1000, false, false).note, " · 1,000 match filters");
  assert.strictEqual(X.bannerModel(1, 1, false, false).count, "1 new");
  assert.ok(/n\.toLocaleString\("en-US"\) \+ \(n === 1 \? " new job" : " new jobs"\)/.test(fnBody("paintLiveChip")),
    "live chip: '1,204 new jobs', '1 new job'");
  // Buttons say what they show; the visible word starts the accessible name.
  assert.strictEqual(X.bannerModel(459, 459, false, false).name, "Show only the 459 new jobs");
  assert.strictEqual(X.bannerModel(3, 1, false, false).name, "Show only the 1 new job", "names the jobs the filtered list will show");
  assert.strictEqual(X.bannerModel(3, 3, true, false).name, "Show all jobs");
  assert.strictEqual(X.bannerModel(3, 3, false, true).name, "Loading new jobs");
  const chipPaint = fnBody("paintLiveChip");
  assert.ok(/aria-label="' \+\s*\(n \? "Show " \+ label : "Show list updates"\)/.test(chipPaint), "live Show: 'Show 2 new jobs' / 'Show list updates'");
  assert.ok(/data-live="refresh" aria-label="Refresh the job list"/.test(chipPaint), "Refresh is named");
}

console.log("test_portal_pills.js ok");
