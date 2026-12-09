# Production-grade pass

- **question** — Which shipped OmniDex and portal features still fail an edge path, and which of those can be fixed without colliding with open claims?
- **success** — Portal `GET /api/u/jobs/<id>/description/raw` returns untouched text for a signed-in catalog job (baseline 404 after auth), a `javascript:` anchor no longer swallows the following words into the previous link, and a settled missing raw load says there is no stored text. Target: those three checks pass. Scorecard covers every checklist feature, including edges that stay residual.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No applicant PII in this graph. Do not edit paths on the open paper, source-chip, skills-recall, or portal-parity claims. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T19:16-05:00` **open** `cursor:grok47` node `measure-edges-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T19:18-05:00` **closed** `cursor:grok47` node `measure-edges-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T19:18-05:00` **open** `cursor:grok47` node `portal-raw-and-anchors-2026-12-03-cursor-grok47` parent `measure-edges-2026-12-03-cursor-grok47` files: `dashboard/portal_raw_jd.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/static/jd_format.js`, `dashboard/test_portal_raw_jd.py`, `dashboard/test_jd_highlight_colors.js`
- `2026-12-03T19:22-05:00` **closed** `cursor:grok47` node `portal-raw-and-anchors-2026-12-03-cursor-grok47` evidence `pass`

## measure-edges-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Name which shipped edges fail and which files are already claimed.
- **hypothesis** — If the formatters and the portal router are read only, then the failures are a missing portal raw route, an unclosed JD anchor, and a raw note that stays on loading.
- **metric** — failing edge checks, count; baseline this node; target a named list; guardrail read-only
- **change** — none
- **evidence** — pass. 3 failing checks. Theme, source, skills, and `http_portal.py` claims left untouched.
- **results** — `attempts/production-grade-pass/measure-edges-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/production-grade-pass/measure-edges-2026-12-03-cursor-grok47.md`

## portal-raw-and-anchors-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/portal_raw_jd.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/static/jd_format.js`, `dashboard/test_portal_raw_jd.py`, `dashboard/test_jd_highlight_colors.js`
- **parent** — measure-edges-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Serve untouched portal JD text and stop two JD display edges from lying.
- **hypothesis** — If the raw route runs before the portal 404, `</a>` is emitted before the href check, and a settled empty raw load uses a no-text note, then the three failing checks move from 3 to 0.
- **metric** — failing edge checks, count; baseline 3; target 0; guardrail claimed files untouched
- **change** — raw route module plus anchor close plus settled note; Pi restart
- **evidence** — pass. 3 → 0. Pi `/portal` 200. Anonymous raw 401.
- **results** — `attempts/production-grade-pass/portal-raw-and-anchors-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/production-grade-pass/portal-raw-and-anchors-2026-12-03-cursor-grok47.md`

## Scorecard

Mac static hashes matched Pi before the fix. After deploy, Pi `jobhunter-prod.service` is active and `/portal` is 200. Hard-refresh picks up `jd_format.js` via ETag revalidate (`?v=jd-links-1` is not the build id, so it is not immutable).

| Feature | Status | Fix or residual |
|---|---|---|
| JD views: Super original / Current / Champion | pass | Portal raw route was 404. Added `portal_raw_jd.py` ahead of the portal handler. Current, scrub, headings, and non-degrade re-tested (8 + 18 passed). Empty raw now says “no stored text” instead of “loading”. |
| JD inline links | pass | `javascript:` is dropped. A dropped href used to swallow the next words into the previous link because `</a>` was skipped. Closing tags are emitted first. Live on Pi. |
| Split-word scrub (S/alary) | pass | `formatJdHtml("S\\nalary: 100k")` → `Salary: 100k`. Defect scrub tests passed. |
| Skills extract, highlights, column align, soft gate | partial | Soft-fp fluff 1.000 → 0.000, tech 120/120. Bare `leadership.` is not highlighted. Column grid is `14em`. Recall/discovery is mid-flight on `attempts/skills-recall-gap.md` (audit script only). Lexicon not edited. |
| Meta colors, UNKNOWN, onsite, regions | partial | UNKNOWN omitted. `Remote, France` → `fr`. Onsite detector is in `catalog_tags.js`. Off-white and paper chip contrast is mid-flight on `attempts/multi-theme-paper.md`. `jd_format.js` still injects dark `:root` meta tokens after `theme.css`; a `body` rule of equal specificity can lose. Left for that claim. |
| Source chip click | partial | One URL links. Named Greenhouse among two URLs links. Missing URL stays empty. Many unmatched URLs stay a dead chip. `attempts/source-chip-click.md` owns the click path. Not edited. |
| Prune vs personal fit | pass | Closed prune graph: hard delete is age/URL/JD/dupes; personal fit is filters, favorites, and the onboarding default. Not re-swept on the live db tonight. |
| Onboarding → default filter | pass | `pytest dashboard/test_portal_onboarding.py` included in the 18. Skip stores `skipped` and does not install a filter. Complete writes `onboard-default`. |
| Live Open stamp + relative time | pass | Visible poll 30000 ms, hidden poll paused, age tick does not fetch, visibility paints ages immediately (overnight catch-up). Not watched on a live tab overnight. |
| Themes including paper | partial | Seven themes in the picker. Paper is not selectable yet. Contrast work is the open paper claim. |
| Empty / missing data | pass | Empty skills render nothing. Empty JD text says “No job description available.” Undated rows omit the relative age. Date-only posted ages keep a `~` when pull time is not a timestamp. |
| Portal vs personal OmniDex | pass | Personal OmniDex already had `/api/jobs/<id>/description/raw`. Portal now has the same untouched text. Source-chip parity is the open source claim. |
| Narrow width | residual low | Skill columns and source chips wrap in the shell CSS. No live phone viewport this pass. |
| Cache bust | pass | Shell assets restamped with the new build id on restart. `jd_format.js` revalidates. |

## Stopped

- 2026-12-03 — done — the three failing checks this node could own are 0, and the remaining edges sit on open paper, source, and skills claims — raw route, anchor close, and settled note pass on Pi
