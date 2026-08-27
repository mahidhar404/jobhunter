# ATS Platform Reference — slug patterns & public endpoints

Every applicant-tracking system whose public job boards can be addressed by a
company **slug**. "Verified here" = this project hit the endpoint live and parsed
real jobs during this run (2026-08-25).

Legend — **Slug-guessable**: you can try `companyname` and get a hit.
**Public JSON**: unauthenticated machine-readable feed.

---

## Tier 1 — clean public JSON APIs (highest value for AI/ML/DS scouting)

| Platform | Board URL | Public API endpoint | Verified here |
|---|---|---|---|
| **Greenhouse** | `job-boards.greenhouse.io/{slug}` | `boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true` | ✅ 13,366 tried |
| **Lever** | `jobs.lever.co/{slug}` | `api.lever.co/v0/postings/{slug}?mode=json` | ✅ 8,658 tried |
| **Ashby** | `jobs.ashbyhq.com/{slug}` | `api.ashbyhq.com/posting-api/job-board/{slug}` | ✅ 7,104 tried |
| **SmartRecruiters** | `careers.smartrecruiters.com/{slug}` | `api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100` | ✅ 6,527 tried |
| **Rippling ATS** | `ats.rippling.com/{slug}/jobs` | `api.rippling.com/platform/api/ats/v1/board/{slug}/jobs` | ✅ 5,752 tried |
| **Recruitee** | `{slug}.recruitee.com` | `{slug}.recruitee.com/api/offers/` | ✅ |
| **Breezy HR** | `{slug}.breezy.hr` | `{slug}.breezy.hr/json` | ✅ |
| **BambooHR** | `{slug}.bamboohr.com/careers` | `{slug}.bamboohr.com/careers/list` | ✅ |
| **Workable** | `apply.workable.com/{slug}` | `apply.workable.com/api/v1/widget/accounts/{slug}?details=true` | ⚠️ aggressive 429 rate-limiting; needs slow pacing |
| **Pinpoint** | `{slug}.pinpointhq.com` | `{slug}.pinpointhq.com/postings.json` | ✅ 406 tried |
| **Teamtailor** | `{slug}.teamtailor.com` | `{slug}.teamtailor.com/jobs.json` (JSON Feed) | ✅ |
| **Personio** | `{slug}.jobs.personio.com` | `{slug}.jobs.personio.com/search.json` | ✅ (also `/xml`) |
| **Oracle Cloud HCM** | `{host}/hcmUI/CandidateExperience/en/sites/{site}` | `{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?finder=findReqs;siteNumber={site}` | ✅ 1,278 tried |

**Workday** — `{tenant}.wd{N}.myworkdayjobs.com/{site}`; API is a **POST** to
`{tenant}.wd{N}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs` with body
`{"appliedFacets":{},"limit":20,"offset":0,"searchText":"machine learning"}`.
Not slug-guessable from a company name alone — you need tenant **+ datacenter (wd1/wd2/wd3/wd5/wd103…) + site name**. ✅ adapter built & verified.

---

## Tier 2 — HTML boards, parseable without a browser

| Platform | Board URL | Notes | Verified here |
|---|---|---|---|
| **iCIMS** | `careers-{slug}.icims.com/jobs/search?ss=1&in_iframe=1` | Jobs in `<li class="iCIMS_JobCardItem">`; title in `<h3>`, location in the "Job Locations" span (`US-KY-Somerset` format). Supports `&searchKeyword=`. | ✅ 11,066 candidates |
| **SAP SuccessFactors** | `{slug}.jobs2web.com/search/?q=` | Titles in `a.jobTitle-link`, locations in `span.jobLocation`. Also seen as `career{N}.successfactors.com` and `{co}.jobs.sap.com`. | ✅ 729 tried |
| **Taleo (Oracle)** | `{host}.tbe.taleo.net/{inst}/ats/careers/v2/searchResults?org={ORG}&cws=1` | Titles in `a.viewJobLink`. Org code required — not name-guessable. | ✅ 167 tried |
| **Jobvite** | `jobs.jobvite.com/{slug}/search` | Titles in `.jv-job-list-name`, locations in `.jv-job-list-location`. | ✅ 92 tried |
| **Avature** | `{slug}.avature.net/careers/SearchJobs` | Anchors to `*JobDetail*`. | ✅ 126 tried |
| **Recruiterbox / Trakstar Hire** | `{slug}.recruiterbox.com` | Job anchors carry `[City, ST]` prefixes. Public REST needs a key. | ✅ 314 tried |
| **UKG Pro / UltiPro** | `recruiting.ultipro.com/{CODE}/JobBoard/{guid}` | **POST** to `…/JobBoardView/LoadSearchResults` with `{"opportunitySearch":{"Top":50,"Skip":0,"QueryString":"","OrderBy":[]}}` and `Content-Type: application/json` — an empty body returns 0 results, a missing content-type returns 415. Locations are structured. | ✅ 107 tried |

