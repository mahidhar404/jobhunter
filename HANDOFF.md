# JobHunter Autofill Handoff

**As of:** 2026-09-24 (America/New_York)  
**Branch for this note:** `cursor/generac-school-chip-8145`  
**Crew halt:** Yogesh ordered stop on 2026-09-23 (~3:21am ET): commit/push only, no new cycles, gates, watches, or Straw Hats work until he restarts.

This file is the single pickup document for someone continuing autofill. It is about *what we learned and decided*, not a dump of every commit.

---

## Hard rules (never violate)

1. **Dummy-only identity** — invent consistent dummy values when a field has no known answer. Perfect fill completion beats perfect real data; real info can be fixed later.
2. **Never solve CAPTCHA.** Pause / abort instead.
3. **Never click final Submit.** Success = land on Self Identify / Review with Submit *visible*, then stop.
4. **Headed fills run only on Luffy’s computer (the box)** — not on Mac. Mac may hold code/artifacts.
5. **Visual truth wins** — what the headed browser / screenshot shows after each fill or advance is ground truth. Report flags (`ready_for_review`, leftovers) are secondary.
6. **All ATS + unknown career pages** are in scope long-term, not Workday-only.

---

## Product goal

Make JobHunter’s fastfill path reliably complete multi-page application wizards (Workday first, then Greenhouse / Lever / Ashby / iCIMS / generic DOM) with:

- Heuristics for **stable, cheap patterns**
- **DeepSeek / flash leftovers** for the long tail (do *not* overfit Generac-only selector tips forever)
- Train / holdout-test / validate splits like ML so tip thrash does not fake generalization

Needle 3 was tried earlier and was **not** good enough to drive forms — keep the existing hybrid heuristics + sparse DeepSeek stack; do not integrate Needle/Jev/Qwen unless a fixture clearly beats the label matcher.

---

## Locked Workday eval split (2026-09-21)

Path in tree: `skyvern_runtime/eval_sets/workday_train_test_validate_20260921.md`

### TRAIN (fix loop only — 5)

1. **Generac** — Data Science Analyst  
2. **Adobe** — Applied AI Engineer  
3. **BJ’s Wholesale Club** — SR Data Scientist  
4. **Cisco** — AI Application Security Engineer  
5. **Alignment Health** — Data Scientist - HOS Analytics  

### TEST (holdout — 3; forbidden while fixing TRAIN)

Danaher, Intel, National Indemnity (NICO)

### VALIDATE (final check after TEST freeze — 3)

Prudential, AES, Agilent

There is also a multi-ATS / non-ATS matrix note: `multi_ats_nonats_train_test_validate_20260921.md`.

---

## Architecture that stuck

### Fill stack

- Primary path: `scripts/fastfill/` (`fast_fill.py`, Workday selectors, fill contract, leftover miss scan, reliability gate)
- **PageAuthority** — refuse advancing while Errors Found / required empties are live; emit leftovers; ignore *ghost* Work Experience rows (orphan aids that look required but are not real panels)
- **Verify-after-write** — re-read live `.value`; kill “false verified” when paint/DOM shows text but React state did not commit
- **Invent-dummy** for incomplete WE / education / required text when empty
- Flash / DeepSeek only on leftover reclaim after heuristics miss (including catalog fields wrongly marked deterministic — School was an example)

### Crew roles (Straw Hats)

| Agent | Owns |
|-------|------|
| Luffy | Captain: parallel lanes, stuck playbook, visual watch on box |
| Brook | Engine: tips, gates, flight recorder, fill cycle |
| Robin | Verify: honest verdicts from screenshots / flight.log |
| Nami | Cases: TRAIN URLs / chain order |
| Zoro | Ops: Windows app stack (poll stays ON as standing order) |
| Sanji | Support: dummy prep / host health when asked |

### Stuck playbook (Yogesh 2026-09-23)

When autofill is stuck: **research → crew brainstorm (hypotheses + smallest experiment) → DOM/visual autopsy → one tip → re-gate**. Not serial tip thrash.

---

## What worked (keep)

### Contact / How Heard (Generac)

- Any available How-Heard option is OK (LinkedIn not required).
- Chip must **commit**; listbox/portal must **close** or Contact Next stays blocked (`listbox_still_open`).
- Settle races matter — fill then wait for chip to stick before advancing.

### School (Generac)

- Type-filter catalog aliases, then commit via trusted checkbox / prompt option click — not ArrowDown thrash.
- Do **not** treat filter text as a committed chip.
- If School is marked `deterministic_catalog` and heuristics miss, **escalate to DeepSeek** before hard STOP.

### Field of Study (FoS)

- Type-filter then pick invent chip (checkbox), not scroll thrash.

### Dates (Work Experience / Education)

- Month → Tab → year → blur; native setter if spin still empty.
- Incomplete date after “OK” commits was a recurring liar — gate on chrome readback of From/To pairs, not fill-claim alone.
- “Currently work here” / month-year pair hardening landed across Cycles 7–9 era tips.

### Empty / ghost Work Experience panels

- Trailing empty WE rows raise Errors Found and block Next.
- Prefer fill-all invent-dummy; remove empty trailing rows *before* PageAuthority / contract advance when they are stubs.
- Ghost WE aids (high index / outside live row set) must be ignored in leftovers and scorecards.

### Honesty / false FAIL

- Template tokens like `{{PHONE}}` / `{{EMAIL}}` caused honesty false-FAIL — strip/resolve templates before judging.

### Generac visual success (counted once)

