from fail_taxonomy import apply_midwizard_to_decision, classify_attempt, top_fix_class


def test_stuck_reason_classifies_fixable():
    out = classify_attempt(
        {"never_submit": True, "platform": "workday"},
        {"success": False, "verdict": "FAIL", "reasons": ["stuck_on_same_page"]},
    )
    assert out["code"] == "FAIL_STUCK"
    assert out["fixable"] is True


def test_unknown_verdict_defaults_to_fail_blank():
    out = classify_attempt(
        {"never_submit": True, "platform": "workday"},
        {"success": False, "verdict": "FAIL_UNKNOWN_CLASS", "reasons": []},
    )
    assert out["code"] == "FAIL_BLANK"
    assert out["fixable"] is True


def test_apply_demotes_success_for_wrong_value():
    decision = apply_midwizard_to_decision(
        {
            "never_submit": True,
            "platform": "workday",
            "wrong_value_fields": [{"type": "DEGREE", "shown": "A.A."}],
        },
        {"success": True, "verdict": "SUCCESS", "reasons": []},
    )
    assert decision["success"] is False
    assert decision["verdict"] == "FAIL_WRONG_VALUE"
    assert "fail_wrong_value" in [str(r).lower() for r in decision.get("reasons") or []]


def test_apply_demotes_success_for_thrash():
    decision = apply_midwizard_to_decision(
        {
            "never_submit": True,
            "platform": "workday",
            "thrash_events": [{"type": "HOW_HEARD", "attempts": 4}],
        },
        {"success": True, "verdict": "SUCCESS", "reasons": []},
    )
    assert decision["success"] is False
    assert decision["verdict"] == "FAIL_THRASH"
    assert "fail_thrash" in [str(r).lower() for r in decision.get("reasons") or []]


def test_top_fix_class_priority_order():
    counts = {
        "FAIL_BLANK": 9,
        "FAIL_MIDWIZARD": 2,
        "FAIL_THRASH": 3,
    }
    assert top_fix_class(counts) == "FAIL_MIDWIZARD"

