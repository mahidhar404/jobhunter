"""How-heard already_correct_keep must match fill intent, not any committed chip."""

from __future__ import annotations


def test_agh_chip_does_not_match_linkedin_intent() -> None:
    from exp_workday_selectors import _how_heard_keep_matches_intent
    from verified_select import how_heard_source_committed

    probe = "How Did You Hear About Us?*1 item selected, AGH Job Fairs"
    intent = "LinkedIn"
    assert how_heard_source_committed(probe, [intent])
    assert not _how_heard_keep_matches_intent(probe, intent)


def test_linkedin_chip_matches_linkedin_intent() -> None:
    from exp_workday_selectors import _how_heard_keep_matches_intent

    probe = "1 item selected, LinkedIn"
    assert _how_heard_keep_matches_intent(probe, "LinkedIn")


def test_uncommitted_probe_never_keeps() -> None:
    from exp_workday_selectors import _how_heard_keep_matches_intent

    assert not _how_heard_keep_matches_intent("LinkedIn", "LinkedIn")
    assert not _how_heard_keep_matches_intent("", "LinkedIn")