---

## Tier 3 — JavaScript-rendered (need a headless browser or private XHR)

Slugs are included in the master list, but live verification needs Playwright/Puppeteer.

| Platform | Board URL | Blocker |
|---|---|---|
| **Paycom** | `paycomonline.net/v4/ats/web.php/portal/{clientkey}/career-page` | Confirmed: the 197 KB career page contains **no** job data at all — fully client-side. 32-char client key, not guessable. |
| **Paylocity** | `recruiting.paylocity.com/Recruiting/Jobs/All/{guid}` | GUID-addressed, JS-rendered |
| **ADP Workforce Now** | `workforcenow.adp.com/…recruitment.html?cid={guid}&ccId={id}` | GUID + ccId, JS-rendered |
| **Dayforce (Ceridian)** | `jobs.dayforcehcm.com/{slug}/CANDIDATEPORTAL` | JS-rendered; no stable public JSON found |
| **Cornerstone (CSOD)** | `{slug}.csod.com/ux/ats/careersite/{id}/home` | `/services/x/career-site/v1/search` returns 401 without a session |
| **Eightfold AI** | `{slug}.eightfold.ai/careers` | `/api/apply/v2/jobs` returns 403 even with Referer, Accept, sec-fetch-* and X-Requested-With set |
| **Gem** | `jobs.gem.com/{slug}` | Next.js shell; `/api/v1/job-board/…`, `/_next/data/…` and `api.gem.com` all 403/404 |
| **Phenom People** | `{brand-careers-domain}/api/jobs` | Per-brand custom domains, inconsistent API paths |

---

## Tier 4 — regional ATSs (in master list; low USA yield)

`join.com` (23.5k slugs, EU) · `gupy.io` (BR) · `herp.careers` + `hrmos.co` (JP) ·
`mokahr.com` + `zhiye.com`/Beisen (CN) · `darwinbox.com` (IN) · `softgarden.io` (DE) ·
`keka.com` (IN) · `pageuppeople.com` (AU/NZ) · `seek.com.au` (AU) · `infojobs.net` (ES)

---

## Other ATS / job-board slugs worth knowing (not in the scraped corpus)

These are real, slug-addressable boards; add them to a scout if you want maximum reach.

- **Greenhouse EU** — `job-boards.eu.greenhouse.io/{slug}` (EU data-residency boards)
- **Comeet** — `comeet.co/jobs/{slug}/{token}` (token required)
- **Homerun** — `{slug}.homerun.co`
- **JOIN** — `join.com/companies/{slug}`
- **Polymer** — `polymer.co/{slug}`
- **Dover** — `app.dover.io/jobs/{slug}`
- **Getro / Consider** — VC talent networks: `{fund}.getro.com`, `jobs.consider.com/{slug}`
- **Wellfound (AngelList)** — `wellfound.com/company/{slug}/jobs`
- **Y Combinator** — `workatastartup.com/companies/{slug}`
- **RippleMatch / Handshake / Simplify** — aggregators, not per-company slugs
- **JobScore** — `careers.jobscore.com/careers/{slug}`
- **ClearCompany** — `{slug}.clearcompany.com`
- **CATS** — `{slug}.catsone.com/careers`
- **Crelate** — `{slug}.crelate.com`
- **JobDiva / Bullhorn** — staffing-agency ATSs, agency-slug addressed
- **Zoho Recruit** — `{slug}.zohorecruit.com/jobs/Careers`
- **Freshteam** — `{slug}.freshteam.com/jobs`
- **Manatal** — `{slug}.manatal.com/careers`
- **HiBob** — `{slug}.hibob.com` (careers via partner ATS)
- **Ceipal** — `{slug}.ceipal.com`
- **Occupop**, **Applied** (`beapplied.com/{slug}`), **Workzoom**, **Loxo**

---

## Practical scouting recipe

1. Start with **Greenhouse + Ashby + Lever** — the densest AI/ML/DS concentration per request.
2. Add **Workday + Oracle HCM + iCIMS + SuccessFactors** for large non-tech employers
   (banks, hospitals, retailers, defense) that hire data scientists in volume.
3. Slug guessing works well on Greenhouse/Lever/Ashby: try `name`, `namewithoutspaces`,
   `name-with-hyphens`, `nameai`, and the name minus `inc|labs|technologies`.
4. Workday/Oracle/Taleo/Paycom/Paylocity/ADP use opaque tenant codes or GUIDs —
   harvest those from company career-page redirects, not by guessing.
5. Re-run boards, not candidates. Liveness is stable; job lists change daily.
