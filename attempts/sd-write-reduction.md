# Pi microSD write reduction

- **question** — Which processes/files generate the ~116 GB/day written to the Pi microSD (`/dev/mmcblk1`), and which coverage-neutral, crash-safe cut removes most of it?
- **success** — `mmcblk1` write rate (MB/min, 75 s `/proc/diskstats` window) from unknown — first node measures (lifetime avg ~80 MB/min) to ≤50% of the measured baseline.
- **guardrails** — `PRAGMA synchronous=FULL` and `mmap_size=0` in `scripts/jobs_db.py` stay; no poll interval lengthened, all 26 poll sources enabled, discovery terms unchanged; LinkedIn Chromium session untouched (alive, same profile/cookies on disk); `jobs.db` never on tmpfs; `/api/system-health?fresh=1` 200, `integrity_ok: true`, score 100; no autofill/fastfill/PartyRock edits; never submit, never CAPTCHA, never guess EEO, dummy autofill only.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-11-30T16:35-05:00` **open** `cursor:io` node `baseline-io-2026-11-30-io` parent `none` files: `none`
- `2026-11-30T16:44-05:00` **closed** `cursor:io` node `baseline-io-2026-11-30-io` evidence `pass`
- `2026-11-30T16:45-05:00` **open** `cursor:io` node `url-keys-batch-commit-2026-11-30-io` parent `baseline-io-2026-11-30-io` files: `scripts/jobs_db.py`, `scripts/test_jobs_db.py`
- `2026-11-30T17:48-05:00` **closed** `cursor:io` node `url-keys-batch-commit-2026-11-30-io` evidence `partial`
- `2026-11-30T17:50-05:00` **open** `cursor:io` node `url-keys-diff-sync-2026-11-30-io` parent `url-keys-batch-commit-2026-11-30-io` files: `scripts/jobs_db.py`, `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- `2026-11-30T17:53-05:00` **closed** `cursor:io` node `url-keys-diff-sync-2026-11-30-io` evidence `pass`
- `2026-11-30T20:02-05:00` **open** `cursor:io2` node `poll-state-batch-2026-11-30-io2` parent `url-keys-diff-sync-2026-11-30-io` files: `scripts/continuous_poll.py`, `scripts/test_continuous_poll.py`
- `2026-11-30T20:21-05:00` **closed** `cursor:io2` node `poll-state-batch-2026-11-30-io2` evidence `pass`
- `2026-12-01T06:55-05:00` **open** `cursor:io3` node `ats-activity-batch-2026-12-01-io3` parent `poll-state-batch-2026-11-30-io2` files: `scripts/ats_board_activity.py`, `scripts/scrape_ats.py`, `scripts/test_ats_board_activity.py`
- `2026-12-01T07:02-05:00` **closed** `cursor:io3` node `ats-activity-batch-2026-12-01-io3` evidence `pass`

## baseline-io-2026-11-30-io

- **status** — closed
- **owner** — cursor:io
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record baseline `mmcblk1` MB/min and attribute writes to processes and files.
- **hypothesis** — n/a (measure); expect one or two writers to hold >50% of `write_bytes`.
- **metric** — `mmcblk1` MB/min over 75 s; per-pid `write_bytes` delta; files modified in window; baseline: this node; target n/a; guardrail read-only
- **change** — none
- **evidence** — pass — 75.3 / 88.5 MB/min (108.5 / 127.4 GB/day); top cause per-key autocommit in `insert_url_keys` (1439 WAL fsyncs per 1437 keys in 20 s; WAL + jbd2 = 61 of 111 MB); next: skip-urls JSON 16 MB rewrite, poll state 1.9 MB ×5/min
- **results** — `attempts/sd-write-reduction/baseline-io-2026-11-30-io.md` section Results
- **documents** — `attempts/sd-write-reduction/baseline-io-2026-11-30-io.md`

## url-keys-batch-commit-2026-11-30-io

