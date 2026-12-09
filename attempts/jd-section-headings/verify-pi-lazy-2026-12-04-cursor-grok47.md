# verify-pi-lazy-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — prose-wall-headings-2026-12-03-cursor-grok47
- **type** — measure
- **files** — none
- **since** — 2026-12-04T06:05-05:00

## Intent

Confirm on Pi that prose-wall Champion headings/lists still ship, Current does not degrade, and blaze-1 lazy `jd_format` only formats on Champion click or Current detail render need.

## Hypothesis

If no product code changes, Pi-served `jd_format.js` still contains `jd-prose-wall-1`, Parallel Bio fixture Champion yields at least 4 headings and 3 list items, Current list/heading counts hold, and portal/index do not format every JD on list load.

Belief this fork changes (forks only): n/a — root verify after deploy soak.

## Metric

- **name** — Parallel Bio Champion headings + list items on Pi-served script; lazy format call sites
- **baseline** — this node is the baseline (verify yesterday’s pass on live Pi)
- **target** — Champion headings ≥4 and list items ≥3; Current non-degrade on structured HTML; format path only on Champion click / Current detail render (not list-wide upfront)
- **guardrail** — Super original stays raw; never-submit / never CAPTCHA / dummy autofill; no whole-dashboard rsync
- **repeat** — pytest prose-wall + section-headings + defect-scrub + view; curl Pi `/jd_format.js?v=jd-links-1`; sha256 Mac vs Pi; grep format call sites

## Change

none

## Evidence

Verdict: pass. Pi + Tailscale `GET /jd_format.js?v=jd-links-1` sha256 matches Mac `9fd31f4a7917d3c2b95803b9c4129334648c0947dbb2d5c05f30e2b3baafbfb1`; Parallel Bio Champion headings 5, list items 11; Current heads 1 / li 0 held; lazy gates held (no product edit). Guardrail: held.

## Results (immutable)

Cache query (Pi loopback + Tailscale Serve):

```
GET /jd_format.js?v=jd-links-1
HTTP 200
Cache-Control: public, max-age=0, must-revalidate
Content-Type: application/javascript
sha256: 9fd31f4a7917d3c2b95803b9c4129334648c0947dbb2d5c05f30e2b3baafbfb1
markers: jd-prose-wall-1 ×2, jd-section-headings-1 present
```

Mac disk sha256 identical. Pi disk sha256 identical. No redeploy.

Parallel Bio fixture via Pi-downloaded script (`node require /tmp/jd_format_pi_verify.js`): Current headings 1, list items 0 → Champion headings 5 (`The role`, `Whom it's for`, `What you'll own`, `Who you are`, `Bonus points`), list items 11, note `Champion — section labels and lists from this description.`

Local: `.venv/bin/python3 -m pytest dashboard/test_jd_prose_wall.py dashboard/test_jd_view.py dashboard/test_jd_section_headings.py dashboard/test_jd_defect_scrub.py dashboard/test_jd_format.py -q --tb=line` → 23 passed.

Lazy / load-efficiency (code inspection, no edit):

- Portal blaze-1: `jd_format.js` not in initial HTML; `ensureJdTools()` only from `loadDescription` (JD-on-click). `formatJdHtml` only in `jdHtmlText` (Current detail render when no stored HTML / after tools load).
- Champion: `installJdView` default `mode = "current"`; `paintBox` returns early when `mode === "current"`; `selectJdChampion` runs only after Champion button click.
- Super original: raw mode paints stored raw text, no Champion rebuild.

No regression found. No fix. No Pi deploy.

## Addendum
