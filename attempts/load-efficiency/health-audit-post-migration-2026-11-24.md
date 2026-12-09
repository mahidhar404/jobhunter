# health-audit-post-migration-2026-11-24

Branched from `baseline-2026-11-24`. Fresh post–Orange Pi migration pass; autofill excluded per Yogesh.

## Intent

Prove every prod surface (systemd, :8788, poll, worker, DB, satellites, search) OK/FAIL/DEGRADED with evidence; fix safe non-autofill breaks; one lossless efficiency cut where obvious.

## Hypothesis

Migration left hidden regressions (stuck queue rows, bad imports, fat poll state); a full checklist would surface them without dual writers or Windows OmniDex.

## Change

Fixes shipped (agent cc695d21, before backfill node split):

- `jobhunter/worker.py`: `_reap_orphaned_running()` on startup; backfill only when `pending` depth 0; log non-200 backfill body
- `dashboard/server.py`: import `STALE_PRUNE_TZ` (daily prune NameError)
- `scripts/continuous_poll.py`: compact JSON for `continuous_poll_state.json` (`separators=(',', ':')`)

Recycles: web, worker, poll children individually — not full unit until later waves.

JD backfill report/timeout handled in sibling node `backfill-report-timeout-2026-11-24`.

## Evidence

partial — **partial** overall health verdict; core stack pass, JD backfill and CSE DEGRADED until follow-up fix and human keys.

## Results (immutable)

Master snapshot (2026-11-24 ~04:27–04:50 ET, Pi):

| Area | Result | Metric / note |
|---|---|---|
| systemd `jobhunter-prod` | OK | active, enabled, linger, `NRestarts=0` since Nov 23 23:52 UTC |
| Single web/poll/worker | OK | one of each after recycles |
| :8788 health / jobs / search | OK | health ok; `/api/jobs` stamp ~0.3s; search `python` 425 hits **181ms** |
| Poll | OK | running, 23/25 sources on |
| DB | OK | `quick_check ok`, **37,331** jobs (growth 13/1h, 135/6h, 903/24h) |
| Disk/mem/load | OK | disk 31%, mem ~1.3G/12G, load ~1.3 / 8 cores |
| Satellites + omnidex-beta | OK | loopback 200 on hive/market/cover-letter/etc. |
| Worker queue | OK after fix | 1 enrich stuck `running` since Nov 23 → reaped |
| Backfill report | DEGRADED → fixed later | was Nov 23 5/5 only; see `backfill-report-timeout-2026-11-24` |
| CSE / enrich | DEGRADED | 4 keys quota; ~815 unresolved apply URLs |
| Journal | DEGRADED | user journal ACL unreadable; use `logs/jobhunter-*.log` |

Fixes before/after:

- Orphan task 352: `running` → reaped as error on worker restart
- Daily prune: `STALE_PRUNE_TZ` NameError → fixed; web recycled
- Poll state write: **1,815,847 → 1,328,664** bytes (**26.8%** smaller)

Verdict: **partial** — discovery/dashboard/DB OK; JD backfill + CSE not OK until subsequent work.

One-line note written to `memory/2026-11-24.md` by health agent.

## Documents

This file is the full record for the node.