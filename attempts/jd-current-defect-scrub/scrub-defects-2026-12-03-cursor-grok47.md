# scrub-defects-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-defects-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/test_jd_defect_scrub.py, dashboard/static/index.html, dashboard/static/portal.html
- **since** — 2026-12-03T07:18-05:00

## Intent

Scrub systematic Current display defects in place, including when Champion would otherwise keep the structured body.

## Hypothesis

If `jd_format.js` repairs Latin-1/cp1252 mojibake, leftover `Â`, C1 controls, invisible characters, NBSP, visible entities, empty HTML paragraphs, and stranded punctuation before paint, then on the same 160-job sample the mojibake, lone `Â`, C1, stranded colon, HTML empty-paragraph, NBSP, visible-entity, and zero-width job counts move from 5, 5, 5, 5, 13, 12, 3, and 2 to 0, core defect jobs fall from 76 to at most 38, and a clean Anduril-style list keeps its list and heading counts.

Belief this fork changes (forks only): n/a — the measure node named the classes.

## Metric

- **name** — core defect jobs
- **baseline** — 76 of 160
- **target** — at most 38, and mojibake, lone Â, C1, stranded colon, HTML empty paragraph, NBSP, visible entity, and zero-width job counts at 0
- **guardrail** — clean Anduril-style list item and heading counts unchanged
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_jd_defect_scrub.py dashboard/test_jd_format.py dashboard/test_jd_view.py dashboard/test_jd_section_headings.py -q --tb=line` then the same Pi sample scored through `renderStoredJdHtml` / `formatJdHtml`

## Change

`scrubJdText` in `dashboard/static/jd_format.js` repairs Latin-1 and cp1252 mojibake runs, maps leftover C1 controls through the cp1252 table, strips leftover `Â` except before a lowercase letter, strips soft hyphens, zero-width and RTL marks, turns NBSP into space, decodes entities, drops ATX `#` marks, rejoins `:`, `;`, `,`, a leading `.`, and salary dashes, and collapses 3+ newlines to one blank line. `renderStoredJdHtml` scrubs text nodes and drops empty paragraphs, 3+ `<br>`, and punctuation-only paragraphs. Champion runs that scrub on structured Current and says “no upgrade” only when the HTML is unchanged. Cache query `jd-scrub-1`.

## Evidence

Verdict: pass. Named class counts on the 160-job sample are 0 after the scrubber (target 0). Core defect jobs on that render are 0 for those classes (baseline 76, target at most 38). Guardrail: held. HTML list drops 0, heading drops 0. Clean Anduril-style fixture HTML is unchanged.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_jd_defect_scrub.py dashboard/test_jd_format.py dashboard/test_jd_view.py dashboard/test_jd_section_headings.py -q --tb=line` → 22 passed. The defect file covers the Travoom Latin-1 and cp1252 forms, C1 quotes, bullets, dashes, blank lines, a kept paragraph break, stranded colon, semicolon, period, salary dash, social commas, a leading period, a place hyphen, zero-width, soft hyphen, RTL, NBSP, entities, ATX headings, a clean sentence, clean HTML lists, HTML NBSP, HTML entities, HTML blanks, an HTML colon, HTML mojibake, and champion on both a mojibake list and the clean list.

Same 160 jobs as the measure node, inputs read from Pi, rendered locally with the new `formatJdHtml` / `renderStoredJdHtml`. After visible-text unescape: mojibake 0, `Â` 0, C1 0, stranded colon/semicolon 0, stranded punctuation 0, empty `<p>` 0, NBSP 0, visible entities 0, zero-width 0. HTML jobs whose list count or heading count fell: 0 and 0.

Travoom plain, translation architect, before: `todayâ\u0080\u0099s ticket exchanges` and `Company DescriptionÂ`. After: `today’s ticket exchanges` and `Company Description` with the sentence text otherwise intact.

Deployed. rsync `dashboard/static/jd_format.js` only. Pi HTML query `jd-sec-1` → `jd-scrub-1` in `index.html` and `portal.html` (backups `/tmp/index.html.bak-jd-scrub-1` and `/tmp/portal.html.bak-jd-scrub-1`). sha256 `21c961b5766a6edf1b2d5395224d316ae80b58bd404391682f61a0a8a91ec845` matches Mac, Pi disk, and loopback `GET /jd_format.js?v=jd-scrub-1` (200, 126502 bytes, `Cache-Control: public, max-age=0, must-revalidate`, body contains `jd-defect-scrub-1`). Live `/` and `/portal` reference `jd-scrub-1`. No service restart.

Skipped, and why: pipe-separated title lines (4) are not tables. `%20` inside two image paths would rewrite URLs. One `...` ellipsis is intentional. One glued `ResponsibilitiesWork` is already split by the existing heading pass. `₹`, arrows, emoji, `§`, and `¢` are real characters. Newlines sitting between HTML tags are not painted; the painted blanks were empty paragraphs and `<br>` runs, which went to 0.

## Addendum
