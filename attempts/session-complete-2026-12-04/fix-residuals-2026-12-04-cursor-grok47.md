# fix-residuals-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — finish-all-asks-2026-12-04-cursor-grok47
- **type** — change
- **files** — `dashboard/test_portal_unified.py`, `dashboard/static/portal.html`, `attempts/session-complete-2026-12-04.md`, `attempts/session-ask-scorecard/SCORECARD.md`
- **since** — 2026-12-04T07:28-05:00

## Intent

Clear free residuals: stale blaze-2 test assert and static theme markup 7→11.

## Hypothesis

If test asserts `speed=blaze-4` and portal.html theme selects/picker list all 11 THEME_ORDER ids, then pytest passes and Pi `/portal` serves paper/slate/forest/ink without relying only on runtime fill.

Belief this fork changes: residuals were test/markup drift after blaze-4 and themes-picker ships, not open peer product work.

## Metric

- **name** — test_exit + theme_static_count
- **baseline** — `assert speed=blaze-2` fail; static theme options 7
- **target** — pytest pass on that test; paper/ink/slate/forest in served HTML
- **guardrail** — never-submit; surgical Pi scp only; no whole-dashboard rsync
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py::test_portal_list_state_validators_and_snapshot_isolation -q`; curl Pi `/portal` for value="paper"

## Change

- `test_portal_unified.py`: `speed=blaze-2` → `speed=blaze-4`
- `portal.html`: auth + profile theme `<select>` options and settings theme picker buttons synced to all 11 THEME_ORDER ids
- Pi scp of both files

## Evidence

pass. pytest 1 passed; Pi HTML paper/slate/forest/ink value counts 2 + choice 1 each.

Verdict: pass. test_exit 0; theme_static includes paper/slate/forest/ink. Guardrail: held.

## Results (immutable)

2026-12-04T07:32-05:00

```
.                                                                        [100%]
1 passed in 0.28s
```

Pi curl `/portal`: paper/slate/forest/ink each `value=`×2 and `data-theme-choice=`×1; blaze-4 + live-4 still present. `node dashboard/test_theme_contrast.js` OK.

## Addendum
