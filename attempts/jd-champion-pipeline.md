# JD champion pipeline

- **question** — Which cleanup pipeline structures diverse job descriptions without inventing facts?
- **success** — scored samples from unknown to ≥100, with mean structure, mean fidelity, messy rate, and median latency for P0, P1, P2, P3, and P5 (P4 if a fine-tune completes)
- **guardrails** — never submit, never solve a CAPTCHA, never guess EEO or work-auth, no autofill and no PartyRock, no credentials or profile or resume PII in fixtures or reports, do not wire the champion into Pi production
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-02T18:06-05:00` **open** `cursor:jd-champion` node `thorough-100plus-2026-12-02-grok` parent `none` files: `attempts/jd-champion-pipeline/`
- `2026-12-02T18:45-05:00` **closed** `cursor:jd-champion` node `thorough-100plus-2026-12-02-grok` evidence `partial`

## thorough-100plus-2026-12-02-grok

- **status** — closed
- **owner** — cursor:jd-champion
- **files** — `attempts/jd-champion-pipeline/`
- **parent** — none
- **type** — measure
- **intent** — Score deterministic, hybrid, and fine-tuned JD cleanup pipelines on at least 100 tagged descriptions.
- **hypothesis** — If P0–P3 and P5 (and P4 when training fits in 8 GB) are scored with the pre-declared structure, fidelity, messy-rate, and latency metrics on a stratified anonymized corpus, then the corpus has ≥100 samples across ≥8 source families and ≥6 issue tags, and each required pipeline has a mean structure, a mean fidelity, a messy rate, and a median latency, without a Pi deploy or real autofill PII.
- **metric** — corpus size and pipelines scored; baseline this node is the baseline; target n≥100, source families ≥8, issue tags ≥6, full scores for P0, P1, P2, P3, and P5; guardrail Pi unwired and no applicant PII in the corpus
- **change** — none on product code or the Pi
- **evidence** — partial. n 0 → 163. Families 7 (raw sources 25). Tags 11. P0–P3 and P5 scored. P0 fidelity 5.0, messy 0.123. Holdout P4 messy 0.209 vs P0 0.093.
- **results** — `attempts/jd-champion-pipeline/thorough-100plus-2026-12-02-grok.md` section Results
- **documents** — `attempts/jd-champion-pipeline/thorough-100plus-2026-12-02-grok.md`, `attempts/jd-champion-pipeline/REPORT.md`

Champion rule, fixed before scores exist: among pipelines with mean fidelity ≥ 4.0, pick the lowest messy rate; break ties by higher mean structure, then higher fidelity, then lower median latency. P4 may win only when its held-out fidelity is ≥ 4.0 and its held-out messy rate is ≤ P0. If none beats P0 on messy rate at fidelity ≥ 4.0, the champion is whichever of P0 or P1 has the higher mean structure among those with fidelity ≥ 4.0.

P5 gate, fixed before scores exist: start from P2; if 4-gram novel rate > 0.12 or a banned invention hits or content recall < 0.75, replace that output with P1.

## Stopped

- 2026-12-02 — done — measure recorded; champion is P0 because holdout P4 messy 0.209 is above P0 0.093, so another fine-tune pass cannot win the pre-declared rule — P0 fidelity 5.0, messy 0.123, n=163
