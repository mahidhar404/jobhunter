# JobHunter Autofill Handoff

> **Prod ops (Nov 2026):** [`PROJECT_STATE.md`](PROJECT_STATE.md) — Orange Pi is production (`https://orangepizero3w.tail393012.ts.net`).  
> **Windows OmniDex stays OFF** — do not start `JobHunterNativeStart`, `:8787`, or `spiderman` Serve.  
> **PartyRock** and **LinkedIn apply-URL resolve** need a human signed-in desktop Chrome (`:18800` / `:18801`) — not on the Pi.  
> This file is **autofill lessons only** (Sep 2026); it is not the live ops handoff.  
> Never submit applications; never solve CAPTCHA.

**As of:** 2026-09-24 (America/New_York)  
**Branch for this note:** `Autofill-Grokking`  
**Branch history:** `cursor/generac-school-chip-8145` was renamed/deleted. This file lives on `Autofill-Grokking`.  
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

1. **Generac** — Data Science Analyst — **HELD** after one counted visual Self Identify (see below). Not the live blocker.
2. **Adobe** — Applied AI Engineer — **live TRAIN blocker.** Reqs **R168901** (backup **R171549**).
3. **BJ’s Wholesale Club** — SR Data Scientist — req **r255947**. URL-hot only; Cases has not done a DOM autopsy.
4. **Cisco** — AI Application Security Engineer — req **2024999**.
5. **Alignment Health** — Data Scientist - HOS Analytics — req **R2480**.

**Nami chain:** Adobe → BJ’s → Cisco → Alignment Health, and only after Adobe clears the visual bar. **Re-GET** the live URL before any reopen. TEST and VALIDATE stay sealed during TRAIN fixes.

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

Each lane owns one job. The never-break column is the rule that lane does not trade away for a faster tip.

| Agent | Owns | Never breaks |
|-------|------|----------------|
| Luffy | Captain: parallel lanes, stuck playbook, visual watch on the box | Headed fills only on Luffy’s computer. Under halt: no new cycles, gates, or tips. |
| Brook | Engine: tips, gates, flight recorder, fill cycle | Page detect matches the fill path. Always emit `date_chrome_readback` and `banner_repair_filled`. A live Errors Found banner refuses advance even when date chrome is missing or skipped. Painted text is not a commit. Dates go month → Tab → year. Trust Robin’s eye and Errors Found over `phase_c`. |
| Robin | Verify: honest verdicts from screenshots / flight.log | Visual page is the pass bar. Score each field `FILLED_ON_SCREEN`, `EMPTY_ON_SCREEN`, or `FALSE_VERIFIED`. A dates-only WIN is still an OUT FAIL. `banner_repair_filled=skipped` is not invent-done. |
| Nami | Cases: live TRAIN URLs and chain order | Re-GET before reopen. TEST/VALIDATE stay sealed. BJ’s stays URL-hot until Cases does a DOM autopsy. Chain does not move until Adobe clears the visual bar. |
| Zoro | Ops: Windows app stack. Poll stays ON (standing order, including under halt). | One `:8787`. Never wipe PartyRock or CDP. Prefer a web+worker recycle. Dual-start smell is observe-only while STOP is in force. |
| Sanji | Support: host-health reports and dummy prep when asked | Sanji reports; Zoro recycles. Leave CDP `:18800` up on recycle. Support stays idle for this Adobe sprint. |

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
- Proof key for that readback is `date_chrome_readback`. `ok` means the date pair committed. It does not clear Title or Company.

### Empty / ghost Work Experience panels

- Trailing empty WE rows raise Errors Found and block Next.
- Prefer fill-all invent-dummy; remove empty trailing rows *before* PageAuthority / contract advance when they are stubs.
- Ghost WE aids (high index / outside live row set) must be ignored in leftovers and scorecards.
- On Adobe, `empty_we` with N≥2 often returns `targets=0` because only `workExperience-1` is live. That delete path did not clean Experience.

### Honesty / false FAIL

- Template tokens like `{{PHONE}}` / `{{EMAIL}}` caused honesty false-FAIL — strip/resolve templates before judging.

### Generac visual success (counted once, then HELD)

One Generac headed run reached the final **Self Identify / Submit** page with Submit visible and **not** clicked. Yogesh counted that as success even when report `ready_for_review` was false. Generac was then **held**. Adobe is the live TRAIN blocker.

`generac_pa_20260923T0404Z` remains a historical FAIL (Experience Errors Found: Job Title, Company, Location, From, To, Role Description; empty-WE noop). It is not the current live gate. No live gate has run since the halt.

