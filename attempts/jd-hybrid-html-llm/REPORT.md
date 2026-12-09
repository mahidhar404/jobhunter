# Hybrid HTML sanitize, then a small LLM

Separate from the plain-text bakeoff. That report is `attempts/jd-llm-format-experiments/REPORT.md`. This run did not edit it. Nothing here is wired into the Pi portal. Fixtures are synthetic. No profile, credentials, or submit.

## Question

If allowlisted HTML already supplies lists and headings, does a temperature-0 residual edit beat that deterministic pass, and beat asking a small model to reformat text stripped from the same HTML?

## Setup

Three fixtures in `fixtures/`: Greenhouse-like lists and headings, messy nested divs (wrong `h4`/`h1`, glued sentences, `br` items), and one almost-plain paragraph. Stage A calls `scripts/jd_html.py` `sanitize_description_html` (same tag allowlist as `jd_format.js`) and writes markdown without changing heading levels. Outputs: `results/stage-a/`.

Stage B is a second Ollama on the Windows laptop, `127.0.0.1:11436`, `CUDA_VISIBLE_DEVICES=-1`, Vulkan off, so it stays on CPU and does not load the bakeoff GPU server on port 11434. Models already on disk: `qwen2.5:1.5b`, `qwen2.5:3b`, `qwen3:1.7b`. Temperature 0, seed 1. Hybrid prompt: edit Stage A only for glue, missing list breaks, and bad heading levels; do not invent. B-only prompt: the plain-text reformat prompt on script-stripped text.

Scores are the checks declared in `hybrid-html-llm-2026-12-02-grok.md` before the run. Structure 0–5. Fidelity 0–5 from required phrases minus banned inventions.

## Scores

Mean of structure + fidelity. A-only mean is 8.67 (structure 3.67, fidelity 5.00).

| Model | Arm | Mean structure | Mean fidelity | Mean sum | Mean wall |
| --- | --- | --- | --- | --- | --- |
| none | A-only | 3.67 | 5.00 | 8.67 | 0 |
| qwen2.5:1.5b | B-only | 3.33 | 3.01 | 6.35 | 5.23 s |
| qwen2.5:1.5b | hybrid | 4.33 | 5.00 | 9.33 | 1.68 s |
| qwen2.5:3b | B-only | 3.67 | 5.00 | 8.67 | 4.41 s |
| qwen2.5:3b | hybrid | 4.33 | 5.00 | 9.33 | 3.39 s |
| qwen3:1.7b | B-only | 4.33 | 4.58 | 8.92 | 2.70 s |
| qwen3:1.7b | hybrid | 4.00 | 5.00 | 9.00 | 2.06 s |

Per fixture, structure / fidelity:

| Fixture | A | 1.5b B | 1.5b hybrid | 3b B | 3b hybrid | 1.7b B | 1.7b hybrid |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Greenhouse | 5 / 5 | 4 / 5 | 5 / 5 | 2 / 5 | 5 / 5 | 5 / 5 | 5 / 5 |
| Messy divs | 1 / 5 | 3 / 3.75 | 3 / 5 | 4 / 5 | 3 / 5 | 3 / 3.75 | 2 / 5 |
| Almost plain | 5 / 5 | 3 / 0.29 | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 |

CPU generation was about 40 tok/s (1.5B), 21 tok/s (3B), 33 tok/s (qwen3 1.7B). GPU memory stayed at 0 MiB during this process.

## When hybrid wins

Hybrid wins the declared sum on `qwen2.5:1.5b` and `qwen2.5:3b`. Margin versus that model's own B-only is +2.99 (1.5B) and +0.67 (3B). Both sit +0.67 above A-only. Greenhouse hybrid fidelity is 5. `qwen3:1.7b` is only +0.08 above its B-only, short of the 0.5 line.

The 1.5B gap is the almost-plain fixture. B-only invented a degree, a leading-provider blurb, competitive compensation, an apply email, and an equal-opportunity block (fidelity 0.29, 11 s). Hybrid returned Stage A unchanged.

On Greenhouse tags, A-only is already 5/5. Hybrid ties it. 3B B-only dropped the heading marks (structure 2) while keeping the facts. Calling a model to reformat that page is a loss.

On messy divs, Stage A keeps every fact and leaves glue plus a too-deep title (`####`) and a too-high section (`#`). 1.5B hybrid split the glued sentences into bullets and did not drop Northwind. It still left the bad heading levels, and it filed "Hybrid, Austin." as a requirement bullet. 3B hybrid made the same split and kept the location as its own line, which is the cleaner edit, but the heading-level checks still fail so its structure score is 3. 3B B-only scored structure 4 on that fixture and made the same location-as-bullet mistake. 1.5B and qwen3 B-only dropped the Northwind sentence (6 of 8 required phrases).

`---` wrappers from 3B and qwen3 on the clean paragraph are harmless to the score and still a change Stage A did not need. 1.5B was the only hybrid that no-op'd that fixture.

## Recommendation

Keep Stage A (`jd_html` allowlist to markdown) as the default. It is enough for real lists and headings, and it does not invent.

Run a residual pass only when Stage A still has glued sentences or items that are lines rather than bullets. Use `qwen2.5:1.5b` at temperature 0 on the Windows CPU or GPU box, and accept the edit only when required phrases stay and the location line does not become a bullet. Do not send already-clean paragraphs through it.

Do not use the B-only rewrite with 1.5B. The plain-text bakeoff's winner still invents a full posting when the prompt is "restructure this text" and the source is one paragraph. The hybrid prompt avoids that by being told to prefer the smallest edit of Stage A.

`qwen2.5:3b` ties the sum and is slower here. `qwen3:1.7b` does not clear the margin. Do not put either path on the Pi portal.

## Not done

No production JD text, no portal edit, no profile, no submit. Heading-level repair is still open: none of the three residual models turned `####` / `#` into `##` / `###` on the messy fixture.
