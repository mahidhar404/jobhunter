# qa-live-2026-12-01-grok

- **owner** — cursor:jd-qa
- **status** — closed
- **parent** — format-jd-2026-12-01-grok
- **type** — measure
- **files** — none
- **since** — 2026-12-01T16:32-05:00

## Intent

Score `formatJdHtml` on real stored job descriptions and say whether the fixture pass holds on live text.

## Hypothesis

If the escape-first formatter is applied to diverse discovered descriptions, then at least 8 samples are XSS-safe and structured inputs gain a heading, field, or list, with fewer than 2 systematic failures, without writing jobs.db.

Belief this fork changes (forks only): n/a — measure after the fixture node. Prior node proved 3/3 fixtures, not live text.

## Metric

- **name** — live JD format quality (pass / weak / fail per sample)
- **baseline** — this node is the baseline (fixtures were 3/3; live count unknown)
- **target** — ≥8 samples; XSS-safe on all; structured samples not left as one giant paragraph; fewer than 2 systematic failure modes
- **guardrail** — read-only sqlite; no jobs.db writes; no full JD text or applicant PII in this doc; never submit, never CAPTCHA, never guess EEO
- **repeat** — read-only query of `data/jobs.db` discovered `job_description`, `node -e` require `dashboard/static/jd_format.js` `formatJdHtml`, score with the rubric below

Rubric (locked before scoring):

- **fail** — raw `<script`, `<img`, `<a `, or `onerror=` in HTML; or ≥2 bullet marks / line-bullets and `<li>` count &lt; 2; or markdown (`**` or setext underline) and zero headings, fields, and lists; or a known strong header on its own line and zero headings.
- **weak** — known strong header present but zero headings; or HTML tags in the source escaped into one paragraph; or numbered `1.` `2.` sequence and zero lists; or pipe-table source left as one paragraph.
- **pass** — otherwise, including a short or marker-free wall that stays prose.

Systematic failure: the same fail/weak cause on ≥2 samples.

## Change

none

## Evidence

Verdict: fail. Live quality 8 pass / 2 weak / 0 fail on 10 snippets (target: fewer than 2 systematic failure modes). Guardrail: held (read-only, no full JD text).

Two systematic modes, so the “fewer than 2” target missed. XSS held on all 10.

## Results (immutable)

Read-only `data/jobs.db` (`mode=ro`), status `discovered`, description length > 40. 5484 snippets. Length min/max/avg 86/542/536. 5475/5484 do not end on `.!?` (stored text is capped near 542 characters). No full JD bodies printed. Formatter: `node` require `dashboard/static/jd_format.js` `formatJdHtml`. All 10 repeats were stable. XSS: no raw script, img, or anchor.

| bucket | sha256[:10] | chars | newlines | headings | fields | li | p | giant p | xss | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| markdown | 3bc63cc26d | 537 | 6 | 0 | 1 | 0 | 2 | no | ok | pass |
| bullets | cf41b444e6 | 540 | 9 | 1 | 0 | 4 | 1 | no | ok | pass |
| glued header | c9acb3ec1c | 537 | 1 | 1 | 0 | 0 | 1 | no | ok | pass |
| short | 1b800d080b | 154 | 0 | 0 | 0 | 0 | 1 | yes | ok | pass |
| wall | aaee71a778 | 538 | 0 | 0 | 0 | 0 | 1 | yes | ok | pass |
| html tags | a203e3f582 | 535 | 6 | 0 | 0 | 0 | 1 | yes | ok | weak |
| pipes | c745caaf6c | 537 | 43 | 2 | 0 | 0 | 4 | no | ok | pass |
| numbered lines | 9fe2f42e40 | 541 | 8 | 0 | 0 | 0 | 1 | yes | ok | weak |
| plain lines | 445b5f3f4f | 533 | 8 | 0 | 0 | 0 | 1 | yes | ok | pass |
| own-line header | 4357bba3e5 | 539 | 6 | 1 | 0 | 0 | 2 | no | ok | pass |

Counts: 8 pass, 2 weak, 0 fail.

Broader scan (same rubric causes):

- Own-line allow-listed headers, prose (no `**` or setext rule): 539 snippets, 388 promoted, 151 missed. Misses are mostly different case (`About the role` 46, `ABOUT US` 14, `Minimum qualifications` 14) or ASCII apostrophe (`WHAT YOU'LL DO` / `What You'll Do` / `What you'll do` = 46). Header scan is case-sensitive, and `'` is escaped to `&#39;` before the scan. Markdown own-line misses: 7.
- Line-numbered `1.` / `2.` snippets: 6. Four stay a single paragraph (numbered split only runs inside one line, and the markdown path ignores `1.`).

Prior fixtures covered NUCOT markdown, one exact-case glued paragraph, and XSS only. They did not cover case, escaped apostrophes, or numbered lines.

Wall-of-text and short snippets correctly stay one paragraph. HTML snippets stay escaped (intentional). No product edit in this node.

## Addendum
