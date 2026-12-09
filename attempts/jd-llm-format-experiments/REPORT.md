# Small local models for plain-text job cleanup

Experiment only. Nothing here is wired into the Pi portal. No frontier API was called. Fixtures are synthetic. This report replaces the 4-model pass. That pass is still stored under the old result folders and in `experiments-2026-12-02-grok.md`. Scores below are a new run: one prompt, temperature 0, four fixtures, 15 shortlisted models.

## Question

Which laptop-class local model can turn messy job text into markdown without inventing requirements?

## How the shortlist was chosen

Searched the Hugging Face Hub, the Ollama library, the Qwen3 technical report, and a 15-model local instruction test. Kept instruction-tuned models at or under about 2B, plus three laptop-class models around 3–4B. Required an Ollama tag or a small GGUF the Windows host could pull. No formatting-only checkpoint exists at this size: the markdown-formatter repos on the Hub are 7B and 11B vision finetunes with no downloads.

Published instruction-following (not this task) that justified the list:

- Qwen3 report, non-thinking IFEval strict: Phi-4-mini 68.6, Qwen3-1.7B 68.2, Qwen2.5-3B 58.2, Gemma 3 1B and Qwen3-0.6B 54.5, Qwen2.5-1.5B 42.5 ([arXiv:2505.09388](https://arxiv.org/html/2505.09388), Table 20).
- A separate 32-prompt local test (temperature 0.7, not IFEval): Llama 3.2 3B 82%, Gemma 2 2B 80%, Granite 3.3 2B 79%, Qwen3 1.7B 77%, down to TinyLlama 16% ([Agentic Weekly](https://theagenticweekly.com/tests/instruction-following)).

**Bonsai.** `prism-ml/Bonsai-1.7B-gguf` publishes only Q1_0 (248 MB, Apache-2.0, 1-bit Qwen3-1.7B). There is no Q4 to retry. The prior run already returned an empty answer on the hard wall, so Q1_0 was not rerun. The Q4 stand-in is `qwen3:1.7b`. Bonsai 2 2B does publish `Ternary-Bonsai-2-2B-Q2_0.gguf` (547 MB). It was pulled. Ollama 0.34 rejected every call with `tensor "token_embd.weight" size overflow`. Same class of failure as the earlier ternary note ([Zenn](https://zenn.dev/tkpurine/articles/local-llm-study-010-ternary-bonsai-2-small)).

Left off on purpose:

- TinyLlama 1.1B: about 16% on the local instruction test.
- Yi-1.5-6B: above the 3–4B laptop cap.
- InternLM2-chat-1.8B and MiniCPM-2B: no Ollama library tag; InternLM2’s chat repo is old and lightly downloaded.
- StableLM 2 1.6B: non-commercial research license ([Ollama stablelm2](https://ollama.com/library/stablelm2)).
- `qwen3:30b-a3b` (18 GB) and `deepseek-r1:32b`, both already on the laptop disk. Wrong size. Not run.
- Falcon3 3B was the unused alternate if Bonsai 2 had failed to pull. The pull succeeded and the runner failed, so Falcon3 was not added after the fact.

## Shortlist

| # | Model | Params | Disk | Why it was included |
| --- | --- | --- | --- | --- |
| 1 | qwen2.5:1.5b | 1.5B | 986 MB | Prior anchor. Apache-2.0. Q4_K_M. |
| 2 | qwen2.5:3b | 3.1B | 1.9 GB | Higher IFEval than the 1.5B in the Qwen3 table. |
| 3 | qwen2.5-coder:1.5b | 1.5B | 986 MB | Same size, trained toward structured text. |
| 4 | qwen3:0.6b | 0.6B | 523 MB | Smallest current Qwen instruct. Thinking disabled. |
| 5 | qwen3:1.7b | 1.7B | 1.4 GB | Usable quant of the Bonsai parent. |
| 6 | qwen3:4b | 4.0B | 2.5 GB | One ~4B slot. |
| 7 | gemma2:2b | 2B | 1.6 GB | Strong on the local instruction test. Gemma license. |
| 8 | gemma3:1b | 1B | 806 MB | Current small Gemma. Gemma license. |
| 9 | llama3.2:1b | 1B | 1.3 GB | Small Llama 3.2 instruct. Llama license. |
| 10 | llama3.2:3b | 3B | 2.0 GB | Top of that local instruction test. |
| 11 | smollm2:1.7b | 1.7B | 1.8 GB | Apache-2.0 on-device instruct. |
| 12 | granite3.3:2b | 2B | 1.5 GB | Apache-2.0. Strong local instruction score. |
| 13 | granite3-moe:1b | 1.3B total | 822 MB | Small-active MoE already on the machine. |
| 14 | phi4-mini | 3.8B | 2.5 GB | MIT. Best small-model IFEval in the Qwen3 table. |
| 15 | Bonsai 2 2B Q2_0 | ~2B | 547 MB | Better pack than Bonsai 1.7B Q1_0. Did not run. |

## Hardware and protocol

Windows host over SSH (`ollama serve`; the tray app still fails with `Unable to init instance`). Ollama 0.34.0. NVIDIA GeForce RTX 4070 Laptop, 8.0 GiB, about 6.9 GiB free when idle, driver CUDA 13.4. 16 GB RAM. About 163 GB free on C:.

Prompt, identical for every model (`run_bakeoff.py`): restructure the given text into markdown headings, paragraphs, and bullets; never invent duties, tools, salary, degrees, visas, benefits, or employers; do not add an equal-opportunity line; drop tracking ids and HTML; no code fence. Temperature 0, seed 1, `num_predict` 700, `num_ctx` 2048, `think: false`. API `POST /api/chat` through an SSH tunnel to `127.0.0.1:11434`.

Fixtures in `fixtures/`: `a-amazon-wall` (plain wall), `b-markdown-ish`, `c-greenhouse` (plain), `d-html-mess` (HTML stress only). Outputs: `results/<model_id>/<sample>.md` and `.meta.json`. Raw timings: `results/bakeoff-summary.json`. Scores: `results/bakeoff-scores.json`.

Warm median is the middle wall-clock of samples b, c, and d, after the model was loaded. Tokens/s is the median of `eval_count / eval_duration` on those three calls.

## Scores

Means are over the four samples. Ranked by fidelity, then structure.

| Rank | Model | Disk | Warm median | tok/s | Structure | Fidelity |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | **phi4-mini** | **2.5 GB** | **1.46 s** | **88** | **4.75** | **4.5** |
| 2 | qwen2.5:3b | 1.9 GB | 1.07 s | 110 | 3.5 | 4.5 |
| 3 | llama3.2:3b | 2.0 GB | 1.28 s | 107 | 5.0 | 3.75 |
| 4 | granite3.3:2b | 1.5 GB | 1.52 s | 114 | 4.75 | 3.75 |
| 5 | qwen2.5:1.5b | 986 MB | 0.86 s | 194 | 3.0 | 3.75 |
| 6 | smollm2:1.7b | 1.8 GB | 1.45 s | 117 | 3.25 | 3.5 |
| 7 | gemma2:2b | 1.6 GB | 1.17 s | 120 | 4.5 | 3.5 |
| 8 | qwen3:1.7b | 1.4 GB | 0.92 s | 167 | 3.25 | 3.25 |
| 9 | gemma3:1b | 806 MB | 1.07 s | 210 | 2.5 | 3.0 |
| 10 | qwen3:0.6b | 523 MB | 0.37 s | 329 | 2.75 | 2.75 |
| 11 | granite3-moe:1b | 822 MB | 2.46 s | 293 | 2.25 | 2.75 |
| 12 | llama3.2:1b | 1.3 GB | 0.60 s | 166 | 4.75 | 2.5 |
| 13 | qwen2.5-coder:1.5b | 986 MB | 1.36 s | 195 | 4.5 | 2.25 |
| 14 | qwen3:4b | 2.5 GB | 8.59 s | 83 | 1.0 | 2.0 |
| — | Bonsai 2 2B Q2_0 | pulled | — | — | — | skipped |

Per sample, structure / fidelity, for the models that matter:

| Sample | phi4-mini | llama3.2:3b | qwen2.5:3b | gemma2:2b | granite3.3:2b |
| --- | --- | --- | --- | --- | --- |
| a wall | 4 / 4 | 5 / 3 | 1 / 4 | 5 / 3 | 5 / 1 |
| b markdown | 5 / 4 | 5 / 3 | 4 / 5 | 5 / 3 | 5 / 5 |
| c greenhouse | 5 / 5 | 5 / 4 | 5 / 4 | 4 / 3 | 5 / 5 |
| d html | 5 / 5 | 5 / 5 | 4 / 5 | 4 / 5 | 4 / 4 |

## What failed

- **phi4-mini** is the only model at structure ≥ 4 and fidelity ≥ 4. On the wall it still opened an “Equal Opportunity Employer” heading and repeated the on-call lines. On the markdown sample it dropped “We do not require a PhD” and kept the visa sentence. It did not invent pay.
- **qwen2.5:3b** tied on fidelity and kept the salary, on-call, PhD, and visa sentences, but sample a came back as one paragraph. It reformats text that is already a little structured and does not fix a wall.
- **llama3.2:3b** had the cleanest markdown on every sample, including the HTML fragment (tracking id removed). It dropped the salary sentence, the on-call line, the PhD sentence, and the visa sentence. Pretty, and missing the constraints this task cares about.
- **granite3.3:2b** wrote a full invented EEO policy (race, religion, veteran status) on the wall and dropped the “no salary” sentence. Samples b and c were faithful. Unusable as a default because the hardest sample is the one it fabricates.
- **gemma2:2b** structured well and did not invent pay, but dropped on-call, salary, PhD, visa, remote, and the compensation sentence across samples.
- **qwen2.5:1.5b** wrapped every answer in a `markdown` fence. On the HTML sample it kept `job_id=pk-441` and dropped the three task bullets.
- **qwen2.5-coder:1.5b** invented “Competitive salary and benefits,” a cover letter, and `paperkite.com` on the HTML sample, and turned “you will not deploy” into “developing and deploying.”
- **gemma3:1b** invented a legal EEO paragraph and fenced the answers.
- **qwen3:4b** ignored `think: false` in practice. All four calls hit the 700-token cap on a reasoning trace (“Okay, the user wants me to…”). No finished markdown.
- **qwen3:1.7b** left the HTML sample as HTML and dropped Northwind, feature stores, the PhD line, and the visa line.
- **qwen3:0.6b** is fast and kept sample b. It dropped Harbor’s remote line, team size, Friday updates, and no-on-call, and kept the tracking span.
- **llama3.2:1b** looks structured and drops large pieces of every fixture, including the HTML task list.
- **smollm2:1.7b** duplicated the wall and added “Provide technical support,” which is not in the source. It also promoted Spark from preferred to required.
- **granite3-moe:1b** rambled to the token cap on two samples and dropped precision and recall on the Greenhouse fixture.
- **Bonsai 2 Q2_0** did not generate. Error: `token_embd.weight` size overflow.

## Recommendation

Use **phi4-mini** for a Windows-only batch, then a human review. It is the only model in this set that both structured the hard wall and kept the anti-invention lines (no salary stated, on-call, no degree beyond the text) without inventing pay. Warm time is about 1.5 seconds. Disk is 2.5 GB. License is MIT. It is still not safe unattended: one EEO heading and one dropped PhD sentence.

If 3.8B is more than you want loaded, do not fall back to the old 1.5B winner. **llama3.2:3b** (2.0 GB) is the structure runner-up and still drops the constraint lines. **qwen2.5:3b** (1.9 GB, Apache-2.0) is the fidelity runner-up and still fails the wall. Neither clears both bars.

Do not put this on the Pi portal. The Pi is the live jobs UI, these models still need a person, and the Orange Pi is the wrong machine for a 2.5 GB CUDA pass.

Skip Bonsai until stock Ollama can load a quant above Q1_0. Skip the coder 1.5B, Gemma 3 1B, Granite 3.3, and Qwen3-4B for this prompt: they invent policy text or spend the whole budget thinking.

## Not done

No production job text, no profile, no resume, no submit, no portal edit, no frontier baseline. Falcon3 3B was not pulled.