One Generac headed run reached the final **Self Identify / Submit** page with Submit visible and **not** clicked. Yogesh counted that as success even when report `ready_for_review` was false. Generac was then **held** while Adobe became the live TRAIN blocker.

### Research consensus (2026-09-22 report)

Reliable autofill = typed classification + a11y targeting + verify-after-write + wizard state machine + LLM only on residuals. Prefer that over full open-web computer-use agents as the primary loop. Report lives under eval_sets (`autofill_research_20260922.md`).

---

## What failed or stayed open

### Adobe Cycle 16 stall (latest live blocker)

**Run:** `adobe_wd_20260923T0709Z` on tip that became PR #47 (“Cycle 16: emit Experience proof keys…”).

**Visual:** Contact cleared. Experience showed Job Title / Company / From–To painted. Errors Found still required Job Title + Company. No Self Identify.

**Flight:** `date_chrome_readback=ok` (dates worked). `banner_repair_filled=skipped` (title/company invent never ran). STOP `stuck_on_same_page`.

**Root cause:** Experience pre-Next re-commit of Title/Company only ran inside `if we_banner` (Errors Found already present). First commit ran **before** Next with no banner → skipped → Next raised Adobe validation on painted-but-uncommitted React state → no second invent that clears the banner.

**Planned smallest fix (Cycle 17 — cancelled under halt):** On Experience, **always** clear→type→Tab/blur Title + Company before Next (not only when banner is up). After Next, if Errors Found still names those fields, invent once and re-scan. Proof: `banner_repair_filled` status `ran` or `banner_cleared`. Never skip solely because banner was absent pre-Next.

Cycle 17 cloud was cancelled mid-run; a Brook relaunch was also cancelled. **No Cycle 17 tip landed.**

### Generac late FAIL still on disk

`generac_pa_20260923T0404Z` FAILED with Experience Errors Found (Job Title, Company, Location, From, To, Role Description) and empty-WE noop behavior — kept as historical state after halt. Do not treat as “current live gate”; no live gate has run since halt.

### TRAIN chain not finished

After Generac hold: Adobe (blocked) → BJ’s → Cisco → Alignment Health. TEST/VALIDATE untouched. Greenhouse / Lever / Ashby / Rockco / TekSynap (iCIMS) had partial tip work earlier; none reliably hit final Submit page under the visual success bar.

### Tip thrash tax

Many stacked PRs (Cycles ~5–16, plus School/How-Heard/FoS/dates/PageAuthority) fixed one symptom at a time. Yogesh pushed back: heuristics for stable patterns only; DeepSeek for leftovers; do not forever overfit Generac selectors.

---

## Cycle 16 tip (substance)

**Intent:** When Adobe/Generac stop on Experience Errors Found, always emit proof keys (`date_chrome_readback`, `banner_repair_filled`, etc.) and broaden Experience detection beyond automation-ids only (label / name / aria-label / heading — Adobe often fills via those).

**Also:** Banner-named title/company clear→retype→blur; empty From/To through month/year path; contract advance must refuse a live Errors Found banner even if date chrome is missing/skipped.

**Outcome on Adobe:** Proof keys worked for dates; title/company invent still skipped because of the `we_banner` gate — which is exactly what Cycle 17 was meant to fix.

Related autopsy (box artifact): `skyvern_runtime/real_job_results/adobe_wd_20260923T0709Z/CYCLE16_AUTOPSY.md`  
Open tip PR at halt time: GitHub PR **#47** (Cycle 16), stacked on Cycle 15 branch — **not merged to main**.

---

## Decisions already locked

| Decision | Why |
|----------|-----|
| Invent-dummy OK | Completion first |
| Visual final page = success | Report flags lied |
| Hold Generac after one visual Self Identify | Move TRAIN chain; avoid re-thrash |
| Holdout TEST/VALIDATE forbidden during TRAIN fixes | Honest generalization |
| DeepSeek on heuristic miss including catalog | School false “deterministic” trap |
| No Needle integration | Fixture did not beat label matcher |
| Poll stays ON (Zoro) under crew halt | Standing ops order; fill work stopped |

---

## What’s left open (when Yogesh restarts)

1. **Land Cycle 17** (always re-commit Title/Company on Experience before Next) and sole Adobe headed re-gate to Self Identify / Submit visible, not clicked.
2. Continue TRAIN: BJ’s → Cisco → Alignment Health with the same visual bar.
3. Freeze TRAIN; run TEST holdout; then VALIDATE.
4. Multi-ATS train after Workday TRAIN is honest.
5. Keep PageAuthority + ghost-WE filters; prefer invent-fill over delete unless delete is proven safe.
6. Prefer one smallest experiment per stuck autopsy over stacking tip PRs.

---

## Where things live

- **Code / tips:** GitHub `botman5/job-hunter`, many draft tip branches / PRs (#21–#47 era). This handoff branch holds School-chip era tip + local learning/gate state commits; Cycle 16 tip is on the PR #47 stack.
- **Eval notes:** `skyvern_runtime/eval_sets/`
- **Gate OUT folders:** `skyvern_runtime/real_job_results/<run_id>/` (report, flight.log, steps/*.png)
- **Status routines:** ABC / A/B/C ~30m quiet monitors while halted — they stay silent when nothing changed.

---

## One-sentence state

**Autofill is dummy-only, visual-success based, Workday TRAIN-led; Generac once reached final Self Identify; Adobe (and later Generac re-gates) still die on Experience Errors Found because Title/Company paint without React commit before Next; Cycle 17 to force that commit was cancelled under stop — restart there.**
