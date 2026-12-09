# live-x-dismiss-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js` (new)
- **since** — 2026-12-07T10:45-05:00

## Intent

× on the live chip only hides it. The waiting jobs stay pending and are not lost. The chip comes back with the full total only when a job it did not show arrives, and the jobs land on Show, Refresh or reload.

## Hypothesis

If `dismissLiveChip` remembers the ids the chip was showing (instead of calling `applyPendingLive`), and `paintLiveChip` stays hidden while every countable arrival is in that set, then:
- matrix C1a goes from list 1271 to 1268 (unchanged) after ×;
- C1c goes from "1 new job" to "4 new jobs";

without breaking the other group-A rows, B1/B2, the CLS 0 rows or the "Job list changed" × (C3b).

Belief this fork changes (forks only): n/a — change node from the measure node.

## Metric

- **name** — C1a list size right after × on "3 new jobs"; C1c chip text after 1 more arrival.
- **baseline** — C1a 1271 (+3, jobs landed); C1c "1 new job" (from `pills-audit` Results).
- **target** — C1a = the list size before × (1268 in the baseline run, i.e. +0); C1c "4 new jobs"; C1b stays none; C1d Show lands all 4.
- **guardrail** — the rest of the matrix (groups A, B, C3, D) unchanged; CLS 0; `node --check`; `test_portal_pills.js` passes.
- **repeat** — `.venv/bin/python3 /tmp/portal-pills/matrix.py n1-xdismiss --no-shots --only A`

## Change

`portal.js`:
- new pure block "Live chip model": `liveFreshIds(upserts, inList, shownNow)` and `liveChipCovered(dismissed, freshIds)`;
- `newVisibleCount` → `newVisibleIds`; a pending delta keeps `freshIds`;
- `dismissLiveChip` now stores `liveDismissed` (the shown ids) instead of calling `applyPendingLive`;
- `paintLiveChip` stays hidden while `liveChipCovered`;
- `liveDismissed` is cleared when a delta lands, on a full catalog fetch, and on an empty delta;
- the "Job list changed" × is unchanged (keyed by revision).

New `dashboard/test_portal_pills.js` pins the count, the dismissal and "× never applies".

## Evidence

Verdict: pass.
- C1a: list after × went from 1271 (+3) to 1268 (+0), target 1268.
- C1c: "1 new job" → "4 new jobs".
- C1b (stays away) and C1d (Show lands all 4) pass.
- Guardrail held: group A is otherwise unchanged (57 pass; the 3 fails are the open defects A8a, D5b and E3b); CLS rows 0; `node --check`; tests pass.

## Results (immutable)

`/tmp/portal-pills/reset.sh && matrix.py n1-xdismiss --no-shots --only A` (log `n1-xdismiss.log`):

```
PASS C1a | × on '3 new jobs': only dismisses (list unchanged, jobs not added) | exp [None, 1268] | got [None, 1268]
PASS C1b | after ×, polls with no new jobs: chip stays away | exp None | got None
PASS C1c | after ×, 1 more arrives: chip returns with the updated total | exp 4 new jobs | got 4 new jobs
PASS C1d | Show after ×: all 4 land | exp 1272 | got 1272
FAIL A8a (open defect 3) | FAIL D5b (open defect 6) | FAIL E3b (open defect 5)
TOTAL pass 57 fail 3   (baseline group A: 55 pass, 5 fail)
```

- A1–A7, A9, B1, B2, D2–D5a, D7, D8, D4, C2 and C3: all pass, with the same values as the baseline.
- B1a anchor shift 0.0 px; A1e, A2f and B1b CLS 0.
- `node --check static/portal.js` OK; `node test_portal_pills.js` ok; `node test_portal_extras.js` ok.

## Addendum
