# lexicon-support3-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-baseline-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/skills_extract.js, dashboard/test_skills_extract.js, dashboard/static/index.html
- **since** — 2026-12-03T04:20-05:00

## Intent

Add the missing skill names that the frozen extra lexicon already copies out of train JDs at least three times.

## Hypothesis

If `skills_extract.js` gains the 45 extra-lexicon skills whose names are not already in the product lexicon and whose train support is at least 3, using those same patterns and categories, then test micro recall moves from 0.7484 to at least 0.85, micro precision stays at least 0.98, ungrounded rate stays at most 0.01, category coverage stays at least 0.8985, empty-when-gold stays at most 0.0164, and the guard sentences still pass.

Belief this fork changes: n/a — first change. The measure node’s bottleneck is missing names (434 of 449 train extra-only mentions), not alias widenings and not HTML parsing.

## Metric

- **name** — test micro skill-span recall
- **baseline** — 0.7483870967741936 (348/465) on frozen `gold_test.jsonl`
- **target** — recall ≥ 0.85; precision ≥ 0.98; ungrounded rate ≤ 0.01; category coverage ≥ 0.8985; empty rate ≤ 0.0164; guard_fails empty
- **guardrail** — no skill whose name or alias is absent from the JD; Excel/Go/R false-span behavior unchanged; never submit; never CAPTCHA; never guess EEO; jobs.json untouched
- **repeat** — `node attempts/skills-extract-champion/run_skills.js score --extract dashboard/static/skills_extract.js --gold attempts/skills-extract-champion/corpus/gold_test.jsonl --jobs attempts/skills-extract-champion/corpus/test.jsonl`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Added 45 lexicon rows to `dashboard/static/skills_extract.js` for names absent from the product lexicon with train support at least 3, copying the frozen extra-lexicon pattern and category. Bumped the OmniDex script query in `dashboard/static/index.html` from `skills-tags-1` to `skills-tags-2`. Did not edit `portal.html` (open claim). Did not change Excel, Go, or R patterns.

## Evidence

pass. Test micro recall 0.7484 → 0.9269 (431/465), target ≥ 0.85. Micro precision 0.9971 → 0.9977, target ≥ 0.98. Ungrounded rate 0 → 0. Category coverage 0.8985 → 0.9797. Empty-when-gold 0.0164 → 0.0164. Guard sentences still pass. Pi file was not copied.

## Results (immutable)

`node dashboard/test_skills_extract.js` → `OK test_skills_extract.js`.

`node attempts/skills-extract-champion/run_skills.js score --extract dashboard/static/skills_extract.js --gold attempts/skills-extract-champion/corpus/gold_test.jsonl --jobs attempts/skills-extract-champion/corpus/test.jsonl --out attempts/skills-extract-champion/results/champion-test.json`

jobs 65, gold_mentions 465, pred_mentions 432, tp 431, recall_micro 0.9268817204301075, precision_micro 0.9976851851851852, recall_macro 0.9346275175621126, precision_macro 0.9815573770491803, category_coverage 0.9796954314720813, category_pairs 197, empty_when_gold 1, gold_nonempty 61, empty_rate 0.01639344262295082, ungrounded 0, guard_fails [].

The single test false positive is `Excel` on `msci-ai-engineer`. Train score after the same edit: recall_micro 0.9284750337381916, precision_micro 0.9949385394070861, ungrounded 0. Train false positives stayed Excel 5, Go 1, R 1.

`ssh -i ~/.ssh/jobhunter_pi yoges@100.126.51.72` printed a Tailscale SSH check and did not return a remote shell. The rsync was not run. Prod `skills_extract.js` was not replaced.

## Addendum
