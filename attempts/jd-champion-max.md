# JD formatting champion, held-out maximum

- **question** — Which JD formatting pipeline maximizes deterministic fidelity on a held-out test set for OmniDex display?
- **success** — test `gate_pass_rate` from unknown (P0 and P1 are the baselines this graph measures) to a pipeline that beats P1 on test `gate_pass_rate` without lowering test `mean_fidelity` by more than 0.01, or P1 itself if no later pipeline beats it
- **guardrails** — never submit, never CAPTCHA, never guess EEO or work-auth, no autofill and no real profile PII, no deploy or Pi write, no jobs.json edit, no secrets in attempts/, test split scored once per pipeline, Grok score cannot override a failed fidelity gate
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

Primary metric (frozen before pipeline runs; defined in the report and in `score_jd.py` before any model output is read):

- **gate_pass** — a job passes only when all of the following hold on normalized plain text: char-5-gram recall ≥ 0.90, longest invented span ≤ 40 characters, entity recall ≥ 0.95 when the source has ≥ 3 entities, list-item retention ≥ 0.85 when the source has ≥ 3 list items, heading recall ≥ 0.70 when the HTML sidecar has ≥ 2 headings. A pipeline that invents a requirement fails the span check.
- **mean_fidelity** — mean of the five component scores in [0, 1], missing components omitted. Tie-break only. Never overrides a failed gate.
- **structure_rate** — share of jobs where the source had a list or a heading and the output still has a list or a heading. Reported. Not the champion key.

Champion is the pipeline with the highest test `gate_pass_rate`. Ties break by higher test `mean_fidelity`, then higher test `structure_rate`, then the pipeline with no model call.

## Claims

- `2026-12-02T18:06-05:00` **open** `cursor:grok47` node `measure-corpus-2026-12-02-cursor-grok47` parent `none` files: `attempts/jd-champion-max/corpus/`, `attempts/jd-champion-max/measure_lengths.py`
- `2026-12-02T18:25-05:00` **closed** `cursor:grok47` node `measure-corpus-2026-12-02-cursor-grok47` evidence `pass`
- `2026-12-02T18:25-05:00` **open** `cursor:grok47` node `p0-plain-2026-12-02-cursor-grok47` parent `measure-corpus-2026-12-02-cursor-grok47` files: `attempts/jd-champion-max/run_det.js`, `attempts/jd-champion-max/eval_pipeline.py`, `attempts/jd-champion-max/score_jd.py`, `attempts/jd-champion-max/results/`
- `2026-12-02T18:32-05:00` **closed** `cursor:grok47` node `p0-plain-2026-12-02-cursor-grok47` evidence `pass`
- `2026-12-02T18:32-05:00` **open** `cursor:grok47` node `p1-html-2026-12-02-cursor-grok47` parent `p0-plain-2026-12-02-cursor-grok47` files: `attempts/jd-champion-max/results/`
- `2026-12-02T18:40-05:00` **closed** `cursor:grok47` node `p1-html-2026-12-02-cursor-grok47` evidence `fail`
- `2026-12-02T18:40-05:00` **open** `cursor:grok47` node `restore-rules-2026-12-02-cursor-grok47` parent `p0-plain-2026-12-02-cursor-grok47` files: `attempts/jd-champion-max/restore_rules.py`, `attempts/jd-champion-max/results/`
- `2026-12-02T18:45-05:00` **closed** `cursor:grok47` node `restore-rules-2026-12-02-cursor-grok47` evidence `pass`
- `2026-12-02T18:48-05:00` **open** `cursor:grok47` node `entity-decode-2026-12-02-cursor-grok47` parent `p0-plain-2026-12-02-cursor-grok47` files: `attempts/jd-champion-max/entity_decode.py`, `attempts/jd-champion-max/results/`
- `2026-12-02T18:55-05:00` **closed** `cursor:grok47` node `entity-decode-2026-12-02-cursor-grok47` evidence `pass`
- `2026-12-02T18:55-05:00` **open** `cursor:grok47` node `chain-decode-rules-2026-12-02-cursor-grok47` parent `entity-decode-2026-12-02-cursor-grok47` files: `attempts/jd-champion-max/chain_decode_rules.py`, `attempts/jd-champion-max/results/`
- `2026-12-02T19:05-05:00` **closed** `cursor:grok47` node `chain-decode-rules-2026-12-02-cursor-grok47` evidence `pass`
- `2026-12-02T18:48-05:00` **open** `cursor:grok47/2` node `score-lora-2026-12-02-cursor-grok47b` parent `chain-decode-rules-2026-12-02-cursor-grok47` files: `attempts/jd-champion-max/REPORT.md`, `attempts/jd-champion-max/results/`
- `2026-12-02T20:44-05:00` **closed** `cursor:grok47/2` node `score-lora-2026-12-02-cursor-grok47b` evidence `fail`
- `2026-12-03T03:00-05:00` **open** `cursor:grok47c` node `reject-sidecar-mismatch-2026-12-03-cursor-grok47c` parent `chain-decode-rules-2026-12-02-cursor-grok47` files: `none`
- `2026-12-03T03:02-05:00` **closed** `cursor:grok47c` node `reject-sidecar-mismatch-2026-12-03-cursor-grok47c` evidence `reject`
- `2026-12-03T03:00-05:00` **open** `cursor:grok47c` node `score-p0-fallback-2026-12-03-cursor-grok47c` parent `chain-decode-rules-2026-12-02-cursor-grok47` files: `attempts/jd-champion-max/score_p0_fallback.py`, `attempts/jd-champion-max/results/p0-fallback-gate-summary.json`, `attempts/jd-champion-max/results/p0-fallback-gate-scores.jsonl`
- `2026-12-03T03:02-05:00` **closed** `cursor:grok47c` node `score-p0-fallback-2026-12-03-cursor-grok47c` evidence `pass`
- `2026-12-03T03:02-05:00` **open** `cursor:grok47c` node `lora-uncapped-2026-12-03-cursor-grok47c` parent `score-lora-2026-12-02-cursor-grok47b` files: `attempts/jd-champion-max/infer_lora_uncapped.py`, `attempts/jd-champion-max/check_win.py`, `attempts/jd-champion-max/check_win.bat`, `attempts/jd-champion-max/run_uncapped.bat`, `attempts/jd-champion-max/results/lora-uncapped-test.jsonl`, `attempts/jd-champion-max/results/lora-uncapped-test-summary.json`
- `2026-12-03T04:05-05:00` **closed** `cursor:grok47c` node `lora-uncapped-2026-12-03-cursor-grok47c` evidence `fail`
- `2026-12-03T04:05-05:00` **open** `cursor:grok47c` node `reject-p4pre-2026-12-03-cursor-grok47c` parent `lora-uncapped-2026-12-03-cursor-grok47c` files: `attempts/jd-champion-max/REPORT.md`
- `2026-12-03T04:05-05:00` **closed** `cursor:grok47c` node `reject-p4pre-2026-12-03-cursor-grok47c` evidence `reject`

