"""No-Chrome unit tests for Workday Review detection / multipage_incomplete.

FAIL patterns covered (dummy/report metadata only, fake pages, never a browser):
  * battle_fill FAIL: DOM at Review (``reached_review``) but the report kept
    ``workday_current_step=experience`` + ``blocker=multipage_incomplete``.
  * Real progress text ``completed step N of M <label> current step M of M
    Review`` read as unfinished (substring matching saw the completed names).
  * Review heading wording variants ("Review and Submit") never detected.
  * Review wait: 0 ms budget, junk env, bool-stub probes.
"""
from __future__ import annotations

import asyncio
import sys

sys.path.insert(0, "scripts/fastfill")

import fast_fill as F  # noqa: E402
import page_progress as P  # noqa: E402
from exp_workday_selectors import detect_workday_current_step  # noqa: E402

REAL_REVIEW_BAR = (
    "completed step 1 of 7 My Information completed step 2 of 7 My Experience "
    "completed step 3 of 7 Application Questions completed step 4 of 7 "
    "Voluntary Disclosures completed step 5 of 7 Self Identify "
    "completed step 6 of 7 Autofill current step 7 of 7 Review"
)
REAL_MID_BAR = (
    "completed step 1 of 7 My Information current step 2 of 7 My Experience "
    "step 3 of 7 Application Questions step 4 of 7 Voluntary Disclosures"
)


# --- progress parsing -------------------------------------------------------


def test_parse_wizard_progress_statuses_and_labels() -> None:
    items = P.parse_wizard_progress(REAL_MID_BAR)
    assert [i["status"] for i in items] == ["completed", "current", "", ""]
    assert items[1] == {
        "status": "current",
        "index": 2,
        "total": 7,
        "label": "My Experience",
    }
    assert P.parse_wizard_progress("") == []
    assert P.parse_wizard_progress("no steps here") == []


def test_current_wizard_step_ignores_completed_and_bare() -> None:
    assert P.current_wizard_step("completed step 2 of 6 My Information") is None
    assert P.current_wizard_step("step 6 of 6 Review") is None
    cur = P.current_wizard_step(REAL_MID_BAR)
    assert cur and cur["label"] == "My Experience"


def test_progress_on_last_step_units() -> None:
    assert P.progress_on_last_step(REAL_REVIEW_BAR) is True
    assert P.progress_on_last_step("Current Step 6 Of 6 Review") is True
    assert P.progress_on_last_step(REAL_MID_BAR) is False
    assert P.progress_on_last_step("current step 5 of 6 Voluntary Disclosures") is False
    assert P.progress_on_last_step("completed step 6 of 6 Review") is False
    assert P.progress_on_last_step("current step 1 of 1 Review") is False  # N>=2
    assert P.progress_on_last_step("") is False


def test_unfinished_after_current_real_format() -> None:
    # Was True: "self identify" mentioned + "review" pending → false multipage.
    assert P.workday_progress_unfinished_after_current(REAL_REVIEW_BAR) is False
    assert P.workday_progress_unfinished_after_current(REAL_MID_BAR) is True


def test_unfinished_after_current_legacy_format_unchanged() -> None:
    legacy = (
        "Autofill completed My Information completed My Experience current "
        "Application Questions Voluntary Disclosures Self Identify Review"
    )
    assert P.workday_progress_unfinished_after_current(legacy) is True
    assert (
        P.workday_progress_unfinished_after_current(
            "Autofill My Information My Experience Review current"
        )
        is False
    )


# --- review heading / probe classifier -------------------------------------


def test_is_review_heading_variants() -> None:
    for ok in ("Review", " review ", "Review and Submit", "Review & Submit",
               "Review Your Application", "Review application"):
        assert P.is_review_heading(ok), ok
    for bad in ("", "Reviewer Notes", "Review your resume for typos",
                "Application Questions", "Preview"):
        assert not P.is_review_heading(bad), bad


def test_classify_workday_review_probe_states() -> None:
    on_last = "current step 7 of 7 Review"
    assert P.classify_workday_review_probe(["Review"], on_last) == "review"
    assert P.classify_workday_review_probe(["Review & Submit"], on_last) == "review"
    assert P.classify_workday_review_probe(["Review", "Errors Found"], on_last) == "errors"
    assert P.classify_workday_review_probe(
        ["Review"], "current step 5 of 7 Voluntary Disclosures step 7 of 7 Review"
    ) == "mid_wizard"
    assert P.classify_workday_review_probe(["Review"], "") == "mid_wizard"
    assert P.classify_workday_review_probe(["My Experience"], on_last) == "absent"
    assert P.classify_workday_review_probe(None, on_last) == "absent"
    assert P.classify_workday_review_probe([], "") == "absent"


