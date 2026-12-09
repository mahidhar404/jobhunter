# Header status strip compact

- **question** — Why is the portal Open / In Progress / Applied status strip taller than needed next to the map globe, and can we cut its computed height by ~15% without dwarfing or ballooning the globe?
- **success** — `#mission-stats` (or the status strip row) computed height moves from baseline to ~15% shorter (±3pp), with map toggle height within ~±4px of the strip so it stays aligned
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No secrets. Readable labels. Do not break jobs-map globe sizing badly; scale map toggle with the bar. Surgical Pi deploy only (no whole-dashboard rsync). Prefer portal.css / portal.html cache-bust; touch jobs_map.css only as needed for toggle parity.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-04T06:54-05:00` **open** `cursor:grok47` node `measure-strip-2026-12-04-cursor-grok47` parent `none` files: `none`
- `2026-12-04T06:55-05:00` **closed** `cursor:grok47` node `measure-strip-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:55-05:00` **open** `cursor:grok47` node `shrink-strip-2026-12-04-cursor-grok47` parent `measure-strip-2026-12-04-cursor-grok47` files: `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/test_jobs_map.js`
- `2026-12-04T06:58-05:00` **closed** `cursor:grok47` node `shrink-strip-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:56-05:00` **open** `cursor:grok47` node `shrink-strip-2-2026-12-04-cursor-grok47` parent `shrink-strip-2026-12-04-cursor-grok47` files: `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T06:59-05:00` **closed** `cursor:grok47` node `shrink-strip-2-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T06:58-05:00` **open** `cursor:grok47` node `globe-square-2026-12-04-cursor-grok47` parent `shrink-strip-2-2026-12-04-cursor-grok47` files: `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T07:00-05:00` **closed** `cursor:grok47` node `globe-square-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T07:05-05:00` **open** `cursor:grok47` node `grow-strip-2026-12-04-cursor-grok47` parent `globe-square-2026-12-04-cursor-grok47` files: `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- `2026-12-04T07:07-05:00` **closed** `cursor:grok47` node `grow-strip-2026-12-04-cursor-grok47` evidence `pass`

## grow-strip-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — globe-square-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Grow status strip ~20% (29→~35) with matching square globe.
- **hypothesis** — If strip/map lock to 35px square with cache header-compact-4, height moves 29→~35 and map stays square.
- **metric** — mission-stats H (px); baseline 29; target ~35; guardrail map ~35×35
- **change** — strip/map 29→35 square; radius 8; svg 18; cache header-compact-4 + jobs-map-14
- **evidence** — pass. 29 → 35 (+20.7%). map 35×35. Pi serves header-compact-4.
- **results** — `attempts/header-compact/grow-strip-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/header-compact/grow-strip-2026-12-04-cursor-grok47.md`, `attempts/header-compact/fixtures/grow-strip.html`

## globe-square-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — shrink-strip-2-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Make the map globe a rounded square matching the ~29px strip.
- **hypothesis** — If map-toggle width locks to 29 with border-radius 7 and cache header-compact-3, size moves from 35×29 to ~29×29.
- **metric** — map WxH (px), radius (px); baseline 35×29 / 4; target ~29×29 / 6–8
- **change** — width 35→29; radius 4→7; cache header-compact-3 + jobs-map-13
- **evidence** — pass. 35×29 → 29×29, radius 7. Pi serves header-compact-3.
- **results** — `attempts/header-compact/globe-square-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/header-compact/globe-square-2026-12-04-cursor-grok47.md`, `attempts/header-compact/fixtures/globe-square.html`

## shrink-strip-2-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — shrink-strip-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Cut the status strip another ~20% from header-compact-1 (37→~30px) with matched globe.
- **hypothesis** — If map-toggle and mstat shrink ~20% with cache `header-compact-2`, mission-stats height moves from 37 to ~29–30 without unreadable labels.
- **metric** — mission-stats offsetHeight (px); baseline 37; target ~29–30 (−20% ±3pp); guardrail map within ±4px
- **change** — map 37/44/19→29/35/15; strip/mstat locked 29px; cache header-compact-2 + jobs-map-12
- **evidence** — pass. 37 → 29 (−21.6%). map 29. Pi serves header-compact-2.
- **results** — `attempts/header-compact/shrink-strip-2-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/header-compact/shrink-strip-2-2026-12-04-cursor-grok47.md`, `attempts/header-compact/fixtures/strip-after-2.html`

## shrink-strip-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.js`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **parent** — measure-strip-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Reduce the portal status strip height by ~15% while keeping the map globe aligned.
- **hypothesis** — If map-toggle min-height/width/svg/padding shrink ~15% with cache `header-compact-1`, then mission-stats height moves from 44px to ~37px without breaking globe alignment.
- **metric** — mission-stats offsetHeight (px); baseline 44; target ~37 (−15% ±3pp); guardrail map within ±4px of strip
- **change** — map 44/52/22→37/44/19; mstat pad/font tighten; cache header-compact-1 + jobs-map-11
- **evidence** — pass. 44 → 37 (−15.9%). map 37. Pi serves header-compact-1.
- **results** — `attempts/header-compact/shrink-strip-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/header-compact/shrink-strip-2026-12-04-cursor-grok47.md`, `attempts/header-compact/fixtures/strip-before.html`, `attempts/header-compact/fixtures/strip-after.html`

## measure-strip-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record computed height of the portal mission-stats status strip and the map toggle that drives it.
- **hypothesis** — Measuring `#mission-stats` / `#map-toggle` with current portal + shell CSS will show the strip height is dominated by the 44px map-toggle min-height, naming the bottleneck for a ~15% shrink.
- **metric** — mission-stats offsetHeight (px), map-toggle offsetHeight (px); baseline this node; target record numbers + bottleneck; guardrail read-only
- **change** — none
- **evidence** — pass. 44 / 44. Bottleneck: map-toggle min-height 44px.
- **results** — `attempts/header-compact/measure-strip-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/header-compact/measure-strip-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-04 — done — success metric met (−15.9% strip height) and guardrails held — 44→37px, map aligned, Pi `header-compact-1` / `jobs-map-11`
- 2026-12-04 — done — second shrink pass (−21.6% from compact-1) — 37→29px, map aligned, Pi `header-compact-2` / `jobs-map-12`
- 2026-12-04 — done — globe square — 35×29 → 29×29 radius 7, Pi `header-compact-3` / `jobs-map-13`
- 2026-12-04 — done — grow strip +20% — 29→35, map 35×35 r8, Pi `header-compact-4` / `jobs-map-14`

