# count-format-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal_extras.js`, `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **since** — 2026-12-07T11:40-05:00

## Intent

Pill counts of 1,000 or more read with a thousands separator: the notice, its "M match filters" note, the bar's "N new" button and the live chip.

## Hypothesis

If the counts go through `Number(n).toLocaleString("en-US")`, then E2a goes from "1204 new" to "1,204 new". Singular/plural copy (E1a–c) and `test_portal_extras.js` (`"1 new"`) stay unchanged.

## Metric

- **name** — E2a notice text with a 1,204-new mark.
- **baseline** — "1204 new" (pills-audit Results).
- **target** — "1,204 new"; E1a–c still pass.
- **guardrail** — `test_portal_extras.js` passes; CLS 0.
- **repeat** — `reset.sh && matrix.py n5-fmt --no-shots --only E`

## Change

- `portal_extras.js`: new `countText(n)` (`toLocaleString("en-US")`), used by `bannerModel` (count and the "match filters" note) and by the bar's `#ux-only-new` text.
- `portal.js` `paintLiveChip`: `n.toLocaleString("en-US")` in the "N new jobs" label.
- `test_portal_pills.js` pins "1,204 new", " · 1,000 match filters", "1 new" and the live label form.

## Evidence

Verdict: pass. E2a "1204 new" → "1,204 new"; E1 "1 new" unchanged; F4 0 errors. `test_portal_extras.js` ok, `test_portal_pills.js` ok, `node --check` both files OK. The live singular/plural rows (A1, A2) are re-run in the final matrix.

## Results (immutable)

`reset.sh && matrix.py n5-fmt --no-shots --only E` → `/tmp/portal-pills/n5-fmt.log`:

```
PASS E2a | notice count formatting for 1204 | exp 1,204 new | got 1,204 new
PASS E1 | notice singular | exp 1 new | got 1 new
PASS F4 | console errors beyond the baseline-known set | exp 0 | got []
TOTAL pass 3 fail 0
```

Baseline (pills-audit): `FAIL E2a ... got 1204 new`.

## Addendum
