# jobs-db-repair-2026-11-27-cursor

- **owner** — cursor:poll-sub2
- **status** — closed
- **parent** — builtin-19h-gap-2026-11-27-cursor
- **type** — change
- **files** — none (Pi operational only)
- **since** — 2026-11-27T08:12-05:00

## Intent

Restore write path to jobs.db so poll merge (including builtin) inserts fresh rows again.

## Hypothesis

If corrupt jobs.db is recovered via sqlite `.recover` dump into a fresh file and service restarts, then merge `relevant_new` > 0 on next ticks and builtin `max(created_at)` advances without breaking row count.

## Metric

- **name** — integrity_check ok; merge malformed errors 0 in 5m; builtin created_at age < 2h post-repair
- **baseline** — integrity fail tree 45893; 425 malformed log lines; builtin max_ca ~19h old
- **target** — integrity `ok`; ≥1 successful merge with relevant_new≥0; builtin or any source new row within 30m
- **guardrail** — backup corrupt db before replace; no dashboard edits; job count ≥ prior readable count −1%
- **repeat** — `PRAGMA integrity_check` + grep malformed jobhunter-poll.log + sqlite max created_at builtin

## Change

Pi: stop jobhunter-prod, backup, sqlite recover → new db, atomic swap, restart.

## Evidence

Verdict: **pass**. integrity **ok**; count **39034** preserved; builtin max_ca advanced; post-restart merges with relevant_new>0; malformed **0** since 08:26Z.

## Results (immutable)

**2026-11-27 08:08–08:35Z Pi (service stopped for swap)**

1. `systemctl --user stop jobhunter-prod`
2. Backup → `data/jobs.db.corrupt-20261127T081830Z` (310685696 bytes)
3. Rebuilt via rowid-batched `payload_json` copy → `jobs.db.rebuilt` (916.6s, err_rows=0)
4. Copied meta (6) + work_queue (8787); `integrity_check` **ok**; `merge_slim` **39034**
5. Atomic swap → `data/jobs.db`
6. `systemctl --user start jobhunter-prod`; health **200** @ 0.02s

**Verification**

| metric | before | after |
|--------|--------|-------|
| `PRAGMA quick_check` | btree error 11 | **ok** |
| builtin max `created_at` | 2026-11-26T12:55:06Z | **2026-11-27T08:26:46Z** |
| builtin n24 | 16 | **88** |
| Manual merge 175 listings | malformed | **+72 added**, 65 pruned, 67 skipped |
| Poll merge (post-restart) | malformed | indeed **+33**, adzuna_us **+15**, himalayas **+2** |

## Addendum