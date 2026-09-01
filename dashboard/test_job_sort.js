/* Focused tests for the Posted sort comparator (node dashboard/test_job_sort.js). */
const assert = require("node:assert");
const {
  compareByPosted,
  datePostedTime,
  jobPostedDisplay,
  postedAgeLabel,
  compactRelativeAge,
  formatAbsoluteTimestamp,
  jobPulledDisplayLine,
  jobPostedDisplayLine,
  jobListDateLines,
} = require("./static/job_sort.js");

function order(jobs) {
  return jobs.slice().sort(compareByPosted).map(j => j.id);
}

// Newest posted date first.
assert.deepStrictEqual(
  order([
    { id: "old", date_posted: "2026-07-28" },
    { id: "new", date_posted: "2026-08-05" },
    { id: "mid", date_posted: "2026-08-01" },
  ]),
  ["new", "mid", "old"],
);

// ISO timestamps and plain YYYY-MM-DD compare on the same scale.
assert.deepStrictEqual(
  order([
    { id: "date-only", date_posted: "2026-08-04" },
    { id: "timestamp", date_posted: "2026-08-05T09:00:00Z" },
  ]),
  ["timestamp", "date-only"],
);

// Undated / invalid posted dates sort last — created_at is NOT a posted date.
assert.deepStrictEqual(
  order([
    { id: "missing", created_at: "2026-08-05T12:00:00Z" },
    { id: "invalid", date_posted: "not-a-date", created_at: "2026-08-05T12:00:00Z" },
    { id: "posted", date_posted: "2026-07-01" },
  ]),
  ["posted", "invalid", "missing"],
);
assert.strictEqual(datePostedTime({ date_posted: "not-a-date" }), null);
assert.strictEqual(datePostedTime({}), null);
assert.strictEqual(datePostedTime({ created_at: "2026-08-05T12:00:00Z" }), null);
assert.deepStrictEqual(
  jobPostedDisplay({ created_at: "2026-08-05T12:00:00Z" }),
  { time: null, iso: null, approx: false },
);
assert.strictEqual(
  postedAgeLabel({ created_at: "2026-08-05T12:00:00Z" }, Date.parse("2026-08-18T12:00:00Z")),
  "—",
);
assert.strictEqual(
  postedAgeLabel(
    { date_posted_fallback: "2026-08-15" },
    Date.parse("2026-08-18T12:00:00Z"),
  ),
  "~3d",
);
assert.strictEqual(
  postedAgeLabel(
    {
      date_posted_fallback: "2026-08-15",
      date_posted_source: "discovered_at",
    },
    Date.parse("2026-08-18T12:00:00Z"),
  ),
  "~3d",
);
assert.strictEqual(
  postedAgeLabel(
    { date_posted: "2026-08-15" },
    Date.parse("2026-08-18T12:00:00Z"),
  ),
  "3d",
);

// Compact relative: minutes / hours+mins / days+hours+mins; date-only stays day-granular.
{
  const now = Date.parse("2026-09-01T12:00:00Z");
  assert.strictEqual(compactRelativeAge(now - 45 * 60000, { now }), "45m");
  assert.strictEqual(compactRelativeAge(now - (5 * 60 + 12) * 60000, { now }), "5h12m");
  assert.strictEqual(compactRelativeAge(now - 5 * 3600000, { now }), "5h");
  assert.strictEqual(
    compactRelativeAge(now - ((2 * 24 * 60) + (3 * 60) + 5) * 60000, { now }),
    "2d3h5m",
  );
  const dayOnlyMs = new Date(2026, 7, 30).getTime(); // local Aug 30
  const dayRef = new Date(2026, 8, 1, 15, 0, 0).getTime(); // local Sep 1
  assert.strictEqual(
    compactRelativeAge(dayOnlyMs, { dateOnly: true, now: dayRef }),
    "2d",
  );
  // Same-day date-only / zero minutes → omit relative crumb.
  assert.strictEqual(
    compactRelativeAge(dayOnlyMs, {
      dateOnly: true,
      now: new Date(2026, 7, 30, 23, 0, 0).getTime(),
    }),
    "",
  );
  assert.strictEqual(compactRelativeAge(now, { now }), "");
}

assert.strictEqual(formatAbsoluteTimestamp("2026-08-30"), "2026-08-30");

