# tag-palette-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — tag-palette-measure-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/theme.css`, `dashboard/static/portal.css`, `dashboard/static/portal.html` (stamps), `dashboard/test_tag_colors.js`
- **since** — 2026-12-07T11:59-05:00

## Intent

One palette for every /portal tag: list rows, detail tags, SOURCES chips and skills chips read the same per-theme `--tag-<type>-fg/-bd/-bg` variables, and each of the 13 tag types gets its own hue family.

## Hypothesis

If the list-only selector in portal.css becomes one shared selector for list rows plus `#dossier` tags/source chips/skills (with `region` and `easy-apply` added), and the theme.css palette is replaced by an optimised 13-type palette, then list≠detail mismatches go from 143 to 0, per-theme min pairwise ΔE2000 goes from 0.0 to ≥ 13 (hue gap ≥ 16°), and alike pairs drop below the baseline 188/211 in both panes, with contrast ≥ 4.5 in every theme and no change in tag order, size or first-paint colour.

Belief this fork changes (forks only): n/a — root change after the measure.

## Metric

- **name** — (1) list vs detail computed colour/border/background mismatches per (theme, tag type); (2) per-theme min pairwise CIEDE2000 and min chromatic hue gap between different tag types; (3) alike pairs (ΔE < 20 or hue gap < 30°, both C*ab ≥ 15; pairs inside "other" not counted) in list and detail; (4) min text contrast on the tag's own fill over every pane surface.
- **baseline** — measure node: (1) 143; (2) min ΔE 0.0 in all 11 themes; (3) list 188, detail 211; (4) 4.00 (slate detail warn).
- **target** — pass line: (1) 0; (2) every theme min ΔE ≥ 13 and min hue gap ≥ 16°; (3) both counts below baseline; (4) ≥ 4.5 everywhere. Stretch (user): ΔE ≥ 25 and hue gap ≥ 35° per theme, alike 0. The stretch is infeasible for 13 chromatic types (best possible min hue gap is 360/13 = 27.7°; the measure node records this), so it is reported as best-achieved, not scored.
- **guardrail** — tag order and sizes (list 10px/21px, detail 9px/16.6px, source chip 10px/20px) unchanged; CLS 0; colours at first paint equal colours after load and after a theme round-trip; 800px width same colours as 1440px; experience HSL hue 40–60 (yellow); direct apply the only green-family type; no grey tags (C*ab ≥ 24); test_tag_colors / test_portal_extras / test_portal_pills / test_filter_drawer / test_jobs_map add no failures.
- **repeat** — `/tmp/portal-tagpalette/reset.sh && .venv/bin/python3 /tmp/portal-tagpalette/measure.py after && .venv/bin/python3 /tmp/portal-tagpalette/analyze.py after` (plus `measure.py after800 --width 800`); `node dashboard/test_tag_colors.js`.

Declared before the change.

## Change

- `portal.css`: the list-only `#portal-app .job-row .meta-line .tag.*` rules became one shared rule per type, `#portal-app :is(.job-row .meta-line, #dossier .detail-tags) .tag.<cls>`, with new `.tag.region` and `.tag.easy-apply` rules. SOURCES chips (`#portal-app #dossier .source-chips .source-chip`, also `:hover` and `.dead`, opacity 1) read the source vars, and skills chips (`#portal-app #dossier #job-skills .tag`) read the other vars. Specificity (2,3,0) or higher outranks the shell `.tag.*` / `.source-chip` rules and the light-theme overrides in theme.css, so those no longer reach portal tags. No JS change: the classes already existed and no inline colours are set.
- `theme.css`: the palette block was replaced by a 13-type palette per theme (`--tag-<type>-fg/-bd/-bg` for loc, region, yoe, remote, hybrid, onsite, pay, source, direct, easy, warn, alert, other, plus `--tag-detail-surface`). Colours come from a constrained max-min optimiser (`/tmp/portal-tagpalette/optimize.py`, `gen_css.py`): fixed hue window per type, contrast ≥ 4.6 on all four surfaces, chroma floors (no grey), yoe HSL 41–59, light L ≥ 32.
- `portal.html`: `tp=tag-palette-1` on the theme.css and portal.css links.
- `test_tag_colors.js`: rewritten for 13 types, detail surface contrast, no-grey, direct-only-green, pairwise ΔE2000 ≥ 13.0 and hue gap ≥ 16.0° on co-occurring types, shared list+detail selectors, source chips, skills, stamps.

