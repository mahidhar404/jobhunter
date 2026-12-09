import sys
import asyncio
sys.path.insert(0, "scripts/fastfill")
import exp_workday_selectors as E


def test_aero_app_questions_dummy_answers():
    q1 = "Do you meet all of the minimum qualifications listed on the requisition for years of experience, education, clearance and skills?*"
    assert E._dummy_answer_for_wd_label(q1, {})[0] == "Yes"
    q2 = "This position requires the ability to obtain and maintain a security clearance, which is issued by the U.S. government. U.S. citizenship is required to obtain a security clearance. Can you meet this requirement?*"
    assert E._dummy_answer_for_wd_label(q2, {})[0] == "Yes"
    assert E._dummy_answer_for_wd_label("Please indicate your active clearance type. *", {})[0] == "None"
    assert E._dummy_answer_for_wd_label("Do you have Military/Government work experience? *", {})[0] == "No"
    assert "Master" in E._dummy_answer_for_wd_label("Degree*", {})[0]


def test_crowe_jit_consent_prefers_opt_out() -> None:
    answer = E._dummy_answer_for_wd_label(
        "Would you like to opt in or opt out of the Just-In-Time Notice for "
        "AI-assisted employment decision making?",
        {},
    )
    assert answer[0] == "Opt Out"


def test_jit_automated_screening_alias_prefers_opt_out() -> None:
    answer = E._dummy_answer_for_wd_label(
        "Do you opt in or opt out of automated resume screening for this role?",
        {},
    )
    assert answer[0] == "Opt Out"
    assert "Decline" in answer


class _FakeCheckbox:
    def __init__(self, *, label: str, group: str, gid: str = "", checked: bool = False):
        self._label = label
        self._group = group
        self._gid = gid
        self._checked = checked

    async def evaluate(self, _script):
        return {
            "label": self._label,
            "group": self._group,
            "gid": self._gid,
            "checked": self._checked,
            "vis": True,
        }

    async def scroll_into_view_if_needed(self, timeout=1500):
        return None

    async def check(self, timeout=2000, force=True):
        self._checked = True

    async def click(self, timeout=2000, force=True):
        self._checked = True

    async def is_checked(self):
        return self._checked


class _FakeCheckboxLocator:
    def __init__(self, rows):
        self._rows = rows

    async def count(self):
        return len(self._rows)

    def nth(self, idx):
        return self._rows[idx]


class _FakePage:
    def __init__(self, rows):
        self._rows = rows

    def locator(self, sel):
        assert sel == 'input[type="checkbox"]'
        return _FakeCheckboxLocator(self._rows)

    async def wait_for_timeout(self, _ms):
        return None


def test_crowe_and_danaher_checkbox_lessons_remain_wired() -> None:
    race_group = (
        "American Indian or Alaska Native Black or African American "
        "Not Specified Prefer not to answer"
    )
    rows = [
        _FakeCheckbox(
            label="Not Specified",
            group=race_group,
            gid="formField-race",
        ),
        _FakeCheckbox(
            label="I agree to the terms and conditions",
            group="Confirm Consent*",
            gid="formField-acceptTermsAndAgreements",
        ),
    ]
    phase = {}
    asyncio.run(E._fill_required_checkbox_groups(_FakePage(rows), phase))

    filled = phase.get("filled") or []
    assert filled, phase
    chosen = " | ".join(str(r.get("value") or "") for r in filled).lower()
    assert "not specified" in chosen, filled
    assert "agree" in chosen or "consent" in chosen, filled
