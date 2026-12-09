# slug-patterns-lite-2026-11-24-composer

- **owner** — cursor:composer/2
- **status** — closed
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **files** — `scripts/ats_slug_patterns.py`, `scripts/poll_units.py`, `scripts/scrape_ats.py`
- **since** — 2026-11-24T11:58-05:00

## Intent

Load ATS slug regexes without importing scrape_ats (bs4) on the due-check path.

## Hypothesis

If `poll_units._load_slug_patterns` imports `ats_slug_patterns` only, a cold due-check drops `active_slugs_from_db` cumulative from ~0.49s to ≤0.05s with the same active set.

Belief this fork changes: `_load_slug_patterns` pulled all of scrape_ats including bs4.

## Metric

- **name** — cProfile `active_slugs_from_db` cum on Pi freeze at 12:30Z (subprocess)
- **baseline** — ~0.488s via scrape_ats import chain
- **target** — ≤0.05s; health 200; jobs unchanged
- **guardrail** — no autofill; `SLUG_PATTERNS` keys unchanged
- **repeat** — cProfile block in Results

## Change

New `scripts/ats_slug_patterns.py`; scrape_ats re-exports same dict.

## Evidence

partial. `_load_slug_patterns` cum **0.005082s** (import fixed). `active_slugs_from_db` cum **0.259445s** (target ≤0.05; SQL+regex scan still dominates). `_due_ats_units` **0.753s** subprocess. health ok, jobs 37537.

## Results (immutable)

```text
slug_patterns_load_s 0.002431 n=13
active_slugs_from_db n=1 cum=0.259445s
_load_slug_patterns n=1 cum=0.005082s
```

Rsync `ats_slug_patterns.py`, `poll_units.py`, `scrape_ats.py`; prod restart; health ok.

## Addendum