# JD formatting champion

Split seed **20261202**. Leakage rule: prompts, thresholds, and pipeline choice used train and dev only. The frozen test split was scored once per pipeline. It was not reshuffled. No plain-unstructured slice was added, because the frozen test already contains 14 plain-unstructured jobs. Nothing here is deployed. No applicant PII.

## Length, not the payload bucket

`json_extract(payload_json, '$.job_description')` has **0** rows above 1500 characters (43,748 jobs). 42,173 of those strings contain the `jd_full.txt` truncation marker. The real text is `resumes/<id>/jd_full.txt`: 43,305 files matched a job id, and **93.94%** of those are longer than 1,500 bytes (40,680). HTML sidecars: 1,165, matching the earlier count.

## Corpus and split

418 jobs, 25 sources. Train 252, dev 83, test 83.

Sources include adzuna, linkedin, indeed, builtin, greenhouse, ashby, lever, himalayas, recovered, expresskaam, smartrecruiters, jazzhr, internshala, bamboohr, jobicy, teamtailor, breezy, workable, pinpoint, rippling, recruitee, personio, remoteok, rss_feeds, and remotive (1, train only).

Issue tags (a job may have several): no HTML sidecar 346, salary/EEO boilerplate 225, broken entities 141, very long 91, HTML sidecar 72, HTML lists 70, missing headings 62, nested bullets 58, wall of text 49, duplicate boilerplate 30, glued sections 29, emoji/unicode 28, non-English mix 26, very short 21, tables 1.

### Structure strata

A job is `html_sidecar` when `jd_html.txt` has structural HTML. It is `plain_structured` when there is no sidecar and the plain text has a heading line or a bullet line. It is `plain_unstructured` when there is no sidecar and no heading or bullet line (a wall of prose, or lightly punctuated text).

| Split | HTML sidecar | Plain, already structured | Plain, no structure |
| --- | ---: | ---: | ---: |
| train | 38 | 163 | 51 |
| dev | 16 | 54 | 13 |
| test | 18 | 51 | 14 |

Of the 14 plain-unstructured test jobs, 13 contain letters and 1 is an 87-character dash/equals rule with no letters (`hrforyou-data-engineer`).

## Metrics

Declared before any pipeline output. A job passes the gate only when all of these hold: character 5-gram recall ≥ 0.90, longest invented span ≤ 40 characters, entity recall ≥ 0.95 when the source has ≥ 3 entities, list retention ≥ 0.85 when the source has ≥ 3 list items, heading recall ≥ 0.70 when the sidecar has ≥ 2 headings. `mean_fidelity` averages the components that apply. Invention fails the job. A Grok readability score cannot override a failed gate. No separate Grok number was used to pick the winner.

## Test scores

Overall frozen test (n=83) and the plain-unstructured subset (n=14).

| Pipeline | Overall gate | Overall fidelity | Overall invented | Unstructured gate | Unstructured fidelity | Unstructured invented |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P0 `formatJdHtml` on plain text | 0.975904 (81/83) | 0.986005 | 0.0723 | 0.928571 (13/14) | 0.964121 | 0.2143 |
| P1 HTML sidecar, else P0 | 0.927711 (77/83) | 0.983389 | 3.6867 | 0.928571 (13/14) | 0.964121 | 0.2143 |
| Rule-line restore | 0.987952 (82/83) | 0.992029 | 0.0723 | 1.000000 (14/14) | 0.999836 | 0.2143 |
| Entity decode, then P0 | 0.975904 (81/83) | 0.986033 | 0.0000 | 0.928571 (13/14) | 0.964207 | 0.0000 |
| **Chain: decode, then P0, then rule restore** | **0.987952 (82/83)** | **0.992057** | **0.0000** | **1.000000 (14/14)** | **0.999921** | **0.0000** |

The 13 plain-unstructured test jobs that contain letters, so the rule-line job is not carrying the result:

| Pipeline | Prose-wall gate | Prose-wall fidelity | Prose-wall invented |
| --- | ---: | ---: | ---: |
| P0 | 1.000000 (13/13) | 0.999823 | 0.2308 |
| Rule-line restore | 1.000000 | 0.999823 | 0.2308 |
| Entity decode | 1.000000 | 0.999915 | 0.0000 |
| Chain | 1.000000 | 0.999915 | 0.0000 |

P1 matches P0 on every plain job. Its overall loss is on the 18 HTML-sidecar test jobs (gate 0.722222, fidelity 0.957667, mean invented span 16.67). The chain matches P0 on those HTML jobs (gate 0.944444, fidelity 0.969728). It does not win by using sidecars.

