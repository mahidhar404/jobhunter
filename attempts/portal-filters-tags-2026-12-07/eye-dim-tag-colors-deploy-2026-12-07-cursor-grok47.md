# eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — tag-colors-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/theme.css` (deploy only, no edit), `dashboard/test_portal_extras.js`
- **since** — 2026-12-07T09:53-05:00

## Intent

**Part A, eye tweak.** Yogesh: "You could decrease the size of it a little bit and make it a little bit dimmer. It's a little bit too bright."
- The sign-in password eye glyph (both states) shrinks about 15–20%; the hit target stays ≥ 28 px.
- Resting brightness is dimmed. Hover and keyboard focus return to full colour; the focus indicator stays inside the field.
- Red stays red (hidden) and green stays green (shown).

**Part B, deploy.** Ship the approved tag colours (theme.css, portal.css, portal.html; `test_tag_colors.js` stays local) together with Part A. Re-verify both on the fixture first.

## Hypothesis

If:
- the glyph goes 16 → 13 px (−18.75%);
- the button becomes the full input height (top/right/bottom 0, 30 px wide, so the hit target is 30 × the input height, ≥ 28 px);
- resting `opacity: 0.75` applies to the eye, with `opacity: 1` on :hover and :focus-visible (120 ms transition). This was set before the change: a prediction from the measured baseline colours gave a minimum contrast of 3.05 at 0.72 (Dim, red) and 3.21 at 0.75, so 0.75 keeps margin over 3:1;
- the focus indicator is a 1 px outline at offset −2 px, painted inside the field and clear of the input border;

then:
- the eye's non-text contrast (the 0.75-composited stroke vs the field background) is ≥ 3:1 for red and green in all 11 themes;
- hover/focus contrast equals the full-colour contrast;
- the field height (44.98 px field block, input 29.39 px) and the card height are unchanged, with CLS 0;
- the tag-colour metrics still hold.

Then the deploy of the 3 static files gives a sha256 match and passing live checks with no restart.

## Metric

- **Eye:**
  - glyph px (old 16, target 13);
  - hit target px (old 30 × 27.39, target ≥ 28 both ways);
  - resting / hover / focus opacity;
  - computed stroke colour = theme `--red` (hidden) / `--green` (shown);
  - minimum non-text contrast over 11 themes × 2 states at rest (target ≥ 3.0);
  - field and card heights equal to the baseline; CLS 0;
  - focus ring inside the input rect;
  - dark/light × 1440/420 screenshots of hidden / shown / hover / focus in `/tmp/portal-eye2/`.
- **Tags** (fixture rebuild, same rows as the tag-colors node):
  - 1440 vs 420 colour differences = 0; grey = 0; tags with contrast < 4.5 = 0;
  - minimum contrast table categories × 11 themes;
  - order/box/row height identical to the tag-colors `before.json` over the tc-a..e rows.
- **Tests:** test_tag_colors, test_portal_extras, test_filter_drawer, test_jobs_map and test_list_search pass; the 4 known failures stay unchanged; `node --check`; portal pytest.
- **Deploy:**
  - Pi pre-hashes equal the baselines: portal.css `d07cb620…`, portal.html `ee7c79b7…` (sign-in eye deploy), theme.css `2a5eef59…`;
  - backup in `backup-pre-tag-colors-2026-12-07/`; sha256 matches both sides;
  - `/portal` 200 with stamps; served theme.css contains `--tag-yoe-fg`; me 401; stats 200; Tailscale 200; integrity_ok;
  - no restart.
- **Guardrail:** fixture /tmp DBs plus dummy `@example.test` accounts only; never submit; no outbound email (no SMTP env); list_search.js untouched; skills_extract.js and the job-age-cap are not deployed; no whole-dashboard rsync.
- **Baseline:** the eye values from the signin-eye node Results (16 px glyph, 30 × 27.39 target, full colour, field 44.98 / card 284.14, CLS 0), re-measured here before the change.

## Change

- **`portal.css` (eye):**
  - `.pw-wrap > .pw-toggle` now spans `top/right/bottom: 0` (was 1px), keeps `width: 30px`, and uses radius `0 var(--radius-sm,4px) var(--radius-sm,4px) 0`.
  - It rests at `opacity: 0.75`, with `transition: color 120ms, opacity 120ms`.
  - New `.pw-wrap > .pw-toggle:hover, :focus-visible { opacity: 1 }`.
  - `.pw-toggle svg` goes 16px → 13px.
  - The focus indicator is now `outline: 1px solid var(--cyan, var(--blue)); outline-offset: -2px` (was an inset box-shadow that sat on the input border).
