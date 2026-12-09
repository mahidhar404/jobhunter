# html-backfill-2026-12-01-grok

- **owner** — cursor:jd-backfill
- **status** — closed
- **parent** — greenhouse-html-2026-12-01-grok
- **type** — change
- **files** — `scripts/backfill_description_html.py`, `scripts/test_backfill_description_html.py`
- **since** — 2026-12-01T17:12-05:00

## Intent

Give open Greenhouse, Lever, and Ashby jobs a sanitized HTML sidecar so detail panes can show lists and headings before the next scrape.

## Hypothesis

If a rate-limited batch writes `resumes/<id>/jd_html.txt` for open Greenhouse, Lever, and Ashby jobs that lack it, using the existing scrape fetch helpers and `write_description_html`, then Twilio (when that posting is still public) and the rest of the batch gain a structural tag, from 0 new sidecars to the batch write count, without changing `jobs.db`.

Belief this fork changes (forks only): n/a — root of this backfill; parent stored HTML only on new fetches.

## Metric

- **name** — sidecars written for open greenhouse/lever/ashby jobs that lacked `jd_html.txt`
- **baseline** — 0 (this run starts with no backfill writes; existing open jobs have plain text only)
- **target** — at least 1 write when a live open posting is fetched, batch ≤ 100, Twilio sidecar contains `<h` or `<li` or `<p` if Twilio is an open greenhouse/lever/ashby job and the public posting still returns structural HTML
- **guardrail** — `data/jobs.db` mtime unchanged; written fragments have no `<script` and no `onerror`/`onclick`; no submit, no CAPTCHA, no profile/credentials read
- **repeat** — `.venv/bin/python3 scripts/backfill_description_html.py --limit 50 --delay 0.7` on the Pi tree (`/home/yoges/job-hunter-staging`); `python3 -m unittest scripts/test_backfill_description_html.py`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`scripts/backfill_description_html.py` reads Pi `data/jobs.db` with `mode=ro`, fetches public Greenhouse job JSON, Lever board JSON, or Ashby board JSON through `scrape_ats.fetch_json` / `_description_html_pair` / `_lever_description_html`, and writes `resumes/<id>/jd_html.txt` via `write_description_html`. Missing `jd_full.txt` is filled from the fragment. Other job fields are not written. Delay is at least 0.4s (this run 0.7s). Limit is capped at 100. Misses append to `logs/description_html_backfill_miss.txt`.

## Evidence

Verdict: pass. Sidecars 0 → 39 (target ≥1, batch ≤100). Guardrail: held (`db_mtime_same=1`, Twilio fragment has no script or event-handler attributes).

## Results (immutable)

Local: `.venv/bin/python3 scripts/test_backfill_description_html.py` → 3 tests OK (URL classify, read-only sqlite rejects INSERT, sidecar write strips to allowlisted tags).

Pi probe (read-only): open jobs with greenhouse/lever/ashby on `job_url` or `apply_url`: greenhouse 696, lever 174, ashby 681. Open Twilio rows: `twilio-machine-learning-engineer-4` greenhouse `https://job-boards.greenhouse.io/twilio/jobs/8405831`; `twilio-senior-business-intelligence-engineer-2` is LinkedIn-only and was not fetched.

Pi command: `cd /home/yoges/job-hunter-staging && .venv/bin/python3 scripts/backfill_description_html.py --limit 40 --delay 0.7`

```
backfill wrote=39 miss=1 error=0 attempted=40 pending=1537 remaining=1497 open_ats=1538 db_mtime_same=1 stopped=-
twilio twilio-machine-learning-engineer-4 greenhouse wrote
```

First line was `wrote greenhouse twilio twilio-machine-learning-engineer-4`. One miss: `bpcs-software-engineer-ai-systems-and-developer` (no structural HTML; recorded in the miss file).

Twilio sidecar `resumes/twilio-machine-learning-engineer-4/jd_html.txt`: 12188 bytes, `<li` true, `<p` true, `<h` false, `<script` false, `onerror` false, `onclick` false. `jd_full.txt` already existed (11131 bytes) and was not the write target.

