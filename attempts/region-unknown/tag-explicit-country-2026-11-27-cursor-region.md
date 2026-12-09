# tag-explicit-country-2026-11-27-cursor-region

- **owner** — cursor:region
- **status** — closed
- **parent** — measure-open-unknown-2026-11-27-cursor-region
- **type** — change
- **files** — scripts/discovery_filters.py, scripts/test_region_unknown.py
- **since** — 2026-11-27T06:58-05:00

## Intent

Stamp `us` or `india` only when location, source, URL, or search term already says that country.

## Hypothesis

If `region_for_job` honors explicit US/India tokens in those four fields, and never treats Indiana or Indianapolis as India, then discovered `region_open.unknown` moves from 3853 to a lower count, discovered rows do not fall because of deletes, and ambiguous locations stay `unknown`.

Belief this fork changes (forks only): n/a — root. The measure node showed the actionable signal is an explicit country token, not a city guess.

## Metric

- **name** — discovered region_open unknown, us, india, and discovered total
- **baseline** — unknown 3853, us 8766, india 410, discovered 13029
- **target** — unknown < 3853; discovered total not lower because of deletes
- **guardrail** — Indiana/Indianapolis is not `india`; a location with no US or India token stays `unknown`; no job deletes
- **repeat** — `.venv/bin/python -m pytest scripts/test_region_unknown.py`; Pi read-only region_open query above

## Change

`scripts/discovery_filters.py`: Indianapolis is a US token; Indiana/Indianapolis are removed before India-word checks; `us:` search terms and United States/USA count as US; country hosts `adzuna.com` and `indeed.com` count as US; `adzuna.in`, `indeed.co.in`, `in.indeed.com`, and `internshala.com` count as India; a location that already names another country blocks that feed hint. Scrapers were left as-is (they do not rewrite Indiana into the word India).

Pi backfill used `jobs_db.transaction` and `json_set` on `payload_json.region` only when the new function returned `us` or `india` and the stored region was missing or `unknown`. 4837 rows updated. No deletes.

## Evidence

Verdict: pass. Discovered region_open unknown 3853 → 3677, us 8768 → 8942, india 410 → 412 (target unknown < 3853). Discovered 13031 → 13031. All rows 39549 → 39549. Guardrail: held.

## Results (immutable)

Tests: `.venv/bin/python -m pytest scripts/test_region_unknown.py scripts/test_india_poll_and_tagging.py scripts/test_discovery_filters.py -q` → 67 passed. Follow-up `.venv/bin/python -m pytest scripts/test_region_unknown.py -q` → 4 passed after the India Indeed host case.

Backfill (Pi `.venv`, `jobs_db.transaction`): wrote 4837. Immediately before: discovered us 8768, unknown 3853, india 410, total discovered 13031, all rows 39549. Immediately after: us 8942, unknown 3677, india 412, discovered 13031, all rows 39549. Indiana/Indianapolis strings retagged as india: 0.

Restart: `systemctl --user restart jobhunter-prod.service` once, from `active/running`, back to `active/running`. `GET /api/system-health?fresh=1` HTTP 200, `integrity_ok` true, `region_open` india 412, unknown 3677, us 8942.

Left unknown: LinkedIn rows with an empty location and recovered rows with no URL. Those fields do not say US or India. San Mateo, Remote, and bare `IN` with no country site stay unknown.

## Addendum
