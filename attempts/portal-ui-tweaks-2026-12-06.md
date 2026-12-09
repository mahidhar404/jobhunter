# Portal UI tweaks (2026-12-06)

- **question** — Can /portal get an icon-only smaller Filters button, a wider search input, a wider Open list column, no blue edge on unselected rows, and a blue (not orange) selected-row border, without breaking layout or row height?
- **success** — five measured values (Filters box, search input px, queue pane px, unselected row edge colour, selected row border colour) from the baseline in the first node to the targets declared there
- **guardrails** — row height unchanged (virtual list math); existing JS tests pass; one findbar row at 1280/1440/1920; ≤900px narrow layout still works; deploy only changed files with sha256 match. PLAYBOOK rules: never submit, never CAPTCHA, never guess EEO, dummy/fixture data only (local render uses fixture `jobs.db` + dummy `@example.test` account in `/tmp`).
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-06T09:16-05:00` **open** `cursor:grok47` node `findbar-list-tweaks-2026-12-06-cursor-grok47` parent `none` files: `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- `2026-12-06T09:22-05:00` **closed** `cursor:grok47` node `findbar-list-tweaks-2026-12-06-cursor-grok47` evidence `pass`
- `2026-12-06T09:24-05:00` **open** `cursor:grok47` node `glitch-hardening-2026-12-06-cursor-grok47` parent `findbar-list-tweaks-2026-12-06-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/test_portal_extras.js`, `dashboard/test_jobs_map.js`
- `2026-12-06T09:50-05:00` **closed** `cursor:grok47` node `glitch-hardening-2026-12-06-cursor-grok47` evidence `pass`

## findbar-list-tweaks-2026-12-06-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.css`, `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- **parent** — none
- **type** — change
- **intent** — Ship Yogesh's five /portal UI tweaks (icon Filters, wider search, wider list, no blue row edge, blue selected border).
- **hypothesis** — If portal.css overrides (32×32 icon toggle, list 300→340 / 260→290, selected `border-color: var(--blue)`), an inline SVG funnel in portal.html, and `.is-new` inset → transparent in portal_extras.css are applied, then the five measured values hit target without changing row height or breaking JS tests.
- **metric** — Filters box px / search input px / queue pane px / unselected edge colour / selected border colour; baseline measured in node doc; targets ≤32×32 icon-only, search ≥ +10%, pane +10–15%, no blue unselected, selected = `--blue`; guardrail row height unchanged + JS tests pass
- **change** — portal.css: list cols 300→340 / 260→290, `#portal-app #jh-findbar .filters-toggle` 32×32 icon block (hidden label, focus outline, `.has-active::after` dot), `#portal-app .job-row.selected { border-color: var(--blue) }` + umber `#5eb0ff`; portal_extras.css `.is-new` inset → transparent; portal.html SVG funnel + aria/title + stamps (findbar-icon-1, list-panel-1, row-edge-1); portal.js extras CSS stamp `&edge=row-edge-1`. test_portal_extras.js unchanged.
- **evidence** — pass. Filters 59.1×38 text → 32×32 icon; search 215.9 → 283 px; pane 300 → 340 px (≤1100: 260 → 290); is-new edge blue → transparent; selected orange → theme blue (classic, light, umber, dim, paper); row h 97.2/98.2 unchanged; JS + portal pytest green; deployed 4 files to Pi, sha256 match, /portal 200, /api/u/auth/me 401, tailnet 200.
- **results** — `attempts/portal-ui-tweaks-2026-12-06/findbar-list-tweaks-2026-12-06-cursor-grok47.md` section Results
- **documents** — `attempts/portal-ui-tweaks-2026-12-06/findbar-list-tweaks-2026-12-06-cursor-grok47.md`

## glitch-hardening-2026-12-06-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/test_portal_extras.js`, `dashboard/test_jobs_map.js`
- **parent** — findbar-list-tweaks-2026-12-06-cursor-grok47
- **type** — change
- **intent** — Inline green region on the row title line and remove measured glitches in the Open list, new-since banner, top counts, and Map/Open active state.
- **hypothesis** — If each glitch's measured root cause gets the smallest fix and the virtual row height constant equals the real row height, then CLS after first paint ≤ 0.01, no-op row/banner/count DOM mutations → 0, Map active whenever map is open, with 0 console errors and tests green.
- **metric** — region inline (Δtop ≤ 2px, green, no pill); row height mismatch px; CLS per scenario; idle row replacements; no-op banner/count mutations; Map/Open active correctness; console errors. Baseline in node doc; targets there.
- **change** — portal.js: inline `.row-region` in `jobRowHtml`; measured-height virtual window (`rowHeights`, `measureRowHeights`, ROW_EST_PX 58→97 estimate); identical-HTML write skip; virtOnly rows-only extras repaint; counts write-on-change + server counts while partial; queue click while partial calls `ensureFullCatalog`; `bindPortalMap`/`restoreMapView` for `?view=map` reload, back and forward. portal_extras.js: `rowsOnly`, no banner while partial, banner paint-key skip, list region reason dropped, no-op reasons/hide writes skipped. portal.css: first-paint meta-line equals extras (2-row cap), `.ttl-line`/`.row-region` green, map-open active state. portal_extras.css: meta overflow hidden, banner floats at the pane bottom (out of flow). portal.html: count placeholder `—`, stamps `glitch-1`. jobs_map and tests untouched.
- **evidence** — pass. CLS load/reload 0.0665 → 0 (all scenarios 0); row 111.7px (80 mismatches vs 58) → 97.2px (0 vs 97); scroll drift 5173px → 0; banner no-op 24 → 0, "80 new" flash gone; count no-op 104 → 0, `0→80/0/0→375` → `—→375/15/10`; map active 0/10 → 10/10 plus reload, back, forward, `?job=` OK; idle polls 0 mutations; console errors only fixture `/api/session` 404 (baseline too); JS tests + 43 pytest green; 5 files on Pi with sha256 match, no restart.
- **results** — `attempts/portal-ui-tweaks-2026-12-06/glitch-hardening-2026-12-06-cursor-grok47.md` section Results
- **documents** — `attempts/portal-ui-tweaks-2026-12-06/glitch-hardening-2026-12-06-cursor-grok47.md`

## Stopped

Append the reason when status becomes `done`, `stopped`, or `blocked`. Leave empty while exploring.

- 2026-12-06 — done — rule 1 (success metric met, guardrails hold) — all five values at target, row height unchanged, live on Pi
- 2026-12-06 — done — rule 1 — glitch-hardening node pass: CLS 0, no no-op writes, map/open active correct, region inline, live on Pi

