"""Wrong how-heard chip must not verify keep when candidates disagree."""

from __future__ import annotations

import inspect

from exp_workday_selectors import (
    _how_heard_probe_matches_candidates,
    _probe_how_heard_already_committed,
)


def test_agh_chip_rejected_when_candidates_linkedin() -> None:
    assert not _how_heard_probe_matches_candidates(
        "1 item selected, AGH Job Fairs", ["LinkedIn"]
    )


def test_nvidia_job_bank_chip_rejected_when_candidates_linkedin() -> None:
    assert not _how_heard_probe_matches_candidates(
        "1 item selected, 104 Job Bank", ["LinkedIn"]
    )


def test_linkedin_chip_allowed_for_linkedin_candidates() -> None:
    assert _how_heard_probe_matches_candidates(
        "1 item selected, LinkedIn", ["LinkedIn"]
    )


def test_empty_candidates_allows_any_committed_chip() -> None:
    assert _how_heard_probe_matches_candidates(
        "1 item selected, AGH Job Fairs", []
    )


def test_probe_source_uses_candidate_match_gate_before_keep_return() -> None:
    probe_src = inspect.getsource(_probe_how_heard_already_committed)
    assert "_how_heard_probe_matches_candidates" in probe_src
    idx_gate = probe_src.index("_how_heard_probe_matches_candidates")
    idx_keep = probe_src.index("already_correct_keep")
    assert idx_gate < idx_keep
    helper_src = inspect.getsource(_how_heard_probe_matches_candidates)
    assert "_how_heard_keep_matches_intent" in helper_src
