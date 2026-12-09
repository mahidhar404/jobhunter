from fail_taxonomy import classify_attempt


def test_safety_abort_when_submit_clicked():
    out = classify_attempt(
        {"submit_clicked": True, "never_submit": True},
        {"success": True, "verdict": "SUCCESS", "reasons": []},
    )
    assert out["code"] == "SAFETY_ABORT"
    assert out["fixable"] is False


def test_safety_abort_when_never_submit_false():
    out = classify_attempt(
        {"never_submit": False},
        {"success": False, "verdict": "FAIL", "reasons": []},
    )
    assert out["code"] == "SAFETY_ABORT"
    assert out["fixable"] is False


def test_blocked_defaults_reason_to_captcha():
    out = classify_attempt(
        {"never_submit": True},
        {"success": False, "verdict": "BLOCKED", "reasons": []},
    )
    assert out["code"] == "BLOCKED"
    assert out["signature"] == "BLOCKED:captcha"
    assert out["reasons"] == ["blocker:captcha"]


def test_fail_env_from_chromium_flag():
    out = classify_attempt(
        {"never_submit": True, "chromium_fail_fast": True},
        {"success": False, "verdict": "FAIL", "reasons": []},
    )
    assert out["code"] == "FAIL_ENV"
    assert out["fixable"] is False


def test_success_passthrough_non_fixable():
    out = classify_attempt(
        {"never_submit": True},
        {"success": True, "verdict": "SUCCESS", "reasons": []},
    )
    assert out["code"] == "SUCCESS"
    assert out["fixable"] is False

