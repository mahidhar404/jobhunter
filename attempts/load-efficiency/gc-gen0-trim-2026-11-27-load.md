# gc-gen0-trim-2026-11-27-load

- **owner** — cursor:load
- **status** — closed
- **parent** — state-parse-cache-2026-11-27-load
- **type** — change
- **files** — scripts/continuous_poll.py, scripts/test_continuous_poll.py
- **since** — 2026-11-27T06:41-05:00

## Intent

Free just-dropped scrape stdout without a full heap collection.

## Hypothesis

If `release_child_output_heap` calls `gc.collect(0)` instead of `gc.collect()`, an 18s GIL record that overlaps the end of an ATS batch shows that function at ≤ 4 samples and ≤ 10% (baseline 15/45, 33.3%), and enabled source ids stay the same.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — GIL samples in `release_child_output_heap` during an 18s record that overlaps the end of an ATS batch
- **baseline** — 15/45 (33.3%)
- **target** — ≤ 4 samples and ≤ 10%
- **guardrail** — enabled source ids unchanged, health 200, integrity_ok true, Chromium pid unchanged, poll process running
- **repeat** — `py-spy record -p <poll> -d 18 -r 40 -g --nonblocking --nolineno -f raw` while `scrape_ats.py` is running or has just exited

## Change

`release_child_output_heap` now calls `gc.collect(0)` and still calls `malloc_trim(0)`.

## Evidence

pass. 0/88 GIL samples in `release_child_output_heap` (0%) during an 18s record that included 4 `ats_batch` lines. Baseline 15/45 (33.3%). Guardrail: held.

Verdict: pass. `release_child_output_heap` 15/45 → 0/88 (target ≤ 4 and ≤ 10%). Guardrail: held.

## Results (immutable)

Deploy backup `scripts/continuous_poll.py.bak-20261127T064041`. `systemctl --user restart jobhunter-prod.service` once from SubState=running. NRestarts stayed 0. New poll pid 83813.

`GET /api/system-health?fresh=1` http=200 integrity_ok=True ok=True status=green.

Enabled ids before and after (26): adzuna, adzuna_us, ashby, bamboohr, breezy, builtin, expresskaam, expresskaam_in, greenhouse, himalayas, indeed, internshala, jazzhr, jobicy, lever, linkedin, personio, pinpoint, recruitee, remoteok, remotive, rippling, rss_feeds, smartrecruiters, teamtailor, workable.

Wake after restart: ats 15s, builtin 15s, feeds 30s, scouts 60s. Latest `start tick` lines say india=on, scout=on. Chromium pid 70285 still running (parent systemd, not the service).

Backoff interval_s moved on two VIP rows during the restart window (ashby 1200→2400, greenhouse 1200→2400). Every other source interval_s matched the pre-restart snapshot. No source id was removed. Those two fields are the existing unchanged-tick backoff, not a schedule edit.

py-spy 18s, rate 40, `--gil --nonblocking`, 88 samples, 0 errors. `release_child_output_heap` 0. `JSONDecoder.raw_decode` 1 (1.1%). Log grew 503 bytes and contained 4 `ats_batch` lines during the record, so serial ATS batches completed inside the window.

Local: `.venv/bin/python -m pytest scripts/test_continuous_poll.py -q` → 85 passed.

## Addendum

## Addendum
