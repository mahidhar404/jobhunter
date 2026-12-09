# measure-collisions-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T06:15-05:00

## Intent

Count how many colors skill marks and meta chips use before any recolor.

## Hypothesis

If the current highlighter and chip CSS are read as-is, skill marks use six color triplets and Clearance shares a triplet with Staffing agency.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — skill JD color triplets; shared meta triplets
- **baseline** — this node is the baseline
- **target** — record the counts
- **guardrail** — read-only
- **repeat** — read `JD_HL_CSS` in `dashboard/static/jd_format.js` and the `.tag.clearance` group in `dashboard/static/omnidex-shell.css`

## Change

none

## Evidence

pass. 6 skill JD triplets. Clearance, US Person, Staffing agency, and C2C share `--red`.

Verdict: pass. skill JD triplets unknown → 6 (target record). Guardrail: held.

## Results (immutable)

2026-12-03T06:15-05:00 read of `dashboard/static/jd_format.js` `JD_HL_CSS`:

- `jd-hl-skill-lang` `--blue / --blue-edge / --blue-dim`
- `jd-hl-skill-fw` `--green / --green-edge / --green-dim`
- `jd-hl-skill-tool` `--blood-orange / --blood-orange-edge / --blood-orange-dim`
- `jd-hl-skill-cloud` `--orange / --orange-edge / --orange-dim`
- `jd-hl-skill-data` `--green / --blue-edge / --blue-dim`
- `jd-hl-skill-other` `--text / --orange-edge / --orange-dim`

`dashboard/static/omnidex-shell.css` groups `.tag.clearance`, `.tag.us-person`, `.tag.staffing-agency`, and `.tag.c2c` on `--red / --red-edge / --red-dim`. `.tag.visa-sponsorship.visa-no` and `.tag.region` text use `--blue`. `.tag.work-mode`, `.tag.visa-sponsorship.visa-yes`, and `.tag.apply-direct` use `--green`. `.tag.yoe`, `.tag.unresolved-url`, `.tag.incomplete-jd`, `.tag.posted`, and `.tag.easy-apply` use `--orange`.

## Addendum
