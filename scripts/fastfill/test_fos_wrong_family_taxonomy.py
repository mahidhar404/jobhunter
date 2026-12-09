#!/usr/bin/env python3
"""Unit tests (no Chrome): FoS Accounting chip vs CS/Data target (FAIL_TAXONOMY).

Resume autofill lands an Accounting chip; the filler used to accept it, invent
it as a dummy leaf, then re-touch it forever. Fix: reject Accounting-family
leaves when the target is CS/Data, and clear a wrong chip before commit.

Dummy-only. Fake locators — no Playwright, no browser.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


# --- pure text rules --------------------------------------------------------


def test_wrong_family_rejects_accounting_for_cs_and_data() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    for intent in ("Computer Science", "Science-Computer", "Data Science", "Machine Learning"):
        assert wf(intent, "Accounting")
        assert wf(intent, "Accounting ×")
        assert wf(intent, "1 item selected, Accounting Accounting")
        assert wf(intent, "Accounting (Suggested)")


def test_wrong_family_rejects_actuarial_and_finance_for_cs_and_data() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    for intent in ("Computer Science", "Science-Computer", "Data Science", "Machine Learning"):
        assert wf(intent, "Actuarial Science")
        assert wf(intent, "Actuarial Science ×")
        assert wf(intent, "1 item selected, Actuarial Science Actuarial Science")
        assert wf(intent, "Actuarial Science (Suggested)")
        assert wf(intent, "Science-Actuarial ×")
        assert wf(intent, "Finance ×")
        assert wf(intent, "Marketing")
        assert wf(intent, "Insurance")


def test_wrong_family_hybrids_and_other_targets_pass() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    # CS/Data hybrid leaves are not auto-rejected.
    assert not wf("Computer Science", "Computational Finance")
    assert not wf("Computer Science", "Financial Data Analytics")
    # Non-CS targets: Actuarial is fine.
    assert not wf("Actuarial Science", "Actuarial Science")
    assert not wf("Finance", "Actuarial Science")
    assert not wf("Biology", "Actuarial Science")


_NON_STEM = (
    "Advertising", "Communications", "Journalism", "Business Administration",
    "Management", "Psychology", "Sociology", "English", "History", "Music",
    "Political Science", "Nursing", "Education", "Law", "Economics",
)


def test_wrong_family_rejects_advertising_and_broad_non_stem() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    for intent in ("Computer Science", "Science-Computer", "Data Science", "Machine Learning"):
        assert wf(intent, "Advertising")
        assert wf(intent, "Advertising ×")
        assert wf(intent, "1 item selected, Advertising Advertising")
        assert wf(intent, "Advertising (Suggested)")
        assert wf(intent, "Field of Study* Advertising ×")
        for label in _NON_STEM:
            assert wf(intent, label), (intent, label)
            assert wf(intent, f"{label} ×"), (intent, label)


def test_wrong_family_non_stem_hybrids_and_other_targets_pass() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    assert not wf("Computer Science", "Business Analytics")
    assert not wf("Computer Science", "Management Information Systems")
    assert not wf("Computer Science", "Communications Engineering")
    assert not wf("Computer Science", "Computational Linguistics")
    assert not wf("Computer Science", "Science-Computer ×")
    # Non-CS targets are never judged by this rule.
    assert not wf("Advertising", "Advertising")
    assert not wf("Business Administration", "Advertising")
    assert not wf("Biology", "Advertising")


_NON_CS_ENGINEERING = (
    "Aerospace Engineering",
    "Mechanical Engineering",
    "Civil Engineering",
    "Chemical Engineering",
    "Industrial Engineering",
)


def test_wrong_family_rejects_non_cs_engineering_for_cs_intents() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    for intent in ("Computer Science", "Science-Computer", "Data Science", "Machine Learning"):
        for label in _NON_CS_ENGINEERING:
            assert wf(intent, label), (intent, label)
            assert wf(intent, f"{label} ×"), (intent, label)
            assert wf(intent, f"1 item selected, {label} {label}"), (intent, label)


def test_wrong_family_cs_engineering_hybrids_still_pass() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    for label in (
        "Computer Engineering",
        "Software Engineering",
        "Data Engineering",
        "Financial Engineering",
        "Communications Engineering",
        "Management Information Systems",
    ):
        assert not wf("Computer Science", label), label


def test_chip_fails_intent_clears_any_mismatch_not_only_family_list() -> None:
    from verified_select import fos_chip_fails_intent as fails

    for intent in ("Computer Science", "Data Science", "Machine Learning"):
        # Listed wrong families.
        assert fails(intent, "Advertising ×")
        assert fails(intent, "Accounting ×")
        assert fails(intent, "Actuarial Science ×")
        # Unlisted leaves that simply do not match intent.
        assert fails(intent, "Arts-Other ×")
        assert fails(intent, "Biology ×")
        assert fails(intent, "Aerospace Engineering ×")
        assert fails(intent, "1 item selected, Aerospace Engineering Aerospace Engineering")
        assert fails(intent, "1 item selected, Arts-Other Arts-Other")
    # Intent match / CS-Data family / empty / placeholder never fail.
    assert not fails("Computer Science", "Science-Computer ×")
    assert not fails("Computer Science", "Computer Science")
    assert not fails("Computer Science", "Computational Finance")
    assert not fails("Computer Science", "Data Science ×")
    assert not fails("Computer Science", "")
    assert not fails("Computer Science", "0 items selected")
    assert not fails("Computer Science", "Select One")
    # Non-CS targets: not this rule.
    assert not fails("Biology", "Advertising ×")
    assert not fails(None, "Advertising ×")


def test_advertising_option_score_chip_sticks_and_live_uncommitted() -> None:
    import exp_workday_selectors as wd

    assert wd._fos_option_score("Advertising", "Computer Science") == -1
    assert wd._fos_option_score("Advertising (Suggested)", "Data Science") == -1
    assert wd._fos_option_score("Science-Computer", "Computer Science") >= 1000
    assert not wd._fos_chip_sticks(
        "Advertising ×", "Advertising", invented=True, intent="Computer Science"
    )
    assert not wd._fos_chip_sticks(
        "Advertising ×", "Science-Computer", invented=False, intent="Computer Science"
    )
    saved: list = []
    _state, _log = _install(wd, saved, chip="Advertising ×", rows=[], can_clear=True)
    try:
        assert asyncio.run(wd._live_fos_uncommitted(_Page())) is True
    finally:
        _restore(wd, saved)


def test_field_done_advertising_chip_no_intent_is_the_live_o15_reason() -> None:
    from field_done import field_is_done_from_readback

    meta = {"type": "FIELD_OF_STUDY", "dom_chip": True}
    v = field_is_done_from_readback("Advertising", meta, None)
    assert not v.ok and v.reason == "fos_chip_no_intent"
    meta_cs = dict(meta, aliases_tried=["Computer Science", "Science-Computer"])
    v = field_is_done_from_readback("Advertising ×", meta_cs, "Computer Science")
    assert not v.ok and v.reason == "fos_chip_wrong_value"


def test_option_score_and_chip_sticks_reject_actuarial() -> None:
    import exp_workday_selectors as wd

    assert wd._fos_option_score("Actuarial Science", "Computer Science") == -1
    assert wd._fos_option_score("Actuarial Science (Suggested)", "Data Science") == -1
    assert not wd._fos_chip_sticks(
        "Actuarial Science ×", "Actuarial Science", invented=True, intent="Computer Science"
    )
    assert not wd._fos_chip_sticks(
        "Actuarial Science ×", "Science-Computer", invented=False, intent="Computer Science"
    )


def test_commit_clears_actuarial_chip_then_commits_cs() -> None:
    result, state, log = _run_commit(
        "Actuarial Science ×", ["Actuarial Science", "Science-Computer"]
    )
    assert log[0] == "clear_chip", log
    assert result["verified"] and result["status"] == "filled"
    assert result["picked"] == "Science-Computer"
    assert state["chip"] == "Science-Computer ×"
    assert "click:Actuarial Science" not in log


def test_commit_never_invents_actuarial_when_cs_absent() -> None:
    result, state, log = _run_commit("", ["Actuarial Science"])
    assert "click:Actuarial Science" not in log, log
    assert not result["verified"]
    assert state["chip"] == ""


def test_live_fos_uncommitted_true_for_actuarial_chip() -> None:
    import exp_workday_selectors as wd

    saved: list = []
    _state, _log = _install(wd, saved, chip="Actuarial Science ×", rows=[], can_clear=True)
    try:
        assert asyncio.run(wd._live_fos_uncommitted(_Page())) is True
    finally:
        _restore(wd, saved)


def test_wrong_family_does_not_reject_cs_or_other_targets() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    assert not wf("Computer Science", "Science-Computer ×")
    assert not wf("Computer Science", "Computer Science")
    assert not wf("Computer Science", "Biology")  # invent path stays intact
    assert not wf("Computer Science", "")
    # Non-CS target: Accounting is not "wrong family" by this rule.
    assert not wf("Accounting", "Accounting")
    assert not wf("Biology", "Accounting")


def test_field_done_still_rejects_accounting_chip() -> None:
    from field_done import field_is_done_from_readback

    meta = {
        "type": "FIELD_OF_STUDY",
        "dom_chip": True,
        "aliases_tried": ["Computer Science", "Science-Computer"],
    }
    v = field_is_done_from_readback("Accounting ×", meta, "Computer Science")
    assert not v.ok and v.reason == "fos_chip_wrong_value"
    assert field_is_done_from_readback("Science-Computer ×", meta, "Computer Science").ok


def test_option_score_rejects_accounting_keeps_other_leaves() -> None:
    import exp_workday_selectors as wd

    assert wd._fos_option_score("Accounting", "Computer Science") == -1
    assert wd._fos_option_score("Accounting (Suggested)", "Data Science") == -1
    assert wd._fos_option_score("Science-Computer", "Computer Science") >= 1000
    assert wd._fos_option_score("Biology", "Computer Science") == 200
    assert wd._fos_option_score("Arts-Other", "Computer Science") == 15


def test_chip_sticks_rejects_accounting_even_when_invented() -> None:
    import exp_workday_selectors as wd

    assert not wd._fos_chip_sticks(
        "Accounting ×", "Accounting", invented=True, intent="Computer Science"
    )
    assert not wd._fos_chip_sticks(
        "Accounting ×", "Science-Computer", invented=False, intent="Computer Science"
    )
    assert wd._fos_chip_sticks(
        "Science-Computer ×", "Science-Computer", invented=False, intent="Computer Science"
    )
    assert wd._fos_chip_sticks(
        "Biology ×", "Biology", invented=True, intent="Computer Science"
    )


# --- fake-locator commit flow ----------------------------------------------


class _Page:
    keyboard = None

    async def wait_for_timeout(self, _ms: int) -> None:
        return None


class _Inp:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    async def count(self) -> int:
        return 1

    async def click(self, **_kw) -> None:
        self.log.append("inp.click")

    async def fill(self, text: str) -> None:
        self.log.append(f"inp.fill:{text}")

    async def press_sequentially(self, text: str, **_kw) -> None:
        self.log.append(f"type:{text}")


class _Wrap:
    def __init__(self, inp: _Inp) -> None:
        self._inp = inp

    def locator(self, _sel: str):
        inp = self._inp

        class _L:
            first = inp

        return _L()


def _install(wd, monkeypatch_target: list, *, chip: str, rows: list[str], can_clear: bool):
    """Patch wd helpers with fakes; return (state, log)."""
    log: list[str] = []
    state = {"chip": chip}
    inp = _Inp(log)
    wrap = _Wrap(inp)
    originals = {
        k: getattr(wd, k)
        for k in (
            "_locate_fos_wrap",
            "_read_located_fos_chip",
            "_clear_fos_mismatched_chip",
            "_wait_fos_chip_cleared",
            "_fos_prompt_rows",
            "_click_fos_checkbox",
        )
    }
    monkeypatch_target.append(originals)

    async def _locate(_page):
        return wrap, "formField-fieldOfStudy"

    async def _read(_wrap):
        return state["chip"]

    async def _clear(_page, _cands):
        log.append("clear_chip")
        if can_clear:
            state["chip"] = ""
        return can_clear

    async def _wait(_wrap, **_kw):
        return not state["chip"]

    async def _rows(_page, _loc):
        return [(label, label) for label in rows]

    async def _click(option):
        log.append(f"click:{option}")
        state["chip"] = f"{option} ×"
        return True

    wd._locate_fos_wrap = _locate
    wd._read_located_fos_chip = _read
    wd._clear_fos_mismatched_chip = _clear
    wd._wait_fos_chip_cleared = _wait
    wd._fos_prompt_rows = _rows
    wd._click_fos_checkbox = _click
    return state, log


def _restore(wd, saved: list) -> None:
    for originals in saved:
        for k, v in originals.items():
            setattr(wd, k, v)


def _run_commit(chip: str, rows: list[str], *, can_clear: bool = True):
    import exp_workday_selectors as wd

    saved: list = []
    state, log = _install(wd, saved, chip=chip, rows=rows, can_clear=can_clear)
    try:
        result = asyncio.run(
            wd._commit_fos_type_filter_chip(_Page(), {}, None, intent="Computer Science")
        )
    finally:
        _restore(wd, saved)
    return result, state, log


def test_commit_clears_accounting_chip_then_commits_cs() -> None:
    result, state, log = _run_commit("Accounting ×", ["Accounting", "Science-Computer"])
    assert log[0] == "clear_chip", log
    assert result.get("cleared_wrong_chip", "").lower().startswith("accounting")
    assert result["verified"] and result["status"] == "filled"
    assert not result.get("invented")
    assert result["picked"] == "Science-Computer"
    assert state["chip"] == "Science-Computer ×"
    assert "click:Accounting" not in log


def test_commit_never_invents_accounting_when_cs_absent() -> None:
    result, state, log = _run_commit("", ["Accounting"])
    assert "click:Accounting" not in log, log
    assert not result["verified"]
    assert result["status"] != "filled"
    assert state["chip"] == ""


def test_commit_invent_still_allows_non_accounting_leaf() -> None:
    result, state, log = _run_commit("", ["Accounting", "Biology"])
    assert "click:Accounting" not in log, log
    assert result["verified"] and result.get("invented")
    assert result["picked"] == "Biology"


def test_commit_stops_when_wrong_chip_cannot_be_cleared() -> None:
    result, state, log = _run_commit(
        "Accounting ×", ["Accounting", "Science-Computer"], can_clear=False
    )
    assert result["reason"] == "fos_wrong_chip_not_cleared"
    assert not result["verified"]
    assert not any(e.startswith(("type:", "click:")) for e in log), log


def test_live_fos_uncommitted_true_for_accounting_chip() -> None:
    import exp_workday_selectors as wd

    saved: list = []
    state, _log = _install(wd, saved, chip="Accounting ×", rows=[], can_clear=True)
    try:
        assert asyncio.run(wd._live_fos_uncommitted(_Page())) is True
        state["chip"] = "Science-Computer ×"
        assert asyncio.run(wd._live_fos_uncommitted(_Page())) is False
        state["chip"] = "Biology ×"
        assert asyncio.run(wd._live_fos_uncommitted(_Page())) is False
    finally:
        _restore(wd, saved)


# --- O15: Advertising chip (ace_retest_1793333989) -------------------------

_CS_INTENTS = ("Computer Science", "Science-Computer", "Data Science", "Machine Learning")
_NON_STEM = (
    "Advertising", "Communications", "Journalism", "Business Administration",
    "Management", "Psychology", "Sociology", "English", "History", "Music",
    "Political Science", "Education", "Nursing", "Public Relations", "Economics",
)


def test_wrong_family_rejects_advertising_and_broad_non_stem() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    for intent in _CS_INTENTS:
        for label in _NON_STEM:
            assert wf(intent, label), (intent, label)
            assert wf(intent, f"{label} ×"), (intent, label)
            assert wf(intent, f"{label} (Suggested)"), (intent, label)
            assert wf(intent, f"1 item selected, {label} {label}"), (intent, label)
    assert wf("Computer Science", "Field of Study* Advertising × Science-Computer")


def test_wrong_family_broad_hybrids_and_non_cs_targets_pass() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    for label in (
        "Business Analytics", "Management Information Systems",
        "Communications Technology", "Computational Linguistics",
        "Financial Engineering", "Science-Computer", "Computer Science",
        "Mathematics", "Biology",
    ):
        assert not wf("Computer Science", label), label
    # Non-CS targets: Advertising is not "wrong family".
    assert not wf("Advertising", "Advertising")
    assert not wf("Marketing", "Advertising")
    assert not wf("", "Advertising")
    assert not wf(None, "Advertising")


def test_chip_fails_intent_clears_any_non_intent_chip() -> None:
    from verified_select import fos_chip_fails_intent as fails

    for label in ("Advertising ×", "Arts-Other ×", "Biology ×", "Accounting ×",
                  "Actuarial Science ×", "Field of Study* Arts-Other × Science-Computer"):
        assert fails("Computer Science", label), label
    # Intent-compatible / CS-data-family / empty / placeholder never fail.
    for label in ("Science-Computer ×", "Computer Science", "Computer Science (Suggested)",
                  "Data Science ×", "Computational Finance", "", "Select One",
                  "0 items selected"):
        assert not fails("Computer Science", label), label
    # Non-CS targets are out of scope.
    assert not fails("Biology", "Advertising ×")
    assert not fails(None, "Advertising ×")


def test_option_score_and_chip_sticks_reject_advertising() -> None:
    import exp_workday_selectors as wd

    assert wd._fos_option_score("Advertising", "Computer Science") == -1
    assert wd._fos_option_score("Advertising (Suggested)", "Computer Science") == -1
    assert not wd._fos_chip_sticks(
        "Advertising ×", "Advertising", invented=True, intent="Computer Science"
    )
    assert not wd._fos_chip_sticks(
        "Advertising ×", "Science-Computer", invented=False, intent="Computer Science"
    )
    assert wd._fos_option_score("Science-Computer", "Computer Science") >= 1000


def test_field_done_advertising_no_intent_still_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("Advertising ×", {"type": "FIELD_OF_STUDY", "dom_chip": True}, None)
    assert not v.ok and v.reason == "fos_chip_no_intent"


def test_commit_clears_advertising_chip_then_commits_cs() -> None:
    result, state, log = _run_commit(
        "Advertising ×", ["Advertising", "Science-Computer"]
    )
    assert log[0] == "clear_chip", log
    assert result.get("cleared_wrong_chip", "").lower().startswith("advertising")
    assert result["verified"] and result["status"] == "filled"
    assert result["picked"] == "Science-Computer"
    assert "click:Advertising" not in log


def test_commit_never_invents_advertising_when_cs_absent() -> None:
    result, state, log = _run_commit("", ["Advertising"])
    assert "click:Advertising" not in log, log
    assert not result["verified"]
    assert state["chip"] == ""


def test_commit_clears_any_non_intent_chip_not_in_name_list() -> None:
    # Biology is not a wrong-family name, but a pre-existing autofill chip that
    # fails intent is cleared before commit.
    result, state, log = _run_commit("Biology ×", ["Biology", "Science-Computer"])
    assert log[0] == "clear_chip", log
    assert result["verified"] and result["picked"] == "Science-Computer"
    assert state["chip"] == "Science-Computer ×"


def test_commit_does_not_reclear_chip_it_invented_this_run() -> None:
    import exp_workday_selectors as wd

    saved: list = []
    state, log = _install(wd, saved, chip="", rows=["Biology"], can_clear=True)
    report: dict = {}
    try:
        r1 = asyncio.run(
            wd._commit_fos_type_filter_chip(_Page(), {}, report, intent="Computer Science")
        )
        assert r1["verified"] and r1.get("invented") and r1["picked"] == "Biology"
        assert report.get("_fos_invented_chip") == "Biology"
        log.clear()
        r2 = asyncio.run(
            wd._commit_fos_type_filter_chip(_Page(), {}, report, intent="Computer Science")
        )
        assert "clear_chip" not in log, log
        assert state["chip"] == "Biology ×"
        assert r2["verified"]
    finally:
        _restore(wd, saved)


def _run_budget(
    monkeypatch,
    chips: list[str],
    *,
    can_clear: bool = True,
    values: dict | None = None,
    report: dict | None = None,
):
    import exp_workday_selectors as wd

    cleared: list = []

    async def hang(page, values, phase, *, report=None):
        await asyncio.sleep(60)

    async def collect(_page):
        return list(chips)

    async def clear(_page, _cands):
        cleared.append(True)
        return can_clear

    class _P:
        keyboard = None

        def set_default_timeout(self, _ms):
            return None

        async def press(self, _k):
            return None

    monkeypatch.setattr(wd, "_fill_education_field_of_study_impl", hang)
    monkeypatch.setattr(wd, "_collect_fos_chip_readbacks", collect)
    monkeypatch.setattr(wd, "_clear_fos_mismatched_chip", clear)
    monkeypatch.setattr(wd, "FOS_BUDGET_S", 0.2)
    phase: dict = {}
    report_out: dict = {} if report is None else report
    asyncio.run(
        wd._fill_education_field_of_study(
            _P(), {} if values is None else values, phase, report=report_out
        )
    )
    return phase, report_out, cleared


def test_budget_timeout_never_commits_advertising(monkeypatch) -> None:
    phase, report, cleared = _run_budget(monkeypatch, ["Advertising ×"])
    assert not phase.get("filled"), phase
    row = phase["missed"][0]
    assert row["reason"] == "fos_chip_no_intent"
    assert not row["verified"] and row["status"] == "missed"
    assert row["readback"].lower().startswith("advertising")
    assert cleared, "wrong chip must be cleared after budget"
    assert report["missed"][0]["reason"] == "fos_chip_no_intent"


def test_budget_timeout_never_commits_aerospace(monkeypatch) -> None:
    """ACE ace_retest_1793334885: budget bail must not verify Aerospace ×."""
    phase, report, cleared = _run_budget(monkeypatch, ["Aerospace Engineering ×"])
    assert not phase.get("filled"), phase
    row = phase["missed"][0]
    assert row["reason"] == "fos_chip_no_intent"
    assert not row["verified"] and row["status"] == "missed"
    assert "aerospace" in row["readback"].lower()
    assert cleared, "wrong chip must be cleared after budget"
    assert report["missed"][0]["reason"] == "fos_chip_no_intent"


def test_budget_timeout_never_commits_named_non_cs_engineering(monkeypatch) -> None:
    """Mechanical / Civil / Chemical are the same bail class as Aerospace."""
    for label in (
        "Mechanical Engineering",
        "Civil Engineering",
        "Chemical Engineering",
    ):
        phase, report, cleared = _run_budget(monkeypatch, [f"{label} ×"])
        assert not phase.get("filled"), (label, phase)
        assert phase["missed"][0]["reason"] == "fos_chip_no_intent", label
        assert label.split()[0].lower() in phase["missed"][0]["readback"].lower()
        assert cleared, label
        assert report["missed"][0]["reason"] == "fos_chip_no_intent"


def test_budget_parent_cs_policy_overrides_echoed_aerospace_value(monkeypatch) -> None:
    """ACE 4885: working value echoed the chip; parent fill_values stayed CS."""
    from field_map import DISCIPLINE, FIELD_OF_STUDY, MAJOR

    values = {
        FIELD_OF_STUDY: "Aerospace Engineering",
        DISCIPLINE: "Aerospace Engineering",
        MAJOR: "Aerospace Engineering",
    }
    parent = {"fill_values": {FIELD_OF_STUDY: "Computer Science"}}
    report_in = {"fill_values": values, "_step_report": parent}
    phase, report, cleared = _run_budget(
        monkeypatch,
        ["Aerospace Engineering ×"],
        values=values,
        report=report_in,
    )
    assert not phase.get("filled"), phase
    assert phase["missed"][0]["reason"] == "fos_chip_no_intent"
    assert cleared
    assert values[FIELD_OF_STUDY] == "Computer Science"
    assert report["missed"][0]["reason"] == "fos_chip_no_intent"


def test_african_american_studies_echo_is_not_fos_match() -> None:
    """ACE ace_retest_1793345653: echoed chip must not fos_chip_match / reclaim."""
    import asyncio

    import exp_workday_selectors as wd
    from fill_contract import commit_fill

    chip = "African-American Studies ×"
    assert not wd._fos_chip_sticks(
        chip,
        "African-American Studies",
        invented=False,
        intent="Computer Science",
    )

    async def _run() -> None:
        report = {
            "_supervisor_skip": True,
            "fill_values": {"FIELD_OF_STUDY": "Computer Science"},
            "never_submit": True,
            "submit_clicked": False,
        }

        async def fill_fn() -> dict:
            return {
                "type": "FIELD_OF_STUDY",
                "automation_id": "formField-fieldOfStudy",
                "readback": chip,
                "value": "African-American Studies",
                "verified": True,
                "ok": True,
                "reason": "already_correct_skip",
                "mode": "combobox",
                "dom_chip": True,
            }

        fr = await commit_fill(
            None,
            {
                "type": "FIELD_OF_STUDY",
                "dom_chip": True,
                "automation_id": "formField-fieldOfStudy",
            },
            "African-American Studies",
            fill_fn,
            via="workday_automation_id",
            report=report,
        )
        assert fr.verified is False
        reason = str(fr.row.get("reason") or "")
        assert reason != "fos_chip_match"
        assert "already_correct" not in reason

    asyncio.run(_run())


def test_option_score_and_chip_sticks_reject_aerospace() -> None:
    import exp_workday_selectors as wd

    assert wd._fos_option_score("Aerospace Engineering", "Computer Science") == -1
    assert not wd._fos_chip_sticks(
        "Aerospace Engineering ×",
        "Aerospace Engineering",
        invented=True,
        intent="Computer Science",
    )


def test_commit_clears_aerospace_chip_then_commits_cs() -> None:
    result, state, log = _run_commit(
        "Aerospace Engineering ×", ["Aerospace Engineering", "Science-Computer"]
    )
    assert log[0] == "clear_chip", log
    assert result.get("cleared_wrong_chip", "").lower().startswith("aerospace")
    assert result["verified"] and result["status"] == "filled"
    assert result["picked"] == "Science-Computer"
    assert "click:Aerospace Engineering" not in log


def test_budget_timeout_advertising_beside_matching_chip_still_fails(monkeypatch) -> None:
    # Dual-alias: Discipline shows Science-Computer, fieldOfStudy shows Advertising.
    phase, _report, cleared = _run_budget(
        monkeypatch, ["Science-Computer ×", "Advertising ×"]
    )
    assert not phase.get("filled"), phase
    assert phase["missed"][0]["reason"] == "fos_chip_no_intent"
    assert cleared


def test_budget_timeout_still_keeps_intent_chip(monkeypatch) -> None:
    phase, report, cleared = _run_budget(monkeypatch, ["Science-Computer ×"])
    assert phase["filled"][0]["reason"] == "fos_chip_committed_after_budget"
    assert report["filled"][0]["verified"] is True
    assert not cleared


def main() -> int:
    # monkeypatch-fixture tests run under pytest only.
    tests = [
        v
        for k, v in sorted(globals().items())
        if k.startswith("test_") and v.__code__.co_argcount == 0
    ]
    for t in tests:
        t()
        print(f"ok {t.__name__}")
    print(f"{len(tests)} passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
