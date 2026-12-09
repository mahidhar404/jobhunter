# Scrape HTML feasibility — 2026-12-01

Question: can scrape keep source formatting for every source?

Verdict: **partial**. No product change.

- Every scraper stores plain text. `clean_html_content` (`scripts/scrape_ats.py`) unescapes then `BeautifulSoup.get_text`. No `description_html`, no markdown store, no bleach/nh3.
- Display: `sanitize_job_description_for_display` strips tags; `jd_format.js` `formatJdHtml` escapes then rebuilds lists/headers. Full text is `resumes/<id>/jd_full.txt`; `jobs.json` preview is 500 chars. List API must not open `jd_full`.
- Easy (HTML already in the JSON, then discarded): Greenhouse `content`; Lever `description` / `lists[].content` / `additional`; Ashby API `descriptionHtml` (scraper keeps `descriptionPlain` only); Workable, Pinpoint, Rippling, SmartRecruiters, Teamtailor `content_html`; RSS `content:encoded`; Remotive, Remote OK, Jobicy, Himalayas, ExpressKaam.
- Medium: Built In (`bg-midnight` sibling) and Internshala / JazzHR (`#job-description` or ld+json) already fetch the page, then `get_text`. Adzuna is tagged but ~500 chars, no fuller field.
- Hard: LinkedIn and Indeed are JobSpy HTTP strings (`scout.py`, optional LinkedIn description fetch, never Chrome). PDF-looking bodies are rejected. Block/login pages are not JDs.
- Safe shape if built later: allowlist fragment, cap ~32–64KB, sidecar `jd.html`, plain text still derived for search. Not a one-line hook: UI assumes escaped text.
