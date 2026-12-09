# PartyRock & resume template fixtures (offline)

Dummy-only assets for unit tests and operator docs. **No real applicant PII.** Do not use these files in headed fill or live tailor unless you are running Test Mode with fixture data.

**Live / integration / dashboard Start** always opens `Best-Resume-v1` from [`partyrock.json`](../../partyrock.json) (Test Mode ON and OFF). Local `*.html` fixtures only mock DOM shapes offline — never substitute a different PartyRock host in automation. Unit tests that mock HTTP/CDP may use `partyrock.example.test` when they do not claim to validate live PartyRock UI.

## PartyRock app UI

| File | Purpose |
|------|---------|
| [`partyrock_play_app.html`](partyrock_play_app.html) | Play App / Pause aria-only controls, cookie overlay, stale CDP tab, **Best Resume v1** Press card vs Template card, legacy Ultron final latex resume vs Latex template. Consumed by [`../test_tailor_resume_partyrock_ui.py`](../test_tailor_resume_partyrock_ui.py). |
| [`partyrock_latex_paragraphs.html`](partyrock_latex_paragraphs.html) | LaTeX emitted as `<p>` chunks (no `<code>`). Exercises `find_latex_code` / `_score_latex_candidate` in [`../tailor_resume.py`](../tailor_resume.py). |

## Resume LaTeX template (canonical skeleton)

| File | Purpose |
|------|---------|
| [`partyrock_perfect_resume.tex`](partyrock_perfect_resume.tex) | Offline reference for the FIXED TEMPLATE shape (packages, `\needspace`, job-entry layout). Placeholder content only. |
| [`PARTYROCK_ULTRON_LATEX_WIDGET.txt`](PARTYROCK_ULTRON_LATEX_WIDGET.txt) | Full Ultron widget prompt for the **final latex resume** step (paste into PartyRock to replace old instructions). Embeds the FIXED TEMPLATE and `% FILL:` regions. |
| [`PARTYROCK_LATEX_RULES.txt`](PARTYROCK_LATEX_RULES.txt) | Short operator note: which widget file to paste, square-bracket naming rules for Ultron. |

## Config and input

- URLs: repo root [`partyrock.json`](../../partyrock.json) via [`../partyrock_config.py`](../partyrock_config.py) (`partyrock_url`, `build_partyrock_input`).
- JD paste format tests: [`../test_tailor_resume_location.py`](../test_tailor_resume_location.py), [`../test_partyrock_config.py`](../test_partyrock_config.py).

## Running related tests (offline)

```bash
JOBHUNTER_TEST_PYTHON=.venv-win/Scripts/python.exe ./scripts/run_critical_tests.sh
./scripts/run_thorough_tests.sh
```

Live signed-in PartyRock on `ChromePartyRock` (`:18800`) stays manual. See [`PROJECT_STATE.md`](../../PROJECT_STATE.md) section 6 and [`TOOLS.md`](../../TOOLS.md).
