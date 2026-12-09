#!/usr/bin/env python3
"""O17 conveyor denylist: bad hosts and scored FAIL URLs stay out of grind.

No Chrome. Hypothesis unlocks a FAIL URL only when it names a fix.
Auth-wall and closed hosts stay denied.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

VIZIENT = (
    "https://vizient.wd1.myworkdayjobs.com/Vizient_Careers/job/"
    "Irving-TX-75062-Vizient-Corporate-HQ/Senior-Data-Scientist_34796R"
)
GARTNER = (
    "https://gartner.wd5.myworkdayjobs.com/EXT/job/Stamford-CT/"
    "Data-Analyst---2026-2027-graduates_112849"
)
ACE = (
    "https://ace.wd1.myworkdayjobs.com/careers/job/Data-Scientist-Lead_JR202638694"
)
FRESH = (
    "https://exampleco.wd5.myworkdayjobs.com/EXT/job/Austin-TX/Data-Scientist_R100"
)
FIX = "edu FoS degree stick readback"


def test_banned_and_auth_wall_hosts_ignore_hypothesis() -> None:
    from conveyor_denylist import denied_reason

    assert denied_reason(
        "https://aero.wd5.myworkdayjobs.com/external/job/X_R017012",
        hypothesis=FIX,
    ) == "banned_host"
    assert denied_reason(
        "https://homedepot.wd5.myworkdayjobs.com/CareerDepot/job/TX/Role_Req1",
        hypothesis=FIX,
    ) == "banned_host"
    assert denied_reason(
        "https://qnity.wd503.myworkdayjobs.com/Jobs/job/DE/Role_251292W",
        hypothesis=FIX,
    ) == "banned_host"
    assert denied_reason(
        "https://cisive.wd1.myworkdayjobs.com/job/Role_1",
        hypothesis=FIX,
    ) == "banned_host"
    assert denied_reason(
        "https://bbh.wd5.myworkdayjobs.com/job/Role_1",
        hypothesis=FIX,
    ) == "auth_wall_host"
    assert denied_reason(
        "https://oneok.wd1.myworkdayjobs.com/job/Role_1",
        hypothesis=FIX,
    ) == "auth_wall_host"
    assert denied_reason(
        "https://jefferson.wd1.myworkdayjobs.com/job/Role_1",
        hypothesis=FIX,
    ) == "closed_host"


def test_scored_fail_urls_need_a_named_fix() -> None:
    from conveyor_denylist import denied_reason, hypothesis_names_fix

    assert hypothesis_names_fix(None) is False
    assert hypothesis_names_fix("yes") is False
    assert hypothesis_names_fix("retest") is False
    assert hypothesis_names_fix("fix") is False
    assert hypothesis_names_fix(FIX) is True
    for url in (VIZIENT, GARTNER, ACE):
        assert denied_reason(url) == "fail_url"
        assert denied_reason(url, hypothesis="yes") == "fail_url"
        assert denied_reason(url, hypothesis=FIX) is None
    assert denied_reason(FRESH) is None
    assert denied_reason(FRESH, hypothesis=FIX) is None


def test_overlay_adds_hosts_and_fail_urls(tmp_path: Path) -> None:
    from conveyor_denylist import denied_reason, load_overlay

    path = tmp_path / "conveyor_denylist.json"
    path.write_text(
        json.dumps(
            {
                "hosts": ["exampleco"],
                "auth_wall_hosts": ["wallco"],
                "closed_hosts": ["shutco"],
                "fail_urls": [
                    "https://freshco.wd1.myworkdayjobs.com/job/Other-Role_R9"
                ],
            }
        ),
        encoding="utf-8",
    )
    extra = load_overlay(path)
    assert denied_reason(FRESH, hypothesis=FIX, extra=extra) == "banned_host"
    assert (
        denied_reason(
            "https://wallco.wd1.myworkdayjobs.com/job/Role_1",
            hypothesis=FIX,
            extra=extra,
        )
        == "auth_wall_host"
    )
    assert (
        denied_reason(
            "https://shutco.wd1.myworkdayjobs.com/job/Role_1",
            hypothesis=FIX,
            extra=extra,
        )
        == "closed_host"
    )
    other = "https://freshco.wd1.myworkdayjobs.com/job/Other-Role_R9"
    assert denied_reason(other, extra=extra) == "fail_url"
    assert denied_reason(other, hypothesis=FIX, extra=extra) is None
    assert load_overlay(tmp_path / "missing.json")["fail_urls"] == []


def test_both_drivers_stop_and_consult_denylist() -> None:
    for rel in ("scratch/perpetual_w2.py", "scratch/slot2_perpetual_wd.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "denied_reason" in src
        assert "conveyor_denylist" in src
        match = re.search(r"def eligible\([\s\S]*?\n(?:    .*\n){0,8}", src)
        assert match, rel
        body = match.group(0)
        assert "STOP.exists()" in body
        assert "return []" in body


def test_missing_overlay_file_is_empty() -> None:
    from conveyor_denylist import load_overlay

    data = load_overlay(ROOT / "scratch" / "conveyor_denylist.json")
    assert isinstance(data, dict)
    assert "fail_urls" in data
