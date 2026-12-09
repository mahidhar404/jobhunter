# measure-outside-poll-2026-11-27-load3

- **owner** — cursor:load3
- **status** — closed
- **parent** — share-snapshot-units-2026-11-27-load2
- **type** — measure
- **files** — none
- **since** — 2026-11-27T07:15-05:00

## Intent

Name the hottest CPU or RAM path outside the poll loop that lives in the owned write, identity, or block scripts.

## Hypothesis

A read-only GIL sample of the web and worker processes, plus a wall-time microbench of any owned function that appears, names one coverage-neutral cut or shows the hottest path is outside those files.

## Metric

- **name** — top GIL leaf share on web and on worker over about 12s, and wall seconds of the hottest owned function if one appears
- **baseline** — this node
- **target** — both process samples recorded, and either one named function in `jobs_db.py`, `write_discovered_jobs.py`, `posting_identity.py`, or `blocked_urls.py` with a wall time, or an explicit stop
- **guardrail** — health 200, `integrity_ok` true, no product edit, poll left running, no source or dedup change
- **repeat** — `py-spy record -p <web> -d 12 -r 40 -g --nonblocking --nolineno -f raw` and the same for the worker pid; stdlib `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False)` over every `payload_json`

## Change

none

## Evidence

pass. Hottest owned path is `apply_rmw_diff` → `_fingerprint` (stdlib `json.dumps`) on the merge writer, outside `family_tick`. Full-store fingerprint **2.081s** on 39577 jobs. Web and worker leaves are not in the owned files.

Verdict: pass. `_fingerprint` **2.081s** (target recorded). Guardrail: held.

## Results (immutable)

Pi 2026-11-27 ~12:20 UTC. `jobhunter-prod` active, SubState=running, NRestarts=0. Health `GET /api/system-health?fresh=1` http=200 ok=True status=green integrity_ok=True.

12s GIL (`py-spy record -d 12 -r 40 -g --nonblocking --nolineno -f raw`):

- Poll pid 91128, 132 samples. `JSONEncoder.iterencode` 76 (57.6%). 74 of those are `merge_writer_loop` → `merge_reposts_for_ids` → `locked_jobs_for_write` → `apply_rmw_diff` → `_fingerprint` → `json.dumps`. 3 more samples are `_fingerprint` `dumps`. Family-tick frames are the minority. This merge path is outside the poll loop.
- Web pid 91126, 253 samples. Leaves are `discovery_filters.py` (`is_india_location`, `requires_security_clearance`, and the auto-delete sweep in `jobs_store.py`). `fingerprint_jobs` appears on 90/253 stacks but is not the leaf. Not the files this node may edit besides the shared fingerprint.
- Worker pid 91129, 11 samples. `resolve_apply_urls.py` / HTTP. No owned file.

Readonly bench on `data/jobs.db` (39577 rows, 107207948 payload bytes): stdlib fingerprint dumps **2.081s**. No product edit.

Named cut: `_fingerprint` in `scripts/jobs_db.py`. Do not edit `continuous_poll.py`.

## Addendum
