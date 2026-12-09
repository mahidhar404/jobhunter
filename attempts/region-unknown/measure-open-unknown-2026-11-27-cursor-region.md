# measure-open-unknown-2026-11-27-cursor-region

- **owner** — cursor:region
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-11-27T06:57-05:00

## Intent

Count open regions and name which unknown rows already carry an explicit US or India signal.

## Hypothesis

If a read-only pass over Pi `data/jobs.db` groups discovered rows by region and by source, location, and URL host, then the unknown bucket and its explicit-country subset are known before any edit.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — discovered region_open counts
- **baseline** — this node is the baseline
- **target** — counts recorded, with the unknown split by whether location, source, URL, or search term already says US or India
- **guardrail** — read-only; counts and location strings only
- **repeat** — Pi `.venv` Python, `sqlite3.connect("file:/home/yoges/job-hunter-staging/data/jobs.db?mode=ro")`, `status='discovered'` grouped by `json_extract(payload_json,'$.region')`

## Change

none

## Evidence

Verdict: pass. Discovered region_open us 8766, unknown 3853, india 410 (discovered 13029). Guardrail: held (read-only).

## Results (immutable)

Command: SSH `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging/.venv/bin/python`, read-only URI on `data/jobs.db`. Same region expression as system health: empty region counts as `unknown`, `status='discovered'`.

- region_open: us 8766, unknown 3853, india 410
- discovered rows: 13029
- all rows: 39547 (us 29267, unknown 9738, india 542)
- unknown search_term: empty 3853, `us:` 0, `india:` 0
- unknown location: empty 3623, other text 228, Indiana/Indianapolis text 2 (`Indianapolis, Marion County`)
- unknown source: linkedin 1755 (empty location, `linkedin.com/jobs/view/<id>`), recovered 1670 (empty location and URL), adzuna 173 (host `adzuna.com`, `City, County` or neighborhood strings), jazzhr 183, greenhouse/ashby/other the rest
- URL token scan: no `adzuna.in` or `internshala.com` among unknowns; 2 `indeed.com` with location `IN`
- India-tagged rows whose location contains Indiana/Indianapolis and not a separate India word: 0

Bottleneck: most unknowns have no country token (empty LinkedIn location, recovered stubs). The explicit signal that is present is the US Adzuna host (`adzuna.com`, parallel to existing `adzuna.in` → india) plus state/city tokens that say Indiana rather than India. Bare cities that exist in more than one country, bare `IN`/`CA`/`IL`, and `Remote` without a country word stay unknown.

## Addendum
