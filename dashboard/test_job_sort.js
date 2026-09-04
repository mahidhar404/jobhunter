/* Focused tests for the Posted sort comparator (node dashboard/test_job_sort.js). */
const assert = require("node:assert");
const {
  compareByPosted,
  compareByPulled,
  datePostedTime,
  jobPostedDisplay,
  postedAgeLabel,
  compactRelativeAge,
  englishRelativeAge,
  detailedRelativeAge,
  formatAbsoluteTimestamp,
  jobPulledDisplayLine,
  jobPostedDisplayLine,
  jobListDateLines,
  jobListTrailingAgeLabel,
} = require("./static/job_sort.js");

function order(jobs) {
  return jobs.slice().sort(compareByPosted).map(j => j.id);
}

function orderPulled(jobs) {
  return jobs.slice().sort(compareByPulled).map(j => j.id);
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

// Compact relative: spaced w/d/h/m crumbs (no seconds); date-only stays day/week.
{
  const now = Date.parse("2026-09-01T12:00:00Z");
  assert.strictEqual(compactRelativeAge(now - 45 * 60000, { now }), "45m");
  assert.strictEqual(compactRelativeAge(now - 41 * 60000, { now }), "41m");
  assert.strictEqual(compactRelativeAge(now - (5 * 60 + 12) * 60000, { now }), "5h 12m");
  assert.strictEqual(compactRelativeAge(now - 5 * 3600000, { now }), "5h");
  assert.strictEqual(
    compactRelativeAge(now - ((1 * 24 * 60) + 10) * 60000, { now }),
    "1d 10m",
  );
  assert.strictEqual(
    compactRelativeAge(now - ((2 * 24 * 60) + (3 * 60) + 5) * 60000, { now }),
    "2d 3h 5m",
  );
  assert.strictEqual(
    compactRelativeAge(now - ((9 * 24 * 60) + (3 * 60)) * 60000, { now }),
    "1w 2d 3h",
  );
  // Sub-minute / zero → <1m (never bare 0m); no seconds crumb.
  assert.strictEqual(compactRelativeAge(now - 30 * 1000, { now }), "<1m");
  assert.strictEqual(compactRelativeAge(now, { now }), "<1m");
  // Future stamp (clock skew) clamps to <1m.
  assert.strictEqual(compactRelativeAge(now + 60 * 1000, { now }), "<1m");
  const dayOnlyMs = new Date(2026, 7, 30).getTime(); // local Aug 30
  const dayRef = new Date(2026, 8, 1, 15, 0, 0).getTime(); // local Sep 1
  assert.strictEqual(
    compactRelativeAge(dayOnlyMs, { dateOnly: true, now: dayRef }),
    "2d",
  );
  // Same-day date-only → 0d (list stays labeled under newest-first sort).
  assert.strictEqual(
    compactRelativeAge(dayOnlyMs, {
      dateOnly: true,
      now: new Date(2026, 7, 30, 23, 0, 0).getTime(),
    }),
    "0d",
  );
  const weekAgoDay = new Date(2026, 7, 23).getTime(); // local Aug 23
  assert.strictEqual(
    compactRelativeAge(weekAgoDay, { dateOnly: true, now: dayRef }),
    "1w 2d",
  );
  // Alias tracks compact crumbs (not English).
  assert.strictEqual(detailedRelativeAge(now - 41 * 60000, { now }), "41m");
}

// English relative age: legacy helper only (not used by list/dossier paint).
{
  const now = Date.parse("2026-09-01T12:00:00Z");
  assert.strictEqual(englishRelativeAge(now - 30 * 1000, { now }), "30 seconds");
  assert.strictEqual(englishRelativeAge(now - 41 * 60 * 1000, { now }), "41 minutes");
  assert.strictEqual(englishRelativeAge(now - 5 * 60 * 1000, { now }), "5 minutes");
  assert.strictEqual(
    englishRelativeAge(now - (5 * 60 + 30) * 1000, { now }),
    "5 minutes 30 seconds",
  );
  assert.strictEqual(
    englishRelativeAge(now - ((1 * 86400) + (10 * 60) + 30) * 1000, { now }),
    "1 day 10 minutes 30 seconds",
  );
  assert.strictEqual(
    englishRelativeAge(now - ((2 * 86400) + (3 * 3600) + (4 * 60) + 5) * 1000, { now }),
    "2 days 3 hours 4 minutes 5 seconds",
  );
  assert.strictEqual(
    englishRelativeAge(now - ((7 * 86400) + (2 * 86400) + 3600) * 1000, { now }),
    "1 week 2 days 1 hour",
  );
  assert.strictEqual(englishRelativeAge(now, { now }), "0 seconds");
  const dayOnlyMs = new Date(2026, 7, 30).getTime(); // local Aug 30
  const dayRef = new Date(2026, 8, 1, 15, 0, 0).getTime(); // local Sep 1
  assert.strictEqual(
    englishRelativeAge(dayOnlyMs, { dateOnly: true, now: dayRef }),
    "2 days",
  );
  assert.strictEqual(
    englishRelativeAge(dayOnlyMs, {
      dateOnly: true,
      now: new Date(2026, 7, 30, 23, 0, 0).getTime(),
    }),
    "0 days",
  );
  const weekAgoDay = new Date(2026, 7, 23).getTime(); // local Aug 23
  assert.strictEqual(
    englishRelativeAge(weekAgoDay, { dateOnly: true, now: dayRef }),
    "1 week 2 days",
  );
}

assert.strictEqual(formatAbsoluteTimestamp("2026-08-30"), "08/30/26");
{
  // Local wall clock — hour/AMPM depends on machine TZ; shape is fixed.
  const abs = formatAbsoluteTimestamp("2026-09-01T18:30:00Z");
  assert.match(abs, /^\d{2}\/\d{2}\/\d{2} \d{1,2}:\d{2} (AM|PM)$/);
}

{
  // Trailing list age: ALWAYS prefer timed pull over posted (PRODUCT LOCK).
  // sortKey is ignored for the crumb — Posted sort must never paint date-only 0d
  // when a pull clock exists.
  const now = new Date(2026, 8, 1, 12, 0, 0).getTime(); // local Sep 1
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted: "2026-09-01T11:19:00Z" },
      Date.parse("2026-09-01T12:00:00Z"),
      { sortKey: "date" },
    ),
    "41m",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted: "2026-08-31T11:50:00Z" },
      Date.parse("2026-09-01T12:00:00Z"),
      { sortKey: "date" },
    ),
    "1d 10m",
  );
  // Date-only posted (no pull) → day crumb.
  assert.strictEqual(
    jobListTrailingAgeLabel({ date_posted: "2026-08-30" }, now, { sortKey: "date" }),
    "2d",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted_fallback: "2026-08-30", date_posted_source: "discovered_at" },
      now,
      { sortKey: "date" },
    ),
    "~2d",
  );
  // Same-day date-only with no pull → 0d (only acceptable when pull missing).
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted: "2026-09-01" },
      now,
      { sortKey: "date" },
    ),
    "0d",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        date_posted_fallback: "2026-09-01",
        date_posted_source: "discovered_at",
      },
      now,
      { sortKey: "date" },
    ),
    "~0d",
  );
  // Undated → empty.
  assert.strictEqual(
    jobListTrailingAgeLabel({ title: "no dates" }, now),
    "",
  );
  // Pull-only → minute crumb (Realign-like).
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { created_at: "2026-09-01T11:19:00Z" },
      Date.parse("2026-09-01T11:47:00Z"),
    ),
    "28m",
  );
  // HARD REGRESSION LOCK: pull 28m ago + posted date-only today → 28m NOT 0d
  // (under default AND under Posted sort — crumb ignores sortKey).
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        created_at: "2026-09-01T11:32:00Z",
        date_posted: "2026-09-01",
      },
      Date.parse("2026-09-01T12:00:00Z"),
    ),
    "28m",
    "default: pull 28m + date-only today must be 28m not 0d",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        created_at: "2026-09-01T11:32:00Z",
        date_posted: "2026-09-01",
      },
      Date.parse("2026-09-01T12:00:00Z"),
      { sortKey: "date" },
    ),
    "28m",
    "Posted sort must still show pull 28m — never date-only 0d when pull exists",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        created_at: "2026-09-01T11:32:00Z",
        date_posted: "2026-09-01",
      },
      Date.parse("2026-09-01T12:00:00Z"),
      { sortKey: "posted" },
    ),
    "28m",
    "sortKey=posted must still show pull 28m",
  );
  // Older posted still yields to pull for the list crumb.
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        created_at: "2026-09-01T11:50:00Z",
        date_posted: "2026-08-30",
      },
      Date.parse("2026-09-01T12:00:00Z"),
    ),
    "10m",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        created_at: "2026-09-01T11:50:00Z",
        date_posted: "2026-08-30",
      },
      Date.parse("2026-09-01T12:00:00Z"),
      { sortKey: "date" },
    ),
    "10m",
  );
  // Timed posted stamp (no pull).
  const timedNow = Date.parse("2026-09-01T12:00:00Z");
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted: "2026-09-01T06:48:00Z" },
      timedNow,
      { sortKey: "date" },
    ),
    "5h 12m",
  );
  // Sub-minute timed → <1m (never 0m).
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted: "2026-09-01T11:59:30Z" },
      timedNow,
      { sortKey: "date" },
    ),
    "<1m",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted: "2026-09-01T12:00:00Z" },
      timedNow,
      { sortKey: "date" },
    ),
    "<1m",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { created_at: "2026-09-01T11:59:30Z" },
      timedNow,
      { sortKey: "pulled" },
    ),
    "<1m",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      { date_posted: "2026-08-23" },
      now,
      { sortKey: "date" },
    ),
    "1w 2d",
  );
  // Realign-shaped: date-only posted tomorrow/today + timed pull → minutes.
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        created_at: "2026-09-03T00:32:00.000Z",
        date_posted: "2026-09-03",
      },
      Date.parse("2026-09-03T01:00:00.000Z"),
    ),
    "28m",
  );
  // discovered_at / first_seen also count as pull clock.
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        discovered_at: "2026-09-01T11:32:00Z",
        date_posted: "2026-09-01",
      },
      Date.parse("2026-09-01T12:00:00Z"),
      { sortKey: "date" },
    ),
    "28m",
  );
  assert.strictEqual(
    jobListTrailingAgeLabel(
      {
        first_seen: "2026-09-01T11:32:00Z",
        date_posted: "2026-09-01",
      },
      Date.parse("2026-09-01T12:00:00Z"),
      { sortKey: "posted" },
    ),
    "28m",
  );
}

