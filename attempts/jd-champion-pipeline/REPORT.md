# JD champion pipeline

Experiment only. Nothing here is wired into the Pi portal, the poller, or a submit path. No profile, credentials, or resume text. Descriptions were anonymized (emails, phones, recruiter-name lines) before they were written under `corpus/`.

Prior context: plain-text bakeoff in `attempts/jd-llm-format-experiments/REPORT.md` (phi4-mini best zero-shot on 4 fixtures) and the hybrid HTML note in `attempts/jd-hybrid-html-llm/REPORT.md` (allowlisted HTML already keeps the facts; a residual edit helps only when the HTML is still glued).

## Champion

**P0.** Run the plain description through `formatJdHtml` in `dashboard/static/jd_format.js`, then turn that HTML into markdown.

On 163 descriptions it is the only fully scored pipeline with fidelity 5.0 and the lowest messy rate (12.3%). Median time is about 1 ms. It does not call a model.

P4, a LoRA on Qwen2.5-1.5B, is not the champion. On the 43-row holdout its fidelity is 4.84, which clears 4.0, but its messy rate is 20.9% against 9.3% for P0 on those same rows. The rule written before the run says P4 may win only when holdout messy rate is at or below P0. It is not.

## Corpus

163 samples in `corpus/s0001.json` … `s0163.json`. Each file has `source_family`, `issue_tags`, `has_html`, the capped plain text, HTML when we had it, and a gold markdown with `gold_provenance`.

| Piece | Count |
| --- | --- |
| Pi `jd_full.txt` (read-only, then capped) | 147 |
| Pi payload preview, when no full sidecar was available | 4 |
| Synthetic rare-issue fixtures | 12 |
| With structural HTML | 28 |
| Distinct `source` values | 25 |
| Source families | 7 (every bucket in the requested enum) |

Families: greenhouse 18, linkedin 17, indeed 15, adzuna 14, lever 13, ashby 13, other 73. “Other” is bamboohr, breezy, builtin, expresskaam, himalayas, internshala, jazzhr, jobicy, personio, pinpoint, recovered, recruitee, remoteok, rippling, rss_feeds, smartrecruiters, teamtailor, and workable, plus the synthetic rows tagged `other`.

Issue tags (a row can have several): long 105, wall 65, markdown 39, plain 19, glued_lists 19, short 18, boilerplate 9, amazon_style 4, html_nested 4, non_english 3, tableish 1.

Stored plain text is capped at 3,200 characters. Original lengths ran from 274 to 14,486 (median 3,765). The payload field in `jobs.db` is only a ~500 character preview, so the sample reads `resumes/<id>/jd_full.txt`.

### Gold

| Provenance | Rows | Meaning |
| --- | --- | --- |
| `html_sanitize_md` | 28 | Allowlist in `scripts/jd_html.py`, then a deterministic HTML-to-markdown walk. Weak gold. |
| `formatJdHtml_md` | 135 | Same renderer as P0. Weak gold, and it is the same family as the deterministic baseline. |

phi4-mini was not used as a label. Its outputs are pipeline P2, scored against the source text. That is the silver comparison.

Train/holdout, frozen before training: every synthetic row, plus every 5th real id. 43 holdout rows (31 real, 12 synthetic). 118 real rows fit in 1,536 tokens and were trained. 2 were skipped for length.

## How a pipeline is scored

Declared before any model output was read. Source text is the plain field, not the HTML sidecar.

Structure, 0–5: +1 no leftover HTML tags; +1 at least one markdown heading; +1 at least two bullets; +1 longest non-heading line ≤ 480 characters; +1 at least two headings with that cap, or at least four bullets and longest line ≤ 360.

Messy: longest non-heading line > 500, or text longer than 700 characters with no heading and fewer than two bullets.

Fidelity, 0–5, starts at 5. Content-word recall (tokens of length ≥ 4) under 0.88 costs 1, under 0.75 costs 2, under 0.55 costs 3. Novel word-4-gram rate over 0.12 costs 1, over 0.25 costs 2. Any banned phrase that is absent from the source costs 2. Banned list: equal opportunity, without regard to, competitive salary, competitive compensation, comprehensive benefits, visa sponsorship, ph.d, phd required, 401(k), health, dental.

P5 starts from P2. If the novel-4-gram rate is over 0.12, or a banned phrase hits, or recall is under 0.75, P5 replaces that output with P1.

## Pipelines

| Id | What it does |
| --- | --- |
| P0 | `formatJdHtml` on the plain text, then HTML to markdown |
| P1 | If structural HTML exists, sanitize it to markdown; otherwise P0 |
| P2 | phi4-mini, temperature 0, restructure prompt, invent nothing. Ollama on the RTX 4070 laptop |
| P3 | qwen2.5:1.5b residual edit of the P1 markdown. Same machine |
| P4 | Qwen2.5-1.5B-Instruct + LoRA, plain text in. Scored on the holdout, not on all 163 |
| P4pre | Same LoRA, but the user text is the P0/P1 markdown. Not run |
| P5 | Fidelity gate on P2, fallback P1 |

