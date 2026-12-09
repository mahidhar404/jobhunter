# List density

- **question** — Why are portal Open list rows taller than the dense company|age + title + one meta line layout, and can we shrink a typical 3-chip row by ≥25–40% without fighting filter-drawer or map claims?
- **success** — average computed height of a 5-card fixture (typical 3-chip row) from baseline (inflated) to ≥25% shorter (target ≥40% when Hide owned a full row)
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No secrets. Do not edit filter drawer controls in portal.js claimed by filter-search-ux. Do not rip Filters move from tuck-extras. Map view unchanged. Theme-readable. Deduplicate Incomplete JD. Prefer CSS + compact row / extras list paint.
- **status** — done (density + wrap + chip comfort)

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T00:11-05:00` **open** `cursor:grok47` node `measure-row-height-2026-12-04-cursor-grok47` parent `none` files: `none`
- `2026-12-04T00:12-05:00` **closed** `cursor:grok47` node `measure-row-height-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T00:12-05:00` **open** `cursor:grok47` node `dense-rows-2026-12-04-cursor-grok47` parent `measure-row-height-2026-12-04-cursor-grok47` files: `dashboard/static/portal.css`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-04T00:13-05:00` **closed** `cursor:grok47` node `dense-rows-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T00:18-05:00` **open** `cursor:grok47` node `wrap-meta-2026-12-04-cursor-grok47` parent `dense-rows-2026-12-04-cursor-grok47` files: `dashboard/static/portal_extras.css`, `dashboard/static/portal_extras.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- `2026-12-04T00:19-05:00` **closed** `cursor:grok47` node `wrap-meta-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:04-05:00` **open** `cursor:grok47` node `chip-height-2026-12-04-cursor-grok47` parent `wrap-meta-2026-12-04-cursor-grok47` files: `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/omnidex-shell.css`, `dashboard/static/portal.html`, `dashboard/static/portal.js`
- `2026-12-04T06:08-05:00` **closed** `cursor:grok47` node `chip-height-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:37-05:00` **open** `cursor:grok47` node `chip-comfort-2026-12-04-cursor-grok47` parent `chip-height-2026-12-04-cursor-grok47` files: `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/portal_extras.js`
- `2026-12-04T06:40-05:00` **closed** `cursor:grok47` node `chip-comfort-2026-12-04-cursor-grok47` evidence `pass`

## chip-comfort-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/portal_extras.js`
- **parent** — chip-height-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Visibly loosen Open list chip gap/padding/title spacing on 2-row wraps without undoing dense rows or wrap/+N.
- **hypothesis** — If meta gap→6–8px, chip padding +~20–25%, title→meta +a few px (list-density-4), measured spacing moves into those bands with clipped=0 and no Hide row / jobs-map edits.
- **metric** — gap, padding, title→meta px; baseline gap 3 / pad 2×5 / title 2; target gap 6–8, pad ≥+20%, title +few; guardrail wrap/+N
- **change** — gap 3→7, margin-top 2→5, padding 2×5→3×6, min-height 19→21; cache `list-density-4`
- **evidence** — pass. gap/wrapGap 3→7, titleOffset 2→5, padH +20%, clipped 0. Pi serves list-density-4.
- **results** — `attempts/list-density/chip-comfort-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/list-density/chip-comfort-2026-12-04-cursor-grok47.md`, `attempts/list-density/fixtures/chip-comfort.html`

## chip-height-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.css`, `dashboard/static/portal.css`, `dashboard/static/omnidex-shell.css`, `dashboard/static/portal.html`, `dashboard/static/portal.js`
- **parent** — wrap-meta-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Slightly increase Open list chip height (~15–20%) for vertical comfort without undoing wrap/+N or tall Hide rows.
- **hypothesis** — If list meta `.tag` padding/line-height/min-height rise ~15–20% with cache `list-density-3`, computed chip height moves from baseline to +15–20% without jobs-map or filter-drawer edits.
- **metric** — computed chip height (px); baseline 16; target +15–20%; guardrail wrap/+N + no Hide row + map untouched
- **change** — extras list chip padding 1→2px vertical, lh 1.2→1.3, min-height 19px; cache `list-density-3`
- **evidence** — pass. 16 → 19px (+18.75%). Pi serves `list-density-3`. wrap/+N + compact Hide kept; jobs-map untouched.
- **results** — `attempts/list-density/chip-height-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/list-density/chip-height-2026-12-04-cursor-grok47.md`, `attempts/list-density/fixtures/chip-height.html`