## entity-decode-2026-12-02-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/jd-champion-max/entity_decode.py`, `attempts/jd-champion-max/results/`
- **parent** — p0-plain-2026-12-02-cursor-grok47
- **type** — change
- **intent** — Unescape HTML entities in plain text before `formatJdHtml`.
- **hypothesis** — If plain text is unescaped before `formatJdHtml`, then dev plain-unstructured `mean_fidelity` moves from 0.9994846 to above 0.9994846 and `mean_invented` moves from 0.6154 to below 0.6154, with that subset's gate staying 1.0 and overall dev gate staying ≥ 0.951807.
- **metric** — dev plain-unstructured `mean_fidelity`; baseline 0.9994846; target > 0.9994846 with mean_invented < 0.6154 and gate 1.0; guardrail overall dev gate ≥ 0.951807, no test unless dev clears
- **change** — unescape plain text up to three times, then `formatJdHtml`
- **evidence** — pass. dev plain-unstructured fidelity 0.9994846 → 0.9999692; invented 0.6154 → 0.0; gate stayed 1.0
- **results** — `attempts/jd-champion-max/entity-decode-2026-12-02-cursor-grok47.md` section Results
- **documents** — `attempts/jd-champion-max/entity-decode-2026-12-02-cursor-grok47.md`

