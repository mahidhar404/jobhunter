# no-degrade-2026-12-03-cursor-grok47-nd

- **owner** — cursor:grok47/nd
- **status** — closed
- **parent** — measure-anduril-2026-12-03-cursor-grok47-nd
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/test_jd_view.py
- **since** — 2026-12-03T06:21-05:00

## Intent

Keep Champion on Current when Current already has lists, headings, or paragraph spacing, and rebuild from plain text only when Current is a wall.

## Hypothesis

If structured Current is patched in place (entity decode and dash or equals lines only) and chain-decode-rules runs only when Current has no lists, no headings, and fewer than two blocks, then the Anduril-style fixture champion list items move from 0 to at least 3 and headings stay at least 1, while a one-paragraph wall still equals the plain chain and `formatJdHtml` does not call the champion.

Belief this fork changes (forks only): n/a — root. The measure node named the plain-wall input as the cause. Yogesh then required surgical patches on any Current that already has lists, headings, or spacing.

## Metric

- **name** — champion `li` on the Anduril-style fixture
- **baseline** — 0, against Current 3
- **target** — at least 3, and headings at least 1
- **guardrail** — plain-fixture chain unchanged; `formatJdHtml` does not call the champion; Current remains the default mode
- **repeat** — `.venv/bin/python3 dashboard/test_jd_view.py`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`selectJdChampion` patches the Current HTML when it has a list, a heading, or at least two blocks. Entity decode runs on text nodes and dropped dash or equals lines are appended. `formatJdChampionHtml` runs only when Current is a single block with no lists or headings. If the result has fewer lists, fewer headings, or a much longer wall than Current, and plain-text recall is not at least 0.08 higher with 15 percent more text and an invented span of at most 40, the body shown is Current or the surgical patch. The view calls this on Champion only. Super original stays the raw route. Current stays the load default.

## Evidence

Verdict: pass. Fixture champion `li` 0 → 3 (target at least 3). Headings stayed at least 1. Guardrail: held.

## Results (immutable)

`.venv/bin/python3 dashboard/test_jd_view.py` → ok. `.venv/bin/python3 -m pytest dashboard/test_jd_format.py dashboard/test_jd_view.py -q --tb=line` → 12 passed.

Anduril-style fixture: HTML current `li` 3, headings at least 1. `formatJdChampionHtml` on the plain lines (no bullet markers) `li` 0. `selectJdChampion` source `current`, `li` 3, list text kept, `nbsp` absent, `---` restored. A one-paragraph wall's champion HTML equaled `formatJdChampionHtml`. Three spaced paragraphs stayed source `current`. `formatJdHtml` does not call the champion. `var mode = "current"` remains.

Pi: rsync `dashboard/static/jd_format.js` only. sha256 `cb643d57b482f6fb8b7294984d8c341c9812698d66874730551cb4b8e2fa0a0b` matches Mac, Pi disk, Tailscale `GET /jd_format.js?v=jd-hl-1`, and loopback `:8788` (200, 113688 bytes, `Cache-Control: public, max-age=0, must-revalidate`, ETag includes mtime). Body contains `jd-champion-nodegrade-1`. No catalog pass. No service restart.

## Addendum
