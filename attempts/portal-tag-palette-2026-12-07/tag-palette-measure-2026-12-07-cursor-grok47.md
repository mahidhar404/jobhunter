# tag-palette-measure-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pills-verify-2026-12-07-cursor-grok47 (attempts/portal-pills-audit-2026-12-07.md)
- **type** — measure
- **files** — none (fixture harness in `/tmp/portal-tagpalette/` only)
- **since** — 2026-12-07T11:04-05:00

## Intent

Baseline: every tag type in the /portal list row and the detail pane, the class and computed colours each uses in each pane and each of the 11 themes, why the panes differ, and how many tag-type pairs look alike.

## Hypothesis

n/a: measure node, change none. Expected from the code read: list row tags are coloured by `#portal-app .job-row .meta-line .tag.*` from the `--tag-*` variables (theme.css). Detail tags (`#dossier .detail-tags .tag.*`) and SOURCES chips (`.source-chip`) never match that selector. They fall back to the shared shell rules in `omnidex-shell.css` / theme.css (`--meta-*`, `--blue`), so pay, region, direct apply and the others differ between panes.

## Metric

- **name** — per theme × tag type: list colour == detail colour (count of mismatches); pairwise CIEDE2000 and CIELCh hue gap of the text colours between different tag types; alike pairs (ΔE < 20, or hue gap < 30° when both are chromatic, C*ab ≥ 15); min text contrast on the tag's own fill over the pane surface.
- **baseline** — this node is the baseline.
- **target** — n/a (measure).
- **guardrail** — fixture DB and a dummy `@example.test` account in `/tmp` only; nothing deployed; no product file edited.
- **repeat** — `/tmp/portal-tagpalette/reset.sh && .venv/bin/python3 /tmp/portal-tagpalette/measure.py before`

## Change

none

## Evidence

Verdict: pass (baseline recorded).
- All 13 compared tag types differ between list and detail in all 11 themes: 143 mismatched (theme, type) cells.
- Alike pairs: list 188, detail 211.
- Min contrast: 4.00 (slate detail "Unresolved URL"), under 4.5 in 5 themes.

Root cause: the list palette selector is `#portal-app .job-row .meta-line .tag.*` (portal.css, `--tag-*` from theme.css). Detail tags live in `#dossier .detail-tags` and SOURCES chips in `#dossier .source-chips .source-chip`, so neither matches it. Detail tags get the shared shell rules instead (`omnidex-shell.css` `.tag.*` with `--meta-*`, `--green`, `--blue`, plus the light-theme overrides in theme.css lines ~990–1165). Those are a second, older palette: pay `--meta-salary` (red-orange), work mode `--meta-*` (one lime for all three modes), region `--meta-region` (mint, looks like direct apply), and per-flag colours. The list has no rule for `.easy-apply` or `.region`, so Easy Apply falls to "other" violet (ΔE 0 vs Clearance).

## Results (immutable)

Fixture: `/tmp/portal-tagpalette/build.py`: 43 jobs, revision 781001, user `tagpal@example.test`. Three palette jobs (newest, top of the list) carry every tag type between them:
- `pal-remote`: Austin TX, 10+, Remote, $220K–$310K, jobicy + greenhouse, Direct apply, Clearance.
- `pal-hybrid`: Seattle, 6+, Hybrid, linkedin, Easy Apply, US Person, Incomplete JD.
- `pal-onsite`: Chicago, 4+, In-person, indeed, Unresolved URL, Staffing agency, Closed.

Command: `reset.sh && measure.py before && analyze.py before`. Headless Chrome, 1440×900, each job selected so its row and its detail pane are both shown. Outputs: `/tmp/portal-tagpalette/before.json`, `before-analysis.json`, `before-chart-<theme>.png`, crops `before-1440-<theme>-<job>-{list,detail}.png`.

Tag inventory (classic computed text colour):

