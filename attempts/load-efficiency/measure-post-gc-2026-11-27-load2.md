# measure-post-gc-2026-11-27-load2

- **owner** — cursor:load2
- **status** — closed
- **parent** — gc-gen0-trim-2026-11-27-load
- **type** — measure
- **files** — none
- **since** — 2026-11-27T06:50-05:00

## Intent

Name the hottest job-hunter CPU or RAM path after the poll-state parse cache and gen-0 GC trim.

## Hypothesis

A read-only GIL sample of the poll process, plus a CPU-tick sample of poll, scrape, and web, names one function inside `continuous_poll.py`, `scrape_ats.py`, `http_cache.py`, or `dedup_listings.py` that is still pure overhead.

## Metric

- **name** — top GIL leaf share on the poll process over 15s, and the top CPU-tick process among poll, scrape_ats, and web
- **baseline** — this node (prior cuts already in: `load_state` 0.0173s, `release_child_output_heap` 0/88)
- **target** — both numbers recorded and one named cut that does not change source ids or wake intervals, or an explicit stop if none is coverage-neutral
- **guardrail** — health 200, `integrity_ok` true, no product edit, Chromium left running, 26 enabled source ids
- **repeat** — `py-spy record -p <poll> -d 15 -r 40 -g --nonblocking --nolineno -f raw` and an 8s `/proc` tick delta

## Change

none

## Evidence

pass. Hottest owned GIL leaf is `_scratch_from_state` 14/72 (19.4%), all 14 from `_load_snapshot`. Replay p50 on the live state is 0.0062s (4012 units). Poll 224 ticks in the 18s window, RSS about 402 MB. Health 200, integrity_ok true. 26 sources on.

Verdict: pass. `_scratch_from_state` 14/72 and replay p50 0.0062s (target recorded). Guardrail: held.

## Results (immutable)

Pi 2026-11-27 ~11:50–11:55 UTC. `jobhunter-prod` active, SubState=running, NRestarts=0. load 2.11. RAM 2839 MiB used / 11868 MiB, available 9028 MiB.

Health `GET /api/system-health?fresh=1` http=200 integrity_ok=True ok=True status=green.

Poll pid 86087, web pid 86085, worker pid 86088. No scrape child during the record. Chromium pid 70285 still up (left running).

8s earlier window: poll delta was tiny because py-spy was not on PATH. Installed `py-spy` 0.4.4 under `/tmp/jh-pyspy` only. Record: `py-spy record -p 86087 -d 18 -r 40 -g --nonblocking --nolineno -f raw`. Samples 72, errors 2. Poll delta ticks 224, RSS 401476 → 401948 KB. Web delta ticks 100, RSS 816724 → 305096 KB.

GIL leaves: `_scratch_from_state` 14 (19.4%), `_detach_parsed_state` 10 (13.9%), `apply_due_memory` 6 (8.3%), `requires_security_clearance` 6 (8.3%, file not owned), `snap_coverage_intervals` 5, `park_chronic_fail_units` 4. Every `_scratch_from_state` sample stack is `family_tick` → `_load_snapshot`. `load_state` is on 20/72 frames. JSON encode 3/72.

Replay in a fresh process on `logs/continuous_poll_state.json` (1916646 bytes, 4012 units, 26 sources, 0 non-dict units): `load_state` 0.0528s then 0.0164s. `_scratch_from_state` 30 calls min 0.0050s p50 0.0062s mean 0.0068s max 0.0181s. Each unit dict is copied (14 fields). `_detach_parsed_state` p50 0.0059s.

Enabled ids (26) and interval_s: adzuna 2700, adzuna_us 2700, ashby 7200, bamboohr 14400, breezy 14400, builtin 3600, expresskaam 3600, expresskaam_in 3600, greenhouse 1200, himalayas 900, indeed 3600, internshala 3600, jazzhr 14400, jobicy 3600, lever 7200, linkedin 3600, personio 14400, pinpoint 14400, recruitee 14400, remoteok 3600, remotive 3600, rippling 14400, rss_feeds 1800, smartrecruiters 14400, teamtailor 14400, workable 14400. Wake constants unchanged: ats 15, builtin 15, feeds 30, scouts 60.

Named cut: `_load_snapshot` copies all 4012 unit dicts again after `load_state` already detached them, then discards that lock object (`save=False`). Next node shares that map. Do not touch `discovery_filters.py`, `poll_units.py`, or LinkedIn Chromium.

## Addendum
