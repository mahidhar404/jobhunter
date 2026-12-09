# Skills recall and unseen discovery

## Flexon Data Engineer (116355-1)

Before: `REST`, and soft `data engineer` (the title, copied from `skill_tags`).

After: `REST`, `Guidewire ClaimCenter`, `Guidewire`, `ClaimCenter`, `Guidewire Cloud`, `Integration Gateway`, `SOAP`, `Agile`, `Scrum`, `Event-driven`, `On-premise`.

Not tagged: bare `cloud`, `enterprise`, `messaging`, `batch`, `data engineer`, `leadership`. Those words are in the posting as prose or as the job title. `cloud/on-premise` contributes `On-premise` only.

Each of those chips is also a blue `jd-hl-skill` mark in the description. `ClaimCenter` is marked inside the longer `Guidewire ClaimCenter` span.

## How an unseen skill gets caught

The curated lexicon still runs first. A name it already knows (`Python`, `SOAP`, `Guidewire ClaimCenter`, `Agile`) is a normal chip in its category.

Anything the lexicon did not take is copied from the description only, into a **Detected** row (same blue highlight as other skills). The title is not mined. A stored tag is kept only when it is already a lexicon name, so `skill_tags: ["data engineer"]` no longer becomes a soft chip.

A span is copied only when it looks like a product and it is not a role, a place, a benefit, or a soft word:

- CamelCase or a trailing acronym (`DevOps`, `ClaimCenter`, `GitLab` plus `CI`)
- A `Name.js` token, or a CamelCase name with a version
- A two- or three-word product whose last word is a product suffix (`Gateway`, `Center`, `Cloud`, `Platform`, …) and whose first word is not generic (`Data Center` and bare `cloud` stay out)
- A slash pair of acronyms at least three letters long (`REST/SOAP` yields `SOAP` when `REST` is already known)
- A capitalised token after `experience with`, `knowledge of`, `such as`, `using`, `including`, `with`, `on`, or `and`
- A vendor phrase (`Microsoft Access`) and the product after the vendor (`Visual Basic`)
- A comma list of three or more capitalised tokens on a line that is not a benefits line

At most five discovered names are kept, longest and most product-shaped first. Every label is a span that occurs in the description.

`attempts/skills-recall-gap/discovered-top.json` is the aggregate of those unknown names on the 171-job sample. No posting text is stored there. The frequent ones worth promoting later are DevOps, MCP, Oracle, DAX, GitOps, ERP, GPU, Microsoft Office, Microsoft Foundry, NetSuite, Copilot, Temporal, HIPAA, SDLC.

## Metrics

Sample: 171 Open (`discovered`) jobs with `jd_full.txt`, 34 held out by a stable hash. Probe set is the frozen extra lexicon plus Guidewire, SOAP, Agile, Scrum, and Integration Gateway.

| | Before | After |
|---|---|---|
| Held-out micro recall | 0.830 (127/153) | 0.967 (148/153) |
| Full sample | 0.771 (666/864) | 0.938 (810/864) |
| Python / SQL / AWS | 214/214 | 214/214 |
| Soft-skill emit rate | 0.415 (71/171) | 0.415 (71/171) |
| Title-echo soft tags | 110 | 0 |
| Mean detected tags | 0 | 2.327 (cap 5) |

Synthetic fluff (leadership / communication outside a requirements line) stays at 0/100, and Python, AWS, and SQL stay on all 120 fixture jobs. A narrative paragraph with “leadership team”, “this spring”, “react to tickets”, and the title “data engineer” produces no chips.

`node dashboard/test_skills_extract.js` and `node dashboard/test_jd_highlight_colors.js` pass.

Train misses that are now lexicon rows (support at least 2, bare C excluded): Agile, Scrum, Kanban, SOAP, XML, YAML, Reinforcement Learning, Semantic Kernel, Windows, Unix, IAM, EC2, EKS, ECS, EMR, Qlik, Hive (bare), Serverless, Transformers, vLLM, Kubeflow, Playwright, Seaborn, AutoGen, CrewAI, CloudWatch, OpenShift, OpenTelemetry, Azure Functions, A/B Testing, VS Code, Pub/Sub, Dataflow, CUDA, VBA, Postman, ML, plus Guidewire ClaimCenter / PolicyCenter / BillingCenter, Guidewire Cloud, Integration Gateway, Event-driven, and On-premise.

## Residual gaps

- Five held-out probe mentions are still missed: Visual Basic, Cloudflare, Zig, GitLab CI, Argo CD. The cap of five, a two-item parenthesis list (`Rust, Zig`), or `GitLab CI/CD` glued together can hide them.
- Bare `ML` is its own chip, so the letters highlight. The probe that expects the words “Machine Learning” still counts 17 of those as misses. They are not in the held-out slice.
- Bare `cloud`, `enterprise`, `messaging`, and `batch` are not skills. Bare `C` is not extracted.
- `Word` and `Office` can appear from an Office tool list. They are real product names and also ordinary words.
- A stored tag that is not in the lexicon and not written in the description is dropped.
- Soft skills are unchanged: they still need a requirements block or a must / required / ability line.
- Plural `LLMs` fills the `LLM` chip; the highlight looks for the whole word `LLM`, so the plural can stay unmarked. That alias behaviour is older than this change.

## Soft skills, 2026-12-04

Soft chips now come only from a short requirements, qualifications, must-have, or skills heading, and only when that line has a nearby skill cue or is a list item. Narrative lines such as “you must have excellent communication” outside that heading do not tag. Detected is unchanged.

Same 171-job sample: soft emit 71/171 (0.415) → 42/171 (0.246). Held-out recall stayed 148/153 (0.967). Flexon tool list unchanged. Mean detected tags stayed 2.327. Live script is `skills-tags-6`.

## Deploy

Recall deploy was `skills-tags-5` (sha256 `f95ba58d64d1addd77b52f2cbdaf7ad0dc93690a511c084354aac2377fc90fe5`). Current live file is `skills-tags-6`, sha256 `002e12296f65d2b54655e486e9393ec7e8d1cd75edcdd1e5ff7620801b6f2df1`. Public `GET /skills_extract.js?v=skills-tags-6` is that hash, and public `GET /portal` references it. Pi `index.html` has the same query. Unauthenticated `GET /` is the login page. No service restart. No theme CSS. No jobs.db write. Portal filter UI and the map were not edited.