- **`portal.html`:** stamp `eye=eye-dim-1` on the portal.css link (`tc=tag-colors-1` on theme.css and portal.css came from the parent node).
- **`test_portal_extras.js`:** the focus assertion now expects the outline. Added assertions for the 13px glyph, the full-height 30px target with opacity 0.75, and opacity 1 on hover/focus-visible.
- **`theme.css`:** no edit in this node; deployed as approved from the parent.
- **Deploy:** theme.css, portal.css and portal.html to the Pi; no restart.

## Evidence

pass:
- **Eye:**
  - glyph 16 → 13 px (−18.75%); hit target 30 × 27.39 → 30 × 29.39;
  - opacity 0.75 at rest, 1 on hover/focus;
  - minimum resting non-text contrast 3.21 (Dim, red), ≥ 3 in 22 of 22 checks (11 themes × 2 states);
  - red/green match the theme vars; field 44.98 / card 284.14 unchanged; CLS 0; focus ring inside the field; dummy sign-in OK.
- **Tags:** width flips 0, grey 0, contrast < 4.5: 0, minimum 5.40; order/box/row height have 0 differences over 825 tags; live row 0 mismatches.
- **Tests:** suites unchanged; pytest 82 passed.
- **Deploy:** 3 files with matching sha256; all live checks pass; no restart.

## Results (immutable)

Recorded 2026-12-07 ~10:15-05:00 by cursor:grok47. The fixture portal ran on :8800 (`/tmp/portal-eye2/`, BASE_REV 777000, dummy `eye1@example.test`) with no SMTP env and verification off. It was stopped afterwards; `data/portal_catalog_snap/r777003-*` and the untracked fixture-only `data/jd_work_mode_cache.json` (301 fixture keys) were moved to the Trash.

**Eye** (`measure_eye.py before|after`; `before-eye.json` / `after-eye.json`). 11 themes at 1440; rest / hover / focus × hidden / shown. Contrast is the stroke composited at the computed opacity over the field background, vs that background.

| metric | before | after |
|---|---|---|
| glyph | 16 × 16 px | 13 × 13 px (−18.75%) |
| hit target | 30 × 27.39 px | 30 × 29.39 px (full input height) |
| opacity rest / hover / focus | 1 / 1 / 1 | 0.75 / 1 / 1 |
| min resting non-text contrast (11 themes × 2 states) | 4.84 (dim red) | **3.21** (dim red) |
| hover / focus contrast | — | same as full colour (min 4.84) |
| hidden colour = theme `--red`, shown = `--green` | 11/11 | 11/11 |
| field / card height | 44.98 / 284.14 | 44.98 / 284.14 |
| CLS (all state sequences) | 0 | 0 |
| focus indicator inside the input rect | yes (inset shadow) | yes (1px outline, offset −2px, e.g. rgb(59,158,255) classic / rgb(9,78,214) light) |

Resting contrast per theme after (hidden / shown):

| theme | hidden | shown |
|---|---|---|
| classic | 3.47 | 5.26 |
| dim | 3.21 | 4.88 |
| slate | 4.58 | 6.08 |
| midnight | 3.36 | 5.11 |
| forest | 5.49 | 7.78 |
| umber | 3.78 | 6.15 |
| contrast | 4.70 | 7.17 |
| light | 4.17 | 4.02 |
| offwhite | 3.98 | 3.60 |
| paper | 3.97 | 3.60 |
| ink | 4.17 | 4.02 |

The pre-change prediction for 0.75 was minimum 3.21 (dim): it matched.

Dummy sign-in: shown, then Enter, signed in; the capture listener saw `type=password` at submit.

Screenshots in `/tmp/portal-eye2/`: `after-{1440,420}_{classic,light}-{hidden,shown}{,-hover,-focus}.png` (24 images), plus the `before-*` set.

**Tag colours re-verified** (`/tmp/portal-eye2/measure_tc.py after`, rebuilt fixture with the same rows; `after.json`). Compared with the tag-colors node's `before.json` over tc-a..e:
- width flips (1440 vs 420): **0**; grey: **0**; contrast < 4.5: **0**; minimum **5.40** (offwhite experience);
- changes after load / round-trip / re-render: 0;
- live-feed row: 7 tags, 0 mismatches;
- order / box / row height: 0 / 0 / 0 differences over 825 tags.

