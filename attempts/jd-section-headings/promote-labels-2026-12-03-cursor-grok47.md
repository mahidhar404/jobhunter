# promote-labels-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-labels-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/static/omnidex-shell.css, dashboard/static/index.html, dashboard/static/portal.html, dashboard/test_jd_format.py, dashboard/test_jd_section_headings.py
- **since** — 2026-12-03T06:42-05:00

## Intent

Promote known section labels in `formatJdHtml`, including glued CamelCase, and style them as side headings.

## Hypothesis

If case-folded labels split only at a line edge, a colon, or CamelCase glue, and short labels ignore mid-sentence spaces, then labeled-fixture recall moves from the baseline misses to at least 0.90 and negative-set precision stays at least 0.95, with list counts held and structured HTML untouched.

Belief this fork changes (forks only): n/a — root. The measure node named the missed labels.

## Metric

- **name** — negative-set precision
- **baseline** — 1.0 on the probed false friends
- **target** — at least 0.95
- **guardrail** — recall at least 0.90, list retention, invented headings 0, structured Current list and heading counts held
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_jd_section_headings.py dashboard/test_jd_format.py dashboard/test_jd_view.py -q --tb=line`

## Change

`formatJdHtml` promotes the known label list, case-folded, only at a line edge, a same-line colon, or CamelCase glue. Short labels (Benefits, Requirements, Qualifications, Responsibilities, Compensation, Location, Preferred, Minimum, EEO, EOE, Must have, Nice to have) do not promote after a mid-sentence space. A following lowercase word, a bullet line, or an `&` / `and` continuation stays body text. Ampersand lines such as `Work Environment & Benefits` become one heading. Headings render as `h2.jd-heading.jd-section`. Side-heading CSS uses `--text`, `--sans`, and a `--blue` left bar. Champion entity decode rewrites text nodes only, so class attributes on structured HTML stay intact. Super original is still the raw route. `formatJdHtml` does not call the champion.

## Evidence

Verdict: pass. Negative precision 1.0 (target at least 0.95). Recall 1.0 on 28 labeled snippets (target at least 0.90). Guardrail: held.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_jd_section_headings.py dashboard/test_jd_format.py dashboard/test_jd_view.py -q --tb=line` → 15 passed.

Fixtures: 28 labeled snippets, 24 negative sentences. Recall 28/28. Negative fixtures with a heading: 0/24, precision 1.0. Every heading string was a source substring. Bullet fixtures kept their list counts. The equal-opportunity legal sentence stayed whole under the full heading. Greenhouse HTML stayed 2 headings and 4 list items. `selectJdChampion` on that HTML stayed source `current` with the same counts, real `</h2>` and `</li>`, and no `&quot;` in attributes. `formatJdHtml` does not call the champion.

Read-only Pi sample, 10 `jd_full.txt` files, scored locally against the previous Pi `jd_format.js`. Invented span max 0. 5-gram recall unchanged versus that file (minimum 0.9236 on both). List counts unchanged. Added headings were source labels: `Compensation` on its own line, `LOCATION`, and full `COMPENSATION & BENEFITS`. Georgia dropped the stub heading `Benefits` taken from `Work Environment & Benefits` and kept the full line as one heading, plus the other `&` title lines. Two HTML sidecars with real lists stayed source `current` (27 and 8 list items, 6 and 5 headings).

Spot-check, five jobs: 1-800 Contacts headings 5→5; the data-analyst posting 9→9 with 32 bullets kept; Clera legal gained the two real labels above and kept 8 bullets; Georgia kept full ampersand titles; OpenMined gained own-line `Compensation` and left `US employee benefits` as a paragraph.

Deployed static only: `jd_format.js`, `omnidex-shell.css`, `index.html`, `portal.html`. sha256 matched Mac and Pi. Live `GET /jd_format.js?v=jd-sec-1` sha256 `3da479b25333f6e9d32d2af594bacb2f809f51e1b8a5d72ab933be16140ab100`, `Cache-Control: public, max-age=0, must-revalidate`, body contains `jd-section-headings-1`. Portal HTML references `jd_format.js?v=jd-sec-1` and `section=jd-sec-1`. CSS sha256 `0bfe410eb11dad688379cd9da8aa07ef18ad22da4b429e483d803b27275619b2`. No service restart.

## Addendum