// Pulled sort: newest created_at first; ages would descend top→bottom.
assert.deepStrictEqual(
  orderPulled([
    {
      id: "older-pull",
      created_at: "2026-09-01T11:03:00Z",
      date_posted: "2026-09-01",
    },
    {
      id: "fresh-pull",
      created_at: "2026-09-01T11:45:00Z",
      date_posted: "2026-08-30",
    },
    {
      id: "mid-pull",
      created_at: "2026-09-01T11:15:00Z",
      date_posted: "2026-09-01",
    },
  ]),
  ["fresh-pull", "mid-pull", "older-pull"],
);
{
  const now = Date.parse("2026-09-01T12:00:00Z");
  const jobs = [
    { id: "a", created_at: "2026-09-01T11:45:00Z", date_posted: "2026-08-30" },
    { id: "b", created_at: "2026-09-01T11:03:00Z", date_posted: "2026-09-01" },
    { id: "c", created_at: "2026-09-01T11:59:40Z", date_posted: "2026-09-01" },
  ].sort(compareByPulled);
  assert.deepStrictEqual(
    jobs.map((j) => jobListTrailingAgeLabel(j, now, { sortKey: "pulled" })),
    ["<1m", "15m", "57m"],
  );
}

{
  const now = Date.parse("2026-09-01T08:29:00Z");
  const pulled = jobPulledDisplayLine(
    { created_at: "2026-09-01T06:15:00Z" },
    now,
  );
  // Absolute mm/dd/yy + 12h AM/PM; relative compact crumbs (no ago / seconds).
  assert.match(pulled, /^Pulled \d{2}\/\d{2}\/\d{2} \d{1,2}:\d{2} (AM|PM) · 2h 14m$/);
  assert.doesNotMatch(pulled, /ago|minute|second|hour/i);
  assert.strictEqual(
    jobPostedDisplayLine(
      { date_posted: "2026-08-30" },
      new Date(2026, 8, 1, 12, 0, 0).getTime(),
    ),
    "Posted 08/30/26 · 2d",
  );
  // Date-only posted today: absolute only — no `0d`.
  assert.strictEqual(
    jobPostedDisplayLine(
      { date_posted: "2026-09-01" },
      new Date(2026, 8, 1, 18, 0, 0).getTime(),
    ),
    "Posted 09/01/26",
  );
  assert.match(
    jobPostedDisplayLine(
      { date_posted: "2026-08-30T14:02:00Z" },
      Date.parse("2026-09-01T17:07:00Z"),
    ),
    /^Posted \d{2}\/\d{2}\/\d{2} \d{1,2}:\d{2} (AM|PM) · /,
  );
  assert.doesNotMatch(
    jobPostedDisplayLine(
      { date_posted: "2026-08-30T14:02:00Z" },
      Date.parse("2026-09-01T17:07:00Z"),
    ),
    /ago|minute|second|hour|day/i,
  );
  assert.strictEqual(
    jobPostedDisplayLine(
      { date_posted_fallback: "2026-08-30", date_posted_source: "discovered_at" },
      new Date(2026, 8, 1, 12, 0, 0).getTime(),
    ),
    "Posted ~08/30/26 · 2d",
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
  assert.doesNotMatch(lines.pulled, /ago|minute|second/i);
  assert.doesNotMatch(lines.posted, /ago|minute|second/i);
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
  const sortedPosted = vm.runInContext("sortItems", ctx)([
    { id: "no-date", created_at: "2026-08-05T12:00:00Z" },
    { id: "old", date_posted: "2026-07-28" },
    { id: "newest", date_posted: "2026-08-05T08:00:00Z" },
    { id: "mid", date_posted: "2026-08-01" },
  ], "date").map(j => j.id);
  // Undated last — created_at must not float "no-date" above real posted dates.
  assert.deepStrictEqual(sortedPosted, ["newest", "mid", "old", "no-date"], file);

  const sortedPulled = vm.runInContext("sortItems", ctx)([
    { id: "old-pull", created_at: "2026-08-05T10:00:00Z", date_posted: "2026-08-05" },
    { id: "new-pull", created_at: "2026-08-05T12:00:00Z", date_posted: "2026-08-01" },
    { id: "mid-pull", created_at: "2026-08-05T11:00:00Z", date_posted: "2026-08-05" },
  ], "pulled").map(j => j.id);
  assert.deepStrictEqual(sortedPulled, ["new-pull", "mid-pull", "old-pull"], file);
}

console.log("ok: job sort tests passed");