## Evidence

Verdict: pass (declared pass line). Mismatches 143 → 0; per-theme min ΔE2000 0.0 → 13.2–18.6 (target ≥ 13); min hue gap 0.0° → 16.9–22.3° (target ≥ 16°); alike pairs list 188 → 149, detail 211 → 150 (target below baseline); min contrast 4.00 → 4.61 (target ≥ 4.5). Guardrails held: order, sizes and row heights identical, 800px = 1440px, first paint = post-load and theme round-trip (0 diffs), CLS unchanged from the old CSS (0.0062 both), no new suite failures. Stretch (ΔE ≥ 25, hue ≥ 35°, alike 0) not met; it is infeasible for 13 hue families (best possible min gap 27.7°). Deployed with sha256 match; no restart.

## Results (immutable)

Fixture: `/tmp/portal-tagpalette/` (throwaway jobs.db with 43 fixture jobs, dummy `tagpal@example.test`, `portal_standalone.py --port 8802`, no SMTP env). Three palette jobs cover every type: pal-remote (remote, 10+, pay, jobicy + greenhouse, direct apply, US, Clearance), pal-hybrid (hybrid, Easy Apply, incomplete JD, US Person), pal-onsite (in-person, unresolved URL, Closed, staffing agency).

Commands: `reset.sh && measure.py after` (1440×900, dsf 2, all 11 themes × 3 jobs), `measure.py after800 --width 800 --no-shots`, `analyze.py after`, `firstpaint.py` (and `ORIG=1 firstpaint.py`, which serves the pre-change Pi copies of theme.css/portal.css through Playwright routing; checked: old CSS has no `--tag-region-fg` and pay is rgb(86,210,152); new CSS has `#0fa7aa` and pay rgb(251,91,159)).

`analyze.py after`: TOTAL mismatched (theme,type): 0; alike pairs list 149, detail 150 (before 143 / 188 / 211).

| theme | min ΔE before → after | min hue gap before → after | alike list before → after | alike detail before → after | min contrast before → after |
|---|---|---|---|---|---|
| classic | 0.0 → 18.6 | 0.0° → 22.3° | 15 → 9 | 18 → 9 | 4.47 → 6.45 |
| dim | 0.0 → 16.6 | 0.0° → 19.9° | 15 → 15 | 16 → 15 | 4.32 → 5.63 |
| slate | 0.0 → 14.9 | 0.0° → 18.6° | 15 → 14 | 18 → 15 | 4.00 → 5.53 |
| midnight | 0.0 → 17.6 | 0.0° → 21.4° | 15 → 12 | 16 → 12 | 4.77 → 5.36 |
| forest | 0.0 → 16.2 | 0.0° → 19.6° | 14 → 15 | 17 → 15 | 4.38 → 5.46 |
| umber | 0.0 → 16.5 | 0.0° → 19.9° | 15 → 15 | 18 → 15 | 4.32 → 5.60 |
| contrast | 0.0 → 18.6 | 0.0° → 22.3° | 15 → 9 | 18 → 9 | 5.14 → 6.45 |
| light | 0.0 → 13.2 | 0.0° → 20.0° | 21 → 15 | 18 → 15 | 5.00 → 4.61 |
| offwhite | 0.0 → 13.4 | 0.0° → 19.5° | 21 → 15 | 21 → 15 | 4.97 → 4.93 |
| paper | 0.0 → 13.6 | 0.0° → 16.9° | 21 → 15 | 26 → 15 | 5.07 → 4.92 |
| ink | 0.0 → 14.3 | 0.0° → 19.8° | 21 → 15 | 25 → 15 | 5.19 → 4.82 |

