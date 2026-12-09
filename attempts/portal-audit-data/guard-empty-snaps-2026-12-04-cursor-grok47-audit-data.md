# guard-empty-snaps-2026-12-04-cursor-grok47-audit-data

- **owner** — cursor:grok47-audit-data
- **status** — closed
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — change
- **files** — dashboard/portal_catalog.py, dashboard/test_portal_unified.py
- **since** — 2026-12-04T07:32-05:00

## Intent

Refuse to persist or adopt empty region=all catalog snaps so a restart cannot pin Open at 0.

## Hypothesis

If `_save_snapshot_disk` skips count==0 and `_load_snapshot_disk` returns None for empty payloads (and scrap leftover empty meta/gz), then empty disk snaps stay 0 and a cold rebuild cannot re-serve count 0 from disk without breaking non-empty snap round-trip.

Belief this fork changes (forks only): empty snaps were allowed on disk after a transient empty rebuild.

## Metric

- **name** — empty_disk_snap_guard
- **baseline** — empty CatalogSnapshot would write/load from disk
- **target** — save no-ops for count 0; load returns None for count 0 / empty jobs; non-empty still loads
- **guardrail** — non-empty snap round-trip still works; never-submit
- **repeat** — `pytest dashboard/test_portal_unified.py::test_empty_catalog_snap_not_persisted_or_loaded` + Pi inline assert

## Change

`_purge_empty_disk_snaps`; `_save_snapshot_disk` returns early when count<=0 / no jobs; `_load_snapshot_disk` deletes and returns None for empty meta/payload. Test `test_empty_catalog_snap_not_persisted_or_loaded`. Deployed `portal_catalog.py` to Pi.

## Evidence

Verdict: pass. empty_disk_snap_guard: Mac pytest pass; Pi inline empty_snap_guard_ok; live empty_snaps=[]. Guardrail: held (r44153 count 8431).

## Results (immutable)

- Mac: `pytest …::test_empty_catalog_snap_not_persisted_or_loaded` pass
- Pi: empty save writes 0 files; planted count=0 load → None + files deleted; non-empty load count=1
- Live after recycle: snaps `r44152`/`r44153` count 8431; `empty_snaps=[]`; Open 8434

## Addendum