## Champion

**chain-decode-rules.** Unescape HTML entities in the plain text (at most three passes), run `dashboard/static/jd_format.js` `formatJdHtml`, then copy any source line of only dashes or equals back in if the markdown renderer dropped it.

It beats P0 on the plain-unstructured test set: fidelity 0.999921 versus 0.964121, gate 14/14 versus 13/14, invented span 0 versus 0.2143. On the 13 letter walls it also beats P0: fidelity 0.999915 versus 0.999823, invented span 0 versus 0.2308. Overall it ties the best gate (82/83) and has the highest fidelity (0.992057) with no invented span.

Two plain-text deletions caused the gap. `renderMarkdown` skips `^[-=]{3,}$` lines, which erased the entire 87-character rule posting. Literal `&nbsp;` in the stored text is escaped by the formatter, so the scorer sees the letters `nbsp` (an invented span of 4) instead of a space. Both fixes copy or decode source characters. They do not add requirements.

Dev selected the chain before the test run. Overall dev fidelity moved from entity-decode's 0.984628 to 0.984751. Plain-unstructured dev fidelity stayed 0.999969 and invented stayed 0.

## What lost

- HTML sidecar as the display, including a gate that keeps HTML only when it already passes, and a merge that pastes sidecar list items onto the plain text. On dev those pasted items were invented spans of 95 to 156 characters, because they are not in `jd_full.txt`. Not scored on test.
- Entity decode alone. It clears the false `nbsp` token on walls (unstructured invented 0) but still drops the rule line, so the unstructured gate stays 13/14.
- Rule restore alone. It fixes the rule line and the unstructured gate, and leaves the `nbsp` token (unstructured invented 0.2143).
- Fine-tune / LoRA had not been run when this section was written. It was scored on 2026-12-02; see the addendum. CUDA is available (`torch 2.11.0+cu128`, RTX 4070 Laptop) and `C:\Users\yoges\jd-ft-venv` plus `C:\Users\yoges\jd-champion\hf` were left in place. Dev plain-unstructured fidelity is already 0.999969 with an invented span of 0 after entity decode. A generative model cannot raise that without emitting tokens that are not in the source.

## Do not deploy

Do not rsync this onto the Orange Pi, do not restart `jobhunter-prod`, and do not replace the portal's `jd_format.js`. The HTML sidecar path still fails the fidelity gate when the sidecar and `jd_full.txt` disagree.

## Reproduce the winning test score

```bash
.venv/bin/python3 attempts/jd-champion-max/chain_decode_rules.py test
```

Plain-unstructured rows are the `by_stratum.plain_unstructured` block. Overall numbers are the top-level `gate_pass_rate` and `mean_fidelity`.

## Addendum

2026-12-02T20:44-05:00. The Qwen2.5-1.5B LoRA was scored with `score_jd.score_job`. The champion did not change. Nothing was deployed and the adapter was not retrained.

Adapter: `C:\Users\yoges\jd-champion\lora\adapter`. Train log: 118 trainable rows, 2 skipped for length, 30 steps, 1 epoch, train_loss 0.14660969177881877, LoRA fp16 r=16 on q/k/v/o, max_len 1536, base `Qwen/Qwen2.5-1.5B-Instruct`. Inference used the existing `C:\Users\yoges\jd-champion\infer_lora.py` (plain `text`, first 3200 characters, `max_new_tokens` 640). Both runs exited 0.

The pipeline holdout has 43 ids (`C:\Users\yoges\jd-champion\holdout.json`). Overlap with the frozen max test ids is **0**. Those 43 rows were not in the 118 training rows. This is not the frozen 83-job test. Stratum uses `entity_decode.stratum`. On the pipeline corpus, `has_html` is mapped to `html_present`.

Pipeline holdout, n=43. Gate 37/43 (0.860465), mean fidelity 0.964279, mean invented span 1.5814. Plain-unstructured n=10: gate 10/10 (1.000000), fidelity 0.995480, invented 0.7000. Fail reasons: list 6, heading 2, gram5 1. None of the 43 source texts are longer than 3200 characters. Per-job scores: `attempts/jd-champion-max/results/lora-holdout-scores.jsonl`.