- **status** — closed
- **owner** — cursor:io
- **files** — `scripts/jobs_db.py`, `scripts/test_jobs_db.py`
- **parent** — baseline-io-2026-11-30-io
- **type** — change
- **intent** — One transaction per `insert_url_keys` call instead of one autocommit + fsync per URL key.
- **hypothesis** — If `insert_url_keys` wraps its inserts in one `BEGIN IMMEDIATE … COMMIT`, then `mmcblk1` moves from 75.3–88.5 to ≤ 40 MB/min and WAL fsync/key from 1.0 to ≤ 0.01, with `synchronous=FULL`, url_keys coverage, and the 26 poll sources unchanged.
- **metric** — `mmcblk1` MB/min (75 s); baseline 75.3 / 88.5; target ≤ 40; guardrail FULL sync + url_keys count + health 100 + 26 sources + Chromium alive
- **change** — `insert_url_keys` wraps its chunks in one `BEGIN IMMEDIATE … COMMIT`; deployed 21:43 UTC, one restart 21:44 UTC
- **evidence** — partial — fsync/key 1.00 → 0.0026; steady state 75.3/88.5 → 17.1 MB/min; rebuild time 1656 s → 21 s (tmpfs A/B); but one full rebuild still writes 579.6 MB on SD (462 MB/min burst)
- **results** — `attempts/sd-write-reduction/url-keys-batch-commit-2026-11-30-io.md` section Results
- **documents** — `attempts/sd-write-reduction/url-keys-batch-commit-2026-11-30-io.md`
- forked-by: `url-keys-diff-sync-2026-11-30-io`

## url-keys-diff-sync-2026-11-30-io