### Research consensus (2026-09-22 report)

Reliable autofill = typed classification + a11y targeting + verify-after-write + wizard state machine + LLM only on residuals. Prefer that over full open-web computer-use agents as the primary loop. Report lives under eval_sets (`autofill_research_20260922.md`).

---

## Adobe is the live blocker

Generac is held. The fix loop is Adobe Experience: Title and Company paint, React does not commit, Errors Found stays red, and the run never reaches Self Identify.

Robin’s pass bar is visual. A field is `FILLED_ON_SCREEN`, `EMPTY_ON_SCREEN`, or `FALSE_VERIFIED` (paint or flight says filled; the screen value is empty, or Errors Found still names it). Self Identify / Review with Submit visible and not clicked is the only OUT pass.

Keep each cycle’s tip and OUT distinct. Cycle 17 has no OUT yet.

| Cycle | Tip | Adobe OUT | Verdict |
|-------|-----|-----------|---------|
| 14 | `76fe2de` | `0511Z` | Prior tip. Errors Found on Job Title / Company / From / To, single WE row, so N≥2 delete saw `targets=0`. |
| 15 | `8dddb88` | `0632Z` | Date-chrome and banner-repair tip. From/To scored **FALSE_VERIFIED** (empty on screen). |
| 16 | `0f10106` (PR **#47**) | `0709Z` | Dates **WIN only** (`date_chrome_readback=ok`). OUT is **FAIL**. |
| 17 | none | — | Always-recommit drafted, never shipped, no tip SHA. This is the next invent. |

### Cycle 16 OUT `adobe_wd_20260923T0709Z` (tip `0f10106`, PR #47)

**Visual:** Contact cleared. Experience showed Job Title / Company / From–To painted. Errors Found still required Job Title and Company and was still red. No Self Identify. No Submit.

**Flight:** `date_chrome_readback=ok`. `banner_repair_filled=skipped`. STOP `stuck_on_same_page`.

**Robin:** Title and Company are **FALSE_VERIFIED**. The date WIN is real and it is the only WIN. The OUT is FAIL. This is not a soft win.

**Why the invent skipped:** Experience pre-Next re-commit of Title/Company ran only inside `if we_banner` (Errors Found already present). The first paint happened before Next, with no banner, so repair skipped. Next then raised Adobe validation on painted-but-uncommitted React state. Nothing ran a second invent.

`banner_repair_filled=skipped` means the invent did not run. A proof key that merely exists is not a pass. The bar is Errors Found gone on screen, or `banner_repair_filled.status=ran` with the labels it repaired.

Cycle 16 still did its narrower job: when Adobe/Generac stop on Experience Errors Found, always emit `date_chrome_readback` and `banner_repair_filled`, and detect Experience by label / name / aria-label / heading as well as automation-id (Adobe often fills via the label path). Page detect has to match that fill path — the Cycle 15 hook returned before writing those keys when the automation-id probe missed. Banner-named title/company still clear → retype → blur when the banner is already up. Empty From/To still go through month → Tab → year. Contract advance refuses a live Errors Found banner even if date chrome is missing or skipped; banner refuse does not require `date_chrome_readback`.

Related autopsy (box artifact): `skyvern_runtime/real_job_results/adobe_wd_20260923T0709Z/CYCLE16_AUTOPSY.md`  
PR **#47** was the open Cycle 16 tip at halt, stacked on the Cycle 15 branch, **not merged to main**.

Trust the screenshot and the red Errors Found banner over `phase_c` and fill-claim. That is what separated the `0632Z` empty From/To (FALSE_VERIFIED) from the `0709Z` date readback (`date_chrome_readback=ok`) with Title/Company still FALSE_VERIFIED.

### Next invent: Cycle 17 (WE-1), then the second shell

**Cycle 17** (drafted, cancelled under halt, never shipped, no tip SHA): on Experience, **always** clear → type → Tab/blur Title and Company before Next and before STOP, not only when `we_banner` is set. After Next, if Errors Found still names those fields, invent once and re-scan. Same proof bar: Errors Found gone on screen, or `banner_repair_filled.status=ran` with labels.

That always-recommit is **WE-1**. It is the invent to ship when Yogesh restarts.

**WE-2** is the follow-up, not the next tip. The Errors Found quartet on the second Work Experience shell (flight ×2) waits until WE-1 has landed. Do not tip-thrash the second shell first. Brook’s `empty_we` N≥2 path often seeing `targets=0` on Adobe is the same warning: a second-shell delete is not a substitute for committing Title and Company on the live row.

Greenhouse / Lever / Ashby / Rockco / TekSynap (iCIMS) had partial tip work earlier; none of them reliably hit the final Submit page under the visual bar. Cycles ~5–16, plus School / How-Heard / FoS / dates / PageAuthority, fixed one symptom at a time. Heuristics stay on stable patterns; DeepSeek stays on leftovers.

---

## Ops and support (standing, not this sprint’s tip)

### Zoro

- Poll stays **ON** under the crew halt.
- Prod is a single dashboard on `:8787`. Windows tree: `C:\Users\yoges\job-hunter`. Tailscale host `spiderman`, `yoges@100.105.181.12`.
- Never wipe PartyRock or its CDP. Prefer a web+worker recycle over a wider kill.
- PR **#18** is the RAM-recycle ship.
- A dual-start smell during STOP is observe-only.
- Headed fills stay on Luffy’s computer.

### Sanji

- Host RAM sat near **8GB** with `:8787` up and near **6.2GB** after a web-only recycle. Sanji reports the number; Zoro does the recycle.
- PartyRock keep-warm: paste/Play about **2.8s**, post-tex about **20s**. Leave CDP `:18800` up when recycling the app stack.
- Support is idle for this Adobe sprint.

---

## Decisions already locked

| Decision | Why |
|----------|-----|
| Invent-dummy OK | Completion first |
| Visual final page = success | Report flags lied; Robin scores the screen |
| Hold Generac after one visual Self Identify | Adobe is the live TRAIN blocker |
| `76fe2de`/`0511Z`, `8dddb88`/`0632Z`, and `0f10106`/`0709Z` are three OUTs | Collapsing them hides a date FALSE_VERIFIED and a later date WIN |
| `date_chrome_readback=ok` is dates only | Title/Company still need `banner_repair_filled.status=ran` or a clear Errors Found banner |
| Holdout TEST/VALIDATE forbidden during TRAIN fixes | Honest generalization |
| DeepSeek on heuristic miss including catalog | School false “deterministic” trap |
| No Needle integration | Fixture did not beat label matcher |
| WE-1 always-recommit before any WE-2 tip | Second shell is follow-up, not the restart invent |
| Poll stays ON (Zoro) under crew halt | Standing ops order; fill work stopped |

---

## What’s left open (when Yogesh restarts)

1. **Ship Cycle 17** — always re-commit Title/Company on Experience before Next/STOP (not only inside `we_banner`). No tip SHA exists yet. Then one Adobe headed re-gate. Pass = Errors Found gone on screen, or `banner_repair_filled.status=ran` with labels, and Self Identify / Submit visible, not clicked. `date_chrome_readback=ok` alone does not pass.
2. **Only after that lands:** WE-2, the second Work Experience shell and its Errors Found quartet. Do not open that tip first.
3. After Adobe clears the visual bar, continue TRAIN: BJ’s (`r255947`, re-GET, URL-hot) → Cisco (`2024999`) → Alignment Health (`R2480`).
4. Freeze TRAIN; run TEST holdout; then VALIDATE.
5. Multi-ATS train after Workday TRAIN is honest.
6. Keep PageAuthority + ghost-WE filters; prefer invent-fill over delete unless delete is proven safe. On Adobe, N≥2 empty-WE delete often has nothing to delete.
7. Prefer one smallest experiment per stuck autopsy over stacking tip PRs.

---

## Where things live

- **This note:** branch `Autofill-Grokking` on GitHub `botman5/job-hunter`. The old school-chip branch `cursor/generac-school-chip-8145` was renamed/deleted.
- **Code / tips:** School-chip era tips plus learning/gate state are in this branch’s history. Cycle 14 tip `76fe2de`, Cycle 15 tip `8dddb88`, Cycle 16 tip `0f10106` (PR **#47**, not merged to main). Cycle 17 has no SHA. Other draft tip PRs sit in the #21–#47 era.
- **Eval notes:** `skyvern_runtime/eval_sets/`
- **Gate OUT folders:** `skyvern_runtime/real_job_results/<run_id>/` (report, flight.log, steps/*.png). Adobe Cycle 16 autopsy: `skyvern_runtime/real_job_results/adobe_wd_20260923T0709Z/CYCLE16_AUTOPSY.md`.
- **Status routines:** ABC / A/B/C ~30m quiet monitors while halted — they stay silent when nothing changed.

---

## One-sentence state

**Autofill is dummy-only and visual-success based on the Workday TRAIN chain; Generac had one counted Self Identify and is HELD; Adobe is the live blocker and still FAILs on painted-not-committed Title/Company; restart at Cycle 17 always-recommit.**
