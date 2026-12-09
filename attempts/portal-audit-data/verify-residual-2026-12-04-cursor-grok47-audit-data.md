# verify-residual-2026-12-04-cursor-grok47-audit-data

- **owner** — cursor:grok47-audit-data
- **status** — closed
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:45-05:00

## Intent

Confirm personal-fit restore, Filters/Open counts, and source chips need no further product edit after the three fixes.

## Hypothesis

If we re-check Pi restore dry-run, Open/snap thousands, and portal source-chips stamp, then personal-fit stays correctly unrestorable (hard-prune skips), Filters N is not zeroed by empty snaps, and source chips remain `source-chips-2`.

Belief this fork changes (forks only): n/a — verification measure

## Metric

- **name** — residual_areas_ok
- **baseline** — measure node: personal restore=0; Open 8442; source-chips-2
- **target** — restore still 0 for hard reasons; Open/snap thousands; source-chips-2 live; empty_snaps=[]
- **guardrail** — read-only
- **repeat** — `restore_personal_fit_open.py`; audit script; `curl /portal | grep source-chips`

## Change

none

## Evidence

Verdict: pass. residual_areas_ok: personal restore=0; Open 8434 / snap 8431; source-chips-2; empty_snaps=[]. Guardrail: held.

## Results (immutable)

- `restore_personal_fit_open.py`: personal_deleted=49; restore=0 (stale 36 / missing_jd 10 / not_relevant 3) — hard prune correctly blocks; personal fit stays filter-not-auto-delete in code (`test_hard_catalog_prune.py`)
- Open 8434, latest snap 8431, empty_snaps=[]
- Portal HTML serves `catalog_tags.js?v=source-chips-2` (twice in stamp path)
- Filters N: findbar stamps already `filter-drawer-4` / `list-search-5` / `findbar-row-1`; Open not 0 so count sync not false-zeroed

## Addendum
