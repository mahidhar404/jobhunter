# fix-tags-regions-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-tags-regions-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/catalog_tags.js, dashboard/static/skills_extract.js, dashboard/static/jd_format.js, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/static/app.js, dashboard/static/index.html, dashboard/portal_catalog.py, scripts/discovery_filters.py, dashboard/jobs_export.py, dashboard/test_skills_extract.js, dashboard/test_jd_defect_scrub.py, dashboard/test_catalog_tags.js, scripts/test_region_unknown.py
- **since** — 2026-12-03T16:56-05:00

## Intent

Show real regions, drop UNKNOWN, emit onsite from the JD, gate soft skills, keep JD links, rejoin split headings, and link source chips.

## Hypothesis

If display region, work mode, skill gating, JD sanitize, and source URLs change together, then UNKNOWN chips are 0, the region menu includes live non-US countries, onsite recall on the held-out JD lines rises, and soft-skill false positives fall without dropping Python/AWS/SQL, without a hard prune.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — UNKNOWN display, region slugs, onsite detector hits, soft-skill FP rate, link/heading/source checks
- **baseline** — measure node: 1101 region unknown shown as UNKNOWN; onsite stamp 592; region menu US/India only
- **target** — UNKNOWN omitted; Indonesia, Czechia, France selectable; onsite on “work on-site” and “On-Site” lines; soft FP rate at least halved; anchors and Salary rejoin pass tests
- **guardrail** — never-submit; Python/AWS/SQL recall stays
- **repeat** — `node dashboard/test_catalog_tags.js`; `node dashboard/test_skills_extract.js`; `node dashboard/test_jd_defect_scrub` via `python3 dashboard/test_jd_defect_scrub.py` if pytest, else the file’s tests; `.venv/bin/python3 -m pytest scripts/test_region_unknown.py -q`

## Change

Display-only. `catalog_region` / `catalog_tags.js` name a country from the location (US and India kept; uppercase state tails stay US). Region menus rebuild from the loaded catalog. The region chip is omitted when the value is still unknown. Portal catalog fills undetermined work_mode from `jd_full.txt` (body only, disk cache `data/jd_work_mode_cache.json`, not jobs.db). Soft skills in `skills_extract.js` match only inside a requirements/qualifications block or on an explicit must/required/ability line. `jd_format.js` rejoins a 1–2 letter heading stub to a whitelist word and keeps http(s) anchors (`target=_blank`, `noopener`); `javascript:` hrefs are dropped. Source chips call `sourceUrlForName` (host match, else that source’s own URL, else the only URL).

## Evidence

pass. UNKNOWN chip class was `.tag.region` of stamp `unknown`; unresolved locations no longer render it (Remote Indonesia → Indonesia). Onsite stamp 593 → portal catalog 1095. Soft fluff FP 60/120 → 26/120. Salary rejoin, anchors, and source URL tests passed. Deployed and `jobhunter-prod.service` restarted.

## Results (immutable)

Measured 2026-12-03 on Pi `jobs.db` read-only, then the warmed portal snapshot.

- **UNKNOWN.** Cause: detail badges uppercased the region stamp `unknown`. Fix: omit the chip when `catalogRegionForJob` is empty; a named country replaces it. `doitintl-applied-software-engineer-ai-native` location `Remote Indonesia` displays Indonesia, not UNKNOWN. 603 eligible locations still have no country (no chip).
- **Regions added** (eligible 7966, catalog_region counts): US 5768, India 971, then France 97, Germany 79, Canada 51, UK 35, Poland 26, China 22, Bulgaria 20, Spain 19, Singapore 19, Morocco 17, Sweden 17, Netherlands 14, Australia 12, Belgium 12, Czechia 12, Hungary 12, Portugal 12, Ireland 11, Israel 11, South Korea 11, Switzerland 9, Brazil 8, Romania 8, Denmark 7, Mexico 7, Philippines 7, Vietnam 7, Malaysia 6, Finland 5, Luxembourg 4, Norway 4, Saudi Arabia 4, Turkey 4, South Africa 4, Austria 3, Italy 3, Japan 3, Thailand 3, Ukraine 3, Costa Rica 2, Hong Kong 2, Indonesia 2, New Zealand 2, and one each of UAE, Argentina, Colombia, Sri Lanka, Pakistan, Slovakia, Taiwan, Uruguay. US and India filters stay inclusive for undetermined locations. Other slugs are exact. `region_for_job` / prune unchanged.
- **Onsite.** Stamp before 593 (measure node 592). After JD-body upgrade: 1095 onsite, 1438 remote, 1851 hybrid, 3592 still unknown (portal snapshot, 7976 jobs). `impulsespace-supply-chain-data-analytics-intern-summer-2027` and `bridge-defense-statistician-mathematician` both resolve to onsite from `jd_full.txt`.
- **Soft-skill FP.** Held-out 120 live `jd_full.txt` files. Any soft-word job 77/120 (0.642) → gated tag 43/120 (0.358). Fluff (mention outside a requirements heading) 60/120 (0.500) → 26/120 (0.217). Fixture fluff 100/100 → 0/100, tech recall 120/120 (Python, AWS, and SQL). Live slice still had Python or AWS or SQL on 105/120.
- **JD links.** `renderStoredJdHtml` / `formatJdHtml` keep `https://example.com/itar` and link text `here` as `<a href target="_blank" rel="noopener noreferrer">`. `javascript:` is dropped. Super-original raw HTML with an anchor is sanitized the same way. `dashboard/test_jd_defect_scrub.py` passed.
- **Split headings.** `S` + `alary Range` → `Salary Range` on the plain and HTML paths. `A` / `the` and `Do` / `not` are not glued. Same test file passed.
- **Source chips.** `sourceUrlForName` opens rippling/greenhouse/ashby on their own URLs when several exist, opens the only URL when one exists, and leaves an unmatched name as a span when several URLs exist. Direct apply stays a span. Row click ignores `<a>`. `node dashboard/test_catalog_tags.js` passed.
- **Deploy.** Yes. Rsynced the files above to `/home/yoges/job-hunter-staging`. Warmed `data/jd_work_mode_cache.json` (299040 bytes). Restarted `jobhunter-prod.service`. `GET /catalog_tags.js?v=tags-regions-1` 200, `/portal` includes that script, `/app.js` includes `sourceUrlForName`. `/api/u/catalog` without a session is 401.

Repeat: `node dashboard/test_catalog_tags.js`; `node dashboard/test_skills_extract.js`; `.venv/bin/python3 dashboard/test_jd_defect_scrub.py`; `.venv/bin/python3 -m pytest scripts/test_region_unknown.py dashboard/test_jobs_export.py -q`.

## Addendum