Continue (1497 still missing a sidecar):

`.venv/bin/python3 scripts/backfill_description_html.py --limit 50 --delay 0.7`

## Addendum

2026-12-01T17:23-05:00 continuation on the Pi (`ssh yoges@100.126.51.72`, tree `/home/yoges/job-hunter-staging`). Five batches, each `--limit 50 --delay 0.7`. No schema change. Script still opens `data/jobs.db` `mode=ro`. `db_mtime_same=0` on batches 1, 2, 4, and 5 because prod poll writes the db during the run; batch 3 stayed `db_mtime_same=1`. Fetch errors 0. No 429 stop.

| batch | wrote | miss | error | remaining |
| --- | --- | --- | --- | --- |
| 1 | 47 | 3 | 0 | 1447 |
| 2 | 39 | 11 | 0 | 1397 |
| 3 | 48 | 2 | 0 | 1347 |
| 4 | 47 | 3 | 0 | 1297 |
| 5 | 45 | 5 | 0 | 1247 |

Session wrote 226, miss 24, attempted 250. Sidecars from the closed node plus this addendum: 39 + 226 = 265. Still missing a sidecar: 1247 (`open_ats=1538`). Summaries are on the Pi in `/tmp/bf-html-{1,2,3,4,5}.out`.

Continue: `.venv/bin/python3 scripts/backfill_description_html.py --limit 50 --delay 0.7`

## Addendum

2026-12-01T18:42-05:00 continuation after the next SSH session died with "Connection reset by peer" (exit 255) during its batch 1. SSH retest to `yoges@100.126.51.72` returned `SSH_OK` on `orangepizero3w` with no Tailscale login URL. No `backfill_description_html.py` process was still running. Six batches, each a separate short SSH start of `.venv/bin/python3 -u scripts/backfill_description_html.py --limit 50 --delay 0.7` under `setsid nohup` from `/home/yoges/job-hunter-staging`, then a later short SSH to read the summary. No schema change. Script still opens `data/jobs.db` `mode=ro`. `db_mtime_same=0` on batches 1, 2, 5, and 6 because prod poll writes the db during the run; batches 3 and 4 stayed `db_mtime_same=1`. No 429 stop.

The script reported `pending=950` at the start of batch 1 (prior addendum remaining was 1247; `open_ats` 1538 → 1543).

| batch | wrote | miss | error | remaining |
| --- | --- | --- | --- | --- |
| 1 | 18 | 32 | 0 | 900 |
| 2 | 33 | 17 | 0 | 850 |
| 3 | 40 | 10 | 0 | 800 |
| 4 | 44 | 5 | 1 | 750 |
| 5 | 44 | 6 | 0 | 701 |
| 6 | 42 | 8 | 0 | 651 |

Session wrote 221, miss 78, error 1, attempted 300. Still missing a sidecar: 651 (`open_ats=1543`). Batch 4's single error had no `error …` stderr line, so it was a non-429 `TransientFetchError` and the batch continued. Spot-check `resumes/thinking-machines-lab-research-engineer-infrastructure-rl-infra-systems/jd_html.txt`: 4848 bytes, `<li` `<p` `<h` true, `<script` `onerror` `onclick` false. Summaries are on the Pi in `/tmp/bf-html-c{1,2,3,4,5,6}.out`.

Continue: `.venv/bin/python3 scripts/backfill_description_html.py --limit 50 --delay 0.7`

## Addendum

2026-12-01T17:48-05:00 continuation on the Pi (`ssh yoges@100.126.51.72`, tree `/home/yoges/job-hunter-staging`). Six batches, each `--limit 50 --delay 0.7`, from pending 1247. No Tailscale auth wall. No schema change. Script still opens `data/jobs.db` `mode=ro`. `db_mtime_same=0` on all six because prod poll writes the db during the run. Fetch errors 0. No 429 stop. Misses rose (5, 17, 16, 13, 20, 32) but stayed under the error-spike stop (error ≥ 10, or error ≥ 5 and error > wrote).