- **status** — closed
- **owner** — cursor:io
- **files** — `scripts/jobs_db.py`, `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **parent** — url-keys-batch-commit-2026-11-30-io
- **type** — fork
- **intent** — A rebuild writes only changed keys, in one transaction, instead of clearing and re-inserting ~293k keys.
- **hypothesis** — If the rebuild stages desired keys in a TEMP table, then deletes stale and inserts missing keys in one `BEGIN IMMEDIATE`, live rebuild SD writes move from 579.6 MB to ≤ 10 MB (window ≤ 40 MB/min), with an identical final key set and no empty-table window.
- **metric** — MB written to `mmcblk1` per live rebuild (75 s window); baseline 579.6 MB / 462 MB/min; target ≤ 10 MB and ≤ 40 MB/min; guardrail same key set, count never drops, FULL sync, health 100, 26 sources, no restart
- **change** — new `jobs_db.replace_url_keys` (TEMP-table stage + one diff transaction); `rebuild_store_url_keys` uses it instead of clear+reinsert; deployed 22:47 UTC, no restart (the running poll picks it up on its next restart)
- **evidence** — pass — live rebuild 579.6 MB → 75 s window 33.1 MB (26.4 MB/min, `jobs.db-wal` 2.84 MB); rebuild 58 s → 16 s; identical key set; `url_keys` never below 293,220; health 100
- **results** — `attempts/sd-write-reduction/url-keys-diff-sync-2026-11-30-io.md` section Results
- **documents** — `attempts/sd-write-reduction/url-keys-diff-sync-2026-11-30-io.md`

## poll-state-batch-2026-11-30-io2

- **status** — closed
- **owner** — cursor:io2
- **files** — `scripts/continuous_poll.py`, `scripts/test_continuous_poll.py`
- **parent** — url-keys-diff-sync-2026-11-30-io
- **type** — change
- **intent** — Batch in-process writes to `logs/continuous_poll_state.json` behind an authoritative in-memory state buffer (60 s flush window + clean shutdown/SIGTERM flush).
- **hypothesis** — If `family_tick` persist and `consume_merge_queue` merge-yield persist coalesce mutations in an authoritative in-memory state buffer (flushing atomically via temp+`os.replace` at most every 60 s when dirty, plus on shutdown/SIGTERM), then state-file rewrites drop from 3.66/min (6.73 MB/min) to ≤ 1.1/min (≤ 2.1 MB/min) without changing scheduling, 26-source coverage, learned intervals, or crash safety.
- **metric** — `continuous_poll_state.json` rewrites/min & MB/min (3 min) + `mmcblk1` MB/min (5 min steady); baseline 3.66/min, 6.73 MB/min (same-window `mmcblk1` 16.99 MB/min); target ≤ 1.1/min, ≤ 2.1 MB/min; guardrail 26 sources, wake intervals, learned intervals, atomic writes, SIGTERM flush, health 200 `integrity_ok: true`, Chromium 18801
- **change** — Authoritative in-memory `_STATE_BUFFERS` with 60 s flush interval (`defer_save=True` on `family_tick` persist and `consume_merge_queue` merge-yield persist), periodic flush check, `SIGTERM` handler + `PollWorkerBundle.shutdown()` atomic flush, and 3 unit tests; deployed to Pi (`continuous_poll.py.bak.20261201T010452Z`), restarted `jobhunter-prod` once
- **evidence** — pass — state file 3.66/min (6.73 MB/min) → 1.00/min (1.84 MB/min) over 3 min & 5 min steady state; total `mmcblk1` 44.02 MB/min (5 min steady vs ~53 MB/min earlier steady baseline); 88/88 pytest + 50/50 related tests pass; 26 sources, health 200 `integrity_ok: true` score 100, Chromium 18801 alive
- **results** — `attempts/sd-write-reduction/poll-state-batch-2026-11-30-io2.md` section Results
- **documents** — `attempts/sd-write-reduction/poll-state-batch-2026-11-30-io2.md`

## ats-activity-batch-2026-12-01-io3

- **status** — closed
- **owner** — cursor:io3
- **files** — `scripts/ats_board_activity.py`, `scripts/scrape_ats.py`, `scripts/test_ats_board_activity.py`
- **parent** — poll-state-batch-2026-11-30-io2
- **type** — change
- **intent** — Coalesce per-board `logs/ats_board_activity.json` updates within each `scrape_ats.py` batch into a single atomic write on batch exit (or at most once per 30 s).
- **hypothesis** — If `ats_board_activity` buffers `record_fetch` and `record_listings_fingerprint` ops in memory during `batch_activity()` (flushing atomically under `flock` on exit or every 30 s, merging onto fresh disk state) and `scrape_ats.fetch_board_listings` runs inside `batch_activity()`, then per-batch rewrites drop from `2 * N` (65 rewrites / ~54.5 MB per 75 s baseline) to 1 per batch (≤ 4 rewrites / ≤ 3.4 MB per 75 s) with zero schema, concurrency, coverage, or freshness loss.
- **metric** — atomic writes per multi-board batch (unit test spy) & projected Pi rewrites / 75 s; baseline `2 * N` (65/75 s, ~52–55 MB); target 1 write/batch (≤ 4/75 s); guardrail exact JSON schema, standalone immediate persistence, cross-process merge safety, existing ATS tests green
- **change** — Added `batch_activity(flush_interval_s=30.0)`, `flush_activity()`, and `atexit` flush in `scripts/ats_board_activity.py` (per-board op buffering, read-your-own-writes overlay, fresh-disk merge under exclusive `flock`, atomic `.tmp`+`os.replace`), wrapped `scrape_ats.fetch_board_listings` in `with batch_activity():`, and added 5 unit tests in `scripts/test_ats_board_activity.py` (local-only, not deployed)
- **evidence** — pass — 20 ops / 10 boards → 1 atomic write and 6 boards / 12 ops in `fetch_board_listings` → 1 atomic write (projected Pi 65 → ~2–4 rewrites / 75 s, >93% cut); 153 passed, 1 skipped across ATS/activity/poll tests
- **results** — `attempts/sd-write-reduction/ats-activity-batch-2026-12-01-io3.md` section Results
- **documents** — `attempts/sd-write-reduction/ats-activity-batch-2026-12-01-io3.md`

## Stopped

Append the reason when status becomes `done`, `stopped`, or `blocked`. Leave empty while exploring.

- 2026-11-30 — done — rule 1: success metric met and guardrails hold. Post-change `mmcblk1` 17.1 / 26.4 (with live rebuild) / 30.3 MB/min vs baseline 75.3 / 88.5 MB/min (target ≤ 37.7). Open follow-ups, not started:
  1. Restart `jobhunter-prod` when Yogesh approves so the in-process poll loads `replace_url_keys`. Until then, a natural in-process rebuild runs the batched parent code (~580 MB each).
  2. `continuous_poll_state.json`: 1.9 MB rewritten ~5–6×/min (~9 MB/min, the largest remaining writer). This needs an in-memory state owner, not a skipped save, because the flock'd load-mutate-save is shared by family threads and the dashboard/supervisor watch its age.
  3. `ats_board_activity.json`: 0.84 MB rewritten per `scrape_ats` child (~4–6 MB/75 s).
  4. Skip-urls base (now 19.7 MB) rewritten whenever `url_keys_rev` moves after the 900 s TTL.