## wrap-meta-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.css`, `dashboard/static/portal_extras.js`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — dense-rows-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Stop meta chips from being horizontally cropped while keeping dense company/title/⋯ rows.
- **hypothesis** — If meta-line wraps ≤2 lines with overflow visible (extras CSS override of density nowrap) and `compactMetaLine` collapses remainder to `+N`, clipped chip count moves from ≥1 to 0 without filter_drawer.js or a full Hide row.
- **metric** — clipped chip count; baseline 4 on wide-tag fixture; target 0; guardrail dense ⋯ Hide kept
- **change** — extras CSS wrap + smaller chips; compactMetaLines +N; cache `list-density-2`
- **evidence** — pass. clipped 4 → 0. Pi serves `list-density-2`.
- **results** — `attempts/list-density/wrap-meta-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/list-density/wrap-meta-2026-12-04-cursor-grok47.md`, `attempts/list-density/fixtures/meta-clip-before.html`, `attempts/list-density/fixtures/meta-clip-after.html`

## measure-row-height-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record average height of five typical Open list cards and name what inflates them.
- **hypothesis** — Measuring five fixture rows with current portal + extras CSS/HTML will show average height well above a dense three-line row, with Hide on its own `.ux-reasons` row and duplicate Incomplete JD as the main inflation.
- **metric** — average row offsetHeight (px) on a 5-card fixture with 3 chips + Incomplete JD + Hide; baseline this node; target record number + bottleneck name; guardrail map CSS untouched
- **change** — none
- **evidence** — pass. avg 102.7px. Bottleneck: `.ux-reasons` full-width Hide row + duplicate Incomplete JD chip + wrapping meta + 8px vertical padding.
- **results** — `attempts/list-density/measure-row-height-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/list-density/measure-row-height-2026-12-04-cursor-grok47.md`, `attempts/list-density/fixtures/row-height-before.html`

## dense-rows-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **parent** — measure-row-height-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Shrink Open list rows by moving Hide off its own row, deduping Incomplete JD, and tightening portal list CSS without touching filter-drawer or map claims.
- **hypothesis** — If Hide moves into `.row-trailing` as a compact ⋯ control, Incomplete JD is not re-emitted when `.tag.incomplete-jd` exists, match/follow chrome is one quiet ellipsis line (or omitted), and portal list padding/meta wrap tighten, then average fixture row height moves from 102.7px to ≤77px (≥25% shorter) without editing portal.js filter UI or jobs_map files.
- **metric** — average row offsetHeight (px); baseline 102.7; target ≤77 (≥25%); guardrail map + filter drawer untouched
- **change** — Hide → age-column ⋯; quiet one-line reasons; Incomplete JD dedupe; denser portal.css meta/padding; cache `list-density-1`
- **evidence** — pass. avg 102.7 → 68.1px (−33.7%). `node dashboard/test_portal_extras.js` ok. Pi `/portal` serves `list-density-1`.
- **results** — `attempts/list-density/dense-rows-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/list-density/dense-rows-2026-12-04-cursor-grok47.md`, `attempts/list-density/fixtures/row-height-after.html`

## Stopped

- 2026-12-04 — done — success metric met (≥25% shorter) and guardrails held — avg 68.1px (−33.7%), Incomplete JD once, Hide in trailing, map/filter claims untouched
- 2026-12-04 — done — wrap-meta pass — clipped chips 4→0, cache list-density-2, dense ⋯ kept
- 2026-12-04 — done — chip-height pass — 16→19px (+18.75%), cache list-density-3, wrap/+N + Hide kept, map untouched
- 2026-12-04 — done — chip-comfort pass — gap/wrap 3→7, title 2→5, pad 2×5→3×6, cache list-density-4, clipped 0
