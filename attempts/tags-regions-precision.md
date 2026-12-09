# Regions, UNKNOWN chips, onsite, skill precision, JD links

- **question** — Why do Open jobs show a useless UNKNOWN chip, hide on-site, and offer only US/India, and which JD/source bugs are systematic?
- **success** — UNKNOWN chips omitted unless a real region is known; region filter lists every live catalog region (US and India kept); onsite chips rise on jobs whose JD states on-site; soft-skill false-positive rate on a held-out slice drops without losing Python/AWS/SQL recall; JD http(s) links stay clickable; split headings such as Salary rejoin; source chips open that source’s URL.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No secrets or applicant PII in this graph. Filters, not a hard prune. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-03T16:45-05:00` **open** `cursor:grok47` node `measure-tags-regions-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T16:55-05:00` **closed** `cursor:grok47` node `measure-tags-regions-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T16:56-05:00` **open** `cursor:grok47` node `fix-tags-regions-2026-12-03-cursor-grok47` parent `measure-tags-regions-2026-12-03-cursor-grok47` files: `dashboard/static/catalog_tags.js`, `dashboard/static/skills_extract.js`, `dashboard/static/jd_format.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/app.js`, `dashboard/static/index.html`, `dashboard/portal_catalog.py`, `scripts/discovery_filters.py`, `dashboard/jobs_export.py`, `dashboard/test_skills_extract.js`, `dashboard/test_jd_defect_scrub.py`, `dashboard/test_catalog_tags.js`, `scripts/test_region_unknown.py`
- `2026-12-03T17:04-05:00` **closed** `cursor:grok47` node `fix-tags-regions-2026-12-03-cursor-grok47` evidence `pass`

## measure-tags-regions-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Name the UNKNOWN chip, the region gap, and the onsite miss from the live Open catalog.
- **hypothesis** — If the Open catalog is counted read-only, then UNKNOWN is one chip class and onsite misses are JD-body hits the list stamp never saw, without breaking never-submit.
- **metric** — catalog counts; baseline this node; target a named chip class plus onsite/region counts; guardrail read-only jobs.db
- **change** — none
- **evidence** — pass. Eligible 7929. Region stamps us 5789, unknown 1101, india 1035, blank 4. Work mode unknown 5185, remote 1159, hybrid 993, onsite 592. UNKNOWN is `.tag.region` of stamp `unknown`.
- **results** — `attempts/tags-regions-precision/measure-tags-regions-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/tags-regions-precision/measure-tags-regions-2026-12-03-cursor-grok47.md`

## fix-tags-regions-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/catalog_tags.js`, `dashboard/static/skills_extract.js`, `dashboard/static/jd_format.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/app.js`, `dashboard/static/index.html`, `dashboard/portal_catalog.py`, `scripts/discovery_filters.py`, `dashboard/jobs_export.py`, `dashboard/test_skills_extract.js`, `dashboard/test_jd_defect_scrub.py`, `dashboard/test_catalog_tags.js`, `scripts/test_region_unknown.py`
- **parent** — measure-tags-regions-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Show real regions, drop UNKNOWN, emit onsite from the JD, gate soft skills, keep JD links, rejoin split headings, and link source chips.
- **hypothesis** — If display region, work mode, skill gating, JD sanitize, and source URLs change together, then UNKNOWN chips are 0, the region menu includes live non-US countries, onsite recall on the held-out JD lines rises, and soft-skill false positives fall without dropping Python/AWS/SQL, without a hard prune.
- **metric** — UNKNOWN display, region slugs, onsite detector hits, soft-skill FP rate, link/heading/source checks; baseline measure node; target UNKNOWN omitted, Indonesia/Czechia/France selectable, onsite on “work on-site” / “On-Site” lines, soft FP rate at least halved, anchors and Salary rejoin pass tests; guardrail never-submit and tech-skill recall
- **change** — catalog region + JD work-mode fill + soft-skill gate + JD anchors/split headings + source-chip URLs
- **evidence** — pass. Onsite 593 → 1095. Fluff soft-skill FP 0.500 → 0.217 on 120 JDs. UNKNOWN omitted. Deployed.
- **results** — `attempts/tags-regions-precision/fix-tags-regions-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/tags-regions-precision/fix-tags-regions-2026-12-03-cursor-grok47.md`

## Stopped
