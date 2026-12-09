# portal-raw-and-anchors-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-edges-2026-12-03-cursor-grok47
- **type** — change
- **files** — `dashboard/portal_raw_jd.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/static/jd_format.js`, `dashboard/test_portal_raw_jd.py`
- **since** — 2026-12-03T19:18-05:00

## Intent

Serve untouched portal JD text and stop two JD display edges from lying.

## Hypothesis

If a signed-in catalog raw route runs before the portal 404, `</a>` is emitted before the href check, and a settled empty raw load uses a no-text note, then the three failing checks move from fail to pass without editing claimed theme, source, skills, or `http_portal.py` files.

## Metric

- **name** — failing edge checks (raw route, anchor close, settled note)
- **baseline** — 3
- **target** — 0
- **guardrail** — claimed files untouched; never-submit; sanitized description route still strips tags
- **repeat** — `dashboard/.venv` or repo `.venv/bin/python3 -m pytest dashboard/test_portal_raw_jd.py dashboard/test_jd_view.py -q`

## Change

Added `dashboard/portal_raw_jd.py` and called it before the portal 404 in `server.py` and `portal_standalone.py`. `sanitizeJdHtml` now emits `</a>` before the href check. A settled empty raw load says there is no stored text. Highlight fixture no longer expects a bare `leadership.` mark. Deployed those runtime files to the Pi and restarted `jobhunter-prod.service`.

## Evidence

pass. Failing edge checks 3 → 0. `pytest dashboard/test_portal_raw_jd.py dashboard/test_jd_view.py` 8 passed. Pi `/portal` 200, served `jd_format.js` contains the close and the no-text note, anonymous raw route 401, build `51f2148-182a982e-…` started `2026-12-04T00:20:17Z`. Guardrail held: `http_portal.py` still has no raw branch; theme, source, and skills claim files were not edited.

## Results

Signed-in `GET /api/u/jobs/job-raw/description/raw` returns the dummy string `<p>S</p>\nalary <script>alert(1)</script> keep` unchanged. The same handler returns 401 with no session and 404 for a job id outside the catalog snapshot. `sanitizeJdHtml` keeps `https://example.com/j` around `role`, closes the anchor, and drops `javascript:`. `node --check` on `jd_format.js` passed. Also re-ran `node dashboard/test_jd_highlight_colors.js`, `node dashboard/test_skills_extract.js` (soft-fp fluff 1.000 → 0.000, tech 120/120), and `pytest dashboard/test_jd_defect_scrub.py dashboard/test_jd_section_headings.py dashboard/test_portal_onboarding.py` (18 passed).