Windows host: RTX 4070 Laptop, 8 GB, Ollama 0.34 for P2/P3. Fine-tune used a fresh venv (`torch 2.11.0+cu128`, `transformers 5.25.1`, `peft 0.22`). The first pip torch wheel was CPU-only and was replaced.

## Full-set scores (n = 163)

| Pipeline | Structure | Fidelity | Messy | Median seconds | Notes |
| --- | --- | --- | --- | --- | --- |
| **P0** | **3.70** | **5.00** | **12.3%** | **0.001** | Champion |
| P1 | 3.59 | 4.61 | 20.9% | 0.001 | HTML path hurts this metric |
| P2 | 4.29 | 3.58 | 28.8% | 5.84 | Best structure, below the fidelity bar |
| P3 | 3.70 | 4.06 | 23.9% | 3.12 | Does not beat P0 |
| P5 | 3.75 | 4.80 | 33.7% | 5.85 | Falls back on 47% of rows |

P2 is out of the champion rule because fidelity is under 4.0. Among the rest, P0 has the lowest messy rate.

### By source family

Messy rate / fidelity. Structure is in `results/summary.json`.

| Family | n | P0 messy / fid | P2 messy / fid | P5 messy / fid |
| --- | --- | --- | --- | --- |
| adzuna | 14 | 0.29 / 5.00 | 0.36 / 3.14 | 0.57 / 5.00 |
| indeed | 15 | 0.27 / 5.00 | 0.33 / 3.87 | 0.27 / 5.00 |
| linkedin | 17 | 0.12 / 5.00 | 0.18 / 3.53 | 0.29 / 4.88 |
| lever | 13 | 0.23 / 5.00 | 0.38 / 3.92 | 0.38 / 4.62 |
| greenhouse | 18 | 0.00 / 5.00 | 0.39 / 3.89 | 0.44 / 4.67 |
| ashby | 13 | 0.00 / 5.00 | 0.38 / 4.23 | 0.46 / 4.62 |
| other | 73 | 0.10 / 5.00 | 0.23 / 3.36 | 0.26 / 4.81 |

P0 is already clean on this greenhouse and ashby slice. The remaining mess is concentrated on Adzuna, Indeed, and walls.

### By issue tag (P0 / P2)

| Tag | n | P0 structure / messy | P2 structure / fidelity / messy |
| --- | --- | --- | --- |
| wall | 65 | 3.54 / 0.23 | 3.80 / 3.52 / 0.57 |
| glued_lists | 19 | 4.74 / 0.00 | 4.00 / 3.95 / 0.42 |
| boilerplate | 9 | 3.67 / 0.11 | 4.33 / 2.89 / 0.33 |
| short | 18 | 3.22 / 0.00 | 4.61 / 1.89 / 0.00 |
| long | 105 | 3.80 / 0.13 | 4.11 / 3.94 / 0.41 |
| html_nested | 4 | 3.50 / 0.00 | 4.75 / 2.00 / 0.00 |
| non_english | 3 | 2.33 / 0.33 | 5.00 / 2.33 / 0.00 |
| amazon_style | 4 | 3.75 / 0.00 | 4.50 / 2.50 / 0.25 |
| tableish | 1 | 2.00 / 0.00 | 5.00 / 1.00 / 0.00 |

P0 already splits glued lists (messy 0). P2’s worst fidelity is on short text, nested HTML, and the single table: the rewrite replaces too many 4-grams even when the facts are small. On walls, P2 is messier than P0 (57% vs 23%).

## Why P1 and P5 lose

P1 is P0 except where structural HTML exists (28 rows). On those rows the markdown is faithful to the HTML: novel 4-gram rate versus the HTML’s own plain text is 0, and recall against that plain text is 1.0. The declared metric compares the output to the stored plain field. The sidecar is often a longer, different string, so the novel-4-gram rate versus the plain field averages 0.30, and 11 of 28 trip the banned list because a phrase is in the HTML and not in the plain field. Mean fidelity on HTML rows is 2.75 and messy rate is 57%. That is a metric clash, not a license to invent. The portal should keep rendering the sanitized sidecar as HTML, which it already can, and should not score that render as if it were a rewrite of the preview.

P5 rejects 47% of phi4-mini outputs, so fidelity recovers to 4.80. Messy rate gets worse (33.7%). Two reasons. The gate checks invention, not line length, so a faithful wall is kept. The fallback is P1, which is messier than P0 on HTML rows. A gate that falls back to P0 would have been the better rule. It was not the rule written beforehand, so it was not scored as the champion.

## Fine-tune

### What was considered

