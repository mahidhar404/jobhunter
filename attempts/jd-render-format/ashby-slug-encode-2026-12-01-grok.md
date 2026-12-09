# ashby-slug-encode-2026-12-01-grok

- **owner** — cursor:jd-ashby
- **status** — closed
- **parent** — html-backfill-2026-12-01-grok
- **type** — change
- **files** — `scripts/scrape_ats.py`, `scripts/backfill_description_html.py`, `scripts/test_backfill_description_html.py`
- **since** — 2026-12-01T18:54-05:00

## Intent

Percent-encode Ashby board slugs so spaced names fetch once, and record permanent URL failures as misses.

## Hypothesis

If Ashby job-board URLs percent-encode the slug and permanent URL failures are written to the miss file, then a slug with a space produces a URL containing `%20` and no raw space, and the next backfill batches stay under 10 errors while remaining pending drops or the leftovers are miss ids, without writing jobs.db.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — space-slug URL encoding, and backfill errors per 50-row batch versus remaining pending
- **baseline** — raw space in the Ashby board URL (urllib rejects it); remaining 277; last batch errors 10
- **target** — unit test URL is `bioscope%20ai` with no raw space; each resumed batch has error < 10; remaining is lower than 277 or the ids left are miss-file skips
- **guardrail** — jobs.db opened mode=ro by this script; never submit; never CAPTCHA; no profile PII
- **repeat** — `.venv/bin/python3 -m unittest scripts.test_backfill_description_html` and on the Pi `.venv/bin/python3 -u scripts/backfill_description_html.py --limit 50 --delay 0.7`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`ashby_board_url` percent-encodes the board slug (`quote` after `unquote`, safe `-._~`). Description backfill calls it. `scrape_ashby` calls it after `ashby_slug_is_pollable`, so raw spaces still stay out of poll. Permanent failures (invalid URL, `SlugNotFound`, HTTP 400/401/403/404/410) are appended to the miss file and are not counted as errors. Same-board permanent exceptions are cached for the rest of the batch.

## Evidence

pass. Space-slug URL `bioscope ai` → `.../bioscope%20ai` (no raw space). Six Pi batches error 0 (target < 10). Remaining 277 → 0. Guardrail held: backfill opened jobs.db mode=ro; no submit.

## Results (immutable)

Local: `.venv/bin/python3 scripts/test_backfill_description_html.py` → 5 tests OK, including `bioscope%20ai` and a ValueError recorded as miss with error=0. `scrape_ashby("p-1 ai")` still raises `SlugNotFound`.

Pi (`ssh yoges@100.126.51.72`, `/home/yoges/job-hunter-staging`): deployed `scripts/backfill_description_html.py` and inserted `ashby_board_url` into `scripts/scrape_ats.py` (backup `/tmp/scrape_ats.py.bak-ashby-encode`). Helper check printed `https://api.ashbyhq.com/posting-api/job-board/bioscope%20ai`. Six separate short SSH batches, `--limit 50 --delay 0.7`. No 429. `db_mtime_same=0` on batches 2–6 because prod poll wrote jobs.db; the script still reported it opened the db mode=ro.

| batch | wrote | miss | error | remaining |
| --- | --- | --- | --- | --- |
| 1 | 33 | 17 | 0 | 237 |
| 2 | 29 | 21 | 0 | 187 |
| 3 | 31 | 19 | 0 | 137 |
| 4 | 24 | 26 | 0 | 87 |
| 5 | 30 | 20 | 0 | 37 |
| 6 | 20 | 17 | 0 | 0 |

Start pending 287 (prior note had remaining 277). Session wrote 167, miss 120, error 0, attempted 287. Remaining 0. `open_ats` 1543 then 1544. Logs: `/tmp/bf-html-e{1,2,3,4,5,6}.out`. Batch 1 wrote `merge-labs-ml-research-scientist-computational-biophysics` (spaced Ashby slug). Batch 6 errors: none.

## Addendum