| tag type | list element / selector | list colour | detail element / selector | detail colour |
|---|---|---|---|---|
| location | `.tag.loc-tag` (`--tag-loc-*`) | #5cd6ca | (meta line text, no chip) | — |
| region | (none) | — | `.tag.region` (`--meta-region`) | #7ef0c4 |
| experience | `.tag.yoe` | #fbde37 | `.tag.yoe` (`--meta-yoe`) | #fde047 |
| remote | `.tag.work-mode.remote` | #96dd2c | `.tag.work-mode.remote` (shell lime) | #a3e635 |
| hybrid | `.tag.work-mode.hybrid` | #f6ab31 | `.tag.work-mode.hybrid` (shell lime) | #a3e635 |
| on-site | `.tag.work-mode` | #a0afc5 | `.tag.work-mode.onsite` (shell lime) | #a3e635 |
| pay | `.tag.salary` | #56d298 | `.tag.salary` (`--meta-salary`) | #e04a1a |
| source | `a.tag.source` | #66a9f5 | `a.source-chip` (`--blue`) | #3b9eff |
| direct apply | `.tag.apply-direct` | #33e167 | `.tag.apply-direct` (`--meta-direct`) | #3dbf8a |
| easy apply | `.tag.easy-apply` (falls to other) | #bf96ee | `.tag.easy-apply` (`--meta-easy`) | #fb923c |
| unresolved URL | `.tag.unresolved-url` | #f8734f | `.tag.unresolved-url` (`--meta-*`) | #f43f5e |
| incomplete JD / closed | `.tag.incomplete-jd`, `.tag.closed-posting` | #f07582 | same classes (`--meta-*`) | #c4b5fd / #fecaca |
| other (clearance, US person, staffing…) | `.tag:not(.meta-more)` | #bf96ee | per-flag `--meta-*` | #fb7185 / #d9f99d / #8b5cf6 |
| skills (detail only) | — | — | `#job-skills .tag.skill-*` | #3b9eff / #3dbf8a / #e8913a |

Sizes (unchanged by this task): list tags 10px, 21px tall; detail tags 9px, 16.6px; source chips 10px, 20px.

Pane surfaces under the tags (composited), list selected row / detail pane:
- classic #000000 / #000000
- dim #1c222c / #12161c
- slate #262b32 / #1a1d21
- midnight #10192b / #070b14
- forest #1c2821 / #101612
- umber #2b1f14 / #1a130c
- contrast #000000 / #000000
- light #dfeafe / #f8fafc
- offwhite #f7f6f3 / #f2f1ed
- paper #fbf6ec / #f4efe4
- ink #ffffff / #f7f7f5

`analyze.py before`:

```
| theme | list≠detail types | list alike | list min ΔE | detail alike | detail min ΔE | min contrast |
| classic  | 13/13 | 15 | easy~other:clearance ΔE 0.0 | 18 | hybrid~onsite ΔE 0.0 | 4.47 (detail other) |
| dim      | 13/13 | 15 | easy~other ΔE 0.0 | 16 | alert~other ΔE 0.0 | 4.32 (detail warn) |
| slate    | 13/13 | 15 | easy~other ΔE 0.0 | 18 | alert~other ΔE 0.0 | 4.00 (detail warn) |
| midnight | 13/13 | 15 | easy~other ΔE 0.0 | 16 | alert~other ΔE 0.0 | 4.77 (detail warn) |
| forest   | 13/13 | 14 | easy~other ΔE 0.0 | 17 | alert~other ΔE 0.0 | 4.38 (detail warn) |
| umber    | 13/13 | 15 | easy~other ΔE 0.0 | 18 | alert~other ΔE 0.0 | 4.32 (detail warn) |
| contrast | 13/13 | 15 | easy~other ΔE 0.0 | 18 | alert~other ΔE 0.0 | 5.14 (detail warn) |
| light    | 13/13 | 21 | easy~other ΔE 0.0 | 18 | alert~other ΔE 0.0 | 5.00 (list hybrid) |
| offwhite | 13/13 | 21 | easy~other ΔE 0.0 | 21 | alert~other ΔE 0.0 | 4.97 (detail region) |
| paper    | 13/13 | 21 | easy~other ΔE 0.0 | 26 | alert~other ΔE 0.0 | 5.07 (detail pay) |
| ink      | 13/13 | 21 | easy~other ΔE 0.0 | 25 | alert~other ΔE 0.0 | 5.19 (detail source) |
TOTAL mismatched (theme,type): 143  alike pairs list: 188  detail: 211
```

(The full per-theme table with min hue pairs is in `before-analysis.json`. "Alike" = ΔE2000 < 20, or CIELCh hue gap < 30° when both have C*ab ≥ 15. Pairs inside "other" are not counted.)

Console errors: only the known fixture `/api/session` 404 and `/favicon.ico` 404.

Bottleneck for the change node: (1) list and detail read two different palettes; (2) the list palette itself has close types (pay ~ direct ~ remote greens, loc ~ pay, easy = other).

Constraint noted for the change: 13 distinct chromatic types on a 360° hue circle cannot all be ≥ 30° apart. The best possible minimum is 360/13 = 27.7°, so "0 alike pairs" by the hue rule and "≥ 35° every pair" are infeasible. The change node will maximise ΔE2000 for every pair and keep the unavoidable < 30° hue gaps only on pairs that never appear together in one pane.

## Addendum
