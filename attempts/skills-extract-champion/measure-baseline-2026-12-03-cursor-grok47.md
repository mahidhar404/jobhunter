# measure-baseline-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/skills-extract-champion/build_corpus.py, attempts/skills-extract-champion/extra_lexicon.js, attempts/skills-extract-champion/freeze_gold.js, attempts/skills-extract-champion/eval_skills.js, attempts/skills-extract-champion/corpus/
- **since** — 2026-12-03T03:50-05:00

## Intent

Record baseline skill-span recall, precision, category coverage, grounding, and empty-when-gold rate of the current extractor on a frozen held-out JD sample.

## Hypothesis

If the current `dashboard/static/skills_extract.js` is scored on a frozen test split against gold built only from JD spans (current extractor union a second-pass lexicon that copies matched tokens), the test set has at least 40 jobs and the script prints micro recall, micro precision, category coverage, ungrounded rate, and empty-when-gold rate. No product file changes.

Belief this fork changes: n/a — root.

## Metric

- **name** — test micro skill-span recall; also micro precision, category coverage, ungrounded rate, empty-when-gold rate
- **baseline** — this node is the baseline
- **target** — test n ≥ 40; all five numbers recorded from `eval_skills.js` on the frozen test gold
- **guardrail** — no product edit; gold spans must occur in the JD text; no applicant PII; never submit; never CAPTCHA; never guess EEO; jobs.json untouched
- **repeat** — `node attempts/skills-extract-champion/eval_skills.js --extract dashboard/static/skills_extract.js --gold attempts/skills-extract-champion/corpus/gold_test.jsonl --jobs attempts/skills-extract-champion/corpus/test.jsonl`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

pass. Test n 65. Micro recall 0.7484 (348/465). Micro precision 0.9971 (348/349). Category coverage 0.8985. Ungrounded rate 0. Empty-when-gold 0.0164 (1/61). Guard sentences 0 fails.

## Results (immutable)

Corpus: 300 jobs drawn from the 418-job jd-champion pool (`jd_full.txt` text), seed 20261203. Splits: train 172, dev 63, test 65. Sources in the draw: 25. Two repair moves into test before any skill fitting: `non_english_mix` (`ampace-machine-learning-algorithm-engineer`), `amazon_style` (`trm-labs-senior-ai-engineer-ai-automation`). Emails and phone-like numbers redacted. Id hashes in `corpus/split_stats.json`.

Gold rule, frozen in `corpus/gold_*.jsonl` before this score: current extractor spans, minus three train-audited false spans, union the extra lexicon. False spans dropped from gold: lowercase verb “excel” (capital-E `Excel` kept), `Go` only when the hit is `Go-Live` or `Go Live`, `R` only when the hit is `R&D`. Extra-lexicon fixes before freeze, from train context only: `JS` must not be the suffix of `.js`; `C` must not be the C in `C++`; `Workday` removed because both train hits were apply-portal boilerplate. Every extra hit stores a surface copied from the JD text.

`node attempts/skills-extract-champion/run_skills.js score --extract dashboard/static/skills_extract.js --gold attempts/skills-extract-champion/corpus/gold_test.jsonl --jobs attempts/skills-extract-champion/corpus/test.jsonl`

Test: jobs 65, gold mentions 465, pred 349, tp 348, recall_micro 0.7483870967741936, precision_micro 0.997134670487106, recall_macro 0.7921632211449033, precision_macro 0.9812646370023419, category_coverage 0.8984771573604061 (197 category pairs), empty_when_gold 1 / gold_nonempty 61, ungrounded 0, guard_fails [].

Train, same extractor, used only to name the bottleneck: gold mentions 1482, tp 1033, recall_micro 0.6970310391363023, precision_micro 0.9932692307692308. Extra-only mentions 449, of which 15 are alias forms of names already in the lexicon (Machine Learning via `ML` 14, Hive 1) and 434 are names the lexicon does not contain. 45 of those new names occur at least 3 times and account for 343 mentions. Top false positives versus gold are Excel 5, Go 1, R 1, matching the three false-span rules. The second pass uses the same plain text as the extractor, so the miss is missing names, not HTML lists or section parsing.

Repeat command is the score line above. Extractor sha256 is in `corpus/gold_meta.json`.

## Addendum
