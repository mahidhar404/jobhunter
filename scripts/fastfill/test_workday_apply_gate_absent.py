#!/usr/bin/env python3
"""Offline: Workday auth gate with zero signals still on job posting."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from exp_workday_selectors import (  # noqa: E402
    workday_auth_gate_action,
    workday_job_closed_search_shell,
    workday_should_retry_job_apply_after_gate_none,
    workday_still_on_job_posting_url,
)


_QUANTIPHI_JOB = (
    "https://quantiphi.wd1.myworkdayjobs.com/Careers_at_Quantiphi/job/"
    "USA---Remote/Senior-Data-Engineer---AWS---Quicksight_JR11459"
)
_BBH_APPLY = (
    "https://bbh.wd5.myworkdayjobs.com/en-US/BBH/job/Boston/"
    "Senior-AI-Engineer_72160/apply/applyManually"
)


def test_gate_all_false_is_none():
    assert (
        workday_auth_gate_action(
            has_create_form=False,
            has_signin_form=False,
            has_email_field=False,
            has_sign_in_with_email=False,
            has_create_account_link=False,
            prefer_stored_signin=False,
        )
        == "none"
    )


def test_still_on_job_posting_url():
    assert workday_still_on_job_posting_url(_QUANTIPHI_JOB)
    assert not workday_still_on_job_posting_url(_BBH_APPLY)


def test_retry_apply_when_gate_none_on_job_posting():
    assert workday_should_retry_job_apply_after_gate_none(
        gate_action="none",
        contact_present=False,
        page_url=_QUANTIPHI_JOB,
    )


def test_no_retry_when_contact_or_apply_flow():
    assert not workday_should_retry_job_apply_after_gate_none(
        gate_action="none",
        contact_present=True,
        page_url=_QUANTIPHI_JOB,
    )
    assert not workday_should_retry_job_apply_after_gate_none(
        gate_action="none",
        contact_present=False,
        page_url=_BBH_APPLY,
    )
    assert not workday_should_retry_job_apply_after_gate_none(
        gate_action="sign_in",
        contact_present=False,
        page_url=_QUANTIPHI_JOB,
    )


def test_phase_a_retries_apply_on_gate_none():
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._phase_a_auth)
    assert "apply_retry_gate_none" in src
    assert "_click_workday_apply_path" in src
    assert "workday_should_retry_job_apply_after_gate_none" in src
    assert "_await_workday_job_posting_apply_or_closed" in src


def test_job_closed_search_shell_quantiphi_shape():
    assert workday_job_closed_search_shell(
        on_job_posting_url=True,
        apply_entry_visible=False,
        search_for_jobs_visible=True,
        job_posting_content_visible=False,
    )
    assert not workday_job_closed_search_shell(
        on_job_posting_url=True,
        apply_entry_visible=True,
        search_for_jobs_visible=True,
        job_posting_content_visible=False,
    )
    assert not workday_job_closed_search_shell(
        on_job_posting_url=True,
        apply_entry_visible=False,
        search_for_jobs_visible=True,
        job_posting_content_visible=True,
    )


def test_phase_b_retries_apply_before_contact_absent():
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._phase_b_contact)
    assert "apply_retry_before_contact" in src
    assert "_click_workday_apply_path" in src


def test_apply_path_polls_posting_before_click():
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._click_workday_apply_path)
    assert "_await_workday_job_posting_apply_or_closed" in src
