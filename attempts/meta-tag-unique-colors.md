# Meta tags get unique colors; JD skills stay blue

- **question** — Can every skill mark in the JD use one blue, while each meta tag keeps a color of its own that is not that blue?
- **success** — skill JD color triplets from 6 to 1 (`--blue / --blue-dim / --blue-edge`); meta text hexes from a shared red/orange/green/blue set to 16 unique values, none `#3b9eff`
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No new skill lexicon rows. Do not edit open prune-to-filters paths (`app.js`, `portal.js`, `index.html`, `portal.html`, `portal.css`). Keyword mark strings stay exact when the skill extractor is not loaded. Skill chips keep their category colors.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

Prior graph: `attempts/jd-highlight-tag-colors.md` (category-colored skill marks). This task reverses the skill-mark half of that result.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-03T06:15-05:00` **open** `cursor:grok47` node `measure-collisions-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T06:15-05:00` **closed** `cursor:grok47` node `measure-collisions-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T06:15-05:00` **open** `cursor:grok47` node `unify-skill-split-meta-2026-12-03-cursor-grok47` parent `measure-collisions-2026-12-03-cursor-grok47` files: `dashboard/static/jd_format.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/theme.css`, `dashboard/test_jd_highlight_colors.js`
- `2026-12-03T06:21-05:00` **closed** `cursor:grok47` node `unify-skill-split-meta-2026-12-03-cursor-grok47` evidence `pass`

## measure-collisions-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count skill-mark and meta-chip colors before any recolor.
- **hypothesis** — If the current highlighter and chip CSS are read as-is, skill marks use six color triplets and Clearance shares a triplet with Staffing agency.
- **metric** — skill JD color triplets, count; baseline this node; target record the count; guardrail read-only
- **change** — none
- **evidence** — pass. 6 skill JD triplets; Clearance and Staffing agency both `--red`
- **results** — `attempts/meta-tag-unique-colors/measure-collisions-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/meta-tag-unique-colors/measure-collisions-2026-12-03-cursor-grok47.md`

## unify-skill-split-meta-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/jd_format.js`, `dashboard/static/omnidex-shell.css`, `dashboard/static/theme.css`, `dashboard/test_jd_highlight_colors.js`
- **parent** — measure-collisions-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Paint every skill mark in the JD with one blue, and give each meta tag its own color.
- **hypothesis** — If every skill mark uses one `jd-hl-skill` rule painted with the Languages blue triplet, and each meta chip and matching JD highlight uses its own `--meta-*` triplet, then fixture skill marks move from 6 color triplets to 1 blue triplet and the 16 meta text colors move from a shared red/orange/green/blue set to 16 unique hexes, none equal to `#3b9eff`, without a new lexicon row and without changing keyword mark strings when the extractor is not loaded.
- **metric** — skill JD color triplets, count, baseline 6, target 1 blue triplet; distinct meta text hexes, count, baseline Clearance = Staffing = `--red`, target 16 and none `#3b9eff`; guardrail exact Remote and 5 years marks without the extractor
- **change** — one `jd-hl-skill` blue rule; unique `--meta-*` chip and highlight colors
- **evidence** — pass. 6 → 1 skill triplet; 16 unique meta hexes; Clearance `#fb7185` ≠ Staffing `#8b5cf6`
- **results** — `attempts/meta-tag-unique-colors/unify-skill-split-meta-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/meta-tag-unique-colors/unify-skill-split-meta-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — 1 skill JD triplet (blue); 16 unique meta hexes, none `#3b9eff`
