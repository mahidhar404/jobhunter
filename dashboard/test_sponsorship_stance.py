"""Posting sponsorship stance — phrases only, no applicant answers."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import sponsorship_stance as ss  # noqa: E402


def test_boilerplate_is_not_a_sponsorship_decision():
    out = ss.classify_posting(
        description="Applicants must be legally authorized to work in the United States."
    )
    assert out["stance"] == "unspecified"
    assert out["boilerplate_only"] is True
    assert out["hits"] == []
    assert out["llm_free"] is True


def test_explicit_refusal():
    out = ss.classify_posting(description="We are unable to sponsor employment visas.")
    assert out["stance"] == "no_sponsorship"
    assert out["hits"][0]["rule"] == "unable_to_sponsor"
    assert "unable to sponsor" in out["hits"][0]["excerpt"].lower()


def test_no_visa_sponsorship_available_is_not_an_offer():
    out = ss.classify_posting(description="No visa sponsorship available for this role.")
    assert out["stance"] == "no_sponsorship"
    assert all(h["category"] != "sponsors" for h in out["hits"])


def test_explicit_offer():
    out = ss.classify_posting(title="Data Engineer", description="H-1B sponsorship is available.")
    assert out["stance"] == "sponsors"
    assert {h["rule"] for h in out["hits"]} >= {"h1b_sponsorship", "sponsorship_available"}


def test_mixed_when_offer_and_restriction_both_appear():
    text = (
        "Visa sponsorship is available for some teams. "
        "This requisition is U.S. citizens only."
    )
    out = ss.classify_posting(description=text)
    assert out["stance"] == "mixed"
    assert "citizenship" in out["restriction_kinds"]


def test_clearance_and_green_card_are_restrictions():
    out = ss.classify_posting(
        description="Active Secret clearance required. Green card holders preferred."
    )
    assert out["stance"] == "restriction"
    assert out["restriction_kinds"] == ["clearance", "permanent_residence"]


def test_bare_sponsorship_and_secret_santa_do_not_match():
    out = ss.classify_posting(
        description="Sponsorship of the intern hackathon. Secret Santa is in December."
    )
    assert out["stance"] == "unspecified"
    assert out["hits"] == []


def test_truncation_flag_and_type_errors():
    out = ss.classify_posting(description="will sponsor " + ("word " * 8000))
    assert out["truncated"] is True
    assert out["stance"] == "sponsors"
    try:
        ss.classify_posting(title=12)  # type: ignore[arg-type]
    except TypeError:
        pass
    else:
        raise AssertionError("expected TypeError")


def test_stance_rollups_require_jd_preview():
    jobs = [
        {
            "company": "A",
            "title": "Engineer",
            "status": "discovered",
            "job_description": "We are unable to sponsor employment visas.",
        },
        {"company": "B", "title": "Analyst", "status": "discovered", "job_description": ""},
    ]
    out = ss.build_sponsorship_stance_rollups(jobs)
    assert out["with_jd_preview"] == 1
    assert out["stances"][0]["stance"] == "no_sponsorship"
    assert out["stances"][0]["count"] == 1


def test_stance_rollup_export_csv():
    jobs = [
        {
            "company": "A",
            "title": "Eng",
            "status": "discovered",
            "job_description": "H-1B sponsorship is available.",
        },
    ]
    roll = ss.build_sponsorship_stance_rollups(jobs)
    csv = ss.sponsorship_stance_export_csv(roll, scope="open")
    assert "sponsors" in csv


def test_module_does_not_touch_network_profile_or_store():
    tree = ast.parse((HERE / "sponsorship_stance.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "re", "typing", "stats_aggregate", "market_stats", "io"}
    assert not any(
        isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id in {"open", "urlopen"})
            or (
                isinstance(node.func, ast.Attribute)
                and node.func.attr in {"read_text", "urlopen"}
            )
        )
        for node in ast.walk(tree)
    )
