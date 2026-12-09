# Skills extract champion

- **question** — On a large held-out set of real JDs, does the skills section recover skill spans and the six product categories that are actually written in the posting, without emitting skills that are not in the JD?
- **success** — test micro skill-span recall from the measured baseline upward, with micro precision staying at or above 0.98, ungrounded rate at or below 0.01, and category coverage not falling
- **guardrails** — never submit, never CAPTCHA, never guess EEO or work-auth; no applicant PII; do not read profile.json, credentials, or tailored resumes; public JD text only; do not hand-edit jobs.json; do not edit open JD-formatter claims; gold spans must be copied from the JD
- **status** — blocked

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T03:50-05:00` **open** `cursor:grok47` node `measure-baseline-2026-12-03-cursor-grok47` parent `none` files: `attempts/skills-extract-champion/build_corpus.py`, `attempts/skills-extract-champion/extra_lexicon.js`, `attempts/skills-extract-champion/freeze_gold.js`, `attempts/skills-extract-champion/eval_skills.js`, `attempts/skills-extract-champion/corpus/`
- `2026-12-03T04:20-05:00` **closed** `cursor:grok47` node `measure-baseline-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T04:21-05:00` **open** `cursor:grok47` node `lexicon-support3-2026-12-03-cursor-grok47` parent `measure-baseline-2026-12-03-cursor-grok47` files: `dashboard/static/skills_extract.js`, `dashboard/test_skills_extract.js`, `dashboard/static/index.html`
- `2026-12-03T04:40-05:00` **closed** `cursor:grok47` node `lexicon-support3-2026-12-03-cursor-grok47` evidence `pass`

## measure-baseline-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/skills-extract-champion/build_corpus.py`, `attempts/skills-extract-champion/extra_lexicon.js`, `attempts/skills-extract-champion/freeze_gold.js`, `attempts/skills-extract-champion/eval_skills.js`, `attempts/skills-extract-champion/corpus/`
- **parent** — none
- **type** — measure
- **intent** — Record baseline skill-span recall, precision, category coverage, grounding, and empty-when-gold rate of the current extractor on a frozen held-out JD sample.
- **hypothesis** — If the current `dashboard/static/skills_extract.js` is scored on a frozen test split against gold built only from JD spans (current extractor union a second-pass lexicon that copies matched tokens), the test set has at least 40 jobs and the script prints micro recall, micro precision, category coverage, ungrounded rate, and empty-when-gold rate. No product file changes.
- **metric** — test micro skill-span recall; also micro precision, category coverage, ungrounded rate, empty-when-gold rate; baseline this node; target test n ≥ 40 and all five numbers recorded; guardrail no product edit and gold spans occur in the JD
- **change** — none
- **evidence** — pass. Test n 65; micro recall 0.7484 (348/465); micro precision 0.9971 (348/349); category coverage 0.8985; ungrounded 0; empty-when-gold 0.0164
- **results** — `attempts/skills-extract-champion/measure-baseline-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skills-extract-champion/measure-baseline-2026-12-03-cursor-grok47.md`

## lexicon-support3-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/skills_extract.js`, `dashboard/test_skills_extract.js`, `dashboard/static/index.html`
- **parent** — measure-baseline-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Add the missing skill names that the frozen extra lexicon already copies out of train JDs at least three times.
- **hypothesis** — If `skills_extract.js` gains the 45 extra-lexicon skills whose names are not already in the product lexicon and whose train support is at least 3, using those same patterns and categories, then test micro recall moves from 0.7484 to at least 0.85, micro precision stays at least 0.98, ungrounded rate stays at most 0.01, category coverage stays at least 0.8985, empty-when-gold stays at most 0.0164, and the guard sentences still pass.
- **metric** — test micro skill-span recall; baseline 0.7484; target ≥ 0.85 with precision ≥ 0.98, ungrounded ≤ 0.01, category coverage ≥ 0.8985, empty rate ≤ 0.0164; guardrail no ungrounded skill and Excel/Go/R false-span behavior unchanged
- **change** — 45 lexicon rows for names with train support ≥ 3; OmniDex query `skills-tags-2`
- **evidence** — pass. Test micro recall 0.7484 → 0.9269; precision 0.9971 → 0.9977; category coverage 0.8985 → 0.9797; ungrounded 0; empty rate 0.0164. Pi copy blocked on Tailscale SSH.
- **results** — `attempts/skills-extract-champion/lexicon-support3-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/skills-extract-champion/lexicon-support3-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — blocked — test metric met; copying the static file to the Pi needs a human Tailscale SSH check — recall 0.7484 → 0.9269, precision 0.9977, category coverage 0.9797, Pi not updated