# --- step detection ---------------------------------------------------------


def test_detect_current_step_from_real_progress_text() -> None:
    assert detect_workday_current_step({}, progress_text=REAL_REVIEW_BAR) == "review"
    assert detect_workday_current_step({}, progress_text=REAL_MID_BAR) == "experience"
    # Aero mislabel: only a completed step listed → not claimed as current.
    got = detect_workday_current_step(
        {}, progress_text="completed step 2 of 6 My Information"
    )
    assert got != "review"
    # Legacy text still maps as before.
    assert (
        detect_workday_current_step(
            {}, progress_text="My Experience current Application Questions"
        )
        == "experience"
    )


# --- stale multipage flags (battle_fill FAIL) --------------------------------


def _battle_fail_report() -> dict:
    return {
        "platform": "workday",
        "coverage_path": "workday_multipage",
        "verdict": "FAIL",
        "blocker": "multipage_incomplete",
        "verdict_reason": "multipage_incomplete_not_ready_for_review",
        "workday_current_step": "experience",
        "workday": {
            "verdict": "FAIL",
            "blocker": "multipage_incomplete",
            "current_step": "experience",
            "advanced": True,
        },
        "advanced": True,
        "hold_incomplete": True,
        "ready_claim_reason": "workday_wizard_incomplete",
    }


def test_battle_fail_stays_incomplete_without_live_confirmation() -> None:
    r = _battle_fail_report()
    assert P.workday_wizard_incomplete(r) is True
    assert P.retire_stale_multipage_flags(r) == []
    assert r["blocker"] == "multipage_incomplete"


def test_battle_fail_retired_when_review_confirmed() -> None:
    r = _battle_fail_report()
    r["workday_review_confirmed"] = True
    cleared = P.retire_stale_multipage_flags(r)
    assert "blocker:multipage_incomplete" in cleared
    assert "hold_incomplete" in cleared
    assert r["blocker"] is None
    assert r["hold_incomplete"] is False
    assert r["workday_current_step"] == "review"
    assert r["workday"]["current_step"] == "review"
    assert r["workday"]["blocker"] is None
    assert "verdict_reason" not in r
    assert P.workday_wizard_incomplete(r) is False


def test_review_confirmed_does_not_outvote_advance_footer() -> None:
    r = _battle_fail_report()
    r["workday_review_confirmed"] = True
    P.attach_footer_primary(r, kind="ADVANCE", label="Save and Continue")
    assert P.workday_wizard_incomplete(r) is True
    assert P.retire_stale_multipage_flags(r) == []
    assert r["blocker"] == "multipage_incomplete"


def test_retire_is_idempotent() -> None:
    r = _battle_fail_report()
    r["workday_review_confirmed"] = True
    P.retire_stale_multipage_flags(r)
    assert P.retire_stale_multipage_flags(r) == []


# --- review wait ------------------------------------------------------------


def test_resolve_review_wait_ms_precedence_and_clamp() -> None:
    assert P.resolve_review_wait_ms(None, env_value="") == P.REVIEW_WAIT_DEFAULT_MS
    assert P.resolve_review_wait_ms(None, env_value="2500") == 2500
    assert P.resolve_review_wait_ms(100, env_value="2500") == 100  # explicit wins
    assert P.resolve_review_wait_ms(0, env_value="2500") == 0  # zero is valid
    assert P.resolve_review_wait_ms(-5) == 0
    assert P.resolve_review_wait_ms(10**9) == P.REVIEW_WAIT_MAX_MS
    assert P.resolve_review_wait_ms("junk", env_value="1234") == 1234
    assert P.resolve_review_wait_ms(None, env_value="nope") == P.REVIEW_WAIT_DEFAULT_MS
    assert P.resolve_review_wait_ms(float("inf"), env_value="9") == 9


class _FactsPage:
    """evaluate() returns extracted DOM facts like the real probe."""

    def __init__(self, facts, *, ready_after: int = 1) -> None:
        self.facts = facts
        self.ready_after = ready_after
        self.probes = 0

    async def wait_for_load_state(self, state: str, *, timeout: int) -> None:
        return None

    async def evaluate(self, _script: str):
        self.probes += 1
        if isinstance(self.facts, Exception):
            raise self.facts
        if self.probes < self.ready_after:
            return {"headings": ["My Experience"], "text": "current step 2 of 7"}
        return self.facts


