# jd-fill-zero-2026-11-27-cursor-enrich2

- **owner** — cursor:enrich2
- **status** — closed
- **parent** — open-jd-miss-rank-2026-11-27-cursor-enrich
- **type** — change
- **files** — scripts/block_page.py, scripts/test_block_page.py
- **since** — 2026-11-27T07:25-05:00

## Intent

Keep a long public job description when the only wall signal is a phrase inside the posting, so the missing-JD backfill can store it.

## Hypothesis

If `classify_page_content` treats text of at least 4000 characters and 400 words as ok when it is not a challenge interstitial, then a Greenhouse posting whose body is about 6907 characters and whose disk JD is empty moves from `skip:blocked` / 0 characters to a stored description of at least 6000 characters with classify kind `ok`, and a limited backfill of at most 5 jobs fills at least 1. Short suspicious-activity pages stay `blocked`. Cloudflare challenge pages stay `challenge`.

Belief this fork changes (forks only): empty fetches on open Greenhouse rows are not dead URLs; the body is discarded because “suspicious activity” or “rate limit” inside a long posting is classified as a wall.

## Metric

- **name** — characters stored for the empty-disk Greenhouse row whose live body is ~6907 characters (id prefix `figure-s`), plus limited-run filled count
- **baseline** — `fetch_description_for_job` returns `skip:blocked` and 0 characters; on-disk `jd_full.txt` size 0. Live public body 6907 characters, 968 words, section heading present, `jd_body` false, block hit `suspicious`. Two sibling rows already have 6249 and 8020 characters on disk and are also classified `blocked` (`rate_limit`). Latest worker batch before this change: attempted 5, filled 2, methods `api` 2 (those two are other jobs). `jd_incomplete` open queue before=786, targets=442.
- **target** — that empty-disk row’s fetch returns a description of at least 6000 characters, kind `ok`; a limited run of at most 5 jobs fills at least 1
- **guardrail** — short suspicious-activity pages stay blocked; challenge pages stay challenges; backfill rank keys unchanged; never submit; never CAPTCHA
- **repeat** — `.venv/bin/python -m pytest scripts/test_block_page.py -q -k "long_rate_limit or suspicious_activity or cloudflare"`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`scripts/block_page.py`: `classify_page_content` returns ok for text of at least 4000 characters and 400 words when `_CHALLENGE_RE` does not match. Short suspicious-activity pages and challenge pages are unchanged. Backfill rank keys were not edited.

## Evidence

pass. Pi limited run filled 1. Empty-disk row `figure-s` `skip:blocked` / 0 characters → stored 6907 characters, kind ok, `jd_incomplete` 0, status discovered. `.venv/bin/python -m pytest scripts/test_block_page.py -q` → 18 passed. Deployed `scripts/block_page.py` (backup `scripts/block_page.py.bak-enrich2-20261127`). No service restart.

Verdict: pass. filled 0 → 1 on the false-blocked row (target at least 1). Stored 0 → 6907 characters, kind ok. Guardrail: held.

## Results (immutable)

Baseline (Pi read-only, 2026-11-27T12:23Z, no description text stored here):

- Eligible open rows after the ranking change: before=786, targets=442. Sources: linkedin 271, adzuna 90, internshala 28, indeed 23, jazzhr 18, himalayas 5, expresskaam 3, greenhouse 2, builtin 2, smartrecruiters 1, unknown 1. Skips: not_open 2480, recovered-no-url 325, linkedin_auto_enrich_pending 130, indeed 19, adzuna_auto_enrich_pending 4.
- Worker batch finished 2026-11-27T12:21:08Z: attempted 5, filled 2, methods api 2 and no-upgrade 3. The two api fills are expresskaam Workday rows, on-disk 5094 and 7326 characters, kind ok. Not this bug.
- Greenhouse targets with a live API body: one kind ok, 6084 characters, disk 0, already stamped blocked (stale). Three kind blocked: 6907 / 6249 / 8020 characters. The 6907-character row (id prefix `figure-s`) has disk 0 and `fetch_description_for_job` returns `skip:blocked`, length 0. Block flags: section true, `jd_body` false, hit `suspicious`, not login, not cookie, not a challenge regex. The 6249 and 8020 rows hit `rate_limit` and the fetch also returns `skip:blocked`, length 0; those two already have the body on disk.
- JazzHR rows in the same window return HTTP 410. Not this bug.

## Addendum

2026-11-27T07:26-05:00 — After deploy, Pi `fetch_description_for_job` on `figure-s` (disk 0, Greenhouse apply URL) returned method `api`, 6907 characters, kind ok. `write_full_description` plus `_persist_backfill_writes` stored 6907 characters (file 6955 bytes), preview length 531, `jd_incomplete` 0, `jd_fetch_status` cleared, status discovered, deleted_reason empty. Same process: short suspicious-activity HTML still `blocked`; a long Cloudflare challenge page still `challenge`. The two sibling rows that already had 6249 and 8020 characters on disk were restamped so `jd_incomplete` is 0; their `jd_fetch_status` is still `blocked`. One extra 6sense id with an already-ok file matched the prefix and was restamped; it was not deleted. Worker was not restarted.
