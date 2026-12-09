# live-count-top-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **since** — 2026-12-07T11:33-05:00

## Intent

"N new jobs" counts only arrivals that Show puts at the top of the list. A resurfaced older job is placed by date silently, like a filtered-out arrival, so the chip and "since last visit" never contradict each other.

## Hypothesis

If `liveFreshIds` also requires `created_at` ≥ the newest `created_at` already in the list (the list is sorted newest first by `created_at`), then:
- A8a goes from "1 new job" (Show put the job at index 1259) to no chip, with the job placed by date;
- A8b stays unchanged.

This holds without breaking the A1–A7, A9, B and C1 counts (every fixture arrival is created "now", above the list's newest row).

Belief this fork changes (forks only): n/a — change node from the measure node.

## Metric

- **name** — A8a chip text and landed index for a new id with `created_at` 2026-11-20; A8b notice count.
- **baseline** — "1 new job", index 1259; notice 459 unchanged (pills-audit Results).
- **target** — no chip; job listed (index ≥ 0); notice unchanged.
- **guardrail** — group A otherwise unchanged (A1–A7, A9, B1, B2, C1 pass); CLS 0; tests pass.
- **repeat** — `reset.sh && matrix.py n4-top --no-shots --only A`

## Change

`portal.js`:
- `liveFreshIds(upserts, inList, shownNow, newest)` skips arrivals whose `created_at` is below `newest`.
- `newVisibleIds` passes `state.catalog[0].created_at`, the list's newest row.

Arrivals older than that row merge silently: the existing "no visible fresh, no viewport touch" path, with the scroll anchor kept. With a chip pending, they land with Show.

`test_portal_pills.js` pins the floor, including undated rows and the empty-list case.

Documented rule: every job the chip counts sits at the top after Show. Once created after the visit mark, it is also inside "since last visit", so neither pill invents a job the other contradicts.

## Evidence

Verdict: pass.
- A8a went from "1 new job" (Show put it at index 1259) to no chip, with the job listed at index 1259 (by date).
- A8b stayed at 459.
- Group A: 57 pass / 3 fail → 58 pass / 2 fail. The remaining failures, D5b and E3b, are separate defects with their own nodes.
- `node --check` OK; `test_portal_pills.js` ok.

## Results (immutable)

`reset.sh && matrix.py n4-top --no-shots --only A` → `/tmp/portal-pills/n4-top.log`:

```
PASS A8a | old-created arrival (before last visit): not announced as a new job at the top | exp no '1 new job' chip; job listed by date | got [None, 1259]
PASS A8b | old-created arrival: 'since last visit' unchanged | exp 459 | got 459
FAIL D5b | visible again: chip catches up at once | exp ['2 new jobs', '<= 3 s'] | got ['2 new jobs', 5.14]
FAIL E3b | Show has a clear accessible name (says what it shows) | exp Show 2 new jobs | got Show
TOTAL pass 58 fail 2
```

Baseline (pills-audit): `FAIL A8a ... got ['1 new job', 1259]`, group A 57/3 after node 1.

## Addendum