def _review_facts() -> dict:
    return {"headings": ["Review and Submit"], "text": REAL_REVIEW_BAR}


def test_review_state_from_facts_and_stubs() -> None:
    assert asyncio.run(F._wd_review_state(_FactsPage(_review_facts()))) == "review"
    assert asyncio.run(F._wd_review_state(_FactsPage(True))) == "review"
    assert asyncio.run(F._wd_review_state(_FactsPage(False))) == "absent"
    assert asyncio.run(F._wd_review_state(_FactsPage(None))) == "absent"
    assert asyncio.run(F._wd_review_state(_FactsPage(RuntimeError("boom")))) == "absent"
    err = {"headings": ["Review", "Errors Found"], "text": REAL_REVIEW_BAR}
    assert asyncio.run(F._wd_review_state(_FactsPage(err))) == "errors"
    assert asyncio.run(F._wd_on_review_page(_FactsPage(err))) is False


def test_review_wait_zero_budget_probes_once() -> None:
    page = _FactsPage(_review_facts())
    assert asyncio.run(F._wait_for_workday_review(page, timeout_ms=0, poll_ms=1)) is True
    assert page.probes == 1
    miss = _FactsPage(_review_facts(), ready_after=5)
    assert asyncio.run(F._wait_for_workday_review(miss, timeout_ms=0, poll_ms=1)) is False
    assert miss.probes == 1


def test_review_wait_polls_through_mid_wizard_transition() -> None:
    page = _FactsPage(_review_facts(), ready_after=4)
    assert asyncio.run(F._wait_for_workday_review(page, timeout_ms=500, poll_ms=1)) is True
    assert page.probes >= 4


def test_review_wait_env_default_budget(monkeypatch) -> None:
    monkeypatch.setenv("FASTFILL_WD_REVIEW_WAIT_MS", "0")
    miss = _FactsPage(_review_facts(), ready_after=99)
    assert asyncio.run(F._wait_for_workday_review(miss, poll_ms=1)) is False
    assert miss.probes == 1


# --- finalize integration (fake page) ---------------------------------------


class _ReviewFinalizePage:
    """Answers the review-state, body-text and footer-primary probes."""

    def __init__(self, footer_label: str = "Submit") -> None:
        self.footer_label = footer_label

    async def wait_for_load_state(self, state: str, *, timeout: int) -> None:
        return None

    async def evaluate(self, script: str):
        if "headings" in script:
            return _review_facts()
        if "bottom-navigation-next-button" in script:
            return {
                "label": self.footer_label,
                "source": "bottom_right_heuristic",
                "automation_id": "",
            }
        return "Review"  # body innerText probe


def _finalize_report() -> dict:
    r = _battle_fail_report()
    r["reached_review"] = True
    r["vision_judge_live"] = {"complete": True, "verdict": "COMPLETE", "empty_fields": []}
    r["leftovers"] = []
    return r


def test_review_finalize_retires_battle_fail_flags() -> None:
    r = _finalize_report()
    asyncio.run(F._workday_review_finalize(_ReviewFinalizePage("Submit"), r))
    assert r["workday_review_confirmed"] is True
    assert r["blocker"] is None
    assert r["workday_current_step"] == "review"
    assert r["hold_incomplete"] is False
    assert r["never_submit"] is True and r["submit_clicked"] is False
    assert r["verdict"] == "SUCCESS" and r["ready_for_review"] is True


def test_review_finalize_refuses_when_footer_still_advance() -> None:
    r = _finalize_report()
    asyncio.run(F._workday_review_finalize(_ReviewFinalizePage("Save and Continue"), r))
    assert r["blocker"] == "multipage_incomplete"
    assert r.get("ready_for_review") is not True
    assert r["verdict"] != "SUCCESS"


def test_review_finalize_noop_when_review_never_mounts() -> None:
    class _Mid(_ReviewFinalizePage):
        async def evaluate(self, script: str):
            if "headings" in script:
                return {"headings": ["My Experience"], "text": REAL_MID_BAR}
            return await super().evaluate(script)

    r = _finalize_report()
    import page_progress

    orig = page_progress.resolve_review_wait_ms
    page_progress.resolve_review_wait_ms = lambda *_a, **_k: 0
    try:
        asyncio.run(F._workday_review_finalize(_Mid(), r))
    finally:
        page_progress.resolve_review_wait_ms = orig
    assert "workday_review_confirmed" not in r
    assert r["blocker"] == "multipage_incomplete"
