# other-roles-look-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pill-close-style-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_extras.js`
- **since** — 2026-12-07T08:20-05:00

## Intent

The "N other roles at company" toggle looks exactly as it did before the banner-overlay node (dark neutral pill, grey border, blue count box, normal-case grey/white text, grey chevron) while keeping its new spot as the last item of the detail actions row.

## Hypothesis

If the toggle drops the `act` class (that class gives the uppercase blue `.act` look) and `#dossier .portal-roles-toggle` / `-count` / `-chevron` / `:hover` go back to the pre-banner-overlay rules verbatim (keeping only `min-width: 0` and the label `max-width: 40ch` for truncation, `.portal-roles { margin-top: 0 }` and the ≤900 non-stretch `.status-seg` for placement), then the computed `text-transform` goes from `uppercase` to `none`, the text colour goes from `--cyan` to `--text`, the border from `--blue-edge` to `--border`, and the count box stays `--blue-dim`/`--cyan`, matching the old 7:01 screenshot. The toggle stays the last child of `.actions-row`, with CLS 0, no change to the status buttons' x positions, and a working dropdown.

Belief this fork changes (forks only): n/a. This is a follow-up `change`, and the parent's restyle was the user-rejected variable.

## Metric

- **name** — the toggle's computed style: text-transform, color, border-color, background, border-radius, font-size and padding; the count badge's bg, border, colour, padding and radius; the chevron colour; the hover bg and border. The toggle's parent and last-child position. Line count of the actions row at 1440, 900 and 800, overflow (scrollWidth > clientWidth), label ellipsis plus `title` text, status-button x shift when the toggle appears, CLS, dropdown open/select, and no style change on list rows, the Hide button, the banner pill or tags.
- **baseline**
  - current (parent): text-transform uppercase, color `--cyan`, border `--blue-edge`, background transparent, font 10px, height 24 px (36 px at ≤900).
  - old (Pi `backup-pre-banner-overlay-2026-12-07/dashboard/static/portal.css`): text-transform none, color `--text`, border 1px `--border`, background `--bg`, radius `--radius-md`, 12px, padding 4px 10px 4px 4px; count `--blue-dim`/`--blue-edge`/`--cyan`, padding 3px 6px, min-width 22px; chevron `--text-mute`; hover border `--blue-edge`, background `--blue-dim`.
- **target**
  - every listed computed property equals the old rules in dark and light at 1440, 900 and 800;
  - the toggle is the last child of `.actions-row`;
  - one line at 1440 and a clean wrap at 900/800 with overflow 0;
  - a long name ellipsizes and its title holds the full text;
  - status-button x shift 0; CLS 0; dropdown opens and selects;
  - computed styles on list rows, the Hide button, the pill and tags are identical before and after;
  - checked with 1 role, 9 roles and a long name.
- **guardrail**
  - no new JS/pytest failures (the 4 known suites may stay failing);
  - never submit; fixture `jobs.db` plus a dummy `@example.test` account in `/tmp` only;
  - list_search.js untouched;
  - deploy only the changed files with a sha256 match, no restart.
- **repeat** — `.venv/bin/python3 /tmp/portal-roles/build_roles.py && .venv/bin/python3 /tmp/portal-roles/measure_roles.py <before|after>`; `node dashboard/test_portal_extras.js`.

## Change

- `portal.js` `sameCompanyParts`: the toggle is `class="portal-roles-toggle"` (the `act` class is gone; that class brought the uppercase blue `.act` look from omnidex-shell.css) and gains `title="<N other roles at company>"` (same text as `aria-label`).
- `portal.css`: `#dossier .portal-roles-toggle`, `:hover`, `.portal-roles-count` and `.portal-roles-chevron` are back to the pre-banner-overlay rules, verbatim from the Pi backup `backup-pre-banner-overlay-2026-12-07/dashboard/static/portal.css` (the CSS is untracked in git). The only additions to the old rules:
  - `min-width: 0` on the toggle and the label, plus `max-width: 40ch` on the label, so long names ellipsize inside the pill;
  - the restyle's `.actions-row .portal-roles-toggle` block and the 10px/14px-tall badge are removed.
- Kept for placement: the toggle as the last item of `.actions-row`, `#dossier .portal-roles { margin-top: 0 }`, and the ≤900 `.status-seg { flex: 0 1 auto }`.
- `portal.html` stamps add `rl=other-roles-look-1` (portal.css and portal.js). `test_portal_extras.js` now asserts no `act` class on the toggle, the neutral toggle rule and the muted chevron.

## Evidence

Verdict: pass. All 276 assertion groups pass. The toggle goes from uppercase / `--cyan` / `--blue-edge` / transparent / 10px to none / `--text` / `--border` / `--bg` / 12px, in all 6 width-theme combinations × the 1-role, 9-role and long-name cases. The badge is the blue box again (`--blue-dim`/`--blue-edge`/`--cyan`, padding 3px 6px). The chevron is `--text-mute`. The toggle stays last, centred (dy 0), on one line at 1440/900/800, with no overflow. The long name ellipsizes and its title holds the full text. Status buttons x 0 shift; CLS 0; the dropdown opens and picks; unrelated styles are identical. Guardrail: held.

## Results (immutable)

