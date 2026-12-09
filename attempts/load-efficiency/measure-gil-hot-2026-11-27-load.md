# measure-gil-hot-2026-11-27-load

- **owner** — cursor:load
- **status** — closed
- **parent** — store-tombstone-identity-keys-2026-11-25-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-27T06:38-05:00

## Intent

Name the hottest job-hunter CPU path on the live Pi without touching LinkedIn Chromium or claimed files.

## Hypothesis

A read-only sample of load, RSS, and py-spy GIL stacks names one function that is pure overhead and one repeated parse, without a product edit.

## Metric

- **name** — GIL leaf share in an 18s `py-spy record --gil` of the poll process, plus two `load_state` wall times on the live state file
- **baseline** — this node
- **target** — both numbers recorded and one named cut that does not change source ids or wake intervals
- **guardrail** — health 200, `integrity_ok` true, no product edit, Chromium left running
- **repeat** — `py-spy record -p $(pgrep -f scripts/continuous_poll.py) -d 18 -r 40 -g --nonblocking --nolineno -f raw`

## Change

none

## Evidence

pass. Hottest poll GIL leaf during an ATS batch: `release_child_output_heap` 15/45 (33.3%), which is `gc.collect()` at line 52. Next quiet window: `JSONDecoder.raw_decode` 8/23 (34.8%). `load_state` 0.0475s then 0.0459s. Health 200, integrity_ok true. 26 sources on.

Verdict: pass. GIL `release_child_output_heap` 15/45 and `load_state` 0.0459s (target recorded). Guardrail: held.

## Results (immutable)

Pi 2026-11-27 ~11:27 UTC host time, up 5:14. load 2.24 2.62 2.32, later 4.77 during an ATS scrape. RAM 11Gi total, 2.2Gi used, 9.3Gi available, swap 0. Disk `/` 12G/114G 11%.

8s CPU ticks (CLK_TCK 100): poll pid 76191 156, web 76189 112, worker 76192 33. 10s all-process sample: scrape_ats 326 ticks (32.6%), continuous_poll 323 (32.3%), chromium renderer 239 (23.9%, left running; parent systemd not jobhunter-prod), web 195 (19.5%), worker 39 (6%). Roles alive: web, poll, worker. `jobhunter-prod.service` active, NRestarts=0.

py-spy 0.4.4 record poll pid, 18s, rate 40, `--gil --nonblocking --nolineno`, 45 samples: `release_child_output_heap` 15 (33.3%), `JSONDecoder.raw_decode` 8 (17.8%), scrape child process frame 8 (17.8%). Line 52 of `release_child_output_heap` on the Pi is `gc.collect()`. A later 10s native GIL record (23 samples, no batch end) had zero GC frames and `JSONDecoder.raw_decode` 8 (34.8%), `apply_due_memory` 4, `_scratch_from_state` 3.

One-off on the live state file (4012 units, 1916797 bytes): `load_state` 0.0475s then 0.0459s. Activity JSON full rewrite bench (not the GIL leaf): 20 `record_fetch` calls 0.2043s, 20 writes.

Health `GET /api/system-health?fresh=1` 200, integrity_ok true, ok true, status green. Enabled map: adzuna, adzuna_us, ashby, bamboohr, breezy, builtin, expresskaam, expresskaam_in, greenhouse, himalayas, indeed, internshala, jazzhr, jobicy, lever, linkedin, personio, pinpoint, recruitee, remoteok, remotive, rippling, rss_feeds, smartrecruiters, teamtailor, workable. interval_s: adzuna 2700, adzuna_us 2700, ashby 7200, bamboohr 14400, breezy 14400, builtin 3600, expresskaam 3600, expresskaam_in 3600, greenhouse 1200, himalayas 900, indeed 3600, internshala 3600, jazzhr 14400, jobicy 7200, lever 7200, linkedin 3600, personio 14400, pinpoint 14400, recruitee 14400, remoteok 3600, remotive 3600, rippling 14400, rss_feeds 3600, smartrecruiters 14400, teamtailor 14400, workable 14400. Log wake: ats 15s, builtin 15s, feeds 30s, scouts 60s.

Left alone: LinkedIn Chromium, `dashboard/system_health.py`, `dashboard/static/app.js`, `dashboard/jobs_store.py`, `dashboard/jobs_list.py`, `dashboard/test_jobs_list_perf.py` (open claim `list-without-full-hydrate-2026-11-24-worker-web`), linkedin resolve / apply drain / desktop chrome / chrome_ondemand.

## Addendum
