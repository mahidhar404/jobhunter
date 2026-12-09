#!/usr/bin/env python3
"""Tests for honest hive analytics (hive_stats). Synthetic hub only - no PII."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import hive_stats  # noqa: E402


def _write(hub: Path, rel: str, report: dict) -> None:
    d = hub / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.json").write_text(json.dumps(report), encoding="utf-8")


def _base(url: str, **kw) -> dict:
    r = {"url": url, "platform": "workday", "headed": True, "headless": False,
         "never_submit": True, "submit_clicked": False, "filled_count": 20,
         "elapsed_seconds": 60, "leftovers": []}
    r.update(kw)
    return r


def test_strict_pass_requires_headed_ready_and_never_submit():
    assert hive_stats.classify_report(_base("u", ready_for_review=True))["class"] == "PASS_STRICT"
    assert hive_stats.classify_report(_base("u", ready_for_review=True, headed=False))["class"] == "INVALID_NOT_HEADED"
    assert hive_stats.classify_report(_base("u", ready_for_review=True, never_submit=False))["class"] == "SAFETY_VIOLATION"
    assert hive_stats.classify_report(_base("u", ready_for_review=True, submit_clicked=True))["class"] == "SAFETY_VIOLATION"
    # Nested SUCCESS verdict alone is never a pass.
    assert hive_stats.classify_report(_base("u", verdict="SUCCESS"))["class"] != "PASS_STRICT"


def test_substantial_tier_is_not_pass():
    rep = _base("u", vision_judge_live={"verdict": "COMPLETE", "submit_visible": True})
    assert hive_stats.classify_report(rep)["class"] == "SUBSTANTIAL_NOT_READY"
    rep["leftovers"] = [{"label": "Why us?", "reason": "unclassified"}]
    out = hive_stats.classify_report(rep)
    assert out["class"] == "FAIL" and "UNCLASSIFIED_FIELD" in out["tags"]


def test_blocked_vs_no_form():
    assert hive_stats.classify_report(_base("u", filled_count=0, blocker="job_closed"))["class"] == "BLOCKED"
    assert hive_stats.classify_report(_base("u", filled_count=0, blocker=""))["class"] == "NO_FORM"


def test_tagging_priority_and_taxonomy():
    rep = _base("u", leftovers=[
        {"label": "How Did You Hear About Us?", "reason": "hierarchical_no_chip"},
        {"label": "Gender", "reason": "option_click_failed"},
        {"label": "Target page, context or browser has been closed", "reason": "Locator.count: Target page, context or browser has been closed"},
        {"label": "Notes (optional)", "reason": "unclassified"},
        {"label": "x", "reason": "already_correct_skip"},
    ])
    out = hive_stats.classify_report(rep)
    assert out["primary_tag"] == "BROWSER_CLOSED"
    assert {"HOW_HEARD", "EEO_DEMOGRAPHIC", "BROWSER_CLOSED"} <= set(out["tags"])
    assert out["hard_leftovers"] == 3  # optional + already_correct ignored


def test_wilson_and_percentile():
    lo, hi = hive_stats.wilson_ci(0, 0)
    assert (lo, hi) == (0.0, 0.0)
    lo, hi = hive_stats.wilson_ci(2, 223)
    assert 0.0 < lo < 1.0 < hi < 4.0
    assert hive_stats.percentile([1, 2, 3, 4], 50) == 2.5
    assert hive_stats.percentile([], 50) is None


def test_build_charts_pareto_and_platform_mix():
    taxonomy = [
        {"tag": "A", "label": "Alpha", "open_urls_now": 10, "fail_attempts": 20},
        {"tag": "B", "label": "Beta", "open_urls_now": 5, "fail_attempts": 8},
    ]
    platforms = [
        {"platform": "workday", "urls": 12},
        {"platform": "lever", "urls": 3},
    ]
    best = {"PASS_STRICT": 1, "SUBSTANTIAL_NOT_READY": 2, "FAIL": 4, "BLOCKED": 1, "NO_FORM": 0,
            "INVALID_NOT_HEADED": 0, "SAFETY_VIOLATION": 0}
    ch = hive_stats.build_charts(
        taxonomy=taxonomy, platforms=platforms, best_by_url_classes=best, scored_urls=7,
    )
    assert ch["fail_pareto"]["rows"][0]["tag"] == "A"
    assert ch["fail_pareto"]["rows"][0]["cumulative_open_pct"] == 66.7
    assert ch["fail_pareto"]["rows"][-1]["cumulative_open_pct"] == 100.0
    assert ch["platform_mix"]["rows"][0]["name"] == "workday"
    assert ch["platform_mix"]["total_urls"] == 15
    assert any(r["key"] == "PASS_STRICT" for r in ch["outcome_mix"]["rows"])


def test_payload_claim_gap_regression_and_crash(tmp_path):
    hub = tmp_path / "orch_test"
    _write(hub, "runs/a1", _base("https://x.wd5.myworkdayjobs.com/job/1", ready_for_review=True))
    _write(hub, "runs/a2", _base("https://x.wd5.myworkdayjobs.com/job/1/apply", ready_for_review=False,
                                 verdict_reason="thrash_retouches"))
    _write(hub, "runs/b", _base("https://jobs.lever.co/co/abc", platform="lever", blocker="vision_incomplete"))
    (hub / "runs" / "dead").mkdir(parents=True)
    (hub / "runs" / "dead" / "run.log").write_text("boom", encoding="utf-8")
    (hub / "SCOREBOARD.md").write_text("**HIVE ABSOLUTE = 60** claimed\n", encoding="utf-8")
    (hub / "ledger.jsonl").write_text(
        json.dumps({"name": "n", "class": "PASS", "empty_required": True}) + "\n"
        + json.dumps({"name": "m", "class": "PASS", "empty_required": False, "blocker": "", "advance_blocked": ""}) + "\n",
        encoding="utf-8",
    )
    out = hive_stats.build_payload(hub)
    assert out["ok"]
    h = out["headline"]
    assert h["strict_pass_urls"] == 1
    assert h["scoreboard_claimed_absolute"] == 60 and h["claim_minus_proven"] == 59
    assert out["ledger_check"]["contradicted"] == 1 and out["ledger_check"]["pass_rows"] == 2
    assert out["crashes"]["runs_without_report"] == 1
    assert out["crashes"]["no_report_with_flight"] == 0
    assert out["crashes"]["no_report_log_only"] == 1
    assert len(out["regressions"]) == 1
    assert any("SCOREBOARD claims 60" in w for w in out["warnings"])
    lever = next(p for p in out["platforms"] if p["platform"] == "lever")
    assert lever["ready_flag_ever_true"] is False
    ch = out["charts"]
    assert "fail_pareto" in ch and "platform_mix" in ch and "outcome_mix" in ch
    assert ch["platform_mix"]["total_urls"] >= 2
    assert "crash_counts" in ch and ch["crash_counts"]["rows"]
    assert "daily_timeline" in ch


def test_crashes_flight_vs_log(tmp_path):
    hub = tmp_path / "orch_crash"
    _write(hub, "runs/ok", _base("https://jobs.lever.co/x/a", ready_for_review=False, filled_count=0))
    dead_f = hub / "runs" / "dead_f"
    dead_f.mkdir(parents=True)
    (dead_f / "flight.jsonl").write_text("{}\n", encoding="utf-8")
    dead_l = hub / "runs" / "dead_l"
    dead_l.mkdir(parents=True)
    (dead_l / "run.log").write_text("boom", encoding="utf-8")
    out = hive_stats.build_payload(hub)
    assert out["crashes"]["runs_without_report"] == 2
    assert out["crashes"]["no_report_with_flight"] == 1
    assert out["crashes"]["no_report_log_only"] == 1


def test_resolve_hub_rejects_traversal():
    assert hive_stats.resolve_hub("../..") is None
    assert hive_stats.resolve_hub("a/b") is None
    assert hive_stats.resolve_hub("..") is None

def test_build_charts_attempt_pareto_and_detail():
    taxonomy = [
        {"tag": "A", "label": "Alpha", "open_urls_now": 10, "fail_attempts": 20, "primary_attempts": 12,
         "urls_touched": 15, "share_pct": 40.0, "top_platforms": [{"platform": "workday", "n": 3}]},
        {"tag": "B", "label": "Beta", "open_urls_now": 0, "fail_attempts": 5, "primary_attempts": 2,
         "urls_touched": 4, "share_pct": 10.0, "top_platforms": []},
    ]
    ch = hive_stats.build_charts(taxonomy=taxonomy, platforms=[], best_by_url_classes={}, scored_urls=0)
    assert ch["attempt_pareto"]["rows"][0]["tag"] == "A"
    assert ch["attempt_pareto"]["fail_attempts_total"] == 25
    assert ch["pareto_detail"]["rows"][0]["top_platforms"][0]["platform"] == "workday"
