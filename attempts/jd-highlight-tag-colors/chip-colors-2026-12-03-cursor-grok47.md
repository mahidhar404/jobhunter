# chip-colors-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-mono-2026-12-03-cursor-grok47
- **type** — change
- **files** — `dashboard/static/jd_format.js`, `dashboard/test_jd_highlight_colors.js`, `dashboard/static/index.html`, `dashboard/static/portal.html`
- **since** — 2026-12-03T05:43-05:00

## Intent

Paint each JD highlight with the chip color already linked to that term.

## Hypothesis

If skill labels already returned by `extractSkillGroups` are marked with that category’s chip colors, and existing salary, YOE, work-mode, visa, clearance, and location marks take their chip colors, with every other existing mark on a neutral class, then the fixture’s distinct `jd-hl-*` classes move from 0 to at least 6 (languages, frameworks, cloud, data, soft/other, salary) without a new lexicon row and without changing keyword mark strings when `skills_extract.js` is not loaded.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — distinct `jd-hl-*` classes on the measure fixture
- **baseline** — 0 (`jd-prune-hit` only)
- **target** — at least 6, including `jd-hl-skill-lang`, `jd-hl-skill-fw`, `jd-hl-skill-cloud`, `jd-hl-skill-data`, `jd-hl-skill-other`, and `jd-hl-salary`
- **guardrail** — no new lexicon entries; `highlightJdPlain` without `skills_extract.js` still emits `<mark class="jd-prune-hit">Remote</mark>` and `<mark class="jd-prune-hit">5 years</mark>`; search hit on Python stays; never submit; dummy text only
- **repeat** — `node dashboard/test_jd_highlight_colors.js`

## Change

`dashboard/static/jd_format.js` paints skill labels from `extractSkillGroups` with that category’s chip colors, and classifies existing salary, YOE, work-mode, visa, clearance, US-person, and location marks onto the matching chip colors. Other existing marks get `jd-hl-neutral`. `index.html` and `portal.html` query bumped to `jd-hl-1`. No lexicon rows. `app.js` and `portal.js` not edited.

## Evidence

pass. distinct `jd-hl-*` classes on the fixture 0 → 12 (target at least 6). Guardrail: held. Without `skills_extract.js`, Remote and 5 years stay `<mark class="jd-prune-hit">`.

## Results (immutable)

2026-12-03T05:48-05:00. `node dashboard/test_jd_highlight_colors.js` → OK. Fixture classes present: `jd-hl-skill-lang`, `jd-hl-skill-fw`, `jd-hl-skill-tool`, `jd-hl-skill-cloud`, `jd-hl-skill-data`, `jd-hl-skill-other`, `jd-hl-salary`, `jd-hl-yoe`, `jd-hl-mode`, `jd-hl-visa-no`, `jd-hl-visa-yes`, `jd-hl-clearance`. `classifyJdHighlightKind("India")` → `jd-hl-region`. `classifyJdHighlightKind("Director of Engineering")` → `jd-hl-neutral`. `classifyJdHighlightKind("US citizen")` → `jd-hl-us-person`.

Also green: `node dashboard/test_jd_tag_highlight.js`, `node dashboard/test_jd_prune_highlight.js`, `node dashboard/test_search_highlight.js`. `.venv/bin/python -m pytest -q dashboard/test_portal_detail_parity.py::test_highlight_is_escape_safe_and_marks_search_and_keywords dashboard/test_jd_view.py` → 4 passed.

Deploy: rsync `dashboard/static/jd_format.js` to `/home/yoges/job-hunter-staging/dashboard/static/jd_format.js`. sha256 `916f21fc497fbce891c38b257de05fc52b3832915e4dbb380cf45f583aa222a7` matches Mac, Pi disk, and loopback `GET /jd_format.js?v=jd-hl-1` (200, 102318 bytes, contains `jd-hl-skill-lang`). Pi `index.html` and `portal.html` query `jd-format-3` → `jd-hl-1` only. `GET /` and `GET /portal` include `jd-hl-1` and not `jd-format-3`. No service restart.

## Addendum