| Option | Fit on 8 GB | What happened |
| --- | --- | --- |
| LoRA, fp16, Qwen2.5-1.5B-Instruct | Yes. Weights about 3 GB, 4.4M trainable parameters | Trained. This is P4 |
| QLoRA 4-bit (bitsandbytes) for Phi-4-mini 3.8B or Llama 3.2 3B | The right tool once the base model no longer fits in fp16 | Not installed. Not needed at 1.5B |
| Unsloth | Faster QLoRA, Windows support is newer | Not installed. Trainer was enough |
| TRL `SFTTrainer` | Same stack | Not required. `transformers.Trainer` ran |
| Ollama fine-tune | Ollama 0.34 has no train API | Not available. A GGUF export would be a later conversion |
| Phi-4-mini LoRA | Would want QLoRA | Not trained. It remains the best zero-shot model from the earlier 4-fixture bakeoff, and it still fails the fidelity bar here as P2 |

`transformers` 5.25 tries to load a Hub liger kernel that imports `triton`. Triton is not available in this Windows build. Training and inference set `use_kernels=False`. `warmup_ratio` is gone on `TrainingArguments`; the run used `warmup_steps=5`.

### Run

- Base: `Qwen/Qwen2.5-1.5B-Instruct` (Apache-2.0)
- LoRA r=16, alpha=32, dropout=0.05, on `q_proj` `k_proj` `v_proj` `o_proj`
- 1 epoch, lr 2e-4, cosine, batch 1, grad accumulation 4, fp16, max length 1,536
- 118 train rows, loss 0.147, about 4.0 minutes
- Labels were the deterministic gold, with the prompt tokens masked. Synthetics and the holdout were excluded
- Adapter: on the Windows box at `C:\Users\yoges\jd-champion\lora\adapter`. Not copied into the repo (weights). Summary: `results/train_summary.json`

### Holdout (n = 43), the number that can change the champion

| | Structure | Fidelity | Messy | Median seconds |
| --- | --- | --- | --- | --- |
| P4 LoRA | 3.33 | 4.84 | 20.9% | 25.0 |
| P0 on the same 43 | 3.65 | 5.00 | 9.3% | ~0 |

Recall 0.983, novel-4-gram rate 0.03, banned hits 0. The model mostly copies. It does not fix the walls P0 still misses, and it is slower by four orders of magnitude. Real holdout rows alone are messy 25.8%. Synthetics are messy 8.3%.

A 13-row prefix of the full file was also generated. 10 of those 13 were training rows, so that slice is leaked and is not used.

Full-corpus P4 and the P4-on-P0 prepass were not finished. Hugging Face generation on this laptop was about 20–25 seconds a description (about 640 new tokens), versus a few seconds for the same size model in Ollama. The holdout gap is already enough: more rows cannot make P4 eligible under the pre-declared messy-rate gate.

## Failure modes

- P0 still leaves a long line on about 1 in 4 walls, and on 29% of Adzuna and 27% of Indeed in this draw. Greenhouse and Ashby in this draw are already at messy 0.
- P0 will promote “Equal Opportunity Employer” to a heading when those words are in the source. That is a layout choice, not an invented policy. Fidelity stays 5 because the words were already there.
- P0 sometimes splits a heading so the next line starts with a lowercase continuation (“include building…”). See `results/samples/s0152.md`.
- phi4-mini adds headings that are not in the text (“Daily Routine”, “Additional Information” on the Northwind fixture) and, on short posts, changes enough 4-grams to wreck fidelity (short-tag fidelity 1.89).
- qwen2.5:1.5b as a residual editor does not beat leaving P0 alone.
- The HTML sidecar and the stored plain text are not the same document often enough that “fidelity versus plain” punishes a correct HTML render.
- A small LoRA trained to imitate the deterministic gold learns to copy, not to beat the gold. Loss 0.15 is not a structure win.

Before/after excerpts (synthetic, so they are safe to read in full in the sample files): `results/samples/s0152.md` (Amazon-style wall), `s0153.md` (glued dashes), `s0154.md` (nested HTML), `s0158.md` (inline bullets), `s0162.md` (long wall), `s0163.md` (clean Greenhouse-like HTML).

## Next steps for the Pi

Do not deploy a model. Do not rsync this adapter. Do not change the live jobs UI from this experiment.

1. Keep `formatJdHtml` as the plain-text renderer. That is the champion.
2. When `jd_html.txt` exists, keep serving the allowlisted HTML fragment. Do not run it through phi4-mini or the LoRA.
3. The useful code change, if someone does a follow-up, is deterministic and narrow: Adzuna and Indeed walls, and headings whose next line starts lowercase. Measure that on a fresh sample. This file is the baseline (P0 messy 12.3%, fidelity 5.0, n=163).
4. A later Windows-only LoRA is worth it only after the adapter is exported to GGUF and scored in Ollama on a new holdout, with messy rate at or below P0 and fidelity at or above 4. This LoRA did not clear that bar.

## Files

- Scores for P0, P1, P2, P3, P5, one row per sample: `results/scores.jsonl`
- Means and the source/tag breakdowns: `results/summary.json`
- Holdout LoRA rows and scores: `results/P4_holdout.jsonl`, `results/P4_holdout_scores.jsonl`
- Node: `thorough-100plus-2026-12-02-grok.md`
