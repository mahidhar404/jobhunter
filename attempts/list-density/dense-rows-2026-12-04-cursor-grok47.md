# dense-rows-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-row-height-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/static/portal.html, dashboard/test_portal_extras.js
- **since** — 2026-12-04T00:12-05:00

## Intent

Shrink Open list rows by moving Hide off its own row, deduping Incomplete JD, and tightening portal list CSS without touching filter-drawer or map claims.

## Hypothesis

If Hide moves into `.row-trailing` as a compact ⋯ control, Incomplete JD is not re-emitted when `.tag.incomplete-jd` exists, match/follow chrome is one quiet ellipsis line (or omitted), and portal list padding/meta wrap tighten, then average fixture row height moves from 102.7px to ≤77px (≥25% shorter) without editing portal.js filter UI or jobs_map files.

Belief this fork changes (forks only): n/a — root change after measure.

## Metric

- **name** — average row offsetHeight (px) on 5-card fixture
- **baseline** — 102.7px (measure node)
- **target** — ≤77px (≥25% shorter); stretch ≤61.6px (≥40%)
- **guardrail** — map CSS/JS untouched; portal.js filter drawer untouched; Incomplete JD appears once; never submit / CAPTCHA / EEO
- **repeat** — Chrome headless on `attempts/list-density/fixtures/row-height-after.html`; `node dashboard/test_portal_extras.js`

## Change

- `portal_extras.js`: Hide → `.row-trailing` ⋯ via `paintHideControl`; `quietListBits` one line; skip Incomplete/No/Thin JD when meta already has `.incomplete-jd`; drop empty `.ux-reasons`.
- `portal_extras.css`: compact trailing Hide; reasons single-line ellipsis; detail chips keep pill style.
- `portal.css`: denser `#portal-app .job-row` padding, title clamp 1, meta nowrap+ellipsis.
- `portal.html`: cache `list-density-1` on portal.css / portal_extras / portal.js ux query.
- Tests: Incomplete JD dedupe assertion in `test_portal_extras.js`.

Did not edit `portal.js` filter UI, `jobs_map.*`, or map CSS.

## Evidence

Verdict: pass. avg 102.7 → 68.1px (−33.7%, target ≤77). Guardrail: held. Tests: portal extras ok. Pi deploy: `/portal` serves `list-density-1`.

## Results (immutable)

After fixture (same five cards, Hide in trailing, no dup Incomplete JD, denser CSS):

```json
{"mode":"after","heights":[65.1875,65.1875,65.1875,65.1875,79.6875],"avg":68.1,"reduction_pct":33.7}
```

```text
node dashboard/test_portal_extras.js
portal extras ok
```

Pi: scp to `/home/yoges/job-hunter-staging/dashboard/static/`; `curl http://127.0.0.1:8788/portal` shows `density=list-density-1` and `portal_extras.js?v=list-density-1`; `paintHideControl` present; `flex-wrap: nowrap` in portal.css. User unit `jobhunter-prod.service` active. Hard-refresh needed for stale browser cache.

## Addendum
