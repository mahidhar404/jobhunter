# unify-skill-split-meta-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-collisions-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/static/omnidex-shell.css, dashboard/static/theme.css, dashboard/test_jd_highlight_colors.js
- **since** — 2026-12-03T06:15-05:00

## Intent

Paint every skill mark in the JD with one blue, and give each meta tag its own color.

## Hypothesis

If every skill mark uses one `jd-hl-skill` rule painted with the Languages blue triplet, and each meta chip and matching JD highlight uses its own `--meta-*` triplet, then fixture skill marks move from 6 color triplets to 1 blue triplet and the 16 meta text colors move from a shared red/orange/green/blue set to 16 unique hexes, none equal to `#3b9eff`, without a new lexicon row and without changing keyword mark strings when the extractor is not loaded.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — skill JD color triplets; distinct meta text hexes
- **baseline** — 6 skill triplets; Clearance and Staffing agency both `--red`
- **target** — 1 skill triplet (`--blue / --blue-dim / --blue-edge`); 16 unique meta hexes; none `#3b9eff`; Clearance hex ≠ Staffing hex
- **guardrail** — keyword marks stay exact without the extractor; skill chips keep category colors; no lexicon edit
- **repeat** — `node dashboard/test_jd_highlight_colors.js`

## Change

`jd_format.js` emits one `jd-hl-skill` class for every skill mark and paints that class, plus the old category class names, with `--blue / --blue-dim / --blue-edge`. Meta chips and the JD highlights that already exist for them use separate `--meta-*` triplets. The same sheet restyles the chips, because `index.html` is on an open prune claim. `omnidex-shell.css` and `theme.css` carry the same chip tokens. Skill chip rules were left on their category colors. No lexicon edit. `app.js`, `portal.js`, `index.html`, and `portal.html` on the Mac were not edited.

## Evidence

pass. Skill JD triplets 6 → 1 (`--blue / --blue-dim / --blue-edge`). Meta text hexes 16, all different, none `#3b9eff`. Clearance `#fb7185` ≠ Staffing `#8b5cf6`. Guardrail held.

Verdict: pass. skill JD triplets 6 → 1 (target 1). Meta text hexes shared red → 16 unique (target 16, none `#3b9eff`). Guardrail: held.

## Results (immutable)

2026-12-03T06:21-05:00. `node dashboard/test_jd_highlight_colors.js` → OK. Fixture skill marks are `jd-hl jd-hl-skill` for Python, React, Docker, Snowflake, Tableau, leadership, MySQL, and SQL. No `jd-hl-skill-lang` (or fw/tool/cloud/data/other) on a mark. Salary, YOE, Hybrid, both visa phrases, and Security clearance still get their own `jd-hl-*` classes. Without `skills_extract.js`, `Python` stays `search-hit`, `Remote` and `5 years` stay `jd-prune-hit`, and `jd-hl-` count is 0. `skills_extract.js` has no `jd-hl-skill` string. `.tag.skill-fw` in `omnidex-shell.css` is still `--green`.

Dark meta text hexes: salary `#e04a1a`, yoe `#fde047`, region `#7ef0c4`, clearance `#fb7185`, staffing `#8b5cf6`, direct `#3dbf8a`, mode `#a3e635`, visa-no `#94a3b8`, visa-yes `#e879f9`, easy `#fb923c`, unresolved `#f43f5e`, posted `#d4a574`, us-person `#d9f99d`, c2c `#cbd5e1`, incomplete `#c4b5fd`, closed `#fecaca`.

Deploy: rsync of `jd_format.js`, `omnidex-shell.css`, and `theme.css` to `/home/yoges/job-hunter-staging/dashboard/static/`. sha256 matches Mac and Pi disk: js `df8f362fc843250e714674d3a3f66655972a8ac79a686f7ddeb97eed5dfe82ea`, shell `b19c57b07a470221d6a3e50a15d7bdf9581c85569592c77b6f316bc292944f1f`, theme `771087b726496f6a90d1f18a141c1448a37eb72fd448e865eb2c0af5cf57fbde`. Pi HTML query only: `jd-hl-1` → `jd-hl-2`, shell `&meta=meta-colors-1`, `theme.css?v=meta-colors-1`. Backup `/home/yoges/backup-meta-colors-20261203-112109`. Loopback `GET /jd_format.js?v=jd-hl-2` 200, 104517 bytes, contains the shared blue rule and `--meta-staffing:#8b5cf6`, and does not contain `.jd-hl-skill-fw{color:var(--green)`. `GET /` contains `jd-hl-2` once and not `jd-hl-1`. `GET /portal` contains `jd-hl-2` and `meta-colors-1`. No service restart. Mac `index.html` and `portal.html` were not edited.

## Addendum