## chain-decode-rules-2026-12-02-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/jd-champion-max/chain_decode_rules.py`, `attempts/jd-champion-max/results/`
- **parent** — entity-decode-2026-12-02-cursor-grok47
- **type** — change
- **intent** — Unescape entities and copy back dropped rule lines.
- **hypothesis** — If rule-line restore runs after entity-decoded `formatJdHtml`, then overall dev `mean_fidelity` moves from 0.984628 to above 0.984628, plain-unstructured fidelity stays ≥ 0.999969, plain-unstructured invented stays 0, and overall gate stays ≥ 0.951807.
- **metric** — overall dev `mean_fidelity`; baseline 0.984628; target > 0.984628 with unstructured fidelity ≥ 0.999969 and invented 0; guardrail overall gate ≥ 0.951807
- **change** — decode, `formatJdHtml`, then restore `^[-=]{3,}$` lines
- **evidence** — pass. dev fidelity 0.984628 → 0.984751. test overall fidelity 0.992057, gate 0.987952. plain-unstructured test fidelity 0.999921 vs P0 0.964121, gate 14/14 vs 13/14, invented 0 vs 0.2143
- **results** — `attempts/jd-champion-max/chain-decode-rules-2026-12-02-cursor-grok47.md` section Results
- **documents** — `attempts/jd-champion-max/chain-decode-rules-2026-12-02-cursor-grok47.md`

## Plain-unstructured constraint

Frozen split was not reshuffled. Stratum is `html_sidecar`, `plain_structured`, or `plain_unstructured` (no sidecar and no heading or bullet line). Counts: train 38 / 163 / 51, dev 16 / 54 / 13, test 18 / 51 / 14. The plain-unstructured slice is present in test (14), so no jobs were added.

## restore-rules-2026-12-02-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/jd-champion-max/restore_rules.py`, `attempts/jd-champion-max/results/`
- **parent** — p0-plain-2026-12-02-cursor-grok47
- **type** — change
- **intent** — Copy dropped dash and equals rule lines back into P0 HTML.
- **hypothesis** — If source lines matching `^[-=]{3,}$` are copied into P0 HTML when missing, then dev `mean_fidelity` moves from 0.9846 to above 0.9846 and dev `gate_pass_rate` stays ≥ 0.9518, with `mean_invented` ≤ 0.10.
- **metric** — dev `mean_fidelity`, score; baseline 0.9846; target > 0.9846 with gate ≥ 0.9518 and mean_invented ≤ 0.10; guardrail no test unless dev clears
- **change** — `restore_rules.py` copies missing `^[-=]{3,}$` lines into P0 HTML
- **evidence** — pass. dev fidelity 0.984552 → 0.984675; gate stayed 0.951807. test fidelity 0.992029, gate 0.987952 (82/83) vs P0 0.986005 / 0.975904
- **results** — `attempts/jd-champion-max/restore-rules-2026-12-02-cursor-grok47.md` section Results
- **documents** — `attempts/jd-champion-max/restore-rules-2026-12-02-cursor-grok47.md`

## p1-html-2026-12-02-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/jd-champion-max/results/`
- **parent** — p0-plain-2026-12-02-cursor-grok47
- **type** — change
- **intent** — Render the HTML sidecar when it has structure, else use plain `formatJdHtml`.
- **hypothesis** — If `renderStoredJdHtml` is used when the sidecar yields structural HTML, else `formatJdHtml`, then test `structure_rate` moves from 0.9853 to above 0.9853 without test `gate_pass_rate` falling below 0.9759 and without test `mean_fidelity` falling below 0.9760.
- **metric** — test `structure_rate`, proportion; baseline 0.9853; target > 0.9853 with gate ≥ 0.9759 and fidelity ≥ 0.9760; guardrail test once
- **change** — `run_det.js` mode p1
- **evidence** — fail. test structure_rate 0.9853 (not above 0.9853); test gate_pass_rate 0.9277 (below 0.9759); test mean_fidelity 0.9834
- **results** — `attempts/jd-champion-max/p1-html-2026-12-02-cursor-grok47.md` section Results
- **documents** — `attempts/jd-champion-max/p1-html-2026-12-02-cursor-grok47.md`

## p0-plain-2026-12-02-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/jd-champion-max/run_det.js`, `attempts/jd-champion-max/eval_pipeline.py`, `attempts/jd-champion-max/score_jd.py`, `attempts/jd-champion-max/results/`
- **parent** — measure-corpus-2026-12-02-cursor-grok47
- **type** — measure
- **intent** — Record held-out fidelity of `formatJdHtml` on plain JD text.
- **hypothesis** — If P0 is `formatJdHtml` on the plain JD and nothing else, then test `gate_pass_rate` is at least 0.90 and mean invented span is at most 5 characters.
- **metric** — test `gate_pass_rate`, proportion; baseline this node; target ≥ 0.90 and `mean_invented` ≤ 5; guardrail test once, no Pi write
- **change** — none
- **evidence** — pass. test gate_pass_rate 0.9759 (81/83), mean_fidelity 0.9860, mean_invented 0.07, structure_rate 0.9853
- **results** — `attempts/jd-champion-max/p0-plain-2026-12-02-cursor-grok47.md` section Results
- **documents** — `attempts/jd-champion-max/p0-plain-2026-12-02-cursor-grok47.md`