Fixture: `/tmp/portal-roles/build_roles.py` (BASE_REV 774700, dummy `roles1@example.test`, adds "Nine Roles Fixture" ×10 and a long-name company ×10, plus the existing five9 ×2). Server: `portal_standalone.py --port 8796`. Harness: `/tmp/portal-roles/measure_roles.py before|after` (headless Chrome), with assertions in `/tmp/portal-roles/assert.txt`.

**Before (parent look)**, at every width and theme:
- `text-transform: uppercase`, 10px, padding 4px 10px 4px 4px;
- dark: color rgb(59,158,255) = `--cyan`, border rgb(26,53,80) = `--blue-edge`, bg transparent;
- light: color rgb(9,78,214), border rgb(30,102,245);
- badge padding 0 4px; chevron = `--cyan`; height 24 px (36 px at ≤900); no `title`.

**After**, in every width/theme/case (1440/900/800 × dark/light × one/nine/long):

| property | dark | light |
|---|---|---|
| text-transform | none | none |
| color (= `--text`) | rgb(210,214,220) | rgb(15,23,42) |
| border 1px solid (= `--border`) | rgb(34,34,34) | rgb(216,225,236) |
| background (= `--bg`) | rgb(0,0,0) | rgb(248,250,252) |
| radius / font / padding / gap | `--radius-md` 8px / 12px / 4px 10px 4px 4px / 8px | same |
| badge bg / border / colour | `--blue-dim` rgba(59,158,255,.1) / `--blue-edge` / `--cyan` | rgba(30,102,245,.14) / `--blue-edge` / rgb(9,78,214) |
| badge padding / min-width / radius | 3px 6px / 22px / `--radius-sm` | same |
| chevron (= `--text-mute`) | rgb(82,88,96) | rgb(100,116,139) |
| hover bg / border / text | `--blue-dim` / `--blue-edge` / `--text` | same vars |

- Toggle height 32.4 px. Actions row height: 1440 26 → 32.4 px (accepted: the old look is taller); ≤900 36 → 36 px. The toggle is vertically centred on the status buttons (dy 0, row `align-items: center`).
- Toggle is the last child of `.actions-row`, inside the row, without the `act` class. Row lines: 1 at 1440/900/800, overflow false. At 600 and 420 the toggle wraps to a second line, still inside the row, ellipsized, with overflow false.
- Counts: five9 badge "1" with title "1 other role at five9 fixture"; Nine badge "9"; long badge "9", label ellipsized, title = "9 other roles at True Talent Solutions Global Recruitment and Staffing Partners International (Fixture)". No other roles (job-kitchen): no toggle.
- Status-button x: 1440 [484.3, 599.8]; ≤900 [136.3, 251.8]. Identical with the toggle, without it, and before/after. CLS after select = 0 in every case.
- Dropdown (9-roles company): aria-expanded true, 9 table rows, chevron rotated, open CLS 0, buttons unmoved; clicking the first table row selects that job.
- Unrelated computed styles are identical before and after (list row, `.ttl`, `.co`, row `.tag`, `#ux-banner`, banner `.ux-btn`, banner ×, `.status-btn`, other `.act`, detail `.tag`; 11 properties each, 6 width/theme combos).
- One harness assertion compared `textContent` "1other role…" (the badge and label spans are adjacent). It was rechecked from the badge text and title instead: ok in all 6 combos.

Screenshots in `/tmp/portal-roles/`:
- `before-<w>_<theme>-{one,nine,long,none,nine-hover,nine-open}.png`
- `after-…` (same names), plus `after-{600,420}_dark-long.png`
- `old-yogesh-0701.png`
- side-by-side `compare-<w>_<theme>-{one,nine,long,nine-open}.png` (before / after / old). The after look matches the old 7:01 screenshot: normal case, neutral pill, blue count box, grey chevron.

**Suites:**
- `node --check static/portal.js` ok.
- `test_portal_extras.js` ok; `test_filter_drawer.js` pass 32; `test_jobs_map.js` 80 checks; `test_list_search.js` pass 51 (run only, untouched).
- Known failures unchanged: `test_jobs_paging` (hideClearanceFilter), `test_list_seen_label` / `test_list_tag_dedupe` (jobShowsUnresolvedUrlBadge), `test_source_filter_catalog` (document.createElement).
- Portal pytest 70 passed.

**Deploy:**
- Pi pre-hashes matched the pill-close baselines: portal.js 6641e0a8…, portal.css a041c994…, portal.html 25f5bbf9….
- Backup `/home/yoges/job-hunter-staging/backup-pre-other-roles-look-2026-12-07/dashboard/static/` holds those 3 files.
- scp'd 3 files; sha256 matches on Mac and Pi:
  - portal.js `de7c04e54839207910539e1b733961d737891c0ab7782d8ae5cb29c75a7ce0ca`
  - portal.css `110f24af30ff347eca44cdd7cc6c9e9c4ffdc74d5c7baa52939b8f8a51c7fa81`
  - portal.html `950ef954e07b57047b078fb2be9ebbe026334e3553ec11b2384be4aa2e540352`
- Checks: `/portal` 200 with 2× `rl=other-roles-look-1`; `/api/u/auth/me` 401 without a cookie; `/api/stats` 200 on loopback; the served portal.js has the toggle without `act`; system-health integrity_ok True; service active (no restart); Tailscale `/portal` 200 from the Mac.

**Cleanup:** fixture server stopped. Trashed `data/portal_catalog_snap/r774701-*` and `r42-*` (made during this run) and `data/jd_work_mode_cache.json` (301 fixture `job-*` keys).

## Addendum
