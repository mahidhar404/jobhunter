"""How-heard demote must not keep a committed chip that disagrees with intent."""

from __future__ import annotations

from fast_fill import how_heard_chip_matches_intent


def test_agh_chip_does_not_match_linkedin_intent() -> None:
    assert not how_heard_chip_matches_intent(
        "1 item selected, AGH Job Fairs", "LinkedIn"
    )


def test_nvidia_job_bank_chip_does_not_match_linkedin_intent() -> None:
    assert not how_heard_chip_matches_intent(
        "1 item selected, 104 Job Bank", "LinkedIn"
    )


def test_linkedin_chip_matches_linkedin_intent() -> None:
    assert how_heard_chip_matches_intent("1 item selected, LinkedIn", "LinkedIn")


def test_bare_linkedin_without_chip_not_a_match() -> None:
    assert not how_heard_chip_matches_intent("LinkedIn", "LinkedIn")