| batch | wrote | miss | error | remaining |
| --- | --- | --- | --- | --- |
| 1 | 45 | 5 | 0 | 1197 |
| 2 | 33 | 17 | 0 | 1147 |
| 3 | 34 | 16 | 0 | 1097 |
| 4 | 37 | 13 | 0 | 1047 |
| 5 | 30 | 20 | 0 | 997 |
| 6 | 18 | 32 | 0 | 947 |

Session wrote 197, miss 103, error 0, attempted 300. Sidecars from the closed node plus both addenda: 265 + 197 = 462. Still missing a sidecar: 947 (`open_ats=1539`). Summaries are on the Pi in `/tmp/html-backfill-2026-12-01-b2.log`.

Continue: `.venv/bin/python3 scripts/backfill_description_html.py --limit 50 --delay 0.7`

## Addendum

2026-12-01T18:50-05:00 continuation. SSH retest returned `SSH_OK` on `orangepizero3w` with no Tailscale login URL. No backfill process was running. Live dry-run before this session: `pending=651` `remaining=650` `open_ats=1543` (the 947 figure was already reduced by the 18:42 addendum). Eight batches, each a separate short SSH start of `.venv/bin/python3 -u scripts/backfill_description_html.py --limit 50 --delay 0.7` under `setsid nohup` from `/home/yoges/job-hunter-staging`. No schema change. Script still opens `data/jobs.db` `mode=ro`. `db_mtime_same=0` on batches 1, 2, 3, and 6 (prod poll); batches 4, 5, 7, and 8 stayed `db_mtime_same=1`. No 429 stop.

| batch | wrote | miss | error | remaining |
| --- | --- | --- | --- | --- |
| 1 | 41 | 9 | 0 | 601 |
| 2 | 43 | 6 | 1 | 551 |
| 3 | 32 | 17 | 1 | 502 |
| 4 | 37 | 9 | 4 | 453 |
| 5 | 32 | 12 | 6 | 407 |
| 6 | 28 | 15 | 7 | 363 |
| 7 | 23 | 20 | 7 | 320 |
| 8 | 26 | 14 | 10 | 277 |

Session wrote 262, miss 102, error 36, attempted 400. Still missing a sidecar: 277 (`open_ats=1543`). Stopped after batch 8 because errors hit the spike rule (error ≥ 10). The errors are Ashby board slugs with spaces (`bioscope ai`, `grindr llc`, `merge labs`, `hippocratic ai`, `flowgen labs`): `urlopen` rejects the URL as containing control characters, `TransientFetchError` is counted, and those ids are not written to the miss file, so they stay pending and are retried. Spot-check `resumes/codametrix-senior-data-engineer/jd_html.txt`: 7776 bytes, `<li` true, `<script` `onerror` `onclick` false. Summaries are on the Pi in `/tmp/bf-html-d{1,2,3,4,5,6,7,8}.out`.

Continue only after those spaced Ashby slugs are skipped or encoded. Otherwise the next batches re-count the same errors and will spike again. Command when that is fixed: `.venv/bin/python3 scripts/backfill_description_html.py --limit 50 --delay 0.7`

## Addendum

2026-12-01T19:01-05:00 continuation after Ashby slug percent-encoding (`ashby-slug-encode-2026-12-01-grok`). Six batches on the Pi. Error spike gone. Queue drained.

| batch | wrote | miss | error | remaining |
| --- | --- | --- | --- | --- |
| 1 | 33 | 17 | 0 | 237 |
| 2 | 29 | 21 | 0 | 187 |
| 3 | 31 | 19 | 0 | 137 |
| 4 | 24 | 26 | 0 | 87 |
| 5 | 30 | 20 | 0 | 37 |
| 6 | 20 | 17 | 0 | 0 |

Session wrote 167, miss 120, error 0, attempted 287. Start pending 287. Remaining 0 (`open_ats` 1544). Logs: `/tmp/bf-html-e{1,2,3,4,5,6}.out`.