Minimum contrast per category (over 1440 and 420; "Other" = staffing, clearance, easy apply, visa, multi, US person, C2C):

| theme | Location | Experience | Remote | Hybrid | On-site | Pay | Source | Direct | Unresolved | Incomplete | Other |
|---|---|---|---|---|---|---|---|---|---|---|---|
| classic | 11.93 | 13.17 | 10.94 | 9.45 | 8.34 | 9.68 | 7.64 | 9.74 | 6.83 | 6.83 | 7.84 |
| dim | 9.07 | 9.03 | 7.59 | 6.64 | 6.18 | 6.74 | 6.26 | 6.67 | 6.21 | 6.20 | 6.31 |
| slate | 8.09 | 7.99 | 6.73 | 5.98 | 6.02 | 5.99 | 6.00 | 5.95 | 6.09 | 6.00 | 5.99 |
| midnight | 9.97 | 10.16 | 8.50 | 7.44 | 6.50 | 7.51 | 5.97 | 7.43 | 5.87 | 5.96 | 6.14 |
| forest | 8.67 | 8.57 | 7.30 | 6.33 | 6.03 | 6.44 | 5.98 | 6.32 | 5.94 | 5.93 | 6.04 |
| umber | 9.11 | 9.30 | 7.62 | 6.48 | 6.23 | 6.85 | 6.20 | 6.81 | 6.18 | 6.18 | 6.15 |
| contrast | 11.93 | 13.17 | 10.94 | 9.45 | 9.62 | 9.68 | 9.48 | 9.74 | 9.54 | 9.38 | 9.39 |
| light | 6.39 | 6.08 | 6.04 | 5.93 | 6.44 | 6.50 | 6.07 | 5.91 | 6.04 | 6.04 | 6.45 |
| offwhite | 5.92 | 5.40 | 5.64 | 5.55 | 5.99 | 6.05 | 5.64 | 5.55 | 5.63 | 5.61 | 5.99 |
| paper | 5.94 | 5.77 | 5.66 | 5.57 | 6.01 | 6.07 | 5.66 | 5.56 | 5.65 | 5.63 | 6.01 |
| ink | 6.39 | 5.71 | 5.64 | 5.67 | 6.44 | 6.50 | 5.61 | 5.91 | 5.56 | 5.56 | 6.45 |

**Tests:**
- test_tag_colors (min 4.99), test_portal_extras (with the new eye assertions), test_filter_drawer, test_jobs_map, test_list_search (run only; list_search.js has no diff) and test_theme_contrast pass.
- Known failures are unchanged: test_jobs_paging, test_list_seen_label, test_list_tag_dedupe, test_source_filter_catalog.
- `node --check portal.js` OK.
- `pytest dashboard/test_portal*.py dashboard/test_user*.py dashboard/test_http_static_gzip.py`: 82 passed.

**Deploy** (Tailscale `yoges@100.126.51.72`):
- Pi pre-hashes equalled the baselines: theme.css `2a5eef59…`, portal.css `d07cb620…`, portal.html `ee7c79b7…`. The Pi→Mac diff was only the tag-colors and eye lines.
- Backup: `/home/yoges/job-hunter-staging/backup-pre-tag-colors-2026-12-07/dashboard/static/{theme.css,portal.css,portal.html}`.
- Copied only those 3 files (`test_tag_colors.js` stays local). sha256 matches on both sides:
  - theme.css `5c2812cd0a8a54dd58d950dc57ed6e006ecb60cbd70955296fdcb175073a069a`
  - portal.css `b9a78206e9a9b001994ebc3740e8377317615b3460205a33df9cc76ba2a806cd`
  - portal.html `5b026e56bed0e8068bd1a014b04a28e0f21fd1499102fd845a7cf0051017d550`
- Checks:
  - `/portal` 200, with `tc=tag-colors-1` ×2, `eye=eye-dim-1` ×1 and `pw-toggle` present.
  - `/theme.css?v=themes-picker-1&tc=tag-colors-1` 200 with `--tag-yoe-fg` ×11; the same over the Tailscale URL. `/static/theme.css` is not a portal route (404); the page loads `/theme.css`.
  - Served portal.css contains `opacity: 0.75` and the tag rules.
  - `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback.
  - `system-health?fresh=1` integrity_ok True; Tailscale `/portal` 200 from the Mac.
- `jobhunter-prod.service` is active with ActiveEnterTimestamp 13:53:34 UTC (before the deploy), so **no restart**.

## Addendum
