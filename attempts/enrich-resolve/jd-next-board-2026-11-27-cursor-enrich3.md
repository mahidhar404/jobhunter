# jd-next-board-2026-11-27-cursor-enrich3

- **owner** — cursor:enrich3
- **status** — closed
- **parent** — jd-fill-zero-2026-11-27-cursor-enrich2
- **type** — probe
- **files** — none
- **since** — 2026-11-27T07:43-05:00

## Intent

Store a real description for the largest incomplete board the backfill can still fetch.

## Hypothesis

If the existing missing-JD backfill runs with `--source linkedin --limit 5` and no rank or classify edit, then at least one empty-disk row in that batch stores a description of at least 5000 characters. Rows whose public guest page has no description stay unstored.

Belief this fork changes (forks only): LinkedIn is the largest remaining incomplete source, and the current fetcher already returns a long public description for an empty-disk row in the LinkedIn limit-5 set (read-only probe: api 6084 and api 5577, disk 0).

## Metric

- **name** — newly stored description count in that 5-job run, plus character length of each stored row
- **baseline** — LinkedIn open targets 270 (untried 190, fetch_failed 77, blocked 8). `jd_incomplete_open` 931. Empty-disk rows in the limit-5 set return text but are not stored yet (0 new files this session). LinkedIn-only fetch_failed probe: guest_none 17, open_usable 7, closed_usable 4, template 1.
- **target** — at least 1 newly stored description of at least 5000 characters
- **guardrail** — at most 5 jobs; never submit; never CAPTCHA; do not log or print cookie values or `li_at`; checkpoint stops that job; do not undo untried-first rank or the long-posting classify exemption; do not restart `jobhunter-prod`
- **repeat** — Pi `cd /home/yoges/job-hunter-staging && .venv/bin/python scripts/backfill_missing_jds.py --source linkedin --limit 5 --force`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

pass. LinkedIn limit-5 stored 3 descriptions: `tubescience-s` 6084 (api), `solace-data-sc` 5577 (api), `s-p-global` 8370 (linkedin_guest). Disk was 0; files now 6093 / 5585 / 8398 bytes; `jd_incomplete` false; status discovered. Two Ashby rows stamped `fetch_failed` with no file. `jd_incomplete_open` 931 → 928. Health HTTP 200, `integrity_ok` true, score 100. No service restart.

Verdict: pass. stored 0 → 3 (target at least 1, each at least 5000 characters). Guardrail: held.

## Results (immutable)

Baseline before the run (Pi, 2026-11-27T12:37Z, no description text):

- Health HTTP 200, `integrity_ok` true, score 100, `jd_incomplete_open` 931. `jobhunter-prod` ActiveState=inactive SubState=dead, while python still listened on `:8788`. CDP `127.0.0.1:18801` listening. Not restarted.
- Candidate scan: before=779, targets=435, skipped not_open 2481, recovered-no-url 325, linkedin_auto_enrich_pending 130, indeed 19, adzuna_auto_enrich_pending 4. Open targets by source: linkedin 270, adzuna 87, indeed 42, internshala 28, jazzhr 18, himalayas 5, expresskaam 1, builtin 1, smartrecruiters 1, unknown 1.
- LinkedIn targets 270: untried 190, fetch_failed 77, blocked 8. Shape: mixed untried 112, li-only untried 73, mixed fetch_failed 48, li-only fetch_failed 29, mixed blocked 8.
- LinkedIn-only fetch_failed guest probe (public jobs-guest, no cookie read), 29 rows: guest_none 17, open_usable 7, closed_usable 4, template 1 (mustache braces). Four open_usable rows returned `linkedin_guest` lengths 6150, 5283, 5849, 5835 on a later no-cookie `fetch_description_for_job` and were outside this limit-5 rank.
- Read-only top of the LinkedIn rank already returned api 6084 and api 5577 for two empty-disk rows. Not stored until the run below.

Run (Pi, no code edit, no restart):

`.venv/bin/python scripts/backfill_missing_jds.py --source linkedin --limit 5 --force`

attempted 5, filled 3, failed 2. Stored chars from `len(text)` and on-disk utf-8 strip: `tubescience-s` 6084 api, file 6093, `jd_incomplete` false, status discovered; `solace-data-sc` 5577 api, file 5585, `jd_incomplete` false, status discovered; `s-p-global` 8370 linkedin_guest, file 8398, `jd_incomplete` false, status discovered. Ashby `physical-i` and `solace-data-e`: playwright HTML 11848 bytes, method none, stamp `fetch_failed`, no `jd_full.txt`. No deleted_reason on the five. After: `jd_incomplete_open` 928. Health HTTP 200, `integrity_ok` true, score 100. Unit still inactive. No pytest (no product edit).

## Addendum