{
  const now = Date.parse("2026-09-01T08:29:00Z");
  const pulled = jobPulledDisplayLine(
    { created_at: "2026-09-01T06:15:00Z" },
    now,
  );
  assert.match(pulled, /^Pulled 2026-09-01 \d{2}:\d{2} · \d+h?\d*m? ago$/);
  assert.strictEqual(
    jobPostedDisplayLine(
      { date_posted: "2026-08-30" },
      new Date(2026, 8, 1, 12, 0, 0).getTime(),
    ),
    "Posted 2026-08-30 · 2d",
  );
  // Date-only posted today: absolute only — no `- 0d`.
  assert.strictEqual(
    jobPostedDisplayLine(
      { date_posted: "2026-09-01" },
      new Date(2026, 8, 1, 18, 0, 0).getTime(),
    ),
    "Posted 2026-09-01",
  );
  assert.match(
    jobPostedDisplayLine(
      { date_posted: "2026-08-30T14:02:00Z" },
      Date.parse("2026-09-01T17:07:00Z"),
    ),
    /^Posted 2026-08-30 \d{2}:\d{2} · /,
  );
  assert.match(
    jobPostedDisplayLine(
      { date_posted_fallback: "2026-08-30", date_posted_source: "discovered_at" },
      new Date(2026, 8, 1, 12, 0, 0).getTime(),
    ),
    /^Posted ~2026-08-30 · 2d$/,
  );
  const lines = jobListDateLines(
    {
      created_at: "2026-09-01T06:15:00Z",
      date_posted: "2026-08-30T14:02:00Z",
    },
    Date.parse("2026-09-01T08:29:00Z"),
  );
  assert.match(lines.pulled, /^Pulled /);
  assert.match(lines.posted, /^Posted /);
  // Missing posted still yields pulled.
  assert.strictEqual(
    jobListDateLines({ created_at: "2026-09-01T06:15:00Z" }, now).posted,
    "",
  );
  assert.match(
    jobListDateLines({ created_at: "2026-09-01T06:15:00Z" }, now).pulled,
    /^Pulled /,
  );
}

// Date-only "today" stays 0d through late local evening (not UTC-midnight 1d).
{
  const today = new Date();
  const ymd = [
    today.getFullYear(),
    String(today.getMonth() + 1).padStart(2, "0"),
    String(today.getDate()).padStart(2, "0"),
  ].join("-");
  const lateLocal = new Date(
    today.getFullYear(),
    today.getMonth(),
    today.getDate(),
    23,
    30,
    0,
  ).getTime();
  assert.strictEqual(
    postedAgeLabel({ date_posted: ymd }, lateLocal),
    "0d",
    "date-only posted today at 23:30 local is still 0d",
  );
}

// Equal posted dates fall back to updated_at/created_at, newest first.
assert.deepStrictEqual(
  order([
    { id: "stale", date_posted: "2026-08-04", updated_at: "2026-08-04T01:00:00Z" },
    { id: "fresh", date_posted: "2026-08-04", updated_at: "2026-08-05T01:00:00Z" },
  ]),
  ["fresh", "stale"],
);

// Fully tied rows use title then id so ordering is deterministic.
assert.deepStrictEqual(
  order([
    { id: "b", title: "Data Engineer", date_posted: "2026-08-04" },
    { id: "a", title: "AI Engineer", date_posted: "2026-08-04" },
    { id: "c", title: "AI Engineer", date_posted: "2026-08-04" },
  ]),
  ["a", "c", "b"],
);

// Comparator is consistent when every row lacks a posted date (no NaN).
const unknownOnly = [
  { id: "z", title: "Zeta" },
  { id: "y", title: "Alpha" },
];
assert.deepStrictEqual(order(unknownOnly), ["y", "z"]);
assert.strictEqual(Number.isNaN(compareByPosted(unknownOnly[0], unknownOnly[1])), false);

// A Built In row with freshly extracted datePosted outranks older known rows.
assert.deepStrictEqual(
  order([
    { id: "ats", date_posted: "2026-07-30" },
    { id: "builtin", date_posted: "2026-08-05", source: "builtin" },
  ]),
  ["builtin", "ats"],
);

// Integration: run the real sortItems from each shipped UI file against
// job_sort.js loaded as globals, mirroring the browser's script order.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const staticDir = path.join(__dirname, "static");
const ctx = vm.createContext({ console });
vm.runInContext(fs.readFileSync(path.join(staticDir, "job_sort.js"), "utf8"), ctx);

for (const file of ["app.js"]) {
  const src = fs.readFileSync(path.join(staticDir, file), "utf8");
  const start = src.indexOf("function sortItems(");
  assert.notStrictEqual(start, -1, `sortItems not found in ${file}`);
  vm.runInContext(src.slice(start, src.indexOf("\n}\n", start) + 3), ctx);
  const sorted = vm.runInContext("sortItems", ctx)([
    { id: "no-date", created_at: "2026-08-05T12:00:00Z" },
    { id: "old", date_posted: "2026-07-28" },
    { id: "newest", date_posted: "2026-08-05T08:00:00Z" },
    { id: "mid", date_posted: "2026-08-01" },
  ], "date").map(j => j.id);
  // Undated last — created_at must not float "no-date" above real posted dates.
  assert.deepStrictEqual(sorted, ["newest", "mid", "old", "no-date"], file);
}

console.log("ok: job sort tests passed");