## measure-corpus-2026-12-02-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `attempts/jd-champion-max/corpus/`, `attempts/jd-champion-max/measure_lengths.py`
- **parent** — none
- **type** — measure
- **intent** — Measure real JD length from `jd_full.txt` and freeze a stratified corpus of at least 100 jobs.
- **hypothesis** — If length is taken from `jd_full.txt` when present, else from payload `job_description` with the preview suffix stripped, then the share of descriptions longer than 1500 characters exceeds 0.10 among jobs that have `jd_full.txt`, and a stratified draw reaches at least 100 jobs across at least 15 sources.
- **metric** — `jd_full_gt_1500_share`, proportion; baseline prior payload bucket ~0 above 1500; target > 0.10 and corpus_n ≥ 100 and source_count ≥ 15; guardrail no PII, no Pi write, no submit
- **change** — none
- **evidence** — pass. `jd_full_gt_1500_share` 0.9394; corpus 418 jobs, 25 sources; test 83. Payload `job_description` above 1500 was 0.
- **results** — `attempts/jd-champion-max/measure-corpus-2026-12-02-cursor-grok47.md` section Results
- **documents** — `attempts/jd-champion-max/measure-corpus-2026-12-02-cursor-grok47.md`

## score-lora-2026-12-02-cursor-grok47b

- **status** — closed
- **owner** — cursor:grok47/2
- **files** — `attempts/jd-champion-max/REPORT.md`, `attempts/jd-champion-max/results/`
- **parent** — chain-decode-rules-2026-12-02-cursor-grok47
- **type** — probe
- **intent** — Score the finished Qwen2.5-1.5B LoRA with the existing fidelity gate.
- **hypothesis** — If `infer_lora.py` runs the saved adapter on plain text and `score_jd.score_job` scores it, then frozen-test `mean_fidelity` moves from 0.992057 to above 0.992057, gate stays ≥ 82/83, and mean invented stays 0, without a deploy.
- **metric** — frozen-test `mean_fidelity`; baseline 0.992057, gate 82/83, invented 0; target fidelity > 0.992057 with gate ≥ 82/83 and invented ≤ 0; guardrail no deploy, no retrain, no trained-id scoring, no overlapping-id scoring
- **change** — none
- **evidence** — fail. frozen-test fidelity 0.992057 → 0.797027; gate 82/83 → 27/83; invented 0 → 4.1807. Overlap 0. Champion unchanged.
- **results** — `attempts/jd-champion-max/score-lora-2026-12-02-cursor-grok47b.md` section Results
- **documents** — `attempts/jd-champion-max/score-lora-2026-12-02-cursor-grok47b.md`
- forked-by: `lora-uncapped-2026-12-03-cursor-grok47c`

## reject-sidecar-mismatch-2026-12-03-cursor-grok47c

- **status** — closed
- **owner** — cursor:grok47c
- **files** — none
- **parent** — chain-decode-rules-2026-12-02-cursor-grok47
- **type** — reject
- **intent** — Decide whether one source-preserving edit can pass the single chain-decode-rules test failure.
- **hypothesis** — If the failed list items and headings are already in the plain source, then copying them back passes that job with invented span 0.
- **metric** — that job's gate; baseline fail on list and heading with invented 0; target pass with invented 0; guardrail no invented text
- **change** — none
- **evidence** — reject. `michigan-farm-bureau-family-of-companies-data-engineer` fails list (0/23) and heading (0/4). Max item gram vs source 0.626. Appending the sidecar strings invents 209 characters.
- **results** — `attempts/jd-champion-max/reject-sidecar-mismatch-2026-12-03-cursor-grok47c.md` section Results
- **documents** — `attempts/jd-champion-max/reject-sidecar-mismatch-2026-12-03-cursor-grok47c.md`

## score-p0-fallback-2026-12-03-cursor-grok47c

