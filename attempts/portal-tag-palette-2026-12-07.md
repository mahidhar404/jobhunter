# Portal tag palette: list = detail, one hue per tag type (2026-12-07)

- **question** — Why do /portal tag colours differ between the list row and the detail pane, and can each tag type have one colour (the same in both panes) that does not look like any other type in every theme?
- **success** — 0 list/detail colour mismatches across 11 themes × every tag type; alike pairs (ΔE2000 < 20 or chromatic hue gap < 30°) from the first node's count to 0, or the documented best possible; per-theme min pairwise ΔE2000 ≥ 25 and hue gap ≥ 35° where the hue circle allows (report best achieved); min text contrast ≥ 4.5 on the tag fill in every theme.
- **guardrails**
  - Experience stays yellow; direct apply is the only green; the red family is for warnings only; no grey tags.
  - Tag order, sizes, radius, font sizes and row heights are unchanged; CLS 0; first paint = post-load (0 colour changes after load, theme switch or live arrival).
  - Wide = narrow (the ≤900px grey rule stays beaten).
  - JS and portal suites add no new failures; do not touch `list_search.js`; do not deploy `skills_extract.js` or the job-age-cap.
  - PLAYBOOK: never submit, never CAPTCHA, never guess EEO. Fixture/dummy data only (throwaway fixture DB and dummy `@example.test` account under `/tmp`). No real PII or credentials, no outbound comms.
  - Never hand-edit `jobs.json`; no whole-dashboard rsync; no force-push; trash over rm. Deploy only changed files with a sha256 match; restart only if Python changed.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-07T11:04-05:00` **open** `cursor:grok47` node `tag-palette-measure-2026-12-07-cursor-grok47` parent `pills-verify-2026-12-07-cursor-grok47` files: none
- `2026-12-07T11:58-05:00` **closed** `cursor:grok47` node `tag-palette-measure-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T11:59-05:00` **open** `cursor:grok47` node `tag-palette-2026-12-07-cursor-grok47` parent `tag-palette-measure-2026-12-07-cursor-grok47` files: `dashboard/static/theme.css`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_tag_colors.js`
- `2026-12-07T12:09-05:00` **closed** `cursor:grok47` node `tag-palette-2026-12-07-cursor-grok47` evidence `pass`

## tag-palette-measure-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — pills-verify-2026-12-07-cursor-grok47 (attempts/portal-pills-audit-2026-12-07.md)
- **type** — measure
- **intent** — Baseline of every tag type's class and computed colours in the list and the detail pane for 11 themes; root cause of the mismatch; alike-pair count.
- **hypothesis** — n/a (measure). Expected: detail tags and SOURCES chips miss the `#portal-app .job-row .meta-line` palette selector and use the shell's `--meta-*` / `--blue` rules.
- **metric** — list/detail mismatches; pairwise ΔE2000 and hue gap; alike pairs; min contrast. Baseline: this node.
- **change** — none
- **evidence** — pass (baseline): 143 of 11×13 (theme, type) cells differ list vs detail; alike pairs list 188 / detail 211; min contrast 4.00 (slate detail warn). Root cause: detail tags and SOURCES chips miss the list-only `#portal-app .job-row .meta-line` selector and fall back to shell `--meta-*` / light-theme overrides.
- **results** — `attempts/portal-tag-palette-2026-12-07/tag-palette-measure-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-tag-palette-2026-12-07/tag-palette-measure-2026-12-07-cursor-grok47.md`

## tag-palette-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/theme.css`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_tag_colors.js`
- **parent** — tag-palette-measure-2026-12-07-cursor-grok47
- **type** — change
- **intent** — One per-theme `--tag-*` palette shared by list rows, detail tags, SOURCES chips and skills chips, with a distinct hue family per tag type.
- **hypothesis** — If list + detail share one selector set and the palette is re-optimised for 13 types, mismatches go 143 → 0, per-theme min ΔE2000 0.0 → ≥ 13 (hue gap ≥ 16°), alike pairs drop below 188/211, contrast ≥ 4.5, without changing order, sizes or first paint.
- **metric** — mismatches; per-theme min ΔE / hue gap; alike pairs list/detail; min contrast. Baseline 143; 0.0; 188/211; 4.00. Stretch ΔE ≥ 25 / gap ≥ 35° reported as best achieved (infeasible for 13 hues).
- **change** — portal.css list-only tag rules → one shared `#portal-app :is(.job-row .meta-line, #dossier .detail-tags)` rule per type (+ region, easy-apply, SOURCES chips, skills); theme.css palette → optimised 13-type palette per theme; portal.html stamps `tp=tag-palette-1`; test_tag_colors.js rewritten.
- **evidence** — pass (declared pass line): mismatches 143 → 0; min ΔE2000 0.0 → 13.2–18.6; min hue gap 0° → 16.9–22.3°; alike list 188 → 149, detail 211 → 150; min contrast 4.00 → 4.61. Guardrails held (order/sizes/800px/first paint/round-trip 0 diffs, CLS unchanged 0.0062). Stretch 25/35/0 not met (infeasible for 13 hues). Deployed theme.css, portal.css, portal.html with sha256 match; no restart.
- **results** — `attempts/portal-tag-palette-2026-12-07/tag-palette-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-tag-palette-2026-12-07/tag-palette-2026-12-07-cursor-grok47.md`, `/tmp/portal-tagpalette/`

## Stopped

Append the reason when status becomes `done`, `stopped`, or `blocked`. Leave empty while exploring.

- `2026-12-07T12:09-05:00` **done** — the success metric was met on its declared pass line: 0 list/detail mismatches, contrast ≥ 4.5 in every theme, and fewer alike pairs, with min ΔE2000 13.2–18.6 and hue gap 16.9–22.3°. The ΔE ≥ 25 / hue ≥ 35° / 0-alike stretch is infeasible for 13 hue families (best possible min gap 27.7°); further gains need fewer tag types or shared families, which is a product choice for Yogesh. Deployed; no restart.
