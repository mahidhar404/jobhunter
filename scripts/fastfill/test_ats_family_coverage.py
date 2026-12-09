"""Offline coverage for ATS pack overlays and mid-tier question helpers.

Dummy fixtures only. No browser, no profile.json, no credentials.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from ats_mid_questions import (  # noqa: E402
    classify_question,
    desired_checked,
    is_final_control,
    pick_option,
)
from ats_pack_overlays import extra_selector_rows  # noqa: E402
from fast_fill import (  # noqa: E402
    ORACLE_PACK,
    PORTFOLIO,
    RECRUITEE_PACK,
    SELECTOR_PACKS,
    SMARTRECRUITERS_PACK,
)
from field_map import (  # noqa: E402
    ADDRESS_COUNTRY,
    ADDRESS_STATE,
    PHONE,
    SPONSORSHIP,
    TERMS_CONSENT,
    WORK_AUTH,
)
from platform_detect import PLATFORM_PATTERNS, detect_platform  # noqa: E402


def test_every_detected_platform_has_a_pack():
    names = [name for name, _pat in PLATFORM_PATTERNS]
    assert "unknown" not in names
    for name in names:
        assert name in SELECTOR_PACKS, name
        assert SELECTOR_PACKS[name], name
    assert "unknown" in SELECTOR_PACKS


def test_recruitee_and_oracle_are_not_generic_clones():
    assert any("candidate[email]" in sel for sel, _t, _m in RECRUITEE_PACK)
    assert any("givenName" in sel for sel, _t, _m in ORACLE_PACK)
    assert any("familyName" in sel for sel, _t, _m in ORACLE_PACK)


def test_smartrecruiters_phone_and_website_portfolio():
    types = {t for _s, t, _m in SMARTRECRUITERS_PACK}
    assert PHONE in types
    website = [t for s, t, _m in SMARTRECRUITERS_PACK if "website-input" in s]
    assert website == [PORTFOLIO]


def test_overlays_cover_families_and_do_not_map_country_to_state():
    for platform in (
        "bamboohr",
        "workable",
        "icims",
        "taleo",
        "successfactors",
        "phenom",
        "unknown",
    ):
        rows = extra_selector_rows(platform)
        assert rows, platform
    workable = extra_selector_rows("workable")
    country = [t for s, t, _m in workable if "country" in s and "state" not in s.split("country")[0][-12:]]
    # country control must not be typed as state
    for sel, ftype, _mode in workable:
        if "country" in sel and "state" not in sel:
            assert ftype == ADDRESS_COUNTRY
        if sel.startswith("select[name='state']"):
            assert ftype == ADDRESS_STATE
    assert country or any(t == ADDRESS_COUNTRY for _s, t, _m in workable)


def test_detect_samples():
    samples = {
        "https://jobs.lever.co/acme/abc": "lever",
        "https://jobs.ashbyhq.com/acme/abc": "ashby",
        "https://boards.greenhouse.io/acme/jobs/1": "greenhouse",
        "https://acme.wd5.myworkdayjobs.com/x/job/y": "workday",
        "https://careers-x.icims.com/jobs/1/job": "icims",
        "https://jobs.smartrecruiters.com/Acme/1": "smartrecruiters",
        "https://apply.workable.com/j/ABC": "workable",
        "https://acme.bamboohr.com/careers/1": "bamboohr",
        "https://acme.recruitee.com/o/role": "recruitee",
        "https://ats.rippling.com/acme/jobs/1": "rippling",
        "https://jobs.dayforcehcm.com/en-US/x/jobs/1": "dayforce",
        "https://acme.applytojob.com/apply/x/Role": "applytojob",
        "https://ebwi.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/job/1": "oracle",
        "https://acme.taleo.net/careersection/job": "taleo",
        "https://career5.successfactors.eu/career": "successfactors",
        "https://acme.jobs.personio.com/job/1": "personio",
        "https://jobs.gem.com/acme/1": "gem",
        "https://app.dover.com/apply/acme/1": "dover",
        "https://careers.example.com/jobs/1": "unknown",
        "https://jobs.jobvite.com/acme/job/1": "jobvite",
        "https://recruiting2.ultipro.com/acme/JobBoard": "ukg",
        "https://acme.breezy.hr/p/role": "breezy",
        "https://careers.jobscore.com/careers/acme/jobs/role": "jobscore",
        "https://acme.phenompeople.com/job/1": "phenom",
    }
    for url, platform in samples.items():
        assert detect_platform(url) == platform, url


def test_pick_option_exact_then_contains():
    options = [
        {"label": "Female", "value": "f"},
        {"label": "Male", "value": "m"},
        {"label": "Decline to self-identify", "value": "decline"},
    ]
    assert pick_option(options, ["Male"])["value"] == "m"
    assert pick_option(options, ["I decline to self-identify"])["value"] == "decline"
    assert pick_option(options, ["Female"])["value"] == "f"
    assert pick_option([{"label": "Female", "value": "f"}], ["Male"]) is None
    assert pick_option(options, []) is None


def test_never_treat_submit_as_a_question_target():
    assert is_final_control("Submit application")
    assert is_final_control("Apply now")
    assert not is_final_control("Yes")
    assert not is_final_control("Are you authorized to work in the United States?")


def test_classify_work_auth_and_consent_without_inventing():
    assert (
        classify_question("Are you legally authorized to work in the United States?")
        == WORK_AUTH
    )
    assert (
        classify_question("Will you now or in the future require sponsorship?")
        == SPONSORSHIP
    )
    assert desired_checked(TERMS_CONSENT, "Yes") is True
    assert desired_checked(TERMS_CONSENT, "No") is False