Measured contrast uses the real composited pane surface. The palette-level test minimum is 4.60 (dim warn on the hover surface #2c313b). Worst pairs per theme: classic hybrid~yoe (hue 22°) / onsite~yoe (ΔE 18.7); dim hybrid~warn 19.9° / alert~pay ΔE 16.6; slate onsite~yoe 18.6° / easy~pay 14.9; midnight hybrid~yoe 21.4° / direct~onsite 17.8; forest hybrid~yoe 19.6° / remote~source 16.2; umber hybrid~warn 19.9° / easy~pay 16.5; light alert~warn 20.0° / easy~other 13.2; offwhite hybrid~warn 19.5° / direct~onsite 13.4; paper hybrid~warn 16.9° / other~source 13.6; ink alert~warn 19.8° / remote~source 14.3. Forest list alike went up by one (14 → 15) while every other count fell or held.

Hue families (all themes): location teal; country/region cyan; experience yellow; remote sky blue; hybrid amber; in-person lime/olive; pay pink-rose; source blue (all sources); direct apply green (the only green); Easy Apply (not direct) magenta; unresolved URL orange; incomplete JD / closed red; skills and other flags violet.

Guardrails:
- 800 vs 1440 colour diffs 0; order diffs vs before 0 (all panes); size diffs (height, font size, radius, row height) 0; grey tags (C*ab < 24) 0.
- First paint = post-load: 0 / 201 tags changed colour after load in each of the 11 themes (MutationObserver captures first-seen computed colour); theme round-trip (to another theme and back) 0 diffs in each theme.
- CLS load 0.0056 / total 0.0062 in every theme with the new CSS and identically with the old CSS (pre-existing, from app load), so the change adds 0.
- Console errors: only the known fixture `/api/session` 404 and `/favicon.ico` 404.

Tests: `node test_tag_colors.js` → "tag colors ok (min contrast 4.60, dim warn on #2c313b; classic ΔE 18.6 gap 22, dim 16.6/20, slate 14.9/19, midnight 17.6/21, forest 16.2/20, umber 16.5/20, contrast 18.6/22, light 13.2/20, offwhite 13.4/20, paper 13.6/17, ink 14.3/20)". Mutation checks: pay set to green → fails "classic pay sits in the direct-apply green"; salary rule reverted to list-only → fails "list + detail share .tag.salary"; warn fg darkened → fails "classic warn contrast 2.17". test_portal_extras ok, test_portal_pills ok, test_filter_drawer pass 32, test_jobs_map checks 80, test_list_search pass 51 (read-only). All 33 dashboard `test_*.js`: only the 4 known failures (test_jobs_paging, test_list_seen_label, test_list_tag_dedupe, test_source_filter_catalog; JS ReferenceError / DOM shim, unrelated to CSS). No JS or Python changed, so no `node --check` or Python suite needed.

Images: `/tmp/portal-tagpalette/palette-all-themes.png` (after: list row | detail tags + SOURCES, 11 themes × 3 jobs), `/tmp/portal-tagpalette/palette-all-themes-before.png`, `after-chart-<theme>.png` and `before-chart-<theme>.png` per theme, crops `after-1440-<theme>-<job>-{list,detail}.png`.

Deploy (Pi, Tailscale 100.126.51.72): the Pi copies matched the last deployed Mac baseline before the copy (theme.css 5c2812cd…, portal.css b9a78206…, portal.html f10f166c…). Backed up to `/home/yoges/job-hunter-staging/backup-pre-tag-palette-2026-12-07/` (same sha256). Copied theme.css, portal.css and portal.html only; sha256 matched on both sides: theme.css afb38300e5a7be5efa977a9adbcc695862dce811e35733e5658231ae8af97624, portal.css 6ed905fa53ae0f7852d31e241a6b7693f2c94f15bdb25e509288706bfe97bb57, portal.html 668b6abe820de9bc02f4c0008448119505773ada706a96822b5cf64f0858a8aa. Live: /portal 200 with 2 `tp=tag-palette-1` stamps; served /theme.css has 11 `--tag-region-fg` and 11 `--tag-easy-fg`; served portal.css has 14 shared-selector lines; /api/u/auth/me 401 without a cookie; /api/stats 200 on loopback; /api/system-health?fresh=1 integrity_ok True; jobhunter-prod.service active; Tailscale /portal 200 from the Mac. No restart (no Python changed). Fixture cleanup: :8802 stopped, `data/portal_catalog_snap/r781*` trashed.

## Addendum
