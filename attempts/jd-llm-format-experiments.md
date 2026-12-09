# JD tiny-LLM formatting experiments

Copy of the attempt-graph rules in `AGENTS.md`. This task does not change the Pi portal.

- **question** — Can a very small local model turn messy job-description text into readable markdown without inventing requirements?
- **success** — models with stored outputs and manual scores, from unknown — first node measures to at least 3 models and one recommendation
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy fixtures only, no real profile or production JD text, do not wire the Pi portal, no frontier model as the primary test
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-02T11:24-05:00` **open** `cursor:jd-llm-exp` node `experiments-2026-12-02-grok` parent `none` files: `attempts/jd-llm-format-experiments.md`, `attempts/jd-llm-format-experiments/`
- `2026-12-02T11:40-05:00` **closed** `cursor:jd-llm-exp` node `experiments-2026-12-02-grok` evidence `partial`
- `2026-12-02T13:44-05:00` **open** `cursor:jd-llm-bakeoff` node `bakeoff-10to15-2026-12-02-grok` parent `experiments-2026-12-02-grok` files: `attempts/jd-llm-format-experiments.md`, `attempts/jd-llm-format-experiments/`
- `2026-12-02T14:05-05:00` **closed** `cursor:jd-llm-bakeoff` node `bakeoff-10to15-2026-12-02-grok` evidence `pass`

## experiments-2026-12-02-grok

- **status** — closed
- **owner** — cursor:jd-llm-exp
- **files** — `attempts/jd-llm-format-experiments.md`, `attempts/jd-llm-format-experiments/`
- **parent** — none
- **type** — measure
- **intent** — Measure whether very small local models can format job descriptions into markdown without inventing requirements.
- **hypothesis** — If three or more local models at or under about 2B parameters run at temperature 0 on synthetic job descriptions on the Windows laptop, then at least one model reaches structure ≥ 4 and fidelity ≥ 4 (scale 1–5) with median latency under 20 seconds, and the Pi portal stays unwired.
- **metric** — models that finish all samples with manual structure and fidelity scores; baseline this node is the baseline; target ≥ 3 models stored and one recommendation; guardrail portal unwired and no real JD text
- **change** — Ran qwen2.5:0.5b, qwen2.5:1.5b, granite3-moe:1b, and Bonsai-1.7B Q1_0 on four synthetic fixtures. No portal code.
- **evidence** — partial. 4 models stored. Best structure mean 4.8 (qwen2.5:1.5b). Best fidelity mean 3.8, short of 4. Warm median 0.96 s. Guardrail held.
- **results** — `attempts/jd-llm-format-experiments/experiments-2026-12-02-grok.md` section Results
- **documents** — `attempts/jd-llm-format-experiments/experiments-2026-12-02-grok.md`

forked-by: `bakeoff-10to15-2026-12-02-grok`

## bakeoff-10to15-2026-12-02-grok

- **status** — closed
- **owner** — cursor:jd-llm-bakeoff
- **files** — `attempts/jd-llm-format-experiments.md`, `attempts/jd-llm-format-experiments/`
- **parent** — experiments-2026-12-02-grok
- **type** — fork
- **intent** — Rank 10–15 small local instruct models on synthetic job text and name one Windows-only cleanup model.
- **hypothesis** — If the same temperature-0 reformat prompt runs on 10–15 laptop-class instruct models (about 0.6B–4B) across the four synthetic fixtures, then at least 10 models store outputs and the best model reaches mean structure ≥ 4 and mean fidelity ≥ 4 (scale 0–5), moving best fidelity from 3.8, without wiring the Pi portal.
- **metric** — models with stored outputs and scores; baseline 4 models and fidelity 3.8; target ≥ 10 finished and best fidelity mean ≥ 4 with structure mean ≥ 4; guardrail portal unwired and synthetic text only
- **change** — Ran 15 shortlisted models on the four synthetic fixtures at temperature 0. No portal code.
- **evidence** — pass. 14 models scored, 1 skipped (Bonsai 2 Q2_0 tensor overflow). Best phi4-mini structure 4.75 and fidelity 4.5, from 3.8. Guardrail held.
- **results** — `attempts/jd-llm-format-experiments/bakeoff-10to15-2026-12-02-grok.md` section Results
- **documents** — `attempts/jd-llm-format-experiments/bakeoff-10to15-2026-12-02-grok.md`

## Done

- 2026-12-02 — done — bakeoff node passed. 14 of 15 models scored. Winner phi4-mini, structure 4.75, fidelity 4.5. Report: `attempts/jd-llm-format-experiments/REPORT.md`. Portal unwired.

## Earlier stop (superseded)

- 2026-12-02 — the 4-model node stopped at fidelity 3.8. This bakeoff is the fork that replaced that stop.
