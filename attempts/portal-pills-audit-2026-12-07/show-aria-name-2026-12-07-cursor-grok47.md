# show-aria-name-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal_extras.js`, `dashboard/test_portal_pills.js`
- **since** — 2026-12-07T11:46-05:00

## Intent

A screen reader hears what each pill button does, not a bare "Show". The visible text stays "Show" / "Show all" / "Refresh", so the 20px pill visuals do not change, and every accessible name starts with the visible word (label-in-name).

## Hypothesis

If the buttons get `aria-label`s, then:
- E3b goes from "Show" to "Show 2 new jobs";
- the new checks E3d/E3e go from "Show" / "Show all" to "Show only the N new jobs" / "Show all jobs".

The labels are: live "Show N new jobs", "Show list updates", "Refresh the job list"; notice "Show only the N new jobs" / "Show all jobs".

This holds without breaking E3a/E3c (role, × name, Tab order, Enter) or CLS 0.

## Metric

- **name** — accessible name (`aria-label` or text) of the live Show button (E3b) and of the notice toggle (E3d before / E3e while filtered).
- **baseline** — measured in this node with the matrix that has E3d/E3e (run `n6-before`).
- **target** — E3b "Show 2 new jobs"; E3d "Show only the N new jobs"; E3e "Show all jobs".
- **guardrail** — E3a, E3c and A9a–e pass; CLS 0; visible text unchanged.
- **repeat** — `reset.sh && matrix.py n6-{before,after} --no-shots --only A`

## Change

- `portal.js` `paintLiveChip`:
  - Show gets `aria-label` "Show " + label (e.g. "Show 2 new jobs", "Show 1,204 new jobs"), or "Show list updates" for the quiet chip.
  - Refresh gets "Refresh the job list".
- `portal_extras.js`:
  - `bannerModel` adds `name`: "Show only the N new job(s)", where N is the matched count the filtered list will show; "Show all jobs" when on; "Loading new jobs" while loading.
  - `paintBanner` writes it as `aria-label` (it is in the paint key); `paintBannerLoading` sets the loading name.
- Visible text is unchanged ("Show" / "Show all" / "Refresh"), so the visuals and CLS are unchanged.
- `test_portal_pills.js` pins all the names.

## Evidence

Verdict: pass.
- E3b "Show" → "Show 2 new jobs".
- E3d "Show" → "Show only the 459 new jobs".
- E3e "Show all" → "Show all jobs".
- Guardrails held: E3a, E3c, A9a–e and every CLS row pass (0).
- Group A 58/4 → 61/1. The remaining D5b has its own node.

## Results (immutable)

Before (`matrix.py n6-before --no-shots --only A` → `/tmp/portal-pills/n6-before.log`):

```
FAIL E3d | notice Show has a clear accessible name | exp Show only the 459 new jobs | got Show
FAIL E3e | notice 'Show all' accessible name | exp Show all jobs | got Show all
PASS E3a | live chip role=status (polite), × named 'Dismiss' | exp ['status', 'Dismiss'] | got ['status', 'Dismiss']
FAIL E3b | Show has a clear accessible name (says what it shows) | exp Show 2 new jobs | got Show
PASS E3c | Tab order Show then ×; Enter on Show lands the jobs | exp ['dismiss', 1276, None] | got ['dismiss', 1276, None]
TOTAL pass 58 fail 4
```

After (`matrix.py n6-after --no-shots --only A` → `/tmp/portal-pills/n6-after.log`):

```
PASS E3d | notice Show has a clear accessible name | exp Show only the 459 new jobs | got Show only the 459 new jobs
PASS E3e | notice 'Show all' accessible name | exp Show all jobs | got Show all jobs
PASS E3a | live chip role=status (polite), × named 'Dismiss' | exp ['status', 'Dismiss'] | got ['status', 'Dismiss']
PASS E3b | Show has a clear accessible name (says what it shows) | exp Show 2 new jobs | got Show 2 new jobs
PASS E3c | Tab order Show then ×; Enter on Show lands the jobs | exp ['dismiss', 1276, None] | got ['dismiss', 1276, None]
PASS A9a..A9e, A1e/A2f/B1b CLS 0
FAIL D5b | visible again: chip catches up at once | exp ['2 new jobs', '<= 3 s'] | got ['2 new jobs', 5.14]
TOTAL pass 61 fail 1
```

## Addendum