Frozen test, n=83, scored in full because the overlap is 0. Gate 27/83 (0.325301), mean fidelity 0.797027, mean invented span 4.1807. Plain-unstructured n=14, the same ids as the chain scores: gate 8/14 (0.571429), fidelity 0.876921, invented 11.5000. Fail reasons: gram5 51, entity 33, list 19, heading 6, invented 3. 56 of the 83 source texts are longer than the 3200 characters the script sends to the model. Mean length ratio from `summarize` is 0.7034. Per-job scores: `attempts/jd-champion-max/results/lora-test-scores.jsonl`.

Chain-decode-rules on those same frozen rows remains overall fidelity 0.992057 (gate 82/83, invented 0) and plain-unstructured fidelity 0.999921 (14/14, invented 0). The LoRA is worse on gate, fidelity, and invented span, including the plain-unstructured subset. **chain-decode-rules stays the champion.**

`summarize` reports structure_rate 0 on both LoRA runs because `output_has_structure` looks for HTML tags and this adapter returns markdown. The gate above uses the text list and heading checks, not that flag.

Reproduce on the Windows box:

```bat
set HF_HOME=C:\Users\yoges\jd-champion\hf
set HF_HUB_OFFLINE=1
C:\Users\yoges\jd-ft-venv\Scripts\python.exe C:\Users\yoges\jd-champion\infer_lora.py C:\Users\yoges\jd-champion\lora\adapter C:\Users\yoges\jd-champion\holdout_input.jsonl C:\Users\yoges\jd-champion\holdout_P4.jsonl Qwen/Qwen2.5-1.5B-Instruct text
C:\Users\yoges\jd-ft-venv\Scripts\python.exe C:\Users\yoges\jd-champion\infer_lora.py C:\Users\yoges\jd-champion\lora\adapter C:\Users\yoges\jd-champion\max_test_input.jsonl C:\Users\yoges\jd-champion\max_test_P4.jsonl Qwen/Qwen2.5-1.5B-Instruct text
```

Score each output `md` with `score_job(source_text, html, md)` from `attempts/jd-champion-max/score_jd.py`. Mean fidelity is the mean of the per-job `fidelity` values. Do not deploy this adapter.

## Addendum

2026-12-03T04:05-05:00. Four gaps from the finished study. Champion is still **chain-decode-rules**. Nothing was deployed and the adapter was not retrained. `max_test_P4.jsonl` was not overwritten (246863 bytes).

The one frozen-test miss is `michigan-farm-bureau-family-of-companies-data-engineer`. It fails `list` (retention 0/23) and `heading` (recall 0/4). Character 5-gram recall is 1.0 and invented span is 0. The plain source is a Built In summary plus an insurance data-engineer posting. The HTML sidecar is a different posting. None of the 23 sidecar list items reach 0.85 5-gram recall against the plain source (max 0.626), and none of the 4 sidecar headings are in that source (max 0.429). Appending those strings invents a span of 209 characters. A one-variable source-preserving fix cannot pass this job. No formatter change was made, and the frozen test was not re-scored.

Uncapped LoRA, same adapter, full source, `max_new_tokens` 640, frozen test n=83. No CUDA OOM. All 83 inputs were sent in full. The longest source, 18223 characters, fit. Gate 29/83, mean fidelity **0.825866**, mean invented span 0.951807. That is above the truncated run's **0.797027** (gate 27/83, invented 4.1807) and below chain-decode-rules **0.992057** (gate 82/83, invented 0). Plain-unstructured n=14: gate 8/14, fidelity 0.894614, invented 0.785714, versus truncated 8/14, 0.876921, 11.5000, and versus chain 14/14, 0.999921, 0. Output: `C:\Users\yoges\jd-champion\max_test_P4_uncapped.jsonl`. Scores: `attempts/jd-champion-max/results/lora-uncapped-test-summary.json`.

P4pre was **rejected**, not scored. The uncapped model does not beat chain-decode-rules, so no further GPU run was started. The adapter was trained on plain text cut at 2400 characters, so a markdown prepass would also have been a different task.

The unnamed pipeline gate was **scored** on the 163-job pipeline set, using existing P2 and P0 files. No new phi4-mini generation. When `metrics.gate_rejects` fires (77/163), the output falls back to pipeline P0 (`formatJdHtml` then markdown), not the HTML sidecar. Fidelity 4.920245 and messy rate 0.312883, versus P5's fallback-to-P1 fidelity 4.803681 and messy rate 0.337423. P0 alone on the same 163 jobs remains fidelity 5.0 and messy rate 0.122699. This set is not the frozen 83. It does not change the champion.