- **status** — closed
- **owner** — cursor:grok47c
- **files** — `attempts/jd-champion-max/score_p0_fallback.py`, `attempts/jd-champion-max/results/p0-fallback-gate-summary.json`, `attempts/jd-champion-max/results/p0-fallback-gate-scores.jsonl`
- **parent** — chain-decode-rules-2026-12-02-cursor-grok47
- **type** — probe
- **intent** — Score phi4-mini with fallback to P0 instead of the HTML sidecar.
- **hypothesis** — If the existing fidelity gate falls back to P0, then 163-job fidelity moves from 4.804 to above 4.804 and messy rate moves from 0.3374 to below 0.3374.
- **metric** — pipeline fidelity and messy rate; baseline P5 4.803681 / 0.337423; target fidelity > 4.804 and messy < 0.3374; guardrail no new generation
- **change** — none
- **evidence** — pass. fidelity 4.920245, messy rate 0.312883, fallback 77/163. Does not beat P0 (5.0 / 0.122699). Not the frozen 83.
- **results** — `attempts/jd-champion-max/score-p0-fallback-2026-12-03-cursor-grok47c.md` section Results
- **documents** — `attempts/jd-champion-max/score-p0-fallback-2026-12-03-cursor-grok47c.md`

## lora-uncapped-2026-12-03-cursor-grok47c

- **status** — closed
- **owner** — cursor:grok47c
- **files** — `attempts/jd-champion-max/infer_lora_uncapped.py`, `attempts/jd-champion-max/check_win.py`, `attempts/jd-champion-max/check_win.bat`, `attempts/jd-champion-max/run_uncapped.bat`, `attempts/jd-champion-max/results/lora-uncapped-test.jsonl`, `attempts/jd-champion-max/results/lora-uncapped-test-summary.json`
- **parent** — score-lora-2026-12-02-cursor-grok47b
- **type** — fork
- **intent** — Re-infer the same LoRA on the frozen 83 without the 3200-character cap.
- **hypothesis** — If the full source is sent, then frozen-test mean_fidelity moves from 0.797027 to above 0.992057, gate stays ≥ 82/83, and invented stays 0.
- **metric** — frozen-test mean_fidelity; baseline 0.797027; target > 0.992057 with gate ≥ 82/83 and invented ≤ 0; guardrail no retrain, no overwrite of max_test_P4.jsonl
- **change** — dropped the 3200-character slice; same adapter and max_new_tokens 640
- **evidence** — fail. fidelity 0.797027 → 0.825866; gate 27/83 → 29/83; invented 4.1807 → 0.951807. No OOM. Longest input 18223 characters fit.
- **results** — `attempts/jd-champion-max/lora-uncapped-2026-12-03-cursor-grok47c.md` section Results
- **documents** — `attempts/jd-champion-max/lora-uncapped-2026-12-03-cursor-grok47c.md`

## reject-p4pre-2026-12-03-cursor-grok47c

- **status** — closed
- **owner** — cursor:grok47c
- **files** — `attempts/jd-champion-max/REPORT.md`
- **parent** — lora-uncapped-2026-12-03-cursor-grok47c
- **type** — reject
- **intent** — Skip P4pre because the uncapped LoRA still loses to chain-decode-rules.
- **hypothesis** — If uncapped fidelity were above 0.992057 with gate ≥ 82/83 and invented 0, P4pre would be run.
- **metric** — uncapped frozen-test mean_fidelity; baseline chain 0.992057; target > 0.992057 before any P4pre GPU; guardrail no extra GPU after a loss
- **change** — none
- **evidence** — reject. uncapped fidelity 0.825866, gate 29/83, invented 0.951807. P4pre not scored.
- **results** — `attempts/jd-champion-max/reject-p4pre-2026-12-03-cursor-grok47c.md` section Results
- **documents** — `attempts/jd-champion-max/reject-p4pre-2026-12-03-cursor-grok47c.md`

## Stopped

- 2026-12-02 — done — frozen test gate and plain-unstructured fidelity both beat P0, with invented span 0 — chain overall fidelity 0.992057 (gate 0.987952); plain-unstructured fidelity 0.999921 versus P0 0.964121
- 2026-12-02 — LoRA probe fail — frozen-test fidelity 0.797027, gate 27/83, invented 4.1807. Champion remains chain-decode-rules.
- 2026-12-03 — uncapped LoRA fork fail, then P4pre reject — fidelity 0.825866, gate 29/83, invented 0.951807. No OOM at 18223 characters. Champion remains chain-decode-rules. The single chain miss is a sidecar mismatch, not a source-preserving fix. P2-else-P0 was scored on the 163-job set and does not beat P0.
