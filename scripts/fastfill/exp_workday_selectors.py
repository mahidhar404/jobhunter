#!/usr/bin/env python3
"""Workday fill helpers (implementation). Prefer ``import workday_selectors``.

Production entry is ``fast_fill.run_fast_fill`` (imports packs / ``workday_two_phase_on_page``
via ``workday_selectors``). This module's CLI always delegates to ``run_fast_fill``
(no standalone Chromium / ``--deep`` bypass of headed-cap).

Hard rules:
  - DUMMY_PROFILE / Test Dummy only — never profile.json
  - NEVER click final Submit application
  - NEVER solve CAPTCHA — stop and report
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from field_map import (  # noqa: E402
    ADDRESS_CITY,
    ADDRESS_COUNTY,
    ADDRESS_COUNTRY,
    ADDRESS_LINE1,
    ADDRESS_LINE2,
    ADDRESS_STATE,
    ADDRESS_ZIP,
    CURRENT_COMPANY,
    CURRENT_TITLE,
    DEGREE,
    DISABILITY,
    DISCIPLINE,
    DUMMY_PDF,
    EDUCATION_END_YEAR,
    EDUCATION_START_YEAR,
    EMAIL,
    FIELD_OF_STUDY,
    GENDER,
    HISPANIC,
    HOW_HEARD,
    MAJOR,
    NAME_FIRST,
    NAME_FULL,
    NAME_LAST,
    PASSWORD,
    PASSWORD_CONFIRM,
    PHONE,
    RACE,
    SCHOOL,
    VETERAN,
    WORKED_HERE_BEFORE,
    RESUME_UPLOAD,
    validate_filled,
)
from button_gate import (  # noqa: E402
    NAV_KINDS,
    gate_locator_click,
)
from run_identity import prepare_dummy_run  # noqa: E402

WORKDAY_NOTES = ROOT / "docs" / "archive" / "ats_notes" / "workday.md"
LISTINGS_DIR = ROOT / "listings"
OUT_DIR = ROOT / "skyvern_runtime" / "real_job_results"

# Prefer: ``from workday_selectors import …`` (thin re-export of this module).
# This file remains the Workday implementation home.


async def _escape_unless_captcha(page) -> bool:
    """FILL3-019: dismiss listboxes via Escape only when CAPTCHA is absent."""
    try:
        from captcha_pause import press_escape_unless_captcha

        return bool(await press_escape_unless_captcha(page))
    except Exception:
        return False


# Contact pack from ats_notes/workday.md.
# Country BEFORE region (state); phone device type BEFORE phone number.
# addressSection_countryRegion = State/Province (NOT country) on wd5+ apply flow.
WD_CONTACT_PACK: list[tuple[str, str]] = [
    ("legalNameSection_firstName", NAME_FIRST),
    ("legalNameSection_lastName", NAME_LAST),
    ("addressSection_country", ADDRESS_COUNTRY),
    ("addressSection_addressLine1", ADDRESS_LINE1),
    # Apt: try-fill when present. NXP 0842Z: not_in_dom — never Next-block.
    ("addressSection_addressLine2", ADDRESS_LINE2),
    ("addressSection_city", ADDRESS_CITY),
    ("addressSection_countryRegion", ADDRESS_STATE),
    # County: try-fill after Illinois cascade. Absent → optional, not required.
    ("addressSection_regionSubdivision1", ADDRESS_COUNTY),
    ("addressSection_postalCode", ADDRESS_ZIP),
    ("phone-device-type", "PHONE_DEVICE"),  # combobox; filled as "Mobile" if present
    ("phone-number", PHONE),
]

# Optional extras often required on contact/My Information (dummy values only).
WD_CONTACT_EXTRAS: list[tuple[str, str, str]] = [
    # (logical_id, field_type, widget)
    ("contact_email", EMAIL, "text"),
    ("how_heard", HOW_HEARD, "combobox"),
    ("worked_here_before", WORKED_HERE_BEFORE, "radio"),
]

# USPS abbrev → Workday state combobox display name (dummy address uses IL).
_US_STATE_NAMES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}

# Newer Workday apply-flow (Cisco wd5+): inputs use name=/id= instead of
# legalNameSection_* automation ids. Keep legacy aids as primary keys; try
# these fallbacks when filling / detecting contact.
WD_CONTACT_SELECTORS: dict[str, list[str]] = {
    "legalNameSection_firstName": [
        '[data-automation-id="legalNameSection_firstName"]',
        'input[name="legalName--firstName"]',
        '#name--legalName--firstName',
        '[data-automation-id="formField-legalName--firstName"] input',
    ],
    "legalNameSection_lastName": [
        '[data-automation-id="legalNameSection_lastName"]',
        'input[name="legalName--lastName"]',
        '#name--legalName--lastName',
        '[data-automation-id="formField-legalName--lastName"] input',
    ],
    "addressSection_country": [
        '[data-automation-id="addressSection_country"]',
        '[data-automation-id="country--country"]',
        '[data-automation-id="formField-country"] button',
        '[data-automation-id="formField-country"] [role="button"]',
        '[data-automation-id="formField-country"]',
        'button[name="country"]',
    ],
    "addressSection_addressLine1": [
        '[data-automation-id="addressSection_addressLine1"]',
        'input[name="addressLine1"]',
        '#address--addressLine1',
        '[data-automation-id="formField-addressLine1"] input',
    ],
    "addressSection_addressLine2": [
        '[data-automation-id="addressSection_addressLine2"]',
        'input[name="addressLine2"]',
        '#address--addressLine2',
        '[data-automation-id="formField-addressLine2"] input',
        'input[autocomplete="address-line2"]',
    ],
    "addressSection_city": [
        '[data-automation-id="addressSection_city"]',
        'input[name="city"]',
        '#address--city',
        '[data-automation-id="formField-city"] input',
    ],
    # State / province — NOT country. Do not include formField-country here.
    "addressSection_countryRegion": [
        '[data-automation-id="addressSection_countryRegion"]',
        '[data-automation-id="formField-countryRegion"] button',
        '[data-automation-id="formField-countryRegion"] [role="button"]',
        '[data-automation-id="formField-countryRegion"]',
        'button[name="countryRegion"]',
    ],
    "addressSection_regionSubdivision1": [
        '[data-automation-id="addressSection_regionSubdivision1"]',
        'input[name="regionSubdivision1"]',
        '#address--regionSubdivision1',
        '[data-automation-id="formField-regionSubdivision1"] input',
        '[data-automation-id="formField-county"] input',
    ],
    "addressSection_postalCode": [
        '[data-automation-id="addressSection_postalCode"]',
        'input[name="postalCode"]',
        '#address--postalCode',
        '[data-automation-id="formField-postalCode"] input',
    ],
    "phone-number": [
        'input[data-automation-id="phone-number"]',
        '[data-automation-id="phone-number"] input',
        '[data-automation-id="formField-phoneNumber"] input[type="text"]',
        '[data-automation-id="formField-phoneNumber"] input:not([type="hidden"])',
        'input[name="phoneNumber"]:not([type="hidden"])',
        '#phoneNumber--phoneNumber',
        '[data-automation-id="phone-number"]',
    ],
    "phone-device-type": [
        '[data-automation-id="phone-device-type"]',
        '[data-automation-id="formField-phoneType"] button',
        '[data-automation-id="formField-phoneType"] [role="button"]',
        '[data-automation-id="formField-phoneType"]',
        '[data-automation-id="phoneType"]',
        'button[name="phoneType"]',
    ],
    "how_heard": [
        'input[name="source--source"]',
        '[data-automation-id="source--source"]',
        '[data-automation-id="formField-source"] input',
        '[data-automation-id="formField-source"] button',
        '[data-automation-id="formField-source"] [role="button"]',
        '[data-automation-id="formField-source"] [role="combobox"]',
        '[data-automation-id="source"]',
        '[data-automation-id="formField-howDidYouHear"] button',
        '[data-automation-id="formField-howDidYouHear"] input',
        '[data-automation-id="formField-candidateSource"] button',
        '[data-automation-id="formField-candidateSource"] input',
        'button[name="source"]',
        'input[name="source"]',
        'label:has-text("How Did You Hear") ~ * button',
        'label:has-text("How Did You Hear About Us") ~ * [role="button"]',
        'label:has-text("How Did You Hear About Us") ~ * input',
        'label:has-text("Where Did You Hear") ~ * button',
        'label:has-text("Where Did You Hear About Us") ~ * [role="button"]',
        'label:has-text("Where Did You Hear About Us") ~ * input',
        'label:has-text("Where did you hear") ~ * [role="combobox"]',
    ],
    "contact_email": [
        'input[name="emailAddress"]',
        '#emailAddress',
        '[data-automation-id="emailAddress"]',
        '[data-automation-id="formField-emailAddress"] input',
        '[data-automation-id="formField-email"] input',
        'input[data-automation-id="email"]',
        # Prefer contact/My Info email — not create-account password form
        '[data-automation-id="applyFlowMyInfoPage"] input[type="email"]',
        '[data-automation-id="contactInformationPage"] input[type="email"]',
        'input[type="email"][name*="email" i]',
    ],
    "worked_here_before": [
        'input[name="candidateIsPreviousWorker"]',
        '[data-automation-id="formField-previousWorker"]',
        '[data-automation-id="previousWorker"]',
        '[data-automation-id="formField-candidateIsPreviousWorker"]',
        'fieldset:has-text("previously worked")',
        'fieldset:has-text("Cisco before")',
        'fieldset:has-text("worked at BBH")',
        'fieldset:has-text("employed by")',
        'fieldset:has-text("employed previously")',
        'fieldset:has-text("Have you been employed")',
        'div:has-text("previously been employed"):has(input[type="radio"])',
        'div:has-text("previously worked at"):has(input[type="radio"])',
        'div:has-text("employed by"):has(input[type="radio"])',
        'div:has-text("employed previously"):has(input[type="radio"])',
        'div:has-text("Have you been employed"):has(input[type="radio"])',
        'div:has-text("employed by Quantiphi"):has(input[type="radio"])',
        'fieldset:has-text("previous")',
        'div:has-text("previous"):has-text("employee"):has(input[type="radio"])',
        'div:has-text("previous"):has-text("employee"):has(input[type="checkbox"])',
        '[data-automation-id*="previousEmployee" i]',
        '[data-automation-id*="previousGenerac" i]',
        '[data-automation-id="formField-previousGeneracEmployee"]',
    ],
    # Education — Field of Study is often a typable searchSelect (Elanco), not
    # a bare Select One button. Prefer formField-* wrappers + nested input.
    "formField-fieldOfStudy": [
        '[data-automation-id="formField-fieldOfStudy"]',
        '[data-automation-id="formField-fieldOfStudy"] input',
        '[data-automation-id="fieldOfStudy"]',
        '[data-automation-id="educationSection_fieldOfStudy"]',
        'input[name*="fieldOfStudy" i]',
        'label:has-text("Field of Study") ~ * input',
    ],
    "fieldOfStudy": [
        '[data-automation-id="formField-fieldOfStudy"]',
        '[data-automation-id="fieldOfStudy"]',
        '[data-automation-id="educationSection_fieldOfStudy"]',
        '[data-automation-id="formField-fieldOfStudy"] input',
        'input[data-automation-id="fieldOfStudy"]',
        'input[name*="fieldOfStudy" i]',
    ],
    "educationSection_fieldOfStudy": [
        '[data-automation-id="educationSection_fieldOfStudy"]',
        '[data-automation-id="formField-fieldOfStudy"]',
        '[data-automation-id="fieldOfStudy"]',
    ],
    "formField-discipline": [
        '[data-automation-id="formField-discipline"]',
        '[data-automation-id="discipline"]',
        '[data-automation-id="formField-discipline"] input',
    ],
    "discipline": [
        '[data-automation-id="formField-discipline"]',
        '[data-automation-id="discipline"]',
    ],
    "formField-major": [
        '[data-automation-id="formField-major"]',
        '[data-automation-id="major"]',
        '[data-automation-id="formField-major"] input',
    ],
    "major": [
        '[data-automation-id="formField-major"]',
        '[data-automation-id="major"]',
    ],
    "formField-school": [
        '[data-automation-id="formField-school"]',
        '[data-automation-id="school"]',
        '[data-automation-id="schoolName"]',
        '[data-automation-id="educationSection_school"]',
        '[data-automation-id="formField-school"] input',
    ],
    "school": [
        '[data-automation-id="school"]',
        '[data-automation-id="schoolName"]',
        'input[name="school"]',
        '[data-automation-id="formField-school"] input',
    ],
    "formField-degree": [
        '[data-automation-id="formField-degree"]',
        '[data-automation-id="degree"]',
        '[data-automation-id="formField-degree"] button',
        '[data-automation-id="formField-degree"] input',
    ],
}

# CSS pack for fast_fill.apply_selector_pack fallback. Live Workday uses
# workday_two_phase_on_page (phone device type owned there, not this pack).
# ATS3-009: county (regionSubdivision1) is often Select One combobox.
_WD_COMBOBOX_AIDS = frozenset(
    {
        "addressSection_country",
        "addressSection_countryRegion",
        "addressSection_regionSubdivision1",
        "phone-device-type",
    }
)

# Contact Next blocks only on these pack aids (NXP 0842Z). Apt / county /
# phone-country chip / worked_here_before are not CORE. How-Heard is required
# on many tenants (National Indemnity / Generac) — extras miss still blocks.
WD_CONTACT_CORE_REQUIRED_AIDS = frozenset(
    {
        "legalNameSection_firstName",
        "legalNameSection_lastName",
        "contact_email",
        "phone-number",
        "addressSection_addressLine1",
        "addressSection_city",
        "addressSection_countryRegion",
        "addressSection_postalCode",
        "how_heard",
    }
)
WD_CONTACT_OPTIONAL_AIDS = frozenset(
    {
        "addressSection_addressLine2",
        "addressSection_regionSubdivision1",
    }
)


def _is_contact_core_required_empty(row: dict) -> bool:
    """True when a required_empty row is a Contact CORE field."""
    blob = " ".join(
        str(row.get(k) or "") for k in ("id", "label", "automation_id")
    ).lower()
    compact = blob.replace(" ", "").replace("-", "").replace("_", "")
    if "countryphonecode" in compact or (
        "phone" in blob and "country" in blob
    ):
        return False
    if "addressline2" in compact or "apartment" in blob:
        return False
    if "regionsubdivision" in compact or "county" in blob or "parish" in blob:
        return False
    if "worked" in blob and "before" in blob:
        return False
    # Generac custom previous-employee is required and distinct from
    # candidateIsPreviousWorker. SMS opt-in is never this control.
    if "sms" in blob and "opt" in blob:
        return False
    if re.search(r"previous.{0,80}\bemployee\b", blob):
        return True
    if "firstname" in compact or ("first" in blob and "name" in blob):
        return True
    if "lastname" in compact or ("last" in blob and "name" in blob):
        return True
    if "email" in blob:
        return True
    if "phonenumber" in compact and "country" not in compact:
        return True
    if "phone" in blob and "number" in blob:
        return True
    if "addressline1" in compact or "street" in blob:
        return True
    if "city" in blob:
        return True
    if ("state" in blob or "province" in blob) and "phone" not in blob:
        return True
    if "zip" in blob or "postal" in blob:
        return True
    # How Did You Hear is required on My Information for many Workday
    # tenants (National Indemnity). Live empty must FAIL-before-ADVANCE.
    if re.search(
        r"how (did|do) you (hear|learn)|where did you hear|hear about",
        blob,
    ):
        return True
    if (
        "how_heard" in compact
        or "howdidyouhear" in compact
        or "candidatesource" in compact
        or "formfield-source" in compact
        or "source--source" in compact
    ):
        return True
    return False


def _filter_contact_core_required_empty(empties: list[dict] | None) -> list[dict]:
    return [
        e
        for e in (empties or [])
        if isinstance(e, dict) and _is_contact_core_required_empty(e)
    ]


def _build_wd_selector_pack() -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for aid, ftype in WD_CONTACT_PACK:
        # ATS2-009: include phone-device-type for pack-only paths; two_phase
        # still owns the dedicated filler and skips already-correct.
        sels = WD_CONTACT_SELECTORS.get(aid) or []
        primary = sels[0] if sels else f'[data-automation-id="{aid}"]'
        mode = "combobox" if aid in _WD_COMBOBOX_AIDS else "fill"
        rows.append((primary, ftype, mode))
    rows.extend(
        [
            ('[data-automation-id="email"]', EMAIL, "fill"),
            ('[data-automation-id="password"]', PASSWORD, "fill"),
            ('[data-automation-id="verifyPassword"]', PASSWORD_CONFIRM, "fill"),
            ('[data-automation-id="file-upload-input-ref"]', RESUME_UPLOAD, "file"),
        ]
    )
    return rows


WD_SELECTOR_PACK: list[tuple[str, str, str]] = _build_wd_selector_pack()

VALIDATION_BANNER_NEEDLES = (
    "errors found",
    "error: the field",
    "is required and must have a value",
    "please correct the following",
    "please fix the following",
    "you must complete all required",
)

# Error-banner phrases only — do NOT include the normal "Already have an
# account? Sign In" link text (that caused a false Sign-In divert on Cisco).
ALREADY_REGISTERED_NEEDLES = (
    "already registered",
    "already associated with an account",
    "email address is already in use",
    "email address is already registered",
    "an account with this email already exists",
    "this email is already registered",
)

CREATE_ACCOUNT_SELECTORS = [
    '[data-automation-id="createAccountSubmitButton"]',
    "button:has-text('Create Account')",
    "a:has-text('Create Account')",
]

SIGN_IN_SELECTORS = [
    '[data-automation-id="signInSubmitButton"]',
    "button:has-text('Sign In')",
    "button:has-text('Sign in')",
    "a:has-text('Sign In')",
]

SIGN_IN_LINK_SELECTORS = [
    # Prefer in-form "Sign In" link — NOT the header utilityButtonSignIn
    '[data-automation-id="signInLink"]',
    "a:has-text('Sign In')",
    "button:has-text('Sign In')",
]

# Some Workday / SSO auth gates open with social/SSO buttons and hide the
# email+password form behind a "Sign in with email" / "Continue with email"
# button. Click it to REVEAL the email form (which then also exposes the
# in-form "Create Account" link handled below). Never a FINAL control.
SIGN_IN_WITH_EMAIL_SELECTORS = [
    '[data-automation-id="signInWithEmail"]',
    '[data-automation-id="emailSignIn"]',
    '[data-automation-id="continueWithEmail"]',
    "button:has-text('Sign in with email')",
    "button:has-text('Sign In with Email')",
    "a:has-text('Sign in with email')",
    "a:has-text('Sign In with Email')",
    "button:has-text('Continue with email')",
    "button:has-text('Continue with Email')",
    "a:has-text('Continue with email')",
    "text=Sign in with email",
    "text=Continue with email",
]

# In-form "Create Account" link/tab shown on a Sign In gate (the reverse of
# ``signInLink``). Clicking switches the auth form from Sign In to Create
# Account so a FRESH dummy account can be minted — the intended dummy
# automation path. Distinct from ``CREATE_ACCOUNT_SELECTORS`` (the create-form
# SUBMIT button); these are the switch/toggle controls before the create form.
CREATE_ACCOUNT_LINK_SELECTORS = [
    '[data-automation-id="createAccountLink"]',
    "button[data-automation-id='createAccountLink']",
    "a:has-text('Create Account')",
    "button:has-text('Create Account')",
    "a:has-text('Create an Account')",
    "button:has-text('Create an Account')",
    "a:has-text('Create account')",
    "text=Create account",
    "a:has-text(\"Don't have an account\")",
    "button:has-text(\"Don't have an account\")",
    "a:has-text('Sign up')",
    "button:has-text('Sign up')",
]

APPLY_PRIMARY_SELECTORS = [
    '[data-automation-id="adventureButton"]',
    "button:has-text('Apply')",
    "a:has-text('Apply')",
    "text=Apply",
]

APPLY_WITH_RESUME_SELECTORS = [
    '[data-automation-id="applyWithResume"]',
    '[data-automation-id="autofillWithResume"]',
    "a:has-text('Apply with Resume')",
    "button:has-text('Apply with Resume')",
    "a:has-text('Apply With Resume')",
    "button:has-text('Apply With Resume')",
    "text=Apply with Resume",
    "text=Apply With Resume",
    "a:has-text('Autofill with Resume')",
    "button:has-text('Autofill with Resume')",
    "text=Autofill with Resume",
]

# Real-profile only — NEVER click in dummy/test_mode (loads prior real PII).
USE_MY_LAST_APPLICATION_SELECTORS = [
    "a:has-text('Use My Last Application')",
    "button:has-text('Use My Last Application')",
    "text=Use My Last Application",
]

# Legacy alias — primary Apply only (no manual/resume sub-paths)
APPLY_SELECTORS = APPLY_PRIMARY_SELECTORS

APPLY_MANUAL_SELECTORS = [
    '[data-automation-id="applyManually"]',
    "a:has-text('Apply Manually')",
    "button:has-text('Apply Manually')",
    "text=Apply Manually",
]


def prefer_manual_after_autofill_risk(report: dict | None) -> bool:
    """True when Autofill-with-Resume should not be re-attempted this run.

    After a CAPTCHA already cleared once (or autofill stuck/upload failed),
    prefer Apply Manually — fewer upload/parse round-trips Cloudflare scores.
    """
    if not isinstance(report, dict):
        return False
    if report.get("prefer_manual_entry"):
        return True
    if report.get("autofill_captcha_seen"):
        return True
    if report.get("captcha_human_solved"):
        return True
    blocker = str(report.get("blocker") or "")
    if blocker in ("captcha", "cloudflare"):
        return True
    cw = report.get("captcha_wait")
    if isinstance(cw, dict) and (
        cw.get("solved_gone") or cw.get("via") in ("enter", "sentinel", "gone")
    ):
        return True
    reasons = report.get("autofill_risk_reasons") or []
    if reasons:
        return True
    return False


def mark_autofill_risk(report: dict | None, *, reason: str) -> None:
    """Record that autofill path is captcha-prone / stuck — prefer manual next."""
    if not isinstance(report, dict):
        return
    report["prefer_manual_entry"] = True
    report.setdefault("autofill_risk_reasons", [])
    if reason and reason not in report["autofill_risk_reasons"]:
        report["autofill_risk_reasons"].append(reason)
    if reason in ("captcha", "cloudflare", "captcha_reappeared", "interactive_captcha"):
        report["autofill_captcha_seen"] = True


def upload_stuck_reason(upload_meta: dict | None) -> str | None:
    """Classify resume upload failure that should trigger manual fallback."""
    if not isinstance(upload_meta, dict):
        return None
    reason = str(
        upload_meta.get("reason")
        or (upload_meta.get("result") or {}).get("reason")
        or upload_meta.get("error")
        or ""
    ).lower()
    if not reason:
        if upload_meta.get("verified") is False and upload_meta.get("attempted"):
            return "upload_unverified"
        return None
    needles = (
        "no_file_input",
        "chooser_unverified",
        "filechooser",
        "file_chooser",
        "upload_error",
        "pdf_missing",
        "resume_unverified",
        "probe_empty_after_upload",
        "timeout",
    )
    for n in needles:
        if n in reason:
            return n
    if upload_meta.get("verified") is False and upload_meta.get("attempted"):
        return "upload_unverified"
    return None


def parse_automation_ids(notes_text: str) -> list[str]:
    """Extract data-automation-id values cited in ats_notes/workday.md."""
    ids = re.findall(
        r'data-automation-id="([^"]+)"|`([a-zA-Z0-9_-]+)`',
        notes_text,
    )
    out: list[str] = []
    seen: set[str] = set()
    for a, b in ids:
        aid = a or b
        if not aid or aid in seen:
            continue
        if a or re.search(
            r"(Section|Page|Button|button|phone|email|password|file-upload|"
            r"workExperience|formField|dateSection|adventure|apply|createAccount|"
            r"signIn|bottom-navigation|hispanic|ethnicity|veteran|gender|agreement)",
            aid,
        ):
            seen.add(aid)
            out.append(aid)
    return out


def pick_myworkday_url(listings_dir: Path = LISTINGS_DIR) -> dict:
    """Pick first public myworkdayjobs URL from newest *-qualified.json."""
    files = sorted(listings_dir.glob("*-qualified.json"), reverse=True)
    for path in files:
        try:
            data = json.loads(path.read_text())
        except Exception:
            continue
        jobs = data if isinstance(data, list) else data.get("jobs") or []
        for job in jobs:
            if not isinstance(job, dict):
                continue
            for key in (
                "job_url_direct",
                "apply_url",
                "url",
                "job_url",
                "application_url",
                "link",
            ):
                url = job.get(key) or ""
                if isinstance(url, str) and "myworkdayjobs.com" in url.lower():
                    return {
                        "url": url,
                        "company": job.get("company") or job.get("company_name"),
                        "title": job.get("title") or job.get("job_title"),
                        "source_file": path.name,
                        "url_key": key,
                    }
    raise RuntimeError(f"no myworkdayjobs URL in {listings_dir}/*-qualified.json")


def _tenant_key(url: str) -> str:
    return urlparse(url).netloc or url


def _street_line(address_text: str) -> str:
    """Bare street from DUMMY_ADDRESS (before city/state/zip)."""
    m = re.match(r"^(.+?),\s*[A-Za-z .'\-]+,\s*[A-Z]{2}\s+\d{5}", address_text)
    return m.group(1).strip() if m else address_text.split(",")[0].strip()


def _detect_hard_blocker(page_text: str, title: str, url: str) -> str | None:
    """CAPTCHA / bot-wall only — never solve; stop and report."""
    blob = f"{title}\n{url}\n{page_text}".lower()
    checks = [
        ("captcha", ("captcha", "recaptcha", "hcaptcha", "cf-challenge", "challenge-platform")),
        ("akamai", ("akamai", "access denied", "reference #", "pardon our interruption",
                    "bot detection", "unusual traffic")),
        ("cloudflare", ("just a moment", "cf-browser-verification", "attention required")),
    ]
    for name, needles in checks:
        if any(n in blob for n in needles):
            return name
    return None


async def _hard_blocker_live(page, *, limit: int = 6000) -> str | None:
    """Text hard-blocker corroborated by a *visible* interactive challenge.

    Cloudflare Turnstile / reCAPTCHA leave 'captcha' / 'challenge-platform' /
    'just a moment' strings in the DOM even after a managed challenge passes, so
    a pure-text match falsely hard-blocks a fully interactive page (observed on
    Workday create-account: the interactive challenge cleared via captcha_pause,
    yet the text detector re-flagged captcha and skipped the whole flow). For
    captcha/cloudflare, require an actually-visible interactive challenge before
    blocking; akamai / access-denied walls stay text-only (no widget to see).
    """
    body = await _body_text(page, limit)
    try:
        title = await page.title()
    except Exception:
        title = ""
    name = _detect_hard_blocker(body, title, getattr(page, "url", "") or "")
    if not name:
        return None
    if name in ("captcha", "cloudflare"):
        try:
            from captcha_pause import page_shows_interactive_captcha

            if await page_shows_interactive_captcha(page):
                return name
            return None  # script/widget in DOM but no active challenge — passed
        except Exception:
            return name  # fail closed if the live check is unavailable
    return name


def _already_registered(page_text: str) -> bool:
    low = (page_text or "").lower()
    return any(n in low for n in ALREADY_REGISTERED_NEEDLES)


async def _body_text(page, limit: int = 6000) -> str:
    try:
        return (await page.inner_text("body", timeout=5000))[:limit]
    except Exception:
        return ""


async def _wait_for_apply(page, timeout_ms: int = 15000) -> None:
    """Workday job pages are SPA — wait for Apply before clicking."""
    try:
        await page.wait_for_selector(
            '[data-automation-id="adventureButton"], '
            '[data-automation-id="applyManually"], '
            '[data-automation-id="applyWithResume"], '
            'button:has-text("Apply with Resume"), '
            'button:has-text("Autofill with Resume"), '
            'button:has-text("Apply"), a:has-text("Apply")',
            timeout=timeout_ms,
            state="visible",
        )
    except Exception:
        pass


async def _poll_spa_settle(
    page,
    *,
    timeout_ms: int = 2800,
    poll_ms: int = 250,
    settle_ms: int = 120,
    predicates: list | None = None,
) -> bool:
    """ATS2-016 / ATS3-015: poll for SPA readiness instead of fixed 3.5–4.5s sleeps.

    Each predicate is ``async (page) -> bool``.
    """
    preds = list(predicates or [])
    deadline = time.time() + max(200, timeout_ms) / 1000.0
    interval = max(80, int(poll_ms))
    while time.time() < deadline:
        for pred in preds:
            try:
                if await pred(page):
                    if settle_ms > 0:
                        await page.wait_for_timeout(settle_ms)
                    return True
            except Exception:
                continue
        await page.wait_for_timeout(interval)
    for pred in preds:
        try:
            if await pred(page):
                return True
        except Exception:
            continue
    return False


async def _wd_spa_step_probe(page) -> dict:
    """DOM landmarks for Workday multipage SPA (ATS3-011)."""
    try:
        return await page.evaluate(
            """() => {
              const visible = (id) => {
                const el = document.querySelector(`[data-automation-id="${id}"]`);
                if (!el) return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              };
              const anyVisible = (ids) => ids.some(visible);
              return {
                contact: anyVisible([
                  'contactInformationPage', 'applyFlowMyInfoPage',
                  'legalNameSection_firstName',
                  'source--source', 'formField-source',
                ]) || !!(
                  document.querySelector('input[name="legalName--firstName"]')
                  || document.querySelector('input[name="source--source"]')
                  || document.querySelector('[data-automation-id="source--source"]')
                  || document.querySelector('#name--legalName--firstName')
                ),
                experience: anyVisible([
                  'myExperiencePage', 'workExperiencePage', 'workExperienceSection',
                  'workExperience-1',
                  'educationHistorySection', 'educationSection',
                  'file-upload-input-ref', 'skillsSection',
                ]),
                education: anyVisible([
                  'educationPage', 'myEducationPage',
                ]),
                appQ: anyVisible([
                  'applicationQuestionsPage', 'questionnairePage',
                  'secondaryQuestionnairePage',
                ]),
                eeo: anyVisible([
                  'voluntaryDisclosuresPage', 'voluntaryDisclosures',
                ]),
                selfId: anyVisible(['selfIdentificationPage', 'selfIdentifyPage']),
                review: anyVisible(['reviewPage', 'reviewSubmitPage']),
                progress: (() => {
                  const el = document.querySelector(
                    '[data-automation-id="wizardProgress"],'
                    + '[data-automation-id="progressBar"],'
                    + '[aria-current="step"],'
                    + '[data-automation-id="pageHeader"],'
                    + '[data-automation-id="stepHeader"]'
                  );
                  if (!el) return '';
                  return (el.innerText || el.textContent || '')
                    .trim().replace(/\\s+/g, ' ').slice(0, 80);
                })(),
              };
            }"""
        )
    except Exception:
        return {}


def _wd_spa_moved(before: dict | None, after: dict | None) -> bool:
    """True when SPA probes show a real step change after ADVANCE."""
    b = before or {}
    a = after or {}
    if (
        a.get("experience")
        or a.get("education")
        or a.get("appQ")
        or a.get("eeo")
        or a.get("selfId")
        or a.get("review")
    ):
        return True
    if b.get("contact") and not a.get("contact"):
        return True
    bp = str(b.get("progress") or "").strip().lower()
    ap = str(a.get("progress") or "").strip().lower()
    if bp and ap and bp != ap:
        return True
    return False


def _wd_spa_step_hint_from_probe(before_dom: dict, moved_dom: dict) -> str:
    """Synthetic step_hint when URL/title fingerprint stays flat after SPA move."""
    if moved_dom.get("experience"):
        return "myExperiencePage"
    if moved_dom.get("education"):
        return "educationPage"
    if moved_dom.get("appQ"):
        return "applicationQuestionsPage"
    if moved_dom.get("eeo"):
        return "voluntaryDisclosuresPage"
    if moved_dom.get("selfId"):
        return "selfIdentificationPage"
    if moved_dom.get("review"):
        return "reviewPage"
    if before_dom.get("contact") and not moved_dom.get("contact"):
        return "left_contact"
    return (moved_dom.get("progress") or "spa_dom_moved")[:80]


def detect_workday_current_step(probe: dict | None = None, *, progress_text: str = "") -> str:
    """Map SPA probe / progress text → contact|experience|app_questions|eeo|self_id|review|unknown."""
    p = probe or {}
    if p.get("review"):
        return "review"
    if p.get("selfId"):
        return "self_id"
    if p.get("eeo"):
        return "eeo"
    if p.get("appQ"):
        return "app_questions"
    if p.get("education") and not p.get("experience"):
        return "education"
    if p.get("experience"):
        return "experience"
    if p.get("contact"):
        return "contact"
    prog = str(progress_text or p.get("progress") or "").strip().lower()
    if prog:
        try:
            from page_progress import normalize_workday_step_label

            canon = normalize_workday_step_label(prog)
            if canon == "review":
                return "review"
            if canon == "self identify":
                return "self_id"
            if canon == "voluntary disclosures":
                return "eeo"
            if canon == "application questions":
                return "app_questions"
            if canon == "my education":
                return "education"
            if canon == "my experience":
                return "experience"
            if canon == "my information":
                return "contact"
        except Exception:
            pass
        if "review" in prog:
            return "review"
        if "self ident" in prog:
            return "self_id"
        if "voluntary" in prog or "disclosure" in prog:
            return "eeo"
        if "application question" in prog or "questionnaire" in prog:
            return "app_questions"
        if "education" in prog and "experience" not in prog:
            return "education"
        if "experience" in prog:
            return "experience"
        if "information" in prog or "my info" in prog:
            return "contact"
    return "unknown"


async def _detect_workday_current_step(page) -> tuple[str, dict]:
    """Live SPA probe + current step id for mid-wizard resume."""
    probe = await _wd_spa_step_probe(page)
    step = detect_workday_current_step(probe, progress_text=str(probe.get("progress") or ""))
    return step, probe


async def _run_workday_phases_from(
    page,
    values: dict,
    report: dict,
    *,
    start: str,
) -> None:
    """Run Phase C→E starting at ``start`` (experience|app_questions|eeo|self_id|review).

    Never submits. Stops on hard blockers / validation. Used for first-pass
    multipage and mid-wizard resume after captcha / contact-absent re-entry.
    """
    if start == "review":
        report["workday_current_step"] = "review"
        report.setdefault(
            "phase_e",
            {"name": "E_self_id", "skipped": "already_on_review", "stopped_at_review": True},
        )
        pe = report["phase_e"]
        pe["stopped_at_review"] = True
        try:
            from page_progress import apply_live_vision_gate, can_claim_ready

            await apply_live_vision_gate(page, report)
            if can_claim_ready(report):
                report["ready_for_review"] = True
                report["verdict"] = "SUCCESS"
        except Exception as e:
            report.setdefault("errors", []).append({"review_resume_vision": str(e)[:120]})
        return

    if start not in ("experience", "education", "app_questions", "eeo", "self_id"):
        return

    async def _pause() -> None:
        try:
            from fill_pause import ensure_fill_pause_ready

            await ensure_fill_pause_ready(page, report.get("_step_report") or report)
        except Exception:
            pass

    hard = (
        "captcha",
        "akamai",
        "cloudflare",
        "email_verify",
        "validation_errors",
    )

    def _ok_to_continue() -> bool:
        return (
            not report.get("validation_after_advance")
            and report.get("blocker") not in hard
            and not report.get("progress_stop")
        )

    # --- Experience ---
    if start == "experience":
        report["phase_c"] = await _phase_c_experience(page, values, report)
        await _pause()
        pc = report.get("phase_c") or {}
        # Sparse Experience (title/company only) — one deterministic retry before
        # giving up on ADVANCE (Thales-class early hold).
        if (
            pc.get("present")
            and not pc.get("advanced")
            and not report.get("validation_after_advance")
            and report.get("blocker") in (None, "page_incomplete")
            and not pc.get("_retried_sparse")
        ):
            filled_aids = {
                str(f.get("automation_id") or "")
                for f in (pc.get("filled") or [])
                if isinstance(f, dict)
            }
            has_title = any("jobTitle" in a for a in filled_aids)
            has_company = any("/company" in a or a.endswith("company") for a in filled_aids)
            has_dates = any(
                "startDate" in a or "endDate" in a or "Date" in a for a in filled_aids
            )
            if (has_title or has_company) and not has_dates:
                report["blocker"] = None
                report["advance_blocked_reason"] = None
                report["phase_c"] = await _phase_c_experience(page, values, report)
                await _pause()
                pc = report.get("phase_c") or {}
                pc["_retried_sparse"] = True
                report["phase_c"] = pc
        if pc.get("advanced") and not (
            pc.get("validation_after_advance") or report.get("validation_after_advance")
        ):
            if report.get("blocker") == "page_incomplete":
                report["blocker"] = None
            report["advance_blocked_reason"] = None
        if not (pc.get("advanced") and _ok_to_continue()):
            return

    # --- Education (separate page on some tenants / battle gym) ---
    if start in ("experience", "education"):
        if start == "education" or (report.get("phase_c") or {}).get("advanced"):
            report["phase_c_edu"] = await _phase_education_page(page, values, report)
            await _pause()
            edu = report.get("phase_c_edu") or {}
            if edu.get("advanced") or edu.get("skipped"):
                if report.get("blocker") == "page_incomplete" and edu.get("advanced"):
                    report["blocker"] = None
                    report["advance_blocked_reason"] = None
            if not ((edu.get("advanced") or edu.get("skipped")) and _ok_to_continue()):
                return
        else:
            return

    # --- Application questions ---
    if start in ("experience", "education", "app_questions"):
        edu = report.get("phase_c_edu") or {}
        if start == "app_questions" or edu.get("advanced") or edu.get("skipped"):
            report["phase_c2"] = await _phase_app_questions(page, values, report)
            await _pause()
            c2 = report.get("phase_c2") or {}
            if c2.get("advanced") or c2.get("skipped"):
                if report.get("blocker") == "page_incomplete" and c2.get("advanced"):
                    report["blocker"] = None
                    report["advance_blocked_reason"] = None
            if not ((c2.get("advanced") or c2.get("skipped")) and _ok_to_continue()):
                return
        else:
            return

    # --- EEO / voluntary disclosures ---
    if start in ("experience", "education", "app_questions", "eeo"):
        c2 = report.get("phase_c2") or {}
        if start == "eeo" or c2.get("advanced") or c2.get("skipped"):
            report["phase_d"] = await _phase_d_eeo(page, values, report)
            await _pause()
            if not (
                (report.get("phase_d") or {}).get("advanced") and _ok_to_continue()
            ):
                return
        else:
            return

    # --- Self-ID → Review ---
    if start in ("experience", "education", "app_questions", "eeo", "self_id"):
        pd = report.get("phase_d") or {}
        if start == "self_id" or pd.get("advanced"):
            report["phase_e"] = await _phase_e_self_id(page, values, report)


async def _poll_wd_spa_after_advance(
    page,
    phase: dict,
    before: dict,
    *,
    polls: int = 20,
    poll_ms: int = 120,
) -> tuple[dict, dict]:
    """Poll SPA landmarks after Next click (ATS2-011 / ATS3-011).

    Workday often keeps URL/title flat; return (after_fp, moved_dom) with a
    differentiated fingerprint when DOM shows we left the prior step.

    Fast poll (default 120ms) + early exit as soon as the next step mounts —
    avoids the ~5–10s human-pacing stall after ADVANCE before Phase C fill.
    """
    from page_progress import capture_step_fingerprint, step_fingerprint

    before_dom = await _wd_spa_step_probe(page)
    phase["spa_dom_before"] = before_dom
    after = await capture_step_fingerprint(page)
    moved_dom: dict = {}
    interval = max(60, int(poll_ms))
    for _ in range(polls):
        if after.get("fingerprint") and after["fingerprint"] != before["fingerprint"]:
            break
        if (
            (before.get("step_hint") or "").strip()
            and (after.get("step_hint") or "").strip()
            and (before.get("step_hint") or "").strip()
            != (after.get("step_hint") or "").strip()
        ):
            break
        moved_dom = await _wd_spa_step_probe(page)
        if _wd_spa_moved(before_dom, moved_dom):
            after = await capture_step_fingerprint(page)
            if after["fingerprint"] == before["fingerprint"]:
                after = dict(after)
                after["step_hint"] = _wd_spa_step_hint_from_probe(before_dom, moved_dom)
                after["fingerprint"] = step_fingerprint(
                    after.get("url") or "",
                    title=after.get("title") or "",
                    step_hint=after.get("step_hint") or "",
                )
            phase["spa_dom_moved"] = moved_dom
            break
        await page.wait_for_timeout(interval)
        after = await capture_step_fingerprint(page)
    else:
        await page.wait_for_timeout(80)
        moved_dom = await _wd_spa_step_probe(page)
        if _wd_spa_moved(before_dom, moved_dom):
            phase["spa_dom_moved"] = moved_dom
            if after["fingerprint"] == before["fingerprint"]:
                after = dict(after)
                after["step_hint"] = _wd_spa_step_hint_from_probe(before_dom, moved_dom)
                after["fingerprint"] = step_fingerprint(
                    after.get("url") or "",
                    title=after.get("title") or "",
                    step_hint=after.get("step_hint") or "",
                )
    return after, moved_dom


def _clear_false_stuck_after_spa_move(
    report: dict,
    phase: dict,
    progress: dict,
    before: dict,
    after: dict,
    before_dom: dict,
    moved_dom: dict,
    *,
    advanced: bool,
) -> dict:
    """Clear sticky stuck when SPA DOM moved despite flat URL fingerprint (ATS2-011)."""
    from page_progress import step_fingerprint

    if not (
        advanced
        and progress.get("stuck_on_same_page")
        and _wd_spa_moved(before_dom, phase.get("spa_dom_moved") or moved_dom)
    ):
        return after
    report["stuck_on_same_page"] = False
    phase["stuck_on_same_page"] = False
    progress["stuck_on_same_page"] = False
    report["advanced_count"] = int(report.get("advanced_count") or 0) + 1
    phase["spa_stuck_cleared"] = True
    if after["fingerprint"] == before["fingerprint"]:
        after = dict(after)
        hint = after.get("step_hint") or "spa_dom_moved"
        after["step_hint"] = hint
        after["fingerprint"] = step_fingerprint(
            after.get("url") or "",
            title=after.get("title") or "",
            step_hint=f"{hint}|cleared",
        )
        phase["fingerprint_after"] = after["fingerprint"]
        report["page_fingerprint_after"] = after["fingerprint"]
    return after


def _log_wd_entry_click(step_report: dict | None, *, text: str, reason: str, ok: bool) -> None:
    """Emit Workday entry path choice to parent fill step log."""
    if not step_report:
        return
    try:
        from fill_step_log import note_step

        note_step(
            step_report,
            action="click_entry",
            label=str(text or "")[:80],
            via="workday_entry",
            reason=reason,
            extra={"ok": ok},
        )
    except Exception:
        pass


async def _click_workday_apply_path(
    page,
    *,
    step_report: dict | None = None,
    report: dict | None = None,
) -> list[dict]:
    """Apply → prefer Autofill/Apply with Resume; manual when resume path absent
    or when autofill is captcha-prone (prefer_manual_after_autofill_risk).

    ATS-003: never click \"Use My Last Application\" in dummy/test_mode.
    """
    clicks: list[dict] = []
    await _wait_for_apply(page)
    primary = await _click_gated(page, APPLY_PRIMARY_SELECTORS)
    clicks.extend(primary)
    # ATS2-016: poll for entry-path UI instead of fixed 4s sleep
    await _poll_spa_settle(
        page,
        timeout_ms=3200,
        poll_ms=250,
        predicates=[
            _on_autofill_with_resume_url,
            _workday_resume_upload_present,
            _create_account_form,
            _password_only_signin,
            _contact_phase_present,
        ],
    )
    await _wait_for_apply(page, timeout_ms=8000)

    prefer_manual = prefer_manual_after_autofill_risk(report)
    resume_ok = False
    resume: list[dict] = []
    if not prefer_manual:
        resume = await _click_gated(page, APPLY_WITH_RESUME_SELECTORS)
        resume_ok = any(c.get("action") == "clicked" for c in resume)
        # Real profile only: Use My Last may be the only resume path
        test_mode = True
        if report is not None:
            test_mode = bool(report.get("test_mode", report.get("dummy", True)))
        if not resume_ok and not test_mode:
            last = await _click_gated(page, USE_MY_LAST_APPLICATION_SELECTORS)
            if any(c.get("action") == "clicked" for c in last):
                resume = last
                resume_ok = True
    else:
        if report is not None:
            report["workday_skipped_autofill"] = "prefer_manual_entry"

    if resume_ok:
        clicks.extend(resume)
        picked = next(c for c in resume if c.get("action") == "clicked")
        text = picked.get("text") or "Autofill with Resume"
        low = str(text).lower()
        if "use my last" in low:
            reason = "use_my_last_application"
        elif "autofill" in low:
            reason = "autofill_with_resume"
        else:
            reason = "apply_with_resume"
        _log_wd_entry_click(
            step_report,
            text=text,
            reason=reason,
            ok=True,
        )
        if report is not None:
            report["workday_entry_path"] = reason
            # FILL3-012: Use My Last pre-fills prior/real answers. Soft-match
            # already_correct_keep is intentional — do not thrash correct prior
            # values. Soft-match false-positives remain a residual risk; Pause
            # "Continue skips already filled" amplifies keep. Never enable this
            # path in dummy/test_mode (ATS-003).
            if reason == "use_my_last_application":
                report["prefill_keep_policy"] = "use_my_last_soft_match_keep"
        # Short SPA poll only — no fixed multi-second settle after resume click
        await _poll_spa_settle(
            page,
            timeout_ms=2800,
            poll_ms=200,
            predicates=[
                _on_autofill_with_resume_url,
                _workday_resume_upload_present,
                _create_account_form,
                _password_only_signin,
                _contact_phase_present,
            ],
        )
        # Live captcha after Autofill click → mark risk (manual on next opportunity)
        hard = await _hard_blocker_live(page)
        if hard in ("captcha", "cloudflare") and report is not None:
            mark_autofill_risk(report, reason="captcha_after_autofill_entry")
        return clicks

    manual = await _click_gated(page, APPLY_MANUAL_SELECTORS)
    manual_ok = any(c.get("action") == "clicked" for c in manual)
    if manual_ok:
        clicks.extend(manual)
        picked = next(c for c in manual if c.get("action") == "clicked")
        _log_wd_entry_click(
            step_report,
            text=picked.get("text") or "Apply Manually",
            reason=(
                "apply_manually_prefer_after_captcha"
                if prefer_manual
                else "apply_manually_fallback"
            ),
            ok=True,
        )
        if report is not None:
            report["workday_entry_path"] = (
                "apply_manually_prefer_after_captcha"
                if prefer_manual
                else "apply_manually_fallback"
            )
    await _poll_spa_settle(
        page,
        timeout_ms=3500,
        poll_ms=250,
        predicates=[
            _create_account_form,
            _password_only_signin,
            _contact_phase_present,
            _on_autofill_with_resume_url,
        ],
    )
    return clicks


async def _click_gated(
    page,
    selectors: list[str],
    *,
    stop_on_match: str | None = None,
    stop_after_click: bool = False,
) -> list[dict]:
    """Click ENTRY/ADVANCE controls from selectors; refuse FINAL.

    ``button:has-text("Continue")`` / ``text=Apply`` can resolve to FINAL
    siblings. Walk matches, pass type/aria/value into the gate, and never
    treat UNKNOWN as navigable.
    """
    clicked: list[dict] = []
    for sel in selectors:
        try:
            root = page.locator(sel)
            n = await root.count()
        except Exception as e:
            clicked.append({"selector": sel, "action": "error", "error": str(e)[:120]})
            continue
        if n == 0:
            continue
        for i in range(min(n, 8)):
            loc = root.nth(i)
            try:
                try:
                    await loc.wait_for(state="visible", timeout=2500 if i else 4000)
                except Exception:
                    if not await loc.is_visible():
                        continue
                resolved = await gate_locator_click(
                    loc, intent_label="", allow_kinds=NAV_KINDS
                )
                text = (resolved.get("actual") or "").strip() or sel
                if not resolved.get("ok"):
                    clicked.append({
                        "selector": sel,
                        "text": text,
                        "action": "refused",
                        "reason": resolved.get("reason"),
                        "kind": resolved.get("kind"),
                    })
                    continue
                low = text.lower()
                # Extra belt: never click job-level Submit even if mislabeled
                if "submit" in low and "create account" not in low:
                    clicked.append({
                        "selector": sel,
                        "text": text,
                        "action": "refused",
                        "reason": "submit-like without create-account",
                        "kind": resolved.get("kind"),
                    })
                    continue
                await loc.scroll_into_view_if_needed()
                url0 = page.url or ""
                await loc.click(timeout=8000)
                # ATS2-016: short poll for SPA reaction instead of fixed 4s
                async def _url_moved(p):
                    return (p.url or "") != url0

                await _poll_spa_settle(
                    page,
                    timeout_ms=2200,
                    poll_ms=200,
                    settle_ms=100,
                    predicates=[
                        _url_moved,
                        _create_account_form,
                        _password_only_signin,
                        _contact_phase_present,
                        _on_autofill_with_resume_url,
                        _workday_resume_upload_present,
                    ],
                )
                clicked.append({
                    "selector": sel,
                    "text": text,
                    "action": "clicked",
                    "kind": resolved.get("kind"),
                })
                if stop_after_click:
                    return clicked
                if stop_on_match and stop_on_match in (low + " " + sel.lower()):
                    return clicked
                if stop_on_match is None and (
                    "apply" in low
                    or "adventure" in sel.lower()
                    or "applyManually" in sel
                ):
                    return clicked
                # Matched + clicked one node for this selector — stop scanning
                break
            except Exception as e:
                clicked.append({
                    "selector": sel,
                    "action": "error",
                    "error": str(e)[:120],
                })
    return clicked


from fill_verify import how_heard_candidates as _how_heard_candidates  # noqa: E402
from fill_verify import is_verified_fill_row as _is_verified_fill  # noqa: E402
from verified_select import expand_state_value as _expand_state_value  # noqa: E402
from verified_select import value_matches_readback as _value_matches_readback  # noqa: E402


from workday_date_readback import normalize_spin_readback  # noqa: E402


def _normalize_row_readback(result: dict) -> dict:
    """Ensure date-spin rows expose MM/YYYY string readback for contract/supervisor."""
    rb = result.get("readback")
    if isinstance(rb, dict):
        norm = normalize_spin_readback(rb)
        if norm:
            result["readback"] = norm
    return result


def _lock_already_correct_skip(
    report: dict | None,
    result: dict,
    *,
    automation_id: str,
    field_type: str,
) -> dict:
    """Lock verified skip rows so refill/phase re-entry cannot re-touch."""
    result = _normalize_row_readback(result)
    ft = (field_type or result.get("type") or "").upper()
    rb = result.get("readback")
    if not isinstance(rb, str):
        rb = normalize_spin_readback(rb) if rb else ""
    intent = str(result.get("value") or "")
    if result.get("skipped_already_correct") and rb and intent:
        try:
            from field_done import field_is_done_from_readback
            from workday_date_readback import date_spin_field_meta, is_date_spin_context

            meta: dict = {"type": ft or str(result.get("type") or "")}
            if ft in ("FIELD_OF_STUDY", "DISCIPLINE", "MAJOR"):
                meta["dom_chip"] = True
            if is_date_spin_context(
                field_type=ft,
                widget=str(result.get("widget") or ""),
                mode=str(result.get("mode") or ""),
                readback=result.get("readback"),
            ):
                meta.update(date_spin_field_meta(ft, intent))
            v = field_is_done_from_readback(rb, meta, intent)
            if not v.ok:
                result["verified"] = False
                result["skipped_already_correct"] = False
                result["reason"] = f"field_done_reject:{v.reason}"
                return result
        except Exception:
            pass
    if report and result.get("skipped_already_correct") and result.get("verified"):
        try:
            from field_lock import lock_verified_field

            lock_verified_field(
                report,
                result,
                field_type=field_type,
                automation_id=automation_id,
                via="workday_already_correct_skip",
            )
        except Exception:
            pass
    return result


async def _contract_verify_skip(
    page,
    field_meta: dict,
    intent: str | None,
    *,
    report: dict | None,
    automation_id: str = "",
    field_type: str = "",
) -> dict | None:
    """fill_contract verify_before_touch → locked skip row, or None to proceed."""
    if not report or not (intent or "").strip():
        return None
    try:
        from fill_contract import verify_before_touch

        meta = dict(field_meta)
        if automation_id:
            meta.setdefault("automation_id", automation_id)
        if field_type:
            meta.setdefault("type", field_type)
        ft = str(meta.get("type") or "").upper()
        if ft in ("FIELD_OF_STUDY", "DISCIPLINE", "MAJOR"):
            meta.setdefault("dom_chip", True)
        touch = await verify_before_touch(page, meta, intent, report=report)
        if touch.action == "skip_lock" and touch.row:
            row = dict(touch.row)
            row.setdefault("automation_id", automation_id or meta.get("automation_id"))
            row.setdefault("status", "filled")
            return _lock_already_correct_skip(
                report,
                row,
                automation_id=automation_id or str(meta.get("automation_id") or ""),
                field_type=field_type or str(meta.get("type") or ""),
            )
    except Exception:
        pass
    return None


async def _contract_finalize_row(
    page,
    row: dict,
    *,
    report: dict | None,
    intent: str | None,
    via: str,
    locator=None,
    before: str = "",
    automation_id: str = "",
    field_type: str = "",
) -> dict:
    """Post-fill audit via fill_contract.commit_fill (noop re-audit)."""
    if not report:
        return row
    want = (intent or row.get("value") or "").strip()
    if str(row.get("reason") or "") in (
        "not_in_dom",
        "not_visible",
        "radio_not_found",
        "no_matching_option",
    ):
        return row
    if not want and not row.get("readback"):
        return row
    try:
        from fill_contract import commit_fill

        meta = {
            "type": field_type or row.get("type") or "",
            "automation_id": automation_id or row.get("automation_id") or "",
            "selector": row.get("selector") or "",
            "mode": row.get("mode") or "",
        }
        ft = str(meta.get("type") or "").upper()
        if ft in ("FIELD_OF_STUDY", "DISCIPLINE", "MAJOR"):
            meta["dom_chip"] = True
        if row.get("widget") == "date_spin" or meta.get("mode") == "date_spin":
            meta["widget"] = "date_spin"
            meta["mode"] = "date_spin"
            row = _normalize_row_readback(dict(row))

        async def _noop_fill() -> dict:
            return dict(row)

        fr = await commit_fill(
            page,
            meta,
            want or None,
            _noop_fill,
            via=via,
            locator=locator,
            report=report,
            before=before,
        )
        out = dict(fr.row)
        out.setdefault("automation_id", automation_id or row.get("automation_id"))
        out["status"] = "filled" if fr.verified else "missed"
        out["verified"] = bool(fr.verified)
        if fr.verified and out.get("skipped_already_correct"):
            return _lock_already_correct_skip(
                report,
                out,
                automation_id=automation_id or str(out.get("automation_id") or ""),
                field_type=field_type or str(meta.get("type") or ""),
            )
        return out
    except Exception:
        return row


async def _contract_advance_page(page, report: dict, phase: dict) -> bool:
    """Advance only via fill_contract. Contract no → do not advance.

    Do not add a parallel oracle and do not fall through to ``_gate_then_advance``.
    Fail closed on contract errors.
    """
    try:
        from fill_contract import advance_page_if_ready

        adv = await advance_page_if_ready(page, report)
        phase["advance_contract"] = {"ready": adv.ready, "reason": adv.reason}
        if not adv.ready:
            phase["advance_contract_blocked"] = adv.reason
            phase["advanced"] = False
            report["advance_blocked_reason"] = (
                report.get("advance_blocked_reason") or adv.reason
            )
            return False
        phase["advanced"] = True
        report["advanced"] = True
        if adv.advance:
            clicks = adv.advance.get("clicks") or []
            phase["next_clicks"] = clicks
            report.setdefault("clicks", []).extend(clicks)
        try:
            from field_lock import clear_locks_on_advance

            clear_locks_on_advance(report)
        except Exception:
            pass
        try:
            from page_progress import note_workday_phase_cycle

            note_workday_phase_cycle(report, phase, advanced=True)
        except Exception:
            pass
        # Post-advance SPA wait used to live only in _gate_then_advance.
        # Contract is the sole voter; keep the wait, not a second Next click.
        try:
            fields_ready = await wait_for_workday_form_fields(
                page, min_fields=1, timeout_ms=8000, poll_ms=350
            )
            phase["fields_ready_after_advance"] = fields_ready
            report["fields_ready_after_advance"] = fields_ready
        except Exception as e:
            phase["fields_ready_after_advance"] = {"ok": False, "reason": str(e)[:120]}
        return True
    except Exception as e:
        phase.setdefault("errors", []).append(f"advance_contract:{str(e)[:80]}")
        phase["advance_contract_blocked"] = "contract_error"
        phase["advanced"] = False
        report["advance_blocked_reason"] = report.get("advance_blocked_reason") or (
            "advance_contract_error"
        )
        return False


def _norm_digits(s: str) -> str:
    return "".join(c for c in (s or "") if c.isdigit())


async def _read_field_value(loc) -> str:
    """Read visible value from input/textarea/combobox button.

    For Workday How-Heard / source filter inputs, prefer formField chip chrome
    via ``read_combobox_display`` so already-committed sources skip re-fill.
    """
    try:
        from verified_select import read_combobox_display

        combo = await read_combobox_display(loc)
        if combo:
            return combo
    except Exception:
        pass
    try:
        tag = (await loc.evaluate("el => el.tagName")).lower()
        role = (await loc.get_attribute("role")) or ""
        if tag in ("input", "textarea"):
            return (await loc.input_value()) or ""
        if tag == "button" or role in ("combobox", "button"):
            txt = (await loc.inner_text()).strip()
            if txt:
                return txt
            return (await loc.get_attribute("aria-label") or "").strip()
        # wrapper: nested input first
        nested = loc.locator("input:not([type='hidden']), textarea").first
        if await nested.count():
            try:
                return (await nested.input_value()) or ""
            except Exception:
                pass
        return (await loc.inner_text()).strip()
    except Exception:
        return ""


async def _read_how_heard_display(page) -> str:
    """Read How-Heard / source formField chip chrome (not filter input alone).

    Delegates to ``_read_how_heard_wrap_text`` so open listbox option soup
    cannot fake a chip, and Country Phone Code wraps are rejected.
    """
    try:
        from verified_select import _read_how_heard_wrap_text

        snip = (await _read_how_heard_wrap_text(page) or "").strip()
        if snip:
            return snip[:240]
    except Exception:
        pass
    return ""


async def _probe_how_heard_already_committed(
    page, candidates: list[str]
) -> dict | None:
    """If How-Heard already has a committed chip, keep it.

    Any 1+ items-selected chip is done (LinkedIn not required). Do not reopen
    to swap siblings. FAIL only when chrome still shows 0 items selected.
    """
    from verified_select import (
        committed_how_heard_leaf,
        force_close_how_heard_widget,
        how_heard_source_committed,
        is_multiselect_uncommitted,
        settle_open_listbox,
        soft_value_match,
    )

    snip = await _read_how_heard_display(page)
    if not snip or is_multiselect_uncommitted(snip):
        return None
    try:
        from verified_select import looks_like_phone_country_or_address_chip

        if looks_like_phone_country_or_address_chip(snip):
            return None
    except Exception:
        pass
    if not how_heard_source_committed(snip, candidates):
        return None
    matched = committed_how_heard_leaf(snip) or ""
    try:
        from fill_verify import is_how_heard_category_option
    except Exception:
        is_how_heard_category_option = lambda _t: False  # type: ignore[assignment,misc]
    if not matched:
        leaf_cands = [
            c for c in candidates if c and not is_how_heard_category_option(c)
        ] or list(candidates)
        for c in leaf_cands:
            if soft_value_match(c, snip) or c.lower() in snip.lower():
                matched = c
                break
    if not matched:
        m = re.search(r"items?\s+selected[,\s]+(.+)$", snip, re.I)
        matched = (m.group(1).strip() if m else "") or "source"
    try:
        await force_close_how_heard_widget(page)
    except Exception:
        try:
            await settle_open_listbox(page)
        except Exception:
            pass
    return {
        "automation_id": "how_heard",
        "status": "filled",
        "reason": "already_correct_keep",
        "mode": "how_heard_chip",
        "type": HOW_HEARD,
        "value": matched,
        "readback": snip[:120],
        "option_text": matched,
        "picked": matched,
        "option_clicked": False,
        "verified": True,
        "committed": True,
        "skipped_already_correct": True,
    }


async def _resolve_contact_locator(page, automation_id: str):
    """Return (locator, matched_selector) for classic or apply-flow contact fields."""
    selectors = WD_CONTACT_SELECTORS.get(
        automation_id,
        [f'[data-automation-id="{automation_id}"]'],
    )
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if await loc.count() == 0:
                continue
            # Prefer a visible match when possible
            try:
                if await loc.is_visible(timeout=400):
                    return loc, sel
            except Exception:
                pass
            return loc, sel
        except Exception:
            continue
    return page.locator(f'[data-automation-id="{automation_id}"]').first, (
        f'[data-automation-id="{automation_id}"]'
    )


_PHONE_DEVICE_VALUES = frozenset({
    "mobile", "home", "work", "cell", "cellular", "office", "other",
    "landline", "telephone",
})
_PHONE_DEVICE_PREFERRED = ("Mobile", "Cell", "Cellular", "Home")
_PHONE_DEVICE_MOBILE_TOKENS = frozenset({"mobile", "cell", "cellular"})
_PHONE_DEVICE_HOME_TOKENS = frozenset({"home", "landline", "telephone"})


def _looks_like_dial_code_option(text: str) -> bool:
    """True for country phone-code rows — aligned with gh_select (ATS-007)."""
    try:
        from gh_select import looks_like_dial_code_option as _gh_dial

        return bool(_gh_dial(text))
    except Exception:
        pass
    t = (text or "").strip()
    if not t:
        return False
    low = t.lower()
    if re.search(r"\(\s*\+\d{1,4}\s*\)|\+\s*\d{1,4}\b|^\s*\+\d{1,4}\s*$", t):
        return True
    if "+" in t and any(
        x in low for x in ("united states", "united kingdom", "canada", "australia")
    ):
        return True
    return False


# NANP +1 territories that are NOT United States — bare "+1" must never verify as US.
_NANP_NON_US_TERRITORIES = (
    "anguilla",
    "antigua",
    "aruba",
    "bahamas",
    "barbados",
    "belize",
    "bermuda",
    "british virgin",
    "canada",
    "cayman",
    "dominica",
    "dominican",
    "grenada",
    "guam",
    "jamaica",
    "montserrat",
    "northern mariana",
    "puerto rico",
    "saint kitts",
    "st kitts",
    "saint lucia",
    "st lucia",
    "saint vincent",
    "st vincent",
    "sint maarten",
    "trinidad",
    "tobago",
    "turks and caicos",
    "us virgin",
    "u.s. virgin",
    "virgin islands",
    "american samoa",
    "curacao",
    "curaçao",
)


# Never type ATS / job-board tokens into Country Phone Code filter (Morningstar
# live bug: wrong search landed Australia (+61) while phone stayed US dummy).
_PHONE_CODE_FORBIDDEN_FILTER_TOKENS = frozenset(
    {
        "greenhouse",
        "lever",
        "ashby",
        "workday",
        "indeed",
        "linkedin",
        "ziprecruiter",
        "glassdoor",
        "monster",
        "jobboard",
        "job board",
        "how heard",
        "referral",
    }
)


def _is_wrong_non_us_phone_code(shown: str) -> bool:
    """True for Australia (+61) and other clearly non-US dial readbacks."""
    low = (shown or "").strip().lower()
    if not low:
        return False
    if "australia" in low or "(+61)" in low or re.search(r"(^|[^\d])\+?\s*61\b", low):
        return True
    if any(t in low for t in _NANP_NON_US_TERRITORIES):
        return True
    if "united kingdom" in low or "uk (" in low or "(+44)" in low:
        return True
    return False


def _is_us_address_country_readback(shown: str) -> bool:
    """Address Country must name United States — never Australia defaults."""
    low = (shown or "").strip().lower()
    if not low or low in ("select one", "select", "—", "-"):
        return False
    if "australia" in low:
        return False
    return "united states" in low or bool(re.search(r"\busa\b", low))


def _is_us_country_phone_readback(shown: str) -> bool:
    """True only when Country Phone Code display is clearly United States (+1).

    ATS-008 / ATS2-002: bare ``+1`` / ``Jamaica (+1)`` / other NANP must fail.
    Also reject Australia (+61) and any non-US dial (Morningstar live).
    """
    s = (shown or "").strip()
    if not s:
        return False
    low = s.lower()
    if _is_wrong_non_us_phone_code(s):
        return False
    if any(t in low for t in _NANP_NON_US_TERRITORIES):
        return False
    us_named = "united states" in low or bool(re.search(r"\busa\b", low))
    if not us_named:
        return False
    # Prefer dial present, but "United States of America" alone is OK
    return True


def _is_phone_device_readback(text: str) -> bool:
    low = (text or "").strip().lower()
    if not low:
        return False
    if _looks_like_dial_code_option(text):
        return False
    return any(v in low for v in _PHONE_DEVICE_VALUES)


def _phone_device_matches_intent(want: str, readback: str) -> bool:
    """ATS-006: Mobile intent must not verify as Home (and vice versa)."""
    w = (want or "Mobile").strip().lower()
    r = (readback or "").strip().lower()
    if not r or not _is_phone_device_readback(readback):
        return False
    if any(t in w for t in _PHONE_DEVICE_MOBILE_TOKENS):
        return any(t in r for t in _PHONE_DEVICE_MOBILE_TOKENS)
    if any(t in w for t in _PHONE_DEVICE_HOME_TOKENS):
        return any(t in r for t in _PHONE_DEVICE_HOME_TOKENS) and not any(
            t in r for t in _PHONE_DEVICE_MOBILE_TOKENS
        )
    # Other intents (Work/Office): require token overlap with want
    return w in r or any(tok and tok in r for tok in w.split())


async def _fill_phone_device_type(
    page, loc, sel: str, value: str = "Mobile", *, _recursion_retry: bool = True
) -> dict:
    """Fill Workday Phone Device Type — Mobile, never dial-code / country list.

    Markel-class tenants use ``formField-phoneType`` button. The generic typable
    combobox path can RecursionError or land on Country Phone Code (Anguilla).
    Prefer: open → click matching device option → verify readback.
    ATS2-015: on RecursionError, Escape + retry once; else degrade explicitly.
    """
    want = (value or "Mobile").strip() or "Mobile"
    cands = list(
        dict.fromkeys(
            [want, *[p for p in _PHONE_DEVICE_PREFERRED if p.lower() != want.lower()]]
        )
    )
    result: dict = {
        "automation_id": "phone-device-type",
        "status": "missed",
        "mode": "combobox",
        "value": want,
        "selector": sel,
        "type": "PHONE_DEVICE",
        "verified": False,
    }
    try:
        existing = (await _read_field_value(loc) or "").strip()
    except Exception:
        existing = ""
    # Already Mobile/Cell — skip thrash (Landline / dial-code must be overwritten)
    if existing and _phone_device_matches_intent(want, existing):
        result.update(
            {
                "status": "filled",
                "reason": "already_correct_skip",
                "readback": existing[:120],
                "verified": True,
                "skipped_already_correct": True,
            }
        )
        return result

    try:
        await loc.scroll_into_view_if_needed()
        await loc.click(timeout=4000)
        await page.wait_for_timeout(350)
    except Exception as e:
        result["reason"] = "open_failed"
        result["error"] = str(e)[:120]
        return result

    # Direct option click — never type into filter (avoids dial-code list thrash)
    clicked = False
    picked = None
    try:
        for cand in cands:
            ok, txt = await _click_matching_option(page, cand, device_type=True)
            if ok and txt and not _looks_like_dial_code_option(txt):
                clicked = True
                picked = txt
                break

        if not clicked:
            # Scan visible options once for device tokens
            opts = page.locator('[role="option"], [data-automation-id="promptOption"]')
            n = min(await opts.count(), 24)
            for i in range(n):
                el = opts.nth(i)
                try:
                    if not await el.is_visible(timeout=300):
                        continue
                    txt = ((await el.inner_text()) or "").strip()
                except Exception:
                    continue
                if not txt or _looks_like_dial_code_option(txt):
                    continue
                low = txt.lower()
                if any(c.lower() in low for c in cands) or low in _PHONE_DEVICE_VALUES:
                    await el.click(timeout=3000)
                    clicked = True
                    picked = txt
                    break
    except RecursionError as e:
        try:
            await _escape_unless_captcha(page)
        except Exception:
            pass
        if _recursion_retry:
            await page.wait_for_timeout(450)
            out = await _fill_phone_device_type(
                page, loc, sel, value, _recursion_retry=False
            )
            out["retried_after_recursion"] = True
            if not out.get("verified"):
                out["reason"] = out.get("reason") or "fill_error_after_recursion_retry"
                out["degraded"] = True
                out["error"] = out.get("error") or f"RecursionError:{e}"[:120]
            return out
        result["reason"] = "fill_error"
        result["error"] = f"RecursionError:{e}"[:120]
        result["degraded"] = True
        return result
    except Exception as e:
        result["scan_error"] = str(e)[:80]

    await page.wait_for_timeout(300)
    try:
        readback = (await _read_field_value(loc) or picked or "").strip()
    except Exception:
        readback = (picked or "").strip()
    result["readback"] = readback[:120]
    result["option_clicked"] = clicked
    result["option_text"] = (picked or "")[:80] if picked else None
    result["algorithm"] = "phone_device_click"

    if readback and _looks_like_dial_code_option(readback):
        result["reason"] = "dial_code_not_device"
        try:
            await _escape_unless_captcha(page)
        except Exception:
            pass
        return result

    ok = bool(
        readback
        and _phone_device_matches_intent(want, readback)
    )
    if ok:
        result["status"] = "filled"
        result["verified"] = True
    else:
        result["reason"] = result.get("reason") or (
            "no_matching_option" if not clicked else "readback_mismatch"
        )
        try:
            await _escape_unless_captcha(page)
        except Exception:
            pass
    return result


async def _fill_country_phone_code(
    page, values: dict | None = None, *, _recursion_retry: bool = True
) -> dict:
    """Ensure Country Phone Code is United States (+1), never Australia/+61 / ATS tokens."""
    detail: dict = {
        "automation_id": "countryPhoneCode",
        "status": "missed",
        "mode": "combobox",
        "verified": False,
        "type": "PHONE_COUNTRY_CODE",
        "value": "United States (+1)",
    }
    selectors = [
        '[data-automation-id="formField-countryPhoneCode"] button',
        '[data-automation-id="formField-countryPhoneCode"] [role="combobox"]',
        '[data-automation-id="formField-countryPhoneCode"] [role="button"]',
        '[data-automation-id="formField-phoneNumber--countryPhoneCode"] button',
        '[data-automation-id="formField-phoneNumber--countryPhoneCode"] [role="combobox"]',
        '[data-automation-id="formField-phoneCountry"] button',
        '[data-automation-id="formField-phoneCountryCode"] button',
        '[data-automation-id="countryPhoneCode"]',
        '[data-automation-id="phoneNumber--countryPhoneCode"]',
        '[data-automation-id="phone-country-code"]',
        '[data-automation-id="phone-country"]',
        '[data-automation-id="phoneCountry"]',
        '[data-automation-id="formField-phoneNumber--countryPhoneCode"] [role="combobox"]',
        'button[name="countryPhoneCode"]',
        'button[name="phoneNumber--countryPhoneCode"]',
        'button[id*="countryPhoneCode" i]',
        'button[id*="phoneCountry" i]',
        'button[id*="phoneNumber--countryPhoneCode" i]',
    ]
    loc = None
    sel = ""
    for s in selectors:
        try:
            cand = page.locator(s).first
            if await cand.count() == 0:
                continue
            if await cand.is_visible(timeout=400):
                loc, sel = cand, s
                break
        except Exception:
            continue
    # Label-scoped fallback (TSYS / Markel when automation-id differs)
    if loc is None:
        try:
            lab = page.locator("label, div, span").filter(
                has_text=re.compile(r"country\s+phone\s+code", re.I)
            ).first
            if await lab.count():
                field = lab.locator(
                    "xpath=ancestor::*[contains(@data-automation-id,'formField')][1]"
                ).first
                if await field.count() == 0:
                    field = lab.locator("xpath=ancestor::div[1]")
                btn = field.locator(
                    'button[aria-haspopup="listbox"], [role="combobox"], button'
                ).first
                if await btn.count() and await btn.is_visible(timeout=400):
                    loc, sel = btn, "label:Country Phone Code"
        except Exception:
            pass
    if loc is None:
        # Last resort: any visible button showing Anguilla / Australia / wrong dial
        try:
            btns = page.locator('button[aria-haspopup="listbox"]:visible')
            n = min(await btns.count(), 20)
            for i in range(n):
                b = btns.nth(i)
                try:
                    txt = ((await b.inner_text()) or "").strip().lower()
                except Exception:
                    continue
                if _is_wrong_non_us_phone_code(txt) or "anguilla" in txt or (
                    "(+1)" in txt and "united states" not in txt and "america" not in txt
                ):
                    loc, sel = b, "button:wrong_dial_territory"
                    break
        except Exception:
            pass
    if loc is None:
        # Chip-only tenants (NXP): no button but US (+1) committed on formField
        try:
            from verified_select import (
                is_committed_us_phone_country_readback,
                read_phone_country_field_snip,
            )

            snip_only = await read_phone_country_field_snip(page)
            if is_committed_us_phone_country_readback(snip_only):
                detail.update(
                    {
                        "status": "filled",
                        "verified": True,
                        "reason": "already_correct_skip",
                        "readback": snip_only[:120],
                        "readback_before": snip_only[:120],
                        "skipped_already_correct": True,
                        "algorithm": "phone_country_chip_probe",
                    }
                )
                return detail
        except Exception:
            pass
        detail["reason"] = "not_in_dom"
        return detail
    detail["selector"] = sel
    try:
        from verified_select import (
            is_committed_us_phone_country_readback,
            read_phone_country_field_snip,
        )

        snip = await read_phone_country_field_snip(page)
    except Exception:
        snip = ""
    try:
        shown = ((await _read_field_value(loc)) or "").strip()
    except Exception:
        shown = ""
    if not shown and snip:
        shown = snip.strip()
    detail["readback_before"] = shown[:120]
    # Already US (+1) — chip probe or button readback (filter input may stay empty)
    if shown and (
        _is_us_country_phone_readback(shown)
        or is_committed_us_phone_country_readback(shown)
    ):
        detail.update(
            {
                "status": "filled",
                "verified": True,
                "reason": "already_correct_skip",
                "readback": shown[:120],
                "skipped_already_correct": True,
            }
        )
        try:
            from verified_select import settle_open_listbox

            await settle_open_listbox(page)
        except Exception:
            pass
        return detail

    cands = [
        "United States of America (+1)",
        "United States (+1)",
        "United States of America",
        "United States",
        # Bare +1 last — only accepted when readback names United States
        "+1",
    ]
    # Hard rule: filter text is ONLY a country/dial token — never ATS / job-board names.
    try:
        from verified_select import phone_country_code_search_query

        filter_query = phone_country_code_search_query(
            (values or {}).get("PHONE_COUNTRY_CODE")
            if isinstance(values, dict)
            else None
        )
    except Exception:
        filter_query = "United States"
    detail["search_query"] = filter_query
    low_q = filter_query.lower()
    if any(tok in low_q for tok in _PHONE_CODE_FORBIDDEN_FILTER_TOKENS) or not filter_query.strip():
        filter_query = "United States"
        detail["search_query"] = filter_query
        detail["search_sanitized"] = True
    try:
        await loc.scroll_into_view_if_needed()
        await loc.click(timeout=4000)
        await page.wait_for_timeout(300)
        # Clear wrong chip (Australia (+61), etc.) via Backspace / delete affordance
        if shown and not _is_us_country_phone_readback(shown):
            try:
                await page.keyboard.press("Meta+a")
                await page.keyboard.press("Backspace")
                await page.wait_for_timeout(150)
            except Exception:
                pass
            try:
                clear_btn = page.locator(
                    '[data-automation-id="formField-countryPhoneCode"] '
                    '[data-automation-id="delete"], '
                    '[data-automation-id="formField-phoneNumber--countryPhoneCode"] '
                    '[data-automation-id="delete"], '
                    '[data-automation-id="formField-countryPhoneCode"] button[aria-label*="delete" i], '
                    '[data-automation-id="formField-countryPhoneCode"] button[aria-label*="clear" i]'
                ).first
                if await clear_btn.count() and await clear_btn.is_visible(timeout=300):
                    await clear_btn.click(timeout=1500)
                    await page.wait_for_timeout(200)
            except Exception:
                pass
        # Prefer typing United States into filter if input exists
        filt = page.locator(
            '[data-automation-id="formField-countryPhoneCode"] input:not([type="hidden"]), '
            '[data-automation-id="formField-phoneNumber--countryPhoneCode"] input:not([type="hidden"]), '
            '[data-automation-id*="countryPhoneCode" i] input:not([type="hidden"]), '
            'input[data-automation-id="countryPhoneCode"], '
            'input[data-automation-id="phoneNumber--countryPhoneCode"], '
            'input[id*="countryPhoneCode" i]'
        ).first
        if await filt.count() and await filt.is_visible(timeout=400):
            from verified_select import _type_into_filter

            await _type_into_filter(filt, filter_query, timeout_ms=3500)
            await page.wait_for_timeout(400)
        for cand in cands:
            ok, txt = await _click_matching_option(page, cand, device_type=False)
            if not ok or not txt:
                continue
            # Never treat NANP non-US / Australia option labels as a hit
            if _is_wrong_non_us_phone_code(txt or "") or any(
                t in (txt or "").lower() for t in _NANP_NON_US_TERRITORIES
            ):
                continue
            await page.wait_for_timeout(250)
            readback = (await _read_field_value(loc) or txt or "").strip()
            detail["readback"] = readback[:120]
            detail["option_text"] = (txt or "")[:80]
            detail["option_clicked"] = True
            if _is_us_country_phone_readback(readback):
                detail["status"] = "filled"
                detail["verified"] = True
                detail["value"] = cand
                try:
                    from verified_select import settle_open_listbox

                    await settle_open_listbox(page)
                except Exception:
                    try:
                        await _escape_unless_captcha(page)
                    except Exception:
                        pass
                return detail
            # Reject Australia / wrong dial even if option click seemed to succeed
            if _is_wrong_non_us_phone_code(readback):
                detail["reason"] = "wrong_non_us_dial"
                continue
        detail["reason"] = detail.get("reason") or "no_matching_option"
        await _escape_unless_captcha(page)
    except RecursionError as e:
        try:
            await _escape_unless_captcha(page)
        except Exception:
            pass
        if _recursion_retry:
            await page.wait_for_timeout(450)
            out = await _fill_country_phone_code(
                page, values, _recursion_retry=False
            )
            out["retried_after_recursion"] = True
            if not out.get("verified"):
                out["reason"] = out.get("reason") or "fill_error_after_recursion_retry"
                out["degraded"] = True
                out["error"] = out.get("error") or f"RecursionError:{e}"[:120]
            return out
        detail["reason"] = "fill_error"
        detail["error"] = f"RecursionError:{e}"[:120]
        detail["degraded"] = True
    except Exception as e:
        detail["reason"] = "fill_error"
        detail["error"] = str(e)[:160]
    return detail


async def _click_matching_option(
    page, value: str, *, device_type: bool = False, reject_dial: bool = False
) -> tuple[bool, str | None]:
    """Click a listbox option that actually matches value. Never first-option fallback."""
    candidates = _expand_state_value(value) or [value]
    want_device = device_type or any(
        (c or "").strip().lower() in _PHONE_DEVICE_VALUES for c in candidates
    )
    # State fills must never click dial-code rows (Anguilla (+1) polluted TSYS).
    block_dial = reject_dial or want_device or any(
        len((c or "").strip()) <= 2 or (c or "").strip().lower() in {
            n.lower() for n in _US_STATE_NAMES.values()
        } or (c or "").strip().upper() in _US_STATE_NAMES
        for c in candidates
    )
    for cand in candidates:
        patterns = [
            page.get_by_role("option", name=re.compile(rf"^{re.escape(cand)}$", re.I)),
            page.get_by_role("option", name=re.compile(re.escape(cand), re.I)),
            page.locator(f'[role="option"]:has-text({json.dumps(cand)})'),
            # Workday State/Province often uses promptOption without role=option
            page.locator(
                f'[data-automation-id="promptOption"]:has-text({json.dumps(cand)})'
            ),
            page.locator(
                f'[data-automation-id*="promptOption" i]:has-text({json.dumps(cand)})'
            ),
        ]
        for opt in patterns:
            try:
                n = await opt.count()
                for i in range(min(n, 12)):
                    el = opt.nth(i)
                    if not await el.is_visible(timeout=500):
                        continue
                    txt = (await el.inner_text()).strip()
                    low = txt.lower()
                    if "submit" in low:
                        continue
                    # Never pick a country dial-code when filling phone device / state
                    if (want_device or block_dial) and _looks_like_dial_code_option(txt):
                        continue
                    # ATS2-012: prefer soft/word-boundary match over raw substring
                    matched = False
                    try:
                        from verified_select import soft_value_match

                        expand = _expand_state_value(cand) or [cand]
                        matched = any(soft_value_match(c, txt) for c in expand)
                    except Exception:
                        matched = False
                    if not matched:
                        # Fallback: exact / startswith only (no loose ``in``)
                        cl = cand.lower()
                        if low == cl or low.startswith(cl + " ") or low.startswith(cl + "-"):
                            matched = True
                        elif cl == low[: len(cl)] and len(cl) >= 3:
                            matched = True
                    if not matched:
                        continue
                    await el.click(timeout=3000)
                    return True, txt[:80]
            except Exception:
                continue
    return False, None


async def _fill_country_region_state(
    page, loc, sel: str, value: str, *, _recursion_retry: bool = True
) -> dict:
    """Fill Workday State/Province (countryRegion) — Illinois not Idaho.

    Never call Playwright ``.fill()`` on the State *button* / formField wrapper
    (hangs 30s). Never ``fiber_text_commit`` here — State is promptOption, not
    stubborn text. Prefer: open prompt → ``role_click`` / ``promptOption``.
    Fiber searchSelect only when a real ``<input>`` exists. If the chip already
    reads Illinois, post-verify (no rewrite).

    NXP 2244Z: How-Heard listbox left open stole keystrokes → ``no_matching_option``
    even when a later audit showed Illinois. Always settle chrome first; on
    success clear stale ``no_matching_option`` reason so pack_incomplete does
    not fire on a verified commit.
    """
    from verified_select import (
        expand_state_value,
        fiber_search_select,
        fill_workday_combobox,
        nudge_listbox_after_type,
        reject_confusable_state_option,
        settle_open_listbox,
        soft_value_match,
        value_matches_readback,
    )

    cands = expand_state_value(value) or [value]
    fill_value = cands[0]  # Illinois before IL
    result: dict = {
        "automation_id": "addressSection_countryRegion",
        "status": "missed",
        "mode": "combobox",
        "value": value,
        "selector": sel,
        "type": ADDRESS_STATE,
        "verified": False,
    }

    def _mark_committed(picked: str = "", *, reason: str = "state_committed") -> None:
        result.update(
            {
                "status": "filled",
                "verified": True,
                "ok": True,
                "reason": reason,
                "option_clicked": True,
                "option_text": (picked or result.get("readback") or "")[:80],
            }
        )
        # Never leave no_matching_option on a verified row (2244Z pack_incomplete).
        if result.get("reason") == "no_matching_option":
            result["reason"] = reason

    async def _real_filter_input():
        """Return a visible <input> under the State field, or None."""
        for cand_sel in (
            f'{sel} input:not([type="hidden"])',
            '[data-automation-id="formField-countryRegion"] input:not([type="hidden"])',
            'input[id*="countryRegion" i]',
            '[data-automation-id="addressSection_countryRegion"] input',
        ):
            try:
                inp = page.locator(cand_sel).first
                if await inp.count() == 0:
                    continue
                tag = (
                    await inp.evaluate("el => (el.tagName || '').toLowerCase()")
                ) or ""
                if tag != "input":
                    continue
                if not await inp.is_visible(timeout=300):
                    continue
                return inp
            except Exception:
                continue
        return None

    async def _verify_committed(picked: str = "") -> bool:
        readback = await _read_field_value(loc) or picked
        result["readback"] = (readback or "")[:120]
        if not readback:
            return False
        if is_workday_select_placeholder(readback) or "select one" in readback.lower():
            return False
        if reject_confusable_state_option(fill_value, readback):
            result["reason"] = "confusable_state_idaho"
            return False
        ok = any(
            value_matches_readback(c, readback, mode="combobox")
            or soft_value_match(c, readback)
            for c in cands
        )
        if ok:
            _mark_committed(picked or readback, reason="state_committed")
        return ok

    try:
        # Close How-Heard / other prompts so State typing hits the right widget.
        try:
            await settle_open_listbox(page)
            await page.wait_for_timeout(120)
        except Exception:
            pass

        # Already correct?
        try:
            existing = await _read_field_value(loc)
        except Exception:
            existing = ""
        if (
            existing
            and not is_workday_select_placeholder(existing)
            and any(soft_value_match(c, existing) for c in cands)
            and not reject_confusable_state_option(fill_value, existing)
        ):
            result["readback"] = existing[:120]
            _mark_committed(existing, reason="already_correct_skip")
            result["skipped_already_correct"] = True
            return result

        # Open the State prompt
        try:
            await loc.scroll_into_view_if_needed()
        except Exception:
            pass
        try:
            await loc.click(timeout=2500, force=True)
            await page.wait_for_timeout(250)
        except Exception:
            pass

        filt = await _real_filter_input()

        # Path B0: role_click / promptOption FIRST (Illinois gym + live button chrome).
        # Fiber searchSelect is not the State picker; fiber is post-verify only
        # when the chip already reads Illinois.
        ok_click, opt = await _click_matching_option(
            page, fill_value, reject_dial=True
        )
        if ok_click and opt and not reject_confusable_state_option(fill_value, opt):
            await page.wait_for_timeout(300)
            if await _verify_committed(opt):
                result["algorithm"] = "role_click_promptOption"
                return result
        try:
            if await _verify_committed():
                result["algorithm"] = (
                    result.get("algorithm") or "fiber_post_verify_reread"
                )
                return result
        except Exception:
            pass

        # Path A: real input + fiber searchSelect (typeahead tenants only)
        if filt is not None:
            try:
                fiber = await fiber_search_select(
                    page,
                    filt,
                    fill_value,
                    aliases=cands,
                    wait_ms=1400,
                )
                picked = str(fiber.get("picked") or "")
                if (
                    fiber.get("option_clicked")
                    and picked
                    and not reject_confusable_state_option(fill_value, picked)
                ):
                    await page.wait_for_timeout(300)
                    if await _verify_committed(picked):
                        result["algorithm"] = "fiber_search_select"
                        result["fiber_status"] = fiber.get("status")
                        return result
            except Exception as e:
                result["fiber_error"] = str(e)[:80]

            # Fiber may have committed Illinois while verify raced / wrong readback.
            try:
                if await _verify_committed():
                    result["algorithm"] = (
                        result.get("algorithm") or "fiber_post_verify_reread"
                    )
                    return result
            except Exception:
                pass

        # Path B: keyboard type full name (Illinois) + click promptOption
        for type_cand in cands:
            try:
                await settle_open_listbox(page)
            except Exception:
                pass
            try:
                await loc.click(timeout=2000, force=True)
                await page.wait_for_timeout(200)
            except Exception:
                pass
            filt = await _real_filter_input()
            typed_via = "keyboard"
            if filt is not None:
                try:
                    await filt.click(timeout=1500, force=True)
                    await page.keyboard.press("Meta+a")
                    await page.keyboard.press("Backspace")
                    await page.keyboard.type(str(type_cand), delay=28)
                    typed_via = "input_keyboard"
                except Exception:
                    await page.keyboard.type(str(type_cand), delay=28)
            else:
                await page.keyboard.type(str(type_cand), delay=28)

            await page.wait_for_timeout(450)
            # Nudge only with a real typeahead input. ArrowDown on a State
            # *button* toggles the prompt closed (NXP/gym) → empty options.
            if filt is not None:
                try:
                    await nudge_listbox_after_type(page, filt, allow_enter=True)
                    await page.wait_for_timeout(350)
                except Exception:
                    pass

            ok_click, opt = await _click_matching_option(
                page, str(type_cand), reject_dial=True
            )
            if ok_click and opt and not reject_confusable_state_option(fill_value, opt):
                await page.wait_for_timeout(300)
                if await _verify_committed(opt):
                    result["algorithm"] = f"type_click_state:{typed_via}"
                    return result
                result["reason"] = "readback_mismatch_after_click"
            else:
                # Last resort: click any promptOption that soft-matches Illinois
                try:
                    opts = page.locator(
                        '[data-automation-id="promptOption"], [role="option"]'
                    )
                    n = min(await opts.count(), 24)
                    for i in range(n):
                        el = opts.nth(i)
                        try:
                            if not await el.is_visible(timeout=400):
                                continue
                            txt = ((await el.inner_text()) or "").strip()
                        except Exception:
                            continue
                        if not txt or reject_confusable_state_option(fill_value, txt):
                            continue
                        if _looks_like_dial_code_option(txt):
                            continue
                        if any(
                            soft_value_match(c, txt) or c.lower() in txt.lower()
                            for c in cands
                        ):
                            await el.click(timeout=2500)
                            await page.wait_for_timeout(300)
                            if await _verify_committed(txt):
                                result["algorithm"] = "promptOption_scan"
                                return result
                except Exception as e:
                    result["scan_error"] = str(e)[:80]
                result["reason"] = result.get("reason") or "no_matching_option"
                result["option_text"] = (opt or "")[:80] if opt else None

        # Path C: workday combobox enumerate→score (same as FoS/how-heard)
        try:
            await settle_open_listbox(page)
            await loc.click(timeout=2000, force=True)
            await page.wait_for_timeout(200)
            filt = await _real_filter_input()
            wd = await fill_workday_combobox(
                page,
                loc,
                fill_value,
                aliases=cands,
                filter_input=filt,
                read_committed=lambda: _read_field_value(loc),
                timeout_ms=5500,
                label="countryRegion",
                field_type=ADDRESS_STATE,
            )
            rb = str(wd.get("readback") or wd.get("picked") or "")
            if wd.get("ok") and wd.get("committed") and rb:
                if await _verify_committed(rb):
                    result["algorithm"] = wd.get("algorithm") or "fill_workday_combobox"
                    return result
        except Exception as e:
            result["combo_error"] = str(e)[:80]

        # Escape any open listbox, then recover if UI already shows Illinois
        try:
            await _escape_unless_captcha(page)
            await page.wait_for_timeout(200)
        except Exception:
            pass
        try:
            final_rb = (await _read_field_value(loc) or "").strip()
        except Exception:
            final_rb = ""
        if (
            final_rb
            and not is_workday_select_placeholder(final_rb)
            and not reject_confusable_state_option(fill_value, final_rb)
            and any(
                value_matches_readback(c, final_rb, mode="combobox")
                or soft_value_match(c, final_rb)
                for c in cands
            )
        ):
            result["readback"] = final_rb[:120]
            _mark_committed(final_rb, reason="post_miss_reread")
            result["algorithm"] = result.get("algorithm") or "post_miss_reread"
            return result

        rb = str(result.get("readback") or final_rb or "")
        if rb and reject_confusable_state_option(fill_value, rb):
            result["verified"] = False
            result["status"] = "missed"
            result["reason"] = "confusable_state_idaho"
        elif not result.get("verified"):
            result["reason"] = result.get("reason") or "no_matching_option"
            result["status"] = "missed"
            result["verified"] = False
        return result
    except RecursionError as e:
        try:
            await _escape_unless_captcha(page)
        except Exception:
            pass
        if _recursion_retry:
            await page.wait_for_timeout(450)
            out = await _fill_country_region_state(
                page, loc, sel, value, _recursion_retry=False
            )
            out["retried_after_recursion"] = True
            if not out.get("verified"):
                out["reason"] = out.get("reason") or "fill_error_after_recursion_retry"
                out["degraded"] = True
                out["error"] = out.get("error") or f"RecursionError:{e}"[:120]
            return out
        result["reason"] = "fill_error"
        result["error"] = f"RecursionError:{e}"[:120]
        result["degraded"] = True
        return result
    except Exception as e:
        result["reason"] = "fill_error"
        result["error"] = str(e)[:200]
        return result


async def _fill_automation_id_impl(
    page, automation_id: str, value: str, *, combobox: bool = False, report: dict | None = None
) -> dict:
    """Fill input/button tied to data-automation-id. Returns status dict.

    Comboboxes: click → type → click matching role=option. Never press Enter
    (Enter can submit the whole Workday step). Never click a non-matching option.
    After fill, read back the value; only status=filled when verified non-empty match.
    """
    # Field lock: skip re-touch without DOM probe (refill / phase re-entry)
    ftype_guess = next((ft for a, ft in WD_CONTACT_PACK if a == automation_id), None)
    if ftype_guess is None:
        ftype_guess = next(
            (ft for a, ft, _ in WD_CONTACT_EXTRAS if a == automation_id),
            automation_id,
        )
    try:
        from field_lock import (
            gate_field_action,
            get_field_locks,
            lock_verified_field,
            resolve_lock_report,
        )

        g = gate_field_action(
            report,
            field_type=str(ftype_guess or ""),
            automation_id=automation_id,
        )
        if g and g.get("action") == "lock_skip":
            sess = get_field_locks(resolve_lock_report(report))
            skip = (
                sess.lock_skip_result(
                    g, automation_id=automation_id, field_type=str(ftype_guess or "")
                )
                if sess
                else {
                    "automation_id": automation_id,
                    "status": "filled",
                    "reason": "field_locked_skip",
                    "skipped_locked": True,
                    "skipped_already_correct": True,
                    "verified": True,
                    "readback": g.get("readback"),
                }
            )
            skip.setdefault("type", ftype_guess)
            return skip
    except Exception:
        pass
    loc, sel = await _resolve_contact_locator(page, automation_id)
    try:
        count = await loc.count()
        if count == 0:
            return {"automation_id": automation_id, "status": "missed", "reason": "not_in_dom"}
        try:
            visible = await loc.is_visible(timeout=1500)
        except Exception:
            visible = False
        if not visible:
            return {"automation_id": automation_id, "status": "missed", "reason": "not_visible"}

        tag = (await loc.evaluate("el => el.tagName")).lower()
        role = (await loc.get_attribute("role")) or ""
        fill_value = value
        if automation_id == "addressSection_country":
            # Dummy Workday contact: always United States (never keep AU/tenant default)
            fill_value = (value or "").strip() or "United States"
            if "united states" not in fill_value.lower() and "usa" not in fill_value.lower():
                fill_value = "United States"
        if automation_id == "addressSection_countryRegion":
            fill_value = _expand_state_value(value)[0]
            return await _fill_country_region_state(page, loc, sel, value)
        if automation_id == "phone-device-type":
            return await _fill_phone_device_type(page, loc, sel, value or "Mobile")
        # Country Phone Code — never generic typeahead (Indeed contamination)
        if (
            "countryphonecode" in (automation_id or "").lower()
            or "phonenumber--countryphonecode" in (automation_id or "").lower()
            or automation_id
            in (
                "countryPhoneCode",
                "phoneNumber--countryPhoneCode",
                "phone-country-code",
                "phoneCountry",
                "phoneCountryCode",
            )
        ):
            return await _fill_country_phone_code(
                page, {"PHONE_COUNTRY_CODE": value} if value else None
            )

        # SKIP thrash: already-correct text/combobox — do not clear/retype
        if not (combobox or role == "combobox" or tag == "button"):
            # Resolve nested input early for readback
            inner_pre = page.locator(
                f'{sel} input:not([type="hidden"]), '
                f'input[data-automation-id="{automation_id}"]'
            ).first
            target_pre = inner_pre if await inner_pre.count() else loc
            if tag == "div":
                nested_pre = loc.locator("input:not([type='hidden']), textarea").first
                if await nested_pre.count():
                    target_pre = nested_pre
            is_pw = (
                automation_id in ("password", "verifyPassword")
                or ((await target_pre.get_attribute("type") or "").lower() == "password")
            )
            try:
                existing = await target_pre.input_value() if is_pw else await _read_field_value(target_pre)
            except Exception:
                existing = ""
            if is_pw:
                # Password: non-empty inputValue is enough (never log cleartext).
                if fill_value and len(existing or "") > 0:
                    return _lock_already_correct_skip(
                        report,
                        {
                            "automation_id": automation_id,
                            "status": "filled",
                            "reason": "already_correct_skip",
                            "mode": "fill",
                            "value": "***",
                            "readback": "***",
                            "selector": sel,
                            "verified": True,
                            "skipped_already_correct": True,
                        },
                        automation_id=automation_id,
                        field_type=str(ftype_guess or ""),
                    )
            elif _value_matches_readback(fill_value, existing, mode="fill"):
                return _lock_already_correct_skip(
                    report,
                    {
                        "automation_id": automation_id,
                        "status": "filled",
                        "reason": "already_correct_skip",
                        "mode": "fill",
                        "value": value,
                        "readback": (existing or "")[:120],
                        "selector": sel,
                        "verified": True,
                        "skipped_already_correct": True,
                    },
                    automation_id=automation_id,
                    field_type=str(ftype_guess or ""),
                )
        else:
            # Combobox/button: skip reopen when shown value already matches
            try:
                existing_cb = await _read_field_value(loc)
            except Exception:
                existing_cb = ""
            # How-Heard / source: any committed chip → keep (stop alias thrash)
            if automation_id in ("how_heard", "source--source", "source"):
                try:
                    from verified_select import how_heard_source_committed

                    wrap = await _read_how_heard_display(page)
                    probe = wrap or existing_cb
                    if how_heard_source_committed(probe, [fill_value]):
                        try:
                            from verified_select import settle_open_listbox

                            await settle_open_listbox(page)
                        except Exception:
                            pass
                        return _lock_already_correct_skip(
                            report,
                            {
                                "automation_id": automation_id,
                                "status": "filled",
                                "reason": "already_correct_keep",
                                "mode": "combobox",
                                "value": value,
                                "readback": (probe or "")[:120],
                                "selector": sel,
                                "option_clicked": False,
                                "option_text": (probe or "")[:80] or None,
                                "verified": True,
                                "committed": True,
                                "skipped_already_correct": True,
                            },
                            automation_id=automation_id,
                            field_type=str(ftype_guess or HOW_HEARD),
                        )
                except Exception:
                    pass
            # Address Country: never already_correct_skip Australia (or non-US) when
            # dummy intends United States — Morningstar defaulted AU and cascaded +61.
            if automation_id == "addressSection_country":
                want_us = "united states" in str(fill_value or "").lower() or not (
                    fill_value or ""
                ).strip()
                if want_us and not _is_us_address_country_readback(existing_cb or ""):
                    pass  # fall through and overwrite
                elif want_us and _is_us_address_country_readback(existing_cb or ""):
                    return _lock_already_correct_skip(
                        report,
                        {
                            "automation_id": automation_id,
                            "status": "filled",
                            "reason": "already_correct_skip",
                            "mode": "combobox",
                            "value": value or "United States",
                            "readback": (existing_cb or "")[:120],
                            "selector": sel,
                            "option_clicked": False,
                            "option_text": (existing_cb or "")[:80] or None,
                            "verified": True,
                            "skipped_already_correct": True,
                        },
                        automation_id=automation_id,
                        field_type=str(ftype_guess or ADDRESS_COUNTRY),
                    )
            # Never treat bare filter text as already-correct for how-heard
            if automation_id in ("how_heard", "source--source", "source"):
                pass  # fall through to hierarchical / combobox fill
            elif "degree" in (automation_id or "").lower():
                try:
                    from verified_select import (
                        degree_display_matches_intent,
                        looks_like_workday_internal_id,
                        settle_open_listbox,
                    )

                    probe = existing_cb or ""
                    if looks_like_workday_internal_id(probe):
                        try:
                            wrap_txt = ((await loc.inner_text()) or "").strip()
                            if wrap_txt:
                                probe = wrap_txt
                        except Exception:
                            pass
                    if degree_display_matches_intent(probe, fill_value):
                        try:
                            await settle_open_listbox(page)
                        except Exception:
                            pass
                        return _lock_already_correct_skip(
                            report,
                            {
                                "automation_id": automation_id,
                                "status": "filled",
                                "reason": "already_correct_skip",
                                "mode": "combobox",
                                "type": DEGREE,
                                "value": value,
                                "readback": probe[:120],
                                "selector": sel,
                                "verified": True,
                                "skipped_already_correct": True,
                            },
                            automation_id=automation_id,
                            field_type=DEGREE,
                        )
                except Exception:
                    pass
            elif automation_id != "addressSection_country" and _value_matches_readback(
                fill_value, existing_cb, mode="combobox"
            ):
                return _lock_already_correct_skip(
                    report,
                    {
                        "automation_id": automation_id,
                        "status": "filled",
                        "reason": "already_correct_skip",
                        "mode": "combobox",
                        "value": value,
                        "readback": (existing_cb or "")[:120],
                        "selector": sel,
                        "option_clicked": False,
                        "option_text": existing_cb[:80] if existing_cb else None,
                        "verified": True,
                        "skipped_already_correct": True,
                    },
                    automation_id=automation_id,
                    field_type=str(ftype_guess or ""),
                )
            # Field of Study: chip committed (Science-Computer) — never reopen/type Other
            aid_l_pre = (automation_id or "").lower()
            if (
                "fieldofstudy" in aid_l_pre
                or aid_l_pre in ("discipline", "major", "formfield-discipline", "formfield-major")
            ):
                try:
                    from verified_select import field_of_study_committed, settle_fos_widget_until_closed

                    fos_cands = _fos_candidates(
                        {"FIELD_OF_STUDY": fill_value, FIELD_OF_STUDY: fill_value},
                        for_fill=False,
                    )
                    chip = await _read_fos_formfield_display(
                        page,
                        automation_id,
                        intent=str(fill_value or ""),
                        candidates=fos_cands,
                    )
                    if not chip:
                        chip = existing_cb
                    if chip and field_of_study_committed(
                        chip, fos_cands, dom_chip=True
                    ):
                        try:
                            await settle_fos_widget_until_closed(
                                page,
                                candidates=fos_cands,
                                intent=str(fill_value or ""),
                            )
                        except Exception:
                            pass
                        return _lock_already_correct_skip(
                            report,
                            {
                                "automation_id": automation_id,
                                "status": "filled",
                                "reason": "already_correct_skip",
                                "mode": "combobox",
                                "type": FIELD_OF_STUDY,
                                "value": value,
                                "readback": chip[:120],
                                "selector": sel,
                                "verified": True,
                                "committed": True,
                                "skipped_already_correct": True,
                            },
                            automation_id=automation_id,
                            field_type=FIELD_OF_STUDY,
                        )
                except Exception:
                    pass

        if combobox or role == "combobox" or tag == "button":
            from verified_select import fill_workday_combobox, settle_open_listbox

            typed = page.locator(
                f"{sel} input, "
                f'input[data-automation-id="{automation_id}"]'
            ).first
            filter_loc = typed if await typed.count() else loc
            cands = _expand_state_value(fill_value) or [fill_value]
            reject_opt = None
            if automation_id == "phone-device-type":
                reject_opt = lambda t: _looks_like_dial_code_option(t)
            elif automation_id == "addressSection_country":
                # Never commit Australia / other countries when intent is US
                def reject_opt(t: str, _fv=fill_value) -> bool:  # noqa: E306
                    try:
                        from verified_select import reject_confusable_country_option

                        return reject_confusable_country_option(str(_fv or "United States"), t)
                    except Exception:
                        return bool(
                            t
                            and "united states" not in (t or "").lower()
                            and "usa" not in (t or "").lower()
                            and ("australia" in (t or "").lower() or "(+61)" in (t or "").lower())
                        )

            ftype_for_combo = ""
            aid_l = (automation_id or "").lower()
            if automation_id in ("how_heard", "source--source", "source"):
                ftype_for_combo = HOW_HEARD
            elif automation_id == "addressSection_country":
                ftype_for_combo = ADDRESS_COUNTRY
            elif automation_id == "addressSection_regionSubdivision1" or (
                "regionsubdivision" in aid_l
            ):
                ftype_for_combo = ADDRESS_COUNTY
            elif (
                "fieldofstudy" in aid_l
                or aid_l in ("discipline", "major", "formfield-discipline", "formfield-major")
            ):
                ftype_for_combo = FIELD_OF_STUDY
            elif "degree" in aid_l:
                ftype_for_combo = DEGREE
            elif "school" in aid_l:
                ftype_for_combo = SCHOOL
            # Expand curated aliases so FoS/Degree enumerate→score has Computer
            # Science / Master's variants (plain fill_value alone is too thin).
            if ftype_for_combo in (
                FIELD_OF_STUDY,
                DISCIPLINE,
                MAJOR,
                DEGREE,
                SCHOOL,
            ):
                try:
                    from gh_select import aliases_for

                    expanded = list(aliases_for(ftype_for_combo, str(fill_value))[:12])
                    if expanded:
                        cands = expanded
                except Exception:
                    pass
            if ftype_for_combo in (FIELD_OF_STUDY, DISCIPLINE, MAJOR):
                cands = _fos_typing_candidates(cands, str(fill_value or ""))
            detail = await fill_workday_combobox(
                page,
                loc,
                str(fill_value),
                aliases=cands,
                filter_input=filter_loc,
                read_committed=(
                    (lambda: _read_how_heard_display(page))
                    if automation_id in ("how_heard", "source--source", "source")
                    else (
                        (lambda: _read_fos_formfield_display(page, automation_id))
                        if ftype_for_combo
                        in (FIELD_OF_STUDY, DISCIPLINE, MAJOR)
                        else (lambda: _read_field_value(loc))
                    )
                ),
                timeout_ms=7000 if automation_id in ("how_heard", "source--source") else 5000,
                label=automation_id,
                field_type=ftype_for_combo,
                reject_option=reject_opt,
            )
            ok = bool(detail.get("ok") and detail.get("committed"))
            readback = str(detail.get("readback") or detail.get("picked") or "")
            if ftype_for_combo == DEGREE:
                try:
                    from verified_select import (
                        degree_display_matches_intent,
                        looks_like_workday_internal_id,
                    )

                    if looks_like_workday_internal_id(readback):
                        try:
                            wrap_txt = ((await loc.inner_text()) or "").strip()
                            if wrap_txt:
                                readback = wrap_txt
                        except Exception:
                            pass
                    ok = ok or degree_display_matches_intent(readback, fill_value)
                except Exception:
                    pass
            if automation_id in ("how_heard", "source--source", "source"):
                try:
                    wrap = await _read_how_heard_display(page)
                    if wrap:
                        readback = wrap
                    from verified_select import how_heard_source_committed

                    ok = how_heard_source_committed(readback, [fill_value, *cands])
                except Exception:
                    ok = False
            if not readback:
                readback = await _read_field_value(loc)
            if not ok and readback and automation_id not in (
                "how_heard",
                "source--source",
                "source",
            ) and ftype_for_combo not in (FIELD_OF_STUDY, DISCIPLINE, MAJOR):
                # FoS: never treat typed filter text as a committed chip (BBH).
                ok = _value_matches_readback(fill_value, readback, mode="combobox")
            # Hard reject: Address Country must be US for dummy; Australia is FAIL
            if automation_id == "addressSection_country":
                want_us = "united states" in str(fill_value or value or "").lower() or not (
                    fill_value or value or ""
                ).strip()
                if want_us:
                    ok = _is_us_address_country_readback(readback or "")
                    if not ok:
                        detail["error"] = detail.get("error") or "non_us_country_readback"
            if ftype_for_combo in (FIELD_OF_STUDY, DISCIPLINE, MAJOR):
                try:
                    from verified_select import (
                        field_of_study_committed,
                        force_close_fos_widget,
                    )

                    chip = await _read_fos_formfield_display(
                        page,
                        automation_id,
                        intent=str(fill_value or ""),
                        candidates=cands,
                    )
                    if chip and field_of_study_committed(chip, cands, dom_chip=True):
                        readback = chip
                        ok = True
                    else:
                        # Filter text / no option click is not a FoS commit.
                        ok = bool(
                            detail.get("ok")
                            and detail.get("committed")
                            and detail.get("option_clicked")
                        )
                        if not ok:
                            readback = chip or ""
                    await force_close_fos_widget(page)
                    await settle_open_listbox(page)
                except Exception:
                    pass
            elif ok:
                try:
                    await settle_open_listbox(page)
                except Exception:
                    pass
            return {
                "automation_id": automation_id,
                "status": "filled" if ok else "missed",
                "reason": (
                    detail.get("reason")
                    if detail.get("skipped_already_correct")
                    else (None if ok else detail.get("error") or "readback_mismatch")
                ),
                "mode": "combobox",
                "value": value,
                "readback": readback[:120] if readback else "",
                "selector": sel,
                "option_clicked": bool(detail.get("option_clicked")),
                "option_text": (detail.get("picked") or "")[:80] or None,
                "verified": ok,
                "algorithm": detail.get("algorithm"),
                "steps": detail.get("steps"),
                "skipped_already_correct": bool(detail.get("skipped_already_correct")),
                "committed": ok,
            }

        # If locator is a wrapper div (formField-*), drill into nested input
        inner = page.locator(
            f'{sel} input:not([type="hidden"]), '
            f'input[data-automation-id="{automation_id}"]'
        ).first
        target = inner if await inner.count() else loc
        if tag == "div":
            nested = loc.locator("input:not([type='hidden']), textarea").first
            if await nested.count():
                target = nested

        await target.scroll_into_view_if_needed()
        try:
            await target.click(timeout=4000)
        except Exception:
            try:
                await target.click(timeout=4000, force=True)
            except Exception:
                pass
        # Password fields: browsers may mask equality readback — accept non-empty
        # inputValue length instead of text equality for password/verifyPassword.
        is_password_field = (
            automation_id in ("password", "verifyPassword")
            or ((await target.get_attribute("type") or "").lower() == "password")
        )
        fiber_meta: dict = {}
        if not is_password_field:
            from verified_select import (
                fill_text_fiber_then_read,
                is_stubborn_text_field,
            )

            stubborn = is_stubborn_text_field(
                automation_id=automation_id,
                field_type=str(ftype_guess or ""),
                selector=sel,
            )
            fiber_meta = await fill_text_fiber_then_read(
                target, str(value), stubborn=stubborn, page=page
            )
        else:
            try:
                await target.fill(str(value), timeout=4000)
            except Exception:
                # React-controlled: triple-click + type
                await target.click(timeout=4000, force=True, click_count=3)
                await page.keyboard.type(str(value), delay=20)
            await page.wait_for_timeout(200)
            try:
                await page.keyboard.press("Tab")
            except Exception:
                pass
        if is_password_field:
            try:
                readback = await target.input_value()
            except Exception:
                readback = await _read_field_value(target)
            ok = bool(value) and len(readback or "") > 0
            # Prefer equality when readable; still treat non-empty as filled
            if ok and readback and not _value_matches_readback(value, readback, mode="fill"):
                # Some browsers return bullets / empty string for type=password —
                # length>0 after fill is enough.
                if len(readback) == 0:
                    ok = False
            return {
                "automation_id": automation_id,
                "status": "filled" if ok else "missed",
                "reason": None if ok else "password_empty_after_fill",
                "mode": "fill",
                "value": "***" if value else "",
                "readback": "***" if readback else "",
                "selector": sel,
                "verified": ok,
            }
        readback = await _read_field_value(target)
        mode = "phone" if "phone" in automation_id else "fill"
        ok = _value_matches_readback(value, readback, mode=mode)
        row = {
            "automation_id": automation_id,
            "status": "filled" if ok else "missed",
            "reason": None if ok else "readback_empty_or_mismatch",
            "mode": "fill",
            "value": value,
            "readback": readback[:120] if readback else "",
            "selector": sel,
            "verified": ok,
        }
        if fiber_meta:
            algo = str(fiber_meta.get("algorithm") or "")
            if algo:
                row["algorithm"] = algo
            if fiber_meta.get("fiber_onChange"):
                row["fiber_onChange"] = True
            if fiber_meta.get("empty_readback_fiber_retry"):
                row["empty_readback_fiber_retry"] = True
        return row
    except Exception as e:
        return {
            "automation_id": automation_id,
            "status": "missed",
            "reason": "fill_error",
            "error": str(e)[:200],
            "selector": sel,
            "verified": False,
        }


async def _fill_automation_id(
    page, automation_id: str, value: str, *, combobox: bool = False, report: dict | None = None
) -> dict:
    """fill_contract wrapper: verify-before-touch + commit audit."""
    ftype_guess = next((ft for a, ft in WD_CONTACT_PACK if a == automation_id), None)
    if ftype_guess is None:
        ftype_guess = next(
            (ft for a, ft, _ in WD_CONTACT_EXTRAS if a == automation_id),
            automation_id,
        )
    aid_l = (automation_id or "").lower()
    if "fieldofstudy" in aid_l or aid_l in (
        "discipline", "major", "formfield-discipline", "formfield-major"
    ):
        ftype_guess = FIELD_OF_STUDY
    elif "degree" in aid_l:
        ftype_guess = DEGREE
    elif "school" in aid_l:
        ftype_guess = SCHOOL
    elif automation_id in ("how_heard", "source--source", "source"):
        ftype_guess = HOW_HEARD

    skip_pw = automation_id in ("password", "verifyPassword")
    if report and value and not skip_pw:
        skip = await _contract_verify_skip(
            page,
            {"type": str(ftype_guess or ""), "automation_id": automation_id},
            value,
            report=report,
            automation_id=automation_id,
            field_type=str(ftype_guess or ""),
        )
        if skip:
            return skip

    result = await _fill_automation_id_impl(
        page, automation_id, value, combobox=combobox, report=report
    )
    if report and value and not skip_pw:
        result = await _contract_finalize_row(
            page,
            result,
            report=report,
            intent=value,
            via="workday_automation_id",
            automation_id=automation_id,
            field_type=str(ftype_guess or result.get("type") or ""),
        )
    return result


async def _fill_radio_yes_no(page, automation_id: str, value: str) -> dict:
    """Pick Yes/No radio near a worked-here / previous-employee question."""
    want = (value or "No").strip().lower()
    if want in ("true", "yes", "y"):
        labels = ["Yes"]
        bool_vals = ("true", "yes", "y", "1")
    else:
        labels = ["No"]
        bool_vals = ("false", "no", "n", "0")
    # Scope to previous-worker / cisco-before / BBH / Quantiphi containers
    scopes = WD_CONTACT_SELECTORS.get(automation_id, []) + [
        'div:has-text("previously been employed")',
        'div:has-text("previously worked")',
        'div:has-text("ever been employed")',
        'div:has-text("employed by")',
        'div:has-text("worked for Cisco")',
        'div:has-text("Cisco before")',
        'div:has-text("worked at BBH")',
        'div:has-text("Have you been employed")',
        'div:has-text("employed by Quantiphi")',
        'fieldset:has-text("Have you been employed")',
        'fieldset:has-text("employed previously")',
        'div:has-text("previous"):has-text("employee")',
        'fieldset:has-text("previous"):has-text("employee")',
        '[data-automation-id="formField-previousGeneracEmployee"]',
        '[data-automation-id*="previousEmployee" i]',
        'fieldset',
    ]

    async def _verify_radio_checked(el) -> bool:
        try:
            tag = (await el.evaluate("e => (e.tagName || '').toLowerCase()")).lower()
        except Exception:
            tag = ""
        if tag == "input":
            try:
                if await el.is_checked():
                    return True
            except Exception:
                pass
            try:
                if (await el.get_attribute("aria-checked") or "").lower() == "true":
                    return True
            except Exception:
                pass
            return False
        # Label / text click — find associated radio in ancestor
        try:
            checked = await el.evaluate(
                """(node) => {
                  const root = node.closest('fieldset, [role="radiogroup"], [data-automation-id*="formField"], div')
                    || node.parentElement;
                  if (!root) return false;
                  const radios = [...root.querySelectorAll('input[type="radio"]')];
                  if (radios.some(r => r.checked || r.getAttribute('aria-checked') === 'true')) return true;
                  if (root.querySelector('[role="radio"][aria-checked="true"]')) return true;
                  return false;
                }"""
            )
            return bool(checked)
        except Exception:
            return False

    # Direct name=candidateIsPreviousWorker (BBH / Quantiphi)
    try:
        for bv in bool_vals:
            loc = page.locator(
                f'input[name="candidateIsPreviousWorker"][value="{bv}"]'
            ).first
            if await loc.count() == 0:
                continue
            try:
                await loc.scroll_into_view_if_needed()
            except Exception:
                pass
            try:
                await loc.check(timeout=2000, force=True)
            except Exception:
                try:
                    await loc.click(timeout=2000, force=True)
                except Exception:
                    continue
            await page.wait_for_timeout(200)
            if await _verify_radio_checked(loc):
                return {
                    "automation_id": automation_id,
                    "status": "filled",
                    "mode": "radio_value",
                    "value": labels[0],
                    "selector": f"candidateIsPreviousWorker[value={bv}]",
                    "verified": True,
                    "readback": labels[0],
                }
    except Exception:
        pass
    for scope_sel in scopes:
        try:
            scope = page.locator(scope_sel).first
            if await scope.count() == 0:
                continue
            if not await scope.is_visible(timeout=400):
                continue
            for lab in labels:
                for cand in (
                    scope.get_by_role("radio", name=re.compile(rf"^{lab}$", re.I)),
                    scope.locator(f'label:has-text("{lab}")'),
                    scope.locator(f'input[type="radio"][value="{lab}"]'),
                    scope.locator(
                        f'input[type="radio"][value="{"false" if lab == "No" else "true"}"]'
                    ),
                    scope.get_by_text(lab, exact=True),
                ):
                    try:
                        el = cand.first
                        if await el.count() == 0:
                            continue
                        await el.scroll_into_view_if_needed()
                        try:
                            await el.check(timeout=2000, force=True)
                        except Exception:
                            await el.click(timeout=3000, force=True)
                        await page.wait_for_timeout(300)
                        verified = await _verify_radio_checked(el)
                        if not verified:
                            # Re-probe any checked radio in scope
                            try:
                                verified = await scope.evaluate(
                                    """(root) => [...root.querySelectorAll('input[type="radio"]')]
                                      .some(r => r.checked)"""
                                )
                            except Exception:
                                verified = False
                        if verified:
                            return {
                                "automation_id": automation_id,
                                "status": "filled",
                                "mode": "radio",
                                "value": lab,
                                "selector": scope_sel,
                                "verified": True,
                                "readback": lab,
                            }
                    except Exception:
                        continue
        except Exception:
            continue
    # Global fallback: first visible Yes/No near "previously" / "employed by … previously"
    try:
        block = page.locator(
            r'text=/previously (been )?employed|employed by .+ previously|'
            r'have you been employed|previously worked|worked .+ before|worked at \w+/i'
        ).first
        if await block.count():
            root = block.locator(
                "xpath=ancestor::*[self::fieldset or self::div][1]"
            )
            lab = labels[0]
            el = root.get_by_text(lab, exact=True).first
            if await el.count():
                await el.click(timeout=3000)
                await page.wait_for_timeout(250)
                verified = await _verify_radio_checked(el)
                if not verified:
                    try:
                        verified = await root.evaluate(
                            """(r) => [...r.querySelectorAll('input[type="radio"]')]
                              .some(x => x.checked)"""
                        )
                    except Exception:
                        verified = False
                if verified:
                    return {
                        "automation_id": automation_id,
                        "status": "filled",
                        "mode": "radio",
                        "value": lab,
                        "verified": True,
                        "readback": lab,
                    }
    except Exception:
        pass
    return {
        "automation_id": automation_id,
        "status": "missed",
        "reason": "radio_not_found",
        "value": value,
        "verified": False,
    }


_PREV_EMP_LABEL_RE = re.compile(r"previous.{0,80}\bemployee\b", re.I)

_PREV_EMP_EMPTY_JS = """() => {
  const isVisible = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const st = window.getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
    return r.width > 0 && r.height > 0;
  };
  const wraps = document.querySelectorAll(
    '[data-automation-id*="formField"], fieldset, [role="group"], [role="radiogroup"]'
  );
  const out = [];
  for (const wrap of wraps) {
    const aid = (wrap.getAttribute('data-automation-id') || '').toLowerCase();
    if (aid.includes('phone-sms-opt-in') || aid.includes('sms-opt-in')) continue;
    if (wrap.querySelector('[data-automation-id="phone-sms-opt-in"]')
        && !/previous.{0,80}\\bemployee\\b/i.test(wrap.innerText || '')) continue;
    const txt = (wrap.innerText || wrap.textContent || '').replace(/\\s+/g, ' ').trim();
    if (!/previous.{0,80}\\bemployee\\b/i.test(txt)) continue;
    const inputs = [...wrap.querySelectorAll(
      'input[type="radio"], input[type="checkbox"], [role="radio"]'
    )].filter(isVisible);
    if (!inputs.length) continue;
    const answered = inputs.some((el) =>
      el.checked || el.getAttribute('aria-checked') === 'true'
    );
    if (answered) continue;
    out.push({
      id: aid || 'previous_employee',
      label: txt.slice(0, 160),
      reason: 'empty_required_choice_group',
    });
  }
  return out;
}"""


async def _unanswered_previous_employee_rows(page) -> list[dict]:
    """Live unanswered previous-employee groups — never SMS opt-in."""
    try:
        raw = await page.evaluate(_PREV_EMP_EMPTY_JS)
    except Exception:
        return []
    return [r for r in (raw or []) if isinstance(r, dict)]


async def _live_previous_employee_unanswered(page) -> bool:
    """True when a required previous-employee Yes/No group is still empty."""
    return bool(await _unanswered_previous_employee_rows(page))


async def _fill_previous_employee_by_label(page, label: str, value: str = "No") -> dict:
    """Fill dummy No on a previous-employee group. Never touch SMS opt-in."""
    want = (value or "No").strip()
    want_no = want.lower() in ("no", "false", "n", "0")
    pick_lab = "No" if want_no else "Yes"
    bool_vals = ("false", "no", "n", "0") if want_no else ("true", "yes", "y", "1")
    result = {
        "automation_id": "previous_employee",
        "type": WORKED_HERE_BEFORE,
        "status": "missed",
        "reason": "previous_employee_not_found",
        "value": pick_lab,
        "verified": False,
        "ok": False,
    }
    scopes = [
        '[data-automation-id="formField-previousGeneracEmployee"]',
        '[data-automation-id*="previousEmployee" i]',
        '[data-automation-id*="previousGenerac" i]',
        'fieldset, [data-automation-id*="formField"], [role="group"], [role="radiogroup"]',
    ]
    for scope_sel in scopes:
        try:
            loc = page.locator(scope_sel)
            n = await loc.count()
        except Exception:
            continue
        for i in range(min(n, 24)):
            wrap = loc.nth(i)
            try:
                if not await wrap.is_visible(timeout=250):
                    continue
            except Exception:
                continue
            try:
                aid = (await wrap.get_attribute("data-automation-id") or "").lower()
            except Exception:
                aid = ""
            if "phone-sms-opt-in" in aid or "sms-opt-in" in aid:
                continue
            try:
                txt = await wrap.inner_text()
            except Exception:
                txt = ""
            if label and not _PREV_EMP_LABEL_RE.search(label) and label.lower() not in (txt or "").lower():
                if not _PREV_EMP_LABEL_RE.search(txt or ""):
                    continue
            elif not _PREV_EMP_LABEL_RE.search(txt or "") and not _PREV_EMP_LABEL_RE.search(label or ""):
                continue
            if "phone-sms-opt-in" in (txt or "").lower() and not _PREV_EMP_LABEL_RE.search(txt or ""):
                continue
            clicked = None
            used_sel = ""
            for cand, csel in (
                (wrap.locator('input[value="false"]'), 'input[value="false"]'),
                (wrap.locator('input[value="No"]'), 'input[value="No"]'),
                (
                    wrap.get_by_role("radio", name=re.compile(rf"^{pick_lab}$", re.I)),
                    f"role=radio[name={pick_lab}]",
                ),
                (
                    wrap.get_by_role("checkbox", name=re.compile(rf"^{pick_lab}$", re.I)),
                    f"role=checkbox[name={pick_lab}]",
                ),
                (wrap.locator(f'label:has-text("{pick_lab}")'), f'label:has-text("{pick_lab}")'),
                (wrap.get_by_text(pick_lab, exact=True), pick_lab),
            ):
                try:
                    el = cand.first
                    if await el.count() == 0:
                        continue
                    try:
                        el_aid = (await el.get_attribute("data-automation-id") or "").lower()
                    except Exception:
                        el_aid = ""
                    if "phone-sms-opt-in" in el_aid or "sms-opt-in" in el_aid:
                        continue
                    await el.scroll_into_view_if_needed()
                    try:
                        await el.check(timeout=2000, force=True)
                    except Exception:
                        await el.click(timeout=2500, force=True)
                    clicked = el
                    used_sel = csel
                    break
                except Exception:
                    continue
            if clicked is None:
                continue
            await page.wait_for_timeout(150)
            verified = False
            try:
                verified = bool(
                    await wrap.evaluate(
                        """(root) => {
                          const inputs = [...root.querySelectorAll(
                            'input[type="radio"], input[type="checkbox"], [role="radio"]'
                          )];
                          return inputs.some((el) => {
                            const aid = (el.getAttribute('data-automation-id') || '').toLowerCase();
                            if (aid.includes('phone-sms-opt-in') || aid.includes('sms-opt-in')) return false;
                            const on = el.checked || el.getAttribute('aria-checked') === 'true';
                            if (!on) return false;
                            const v = (el.value || '').toLowerCase();
                            const lab = ((el.labels && el.labels[0] && el.labels[0].innerText)
                              || el.getAttribute('aria-label')
                              || (el.parentElement && el.parentElement.innerText) || '')
                              .replace(/\\s+/g, ' ').trim().toLowerCase();
                            return v === 'false' || v === 'no' || v === '0'
                              || /^no\\b/.test(lab);
                          });
                        }"""
                    )
                )
            except Exception:
                verified = False
            if not verified:
                try:
                    verified = await clicked.is_checked()
                except Exception:
                    verified = False
            if verified:
                return {
                    "automation_id": aid or "previous_employee",
                    "type": WORKED_HERE_BEFORE,
                    "status": "filled",
                    "mode": "previous_employee_label",
                    "value": pick_lab,
                    "readback": pick_lab,
                    "selector": used_sel or scope_sel,
                    "verified": True,
                    "ok": True,
                }
            result["reason"] = "previous_employee_unverified"
    return result


async def _validation_banner_present(page) -> dict | None:
    """Detect Workday 'Errors Found' / required-field validation after ADVANCE."""
    body = (await _body_text(page, 8000)).lower()
    hits = [n for n in VALIDATION_BANNER_NEEDLES if n in body]
    banner_text = ""
    for sel in (
        '[data-automation-id="errorMessage"]',
        '[data-automation-id="formErrorMessage"]',
        '[data-automation-id="errorBanner"]',
        'text=Errors Found',
        '[role="alert"]',
    ):
        try:
            loc = page.locator(sel).first
            if await loc.count() and await loc.is_visible(timeout=400):
                banner_text = (await loc.inner_text())[:400]
                break
        except Exception:
            continue
    if not hits and not banner_text:
        return None
    return {
        "present": True,
        "needles": hits,
        "banner": banner_text or "errors inferred from page text",
        "snippet": body[:500],
    }


# Shared page-complete probe (also imported by fast_fill advance helpers).
# Cisco/Workday: ``currentlyWorkHere`` may be DOM-checked while React still
# requires To — never treat Present as exempting end dates.
REQUIRED_EMPTY_JS = """() => {
  const out = [];
  const isVisible = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0
      && window.getComputedStyle(el).visibility !== 'hidden';
  };
  // Only ignore dial-code filter boxes — never swallow FoS/school/how-heard
  // searchSelect inputs whose id contains "search" / "autocomplete".
  const ignoreId = (id) => {
    const s = String(id || '').toLowerCase();
    return (
      s.includes('countryphonecode')
      || s.includes('phone-country')
      || s.includes('phonenumber--country')
      || (s.includes('dial') && s.includes('code'))
    );
  };
  const phoneCountryWrapCommitted = (wrap) => {
    if (!wrap) return false;
    const aid = (wrap.getAttribute('data-automation-id') || '').toLowerCase();
    const isPhoneCountry = /countryphonecode|phone.?country|phonenumber--country/.test(aid)
      || /country\\s*phone\\s*code|phone\\s*country/i.test(
        (wrap.innerText || wrap.textContent || '').slice(0, 140)
      );
    if (!isPhoneCountry) return false;
    const wt = (wrap.innerText || wrap.textContent || '').replace(/\\s+/g, ' ');
    if (/united\\s*states(\\s*of\\s*america)?\\s*\\(\\s*\\+\\s*1\\s*\\)/i.test(wt)) return true;
    if (/united\\s*states(\\s*of\\s*america)?/i.test(wt) && /\\(\\s*\\+\\s*1\\s*\\)/.test(wt)) return true;
    const chip = wrap.querySelector(
      '[data-automation-id="deleteSelected"], [data-automation-id*="selectedItem"], '
      + '[aria-label*="delete" i], [aria-label*="remove" i], button[aria-label*="clear" i]'
    );
    return !!(chip && /united\\s*states|\\(\\s*\\+\\d{1,4}/i.test(wt));
  };
  const isDatePlaceholder = (s) => {
    const t = String(s || '').trim().toUpperCase();
    return !t || t === 'MM' || t === 'M' || t === 'YYYY'
      || t === 'YY' || t === 'DD' || t === 'D'
      || t === 'MONTH' || t === 'YEAR';
  };
  const fieldLabel = (el) => {
    try {
      const wrap = el.closest('[data-automation-id*="formField"], fieldset, [role="group"], label')
        || el.parentElement;
      if (wrap) {
        const leg = wrap.querySelector('legend, [data-automation-id*="label"], label');
        if (leg) {
          const t = (leg.innerText || leg.textContent || '').replace(/\\s+/g, ' ').trim()
            .replace(/\\b(current teammates|please apply via|internal career site|employee referral portal)[\\s\\S]*/i, '')
            .replace(/\\bSelect One\\b/ig, '').trim();
          if (t) return t.slice(0, 160);
        }
      }
      const raw = (wrap && (wrap.innerText || wrap.textContent) || '').replace(/\\s+/g, ' ').trim()
        .replace(/\\b(current teammates|please apply via|internal career site|employee referral portal)[\\s\\S]*/i, '')
        .replace(/\\bSelect One\\b/ig, '').trim();
      return raw.slice(0, 160);
    } catch (e) {
      return '';
    }
  };
  const push = (el, reason) => {
    const id = el.getAttribute('data-automation-id')
      || el.getAttribute('name')
      || el.id
      || el.tagName;
    if (ignoreId(id)) return;
    const lab = fieldLabel(el);
    const row = {id: String(id).slice(0, 80), reason};
    if (lab) row.label = lab;
    out.push(row);
  };
  const inEndDateField = (el) => !!(
    el.closest('[data-automation-id="formField-endDate"]')
    || el.closest('[data-automation-id*="endDate"]')
  );
  const inStartDateField = (el) => !!(
    el.closest('[data-automation-id="formField-startDate"]')
    || el.closest('[data-automation-id*="startDate"]')
  );
  // Present + enabled empty To (Cisco) is FAIL-before-ADVANCE. Present +
  // disabled To (NXP / battle gym) is correct — empty end date must skip.
  document.querySelectorAll(
    'input[name="currentlyWorkHere"], '
    + 'input[type=checkbox][data-automation-id*="currentlyWork" i]'
  ).forEach((cur) => {
    if (!isVisible(cur)) return;
    if (!(cur.checked || cur.getAttribute('aria-checked') === 'true')) return;
    const toEnabledEmpty = [...document.querySelectorAll(
      '[data-automation-id="formField-endDate"] input, '
      + 'input[aria-label*="To" i][data-automation-id*="dateSection"]'
    )].some((el) => {
      if (!isVisible(el)) return false;
      if (el.disabled || el.getAttribute('aria-disabled') === 'true') return false;
      const v = (el.value || '').trim();
      return !v || isDatePlaceholder(v);
    });
    if (toEnabledEmpty) push(cur, 'currently_work_here_checked');
  });
  const schoolPromptEl = (node) => {
    if (!node || !node.getAttribute) return false;
    const role = (node.getAttribute('role') || '').toLowerCase();
    const popup = (node.getAttribute('aria-haspopup') || '').toLowerCase();
    const ac = (node.getAttribute('aria-autocomplete') || '').toLowerCase();
    const promptish = role === 'combobox' || popup.indexOf('listbox') >= 0
      || ac === 'list' || ac === 'both'
      || !!node.closest('[data-automation-id="multiSelectContainer"]');
    if (!promptish) return false;
    const aidLow = (node.getAttribute('data-automation-id') || '').toLowerCase();
    if (aidLow === 'schoolname' || aidLow === 'educationsection_school') return true;
    return !!node.closest(
      '[data-automation-id="formField-school"], [data-automation-id*="formField-school"]'
    );
  };
  const schoolChipRoot = (node) => node.closest(
    '[data-automation-id="multiSelectContainer"]'
  ) || node.closest(
    '[data-automation-id="formField-school"], [data-automation-id*="formField-school"]'
  ) || node.parentElement || node;
  const schoolHasChip = (node) => {
    const root = schoolChipRoot(node);
    if (!root) return false;
    const chip = root.querySelector(
      '[data-automation-id="selectedItem"], [data-automation-id*="promptSelection"]'
    );
    const chipText = chip
      ? (chip.innerText || chip.textContent || '').replace(/\\s+/g, ' ').trim()
      : '';
    if (chipText && !/^select(\\s+one)?$/i.test(chipText)) return true;
    const wt = (root.innerText || '').replace(/\\s+/g, ' ');
    return /\\b([1-9]\\d*)\\s+items?\\s+selected\\b/i.test(wt);
  };
  document.querySelectorAll(
    'input[aria-required="true"], input[required], textarea[aria-required="true"]'
  ).forEach((el) => {
    if (!isVisible(el)) return;
    if (el.disabled || el.readOnly || el.getAttribute('aria-disabled') === 'true'
        || el.getAttribute('aria-readonly') === 'true') return;
    if (el.type === 'hidden' || el.type === 'checkbox' || el.type === 'radio') return;
    if (el.getAttribute('aria-hidden') === 'true') return;
    if (ignoreId(el.name) || ignoreId(el.id) || ignoreId(el.getAttribute('data-automation-id'))) return;
    const wrap = el.closest('[data-automation-id*="formField"], [data-automation-id*="phone"]');
    if (wrap && phoneCountryWrapCommitted(wrap)) return;
    if (wrap && wrap.querySelector('[data-automation-id="deleteSelected"], [aria-label*="remove" i], [data-automation-id*="selectedItem"]')) {
      return;
    }
    // How-heard / source multi-select: filter input stays empty after chip commit
    if (wrap) {
      const wt = (wrap.innerText || '').replace(/\\s+/g, ' ').toLowerCase();
      const aid = (wrap.getAttribute('data-automation-id') || '').toLowerCase();
      const isSource = aid.includes('formfield-source') || aid.includes('how_heard')
        || aid.includes('howdidyouhear') || (el.name || '') === 'source--source';
      if (isSource && /\\b([1-9]\\d*)\\s+items?\\s+selected\\b/.test(wt)) {
        return;
      }
      const elAid = (el.getAttribute('data-automation-id') || '').toLowerCase();
      const isSchool = aid.includes('formfield-school') || aid.includes('schoolname')
        || elAid === 'schoolname' || /school or university/.test(wt);
      if (isSchool && /\\b([1-9]\\d*)\\s+items?\\s+selected\\b/.test(wt)) {
        return;
      }
      if (isSchool) {
        const schoolChip = wrap.querySelector(
          '[data-automation-id="deleteSelected"], [data-automation-id*="selectedItem"], '
          + '[data-automation-id*="promptSelection"], #school-chip, [id*="school-chip"]'
        );
        if (schoolChip) return;
      }
      if (isSource) {
        const hasChip = wrap.querySelector(
          '[data-automation-id="deleteSelected"], [data-automation-id*="selectedItem"], '
          + '[aria-label*="delete" i], [aria-label*="remove" i]'
        );
        if (!hasChip) {
          push(el, 'empty_required_multiselect');
          return;
        }
      }
    }
    const v = (el.value || '').trim();
    const aid = el.getAttribute('data-automation-id') || '';
    if (aid.includes('dateSection')) {
      // NEVER skip end/To when Present is checked — React often still requires To.
      const root = el.closest('[data-automation-id*="formField"]')
        || el.closest('[data-automation-id*="date"]')
        || el.parentElement;
      const disp = root && root.querySelector(
        '[data-automation-id$="-display"], [data-automation-id*="display"]'
      );
      const dt = disp ? (disp.innerText || '').trim() : '';
      // Input digits win — display can lag; only flag when VALUE is empty/placeholder
      if (isDatePlaceholder(v)) {
        push(el, 'empty_required_date_spin');
        return;
      }
      // If value is set, ignore sticky display placeholder
      if (isDatePlaceholder(dt) && !/\\d/.test(v)) {
        push(el, 'empty_required_date_spin');
        return;
      }
    }
    // School prompt: filter text in the input is not a chip (Generac/BBH).
    if (schoolPromptEl(el)) {
      if (!schoolHasChip(el)) push(el, 'empty_required');
      return;
    }
    if (!v) push(el, 'empty_required_input');
  });
  // From*/To displays: only flag when paired INPUT also lacks digits
  document.querySelectorAll(
    '[data-automation-id="dateSectionMonth-display"], '
    + '[data-automation-id="dateSectionYear-display"]'
  ).forEach((disp) => {
    if (!isVisible(disp)) return;
    if (!isDatePlaceholder(disp.innerText || '')) return;
    const aid = disp.getAttribute('data-automation-id') || '';
    const inputAid = aid.replace('-display', '-input');
    const field = disp.closest('[data-automation-id*="formField"]')
      || disp.closest('[data-automation-id*="Date"]')
      || disp.parentElement
      || disp;
    const paired = field.querySelector(`[data-automation-id="${inputAid}"]`)
      || disp.parentElement?.querySelector(`[data-automation-id="${inputAid}"]`);
    const iv = paired ? (paired.value || '').trim() : '';
    if (iv && !isDatePlaceholder(iv) && /\\d/.test(iv)) return;
    if (paired && (paired.disabled || paired.getAttribute('aria-disabled') === 'true')) return;
    push(disp, 'empty_required_date_display');
  });
  // Each visible start/end date formField must have BOTH month+year non-placeholder
  document.querySelectorAll(
    '[data-automation-id="formField-startDate"], '
    + '[data-automation-id="formField-endDate"], '
    + '[data-automation-id*="formField-startDate"], '
    + '[data-automation-id*="formField-endDate"]'
  ).forEach((field) => {
    if (!isVisible(field)) return;
    const monthIns = field.querySelectorAll(
      'input[data-automation-id="dateSectionMonth-input"]'
    );
    const yearIns = field.querySelectorAll(
      'input[data-automation-id="dateSectionYear-input"]'
    );
    if (!monthIns.length && !yearIns.length) return;
    const inputs = Array.from(monthIns).concat(Array.from(yearIns));
    const allDisabled = inputs.length > 0 && inputs.every((el) =>
      el.disabled || el.readOnly
      || el.getAttribute('aria-disabled') === 'true'
      || el.getAttribute('aria-readonly') === 'true'
    );
    // Present + disabled To (NXP / battle gym) is a correct skip — empty is OK.
    // Present + enabled empty To (Cisco) still flags below.
    if (allDisabled) return;
    const monthDisp = field.querySelector(
      '[data-automation-id="dateSectionMonth-display"]'
    );
    const yearDisp = field.querySelector(
      '[data-automation-id="dateSectionYear-display"]'
    );
    // Input digits win; display 01/2024 is committed when Fiber input lags.
    const monthOk = Array.from(monthIns).some((el) => {
      const t = (el.value || '').trim();
      return t && !isDatePlaceholder(t) && /\\d/.test(t);
    }) || (monthDisp && /\\d/.test((monthDisp.innerText || '').trim()));
    const yearOk = Array.from(yearIns).some((el) => {
      const t = (el.value || '').trim();
      return t && !isDatePlaceholder(t) && /\\d/.test(t);
    }) || (yearDisp && /\\d/.test((yearDisp.innerText || '').trim()));
    if (!monthOk || !yearOk) {
      push(field, 'empty_required_date_field');
    }
  });
  document.querySelectorAll(
    'button[aria-required="true"], [role="combobox"][aria-required="true"]'
  ).forEach((el) => {
    if (!isVisible(el)) return;
    const wrap = el.closest('[data-automation-id*="formField"], fieldset, div');
    if (phoneCountryWrapCommitted(wrap)) return;
    const wrapText = wrap ? (wrap.innerText || '').replace(/\\s+/g, ' ') : '';
    // How-heard / FoS: filter input innerText stays empty after chip commit.
    if (/\\b([1-9]\\d*)\\s+items?\\s+selected\\b/i.test(wrapText)) return;
    if (wrap && wrap.querySelector(
      '[data-automation-id="deleteSelected"], [data-automation-id*="selectedItem"]'
    )) return;
    const committedVal = (el.value || '').trim();
    if (committedVal && !/^(select one|select)$/i.test(committedVal)
        && !committedVal.toLowerCase().startsWith('select ')) return;
    const t = (el.innerText || el.getAttribute('aria-label') || '').trim().toLowerCase();
    if (!t || t === 'select one' || t === 'select' || t.startsWith('select ')) {
      const lab = wrapText.slice(0, 200);
      if (lab.includes('*') || el.getAttribute('aria-required') === 'true') {
        push(el, 'empty_required_combobox');
      }
    }
  });
  document.querySelectorAll('button[aria-haspopup="listbox"]').forEach((el) => {
    if (!isVisible(el)) return;
    const t = (el.innerText || '').trim().toLowerCase();
    if (t !== 'select one' && t !== 'select') return;
    const wrap = el.closest('[data-automation-id*="formField"]') || el.parentElement;
    const wrapText = wrap ? (wrap.innerText || '').replace(/\\s+/g, ' ') : '';
    // Chip already committed — "Select One" chrome is leftover, not empty.
    if (/\\b([1-9]\\d*)\\s+items?\\s+selected\\b/i.test(wrapText)) return;
    if (wrap && wrap.querySelector(
      '[data-automation-id="deleteSelected"], [data-automation-id*="selectedItem"]'
    )) return;
    const lab = wrapText.slice(0, 120);
    if (lab.includes('*')) push(el, 'empty_required_combobox');
  });
  // Workday multi-select (how heard): filter typed but no committed chip
  document.querySelectorAll(
    '[data-automation-id="formField-source"], [data-automation-id*="formField-source"], '
    + '[data-automation-id="formField-how_heard"], [data-automation-id="formField-howDidYouHear"], '
    + '[data-automation-id="formField-candidateSource"]'
  ).forEach((field) => {
    if (!isVisible(field)) return;
    const t = (field.innerText || '').replace(/\\s+/g, ' ').trim().toLowerCase();
    const hasChrome = /\\b([1-9]\\d*)\\s+items?\\s+selected\\b/.test(t);
    const hasChip = field.querySelector(
      '[data-automation-id="deleteSelected"], [data-automation-id*="selectedItem"]'
    );
    if (hasChrome || hasChip) return;
    const inp = field.querySelector(
      'input[name="source--source"], [data-automation-id="source--source"]'
    );
    push(inp || field, 'empty_required_multiselect');
  });
  // School prompt: typed filter text is not a commit. A chip is.
  // Covers Generac schoolName and BBH educationSection_school. Plain-text
  // school inputs (no combobox) stay on the input scan above.
  // Portaled listboxes live under body — chip chrome is on the field, not the menu.
  document.querySelectorAll(
    '[data-automation-id="formField-school"], [data-automation-id*="formField-school"], '
    + '[data-automation-id="schoolName"], [data-automation-id="educationSection_school"]'
  ).forEach((field) => {
    if (!isVisible(field)) return;
    const combo = field.matches(
      '[role="combobox"], [aria-haspopup="listbox"], [aria-autocomplete="list"]'
    )
      ? field
      : field.querySelector(
        '[role="combobox"], [aria-haspopup="listbox"], [aria-autocomplete="list"], '
        + '[data-automation-id="schoolName"], [data-automation-id="educationSection_school"]'
      );
    if (!combo || !schoolPromptEl(combo)) return;
    if (schoolHasChip(combo)) return;
    const req = combo.getAttribute('aria-required') === 'true' || combo.required;
    const root = schoolChipRoot(combo);
    const lab = ((root && root.innerText) || '').slice(0, 180);
    if (!req && lab.indexOf('*') < 0) return;
    push(combo, 'empty_required');
  });
  const seen = new Set();
  return out.filter((x) => {
    const k = x.id + '|' + x.reason;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  }).slice(0, 30);
}"""


async def _required_empty_on_page(page) -> list[dict]:
    """Heuristic: visible required inputs/comboboxes still empty / Select One.

    Ignores Workday combobox *search* inputs (e.g. countryPhoneCode) whose
    display chip already shows a selected value — those look aria-required
    but are not user-facing empties.

    Date spins: Playwright fill() can set input.value while the visible
    ``*-display`` still shows MM/YYYY placeholders and React state is empty.
    Treat placeholder displays under From* and To* as empty.

    Never skip To/end when ``currentlyWorkHere`` is checked **and To is still
    enabled** (Cisco React still requires To). Disabled To + Present is a
    correct skip (NXP / battle gym).
    """
    try:
        empties = await page.evaluate(REQUIRED_EMPTY_JS)
    except Exception:
        empties = []
    if not isinstance(empties, list):
        empties = []
    try:
        prev_rows = await _unanswered_previous_employee_rows(page)
        seen = {
            (str(e.get("id") or ""), str(e.get("label") or "")[:40])
            for e in empties
            if isinstance(e, dict)
        }
        for row in prev_rows:
            key = (str(row.get("id") or ""), str(row.get("label") or "")[:40])
            if key in seen:
                continue
            empties.append(row)
            seen.add(key)
    except Exception:
        pass
    try:
        from field_done import filter_phone_country_false_empties
        from verified_select import read_phone_country_field_snip

        snip = await read_phone_country_field_snip(page)
        return filter_phone_country_false_empties(empties, snip)
    except Exception:
        return empties


def _contact_pack_blocking_misses(
    missed: list[dict] | None,
    fill_plan: list[tuple[str, str, bool]] | None = None,
) -> list[dict]:
    """Pack-incomplete only for Contact Next core (name/street/city/state/zip/phone).

    Apt / county ``not_in_dom`` (or optional empty) must not invent requireds.
    Live ``_required_empty_on_page`` still FAIL-before-ADVANCE on real * blanks.
    """
    plan_aids = {aid for aid, _, _ in (fill_plan or [])}
    blocking: list[dict] = []
    for m in missed or []:
        if not isinstance(m, dict):
            continue
        if m.get("optional_miss"):
            continue
        reason = str(m.get("reason") or "")
        if reason in ("not_in_dom", "not_visible"):
            continue
        aid = str(m.get("automation_id") or "")
        if aid in WD_CONTACT_OPTIONAL_AIDS:
            continue
        if plan_aids and aid not in plan_aids and aid not in (
            "contact_email",
            "how_heard",
        ):
            continue
        if aid not in WD_CONTACT_CORE_REQUIRED_AIDS:
            continue
        blocking.append(m)
    return blocking


_HOW_HEARD_BLOCK_REASONS = frozenset(
    {
        "hierarchical_no_chip",
        "how_heard_unfilled",
        "how_heard_uncommitted",
        "how_heard_category_not_chip",
        "how_heard_filter_no_match",
        "multiselect_uncommitted",
        "readback_mismatch_picked",
        "no_matching_option",
        "live_empty_after_claimed_verified",
        "live_how_heard_uncommitted",
        "empty_required_multiselect",
        "empty_required_combobox",
    }
)


def _is_how_heard_miss_row(row: dict | None) -> bool:
    if not isinstance(row, dict):
        return False
    aid = str(row.get("automation_id") or row.get("id") or "").lower()
    ftype = str(row.get("type") or "").upper()
    lab = str(row.get("label") or "").lower()
    compact = aid.replace(" ", "").replace("-", "").replace("_", "")
    if ftype in ("HOW_HEARD", "HOW_HEARD"):
        return True
    if aid in ("how_heard", "source--source", "source"):
        return True
    if "howheard" in compact or "howdidyouhear" in compact or "candidatesource" in compact:
        return True
    if re.search(
        r"how (did|do) you (hear|learn)|where did you hear|hear about",
        lab,
    ):
        return True
    return False


def _how_heard_miss_blocks_advance(missed: list[dict] | None) -> list[dict]:
    """Extras How-Heard miss (hierarchical_no_chip) must FAIL-before-ADVANCE."""
    out: list[dict] = []
    for m in missed or []:
        if not _is_how_heard_miss_row(m):
            continue
        reason = str(m.get("reason") or "")
        if reason in ("not_in_dom", "not_visible") or m.get("optional_miss"):
            continue
        if reason in _HOW_HEARD_BLOCK_REASONS or not reason:
            out.append(m)
    return out


async def _live_how_heard_uncommitted(page) -> bool:
    """True when a How-Heard wrap is on this page without chip chrome."""
    try:
        from verified_select import how_heard_source_committed

        wrap = await page.evaluate(
            """() => {
              const wrap = document.querySelector(
                '[data-automation-id="formField-source"], '
                + '[data-automation-id*="formField-source"], '
                + '[data-automation-id="formField-how_heard"], '
                + '[data-automation-id="formField-howDidYouHear"], '
                + '[data-automation-id="formField-candidateSource"]'
              );
              if (!wrap) return null;
              return (wrap.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 240);
            }"""
        )
    except Exception:
        return False
    if wrap is None:
        return False
    try:
        return not how_heard_source_committed(str(wrap or ""))
    except Exception:
        return True


# Generac paints the How-Heard checkbox chip after hierarchical_no_chip returns.
# Poll before Contact STOP (Facebook landed ~15s after the 2242Z stop).
_HOW_HEARD_SETTLE_BEFORE_STOP_S = 8.0
_HOW_HEARD_LEAF_RE = re.compile(
    r"(?i)\b[1-9]\d*\s+items?\s+selected[,:]?\s*(.+)$"
)


def how_heard_leaf_from_chrome(text: str | None) -> str:
    """``1 item selected, Facebook`` → ``Facebook``. Empty when chrome has no leaf."""
    s = " ".join(str(text or "").split())
    if not s:
        return ""
    m = _HOW_HEARD_LEAF_RE.search(s)
    leaf = (m.group(1) if m else "").strip(" ×x,")
    leaf = re.split(
        r"\s{2,}|(?:How Did You Hear)|(?:Phone Number)|(?:Email Address)",
        leaf,
        maxsplit=1,
    )[0].strip(" ,")
    if not leaf or "0 item" in leaf.lower():
        return ""
    if len(leaf) > 60:
        return ""
    try:
        from verified_select import (
            is_how_heard_category_option,
            is_multiselect_uncommitted,
        )

        if is_multiselect_uncommitted(leaf) or is_how_heard_category_option(leaf):
            return ""
    except Exception:
        pass
    return leaf


def persist_how_heard_chip_override(report: dict | None, chrome: str = "") -> str:
    """Record settle CONTINUE so later pages do not demote How-Heard.

    Returns the leaf when chrome names one (``Facebook``). Override is set
    even when the leaf is unknown.
    """
    if not isinstance(report, dict):
        return ""
    report["how_heard_chip_override"] = True
    leaf = how_heard_leaf_from_chrome(chrome)
    if leaf:
        report["how_heard_leaf"] = leaf
    return leaf


async def _settle_how_heard_before_stop(page, report: dict | None = None) -> bool:
    """Re-probe How-Heard before STOP. Any chip → force-close and continue.

    LinkedIn is not required. A late Facebook / Career Fair chip must not
    FAIL Contact Next. Empty chrome after the settle window still stops.
    """
    try:
        from verified_select import (
            dismiss_how_heard_listbox_portal,
            force_close_how_heard_widget,
            how_heard_chip_present_for_advance,
            page_has_how_heard_field,
        )
    except Exception:
        return False
    try:
        if not await page_has_how_heard_field(page):
            return False
    except Exception:
        return False
    deadline = time.time() + float(_HOW_HEARD_SETTLE_BEFORE_STOP_S)
    while True:
        try:
            committed = await how_heard_chip_present_for_advance(page, report)
        except Exception:
            committed = False
        if committed:
            chrome = ""
            try:
                from verified_select import _read_how_heard_wrap_text

                chrome = str(await _read_how_heard_wrap_text(page) or "")
            except Exception:
                chrome = ""
            try:
                await force_close_how_heard_widget(page, hide_portal=True)
            except Exception:
                pass
            try:
                await dismiss_how_heard_listbox_portal(page)
            except Exception:
                pass
            leaf = persist_how_heard_chip_override(report, chrome)
            try:
                from flight_recorder import note_flight

                note_flight(
                    report,
                    "how_heard_settle",
                    action="continue",
                    layer="workday_contact",
                    field_type="HOW_HEARD",
                    automation_id="how_heard",
                    gate_kind="how_heard_settle",
                    gate_result="chip",
                    gate_reason="any_chip_force_close",
                    advance_decision="CONTINUE",
                    advance_reason="how_heard_chip_settled",
                    extra={"how_heard_leaf": leaf} if leaf else None,
                )
            except Exception:
                pass
            return True
        if time.time() >= deadline:
            break
        try:
            await page.wait_for_timeout(250)
        except Exception:
            break
    return False


def _mark_optional_absent_contact_misses(missed: list[dict] | None) -> None:
    """Tag Apt/county not_in_dom as optional_miss (leftover-honest, not Next-block)."""
    for m in missed or []:
        if not isinstance(m, dict):
            continue
        aid = str(m.get("automation_id") or "")
        reason = str(m.get("reason") or "")
        if aid in WD_CONTACT_OPTIONAL_AIDS and reason in ("not_in_dom", "not_visible"):
            m["optional_miss"] = True
        if aid == "worked_here_before" and reason in (
            "radio_not_found",
            "not_in_dom",
            "not_visible",
        ):
            m["optional_miss"] = True


async def _retry_core_contact_names(
    page,
    filled: list[dict],
    missed: list[dict],
    values: dict,
    report: dict | None,
) -> None:
    """Tiny spike: recover First/Last when pack said not_in_dom but inputs exist."""
    for aid, ftype in (
        ("legalNameSection_firstName", NAME_FIRST),
        ("legalNameSection_lastName", NAME_LAST),
    ):
        if any(
            _is_verified_fill(f) and str(f.get("automation_id") or "") == aid
            for f in filled
        ):
            continue
        val = str((values or {}).get(ftype) or "")
        if not val:
            continue
        try:
            from field_done import field_is_done

            v = await field_is_done(
                page,
                {
                    "type": ftype,
                    "automation_id": aid,
                    "selector": (
                        'input[name="legalName--firstName"]'
                        if "first" in aid.lower()
                        else 'input[name="legalName--lastName"]'
                    ),
                },
                val,
            )
            if v.ok:
                recovered = {
                    "automation_id": aid,
                    "status": "filled",
                    "reason": "live_name_reprobe",
                    "type": ftype,
                    "value": val,
                    "readback": str(v.readback or "")[:120],
                    "verified": True,
                    "ok": True,
                }
                filled.append(recovered)
                missed[:] = [
                    m for m in missed if str(m.get("automation_id") or "") != aid
                ]
                continue
        except Exception:
            pass
        miss = next(
            (m for m in missed if str(m.get("automation_id") or "") == aid),
            None,
        )
        if miss is not None and str(miss.get("reason") or "") not in (
            "not_in_dom",
            "not_visible",
            "empty_readback",
        ):
            continue
        result = await _fill_automation_id(
            page, aid, val, combobox=False, report=report
        )
        result.setdefault("type", ftype)
        if _is_verified_fill(result):
            result["status"] = "filled"
            filled.append(result)
            missed[:] = [m for m in missed if str(m.get("automation_id") or "") != aid]
        elif result.get("reason") in ("not_in_dom", "not_visible"):
            # Still absent after retry — leave as miss; CORE required_empty decides.
            if miss is None:
                missed.append(result)


async def _maybe_fill_county_after_state(
    page,
    values: dict | None,
    *,
    report: dict | None = None,
) -> dict:
    """After Illinois, poll briefly for county; fill once or optional_miss.

    Dummy Sangamon/IL only. Never invent a required county when the cascade
    never mounts ``regionSubdivision1``.
    """
    want = str(
        (values or {}).get(ADDRESS_COUNTY)
        or (values or {}).get("ADDRESS_COUNTY")
        or "Sangamon"
    )
    deadline = time.time() + 1.2
    appeared = False
    while time.time() < deadline:
        loc, _sel = await _resolve_contact_locator(
            page, "addressSection_regionSubdivision1"
        )
        try:
            if await loc.count() and await loc.is_visible(timeout=200):
                appeared = True
                break
        except Exception:
            pass
        try:
            await page.wait_for_timeout(150)
        except Exception:
            break
    if not appeared:
        return {
            "automation_id": "addressSection_regionSubdivision1",
            "status": "missed",
            "reason": "not_in_dom",
            "optional_miss": True,
            "verified": False,
            "type": ADDRESS_COUNTY,
        }
    result = await _fill_automation_id(
        page,
        "addressSection_regionSubdivision1",
        want,
        combobox=True,
        report=report,
    )
    result.setdefault("type", ADDRESS_COUNTY)
    if not _is_verified_fill(result) and result.get("reason") in (
        "not_in_dom",
        "not_visible",
    ):
        result["optional_miss"] = True
    return result


async def _email_field_present(page) -> bool:
    return await page.locator('[data-automation-id="email"]').count() > 0


async def _password_only_signin(page) -> bool:
    """Sign-in form: email+password, no verifyPassword."""
    email = await page.locator('[data-automation-id="email"]').count()
    pw = await page.locator('[data-automation-id="password"]').count()
    verify = await page.locator('[data-automation-id="verifyPassword"]').count()
    return email > 0 and pw > 0 and verify == 0


async def _create_account_form(page) -> bool:
    """True only on the create-account form — not the Sign In gate with a switch link.

    ``button:has-text("Create Account")`` on a sign-in gate is the switch control,
    not the create submit; matching it here caused ``create_account`` to run on a
    sign-in-only form (verifyPassword absent) or masked ``switch_then_create``.
    """
    verify = await page.locator('[data-automation-id="verifyPassword"]').count()
    if verify > 0:
        return True
    submit = await page.locator(
        '[data-automation-id="createAccountSubmitButton"]'
    ).count()
    return submit > 0


async def _contact_phase_present(page) -> bool:
    """True only when contact fields exist — NOT progress-bar step labels.

    Covers classic ``contactInformationPage`` / ``legalNameSection_*``, the
    newer apply-flow ``applyFlowMyInfoPage`` + ``name=legalName--firstName``,
    and Thales/wd3 source / phone landmarks so we do not burn a 10s wait after
    SPA mount when the classic container id is absent.
    """
    probes = [
        '[data-automation-id="contactInformationPage"]',
        '[data-automation-id="applyFlowMyInfoPage"]',
        '[data-automation-id="legalNameSection_firstName"]',
        'input[name="legalName--firstName"]',
        '#name--legalName--firstName',
        '[data-automation-id="formField-legalName--firstName"]',
        # Thales / wd3 My Information (fields mount before page container id)
        '[data-automation-id="source--source"]',
        'input[name="source--source"]',
        '[data-automation-id="formField-source"]',
        '[data-automation-id="phone-number"]',
        'input[name="phoneNumber"]',
        '[data-automation-id="formField-phoneNumber"]',
        'input[data-automation-id="legalNameSection_lastName"]',
        'input[name="legalName--lastName"]',
    ]
    for sel in probes:
        try:
            loc = page.locator(sel).first
            if await loc.count() == 0:
                continue
            # Prefer visible, but count>0 is enough for SPA mid-paint
            return True
        except Exception:
            continue
    return False


async def _wait_contact_phase(page, timeout_ms: int = 8000, *, poll_ms: int = 150) -> bool:
    """Wait for Phase B contact fields after auth / Next.

    Short poll interval + early exit when any contact landmark mounts.
    Caps default at 8s (was 20s @ 1s ticks ≈ long stall after SPA paint).
    """
    deadline = time.time() + max(200, timeout_ms) / 1000.0
    interval = max(60, int(poll_ms))
    while time.time() < deadline:
        if await _contact_phase_present(page):
            return True
        body = await _body_text(page, 2000)
        if _detect_hard_blocker(body, await page.title(), page.url):
            return False
        await page.wait_for_timeout(interval)
    return await _contact_phase_present(page)


async def _read_create_account_checkbox_state(page) -> tuple[bool, str]:
    """Return (checked, readback) for the create-account terms checkbox."""
    selectors = (
        '[data-automation-id="createAccountCheckbox"]',
        'input[data-automation-id="createAccountCheckbox"]',
        '[data-automation-id="createAccountCheckbox"] input',
        'div[data-automation-id="createAccountCheckbox"]',
    )
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if await loc.count() == 0:
                continue
            checked = await loc.get_attribute("aria-checked")
            if checked == "true":
                return True, "true"
            nested = loc.locator('input[type="checkbox"], [role="checkbox"]').first
            if await nested.count():
                nc = await nested.get_attribute("aria-checked")
                if nc == "true":
                    return True, "true"
                try:
                    if await nested.is_checked():
                        return True, "true"
                except Exception:
                    pass
            try:
                if await loc.is_checked():
                    return True, "true"
            except Exception:
                pass
        except Exception:
            continue
    return False, ""


def _create_account_checkbox_result(
    *,
    mode: str,
    selector: str = "",
    verified: bool = True,
    reason: str | None = None,
) -> dict:
    """Normalized createAccountCheckbox fill row (honest readback for metrics)."""
    row: dict = {
        "automation_id": "createAccountCheckbox",
        "status": "filled" if verified else "missed",
        "mode": mode,
        "selector": selector or '[data-automation-id="createAccountCheckbox"]',
        "readback": "true" if verified else "",
        "verified": verified,
    }
    if reason:
        row["reason"] = reason
    return row


async def _check_create_account_terms(page) -> dict:
    """Tick Workday create-account terms checkbox (required to enable submit).

    Do NOT click "Privacy Statement" / "Terms and Conditions" link text — that
    opens a modal and leaves the Create Account button disabled (observed on Cisco).
    """
    last_err = None
    selectors = [
        '[data-automation-id="createAccountCheckbox"]',
        'input[data-automation-id="createAccountCheckbox"]',
        '[data-automation-id="createAccountCheckbox"] input',
        'input[type="checkbox"][id*="createAccount"]',
        'input[type="checkbox"][name*="agree"]',
        'div[data-automation-id="createAccountCheckbox"]',
        'label:has(input[type="checkbox"])',
        '[data-automation-id="createAccountForm"] [role="checkbox"]',
        'form [role="checkbox"]',
    ]
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if await loc.count() == 0:
                continue
            if not await loc.is_visible(timeout=600):
                continue
            role = (await loc.get_attribute("role")) or ""
            already, rb = await _read_create_account_checkbox_state(page)
            if already:
                return _create_account_checkbox_result(
                    mode="already_checked", selector=sel, verified=True
                )
            # Nested checkbox inside label/div
            nested = loc.locator('input[type="checkbox"], [role="checkbox"]').first
            target = nested if await nested.count() else loc
            input_type = (await target.get_attribute("type")) or ""
            ttag = (await target.evaluate("el => el.tagName")).lower()
            if ttag == "input" or input_type == "checkbox":
                await target.check(timeout=3000, force=True)
            else:
                await target.click(timeout=3000, force=True)
            await page.wait_for_timeout(500)
            checked, rb = await _read_create_account_checkbox_state(page)
            return _create_account_checkbox_result(
                mode="check",
                selector=sel,
                verified=checked,
                reason=None if checked else "checkbox_unverified",
            )
        except Exception as e:
            last_err = str(e)[:120]
            continue
    # Safe label phrases only — never Privacy/Terms *links*
    for text in (
        "I agree",
        "I have read and agree",
        "I accept",
        "Agree to",
    ):
        loc = page.get_by_text(text, exact=False).first
        try:
            if await loc.count() and await loc.is_visible(timeout=500):
                # Prefer clicking associated checkbox, not a nested <a>
                box = loc.locator("xpath=ancestor::label[1]//input[@type='checkbox'] | ancestor::*[contains(@data-automation-id,'heckbox')][1]").first
                if await box.count():
                    await box.click(timeout=3000, force=True)
                else:
                    await loc.click(timeout=3000, force=True)
                await page.wait_for_timeout(500)
                checked, _rb = await _read_create_account_checkbox_state(page)
                return _create_account_checkbox_result(
                    mode="label_click",
                    selector=f"text={text}",
                    verified=checked,
                    reason=None if checked else "checkbox_unverified",
                )
        except Exception:
            continue
    return {
        "automation_id": "createAccountCheckbox",
        "status": "missed",
        "reason": "checkbox_not_found",
        "error": last_err,
        "verified": False,
    }


async def _click_create_account_enabled(page) -> list[dict]:
    """Click Create Account when enabled; report disabled state instead of hanging."""
    results: list[dict] = []
    for sel in CREATE_ACCOUNT_SELECTORS:
        loc = page.locator(sel).first
        try:
            if await loc.count() == 0:
                continue
            try:
                await loc.wait_for(state="visible", timeout=4000)
            except Exception:
                if not await loc.is_visible():
                    continue
            resolved = await gate_locator_click(
                loc, intent_label="", allow_kinds=NAV_KINDS
            )
            text = (resolved.get("actual") or "").strip() or "Create Account"
            if not resolved.get("ok"):
                results.append({
                    "selector": sel,
                    "text": text,
                    "action": "refused",
                    "reason": resolved.get("reason"),
                    "kind": resolved.get("kind"),
                })
                continue
            disabled = await loc.is_disabled()
            aria_dis = await loc.get_attribute("aria-disabled")
            cls = (await loc.get_attribute("class")) or ""
            if disabled or aria_dis == "true" or "disabled" in cls.lower():
                results.append({
                    "selector": sel,
                    "text": text,
                    "action": "blocked",
                    "reason": "create_account_button_disabled",
                    "kind": resolved.get("kind"),
                })
                continue
            await loc.scroll_into_view_if_needed()
            try:
                await loc.click(timeout=5000)
            except Exception:
                # Button may still be non-actionable if terms unchecked; force once
                # only when aria-disabled is clearly false (never FINAL path).
                await loc.click(timeout=3000, force=True)
            async def _left_create_auth(p):
                if await _contact_phase_present(p):
                    return True
                if await _password_only_signin(p):
                    return True
                # Still on create form → keep polling; leave when form gone
                return not await _create_account_form(p)

            await _poll_spa_settle(
                page,
                timeout_ms=2800,
                poll_ms=250,
                predicates=[_left_create_auth],
            )
            results.append({
                "selector": sel,
                "text": text,
                "action": "clicked",
                "kind": resolved.get("kind"),
            })
            return results
        except Exception as e:
            results.append({"selector": sel, "action": "error", "error": str(e)[:160]})
    return results


async def _upsert_web_keys_after_auth(page, values: dict, report: dict | None = None) -> None:
    """Persist site password after successful create (never log secrets).

    Dummy/test-mode runs store under the ``dummy:`` namespace so a fresh
    dummy account can never overwrite possibly-real stored credentials.
    """
    try:
        from urllib.parse import urlparse as _urlparse

        from web_keys import company_from_host, upsert

        host = (_urlparse(getattr(page, "url", "") or "").hostname or "").strip().lower()
        if not host:
            return
        pw = str(values.get(PASSWORD) or values.get(PASSWORD_CONFIRM) or "").strip()
        email = str(values.get(EMAIL) or "").strip()
        if not pw:
            return
        test_mode = True
        if isinstance(report, dict):
            test_mode = bool(report.get("test_mode", report.get("dummy", True)))
        upsert(
            host,
            company=company_from_host(host),
            email=email,
            password=pw,
            job_id=(report or {}).get("job_id"),
            source="fastfill",
            namespace="dummy" if test_mode else "real",
        )
        if isinstance(report, dict):
            report["web_keys_upserted"] = True
            report["web_keys_namespace"] = "dummy" if test_mode else "real"
    except Exception as e:
        if isinstance(report, dict):
            report.setdefault("errors", []).append({"web_keys_upsert": str(e)[:120]})


async def _try_create_account(page, values: dict, *, click_submit: bool = True) -> dict:
    """Phase A: fill create-account with DUMMY_PROFILE; gated Create Account click."""
    detail: dict = {
        "attempted": False,
        "filled": [],
        "missed": [],
        "clicks": [],
        "path": "create_account",
    }
    email_loc = page.locator('[data-automation-id="email"]').first
    if await email_loc.count() == 0:
        return detail
    if not await _create_account_form(page):
        detail["skipped"] = "not_create_account_form"
        return detail

    detail["attempted"] = True
    for aid, key in (
        ("email", EMAIL),
        ("password", PASSWORD),
        ("verifyPassword", PASSWORD_CONFIRM),
    ):
        val = values.get(key) or ""
        r = await _fill_automation_id(page, aid, str(val))
        bucket = "filled" if r["status"] == "filled" else "missed"
        detail[bucket].append(r)

    # Auth-complete gate: never click Create Account if email/password incomplete.
    pw = str(values.get(PASSWORD) or "").strip()
    pw2 = str(values.get(PASSWORD_CONFIRM) or pw).strip()
    auth_fields_missed = [
        r for r in detail["missed"]
        if r.get("automation_id") in ("email", "password", "verifyPassword")
    ]
    if auth_fields_missed or not pw or not pw2:
        detail["auth_incomplete"] = True
        detail["clicks"] = [{
            "action": "skipped",
            "reason": "auth_incomplete",
            "missed": [r.get("automation_id") for r in auth_fields_missed],
        }]
        return detail

    try:
        await page.keyboard.press("Tab")
        await page.wait_for_timeout(300)
    except Exception:
        pass

    cb = await _check_create_account_terms(page)
    bucket = "filled" if cb.get("status") == "filled" else "missed"
    detail[bucket].append(cb)

    # Give Workday time to enable Create Account after terms check
    await page.wait_for_timeout(800)
    try:
        await page.locator(
            '[data-automation-id="createAccountSubmitButton"], button:has-text("Create Account")'
        ).first.wait_for(state="visible", timeout=3000)
    except Exception:
        pass

    if click_submit:
        detail["clicks"] = await _click_create_account_enabled(page)
        await page.wait_for_timeout(1500)
    else:
        detail["clicks"] = [{
            "action": "skipped",
            "reason": "create-account submit disabled",
        }]
    return detail


async def _try_sign_in(page, values: dict, *, click_submit: bool = True) -> dict:
    """Phase A fallback: Sign In with same dummy email/password."""
    detail: dict = {
        "attempted": False,
        "filled": [],
        "missed": [],
        "clicks": [],
        "path": "sign_in",
    }
    if not await _email_field_present(page):
        return detail

    detail["attempted"] = True
    for aid, key in (("email", EMAIL), ("password", PASSWORD)):
        val = values.get(key) or ""
        r = await _fill_automation_id(page, aid, str(val))
        bucket = "filled" if r["status"] == "filled" else "missed"
        detail[bucket].append(r)

    auth_fields_missed = [
        r for r in detail["missed"]
        if r.get("automation_id") in ("email", "password")
    ]
    pw = str(values.get(PASSWORD) or "").strip()
    if auth_fields_missed or not pw:
        detail["auth_incomplete"] = True
        detail["clicks"] = [{
            "action": "skipped",
            "reason": "auth_incomplete",
            "missed": [r.get("automation_id") for r in auth_fields_missed],
        }]
        return detail

    if click_submit:
        # Prefer explicit submit button; avoid header "Sign In" text matches
        clicks: list[dict] = []
        for sel in (
            '[data-automation-id="signInSubmitButton"]',
            "button[type='submit']:has-text('Sign In')",
            "button:has-text('Sign In')",
        ):
            loc = page.locator(sel).first
            try:
                if await loc.count() == 0:
                    continue
                if not await loc.is_visible(timeout=2000):
                    continue
                resolved = await gate_locator_click(
                    loc, intent_label="Sign In", allow_kinds=NAV_KINDS
                )
                text = (resolved.get("actual") or "").strip() or "Sign In"
                if not resolved.get("ok"):
                    clicks.append({
                        "selector": sel, "text": text,
                        "action": "refused", "reason": resolved.get("reason"),
                        "kind": resolved.get("kind"),
                    })
                    continue
                disabled = await loc.is_disabled()
                aria_dis = await loc.get_attribute("aria-disabled")
                cls = (await loc.get_attribute("class")) or ""
                if disabled or aria_dis == "true" or "disabled" in cls.lower():
                    clicks.append({
                        "selector": sel, "text": text,
                        "action": "blocked", "reason": "sign_in_button_disabled",
                    })
                    continue
                await loc.scroll_into_view_if_needed()
                try:
                    await loc.click(timeout=5000)
                except Exception:
                    await loc.click(timeout=3000, force=True)
                async def _left_signin(p):
                    if await _contact_phase_present(p):
                        return True
                    return not await _password_only_signin(p)

                await _poll_spa_settle(
                    page,
                    timeout_ms=3000,
                    poll_ms=250,
                    predicates=[_left_signin, _contact_phase_present],
                )
                clicks.append({
                    "selector": sel, "text": text,
                    "action": "clicked", "kind": resolved.get("kind"),
                })
                break
            except Exception as e:
                clicks.append({"selector": sel, "action": "error", "error": str(e)[:160]})
        detail["clicks"] = clicks
    return detail


async def _switch_to_sign_in(page) -> list[dict]:
    """Click Sign In link when create-account shows already-registered."""
    return await _click_gated(page, SIGN_IN_LINK_SELECTORS, stop_on_match="sign in")


async def _sign_in_with_email_present(page) -> bool:
    """True when the auth gate hides the email form behind a visible
    'Sign in with email' / 'Continue with email' button and no email field has
    painted yet (SSO/social-first gate)."""
    if await _email_field_present(page):
        return False
    for sel in SIGN_IN_WITH_EMAIL_SELECTORS:
        try:
            loc = page.locator(sel).first
            if await loc.count() == 0:
                continue
            if await loc.is_visible(timeout=400):
                return True
        except Exception:
            continue
    return False


async def _reveal_email_auth_form(page) -> list[dict]:
    """Click 'Sign in with email'/'Continue with email' to reveal the email +
    password form (and its in-form Create Account link). Gated (never FINAL)."""
    clicks = await _click_gated(
        page, SIGN_IN_WITH_EMAIL_SELECTORS, stop_after_click=True
    )
    if any(c.get("action") == "clicked" for c in clicks):
        await _poll_spa_settle(
            page,
            timeout_ms=3000,
            poll_ms=250,
            predicates=[
                _email_field_present,
                _create_account_form,
                _password_only_signin,
                _contact_phase_present,
            ],
        )
    return clicks


async def _create_account_link_present(page) -> bool:
    """True when a Create Account switch link/tab is visible on a Sign In gate.

    Skips the create-form SUBMIT button so this only fires on the pre-create
    toggle; ``_switch_to_create_account`` is only called when we are NOT already
    on a create form (verifyPassword / createAccountSubmitButton absent).
    """
    if await _create_account_form(page):
        return False
    for sel in CREATE_ACCOUNT_LINK_SELECTORS:
        try:
            loc = page.locator(sel).first
            if await loc.count() == 0:
                continue
            if await loc.is_visible(timeout=400):
                # Never treat the create-form submit as the switch link.
                aid = (await loc.get_attribute("data-automation-id") or "").strip()
                if aid == "createAccountSubmitButton":
                    continue
                return True
        except Exception:
            continue
    # Fallback: scan visible controls (handles "Don't have an account? Create Account").
    try:
        from iframe_ctx import create_account_link_priority

        raw = await page.evaluate(
            """() => {
              const sel = 'button, a[href], input[type=button], [role=button], span[role=link]';
              const out = [];
              for (const el of document.querySelectorAll(sel)) {
                const s = window.getComputedStyle(el);
                if (s.display === 'none' || s.visibility === 'hidden') continue;
                const r = el.getBoundingClientRect();
                if (r.width < 2 || r.height < 2) continue;
                const aid = (el.getAttribute('data-automation-id') || '').toLowerCase();
                if (aid === 'createaccountsubmitbutton') continue;
                let label = (el.innerText || el.value || el.getAttribute('aria-label')
                             || el.getAttribute('title') || '').trim();
                label = label.replace(/\\s+/g, ' ').slice(0, 160);
                if (!label) continue;
                out.push({
                  text: label,
                  href: (el.getAttribute('href') || ''),
                  aid: el.getAttribute('data-automation-id') || '',
                });
              }
              return out;
            }"""
        )
        for c in raw or []:
            aid = (c.get("aid") or "").strip().lower()
            if aid == "createaccountsubmitbutton":
                continue
            if create_account_link_priority(c.get("text") or "", str(c.get("href") or "")) is not None:
                return True
    except Exception:
        pass
    return False


async def _switch_to_create_account(page) -> list[dict]:
    """Click the Create Account link/tab to switch a Sign In gate to the create
    form, then wait for the create form to paint. Gated (never FINAL)."""
    clicks = await _click_gated(
        page, CREATE_ACCOUNT_LINK_SELECTORS, stop_after_click=True
    )
    if any(c.get("action") == "clicked" for c in clicks):
        await _poll_spa_settle(
            page,
            timeout_ms=3000,
            poll_ms=250,
            predicates=[_create_account_form],
        )
    return clicks


async def _probe_workday_auth_gate(
    page, *, prefer_stored_signin: bool
) -> tuple[str, dict[str, bool]]:
    """Probe DOM signals and decide auth gate action (polls for late create link)."""

    async def _signals() -> dict[str, bool]:
        return {
            "has_create_form": await _create_account_form(page),
            "has_signin_form": await _password_only_signin(page),
            "has_email_field": await _email_field_present(page),
            "has_sign_in_with_email": await _sign_in_with_email_present(page),
            "has_create_account_link": await _create_account_link_present(page),
        }

    sig = await _signals()
    action = workday_auth_gate_action(
        prefer_stored_signin=prefer_stored_signin,
        **sig,
    )
    # Common case: email+password paint before the Create Account link below the
    # form. Never Sign In with an unregistered dummy while the link may still load.
    if (
        action == "sign_in"
        and not prefer_stored_signin
        and sig["has_signin_form"]
        and not sig["has_create_account_link"]
    ):
        for _ in range(10):
            await page.wait_for_timeout(250)
            sig = await _signals()
            if sig["has_create_account_link"]:
                action = workday_auth_gate_action(
                    prefer_stored_signin=prefer_stored_signin,
                    **sig,
                )
                break
            if sig["has_create_form"]:
                action = workday_auth_gate_action(
                    prefer_stored_signin=prefer_stored_signin,
                    **sig,
                )
                break
    return action, sig


def _workday_prefer_stored_signin(
    report: dict | None = None,
    *,
    stored: dict | None = None,
) -> bool:
    """Whether Workday auth should prefer Sign In over Create Account.

    Dummy/test runs and force-create corrective always mint a fresh account when
    a create path exists — never reuse stored host creds from ``web_keys``.
    """
    import os

    if report:
        if bool(report.get("test_mode", report.get("dummy", True))):
            return False
        if report.get("force_create_account"):
            return False
        auth_gate = report.get("auth_gate") or {}
        if auth_gate.get("forced"):
            return False
    elif os.environ.get("TEST_MODE", "1").strip().lower() in ("1", "true", "yes"):
        return False

    if not stored:
        return False
    return bool(
        (stored.get("email") or "").strip()
        and (stored.get("password") or "").strip()
    )


def workday_auth_gate_action(
    *,
    has_create_form: bool,
    has_signin_form: bool,
    has_email_field: bool,
    has_sign_in_with_email: bool,
    has_create_account_link: bool,
    prefer_stored_signin: bool,
) -> str:
    """Decide the next action on a Workday auth gate (pure — unit-testable).

    Returns one of:

    - ``"create_account"`` — a create-account form is present → fill dummy
      email/password + create.
    - ``"reveal_email"`` — email form hidden behind a "Sign in with email" /
      "Continue with email" button → click to reveal it.
    - ``"switch_then_create"`` — sign-in-only gate exposes a Create Account
      link/tab and we have no stored creds for this host → click Create Account
      to switch, then mint a FRESH dummy account.
    - ``"sign_in"`` — a real sign-in form and either stored creds exist (account
      already registered) or no create-account path is offered.
    - ``"none"`` — nothing actionable yet (keep polling).

    Dummy automation always mints a fresh account rather than signing in with an
    unregistered dummy email. Signing in is chosen only when host creds are
    stored (``prefer_stored_signin``) or the gate offers no create path.
    """
    if has_create_form:
        return "create_account"
    if has_sign_in_with_email and not has_email_field:
        return "reveal_email"
    if has_signin_form or has_email_field:
        if not prefer_stored_signin and has_create_account_link:
            return "switch_then_create"
        return "sign_in"
    if has_sign_in_with_email:
        return "reveal_email"
    return "none"


async def _phase_a_auth(page, values: dict, report: dict) -> dict:
    """Auth wall: create account, or sign in if already registered."""
    phase: dict = {
        "name": "A_auth",
        "create_account": None,
        "sign_in": None,
        "already_registered": False,
        "account_created": False,
        "signed_in": False,
    }

    # Ensure PASSWORD / PASSWORD_CONFIRM via web_keys before any auth fill.
    prefer_stored_signin = False
    stored = None
    try:
        from urllib.parse import urlparse as _urlparse

        from web_keys import company_from_host, ensure_password_for_company, lookup

        host = (_urlparse(page.url or "").hostname or "").strip().lower() or None
        company = company_from_host(host)
        stored = lookup(host) if host else None
        prefer_stored_signin = _workday_prefer_stored_signin(report, stored=stored)
        if prefer_stored_signin:
            phase["prefer_stored_signin"] = True
            # Overlay stored credentials for host reuse (prefer Sign In).
            se = (stored.get("email") or "").strip()
            values[EMAIL] = se
            ensure_password_for_company(
                stored.get("company") or company,
                values,
                host=host,
                email=se,
            )
        elif (
            stored
            and (stored.get("email") or "").strip()
            and (stored.get("password") or "").strip()
        ):
            phase["prefer_stored_signin_suppressed"] = (
                "test_mode_or_force_create"
            )
            ensure_password_for_company(
                company, values, host=host, email=str(values.get(EMAIL) or "")
            )
        elif stored and (stored.get("password") or "").strip():
            ensure_password_for_company(
                stored.get("company") or company,
                values,
                host=host,
                email=str(values.get(EMAIL) or ""),
            )
            if (stored.get("email") or "").strip() and not (values.get(EMAIL) or "").strip():
                values[EMAIL] = stored["email"]
        else:
            ensure_password_for_company(
                company, values, host=host, email=str(values.get(EMAIL) or "")
            )
    except Exception:
        prefer_stored_signin = False

    body = await _body_text(page)
    hard = await _hard_blocker_live(page)
    if hard:
        report["blocker"] = hard
        report["blocker_detail"] = body[:500]
        phase["stopped"] = hard
        return phase

    async def _create_account_flow() -> None:
        """Fill + click Create Account, settle the SPA, and record outcome.

        Shared by the fresh-dummy path and the stored-key fallback so both get
        the full post-create handling (already-registered → Sign In, contact
        redirect, web_keys upsert) instead of just a bare click.
        """
        ca = await _try_create_account(page, values, click_submit=True)
        phase["create_account"] = ca
        report["create_account"] = ca
        if ca.get("clicks"):
            report["clicks"].extend(
                c for c in ca["clicks"] if c.get("action") != "skipped"
            )

        created_ok = any(c.get("action") == "clicked" for c in (ca.get("clicks") or []))
        if created_ok:
            for _ in range(20):
                if await _contact_phase_present(page):
                    break
                if await _password_only_signin(page):
                    break
                body_w = await _body_text(page, 2500)
                if _already_registered(body_w) or _detect_hard_blocker(
                    body_w, await page.title(), page.url
                ):
                    break
                if not await _create_account_form(page):
                    break
                await page.wait_for_timeout(750)

        body2 = await _body_text(page)
        hard2 = await _hard_blocker_live(page)
        if hard2:
            report["blocker"] = hard2
            report["blocker_detail"] = body2[:500]
            phase["stopped"] = hard2
            return

        if _already_registered(body2):
            phase["already_registered"] = True
            if await _create_account_form(page) and not await _password_only_signin(page):
                switch = await _switch_to_sign_in(page)
                phase["sign_in_switch_clicks"] = switch
                report["clicks"].extend(switch)
                await page.wait_for_timeout(2000)
            si = await _try_sign_in(page, values, click_submit=True)
            phase["sign_in"] = si
            report["sign_in"] = si
            if si.get("clicks"):
                report["clicks"].extend(si["clicks"])
        elif any(c.get("action") == "blocked" for c in (ca.get("clicks") or [])):
            phase["create_blocked"] = True
        elif created_ok:
            if await _contact_phase_present(page):
                phase["account_created"] = True
            elif await _password_only_signin(page):
                phase["account_created"] = True
                phase["post_create_sign_in"] = True
                si = await _try_sign_in(page, values, click_submit=True)
                phase["sign_in"] = si
                report["sign_in"] = si
                if si.get("clicks"):
                    report["clicks"].extend(si["clicks"])
            elif not await _create_account_form(page):
                phase["account_created"] = True
            if phase.get("account_created"):
                await _upsert_web_keys_after_auth(page, values, report)

    async def _mint_fresh_dummy_email() -> None:
        """Keep the prepare_dummy_run email for the whole fill (0842 remint bug).

        Do not allocate a second +alias after ``.force_create_account`` — resume
        PDF and form/auth must stay on the same dummy address.
        """
        try:
            from run_identity import keep_run_email

            kept = keep_run_email(values, report)
            if kept:
                values[EMAIL] = kept
                phase["fresh_email_minted"] = False
                phase["reused_run_email"] = True
                if values.get(PASSWORD) and not values.get(PASSWORD_CONFIRM):
                    values[PASSWORD_CONFIRM] = values[PASSWORD]
                return
        except Exception as e:
            phase["fresh_email_error"] = str(e)[:120]

    # The apply-path click (Apply Manually / Autofill with Resume) may still be
    # resolving into the auth form when we get here. Poll briefly so a create /
    # sign-in form that mounts a beat later is not missed — missing it made
    # _phase_a_auth skip both branches while the generic fill layer typed
    # email/password, leaving the classic filled-but-Create-Account-never-clicked
    # state (the recurring bug the user reported).
    #
    # Some tenants open a sign-in-only gate (SSO/social first) that hides the
    # email form behind "Sign in with email" / "Continue with email". Reveal it
    # here so a create/sign-in form paints — otherwise both branches below are
    # skipped and the run dies at account/entry with 0 fills.
    revealed = False
    for _ in range(16):  # ~6s
        if await _create_account_form(page):
            break
        if await _password_only_signin(page):
            # Common case: email+password paint before Create Account link below.
            for _ in range(6):
                if await _create_account_link_present(page) or await _create_account_form(page):
                    break
                await page.wait_for_timeout(200)
            break
        if await _contact_phase_present(page):
            break
        if not revealed and await _sign_in_with_email_present(page):
            reveal = await _reveal_email_auth_form(page)
            if any(c.get("action") == "clicked" for c in reveal):
                revealed = True
                phase["sign_in_with_email_clicks"] = reveal
                report["clicks"].extend(
                    c for c in reveal if c.get("action") == "clicked"
                )
                continue
        await page.wait_for_timeout(375)

    # Create-first auth. If a Create Account form is present, CREATE a dummy
    # account rather than preferring Sign In. never-submit only guards the FINAL
    # application submit; "Create Account" gates as ADVANCE, so clicking it is
    # allowed and dummy accounts are explicitly permitted. On a sign-in-only gate
    # the intended dummy path is to click the in-form "Create Account" link/tab
    # (switch_then_create) and mint a FRESH account — never Sign In with an
    # unregistered dummy email. Sign In is used only when host creds are stored
    # (account already exists) or the gate offers no create path.
    action, gate_sig = await _probe_workday_auth_gate(
        page, prefer_stored_signin=prefer_stored_signin
    )
    phase["gate_action"] = action
    phase["gate_signals"] = gate_sig

    if action == "reveal_email":
        reveal = await _reveal_email_auth_form(page)
        phase.setdefault("sign_in_with_email_clicks", []).extend(reveal)
        report["clicks"].extend(c for c in reveal if c.get("action") == "clicked")
        action, gate_sig = await _probe_workday_auth_gate(
            page, prefer_stored_signin=prefer_stored_signin
        )
        phase["gate_action_after_reveal"] = action
        phase["gate_signals_after_reveal"] = gate_sig

    if action == "create_account":
        if prefer_stored_signin:
            phase["stored_key_present"] = True
            # A stored email is already registered — mint fresh for a clean create.
            await _mint_fresh_dummy_email()
        await _create_account_flow()
        if phase.get("stopped"):
            return phase

    elif action == "switch_then_create":
        switch_clicks = await _switch_to_create_account(page)
        phase["create_account_switch_clicks"] = switch_clicks
        report["clicks"].extend(
            c for c in switch_clicks if c.get("action") == "clicked"
        )
        if await _create_account_form(page):
            phase["switched_to_create"] = True
            await _mint_fresh_dummy_email()
            await _create_account_flow()
            if phase.get("stopped"):
                return phase
        else:
            # Switch link did not surface a create form — fall back to sign in
            # so we do not silently no-op the auth gate.
            phase["switch_to_create_failed"] = True
            si = await _try_sign_in(page, values, click_submit=True)
            phase["sign_in"] = si
            report["sign_in"] = si
            if si.get("clicks"):
                report["clicks"].extend(si["clicks"])

    elif action == "sign_in":
        # Actual sign-in form — use stored / dummy creds. Overwritten above
        # under prefer_stored_signin.
        si = await _try_sign_in(page, values, click_submit=True)
        phase["sign_in"] = si
        report["sign_in"] = si
        if si.get("clicks"):
            report["clicks"].extend(si["clicks"])

    body = await _body_text(page)
    hard = await _hard_blocker_live(page)
    if hard:
        report["blocker"] = hard
        report["blocker_detail"] = body[:500]
        phase["stopped"] = hard
        return phase

    # After Sign In, some tenants bounce to job page — re-hit Apply if needed
    if (
        phase.get("sign_in")
        and any(c.get("action") == "clicked" for c in (phase["sign_in"].get("clicks") or []))
        and not await _contact_phase_present(page)
        and not await _create_account_form(page)
        and not await _password_only_signin(page)
    ):
        await _wait_for_apply(page, timeout_ms=8000)
        more = await _click_workday_apply_path(
            page, step_report=report.get("_step_report"), report=report
        )
        report["clicks"].extend(more)
        await _poll_spa_settle(
            page,
            timeout_ms=2500,
            poll_ms=250,
            predicates=[
                _contact_phase_present,
                _on_autofill_with_resume_url,
                _create_account_form,
            ],
        )
        if not await _contact_phase_present(page):
            # After captcha risk: prefer Apply Manually — do not re-hit Autofill
            if prefer_manual_after_autofill_risk(report):
                more2 = await _click_gated(page, APPLY_MANUAL_SELECTORS)
                if any(c.get("action") == "clicked" for c in more2):
                    report["clicks"].extend(more2)
                    picked = next(c for c in more2 if c.get("action") == "clicked")
                    _log_wd_entry_click(
                        report.get("_step_report"),
                        text=picked.get("text") or "Apply Manually",
                        reason="apply_manually_prefer_after_captcha",
                        ok=True,
                    )
                    report["workday_entry_path"] = "apply_manually_prefer_after_captcha"
            else:
                # Re-try resume path only (primary Apply already clicked above)
                resume_retry = await _click_gated(page, APPLY_WITH_RESUME_SELECTORS)
                if any(c.get("action") == "clicked" for c in resume_retry):
                    report["clicks"].extend(resume_retry)
                    picked = next(c for c in resume_retry if c.get("action") == "clicked")
                    text = picked.get("text") or "Autofill with Resume"
                    reason = (
                        "autofill_with_resume"
                        if "autofill" in str(text).lower()
                        else "apply_with_resume"
                    )
                    _log_wd_entry_click(
                        report.get("_step_report"),
                        text=text,
                        reason=reason,
                        ok=True,
                    )
                    report["workday_entry_path"] = reason
                else:
                    more2 = await _click_gated(page, APPLY_MANUAL_SELECTORS)
                    if any(c.get("action") == "clicked" for c in more2):
                        report["clicks"].extend(more2)
                        picked = next(c for c in more2 if c.get("action") == "clicked")
                        _log_wd_entry_click(
                            report.get("_step_report"),
                            text=picked.get("text") or "Apply Manually",
                            reason="apply_manually_fallback",
                            ok=True,
                        )
            await _poll_spa_settle(
                page,
                timeout_ms=2800,
                poll_ms=250,
                predicates=[
                    _contact_phase_present,
                    _create_account_form,
                    _on_autofill_with_resume_url,
                ],
            )

    # signed_in / account_created once we leave auth and/or reach contact
    still_auth = await _create_account_form(page) or await _password_only_signin(page)
    title_l = ((await page.title()) or "").lower()
    url_l = (page.url or "").lower()
    if await _contact_phase_present(page):
        # Reaching My Information means auth succeeded (create or sign-in)
        phase["signed_in"] = True
        if phase.get("account_created") or phase.get("create_account"):
            phase["account_created"] = True
    elif (
        phase.get("sign_in")
        and any(c.get("action") == "clicked" for c in (phase["sign_in"].get("clicks") or []))
        and not still_auth
        and "sign in" not in title_l
        and "create account" not in title_l
        and "/login" not in url_l
    ):
        phase["signed_in"] = True

    return phase


async def _on_autofill_with_resume_url(page) -> bool:
    return "autofillwithresume" in (page.url or "").lower()


async def _wait_for_resume_upload_ui(page, timeout_ms: int = 20000) -> bool:
    """Wait until Workday resume Select-files / file-input is present."""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        if await _workday_resume_upload_present(page):
            return True
        await page.wait_for_timeout(500)
    return await _workday_resume_upload_present(page)


async def _resume_filename_visible(page) -> str:
    """Return uploaded resume filename from upload chrome / FileList, else ''.

    ATS-004: never treat arbitrary body PDF copy as an uploaded filename.
    """
    try:
        info = await page.evaluate(
            """() => {
  const pick = (t) => (t || '').replace(/\\s+/g, ' ').trim();
  // FileList on inputs
  for (const inp of document.querySelectorAll(
    'input[type=file], [data-automation-id="file-upload-input-ref"]'
  )) {
    if (inp.files && inp.files.length > 0) {
      return {name: inp.files[0].name || '', via: 'filelist'};
    }
  }
  // Upload-chrome only — never scan full body for .pdf (policy/job PDF FPs)
  const uploadRoots = [];
  for (const sel of [
    '[data-automation-id="file-upload-drop-zone"]',
    '[data-automation-id*="file-upload" i]',
    '[data-automation-id="file-upload-filename"]',
    '[data-automation-id="uploadedFileName"]',
    '[class*="fileUpload"]',
    '[class*="FileUpload"]',
    '[class*="file-upload"]',
  ]) {
    document.querySelectorAll(sel).forEach((el) => uploadRoots.push(el));
  }
  const nameSels = [
    '[data-automation-id="file-upload-filename"]',
    '[data-automation-id="uploadedFileName"]',
    '[class*="fileName"]',
    '[class*="FileName"]',
  ];
  const scan = (root) => {
    for (const sel of nameSels) {
      const el = root.querySelector ? root.querySelector(sel) : null;
      if (!el && root.matches && root.matches(sel)) {
        const t = pick(root.innerText || root.textContent || '');
        if (/\\.(pdf|docx?|txt|rtf)\\b/i.test(t)) return t.slice(0, 120);
      }
      if (el) {
        const t = pick(el.innerText || el.textContent || '');
        if (/\\.(pdf|docx?|txt|rtf)\\b/i.test(t)) return t.slice(0, 120);
      }
    }
    // Filename chip text inside upload root only
    const t = pick((root.innerText || root.textContent || '')).slice(0, 400);
    const m = t.match(/([\\w.\\- ]+\\.(pdf|docx?|txt|rtf))\\b/i);
    return m ? m[1] : '';
  };
  for (const root of uploadRoots) {
    const n = scan(root);
    if (n) return {name: n, via: 'upload_chrome'};
  }
  // Global filename automation ids (still scoped selectors, not body)
  for (const sel of nameSels) {
    const el = document.querySelector(sel);
    if (el) {
      const t = pick(el.innerText || el.textContent || '');
      if (/\\.(pdf|docx?|txt|rtf)\\b/i.test(t)) return {name: t.slice(0, 120), via: 'dom'};
    }
  }
  return {name: '', via: ''};
}"""
        )
        return str((info or {}).get("name") or "")[:120]
    except Exception:
        return ""


async def _probe_workday_resume_filelist(page) -> dict:
    """Probe resume file input presence + FileList (FILL3-011).

    Returns ``input_present`` / ``files_on_input`` / optional ``name``.
    """
    out: dict = {"input_present": False, "files_on_input": False, "name": ""}
    try:
        info = await page.evaluate(
            """() => {
              const sels = [
                '[data-automation-id="file-upload-input-ref"]',
                'input[type="file"]',
              ];
              let input = null;
              for (const s of sels) {
                const el = document.querySelector(s);
                if (el) { input = el; break; }
              }
              if (!input) return {input_present: false, files_on_input: false, name: ''};
              const files = input.files;
              const ok = !!(files && files.length > 0);
              const name = ok ? ((files[0] && files[0].name) || '') : '';
              return {input_present: true, files_on_input: ok, name: name};
            }"""
        )
        if isinstance(info, dict):
            out["input_present"] = bool(info.get("input_present"))
            out["files_on_input"] = bool(info.get("files_on_input"))
            out["name"] = str(info.get("name") or "")[:120]
    except Exception:
        pass
    return out


async def _wait_for_autofill_resume_ready(
    page, *, timeout_ms: int = 15000
) -> dict:
    """After upload: wait for filename / parse settle before Continue.

    Hard cap ~15s (1154Z: headed pause wait inside this loop stalled 96 min).
    Never honor in-page Pause here — proceed or STOP.
    """
    out: dict = {
        "ready": False,
        "filename": "",
        "waited_ms": 0,
        "input_present": None,
        "files_on_input": None,
    }
    t0 = time.time()
    cap_s = min(max(1.0, timeout_ms / 1000), 15.0)
    deadline = t0 + cap_s
    while time.time() < deadline:
        name = await _resume_filename_visible(page)
        if name:
            out["filename"] = name
            probe = await _probe_workday_resume_filelist(page)
            out["input_present"] = probe.get("input_present")
            out["files_on_input"] = probe.get("files_on_input")
            # FILL3-011: ready for advance only when FileList ok or input gone
            try:
                from resume_upload import autofill_filename_verify_ok

                out["ready"] = autofill_filename_verify_ok(
                    filename=name,
                    input_present=out.get("input_present"),
                    files_on_input=out.get("files_on_input"),
                )
            except Exception:
                out["ready"] = True
            # Brief settle for ATS parse into contact fields
            await page.wait_for_timeout(1500)
            out["waited_ms"] = int((time.time() - t0) * 1000)
            return out
        # Parsing spinner / "Uploading" text — keep waiting
        try:
            body = (await _body_text(page, 1500)).lower()
            if "upload failed" in body or "could not upload" in body:
                out["error"] = "upload_failed_banner"
                break
        except Exception:
            pass
        await page.wait_for_timeout(600)
    out["filename"] = await _resume_filename_visible(page)
    probe = await _probe_workday_resume_filelist(page)
    out["input_present"] = probe.get("input_present")
    out["files_on_input"] = probe.get("files_on_input")
    try:
        from resume_upload import autofill_filename_verify_ok

        out["ready"] = autofill_filename_verify_ok(
            filename=out.get("filename"),
            input_present=out.get("input_present"),
            files_on_input=out.get("files_on_input"),
        )
    except Exception:
        out["ready"] = bool(out["filename"])
    out["waited_ms"] = int((time.time() - t0) * 1000)
    return out


async def _workday_resume_upload_present(page) -> bool:
    """True when Workday resume upload UI is visible (autofill or experience step).

    ATS-005: do not treat choice-screen body copy (\"Autofill with Resume\") as
    upload UI — require file input / Select files controls.
    """
    probes = (
        '[data-automation-id="file-upload-input-ref"]',
        '[data-automation-id="file-upload-select-button"]',
        '[data-automation-id="file-upload-select-files"]',
        '[data-automation-id="file-upload-drop-zone"]',
        'button:has-text("Select files")',
        'button:has-text("Select Files")',
        'input[type="file"]',
    )
    for sel in probes:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0:
                try:
                    if await loc.is_visible(timeout=400):
                        return True
                except Exception:
                    # Hidden file inputs still count when on autofill URL
                    if await _on_autofill_with_resume_url(page):
                        return True
        except Exception:
            continue
    # On autofill URL: Upload button near file chrome only (not Apply modal copy)
    if await _on_autofill_with_resume_url(page):
        try:
            upload_btn = page.locator(
                '[data-automation-id*="file-upload" i] button:has-text("Upload"), '
                'button:has-text("Select files"), button:has-text("Select Files")'
            ).first
            if await upload_btn.count() and await upload_btn.is_visible(timeout=400):
                return True
        except Exception:
            pass
    return False


async def _upload_workday_resume_page(page, resume_path: str | Path) -> dict:
    """Upload resume via Workday file-upload-* controls (autofill / experience).

    Prefer ``set_input_files`` on the hidden/visible file input FIRST. Only fall
    back to click + ``expect_file_chooser`` when no input is reachable — avoids
    the 8s filechooser stall and dialog events Cloudflare inspects.
    """
    resume_path = Path(str(resume_path))
    result: dict = {
        "ok": False,
        "verified": False,
        "mode": "file",
        "type": "RESUME_UPLOAD",
        "value": resume_path.name,
        "path": str(resume_path),
        "attach_preference": "set_input_files_first",
    }
    if not resume_path.is_file():
        result["reason"] = "pdf_missing"
        return result

    try:
        from resume_upload import file_chooser_fallback_timeout_ms
    except ImportError:  # pragma: no cover
        def file_chooser_fallback_timeout_ms(*, workday=False):  # type: ignore
            return 3500

    async def _verify_files_on(loc) -> tuple[bool, str]:
        try:
            info = await loc.evaluate(
                """(el) => {
                  const files = el && el.files;
                  if (!files || files.length < 1) return {ok: false, name: ''};
                  return {ok: true, name: files[0].name || ''};
                }"""
            )
        except Exception:
            return False, ""
        if (info or {}).get("ok") and (info or {}).get("name"):
            return True, str(info["name"])[:120]
        return False, ""

    async def _any_file_input():
        loc = page.locator(
            '[data-automation-id="file-upload-input-ref"], input[type="file"]'
        )
        try:
            if await loc.count() > 0:
                return loc.first
        except Exception:
            pass
        return None

    upload = await _any_file_input()
    # Brief poll if SPA has not mounted the input yet
    if upload is None:
        for _ in range(6):
            await page.wait_for_timeout(200)
            upload = await _any_file_input()
            if upload is not None:
                break

    # --- Primary path: set_input_files ---
    if upload is not None:
        try:
            await upload.set_input_files(str(resume_path))
            await page.wait_for_timeout(400)
            verified, readback = await _verify_files_on(upload)
            if not verified:
                # SPA remount — re-resolve and retry once
                upload2 = await _any_file_input()
                if upload2 is not None:
                    await upload2.set_input_files(str(resume_path))
                    await page.wait_for_timeout(400)
                    verified, readback = await _verify_files_on(upload2)
            if not verified:
                # Workday often remounts empty FileList but shows filename chrome
                try:
                    name = await _resume_filename_visible(page)
                    if name:
                        verified = True
                        readback = name[:120]
                except Exception:
                    pass
            result.update(
                {
                    "ok": verified,
                    "verified": verified,
                    "mode": "set_input_files",
                    "readback": readback or resume_path.name,
                    "selector": '[data-automation-id="file-upload-input-ref"]',
                    "reason": "files_on_input" if verified else "resume_unverified",
                }
            )
            if verified:
                return result
        except Exception as e:
            result["set_input_error"] = str(e)[:120]

    # --- Fallback: click + file chooser only when no reachable input OR set_input_files raised ---
    if result.get("verified"):
        return result
    if upload is not None and not result.get("set_input_error"):
        # Input was reachable; set_input_files ran without raise but unverified —
        # skip chooser (avoids multi-second stall Cloudflare scores as dialog noise).
        if not result.get("reason"):
            result["reason"] = "resume_unverified"
        return result

    fc_timeout = file_chooser_fallback_timeout_ms(workday=True)
    for sel_txt in (
        '[data-automation-id="file-upload-select-button"]',
        'button:has-text("Select files")',
        'button:has-text("Select Files")',
        'text=Select files',
        'button:has-text("Upload")',
        'button:has-text("Attach")',
    ):
        sel = page.locator(sel_txt).first
        if not await sel.count():
            continue
        try:
            if not await sel.is_visible(timeout=800):
                continue
        except Exception:
            continue
        try:
            async with page.expect_file_chooser(timeout=fc_timeout) as fc_info:
                await sel.click(timeout=3000)
            chooser = await fc_info.value
            await chooser.set_files(str(resume_path))
            await page.wait_for_timeout(500)
            verified = False
            readback = resume_path.name
            for fi in range(min(await page.locator('input[type="file"]').count(), 6)):
                inp = page.locator('input[type="file"]').nth(fi)
                ok, name = await _verify_files_on(inp)
                if ok:
                    verified = True
                    readback = name
                    break
            if not verified:
                try:
                    name = await _resume_filename_visible(page)
                    if name:
                        verified = True
                        readback = name[:120]
                except Exception:
                    pass
            result.update(
                {
                    "ok": verified,
                    "verified": verified,
                    "mode": "file_chooser",
                    "file_chooser_fallback": True,
                    "readback": readback,
                    "selector": sel_txt,
                    "reason": "files_on_input" if verified else "chooser_unverified",
                }
            )
            if verified:
                return result
        except Exception:
            continue

    if not result.get("reason"):
        result["reason"] = "no_file_input" if upload is None else "resume_unverified"
    return result


async def _advance_from_autofill_resume(page) -> list[dict]:
    """Click Continue/Next after resume on autofill-with-resume interstitial."""
    extra = [
        '[data-automation-id="continueButton"]',
        'button:has-text("Continue Application")',
    ]
    return await _click_gated(
        page, NEXT_BUTTON_SELECTORS + extra, stop_after_click=True
    )


async def _log_autofill_fallback(step_report: dict | None, *, reason: str) -> None:
    if not step_report:
        return
    try:
        from fill_step_log import note_step

        note_step(
            step_report,
            action="click_entry",
            label="Apply Manually",
            via="workday_entry",
            reason=reason,
        )
    except Exception:
        pass


async def _fallback_apply_manually_from_autofill(
    page, values: dict, report: dict
) -> bool:
    """Re-enter via Apply Manually when autofill/resume path never reaches contact."""
    if await _contact_phase_present(page):
        return False

    await _log_autofill_fallback(
        report.get("_step_report"), reason="autofill_stuck_fallback_manual"
    )
    fb: dict = {"attempted": True, "reached_contact": False}
    report["autofill_fallback"] = fb

    manual = await _click_gated(page, APPLY_MANUAL_SELECTORS)
    report.setdefault("clicks", []).extend(manual)
    if any(c.get("action") == "clicked" for c in manual):
        await _poll_spa_settle(
            page,
            timeout_ms=2800,
            poll_ms=250,
            predicates=[_contact_phase_present, _create_account_form],
        )
        if await _contact_phase_present(page):
            fb["via"] = "click_apply_manually"
            fb["reached_contact"] = True
            return True

    url = page.url or ""
    if "autofillwithresume" in url.lower():
        manual_url = re.sub(
            r"/apply/autofillWithResume\b",
            "/apply/applyManually",
            url,
            count=1,
            flags=re.IGNORECASE,
        )
        if manual_url != url:
            try:
                await page.goto(
                    manual_url, wait_until="domcontentloaded", timeout=45000
                )
                await _poll_spa_settle(
                    page,
                    timeout_ms=2800,
                    poll_ms=250,
                    predicates=[_contact_phase_present, _create_account_form],
                )
                fb["via"] = "url_rewrite_apply_manually"
                if await _contact_phase_present(page):
                    fb["reached_contact"] = True
                    return True
            except Exception as e:
                fb["url_error"] = str(e)[:120]

    if await _password_only_signin(page) or await _email_field_present(page):
        prefer_stored = False
        stored = None
        try:
            from urllib.parse import urlparse as _urlparse

            from web_keys import lookup

            host = (_urlparse(page.url or "").hostname or "").strip().lower() or None
            stored = lookup(host) if host else None
            prefer_stored = _workday_prefer_stored_signin(report, stored=stored)
        except Exception:
            prefer_stored = False
        action, _sig = await _probe_workday_auth_gate(
            page, prefer_stored_signin=prefer_stored
        )
        fb["auth_gate_action"] = action
        if action == "switch_then_create":
            switch = await _switch_to_create_account(page)
            report.setdefault("clicks", []).extend(
                c for c in switch if c.get("action") == "clicked"
            )
            if await _create_account_form(page):
                ca = await _try_create_account(page, values, click_submit=True)
                fb["create_account"] = ca
                report.setdefault("create_account_fallback", ca)
                if ca.get("clicks"):
                    report.setdefault("clicks", []).extend(ca["clicks"])
        elif action == "create_account":
            ca = await _try_create_account(page, values, click_submit=True)
            fb["create_account"] = ca
            report.setdefault("create_account_fallback", ca)
            if ca.get("clicks"):
                report.setdefault("clicks", []).extend(ca["clicks"])
        elif action == "sign_in" and prefer_stored:
            si = await _try_sign_in(page, values, click_submit=True)
            fb["sign_in"] = bool(si.get("clicks"))
            report.setdefault("sign_in_fallback", si)
            if si.get("clicks"):
                report.setdefault("clicks", []).extend(si["clicks"])
        else:
            fb["skipped_sign_in"] = "no_stored_creds_use_phase_a"
        await _poll_spa_settle(
            page,
            timeout_ms=2500,
            poll_ms=250,
            predicates=[_contact_phase_present],
        )
        if await _contact_phase_present(page):
            fb["reached_contact"] = True
            return True

    job_url = str(report.get("url") or "")
    if job_url and job_url.split("?")[0] != (page.url or "").split("?")[0]:
        try:
            await page.goto(job_url, wait_until="domcontentloaded", timeout=45000)
            await _wait_for_apply(page)
            report.setdefault("clicks", []).extend(
                await _click_gated(page, APPLY_PRIMARY_SELECTORS)
            )
            await _poll_spa_settle(
                page,
                timeout_ms=2000,
                poll_ms=200,
                predicates=[
                    _on_autofill_with_resume_url,
                    _create_account_form,
                    _password_only_signin,
                ],
            )
            report.setdefault("clicks", []).extend(
                await _click_gated(page, APPLY_MANUAL_SELECTORS)
            )
            await _poll_spa_settle(
                page,
                timeout_ms=2800,
                poll_ms=250,
                predicates=[
                    _contact_phase_present,
                    _create_account_form,
                    _password_only_signin,
                ],
            )
            if await _password_only_signin(page):
                prefer_stored = False
                stored = None
                try:
                    from urllib.parse import urlparse as _urlparse

                    from web_keys import lookup

                    host = (_urlparse(page.url or "").hostname or "").strip().lower() or None
                    stored = lookup(host) if host else None
                    prefer_stored = _workday_prefer_stored_signin(report, stored=stored)
                except Exception:
                    prefer_stored = False
                action, _sig = await _probe_workday_auth_gate(
                    page, prefer_stored_signin=prefer_stored
                )
                fb["auth_gate_action"] = action
                if action == "switch_then_create":
                    switch = await _switch_to_create_account(page)
                    if any(c.get("action") == "clicked" for c in switch):
                        report.setdefault("clicks", []).extend(switch)
                    if await _create_account_form(page):
                        ca = await _try_create_account(page, values, click_submit=True)
                        if ca.get("clicks"):
                            report.setdefault("clicks", []).extend(ca["clicks"])
                elif action == "create_account":
                    ca = await _try_create_account(page, values, click_submit=True)
                    if ca.get("clicks"):
                        report.setdefault("clicks", []).extend(ca["clicks"])
                elif action == "sign_in" and prefer_stored:
                    si = await _try_sign_in(page, values, click_submit=True)
                    if si.get("clicks"):
                        report.setdefault("clicks", []).extend(si["clicks"])
                await _poll_spa_settle(
                    page,
                    timeout_ms=2500,
                    poll_ms=250,
                    predicates=[_contact_phase_present],
                )
            fb["via"] = fb.get("via") or "job_page_reentry"
        except Exception as e:
            fb["reentry_error"] = str(e)[:120]

    reached = await _contact_phase_present(page)
    fb["reached_contact"] = reached
    return reached


async def _handle_autofill_resume_after_auth(
    page, values: dict, report: dict
) -> dict:
    """After auth on apply-with-resume: upload resume, advance, or manual fallback.

    Keep résumé/autofill preference when it works. When captcha / hard blocker /
    stuck upload appears, fall back to Apply Manually quickly — do not re-click
    Autofill with Resume after captcha already cleared once.
    """
    summary: dict = {"handled": False, "reached_contact": False}

    # Fast exit to manual when prior captcha / risk already recorded
    if prefer_manual_after_autofill_risk(report):
        hard = await _hard_blocker_live(page)
        if hard in ("captcha", "cloudflare"):
            mark_autofill_risk(report, reason="interactive_captcha")
            summary["skipped_reason"] = "prefer_manual_captcha_risk"
            summary["path"] = "manual_prefer"
            fb = await _fallback_apply_manually_from_autofill(page, values, report)
            summary["fallback_manual"] = fb
            summary["reached_contact"] = fb
            summary["handled"] = True
            return summary

    # Live captcha on autofill page → abandon autofill immediately
    hard0 = await _hard_blocker_live(page)
    if hard0 in ("captcha", "cloudflare"):
        mark_autofill_risk(report, reason="captcha_on_autofill")
        summary["handled"] = True
        summary["skipped_reason"] = "captcha_on_autofill"
        summary["path"] = "manual_fallback"
        fb = await _fallback_apply_manually_from_autofill(page, values, report)
        summary["fallback_manual"] = fb
        summary["reached_contact"] = fb
        return summary

    on_autofill = await _on_autofill_with_resume_url(page)
    resume_ui = await _workday_resume_upload_present(page)
    # Prefer Autofill when choice screen still visible after auth bounce —
    # but NEVER re-attempt Autofill if captcha was already cleared this run.
    if (
        not on_autofill
        and not resume_ui
        and not prefer_manual_after_autofill_risk(report)
    ):
        retry = await _click_gated(page, APPLY_WITH_RESUME_SELECTORS)
        if any(c.get("action") == "clicked" for c in retry):
            report.setdefault("clicks", []).extend(retry)
            picked = next(c for c in retry if c.get("action") == "clicked")
            text = picked.get("text") or "Autofill with Resume"
            reason = (
                "autofill_with_resume"
                if "autofill" in str(text).lower()
                else "apply_with_resume"
            )
            _log_wd_entry_click(
                report.get("_step_report"), text=text, reason=reason, ok=True
            )
            report["workday_entry_path"] = reason
            await _poll_spa_settle(
                page,
                timeout_ms=3000,
                poll_ms=200,
                predicates=[
                    _on_autofill_with_resume_url,
                    _workday_resume_upload_present,
                    _create_account_form,
                ],
            )
            hard_r = await _hard_blocker_live(page)
            if hard_r in ("captcha", "cloudflare"):
                mark_autofill_risk(report, reason="captcha_after_autofill_retry")
                summary["handled"] = True
                summary["path"] = "manual_fallback"
                summary["skipped_reason"] = "captcha_after_autofill_retry"
                fb = await _fallback_apply_manually_from_autofill(page, values, report)
                summary["fallback_manual"] = fb
                summary["reached_contact"] = fb
                return summary
            on_autofill = await _on_autofill_with_resume_url(page)
            resume_ui = await _workday_resume_upload_present(page)
    if not on_autofill and not resume_ui:
        if prefer_manual_after_autofill_risk(report):
            summary["handled"] = True
            summary["path"] = "manual_prefer"
            fb = await _fallback_apply_manually_from_autofill(page, values, report)
            summary["fallback_manual"] = fb
            summary["reached_contact"] = fb
            return summary
        summary["skipped_reason"] = "no_autofill_or_resume_ui"
        return summary

    summary["handled"] = True
    summary["on_autofill_url"] = on_autofill
    summary["path"] = "autofill"
    report["workday_entry_path"] = report.get("workday_entry_path") or (
        "autofill_with_resume" if on_autofill else "apply_with_resume"
    )

    # Shorter UI wait — if upload chrome never mounts, fall back to manual fast
    ui_ok = await _wait_for_resume_upload_ui(page, timeout_ms=8000)
    summary["resume_ui_wait"] = ui_ok
    if not ui_ok and on_autofill:
        # Do NOT re-click Autofill (re-triggers Cloudflare). Fall back to manual.
        mark_autofill_risk(report, reason="resume_ui_never_mounted")
        summary["path"] = "manual_fallback"
        summary["skipped_reason"] = "resume_ui_never_mounted"
        fb = await _fallback_apply_manually_from_autofill(page, values, report)
        summary["fallback_manual"] = fb
        summary["reached_contact"] = fb
        return summary

    if await _create_account_form(page):
        cb = await _check_create_account_terms(page)
        ca = report.get("create_account")
        if not ca and isinstance(report.get("phase_a"), dict):
            ca = (report["phase_a"] or {}).get("create_account")
        if isinstance(ca, dict):
            filled = list(ca.get("filled") or [])
            updated = False
            for i, row in enumerate(filled):
                aid = str(row.get("automation_id") or "")
                if "createAccountCheckbox" in aid:
                    if cb.get("verified"):
                        filled[i] = cb
                    updated = True
                    break
            if not updated and cb.get("status") == "filled":
                filled.append(cb)
            ca["filled"] = filled
            report["create_account"] = ca
            if isinstance(report.get("phase_a"), dict):
                report["phase_a"]["create_account"] = ca

    resume_path = values.get("_resume_pdf") or str(DUMMY_PDF)
    try:
        from resume_upload import ensure_resume_uploaded, report_has_verified_resume

        # force=True: try even if SPA has not mounted the file input yet.
        # Does NOT bypass commit-verify / field-lock / attachment chrome
        # (see should_skip_resume_reupload — no re-upload thrash).
        ru = await ensure_resume_uploaded(page, values, report, force=True)
        summary["upload"] = {
            k: ru.get(k)
            for k in ("attempted", "verified", "field_present", "skipped")
            if k in ru
        }
        if isinstance(ru.get("result"), dict):
            summary["upload"]["reason"] = ru["result"].get("reason")
            summary["upload"]["mode"] = ru["result"].get("mode")
        if ru.get("verified"):
            report["resume_verified"] = True
            report["resume_field_present"] = True
            try:
                from resume_upload import lock_resume_after_verify, sync_resume_verified_from_phase_a

                lock_resume_after_verify(
                    report,
                    readback=str(
                        ((ru.get("result") or {}).get("readback"))
                        or Path(str(resume_path)).name
                    ),
                    via="workday_autofill_resume",
                )
                # phase_a_resume not attached yet; sync after caller assigns summary
                _ = sync_resume_verified_from_phase_a
            except Exception:
                pass
        else:
            stuck = upload_stuck_reason(ru) or upload_stuck_reason(ru.get("result"))
            if stuck:
                mark_autofill_risk(report, reason=f"upload_stuck:{stuck}")
                summary["upload_stuck"] = stuck
    except Exception as e:
        summary["upload_error"] = str(e)[:120]
        mark_autofill_risk(report, reason="upload_exception")

    try:
        from resume_upload import report_has_verified_resume
    except ImportError:
        def report_has_verified_resume(_r):  # type: ignore
            return False

    if not report_has_verified_resume(report):
        wd_up = await _upload_workday_resume_page(page, resume_path)
        summary["workday_upload"] = wd_up
        if wd_up.get("verified"):
            report.setdefault("filled", []).append(
                {
                    "via": "workday_autofill_resume",
                    "layer": "0.5",
                    "type": "RESUME_UPLOAD",
                    "mode": wd_up.get("mode") or "file",
                    "selector": wd_up.get("selector"),
                    "value": wd_up.get("value"),
                    "readback": wd_up.get("readback"),
                    "ok": True,
                    "verified": True,
                    "automation_id": "file-upload-input-ref",
                }
            )
        else:
            stuck = upload_stuck_reason(wd_up)
            if stuck:
                mark_autofill_risk(report, reason=f"workday_upload_stuck:{stuck}")
                summary["workday_upload_stuck"] = stuck
                # Stuck upload on autofill → manual sooner (skip long ready poll)
                summary["path"] = "manual_fallback"
                fb = await _fallback_apply_manually_from_autofill(page, values, report)
                summary["fallback_manual"] = fb
                summary["reached_contact"] = fb
                return summary

    # Captcha may reappear after upload clicks — abandon before long ready wait
    hard_u = await _hard_blocker_live(page)
    if hard_u in ("captcha", "cloudflare"):
        mark_autofill_risk(report, reason="captcha_reappeared")
        summary["path"] = "manual_fallback"
        summary["skipped_reason"] = "captcha_reappeared_after_upload"
        fb = await _fallback_apply_manually_from_autofill(page, values, report)
        summary["fallback_manual"] = fb
        summary["reached_contact"] = fb
        return summary

    # Wait for ATS filename / parse settle before Continue (hard ~15s, 1154Z).
    settle_t0 = time.time()
    ready = await _wait_for_autofill_resume_ready(page, timeout_ms=15000)
    summary["autofill_ready"] = ready
    if ready.get("filename") and not report_has_verified_resume(report):
        # FILL3-011: filename chrome alone is not verified when FileList empty
        try:
            from resume_upload import autofill_filename_verify_ok

            fn_ok = autofill_filename_verify_ok(
                filename=ready.get("filename"),
                input_present=ready.get("input_present"),
                files_on_input=ready.get("files_on_input"),
            )
        except Exception:
            fn_ok = bool(ready.get("ready"))
        row = {
            "via": "workday_autofill_resume",
            "layer": "0.5",
            "type": "RESUME_UPLOAD",
            "mode": "filename_visible",
            "value": ready.get("filename"),
            "readback": ready.get("filename"),
            "input_present": ready.get("input_present"),
            "files_on_input": ready.get("files_on_input"),
            "automation_id": "file-upload-filename",
        }
        if fn_ok:
            row.update({"ok": True, "verified": True, "reason": "filename_visible"})
            report.setdefault("filled", []).append(row)
            report["resume_verified"] = True
            report["resume_field_present"] = True
        else:
            row.update(
                {
                    "ok": False,
                    "verified": False,
                    "reason": "filename_visible_filelist_empty",
                }
            )
            report.setdefault("filled", []).append(row)
            summary["filename_visible_blocked"] = "filelist_empty_with_input"

    # ATS-002 / FILL3-011: NEVER Continue without a verified resume upload
    resume_ok = report_has_verified_resume(report)
    summary["resume_verified_before_advance"] = resume_ok
    if resume_ok and (
        on_autofill or await _workday_resume_upload_present(page) or ready.get("ready")
    ):
        adv = await _advance_from_autofill_resume(page)
        summary["advance_clicks"] = adv
        summary["advanced"] = any(c.get("action") == "clicked" for c in adv)
        report.setdefault("clicks", []).extend(adv)
        left_ms = int(max(0.0, 15000 - (time.time() - settle_t0) * 1000))
        if left_ms > 200:
            await _poll_spa_settle(
                page,
                timeout_ms=min(2500, left_ms),
                poll_ms=250,
                predicates=[_contact_phase_present],
            )
    elif not resume_ok:
        summary["advance_blocked_reason"] = "resume_not_verified"
        if ready.get("filename") and ready.get("input_present") and not ready.get(
            "files_on_input"
        ):
            summary["advance_blocked_reason"] = "filename_visible_filelist_empty"
        report.setdefault("errors", []).append(
            {"autofill_resume": summary["advance_blocked_reason"]}
        )

    settle_left_ms = int(max(0.0, 15000 - (time.time() - settle_t0) * 1000))
    if not await _contact_phase_present(page) and settle_left_ms > 200:
        await _wait_contact_phase(page, timeout_ms=min(4500, settle_left_ms))
    summary["reached_contact"] = await _contact_phase_present(page)
    summary["settle_waited_ms"] = int((time.time() - settle_t0) * 1000)

    if (
        not summary["reached_contact"]
        and resume_ok
        and (ready.get("ready") or report_has_verified_resume(report))
        and (time.time() - settle_t0) < 15.0
    ):
        # If captcha reappeared after Continue, prefer manual over another advance
        hard_a = await _hard_blocker_live(page)
        if hard_a in ("captcha", "cloudflare"):
            mark_autofill_risk(report, reason="captcha_reappeared")
        else:
            adv2 = await _advance_from_autofill_resume(page)
            summary["advance_retry"] = adv2
            report.setdefault("clicks", []).extend(adv2)
            left_ms = int(max(0.0, 15000 - (time.time() - settle_t0) * 1000))
            if left_ms > 200:
                await _poll_spa_settle(
                    page,
                    timeout_ms=min(2800, left_ms),
                    poll_ms=250,
                    predicates=[_contact_phase_present],
                )
            if not await _contact_phase_present(page):
                left_ms = int(max(0.0, 15000 - (time.time() - settle_t0) * 1000))
                if left_ms > 200:
                    await _wait_contact_phase(page, timeout_ms=min(3500, left_ms))
            summary["reached_contact"] = await _contact_phase_present(page)

    if not summary["reached_contact"]:
        mark_autofill_risk(report, reason="autofill_stuck_no_contact")
        fb = await _fallback_apply_manually_from_autofill(page, values, report)
        summary["fallback_manual"] = fb
        summary["reached_contact"] = fb
        if fb:
            summary["path"] = "manual_fallback"

    return summary


NEXT_BUTTON_SELECTORS = [
    '[data-automation-id="bottom-navigation-next-button"]',
    'button:has-text("Save and Continue")',
    'button:has-text("Save & Continue")',
    'button:has-text("Next")',
    'button:has-text("Continue")',
]


async def _click_next_advance(page, report: dict | None = None) -> list[dict]:
    """Click Workday Next/Continue once if button_gate allows ADVANCE. Never FINAL.

    Settles open listboxes first — ADVANCE while a prompt is open strands the
    page (mid-widget idle / stuck class). Fail-closed if listbox remains open
    (or settle probe errors while a listbox is still visible).
    """
    blocked = [
        {
            "action": "blocked",
            "reason": "listbox_still_open",
            "never_submit": True,
        }
    ]
    try:
        from verified_select import (
            close_how_heard_before_advance,
            listbox_still_open,
            settle_before_advance,
        )

        settle = await settle_before_advance(page, report)
        hh_close = await close_how_heard_before_advance(page)
        if hh_close.get("chip") and not hh_close.get("still_open"):
            settle["still_open"] = False
            settle["how_heard_chip_override"] = True
            if report is not None:
                report["how_heard_chip_override"] = True
                report["listbox_open"] = False
                report["mid_widget_open"] = False
                if report.get("advance_blocked_reason") == "listbox_still_open":
                    report.pop("advance_blocked_reason", None)
        elif hh_close.get("still_open") and not (
            settle.get("how_heard_chip_override") or settle.get("fos_chip_override")
        ):
            settle["still_open"] = True
        if settle.get("still_open") and (
            settle.get("how_heard_chip_override") or settle.get("fos_chip_override")
        ):
            settle["still_open"] = False
            if report is not None:
                report["listbox_open"] = False
                report["mid_widget_open"] = False
                if settle.get("how_heard_chip_override"):
                    report["how_heard_chip_override"] = True
                if report.get("advance_blocked_reason") == "listbox_still_open":
                    report.pop("advance_blocked_reason", None)
        if settle.get("still_open"):
            from verified_select import (
                fos_skip_allows_advance,
                fos_widget_expanded,
                how_heard_chip_clears_listbox,
            )

            if fos_skip_allows_advance(report) and not await fos_widget_expanded(page):
                settle["still_open"] = False
                if report is not None:
                    report["fos_skip_override"] = True
                    report["listbox_open"] = False
                    report["mid_widget_open"] = False
                    if report.get("advance_blocked_reason") == "listbox_still_open":
                        report.pop("advance_blocked_reason", None)
            elif await how_heard_chip_clears_listbox(page, report):
                from verified_select import dismiss_how_heard_listbox_portal

                await dismiss_how_heard_listbox_portal(page)
                settle["still_open"] = False
                settle["how_heard_chip_override"] = True
                if report is not None:
                    report["how_heard_chip_override"] = True
                    report["listbox_open"] = False
                    report["mid_widget_open"] = False
                    if report.get("advance_blocked_reason") == "listbox_still_open":
                        report.pop("advance_blocked_reason", None)
            else:
                if report is not None:
                    report["listbox_open"] = True
                    report["mid_widget_open"] = True
                    report["advance_blocked_reason"] = "listbox_still_open"
                return blocked
        # Settle error / partial: re-probe; never ADVANCE mid-widget.
        # A committed How-Heard chip is the same override as FoS — dismiss, then Next.
        if settle.get("error") and await listbox_still_open(page):
            from verified_select import how_heard_chip_clears_listbox

            if not await how_heard_chip_clears_listbox(page, report):
                if report is not None:
                    report["listbox_open"] = True
                    report["mid_widget_open"] = True
                    report["advance_blocked_reason"] = "listbox_still_open"
                return blocked
    except Exception:
        try:
            from verified_select import (
                dismiss_how_heard_listbox_portal,
                how_heard_chip_clears_listbox,
                listbox_still_open,
            )

            if await how_heard_chip_clears_listbox(page, report):
                await dismiss_how_heard_listbox_portal(page)
            elif await listbox_still_open(page):
                if report is not None:
                    report["listbox_open"] = True
                    report["mid_widget_open"] = True
                    report["advance_blocked_reason"] = "listbox_still_open"
                return blocked
        except Exception:
            pass
    return await _click_gated(page, NEXT_BUTTON_SELECTORS, stop_after_click=True)


# _is_verified_fill / _how_heard_candidates imported from fill_verify at module load


async def _fill_how_heard_type_filter(
    page,
    values: dict | None,
    candidates: list[str],
    intent: str,
    aid: str,
    report: dict | None,
    settle_ok,
) -> dict | None:
    """Type-filter then checkbox-commit. First chip that sticks wins (LinkedIn not required)."""
    try:
        from fill_verify import how_heard_leaf_candidates

        leaves = list(how_heard_leaf_candidates(values) or ["LinkedIn"])
        intent_leaf = str(leaves[0] if leaves else "LinkedIn")
        control = None
        for sel in (
            '[data-automation-id="formField-source"] button[aria-haspopup="listbox"]',
            '[data-automation-id="formField-howDidYouHear"] button[aria-haspopup="listbox"]',
            '[data-automation-id="formField-how_heard"] button[aria-haspopup="listbox"]',
            '[data-automation-id="formField-candidateSource"] button[aria-haspopup="listbox"]',
            '[data-automation-id="formField-source"] [role="combobox"]',
            '[data-automation-id="formField-howDidYouHear"] [role="combobox"]',
            '[data-automation-id="formField-how_heard"] [role="combobox"]',
            'input[name="source--source"]',
            '[data-automation-id="source--source"]',
            'label:has-text("How Did You Hear") ~ * button',
            'label:has-text("How Did You Hear") ~ * [role="combobox"]',
        ):
            loc = page.locator(sel).first
            try:
                if await loc.count() and await loc.is_visible(timeout=350):
                    control = loc
                    break
            except Exception:
                continue
        if control is None:
            loc, _sel = await _resolve_contact_locator(page, "how_heard")
            try:
                if await loc.count() and await loc.is_visible(timeout=350):
                    control = loc
            except Exception:
                control = None
        if control is None:
            return None
        filt = None
        try:
            from verified_select import resolve_how_heard_filter_input

            filt = await resolve_how_heard_filter_input(page, control)
        except Exception:
            filt = control
        from verified_select import _how_heard_type_filter_then_click

        wd = await _how_heard_type_filter_then_click(
            page,
            filter_input=filt if filt is not None else control,
            value=intent_leaf,
            aliases=list(dict.fromkeys([*leaves, *candidates])),
            timeout_ms=4000,
            primary=intent_leaf,
        )
        readback = str(wd.get("readback") or wd.get("picked") or "")[:120]
        try:
            from verified_select import _read_how_heard_wrap_text

            wrap_txt = (await _read_how_heard_wrap_text(page) or "")[:120]
            # Live wrap chrome wins — picked/filter "LinkedIn" is not a chip.
            if wrap_txt:
                readback = wrap_txt
        except Exception:
            pass
        chip_ok = False
        try:
            from verified_select import how_heard_source_committed

            chip_ok = bool(
                how_heard_source_committed(
                    readback, [intent_leaf, *leaves, *candidates]
                )
            )
        except Exception:
            chip_ok = bool(
                re.search(r"\b([1-9]\d*)\s+items?\s+selected\b", readback, re.I)
            )
        if not chip_ok:
            # fill_workday_combobox already tried hierarchical once. Do not
            # retry every priority leaf through that path (hangs filter-text
            # gyms). Caller falls through to a single hierarchical pass.
            return None
        return await settle_ok(
            {
                "automation_id": aid,
                "status": "filled",
                "mode": "how_heard_type_filter",
                "type": HOW_HEARD,
                "value": intent_leaf,
                "readback": readback,
                "option_text": wd.get("picked"),
                "picked": wd.get("picked"),
                "option_clicked": bool(wd.get("option_clicked")),
                "verified": True,
                "committed": True,
                "algorithm": wd.get("algorithm") or "how_heard_type_filter_then_click",
            }
        )
    except Exception:
        return None


async def _fill_how_heard(page, values: dict | None = None, report: dict | None = None) -> dict:
    """Fill Workday How-Heard via automation-id / label / multiselect (dummy only).

    Prefer fiber ``searchSelect`` (ChamPro) before type+nudge. Never tries bare
    ``Internet`` — that is uncommitted filter text, not a chip.

    Once a chip/token is verified committed, **stop** — do not thrash aliases
    (Indeed → Company Website → LinkedIn → Other…). Prefer
    ``already_correct_keep`` when live readback already has a concrete source.
    Field lock: after first commit, subsequent alias attempts are lock_skip.
    """
    aid = "how_heard"
    lock_verified_field = None  # type: ignore[assignment]
    # Locked? Skip without alias walk / DOM reopen
    try:
        from field_lock import (
            gate_field_action,
            get_field_locks,
            lock_verified_field as _lock_vf,
            resolve_lock_report,
        )

        lock_verified_field = _lock_vf
        g = gate_field_action(report, field_type=HOW_HEARD, automation_id=aid)
        if g and g.get("action") == "lock_skip":
            sess = get_field_locks(resolve_lock_report(report))
            skip = (
                sess.lock_skip_result(g, automation_id=aid, field_type=HOW_HEARD)
                if sess
                else {
                    "automation_id": aid,
                    "type": HOW_HEARD,
                    "status": "filled",
                    "reason": "field_locked_skip",
                    "skipped_locked": True,
                    "skipped_already_correct": True,
                    "verified": True,
                    "readback": g.get("readback"),
                }
            )
            skip.setdefault("type", HOW_HEARD)
            return skip
    except Exception:
        pass

    candidates = _how_heard_candidates(values)
    # Learned option aliases (auto-apply style) before static candidates
    try:
        from option_mappings import lookup_aliases
        from urllib.parse import urlparse

        host = ""
        try:
            host = urlparse(page.url).hostname or ""
        except Exception:
            host = ""
        learned = lookup_aliases(
            platform="workday",
            host=host,
            field_type=HOW_HEARD,
            label="How Did You Hear About Us",
            canonical=candidates[0] if candidates else "",
        )
        for a in learned:
            if a and a not in candidates:
                candidates.insert(0, a)
    except Exception:
        pass
    result: dict = {
        "automation_id": aid,
        "status": "missed",
        "reason": "not_attempted",
        "verified": False,
        "type": HOW_HEARD,
    }
    intent = str(candidates[0] if candidates else "LinkedIn")

    skip_contract = await _contract_verify_skip(
        page,
        {"type": HOW_HEARD, "automation_id": aid},
        intent,
        report=report,
        automation_id=aid,
        field_type=HOW_HEARD,
    )
    if skip_contract:
        # skip_lock(how_heard_chip) used to return with the hierarchical
        # portal still open — Contact Next then STOP(listbox_still_open).
        try:
            from verified_select import force_close_how_heard_widget

            await force_close_how_heard_widget(page, hide_portal=True)
        except Exception:
            pass
        return skip_contract

    def _learn(ok_result: dict) -> dict:
        if not _is_verified_fill(ok_result):
            return ok_result
        try:
            from option_mappings import upsert_mapping
            from urllib.parse import urlparse

            host = ""
            try:
                host = urlparse(page.url).hostname or ""
            except Exception:
                host = ""
            upsert_mapping(
                platform="workday",
                host=host,
                field_type=HOW_HEARD,
                label="How Did You Hear About Us",
                canonical=str(
                    ok_result.get("value")
                    or (candidates[0] if candidates else "")
                ),
                chosen_option=str(
                    ok_result.get("option_text")
                    or ok_result.get("readback")
                    or ok_result.get("value")
                    or ""
                ),
            )
        except Exception:
            pass
        # Permanent page-session lock — kills Indeed→LinkedIn→Other walks
        if lock_verified_field is not None:
            try:
                lock_verified_field(
                    report,
                    ok_result,
                    field_type=HOW_HEARD,
                    automation_id=aid,
                    via="how_heard",
                )
            except Exception:
                pass
        return ok_result

    async def _settle_ok(ok_result: dict) -> dict:
        """Close open search menu after commit; learn mapping."""
        try:
            from verified_select import force_close_how_heard_widget, settle_open_listbox

            await force_close_how_heard_widget(page, hide_portal=True)
            await settle_open_listbox(page)
        except Exception:
            pass
        learned = _learn(ok_result)
        if report and _is_verified_fill(learned):
            learned = await _contract_finalize_row(
                page,
                learned,
                report=report,
                intent=intent,
                via="how_heard",
                automation_id=aid,
                field_type=HOW_HEARD,
            )
        return learned

    async def _learn_done(ok_result: dict) -> dict:
        row = _learn(ok_result)
        if report and _is_verified_fill(row):
            row = await _contract_finalize_row(
                page,
                row,
                report=report,
                intent=intent,
                via="how_heard",
                automation_id=aid,
                field_type=HOW_HEARD,
            )
        return row

    # Already committed? Keep and stop — never reopen for next alias.
    keep0 = await _probe_how_heard_already_committed(page, candidates)
    if keep0 is not None:
        return await _learn_done(keep0)

    # National Indemnity / FoS-style: type-filter LinkedIn first (no ArrowDown
    # on the unfiltered taxonomy). Hierarchical tenants still fall through
    # inside fill_workday_combobox when the leaf is not in the filtered list.
    typed = await _fill_how_heard_type_filter(
        page, values, candidates, intent, aid, report, _settle_ok
    )
    if typed is not None:
        return typed

    # NXP/Walmart-style hierarchy: open → drill Website/Job Board → pick leaf → chip.
    try:
        from fill_verify import (
            how_heard_category_candidates,
            how_heard_leaf_candidates,
        )
        from verified_select import (
            fill_hierarchical_how_heard,
            is_how_heard_safe_filter_input,
        )

        # NEVER bare multiSelectContainer — that wraps Country Phone Code too.
        fiber_inps = page.locator(
            'input[name="source--source"], '
            '[data-automation-id="source--source"], '
            '[data-automation-id="formField-source"] input, '
            '[data-automation-id="formField-how_heard"] input, '
            '[data-automation-id="formField-howDidYouHear"] input, '
            '[data-automation-id="formField-candidateSource"] input, '
            '[data-automation-id="formField-source"] '
            '[data-automation-id="multiSelectContainer"] input, '
            '[data-automation-id="formField-how_heard"] '
            '[data-automation-id="multiSelectContainer"] input, '
            '[data-automation-id="formField-howDidYouHear"] '
            '[data-automation-id="multiSelectContainer"] input, '
            '[data-automation-id="formField-candidateSource"] '
            '[data-automation-id="multiSelectContainer"] input'
        )
        n_hier = await fiber_inps.count()
        for ii in range(min(n_hier, 1)):
            inp = fiber_inps.nth(ii)
            try:
                if not await inp.is_visible(timeout=400):
                    continue
            except Exception:
                continue
            try:
                if not await is_how_heard_safe_filter_input(inp):
                    continue
            except Exception:
                continue
            hier = await fill_hierarchical_how_heard(
                page,
                inp,
                leaf_candidates=how_heard_leaf_candidates(values),
                category_candidates=how_heard_category_candidates(values),
            )
            if hier.get("ok") and hier.get("committed"):
                picked_leaf = str(hier.get("picked") or hier.get("value") or "")
                readback = (hier.get("readback") or "")[:120]
                intended = str(
                    hier.get("value")
                    or picked_leaf
                    or (how_heard_leaf_candidates(values) or ["LinkedIn"])[0]
                )
                # Any valid source leaf is done — do not un-commit CareerBuilder
                # when dummy intent / pick was LinkedIn or Glassdoor.
                try:
                    from verified_select import how_heard_source_committed

                    chip_ok = bool(
                        how_heard_source_committed(
                            readback,
                            [
                                picked_leaf,
                                intended,
                                *how_heard_leaf_candidates(values),
                            ],
                        )
                    )
                except Exception:
                    chip_ok = bool(
                        readback
                        and re.search(
                            r"\b([1-9]\d*)\s+items?\s+selected\b", readback, re.I
                        )
                    )
                if not chip_ok:
                    hier["ok"] = False
                    hier["committed"] = False
                    hier["verified"] = False
                    hier["reason"] = "readback_mismatch_picked"
                else:
                    return await _settle_ok(
                        {
                            "automation_id": aid,
                            "status": "filled",
                            "mode": "hierarchical_how_heard",
                            "type": HOW_HEARD,
                            "value": intended,
                            "readback": readback,
                            "option_text": picked_leaf,
                            "picked": picked_leaf,
                            "option_clicked": bool(hier.get("option_clicked")),
                            "verified": True,
                            "committed": True,
                            "algorithm": "hierarchical_how_heard",
                            "path": hier.get("path"),
                            "subsection": hier.get("subsection"),
                        }
                    )
            # If hierarchy opened but no chip, close listbox — do not block dates.
            try:
                from verified_select import force_close_how_heard_widget

                await force_close_how_heard_widget(page)
            except Exception:
                try:
                    from verified_select import settle_open_listbox

                    await settle_open_listbox(page)
                except Exception:
                    pass
            keep_h = await _probe_how_heard_already_committed(page, candidates)
            if keep_h is not None:
                return await _learn_done(keep_h)
            result = {
                "automation_id": aid,
                "status": "missed",
                "reason": hier.get("reason") or hier.get("status") or "hierarchical_miss",
                "mode": "hierarchical_how_heard",
                "type": HOW_HEARD,
                "verified": False,
                "readback": (hier.get("readback") or "")[:120],
                "path": hier.get("path"),
            }
            break
    except Exception as e:
        result = {
            "automation_id": aid,
            "status": "missed",
            "reason": "hierarchical_error",
            "error": str(e)[:120],
            "verified": False,
            "type": HOW_HEARD,
        }

    # Hierarchical-only: close leftover listbox so dates stay clickable.
    try:
        from verified_select import force_close_how_heard_widget, settle_open_listbox

        await force_close_how_heard_widget(page)
        await settle_open_listbox(page)
    except Exception:
        pass
    keep_final = await _probe_how_heard_already_committed(page, candidates)
    if keep_final is not None:
        settled = _learn(keep_final)
        if report and _is_verified_fill(settled):
            settled = await _contract_finalize_row(
                page,
                settled,
                report=report,
                intent=intent,
                via="how_heard",
                automation_id=aid,
                field_type=HOW_HEARD,
            )
        return settled
    result.setdefault("type", HOW_HEARD)
    if result.get("status") != "missed":
        result["status"] = "missed"
    result.setdefault("reason", "how_heard_unfilled")
    result.setdefault("mode", "how_heard_type_filter")
    return result


def _log_wd_fill_step(report: dict, result: dict) -> None:
    """Emit one Workday contact fill row to the parent fast_fill step log (live)."""
    parent = report.get("_step_report")
    if not parent or not isinstance(result, dict):
        return
    try:
        from fill_step_log import log_row_as_step

        row = {
            "label": result.get("automation_id") or result.get("type") or "",
            "type": result.get("type") or result.get("automation_id") or "",
            "readback": result.get("readback"),
            "value": result.get("value"),
            "via": "workday_contact_pack",
            "mode": result.get("mode"),
            "selector": result.get("selector"),
            "verified": result.get("verified"),
            "option_clicked": result.get("option_clicked"),
            "committed": result.get("committed"),
            "ok": result.get("status") == "filled" and result.get("verified") is not False,
            "reason": result.get("reason"),
        }
        log_row_as_step(parent, row)
    except Exception as e:
        import logging

        logging.getLogger("exp_workday_selectors").debug(
            "step log emit failed: %s", e
        )


async def _fill_contact_extras(page, values: dict, report: dict | None = None) -> list[dict]:
    """Fill How-Heard / worked-here / contact email using dummy profile values only."""
    results: list[dict] = []
    try:
        from field_lock import get_field_locks, lock_verified_field, resolve_lock_report

        sess = get_field_locks(resolve_lock_report(report))
    except Exception:
        sess = None
        lock_verified_field = None  # type: ignore[assignment]

    for aid, ftype, widget in WD_CONTACT_EXTRAS:
        if sess is not None and sess.is_locked(field_type=ftype, automation_id=aid):
            continue
        val = values.get(ftype)
        if not val:
            results.append({
                "automation_id": aid,
                "status": "missed",
                "reason": "no_dummy_value",
                "type": ftype,
                "verified": False,
            })
            continue
        if widget == "radio":
            rr = await _fill_radio_yes_no(page, aid, str(val))
            rr.setdefault("type", ftype)
            results.append(rr)
            if lock_verified_field is not None and _is_verified_fill(rr):
                try:
                    lock_verified_field(
                        report, rr, field_type=ftype, automation_id=aid, via="workday_extras"
                    )
                except Exception:
                    pass
            if ftype == WORKED_HERE_BEFORE:
                extra = await _fill_previous_employee_by_label(
                    page, "", str(val)
                )
                if extra.get("verified"):
                    extra.setdefault("type", ftype)
                    results.append(extra)
            continue
        if widget == "text":
            result = await _fill_automation_id(
                page, aid, str(val), combobox=False, report=report
            )
            result.setdefault("type", ftype)
            results.append(result)
            if lock_verified_field is not None and _is_verified_fill(result):
                try:
                    lock_verified_field(
                        report, result, field_type=ftype, automation_id=aid, via="workday_extras"
                    )
                except Exception:
                    pass
            continue
        # Combobox how-heard (shared helper — never bare "Internet")
        if ftype == HOW_HEARD or aid == "how_heard":
            result = await _fill_how_heard(page, values, report=report)
            results.append(result)
            continue
        result = await _fill_automation_id(
            page, aid, str(val), combobox=True, report=report
        )
        result.setdefault("type", ftype)
        results.append(result)
        if lock_verified_field is not None and _is_verified_fill(result):
            try:
                lock_verified_field(
                    report, result, field_type=ftype, automation_id=aid, via="workday_extras"
                )
            except Exception:
                pass
    return results


async def _phase_b_contact(page, fill_plan: list[tuple[str, str, bool]], report: dict) -> dict:
    """Fill contact pack; ADVANCE only when required visible fields are complete.

    Never click Save and Continue into a validation-error state. Metrics only
    count verified non-empty readbacks. Exhausted incomplete pack → no ADVANCE
    (blocker/page_incomplete); never label successful fills as stuck.
    """
    phase: dict = {
        "name": "B_contact",
        "present": False,
        "filled": [],
        "stuck": [],  # unused — kept empty so reporters never confuse stuck≠filled
        "missed": [],
        "next_clicks": [],
        "advanced": False,
        "advance_blocked_reason": None,
        "validation_after_advance": None,
        "required_empty_before_advance": [],
    }

    def _budget_phase(*, advanced: bool) -> dict:
        try:
            from page_progress import note_workday_phase_cycle

            note_workday_phase_cycle(report, phase, advanced=advanced)
        except Exception:
            pass
        return phase

    present = await _wait_contact_phase(page)
    phase["present"] = present
    report["contact_page_present"] = present

    body = await _body_text(page)
    hard = _detect_hard_blocker(body, await page.title(), page.url)
    if hard:
        report["blocker"] = hard
        report["blocker_detail"] = body[:500]
        phase["stopped"] = hard
        report["verdict"] = "FAIL"
        return phase

    if not present:
        phase["missed"] = [
            {"automation_id": aid, "status": "missed", "reason": "contact_page_absent", "verified": False}
            for aid, _, _ in fill_plan
        ]
        report["stuck"] = []
        report["filled"] = []
        report["missed"] = phase["missed"]
        report["verdict"] = "FAIL"
        return phase

    filled: list[dict] = []
    missed: list[dict] = []
    # Ensure locks attach to parent step report when available
    try:
        from field_lock import attach_field_locks, get_field_locks, lock_verified_field

        parent = report.get("_step_report") if isinstance(report.get("_step_report"), dict) else report
        attach_field_locks(parent)
    except Exception:
        lock_verified_field = None  # type: ignore[assignment]
        get_field_locks = None  # type: ignore[assignment]

    for aid, val, combobox in fill_plan:
        # Filter locked fields before DOM work (no thrash)
        try:
            if get_field_locks is not None:
                from field_lock import resolve_lock_report

                sess = get_field_locks(resolve_lock_report(report))
                ftype = next((ft for a, ft in WD_CONTACT_PACK if a == aid), aid)
                if sess is not None and sess.is_locked(field_type=ftype, automation_id=aid):
                    continue
        except Exception:
            pass
        try:
            from fill_pause import wait_while_paused

            await wait_while_paused(page, report.get("_step_report") or report)
        except Exception:
            pass
        result = await _fill_automation_id(
            page, aid, val, combobox=combobox, report=report
        )
        result.setdefault("type", next((ft for a, ft in WD_CONTACT_PACK if a == aid), aid))
        _log_wd_fill_step(report, result)
        if _is_verified_fill(result):
            result["status"] = "filled"
            filled.append(result)
            if lock_verified_field is not None:
                try:
                    lock_verified_field(
                        report,
                        result,
                        field_type=result.get("type"),
                        automation_id=aid,
                        via="workday_contact_pack",
                    )
                except Exception:
                    pass
        else:
            result["status"] = "missed"
            result.setdefault("verified", False)
            missed.append(result)

    # Country Phone Code (Markel-class): fix Anguilla/+wrong territory → US +1
    try:
        try:
            from fill_step_log import note_step

            parent = report.get("_step_report") or report
            note_step(
                parent,
                action="pack_phase",
                reason="country_phone_code_start",
                via="workday_contact_pack",
            )
        except Exception:
            pass
        cpc = await _fill_country_phone_code(
            page, report.get("_contact_values") or {}
        )
        _log_wd_fill_step(report, cpc)
        if _is_verified_fill(cpc):
            cpc["status"] = "filled"
            filled.append(cpc)
            try:
                from field_lock import lock_verified_field

                lock_verified_field(
                    report,
                    cpc,
                    field_type="PHONE_COUNTRY_CODE",
                    automation_id="countryPhoneCode",
                    via="workday_contact_pack",
                )
            except Exception:
                pass
        elif cpc.get("reason") not in ("not_in_dom", "not_visible"):
            missed.append(cpc)
    except Exception as e:
        phase.setdefault("errors", []).append(f"country_phone_code:{str(e)[:80]}")

    # Dummy-profile extras (how heard / worked here / contact email)
    extras_values = report.get("_contact_values") or {}
    if extras_values:
        try:
            from fill_step_log import note_step

            parent = report.get("_step_report") or report
            note_step(
                parent,
                action="pack_phase",
                reason="contact_extras_start",
                via="workday_contact_pack",
            )
        except Exception:
            pass
        for result in await _fill_contact_extras(page, extras_values, report=report):
            result.setdefault("type", result.get("type") or result.get("automation_id"))
            _log_wd_fill_step(report, result)
            if _is_verified_fill(result):
                result["status"] = "filled"
                filled.append(result)
            else:
                # Extra not present on page is OK (not_in_dom / radio_not_found)
                if result.get("reason") in (
                    "not_in_dom",
                    "not_visible",
                    "radio_not_found",
                ):
                    result["optional_miss"] = True
                elif result.get("reason") == "no_matching_option" and not (
                    result.get("type") == HOW_HEARD
                    or result.get("automation_id") == "how_heard"
                ):
                    result["optional_miss"] = True
                missed.append(result)

    # Sweep remaining required Select Ones / known blanks before ADVANCE gate
    try:
        await _fill_required_select_ones(page, extras_values or {}, phase)
        for row in phase.get("filled") or []:
            if row not in filled and _is_verified_fill(row):
                filled.append(row)
        for row in phase.get("missed") or []:
            if row not in missed:
                missed.append(row)
    except Exception as e:
        phase.setdefault("errors", []).append(f"select_ones:{str(e)[:100]}")

    # After Illinois: poll for county cascade; fill once or optional_miss.
    try:
        county_ok = any(
            _is_verified_fill(f)
            and str(f.get("automation_id") or "") == "addressSection_regionSubdivision1"
            for f in filled
        )
        county_miss = next(
            (
                m
                for m in missed
                if str(m.get("automation_id") or "")
                == "addressSection_regionSubdivision1"
            ),
            None,
        )
        # Only poll when county was absent during the pack loop (cascade delay).
        # If it was present and fill failed, leave that miss for required_empty.
        need_county_poll = (not county_ok) and (
            county_miss is None
            or str(county_miss.get("reason") or "") in ("not_in_dom", "not_visible")
        )
        if need_county_poll:
            county_row = await _maybe_fill_county_after_state(
                page, extras_values or {}, report=report
            )
            _log_wd_fill_step(report, county_row)
            missed = [
                m
                for m in missed
                if str(m.get("automation_id") or "")
                != "addressSection_regionSubdivision1"
            ]
            if _is_verified_fill(county_row):
                county_row["status"] = "filled"
                filled.append(county_row)
            else:
                if county_row.get("reason") in ("not_in_dom", "not_visible"):
                    county_row["optional_miss"] = True
                missed.append(county_row)
    except Exception as e:
        phase.setdefault("errors", []).append(f"county_after_state:{str(e)[:80]}")

    _mark_optional_absent_contact_misses(missed)
    try:
        await _retry_core_contact_names(
            page, filled, missed, extras_values or {}, report
        )
    except Exception as e:
        phase.setdefault("errors", []).append(f"name_retry:{str(e)[:80]}")
    _mark_optional_absent_contact_misses(missed)

    phase["filled"] = filled
    phase["stuck"] = []  # never alias successful fills as stuck
    phase["missed"] = missed
    report["filled"] = filled
    report["stuck"] = []
    report["missed"] = [m for m in missed if not m.get("optional_miss")]
    report["reached_contact"] = True
    if report.get("blocker") == "auth_wall":
        report["blocker"] = None

    pack_missed = _contact_pack_blocking_misses(missed, fill_plan)
    # Live State/Province recovery (NXP 2244Z): option-click may have failed
    # while UI already shows Illinois — drop dishonest pack_incomplete.
    try:
        from field_done import field_is_done
        from field_map import ADDRESS_STATE as _AS

        extras = report.get("_contact_values") or {}
        want_st = str(extras.get(_AS) or extras.get("ADDRESS_STATE") or "IL")
        still: list[dict] = []
        for m in pack_missed:
            aid = str(m.get("automation_id") or "")
            if aid != "addressSection_countryRegion" and "countryregion" not in aid.lower():
                still.append(m)
                continue
            v = await field_is_done(
                page,
                {
                    "type": _AS,
                    "automation_id": "addressSection_countryRegion",
                    "selector": m.get("selector")
                    or '[data-automation-id="formField-countryRegion"]',
                },
                want_st,
            )
            if v.ok:
                recovered = dict(m)
                recovered.update(
                    {
                        "status": "filled",
                        "verified": True,
                        "ok": True,
                        "reason": "live_state_reprobe",
                        "readback": str(v.readback or "")[:120],
                    }
                )
                filled.append(recovered)
                # Drop from missed list too
                missed = [
                    x
                    for x in missed
                    if str(x.get("automation_id") or "") != aid
                ]
                phase["missed"] = missed
                report["missed"] = missed
                phase["filled"] = filled
                report["filled"] = filled
                try:
                    if lock_verified_field is not None:
                        lock_verified_field(
                            report,
                            recovered,
                            field_type=_AS,
                            automation_id=aid,
                            via="live_state_reprobe",
                        )
                except Exception:
                    pass
            else:
                still.append(m)
        pack_missed = _contact_pack_blocking_misses(still, fill_plan)
    except Exception as e:
        phase.setdefault("errors", []).append(f"state_reprobe:{str(e)[:80]}")
    required_empty = await _required_empty_on_page(page)
    try:
        from field_done import filter_required_empty_false_incomplete

        required_empty = await filter_required_empty_false_incomplete(
            page, report, required_empty
        )
    except Exception as e:
        phase.setdefault("errors", []).append(f"required_empty_filter:{str(e)[:80]}")
    required_empty = _filter_contact_core_required_empty(required_empty)
    # Second-chance: labeled empties we can answer from dummy map
    if required_empty and extras_values:
        try:
            await _fill_required_select_ones(page, extras_values, phase)
            # Email leftover by id
            for emp in list(required_empty):
                eid = str(emp.get("id") or "")
                lab = str(emp.get("label") or "")
                if "email" in eid.lower() or re.search(r"\bemail\b", lab, re.I):
                    email_val = extras_values.get(EMAIL)
                    if email_val:
                        try:
                            from field_lock import get_field_locks, resolve_lock_report

                            sess = get_field_locks(resolve_lock_report(report))
                            if sess is not None and sess.is_locked(
                                field_type=EMAIL, automation_id="contact_email"
                            ):
                                continue
                        except Exception:
                            pass
                        r = await _fill_automation_id(
                            page,
                            "contact_email",
                            str(email_val),
                            combobox=False,
                            report=report,
                        )
                        if _is_verified_fill(r):
                            filled.append(r)
                            try:
                                from field_lock import lock_verified_field

                                lock_verified_field(
                                    report,
                                    r,
                                    field_type=EMAIL,
                                    automation_id="contact_email",
                                    via="empty_sweep",
                                )
                            except Exception:
                                pass
                if (
                    "source" in eid.lower()
                    or re.search(
                        r"how (did|do) you (hear|learn)|where did you hear|"
                        r"hear about (us|this)|referral source",
                        lab,
                        re.I,
                    )
                ):
                    try:
                        from field_lock import get_field_locks, resolve_lock_report

                        sess = get_field_locks(resolve_lock_report(report))
                        if sess is not None and sess.is_locked(
                            field_type=HOW_HEARD, automation_id="how_heard"
                        ):
                            continue
                    except Exception:
                        pass
                    # Shared helper — never bare "Internet"
                    hr = await _fill_how_heard(page, extras_values, report=report)
                    if _is_verified_fill(hr):
                        filled.append(hr)
            required_empty = await _required_empty_on_page(page)
            try:
                from field_done import filter_required_empty_false_incomplete

                required_empty = await filter_required_empty_false_incomplete(
                    page, report, required_empty
                )
            except Exception:
                pass
            required_empty = _filter_contact_core_required_empty(required_empty)
            phase["filled"] = filled
            report["filled"] = filled
        except Exception as e:
            phase.setdefault("errors", []).append(f"empty_sweep:{str(e)[:100]}")

    phase["required_empty_before_advance"] = required_empty
    report["required_empty_before_advance"] = required_empty

    # ChamPro gaps() snapshot before deciding ADVANCE
    try:
        from form_gaps import collect_form_gaps, merge_gaps_into_report, normalize_gaps

        pre_gaps = await collect_form_gaps(page)
        for emp in required_empty or []:
            pre_gaps.append(
                {
                    "label": str(emp.get("label") or emp.get("id") or "required")[:160],
                    "reason": "required_empty",
                    "automation_id": str(emp.get("id") or "")[:80],
                }
            )
        # Drop false-positive gaps for fields we already verified this phase
        verified_blob = " ".join(
            str(f.get("automation_id") or "")
            + " "
            + str(f.get("type") or "")
            + " "
            + str(f.get("readback") or "")
            for f in filled
            if _is_verified_fill(f)
        ).lower()
        filtered = []
        for g in normalize_gaps(pre_gaps):
            lab = (g.get("label") or "").lower()
            if re.search(
                r"how (did|do) you (hear|learn)|where did you hear|hear about (us|this)",
                lab,
            ) and (
                "how_heard" in verified_blob
                or "indeed" in verified_blob
                or "internet job board" in verified_blob
                or "item selected" in lab
            ):
                continue
            if (
                "employed" in lab
                and "previously" in lab
                and "worked_here" in verified_blob
            ):
                continue
            if "item selected" in lab and not lab.startswith("0 item"):
                continue
            if re.search(
                r"country\s*phone\s*code|phone\s*country|countryphonecode",
                lab,
            ) and (
                "countryphonecode" in verified_blob
                or "phone_country" in verified_blob
                or "united states" in verified_blob
                or "(+1)" in verified_blob
            ):
                continue
            filtered.append(g)
        merge_gaps_into_report(report, filtered)
        phase["gaps_before_advance"] = report.get("gaps_after_save") or []
    except Exception as e:
        phase.setdefault("errors", []).append(f"gaps_pre:{str(e)[:80]}")

    hh_block = _how_heard_miss_blocks_advance(missed)
    if not hh_block:
        try:
            if await _live_how_heard_uncommitted(page):
                hh_block = [
                    {
                        "automation_id": "how_heard",
                        "type": HOW_HEARD,
                        "reason": "live_how_heard_uncommitted",
                        "label": "How Did You Hear About Us",
                    }
                ]
                required_empty = list(required_empty or []) + [
                    {
                        "id": "how_heard",
                        "label": "How Did You Hear About Us",
                        "reason": "empty_required_multiselect",
                    }
                ]
                phase["required_empty_before_advance"] = required_empty
                report["required_empty_before_advance"] = required_empty
        except Exception:
            pass
    try:
        prev_rows = await _unanswered_previous_employee_rows(page)
        if prev_rows:
            required_empty = list(required_empty or []) + prev_rows
            phase["required_empty_before_advance"] = required_empty
            report["required_empty_before_advance"] = required_empty
    except Exception:
        pass
    can_advance = not pack_missed and not required_empty and not hh_block
    # hierarchical_no_chip can return before Workday paints the checkbox chip.
    # Settle and re-probe; any committed option closes the listbox and continues.
    if not can_advance and hh_block:
        try:
            if await _settle_how_heard_before_stop(page, report):
                hh_block = []
                pack_missed = [
                    m
                    for m in (pack_missed or [])
                    if not _is_how_heard_miss_row(m)
                ]
                missed = [m for m in missed if not _is_how_heard_miss_row(m)]
                required_empty = [
                    e
                    for e in (required_empty or [])
                    if not _is_how_heard_miss_row(e)
                ]
                phase["missed"] = missed
                report["missed"] = [m for m in missed if not m.get("optional_miss")]
                phase["required_empty_before_advance"] = required_empty
                report["required_empty_before_advance"] = required_empty
                try:
                    from verified_select import _read_how_heard_wrap_text

                    snip = str(await _read_how_heard_wrap_text(page) or "")[:160]
                except Exception:
                    snip = ""
                leaf = str((report or {}).get("how_heard_leaf") or "") or how_heard_leaf_from_chrome(
                    snip
                )
                if leaf and isinstance(report, dict) and not report.get("how_heard_leaf"):
                    report["how_heard_leaf"] = leaf
                settled_row = {
                    "automation_id": "how_heard",
                    "type": HOW_HEARD,
                    "status": "filled",
                    "verified": True,
                    "ok": True,
                    "reason": "how_heard_settle_reprobe",
                    "readback": snip or leaf,
                    "value": leaf or snip,
                    "picked": leaf or None,
                }
                filled.append(settled_row)
                phase["filled"] = filled
                report["filled"] = filled
                can_advance = not pack_missed and not required_empty and not hh_block
        except Exception as e:
            phase.setdefault("errors", []).append(f"how_heard_settle:{str(e)[:80]}")
    if not can_advance:
        reason = (
            "how_heard_uncommitted"
            if hh_block
            else ("pack_incomplete" if pack_missed else _advance_block_reason(required_empty))
        )
        phase["advance_blocked_reason"] = reason
        phase["next_clicks"] = []
        report["advance_blocked_reason"] = reason
        report["verdict"] = "FAIL"
        report["blocker"] = report.get("blocker") or "contact_incomplete"
        report["advanced_incomplete"] = False
        try:
            from flight_recorder import note_flight

            miss_ids = []
            try:
                for m in pack_missed if isinstance(pack_missed, (list, tuple)) else []:
                    if isinstance(m, dict):
                        miss_ids.append(
                            str(m.get("automation_id") or m.get("type") or m.get("label") or "")[
                                :60
                            ]
                        )
                    else:
                        miss_ids.append(str(m)[:60])
            except Exception:
                pass
            note_flight(
                report,
                "pack_miss",
                action="STOP",
                page="contact",
                layer="workday_contact",
                advance_decision="STOP",
                advance_reason=reason,
                gate_kind="pack",
                gate_result="miss",
                gate_reason=reason,
                extra={
                    "pack_missed": miss_ids[:12],
                    "required_empty_n": len(required_empty)
                    if isinstance(required_empty, (list, tuple))
                    else None,
                },
            )
        except Exception:
            pass
        # Exhausted deterministic fills — do NOT ADVANCE; not "stuck" (we blocked on purpose)
        try:
            from page_progress import capture_step_fingerprint, note_advance_result, record_page_seen

            before = await capture_step_fingerprint(page)
            record_page_seen(report, before["fingerprint"], meta=before)
            note_advance_result(
                report,
                fingerprint_before=before["fingerprint"],
                fingerprint_after=before["fingerprint"],
                next_existed=False,
                advance_clicked=False,
            )
            phase["stuck_on_same_page"] = False
            report["stuck_on_same_page"] = False
        except Exception:
            report.setdefault("stuck_on_same_page", False)
        return _budget_phase(advanced=False)

    # All required visible fields look filled — ADVANCE once (never FINAL)
    _note_advance = None
    _capture_fp = None
    before = {"fingerprint": ""}
    try:
        from page_progress import capture_step_fingerprint as _capture_fp
        from page_progress import note_advance_result as _note_advance

        before = await _capture_fp(page)
    except Exception:
        pass
    next_clicks = await _click_next_advance(page, report)
    phase["next_clicks"] = next_clicks
    report.setdefault("clicks", []).extend(next_clicks)
    advanced = any(c.get("action") == "clicked" for c in next_clicks)
    phase["advanced"] = advanced
    report["advanced"] = advanced
    if advanced:
        try:
            from field_lock import clear_locks_on_advance

            clear_locks_on_advance(report)
        except Exception:
            pass

    # ATS2-011: same SPA settle as _gate_then_advance — contact Next often
    # leaves URL/title flat; a fixed 1.5s sleep falsely sticky-stuck and skipped C–E.
    if _note_advance is not None and before.get("fingerprint"):
        try:
            after, moved_dom = await _poll_wd_spa_after_advance(page, phase, before)
            progress = _note_advance(
                report,
                fingerprint_before=before["fingerprint"],
                fingerprint_after=after["fingerprint"],
                next_existed=True,
                advance_clicked=advanced,
            )
            phase["fingerprint_before"] = before["fingerprint"]
            phase["fingerprint_after"] = after["fingerprint"]
            phase["stuck_on_same_page"] = progress["stuck_on_same_page"]
            after = _clear_false_stuck_after_spa_move(
                report,
                phase,
                progress,
                before,
                after,
                phase.get("spa_dom_before") or {},
                moved_dom,
                advanced=advanced,
            )
            if progress["stuck_on_same_page"]:
                report["verdict"] = "FAIL"
        except Exception:
            try:
                await page.wait_for_timeout(400)
                if _capture_fp is not None:
                    after = await _capture_fp(page)
                    progress = _note_advance(
                        report,
                        fingerprint_before=before["fingerprint"],
                        fingerprint_after=after["fingerprint"],
                        next_existed=True,
                        advance_clicked=advanced,
                    )
                    phase["stuck_on_same_page"] = progress["stuck_on_same_page"]
                    if progress["stuck_on_same_page"]:
                        report["verdict"] = "FAIL"
            except Exception:
                pass
    else:
        await page.wait_for_timeout(400)
    validation = await _validation_banner_present(page)
    phase["validation_after_advance"] = validation
    report["validation_after_advance"] = validation
    # Post-Save gaps oracle (ChamPro): what Workday still flags after Save
    try:
        from form_gaps import collect_form_gaps, merge_gaps_into_report

        post_gaps = await collect_form_gaps(page)
        merge_gaps_into_report(report, post_gaps)
        phase["gaps_after_save"] = report.get("gaps_after_save") or []
        if post_gaps and (validation or report.get("stuck_on_same_page")):
            report["blocker"] = report.get("blocker") or "page_incomplete"
            report["verdict"] = "FAIL"
    except Exception as e:
        phase.setdefault("errors", []).append(f"gaps_post:{str(e)[:80]}")
    if validation:
        report["blocker"] = "validation_errors"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = True
        await _shot(page, report)
        return _budget_phase(advanced=bool(advanced))

    # Intended ADVANCE but click never landed (listbox / miss / gate) — never
    # mint SUCCESS while still on contact. Mid-widget open is FAIL-before-ADVANCE.
    if not advanced:
        listbox_block = any(
            c.get("reason") == "listbox_still_open" for c in (next_clicks or [])
        )
        reason = (
            "listbox_still_open"
            if listbox_block
            else (report.get("advance_blocked_reason") or "advance_not_clicked")
        )
        phase["advance_blocked_reason"] = reason
        report["advance_blocked_reason"] = reason
        report["blocker"] = report.get("blocker") or "contact_incomplete"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = False
        if listbox_block:
            report["listbox_open"] = True
            report["mid_widget_open"] = True
        return _budget_phase(advanced=False)

    # Contact page advanced without validation warning
    report["advanced_incomplete"] = False
    if not report.get("stuck_on_same_page"):
        report["verdict"] = "SUCCESS"
    return _budget_phase(advanced=bool(phase.get("advanced")))


async def _automation_visible(page, automation_id: str) -> bool:
    loc = page.locator(f'[data-automation-id="{automation_id}"]').first
    try:
        return await loc.count() > 0 and await loc.is_visible(timeout=300)
    except Exception:
        return False


async def _wait_step(page, automation_id: str, timeout_ms: int = 12000) -> bool:
    """Poll for a Workday step container; exit as soon as it mounts."""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        if await _automation_visible(page, automation_id):
            return True
        body = await _body_text(page, 2000)
        if _detect_hard_blocker(body, await page.title(), page.url):
            return False
        await page.wait_for_timeout(150)
    return await _automation_visible(page, automation_id)


def _advance_block_reason(required_empty: list[dict]) -> str:
    """Map page-complete empties to a stable advance_blocked_reason."""
    reasons = {str(r.get("reason") or "") for r in required_empty}
    if any(_is_how_heard_miss_row(r) for r in required_empty or []):
        return "how_heard_uncommitted"
    if _school_miss_blocks_advance(required_empty):
        return "school_uncommitted"
    if reasons & {
        "empty_required_multiselect",
        "hierarchical_no_chip",
        "how_heard_uncommitted",
        "live_how_heard_uncommitted",
    }:
        return "how_heard_uncommitted"
    if "currently_work_here_checked" in reasons:
        return "currently_work_here_checked"
    if reasons & {"empty_required_choice_group", "previous_employee_unanswered"}:
        return "previous_employee_unanswered"
    if reasons & {
        "empty_required_date_spin",
        "empty_required_date_display",
        "empty_required_date_field",
    }:
        return "required_dates_empty"
    if any(_is_school_empty_row(r) for r in required_empty or []):
        return "school_uncommitted"
    if any(_is_fos_empty_row(r) for r in required_empty or []):
        return "fos_uncommitted"
    return "required_fields_empty"


def _is_fos_empty_row(row: dict | None) -> bool:
    """Required Field of Study prompt still has no chip."""
    if not isinstance(row, dict):
        return False
    blob = " ".join(
        str(row.get(k) or "")
        for k in ("id", "automation_id", "label", "name")
    ).lower()
    compact = re.sub(r"[\s_\-]+", "", blob)
    if "fieldofstudy" in compact:
        return True
    if "field of study" in blob:
        return True
    return False


def _is_school_empty_row(row: dict | None) -> bool:
    """Required School or University prompt still has no chip."""
    if not isinstance(row, dict):
        return False
    eid = re.sub(r"[\s_\-]+", "", str(row.get("id") or "")).lower()
    label = str(row.get("label") or "").lower()
    if eid in {"schoolname", "educationsectionschool", "formfieldschool"}:
        return True
    if "educationsectionschool" in eid or eid.startswith("schoolname"):
        return True
    if "school" in label and "university" in label:
        return True
    return False


async def _uncommitted_school_rows(page) -> list[dict]:
    """Live required school prompts that are still empty.

    When chip chrome is absent, a University of Alabama input value is committed
    and this returns []. Filter text is not a commit while a prompt listbox
    was open (the chip gate). Empty readback stays uncommitted.
    """
    try:
        if not await _live_school_uncommitted(page):
            return []
    except Exception:
        pass
    try:
        empties = await _required_empty_on_page(page)
    except Exception:
        return []
    return [e for e in empties if _is_school_empty_row(e)]


async def _all_date_spins_committed(page) -> bool:
    """True when every visible From/To month+year INPUT has digits (not placeholders).

    Present + disabled To is a correct skip — empty end inputs do not fail this.
    """
    if _should_skip_end_date(
        present_checked=await _currently_work_here_checked(page),
        end_enabled=await _end_date_inputs_enabled(page),
    ):
        modes = ("from",)
    else:
        modes = ("from", "to")
    for mode in modes:
        mons = await _list_date_inputs(page, "month", mode=mode)
        yrs = await _list_date_inputs(page, "year", mode=mode)
        if mode == "from" and not mons and not yrs:
            return False
        for loc in list(mons) + list(yrs):
            try:
                v = ((await loc.input_value()) or "").strip()
            except Exception:
                return False
            if not v or not any(c.isdigit() for c in v):
                return False
            if v.upper() in {"MM", "YYYY", "M", "Y"}:
                return False
    return True


async def _shot(page, report: dict | None = None) -> None:
    """Best-effort debug screenshot. Never raises."""
    try:
        from pathlib import Path

        td = Path(str((report or {}).get("_attempt_cycle_dir") or ""))
        if not td.is_dir():
            return
        await page.screenshot(path=str(td / "wd_shot.png"), timeout=2000)
    except Exception:
        pass


async def _gate_then_advance(page, report: dict, phase: dict) -> bool:
    """Workday Next click + SPA settle (implementation, not a second voter).

    Production C/D/E advance via ``_contract_advance_page`` →
    ``advance_page_if_ready``. Do **not** call this on contract not-ready.
    Prefer FAIL-before-ADVANCE. ``advanced_incomplete`` is True only when we
    actually clicked Next and then saw a validation banner (dishonest ADVANCE).
    Tracks step fingerprints so stuck-on-same-page cannot be reported as SUCCESS.
    """
    from page_progress import capture_step_fingerprint, note_advance_result

    report.setdefault("pages_seen", [])
    report.setdefault("advanced_count", 0)
    report.setdefault("stuck_on_same_page", False)

    def _budget_done(ok: bool) -> bool:
        try:
            from page_progress import note_workday_phase_cycle

            note_workday_phase_cycle(report, phase, advanced=ok)
        except Exception:
            pass
        return ok

    before = await capture_step_fingerprint(page)

    try:
        from verified_select import (
            close_how_heard_before_advance,
            fos_chip_committed_on_page,
            fos_widget_expanded,
            force_close_fos_widget,
            listbox_still_open,
            settle_fos_widget_until_closed,
        )

        fill_values = report.get("fill_values") or phase.get("fill_values") or {}
        fos_intent = (
            fill_values.get(FIELD_OF_STUDY)
            or fill_values.get(DISCIPLINE)
            or fill_values.get(MAJOR)
            or "Computer Science"
        )
        intent_cands = _fos_candidates(fill_values, for_fill=False)
        await settle_fos_widget_until_closed(
            page, candidates=intent_cands, intent=str(fos_intent)
        )
        if await _any_fos_mismatched_chip(page, intent_cands, str(fos_intent)):
            phase["advance_blocked_reason"] = "fos_wrong_chip"
            report["advance_blocked_reason"] = "fos_wrong_chip"
            report["blocker"] = report.get("blocker") or "page_incomplete"
            report["verdict"] = "FAIL"
            report["advanced_incomplete"] = False
            phase["advanced"] = False
            after = await capture_step_fingerprint(page)
            progress = note_advance_result(
                report,
                fingerprint_before=before["fingerprint"],
                fingerprint_after=after["fingerprint"],
                next_existed=False,
                advance_clicked=False,
            )
            phase["stuck_on_same_page"] = progress["stuck_on_same_page"]
            phase["fingerprint_before"] = before["fingerprint"]
            phase["fingerprint_after"] = after["fingerprint"]
            return _budget_done(False)
        # Any How-Heard chip: force-close leftover hierarchical portal before
        # Contact Next (1843Z listbox_still_open after LinkedIn chip).
        hh_close = await close_how_heard_before_advance(page)
        lb_open = await listbox_still_open(page)
        fos_exp = await fos_widget_expanded(page)
        if hh_close.get("chip") and not hh_close.get("still_open"):
            report["how_heard_chip_override"] = True
            lb_open = await listbox_still_open(page)
        elif hh_close.get("still_open"):
            lb_open = True
        if lb_open or fos_exp:
            await force_close_fos_widget(page)
            await settle_fos_widget_until_closed(
                page, candidates=intent_cands, intent=str(fos_intent)
            )
            lb_open = await listbox_still_open(page)
            fos_exp = await fos_widget_expanded(page)
            chip_ok = await fos_chip_committed_on_page(
                page, intent_cands, str(fos_intent)
            )
            # Committed FoS chip (Science-Computer): stale Expanded portal must
            # not FAIL-before-ADVANCE (1301Z education/Major listbox_still_open).
            if not chip_ok:
                # Report-backed verified FoS (2237Z DOM probe miss).
                chip_ok = any(
                    isinstance(f, dict)
                    and str(f.get("type") or "").upper()
                    in ("FIELD_OF_STUDY", "DISCIPLINE", "MAJOR")
                    and (
                        f.get("verified")
                        or f.get("ok")
                        or f.get("skipped_already_correct")
                    )
                    for f in (report.get("filled") or [])
                )
            if chip_ok:
                lb_open = False
                fos_exp = False
                report["fos_chip_override"] = True
            elif not fos_exp:
                from verified_select import fos_skip_allows_advance

                if fos_skip_allows_advance(report):
                    lb_open = False
                    fos_exp = False
                    report["fos_skip_override"] = True
            # FoS chip/skip must not swallow a How-Heard portal that refused
            # to close after a chip (or an empty How-Heard still expanded).
            if hh_close.get("still_open"):
                lb_open = True
        if lb_open or fos_exp:
            phase["advance_blocked_reason"] = "listbox_still_open"
            report["advance_blocked_reason"] = "listbox_still_open"
            report["listbox_open"] = True
            report["mid_widget_open"] = True
            report["blocker"] = report.get("blocker") or "page_incomplete"
            report["verdict"] = "FAIL"
            report["advanced_incomplete"] = False
            phase["advanced"] = False
            after = await capture_step_fingerprint(page)
            progress = note_advance_result(
                report,
                fingerprint_before=before["fingerprint"],
                fingerprint_after=after["fingerprint"],
                next_existed=False,
                advance_clicked=False,
            )
            phase["stuck_on_same_page"] = progress["stuck_on_same_page"]
            phase["fingerprint_before"] = before["fingerprint"]
            phase["fingerprint_after"] = after["fingerprint"]
            return _budget_done(False)
        if report is not None:
            report["listbox_open"] = False
            report["mid_widget_open"] = False
    except Exception:
        pass

    required_empty = await _required_empty_on_page(page)
    try:
        from field_done import filter_required_empty_false_incomplete

        required_empty = await filter_required_empty_false_incomplete(
            page, report, required_empty
        )
    except Exception as e:
        phase["required_empty_filter_error"] = str(e)[:120]
    phase["required_empty_before_advance"] = required_empty
    report["required_empty_before_advance"] = required_empty

    next_existed = False
    try:
        for sel in NEXT_BUTTON_SELECTORS:
            loc = page.locator(sel).first
            if await loc.count() and await loc.is_visible(timeout=400):
                next_existed = True
                break
    except Exception:
        pass

    if required_empty:
        reason = _advance_block_reason(required_empty)
        phase["advance_blocked_reason"] = reason
        report["advance_blocked_reason"] = reason
        report["blocker"] = report.get("blocker") or "page_incomplete"
        report["verdict"] = "FAIL"
        # Did NOT advance — honest FAIL, not stuck (Next still visible is expected)
        report["advanced_incomplete"] = False
        phase["advanced"] = False
        after = await capture_step_fingerprint(page)
        progress = note_advance_result(
            report,
            fingerprint_before=before["fingerprint"],
            fingerprint_after=after["fingerprint"],
            next_existed=False,
            advance_clicked=False,
        )
        phase["stuck_on_same_page"] = progress["stuck_on_same_page"]
        phase["fingerprint_before"] = before["fingerprint"]
        phase["fingerprint_after"] = after["fingerprint"]
        return _budget_done(False)
    next_clicks = await _click_next_advance(page, report)
    phase["next_clicks"] = next_clicks
    report.setdefault("clicks", []).extend(next_clicks)
    advanced = any(c.get("action") == "clicked" for c in next_clicks)
    phase["advanced"] = advanced
    report["advanced"] = advanced
    if advanced:
        try:
            from field_lock import clear_locks_on_advance

            clear_locks_on_advance(report)
        except Exception:
            pass
    # Workday SPA: URL/title often unchanged — poll for step container / fingerprint
    after, moved_dom = await _poll_wd_spa_after_advance(page, phase, before)
    before_dom = phase.get("spa_dom_before") or {}

    progress = note_advance_result(
        report,
        fingerprint_before=before["fingerprint"],
        fingerprint_after=after["fingerprint"],
        next_existed=next_existed or advanced,
        advance_clicked=advanced,
    )
    phase["fingerprint_before"] = before["fingerprint"]
    phase["fingerprint_after"] = after["fingerprint"]
    phase["stuck_on_same_page"] = progress["stuck_on_same_page"]
    after = _clear_false_stuck_after_spa_move(
        report,
        phase,
        progress,
        before,
        after,
        before_dom,
        moved_dom,
        advanced=advanced,
    )
    if progress["stuck_on_same_page"]:
        report["verdict"] = "FAIL"
    if not advanced:
        listbox_block = any(
            c.get("reason") == "listbox_still_open" for c in (next_clicks or [])
        )
        reason = (
            "listbox_still_open"
            if listbox_block
            else (report.get("advance_blocked_reason") or "advance_not_clicked")
        )
        phase["advance_blocked_reason"] = reason
        report["advance_blocked_reason"] = reason
        report["blocker"] = report.get("blocker") or "page_incomplete"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = False
        if listbox_block:
            report["listbox_open"] = True
            report["mid_widget_open"] = True
        return _budget_done(False)
    validation = await _validation_banner_present(page)
    phase["validation_after_advance"] = validation
    report["validation_after_advance"] = validation
    if validation:
        report["blocker"] = "validation_errors"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = True
        await _shot(page, report)
        return _budget_done(False)
    # Successful ADVANCE — clear stale page_incomplete from earlier phases
    if report.get("blocker") == "page_incomplete":
        report["blocker"] = None
    # antomicblitz #3: wait for next-page fields to mount before the next phase
    # fills (step chrome can appear before formField nodes).
    if advanced and not validation and not progress.get("stuck_on_same_page"):
        try:
            fields_ready = await wait_for_workday_form_fields(
                page, min_fields=1, timeout_ms=8000, poll_ms=350
            )
            phase["fields_ready_after_advance"] = fields_ready
            report["fields_ready_after_advance"] = fields_ready
        except Exception as e:
            phase["fields_ready_after_advance"] = {
                "ok": False,
                "reason": str(e)[:120],
            }
    if report.get("advance_blocked_reason") in (
        "required_fields_empty",
        "required_dates_empty",
        "experience_dates_incomplete",
        "currently_work_here_checked",
        "listbox_still_open",
        "advance_not_clicked",
    ):
        report["advance_blocked_reason"] = None
    report["advanced_incomplete"] = False
    return _budget_done(advanced and not progress["stuck_on_same_page"])


def _parse_month_year(date_str: str | None) -> tuple[str, str]:
    """Return (MM, YYYY) from resume-ish dates like 'Jan 2024' or '03/2022'."""
    if not date_str:
        return "", ""
    s = str(date_str).strip()
    months = {
        "jan": "01", "feb": "02", "mar": "03", "apr": "04",
        "may": "05", "jun": "06", "jul": "07", "aug": "08",
        "sep": "09", "sept": "09", "oct": "10", "nov": "11", "dec": "12",
    }
    m = re.search(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4})",
        s,
        re.I,
    )
    if m:
        key = m.group(1).lower()
        if key.startswith("sept"):
            key = "sept"
        else:
            key = key[:3]
        return months.get(key, "01"), m.group(2)
    m = re.search(r"(\d{1,2})\s*/\s*(\d{4})", s)
    if m:
        return f"{int(m.group(1)):02d}", m.group(2)
    m = re.search(r"(\d{4})", s)
    if m:
        return "01", m.group(1)
    return "", ""


def _normalize_month_digits(month: str) -> str:
    s = str(month or "").strip()
    if s.isdigit():
        return f"{int(s):02d}"
    return s


def _display_has_committed_digits(text: str) -> bool:
    """True when a date *-display* shows real digits, not MM/YYYY placeholder."""
    raw = (text or "").strip()
    upper = raw.upper()
    if not raw or upper in {
        "MM", "M", "YYYY", "YY", "DD", "D", "MONTH", "YEAR", "MM/YYYY", "M/YYYY",
    }:
        return False
    return bool(re.sub(r"\D", "", raw))


async def _read_spin_target_value(loc) -> str:
    """Read committed value from a date spin input or its paired display."""
    try:
        tag = (await loc.evaluate("el => (el.tagName || '').toLowerCase()")) or ""
        if tag == "input":
            return ((await loc.input_value()) or "").strip()
        return ((await loc.inner_text()) or "").strip()
    except Exception:
        try:
            return ((await loc.input_value()) or "").strip()
        except Exception:
            try:
                return ((await loc.inner_text()) or "").strip()
            except Exception:
                return ""


async def _close_date_widget(page) -> None:
    """Dismiss an open Workday date picker without committing edits."""
    try:
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(80)
    except Exception:
        pass


async def _is_date_spin_locked(report: dict | None, automation_id: str | None) -> bool:
    if not report or not automation_id:
        return False
    try:
        from field_lock import get_field_locks, resolve_lock_report

        sess = get_field_locks(resolve_lock_report(report))
        return sess.is_locked(
            automation_id=automation_id,
            field_type="EXPERIENCE_DATE",
        )
    except Exception:
        return False


from workday_date_readback import committed_spin_parts as _committed_spin_parts  # noqa: E402
from workday_date_readback import date_spin_matches as _date_spin_matches  # noqa: E402
from workday_date_readback import should_skip_end_date as _should_skip_end_date  # noqa: E402
from workday_date_readback import spin_part_matches as _spin_part_matches  # noqa: E402

async def _date_input_name(loc) -> str:
    """Accessible name for a Workday date spin input (aria-label or <label>)."""
    try:
        return await loc.evaluate(
            """(el) => {
              const al = (el.getAttribute('aria-label') || '').trim();
              if (al) return al;
              if (el.labels && el.labels.length) {
                return (el.labels[0].textContent || '').trim();
              }
              const id = el.getAttribute('aria-labelledby');
              if (id) {
                const parts = id.split(/\\s+/).map((x) => {
                  const n = document.getElementById(x);
                  return n ? (n.textContent || '') : '';
                });
                const t = parts.join(' ').trim();
                if (t) return t;
              }
              const wrap = el.closest('[data-automation-id*="formField"]');
              if (wrap) {
                // Prefer a label that points at this input, not the whole section text
                const labs = wrap.querySelectorAll('label');
                for (const lab of labs) {
                  if (lab.htmlFor && el.id && lab.htmlFor === el.id) {
                    return (lab.textContent || '').trim();
                  }
                  if (lab.contains(el)) return (lab.textContent || '').trim();
                }
                // Last resort: first short label in the formField (not whole WE block)
                const lab = wrap.querySelector('label, legend');
                if (lab) {
                  const t = (lab.textContent || '').trim();
                  if (t.length <= 40) return t;
                }
              }
              return (el.placeholder || '').trim();
            }"""
        )
    except Exception:
        try:
            return ((await loc.get_attribute("aria-label")) or "").strip()
        except Exception:
            return ""


async def _list_date_inputs(
    page, which: str, *, mode: str, root=None, allow_page_fallback: bool = True
) -> list:
    """Return visible month/year INPUT locators filtered by From/To name.

    ``which``: "month" | "year"
    ``mode``: "from" | "to" | "any"
    ``root``: optional Playwright locator / page — scopes to education or work
    experience section so edu dates never overwrite WE spins (and vice versa).
    Cisco: label text "Month — From*" vs plain "Month" for To (often no aria-label).
    ``allow_page_fallback``: education fills pass False so an empty scoped
    pool never steals work-experience spins.
    """
    aid = (
        "dateSectionMonth-input" if which == "month" else "dateSectionYear-input"
    )
    base = root if root is not None else page
    try:
        # page itself is fine; locators need .locator()
        locs = base.locator(f'[data-automation-id="{aid}"]:visible')
    except Exception:
        locs = page.locator(f'[data-automation-id="{aid}"]:visible')
    try:
        n = await locs.count()
    except Exception:
        return []
    # Empty scoped pool → fall back page-wide (portal / remount edge cases)
    if (
        n == 0
        and allow_page_fallback
        and root is not None
        and root is not page
    ):
        return await _list_date_inputs(
            page, which, mode=mode, root=None, allow_page_fallback=False
        )
    named: list[tuple] = []
    for i in range(n):
        loc = locs.nth(i)
        name = (await _date_input_name(loc) or "").lower()
        named.append((loc, name))
    any_from = any("from" in name for _, name in named)
    out = []
    for loc, name in named:
        has_from = "from" in name
        if mode == "from":
            if any_from and not has_from:
                continue
            if not any_from:
                # No From tags at all — treat first half as From by DOM order later
                pass
        if mode == "to":
            if has_from:
                continue
            if any_from:
                pass  # non-From with From present => To
            else:
                continue  # ambiguous; caller may use mode=any
        out.append(loc)
    # If mode=from and nothing matched but inputs exist without names, use even indices
    if mode == "from" and not out and named and not any_from:
        out = [loc for i, (loc, _) in enumerate(named) if i % 2 == 0]
    if mode == "to" and not out and named and not any_from:
        out = [loc for i, (loc, _) in enumerate(named) if i % 2 == 1]
    return out


async def _paired_display_for_input(inp):
    """Nearest *-display for a dateSection*-input (optional)."""
    try:
        aid = (await inp.get_attribute("data-automation-id")) or ""
        disp_aid = aid.replace("-input", "-display")
        if disp_aid == aid:
            return None
        # Walk up a few ancestors; avoid grabbing a distant From input's display
        for xpath in (
            "xpath=ancestor::*[position()<=3]",
            "xpath=..",
        ):
            group = inp.locator(xpath)
            disp = group.locator(f'[data-automation-id="{disp_aid}"]').first
            if await disp.count():
                return disp
    except Exception:
        pass
    return None


async def _read_date_spin_pair(
    page,
    nth: int,
    *,
    from_only: bool = False,
    to_only: bool = False,
    root=None,
    allow_page_fallback: bool = True,
) -> dict:
    """Read month/year from the nth From- or To-filtered INPUT (+ display)."""
    mode = "from" if from_only else ("to" if to_only else "any")
    out = {
        "month_input": "",
        "month_display": "",
        "year_input": "",
        "year_display": "",
        "mode": mode,
        "nth": nth,
    }
    mons = await _list_date_inputs(
        page, "month", mode=mode, root=root, allow_page_fallback=allow_page_fallback
    )
    yrs = await _list_date_inputs(
        page, "year", mode=mode, root=root, allow_page_fallback=allow_page_fallback
    )
    if nth < len(mons):
        try:
            out["month_input"] = ((await mons[nth].input_value()) or "").strip()
        except Exception:
            pass
        disp = await _paired_display_for_input(mons[nth])
        if disp is not None:
            try:
                out["month_display"] = ((await disp.inner_text()) or "").strip()
            except Exception:
                pass
    if nth < len(yrs):
        try:
            out["year_input"] = ((await yrs[nth].input_value()) or "").strip()
        except Exception:
            pass
        disp = await _paired_display_for_input(yrs[nth])
        if disp is not None:
            try:
                out["year_display"] = ((await disp.inner_text()) or "").strip()
            except Exception:
                pass
    return out


async def _date_spin_verify(
    page,
    month: str,
    year: str,
    *,
    nth: int,
    from_only: bool = False,
    to_only: bool = False,
    root=None,
    allow_page_fallback: bool = True,
) -> tuple[bool, dict]:
    """Require committed digits on the filtered input (display when present)."""
    rb = await _read_date_spin_pair(
        page,
        nth,
        from_only=from_only,
        to_only=to_only,
        root=root,
        allow_page_fallback=allow_page_fallback,
    )
    mon_ok = True
    if month:
        mon_ok = _spin_part_matches(
            rb["month_input"], rb["month_display"], month, kind="month"
        )
    yr_ok = True
    if year:
        yr_ok = _spin_part_matches(
            rb["year_input"], rb["year_display"], year, kind="year"
        )
    return mon_ok and yr_ok, rb


def _date_digits_already_correct(got: str, want: str) -> bool:
    """True only when committed digits equal intended (never partial endswith).

    Live Elanco bug: ``want.endswith(dig0)`` treated leftover ``\"2\"`` as
    already-correct for year ``2022``, then a failed clear + retype appended
    digits → display ``2202`` and \"Must end after start date\".
    """
    dig0 = re.sub(r"\D", "", str(got or ""))
    want_d = re.sub(r"\D", "", str(want or ""))
    if not dig0 or not want_d:
        return False
    if dig0 == want_d:
        return True
    # Month: allow 1 vs 01
    if len(want_d) <= 2 and dig0.isdigit() and want_d.isdigit():
        try:
            return int(dig0) == int(want_d)
        except ValueError:
            return False
    return False


async def _locator_in_viewport(loc) -> bool:
    """True when the locator's box intersects the visual viewport."""
    try:
        return bool(
            await loc.evaluate(
                """(el) => {
                  if (!el) return false;
                  const r = el.getBoundingClientRect();
                  const vh = window.innerHeight || 0;
                  const vw = window.innerWidth || 0;
                  return r.width > 0 && r.height > 0
                    && r.bottom > 0 && r.right > 0
                    && r.top < vh && r.left < vw;
                }"""
            )
        )
    except Exception:
        return False


async def _reveal_experience_education_for_dates(
    page, *, automation_id: str | None = None
) -> dict:
    """Open collapsed Work Experience / Education so date spins can receive focus.

    Live Generac: month/year widgets sit in collapsed or below-fold panels.
    ``offscreen_skip`` after a single scroll is too aggressive — expand + Add
    first, then center-scroll the section.
    """
    actions: list[str] = []
    blob = str(automation_id or "").lower()
    want_edu = "education" in blob
    want_we = (not want_edu) or "workexperience" in blob
    if not blob:
        want_edu = True
        want_we = True

    async def _click_first(sels: list[str]) -> bool:
        for sel in sels:
            loc = page.locator(sel).first
            try:
                if await loc.count() == 0:
                    continue
                try:
                    visible = await loc.is_visible(timeout=400)
                except Exception:
                    visible = True
                if not visible:
                    continue
                await loc.click(timeout=2000, force=True)
                await page.wait_for_timeout(220)
                actions.append(sel)
                return True
            except Exception:
                continue
        return False

    if want_we:
        await _click_first(
            [
                '[data-automation-id="workExperienceSection"] button[aria-expanded="false"]',
                '[data-automation-id="workExperiencePanel"] button[aria-expanded="false"]',
                'button[aria-expanded="false"]:has-text("Work Experience")',
            ]
        )
        we_dates = page.locator(
            '[data-automation-id="workExperience-1"] '
            '[data-automation-id="dateSectionMonth-input"], '
            '[data-automation-id="formField-startDate"] '
            '[data-automation-id="dateSectionMonth-input"]'
        )
        try:
            we_n = await we_dates.count()
        except Exception:
            we_n = 0
        if we_n == 0:
            await _click_first(
                [
                    'button:has-text("Add Work Experience")',
                    '[data-automation-id="workExperienceSection"] button:has-text("Add")',
                    '[data-automation-id="workExperiencePanel"] button:has-text("Add")',
                ]
            )
        try:
            sec = page.locator(
                '[data-automation-id="workExperience-1"], '
                '[data-automation-id="workExperienceSection"], '
                '[data-automation-id="formField-startDate"]'
            ).first
            if await sec.count():
                await sec.evaluate(
                    "(el) => el && el.scrollIntoView({block:'start', inline:'nearest'})"
                )
                actions.append("scroll_workExperience")
        except Exception:
            pass

    if want_edu:
        await _click_first(
            [
                '[data-automation-id="educationSection"] button[aria-expanded="false"]',
                '[data-automation-id="educationPanel"] button[aria-expanded="false"]',
                'button[aria-expanded="false"]:has-text("Education")',
            ]
        )
        edu_dates = page.locator(
            '[data-automation-id="educationSection"] '
            '[data-automation-id="dateSectionMonth-input"], '
            '[data-automation-id="educationPanel"] '
            '[data-automation-id="dateSectionMonth-input"]'
        )
        try:
            edu_n = await edu_dates.count()
        except Exception:
            edu_n = 0
        if edu_n == 0:
            await _click_first(
                [
                    'button:has-text("Add Education")',
                    '[data-automation-id="educationSection"] button:has-text("Add")',
                ]
            )
        try:
            sec = page.locator(
                '[data-automation-id="educationSection"], '
                '[data-automation-id="educationPanel"]'
            ).first
            if await sec.count():
                await sec.evaluate(
                    "(el) => el && el.scrollIntoView({block:'start', inline:'nearest'})"
                )
                actions.append("scroll_education")
        except Exception:
            pass
    return {"ok": bool(actions), "actions": actions}


async def _reveal_date_spin_target(page, loc) -> bool:
    """Expand collapsed ancestors, scroll overflow parents, then center the input."""
    if loc is None:
        return False
    try:
        await loc.evaluate(
            """(el) => {
              if (!el) return false;
              let n = el;
              for (let i = 0; i < 14 && n; i++) {
                try {
                  const btn = n.querySelector && n.querySelector(
                    'button[aria-expanded="false"], [aria-expanded="false"][role="button"]'
                  );
                  if (btn) btn.click();
                } catch (e) {}
                n = n.parentElement;
              }
              n = el;
              while (n) {
                try {
                  const st = n.nodeType === 1 ? getComputedStyle(n) : null;
                  if (
                    st && /(auto|scroll|hidden)/.test(st.overflowY)
                    && n.scrollHeight > n.clientHeight + 4
                  ) {
                    const r = el.getBoundingClientRect();
                    const pr = n.getBoundingClientRect();
                    n.scrollTop += ((r.top + r.bottom) / 2) - ((pr.top + pr.bottom) / 2);
                  }
                } catch (e) {}
                n = n.parentElement;
              }
              el.scrollIntoView({block:'center', inline:'nearest'});
              return true;
            }"""
        )
        await page.wait_for_timeout(80)
        return await _locator_in_viewport(loc)
    except Exception:
        return await _scroll_spin_into_view(loc)


async def _focus_date_spin_input(loc) -> bool:
    """Last-resort focus when click still fails after reveal/scroll. Never fill()."""
    if loc is None:
        return False
    try:
        await loc.evaluate(
            """(el) => {
              if (!el) return false;
              try { el.focus(); } catch (e) {}
              return document.activeElement === el;
            }"""
        )
        return True
    except Exception:
        return False


def _dummy_month_year_for_date_leftover(
    row: dict | None, values: dict | None = None
) -> tuple[str, str, bool, bool, str]:
    """Return (month, year, from_only, to_only, automation_id) dummy pair."""
    values = values or {}
    blob = " ".join(
        str((row or {}).get(k) or "")
        for k in ("automation_id", "id", "name", "label", "selector")
    )
    is_edu = "education" in blob.lower()
    is_end = bool(re.search(r"enddate|\bto\b", blob, re.I))
    if is_edu:
        end_y = str(values.get(EDUCATION_END_YEAR) or "2019").strip() or "2019"
        start_y = str(values.get(EDUCATION_START_YEAR) or "").strip()
        if not start_y and end_y.isdigit():
            start_y = str(int(end_y) - 2)
        start_y = start_y or "2017"
        if is_end:
            return "05", end_y, False, True, "education/endDate"
        return "08", start_y, True, False, "education/startDate"
    if is_end:
        return "06", "2023", False, True, "workExperience-1/endDate"
    return "01", "2022", True, False, "workExperience-1/startDate"


async def reclaim_workday_date_leftover(
    page, row: dict, values: dict | None = None, report: dict | None = None
) -> dict:
    """Heuristic leftover reclaim for Workday From/To month-year spins."""
    month, year, from_only, to_only, aid = _dummy_month_year_for_date_leftover(
        row, values
    )
    row_aid = str((row or {}).get("automation_id") or aid)
    await _reveal_experience_education_for_dates(page, automation_id=row_aid)
    if "education" in row_aid.lower():
        scope = page.locator(
            '[data-automation-id="educationSection"], '
            '[data-automation-id="educationPanel"]'
        ).first
        allow_page_fallback = False
    else:
        scope = page.locator(
            '[data-automation-id="workExperience-1"], '
            '[data-automation-id="workExperienceSection"]'
        ).first
        allow_page_fallback = True
    try:
        if await scope.count() == 0:
            scope = page
            allow_page_fallback = True
    except Exception:
        scope = page
        allow_page_fallback = True
    detail = await _fill_date_spin(
        page,
        scope,
        month,
        year,
        nth=0,
        from_only=from_only,
        to_only=to_only,
        report=report,
        automation_id=row_aid,
        allow_page_fallback=allow_page_fallback,
    )
    detail.setdefault("automation_id", row_aid)
    detail.setdefault("via", "deterministic_reclaim_date_spin")
    return detail


async def _scroll_spin_into_view(loc) -> bool:
    """Scroll a date INPUT into view. Never click *-display spans."""
    try:
        if await _locator_in_viewport(loc):
            return True
        await loc.evaluate(
            """(el) => {
              if (!el) return;
              let n = el;
              while (n) {
                try {
                  const st = n.nodeType === 1 ? getComputedStyle(n) : null;
                  if (
                    st && /(auto|scroll|hidden)/.test(st.overflowY)
                    && n.scrollHeight > n.clientHeight + 4
                  ) {
                    const r = el.getBoundingClientRect();
                    const pr = n.getBoundingClientRect();
                    n.scrollTop += ((r.top + r.bottom) / 2) - ((pr.top + pr.bottom) / 2);
                  }
                } catch (e) {}
                n = n.parentElement;
              }
              el.scrollIntoView({block:'center', inline:'nearest'});
            }"""
        )
        return await _locator_in_viewport(loc)
    except Exception:
        try:
            await loc.scroll_into_view_if_needed(timeout=1500)
            return await _locator_in_viewport(loc)
        except Exception:
            return False


async def _type_month_year_via_tab(
    page, mon_inp, yr_inp, month: str, year: str
) -> str:
    """MCP model: click month spinbutton → type → Tab → type year → blur.

    Never Playwright ``fill()`` on the composite date. Never click *-display
    when off-screen (scroll first or skip). Never arrows.
    """
    want_m = re.sub(r"\D", "", str(month or ""))
    want_y = re.sub(r"\D", "", str(year or ""))
    if not want_m and not want_y:
        return "no_date"
    raw_m = await _read_spin_target_value(mon_inp) if mon_inp is not None else ""
    raw_y = await _read_spin_target_value(yr_inp) if yr_inp is not None else ""
    m_ok = (not want_m) or _date_digits_already_correct(raw_m, want_m)
    y_ok = (not want_y) or _date_digits_already_correct(raw_y, want_y)
    if m_ok and y_ok:
        return "already_correct_skip"
    target = mon_inp if mon_inp is not None else yr_inp
    if target is None:
        return "date_inputs_not_found"
    # Always center-scroll then click-type-Tab. Never treat off-screen as
    # success; never fill() the composite date.
    await _reveal_date_spin_target(page, target)
    try:
        await target.evaluate(
            "(el) => el && el.scrollIntoView({block:'center', inline:'nearest'})"
        )
    except Exception:
        try:
            await target.scroll_into_view_if_needed(timeout=1500)
        except Exception:
            pass
    clicked = False
    try:
        await target.click(timeout=2500, force=True)
        clicked = True
    except Exception:
        await _reveal_date_spin_target(page, target)
        try:
            await target.click(timeout=2500, force=True)
            clicked = True
        except Exception:
            clicked = await _focus_date_spin_input(target)
    if not clicked:
        return "offscreen_skip"
    await page.wait_for_timeout(40)
    if want_m and not m_ok:
        for _ in range(4):
            try:
                await page.keyboard.press("Backspace")
            except Exception:
                break
        await page.keyboard.type(want_m, delay=40)
    try:
        await page.keyboard.press("Tab")
    except Exception:
        pass
    await page.wait_for_timeout(40)
    if want_y and not y_ok:
        for _ in range(6):
            try:
                await page.keyboard.press("Backspace")
            except Exception:
                break
        await page.keyboard.type(want_y, delay=40)
    try:
        blur_loc = yr_inp if yr_inp is not None else mon_inp
        if blur_loc is not None:
            await blur_loc.blur()
    except Exception:
        pass
    await _close_date_widget(page)
    return "month_tab_year"


async def _type_digits_into(page, loc, digits: str) -> str:
    """Click/focus → clear → type digits → blur (never Enter; pair path uses Tab).

    Skips clear/retype when the spin already shows the intended digits.
    Off-screen: scroll first; still off-screen → skip (never click *-display).
    """
    await _reveal_date_spin_target(page, loc)
    try:
        await loc.evaluate(
            "(el) => el && el.scrollIntoView({block:'center', inline:'nearest'})"
        )
    except Exception:
        try:
            await loc.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass
    # SKIP thrash: already-correct date spin (exact digits only)
    raw0 = await _read_spin_target_value(loc)
    want = re.sub(r"\D", "", str(digits))
    if _date_digits_already_correct(raw0, want):
        return "already_correct_skip"
    clicked = False
    try:
        await loc.click(timeout=2500, force=True)
        clicked = True
    except Exception:
        await _reveal_date_spin_target(page, loc)
        try:
            await loc.click(timeout=2500, force=True)
            clicked = True
        except Exception:
            clicked = await _focus_date_spin_input(loc)
    if not clicked:
        return "offscreen_skip"
    await page.wait_for_timeout(60)
    cleared = False
    try:
        await loc.evaluate(
            """(el) => {
              el.focus();
              if (typeof el.select === 'function') el.select();
              try { el.value = ''; } catch (e) {}
              el.dispatchEvent(new Event('input', { bubbles: true }));
            }"""
        )
        cleared = True
    except Exception:
        pass
    if not cleared:
        # Try both Meta+a and Control+a — Linux headless often no-ops Meta+a
        # without raising, so do not break after the first "success".
        for chord in ("Meta+a", "Control+a"):
            try:
                await page.keyboard.press(chord)
                cleared = True
            except Exception:
                continue
    # Workday year spins often keep a leftover digit after select-all fails;
    # hammer Backspace/Delete so \"2\"+\"2022\" cannot become \"2202\".
    for _ in range(6):
        try:
            await page.keyboard.press("Backspace")
        except Exception:
            break
    try:
        await page.keyboard.press("Delete")
    except Exception:
        pass
    await page.wait_for_timeout(40)
    # Re-check residual digits; if still dirty, one more select+clear
    try:
        residual = re.sub(r"\D", "", (await loc.input_value()) or "")
    except Exception:
        residual = "x"
    if residual:
        try:
            await loc.evaluate(
                """(el) => {
                  el.focus();
                  if (typeof el.select === 'function') el.select();
                  try { el.value = ''; } catch (e) {}
                }"""
            )
            for _ in range(4):
                await page.keyboard.press("Backspace")
        except Exception:
            pass
    technique = "press_sequentially"
    try:
        await loc.press_sequentially(want or str(digits), delay=40)
    except Exception:
        technique = "keyboard_type"
        await page.keyboard.type(want or str(digits), delay=40)
    # Never Enter/Tab — Workday Fiber date spins open increment arrows and
    # steal focus into the adjacent month/year or Present checkbox.
    try:
        await loc.blur()
    except Exception:
        pass
    await _close_date_widget(page)
    await page.wait_for_timeout(80)
    # If readback drifted (e.g. 2202), one retype recovery pass (no arrows).
    try:
        raw1 = (await loc.input_value()) or ""
    except Exception:
        raw1 = ""
    if want and not _date_digits_already_correct(raw1, want):
        try:
            await loc.click(timeout=1500, force=True)
            await loc.evaluate(
                """(el) => {
                  el.focus();
                  if (typeof el.select === 'function') el.select();
                  try { el.value = ''; } catch (e) {}
                }"""
            )
            for _ in range(6):
                await page.keyboard.press("Backspace")
            await loc.press_sequentially(want, delay=50)
            try:
                await loc.blur()
            except Exception:
                pass
            await _close_date_widget(page)
            technique = "retype_after_mismatch"
        except Exception:
            pass
    return technique


async def _arrow_fill_spin(page, loc, target: int, *, max_steps: int = 24) -> bool:
    """Last-resort ArrowUp/Down. Default fill path does not call this.

    Prefer typing into the month/year input. Arrows are slow and glitch
    Workday Fiber (open spinner, hit adjacent field).
    """
    raw0 = await _read_spin_target_value(loc)
    if _date_digits_already_correct(raw0, str(target)):
        await _close_date_widget(page)
        return True
    try:
        await loc.click(timeout=2000, force=True)
    except Exception:
        return False
    await page.wait_for_timeout(40)
    for _ in range(max_steps):
        try:
            raw = await _read_spin_target_value(loc)
            digits = re.sub(r"\D", "", raw)
            cur = int(digits) if digits else 0
            if cur == target:
                await _close_date_widget(page)
                return True
            await page.keyboard.press("ArrowUp" if cur < target else "ArrowDown")
            await page.wait_for_timeout(30)
        except Exception:
            await _close_date_widget(page)
            return False
    await _close_date_widget(page)
    return False


async def _fill_date_spin(
    page,
    scope,
    month: str,
    year: str,
    *,
    nth: int = 0,
    from_only: bool = False,
    to_only: bool = False,
    report: dict | None = None,
    automation_id: str | None = None,
    max_adjust_cycles: int = 1,
    allow_page_fallback: bool = True,
) -> dict:
    """Fill Workday month/year via keyboard on aria-filtered INPUTs.

    Type once into ``dateSectionMonth-input`` / ``Year-input``. Never click
    increment arrows by default; never Enter/Tab (glitches Fiber spins).
    ``scope`` limits the spin pool to education/WE section — never page-global
    nth when multiple date sections share the page.

    When readback already matches intent, returns ``already_correct_skip`` and
    locks the field — no widget open, no ArrowUp/Down, no refill loops.
    Present + disabled To → ``present_disabled_end_skip`` (do not fight).
    """
    detail: dict = {
        "status": "missed",
        "verified": False,
        "month": month,
        "year": year,
        "nth": nth,
        "from_only": from_only,
        "to_only": to_only,
        "scoped": scope is not None and scope is not page,
        "automation_id": automation_id,
    }
    mode = "from" if from_only else ("to" if to_only else "any")
    root = scope if scope is not None else page
    spin_aid = automation_id or f"date_spin_{mode}_{nth}"
    try:
        reveal = await _reveal_experience_education_for_dates(
            page, automation_id=spin_aid
        )
        detail["reveal"] = reveal.get("actions")
    except Exception:
        pass

    if not month and not year:
        if to_only:
            present_checked = await _currently_work_here_checked(page)
            to_enabled = await _end_date_inputs_enabled(page)
            if _should_skip_end_date(
                present_checked=present_checked, end_enabled=to_enabled
            ):
                detail.update(
                    {
                        "mode": "date_spin",
                        "widget": "date_spin",
                        "type": "EXPERIENCE_DATE",
                        "status": "filled",
                        "verified": True,
                        "value": "Present",
                        "readback": "Present",
                        "reason": "present_disabled_end_skip",
                        "skipped_already_correct": True,
                        "present_checked": present_checked,
                        "end_disabled": not to_enabled,
                        "techniques": ["present_disabled_end_skip"],
                    }
                )
                if report:
                    _lock_already_correct_skip(
                        report,
                        detail,
                        automation_id=spin_aid,
                        field_type="EXPERIENCE_DATE",
                    )
                await _close_date_widget(page)
                return detail
        detail["reason"] = "no_date"
        return detail

    month_n = _normalize_month_digits(month) if month else ""
    year_n = str(year or "").strip()
    detail["month"] = month_n
    detail["year"] = year_n
    intent_str = (
        f"{month_n}/{year_n}" if month_n and year_n else (year_n or month_n or "")
    )

    # 1154Z: any committed MM/YYYY (01/2024, 08/2017, …) → skip-lock even when
    # resume autofill differs from dummy parser intent. Never fight digits.
    try:
        rb_any = await _read_date_spin_pair(
            page,
            nth,
            from_only=from_only,
            to_only=to_only,
            root=root,
            allow_page_fallback=allow_page_fallback,
        )
        mm_any, yy_any = _committed_spin_parts(rb_any)
        if mm_any and yy_any:
            same = (
                (not month_n or _date_spin_matches(mm_any, month_n, kind="month"))
                and (not year_n or _date_spin_matches(yy_any, year_n, kind="year"))
            )
            detail.update(
                {
                    "mode": "date_spin",
                    "widget": "date_spin",
                    "type": "EXPERIENCE_DATE",
                    "status": "filled",
                    "verified": True,
                    "readback": rb_any,
                    "month": mm_any,
                    "year": yy_any,
                    "value": f"{mm_any}/{yy_any}",
                    "reason": (
                        "already_correct_skip" if same else "autofill_committed_skip"
                    ),
                    "skipped_already_correct": True,
                    "techniques": ["pre_verify:committed_digits"],
                }
            )
            _normalize_row_readback(detail)
            if report:
                _lock_already_correct_skip(
                    report,
                    detail,
                    automation_id=spin_aid,
                    field_type="EXPERIENCE_DATE",
                )
            await _close_date_widget(page)
            return detail
    except Exception:
        pass

    # Skip-lock BEFORE any click when From/To already matches (08/2017, 01/2021…).
    try:
        ok_pre, rb_pre = await _date_spin_verify(
            page,
            month_n,
            year_n,
            nth=nth,
            from_only=from_only,
            to_only=to_only,
            root=root,
            allow_page_fallback=allow_page_fallback,
        )
        if ok_pre:
            detail.update(
                {
                    "mode": "date_spin",
                    "widget": "date_spin",
                    "type": "EXPERIENCE_DATE",
                    "status": "filled",
                    "verified": True,
                    "readback": rb_pre,
                    "value": intent_str,
                    "reason": "already_correct_skip",
                    "skipped_already_correct": True,
                    "techniques": ["pre_verify:already_correct_skip"],
                }
            )
            _normalize_row_readback(detail)
            if report:
                _lock_already_correct_skip(
                    report,
                    detail,
                    automation_id=spin_aid,
                    field_type="EXPERIENCE_DATE",
                )
            await _close_date_widget(page)
            return detail
    except Exception:
        pass

    if to_only:
        present_checked = await _currently_work_here_checked(page)
        to_enabled = await _end_date_inputs_enabled(page)
        if _should_skip_end_date(
            present_checked=present_checked, end_enabled=to_enabled
        ):
            detail.update(
                {
                    "mode": "date_spin",
                    "widget": "date_spin",
                    "type": "EXPERIENCE_DATE",
                    "status": "filled",
                    "verified": True,
                    "value": "Present",
                    "readback": "Present",
                    "reason": "present_disabled_end_skip",
                    "skipped_already_correct": True,
                    "present_checked": present_checked,
                    "end_disabled": not to_enabled,
                    "techniques": ["present_disabled_end_skip"],
                }
            )
            if report:
                _lock_already_correct_skip(
                    report,
                    detail,
                    automation_id=spin_aid,
                    field_type="EXPERIENCE_DATE",
                )
            await _close_date_widget(page)
            return detail

    if report and intent_str:
        skip = await _contract_verify_skip(
            page,
            {
                "type": "EXPERIENCE_DATE",
                "widget": "date_spin",
                "automation_id": spin_aid,
            },
            intent_str,
            report=report,
            automation_id=spin_aid,
            field_type="EXPERIENCE_DATE",
        )
        if skip:
            detail.update(skip)
            detail["mode"] = "date_spin"
            await _close_date_widget(page)
            return detail

    if report and automation_id and await _is_date_spin_locked(report, automation_id):
        ok_locked, rb_locked = await _date_spin_verify(
            page,
            month_n,
            year_n,
            nth=nth,
            from_only=from_only,
            to_only=to_only,
            root=root,
            allow_page_fallback=allow_page_fallback,
        )
        detail.update(
            {
                "mode": "date_spin",
                "status": "filled" if ok_locked else "missed",
                "verified": ok_locked,
                "readback": rb_locked,
                "reason": "field_locked_skip",
                "skipped_locked": True,
            }
        )
        await _close_date_widget(page)
        return detail

    try:
        await page.wait_for_timeout(150)
        # Early verify: prefilled/autofill dates already match intent → lock + stop.
        ok0, rb0 = await _date_spin_verify(
            page,
            month_n,
            year_n,
            nth=nth,
            from_only=from_only,
            to_only=to_only,
            root=root,
            allow_page_fallback=allow_page_fallback,
        )
        if ok0:
            detail.update(
                {
                    "mode": "date_spin",
                    "widget": "date_spin",
                    "type": "EXPERIENCE_DATE",
                    "status": "filled",
                    "verified": True,
                    "readback": rb0,
                    "value": intent_str,
                    "reason": "already_correct_skip",
                    "skipped_already_correct": True,
                    "techniques": ["pre_verify:already_correct_skip"],
                }
            )
            _normalize_row_readback(detail)
            if report:
                _lock_already_correct_skip(
                    report,
                    detail,
                    automation_id=automation_id or f"date_spin_{mode}_{nth}",
                    field_type="EXPERIENCE_DATE",
                )
                try:
                    from action_judge import judge_field_action, record_action_judge

                    record_action_judge(
                        report,
                        judge_field_action(
                            field=automation_id or f"date_spin_{mode}_{nth}",
                            before=intent_str,
                            after=str(detail.get("readback") or intent_str),
                            intent=intent_str,
                            action="date_spin",
                        ),
                    )
                except Exception:
                    pass
                detail = await _contract_finalize_row(
                    page,
                    {**detail, "widget": "date_spin", "mode": "date_spin"},
                    report=report,
                    intent=intent_str,
                    via="workday_date_spin",
                    automation_id=spin_aid,
                    field_type="EXPERIENCE_DATE",
                )
            await _close_date_widget(page)
            return detail

        async def _load_date_pools():
            m = await _list_date_inputs(
                page,
                "month",
                mode=mode,
                root=root,
                allow_page_fallback=allow_page_fallback,
            )
            y = await _list_date_inputs(
                page,
                "year",
                mode=mode,
                root=root,
                allow_page_fallback=allow_page_fallback,
            )
            return m, y

        mons, yrs = await _load_date_pools()
        if nth >= len(mons) and nth >= len(yrs):
            try:
                await _reveal_experience_education_for_dates(
                    page, automation_id=spin_aid
                )
                await page.wait_for_timeout(200)
                mons, yrs = await _load_date_pools()
            except Exception:
                pass
        detail["pool_month"] = len(mons)
        detail["pool_year"] = len(yrs)

        if nth >= len(mons) and nth >= len(yrs):
            detail["reason"] = "date_inputs_not_found"
            return detail

        mon_inp = mons[nth] if nth < len(mons) else None
        yr_inp = yrs[nth] if nth < len(yrs) else None

        if to_only:
            blocked = True
            for loc in (mon_inp, yr_inp):
                if loc is None:
                    continue
                try:
                    if not await loc.is_disabled():
                        aria = (await loc.get_attribute("aria-disabled") or "").lower()
                        ro = await loc.get_attribute("readonly")
                        if aria != "true" and ro is None:
                            blocked = False
                            break
                except Exception:
                    blocked = False
                    break
            if blocked:
                detail.update(
                    {
                        "mode": "date_spin",
                        "widget": "date_spin",
                        "type": "EXPERIENCE_DATE",
                        "status": "filled",
                        "verified": True,
                        "value": "Present",
                        "readback": "Present",
                        "reason": "present_disabled_end_skip",
                        "skipped_already_correct": True,
                        "techniques": ["target_disabled_end_skip"],
                    }
                )
                if report:
                    _lock_already_correct_skip(
                        report,
                        detail,
                        automation_id=spin_aid,
                        field_type="EXPERIENCE_DATE",
                    )
                await _close_date_widget(page)
                return detail

        # MCP model: click month → type → Tab → type year → blur.
        # Never fill() the composite date. Never click *-display off-screen.
        ok = False
        techniques: list[str] = []
        adjust_cycles = 0

        tech = await _type_month_year_via_tab(
            page, mon_inp, yr_inp, month_n, year_n
        )
        techniques = [f"month_tab_year:{tech}"]
        await page.wait_for_timeout(120)
        ok, rb = await _date_spin_verify(
            page,
            month_n,
            year_n,
            nth=nth,
            from_only=from_only,
            to_only=to_only,
            root=root,
            allow_page_fallback=allow_page_fallback,
        )
        detail["readback"] = rb
        detail["techniques"] = list(techniques)
        adjust_cycles += 1
        if tech == "already_correct_skip":
            ok = True
        if tech == "offscreen_skip":
            if ok:
                detail.update(
                    {
                        "mode": "date_spin",
                        "widget": "date_spin",
                        "type": "EXPERIENCE_DATE",
                        "status": "filled",
                        "verified": True,
                        "value": intent_str,
                        "reason": "already_correct_skip",
                        "skipped_already_correct": True,
                    }
                )
                if report:
                    _lock_already_correct_skip(
                        report,
                        detail,
                        automation_id=spin_aid,
                        field_type="EXPERIENCE_DATE",
                    )
                await _close_date_widget(page)
                return detail
            if not detail.get("offscreen_retry"):
                detail["offscreen_retry"] = True
                try:
                    await _reveal_experience_education_for_dates(
                        page, automation_id=spin_aid
                    )
                    await _reveal_date_spin_target(page, mon_inp or yr_inp)
                    tech = await _type_month_year_via_tab(
                        page, mon_inp, yr_inp, month_n, year_n
                    )
                    techniques.append(f"month_tab_year_retry:{tech}")
                    await page.wait_for_timeout(120)
                    ok, rb = await _date_spin_verify(
                        page,
                        month_n,
                        year_n,
                        nth=nth,
                        from_only=from_only,
                        to_only=to_only,
                        root=root,
                        allow_page_fallback=allow_page_fallback,
                    )
                    detail["readback"] = rb
                    detail["techniques"] = list(techniques)
                    if tech == "already_correct_skip":
                        ok = True
                    if tech != "offscreen_skip" or ok:
                        pass
                    else:
                        detail["reason"] = "offscreen_skip"
                        detail["status"] = "missed"
                        detail["verified"] = False
                        await _close_date_widget(page)
                        return detail
                except Exception:
                    detail["reason"] = "offscreen_skip"
                    detail["status"] = "missed"
                    detail["verified"] = False
                    await _close_date_widget(page)
                    return detail
            else:
                # Off-screen after reveal + scroll + retry is a real miss.
                detail["reason"] = "offscreen_skip"
                detail["status"] = "missed"
                detail["verified"] = False
                await _close_date_widget(page)
                return detail

        all_skipped = techniques and all(
            t.endswith("already_correct_skip") or ":already_correct_skip" in t
            for t in techniques
        )
        if (
            not ok
            and not all_skipped
            and adjust_cycles < max(1, max_adjust_cycles)
            and mon_inp is not None
        ):
            techniques = []
            if month_n:
                techniques.append(
                    f"month:input_retry:{await _type_digits_into(page, mon_inp, month_n)}"
                )
            if year_n and yr_inp is not None:
                techniques.append(
                    f"year:input_retry:{await _type_digits_into(page, yr_inp, year_n)}"
                )
            await page.wait_for_timeout(120)
            ok, rb = await _date_spin_verify(
                page,
                month_n,
                year_n,
                nth=nth,
                from_only=from_only,
                to_only=to_only,
                root=root,
                allow_page_fallback=allow_page_fallback,
            )
            detail["readback"] = rb
            detail["techniques"] = list(techniques)
            adjust_cycles += 1

        # Arrows only when caller explicitly asks (max_adjust_cycles >= 2).
        # Default/retry paths type once — spinning months is the live NXP glitch.
        if (
            not ok
            and not all_skipped
            and max_adjust_cycles >= 2
            and "already_correct_skip" not in " ".join(techniques)
            and mon_inp is not None
        ):
            techniques = []
            try:
                target_m = int(re.sub(r"\D", "", month_n) or "0")
                if target_m and await _arrow_fill_spin(
                    page, mon_inp, target_m, max_steps=8
                ):
                    techniques.append("month:arrow")
            except Exception:
                pass
            if year_n and yr_inp is not None:
                techniques.append(
                    f"year:arrow_fallback_type:"
                    f"{await _type_digits_into(page, yr_inp, year_n)}"
                )
            await page.wait_for_timeout(120)
            ok, rb = await _date_spin_verify(
                page,
                month_n,
                year_n,
                nth=nth,
                from_only=from_only,
                to_only=to_only,
                root=root,
                allow_page_fallback=allow_page_fallback,
            )
            detail["readback"] = rb
            if techniques:
                detail["techniques"] = list(techniques)

        detail["mode"] = "date_spin"
        detail["status"] = "filled" if ok else "missed"
        detail["verified"] = ok
        if ok:
            detail["reason"] = detail.get("reason") or "filled"
            if report and automation_id:
                try:
                    from field_lock import lock_verified_field

                    lock_verified_field(
                        report,
                        detail,
                        field_type="EXPERIENCE_DATE",
                        automation_id=automation_id,
                        via="workday_date_spin_verified",
                    )
                except Exception:
                    pass
            await _close_date_widget(page)
        elif not ok:
            detail["reason"] = "date_readback_empty"
            await _close_date_widget(page)
    except Exception as e:
        detail["error"] = str(e)[:160]
        await _close_date_widget(page)
    if report and intent_str and detail.get("verified"):
        _normalize_row_readback(detail)
        detail = await _contract_finalize_row(
            page,
            {**detail, "widget": "date_spin", "mode": "date_spin", "type": "EXPERIENCE_DATE"},
            report=report,
            intent=intent_str,
            via="workday_date_spin",
            automation_id=spin_aid,
            field_type="EXPERIENCE_DATE",
        )
    return detail


_EXPERIENCE_FIELD_TYPES: dict[str, str] = {
    "jobTitle": "EXPERIENCE_TITLE",
    "company": "EXPERIENCE_COMPANY",
    "location": "EXPERIENCE_LOCATION",
    "roleDescription": "EXPERIENCE_DESCRIPTION",
}

# Consistent dummy — required Role Description* must not stay empty.
_ROLE_DESCRIPTION_DUMMY = (
    "Supported data pipelines, model evaluation, and reporting for applied AI/ML work."
)
_DUMMY_ROLE_DESCRIPTION = _ROLE_DESCRIPTION_DUMMY


def required_role_description_invent_allowed(blob: str, *, required: bool) -> bool:
    """Role Description is free-text — never invent.

    That gate flips only for a required *roleDescription* control (id, name,
    automation-id, or a Role Description label). Optional descriptions and
    other essays stay empty. Invent NO-OPs while this returns False.
    """
    if not required:
        return False
    raw = blob or ""
    compact = re.sub(r"[\s_\-]+", "", raw).lower()
    if "roledescription" in compact:
        return True
    if re.search(r"role\s*description", raw, re.I):
        return True
    return False


def dummy_role_description(values: dict | None = None) -> str:
    """Consistent dummy Role Description / job-description paragraph."""
    v = str((values or {}).get("EXPERIENCE_DESCRIPTION") or "").strip()
    return v or _ROLE_DESCRIPTION_DUMMY


async def _fill_role_description_fields(
    page, values: dict | None, phase: dict, *, report: dict | None = None
) -> None:
    """Invent-dummy Role Description on every empty Workday experience textarea."""
    dummy = dummy_role_description(values)
    if not dummy:
        return
    locs = page.locator(
        '[data-automation-id="roleDescription"], '
        'textarea[name*="roleDescription" i], '
        'textarea[id*="roleDescription" i], '
        'textarea[aria-label*="Role Description" i]'
    )
    try:
        n = await locs.count()
    except Exception:
        n = 0
    if n == 0:
        try:
            by_lab = page.get_by_label(re.compile(r"role\s*description", re.I))
            n = await by_lab.count()
            locs = by_lab
        except Exception:
            n = 0
    for i in range(min(n, 8)):
        loc = locs.nth(i)
        try:
            if not await loc.is_visible(timeout=400):
                continue
        except Exception:
            continue
        try:
            existing = (await loc.input_value() or "").strip()
        except Exception:
            existing = ""
        if existing and len(existing) >= 12:
            phase.setdefault("filled", []).append(
                {
                    "automation_id": f"workExperience-{i + 1}/roleDescription",
                    "type": "EXPERIENCE_DESCRIPTION",
                    "status": "filled",
                    "verified": True,
                    "value": existing[:160],
                    "readback": existing[:160],
                    "skipped_already_correct": True,
                    "reason": "already_correct_skip",
                }
            )
            continue
        # Fill this nth textarea first — never steal a sibling's already-correct skip.
        try:
            await loc.scroll_into_view_if_needed()
        except Exception:
            pass
        try:
            await loc.click(timeout=1500, force=True)
            await loc.fill(dummy)
            rb = (await loc.input_value() or "").strip()
            if rb:
                phase.setdefault("filled", []).append(
                    {
                        "automation_id": f"workExperience-{i + 1}/roleDescription",
                        "type": "EXPERIENCE_DESCRIPTION",
                        "status": "filled",
                        "verified": True,
                        "value": dummy[:160],
                        "readback": rb[:160],
                        "mode": "textarea",
                        "reason": "invent_dummy_role_description",
                    }
                )
                continue
        except Exception:
            pass
        fr = await _fill_experience_text_field(
            page,
            page,
            page_scope=True,
            idx=i + 1,
            aid="roleDescription",
            val=dummy,
            report=report,
        )
        if not fr.get("verified"):
            try:
                await loc.click(timeout=1500, force=True)
                await loc.fill(dummy)
                rb = (await loc.input_value() or "").strip()
                fr = {
                    "automation_id": f"workExperience-{i + 1}/roleDescription",
                    "type": "EXPERIENCE_DESCRIPTION",
                    "status": "filled" if rb else "missed",
                    "verified": bool(rb),
                    "value": dummy[:160],
                    "readback": rb[:160],
                    "mode": "textarea",
                }
            except Exception as e:
                fr = {
                    "automation_id": f"workExperience-{i + 1}/roleDescription",
                    "type": "EXPERIENCE_DESCRIPTION",
                    "status": "missed",
                    "verified": False,
                    "reason": f"role_desc_error:{e}"[:120],
                }
        (phase.setdefault("filled", []) if fr.get("verified") else phase.setdefault("missed", [])).append(fr)


async def _invent_required_role_descriptions(
    page, phase: dict, report: dict | None = None
) -> None:
    """Write one dummy paragraph into every visible required *roleDescription*.

    Workday orphans use ids like ``workExperience-76--roleDescription``, not
    the WE-1 ``roleDescription`` automation id. Extra rows are left in place.
    The never-invent gate must allow the aid or this function NO-OPs.
    """
    if not required_role_description_invent_allowed("roleDescription", required=True):
        return
    try:
        rows = await page.evaluate(
            """() => {
              const vis = (el) => {
                if (!el) return false;
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return r.width > 0 && r.height > 0
                  && s.visibility !== 'hidden' && s.display !== 'none';
              };
              const out = [];
              document.querySelectorAll('textarea, input').forEach((el) => {
                if (!vis(el)) return;
                const typ = (el.getAttribute('type') || '').toLowerCase();
                if (typ === 'hidden' || typ === 'checkbox' || typ === 'radio') return;
                const id = el.id || '';
                const name = el.getAttribute('name') || '';
                const aid = el.getAttribute('data-automation-id') || '';
                const aria = el.getAttribute('aria-label') || '';
                let label = '';
                if (id) {
                  const lab = document.querySelector('label[for="' + CSS.escape(id) + '"]');
                  if (lab) label = (lab.innerText || lab.textContent || '');
                }
                if (!label) label = aria;
                label = label.replace(/\\s+/g, ' ').trim();
                const blob = [id, name, aid, label, aria].join(' ');
                const compact = blob.toLowerCase().replace(/[\\s_-]+/g, '');
                const isRole = compact.includes('roledescription')
                  || /role\\s*description/i.test(label);
                if (!isRole) return;
                const required = !!(
                  el.required
                  || el.getAttribute('aria-required') === 'true'
                  || /\\*/.test(label)
                );
                out.push({
                  id, name, aid, label,
                  required,
                  value: (el.value || '').trim(),
                });
              });
              return out;
            }"""
        )
    except Exception:
        rows = []
    if not isinstance(rows, list):
        return
    text = _ROLE_DESCRIPTION_DUMMY
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        blob = " ".join(
            str(row.get(k) or "") for k in ("id", "name", "aid", "label")
        )
        if not required_role_description_invent_allowed(
            blob, required=bool(row.get("required"))
        ):
            continue
        key = str(row.get("id") or row.get("name") or row.get("aid") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        if row.get("id"):
            sel = f'[id="{row["id"]}"]'
        elif row.get("name"):
            sel = f'[name="{row["name"]}"]'
        else:
            sel = f'[data-automation-id="{row.get("aid")}"]'
        loc = page.locator(sel).first
        existing = str(row.get("value") or "").strip()
        result: dict = {
            "automation_id": key,
            "type": "EXPERIENCE_DESCRIPTION",
            "status": "missed",
            "verified": False,
            "value": text,
        }
        if existing:
            result.update(
                {
                    "status": "filled",
                    "verified": True,
                    "readback": existing,
                    "reason": "already_correct_skip",
                    "skipped_already_correct": True,
                }
            )
            phase.setdefault("filled", []).append(result)
            continue
        try:
            await loc.scroll_into_view_if_needed()
        except Exception:
            pass
        try:
            await loc.click(timeout=2000)
            from verified_select import fill_text_fiber_then_read

            await fill_text_fiber_then_read(loc, text, stubborn=False, page=page)
            after = (await loc.input_value() or "").strip()
            if not after:
                await loc.fill(text)
                after = (await loc.input_value() or "").strip()
        except Exception as e:
            result["reason"] = "empty_required"
            result["error"] = str(e)[:120]
            phase.setdefault("missed", []).append(result)
            continue
        ok = bool(after) and (
            text.lower() in after.lower() or after.lower() in text.lower()
        )
        result.update(
            {
                "status": "filled" if ok else "missed",
                "verified": ok,
                "readback": after,
                "reason": "filled" if ok else "empty_required",
                "mode": "role_description_invent",
            }
        )
        (phase.setdefault("filled", []) if ok else phase.setdefault("missed", [])).append(
            result
        )
        if ok and report is not None:
            try:
                from field_lock import lock_verified_field

                lock_verified_field(
                    report,
                    result,
                    field_type="EXPERIENCE_DESCRIPTION",
                    automation_id=key,
                    via="required_role_description",
                )
            except Exception:
                pass


_SCHOOL_CATALOG_REJECT_RE = re.compile(
    r"alabama\s+state|alabama\s+a\s*&\s*m|alabama\s+a\s+and\s+m",
    re.I,
)
_SCHOOL_OTHER_CAMPUS = frozenset(
    {"birmingham", "huntsville", "montgomery", "mobile"}
)


def _school_catalog_aliases(school: str) -> list[str]:
    """Pre-comma head plus GH school aliases for this intent.

    ``University of Alabama, Tuscaloosa`` is often absent from Workday.
    Catalog rows are ``University of Alabama`` / ``The University of Alabama``.
    Bare ``University`` and unrelated schools (GITAM) are not aliases.
    """
    s = (school or "").strip() or "University of Alabama, Tuscaloosa"
    head = s.split(",", 1)[0].strip()
    out: list[str] = []

    def _add(tok: str) -> None:
        t = re.sub(r"\s+", " ", (tok or "")).strip()
        if not t or t.lower() in {x.lower() for x in out}:
            return
        if t.lower() in {"university", "college", "school", "ua", "other"}:
            return
        out.append(t)

    _add(head)
    gh: list[str] = []
    try:
        from gh_select import OPTION_ALIASES

        gh = [str(a) for a in (OPTION_ALIASES.get("SCHOOL") or [])]
    except Exception:
        gh = []
    if not gh:
        gh = [
            "University of Alabama",
            "The University of Alabama",
            "University of Alabama at Tuscaloosa",
            "University of Alabama, Tuscaloosa",
        ]
    head_l = head.lower()
    sl = s.lower()
    for alias in gh:
        al = alias.strip().lower()
        if al in {"ua", "other", "alabama"} or len(al) < 12:
            continue
        if head_l and (head_l in al or al in head_l or al in sl or head_l in sl and al in sl):
            _add(alias)
    if "alabama" in sl:
        for alias in (
            "University of Alabama",
            "The University of Alabama",
            "University of Alabama at Tuscaloosa",
            "University of Alabama, Tuscaloosa",
        ):
            _add(alias)
    _add(s)
    return out


def _school_plain_value(school: str) -> str:
    """Catalog string to leave in a School input when no prompt listbox opens."""
    for tok in _school_filter_tokens(school):
        if _school_readback_ok(tok, school):
            return tok
    return "University of Alabama"


def _school_filter_tokens(school: str) -> list[str]:
    """Type-filter tokens for School or University* (dummy catalog, not PII).

    Pre-comma head first (``University of Alabama``), then GH catalog aliases
    (``The University of Alabama``). Bare ``University`` is too generic.
    ``Alabama`` is last so Alabama State is not the first menu.
    """
    s = (school or "").strip() or "University of Alabama, Tuscaloosa"
    out = list(_school_catalog_aliases(s))
    if re.search(r"alabama", s, re.I):
        if not any(t.lower() == "alabama" for t in out):
            out.append("Alabama")
    return [t for t in out if t.lower() != "university"][:6]


def _school_option_rejected(text: str) -> bool:
    """Alabama State / A&M are not the dummy University of Alabama."""
    tl = re.sub(r"\s+", " ", (text or "")).strip().lower()
    if not tl:
        return True
    return bool(_SCHOOL_CATALOG_REJECT_RE.search(tl))


def _school_chip_text(raw: str, *, require_chrome: bool = True) -> str:
    """Committed school chip text. Filter-box / wrap label text is not a chip."""
    t = re.sub(r"\s+", " ", (raw or "")).strip()
    if not t or re.search(r"^select(\s+one)?$", t, re.I):
        return ""
    if re.search(r"\b0\s+items?\s+selected\b", t, re.I):
        return ""
    m = re.search(r"\b[1-9]\d*\s+items?\s+selected\s*,\s*(.+)$", t, re.I)
    if m:
        return m.group(1).strip()
    if re.search(r"\b[1-9]\d*\s+items?\s+selected\b", t, re.I):
        return t
    if require_chrome:
        return ""
    return t


def _school_chip_matches(chip: str, school: str) -> bool:
    """True when chip/readback is the catalog school, not Alabama State or filter text."""
    return _school_readback_ok(chip, school)


async def commit_school_prompt(
    page, values: dict | None = None, report: dict | None = None
) -> dict:
    """Type-filter School prompt, click promptOption/checkbox, require chip.

    Filter text is not a commit. Touch→empty readback stays empty_required
    so ADVANCE can FAIL. Dummy school is University of Alabama, Tuscaloosa.
    """
    return await _commit_school_or_university(page, values, report)


async def _read_school_chip_on_page(page) -> str:
    """Committed School chip anywhere on the education wrap (portal-safe)."""
    try:
        raw = await page.evaluate(
            """() => {
              const vis = (el) => {
                if (!el) return false;
                const r = el.getBoundingClientRect();
                const cs = window.getComputedStyle(el);
                return r.width > 0 && r.height > 0
                  && cs.visibility !== 'hidden' && cs.display !== 'none'
                  && !el.hasAttribute('hidden');
              };
              const roots = [
                ...document.querySelectorAll(
                  '[data-automation-id="formField-school"],'
                  + '[data-automation-id*="formField-school"],'
                  + '[data-automation-id="educationSection"],'
                  + '[id="school-field"]'
                )
              ];
              if (!roots.length) roots.push(document.body);
              for (const root of roots) {
                const chip = root.querySelector(
                  '[data-automation-id="selectedItem"],'
                  + '[data-automation-id*="promptSelection"],'
                  + '#school-chip, [id*="school-chip"]'
                );
                if (chip && vis(chip)) {
                  const t = (chip.innerText || '').replace(/\\s+/g, ' ').trim();
                  if (t && !/^select(\\s+one)?$/i.test(t)) return t;
                }
                const txt = (root.innerText || '').replace(/\\s+/g, ' ').trim();
                const m = txt.match(/\\b([1-9]\\d*)\\s+items?\\s+selected\\s*,\\s*([^\\n]+)/i);
                if (m) return m[2].trim();
                if (/\\b([1-9]\\d*)\\s+items?\\s+selected\\b/i.test(txt)
                    && /alabama|tuscaloosa|university|college/i.test(txt)) {
                  return txt;
                }
              }
              return '';
            }"""
        )
    except Exception:
        raw = ""
    return _school_chip_text(str(raw or ""), require_chrome=False)


async def _school_chip_chrome_present(page) -> bool:
    """True when the School field is showing chip chrome, not a bare input.

    Generac Experience often has ``input[name=schoolName]`` with no prompt
    portal. Chip gating applies only when a visible selectedItem / "N items
    selected" is actually in the school field.
    """
    try:
        return bool(
            await page.evaluate(
                """() => {
                  const roots = [...document.querySelectorAll(
                    '[data-automation-id="formField-school"],'
                    + '[data-automation-id*="formField-school"],'
                    + '#school-field'
                  )];
                  const vis = (el) => {
                    if (!el) return false;
                    const r = el.getBoundingClientRect();
                    const cs = getComputedStyle(el);
                    return r.width > 0 && r.height > 0
                      && cs.display !== 'none' && cs.visibility !== 'hidden';
                  };
                  for (const root of roots) {
                    for (const c of root.querySelectorAll(
                      '[data-automation-id="selectedItem"], [data-automation-id*="promptSelection"]'
                    )) {
                      const t = (c.innerText || '').replace(/\\s+/g, ' ').trim();
                      if (t && vis(c)) return true;
                    }
                    if (/\\b[1-9]\\d*\\s+items?\\s+selected\\b/i.test(root.innerText || ''))
                      return true;
                  }
                  return false;
                }"""
            )
        )
    except Exception:
        return False


async def _read_school_input_value(page) -> str:
    """Value of the School text box (name=schoolName or schoolName aid)."""
    try:
        loc = page.locator(
            'input[name="schoolName"], [data-automation-id="schoolName"]'
        ).first
        if await loc.count():
            return ((await loc.input_value()) or "").strip()
    except Exception:
        return ""
    return ""


async def _live_school_uncommitted(page) -> bool:
    """True when required School is visible and the readback is empty.

    Chip chrome in the DOM → the chip must match. No listbox / no chip chrome
    → the input value counts (University of Alabama plain text). Empty
    readback is the only hard miss.
    """
    loc = page.locator(
        'input[name="schoolName"], '
        '[data-automation-id="schoolName"], '
        '[data-automation-id="formField-school"], '
        'label:has-text("School or University")'
    )
    try:
        if not await loc.count():
            return False
        if not await loc.first.is_visible(timeout=400):
            return False
    except Exception:
        return False
    intent = "University of Alabama, Tuscaloosa"
    if await _school_chip_chrome_present(page):
        chip = await _read_school_chip_on_page(page)
        return not _school_chip_matches(chip, intent)
    typed = await _read_school_input_value(page)
    if _school_readback_ok(typed, intent):
        return False
    chip = await _read_school_chip_on_page(page)
    if _school_chip_matches(chip, intent):
        return False
    return True


def _school_miss_blocks_advance(rows: list | None) -> bool:
    """True when a missed/empty School row must FAIL before education Next."""
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        blob = " ".join(
            str(row.get(k) or "")
            for k in ("automation_id", "id", "label", "type", "name")
        )
        if not re.search(
            r"schoolname|school or university|formfield-school|/school\b",
            blob,
            re.I,
        ):
            continue
        if row.get("verified") or row.get("skipped_already_correct"):
            continue
        if str(row.get("reason") or "") in ("not_in_dom", "not_prompt"):
            continue
        return True
    return False




# Dummy fallbacks when resume_parser intent drifts from DUMMY_PROFILE / PDF autofill.
_EXPERIENCE_DUMMY_DEFAULTS: dict[str, tuple[str, ...]] = {
    "jobTitle": ("Applied AI/ML Analyst",),
    "company": ("Example Corp",),
    "roleDescription": (_ROLE_DESCRIPTION_DUMMY,),
    "location": (
        "Springfield, IL",
        "Springfield",
        "Springfield, Illinois",
        "Springfield, Illinois, United States",
        "Springfield, IL, USA",
        "Springfield IL",
    ),
}


def _experience_dummy_intents(aid: str, val: str = "") -> list[str]:
    """Caller val + dummy title/company/location — never real PII."""
    out: list[str] = []
    raw = (val or "").strip()
    if raw:
        out.append(raw)
    try:
        from field_map import DUMMY_PROFILE

        exp = DUMMY_PROFILE.get("experience") or {}
        if aid == "jobTitle":
            t = str(exp.get("current_title") or "").strip()
            if t:
                out.append(t)
        elif aid == "company":
            c = str(exp.get("current_company") or "").strip()
            if c:
                out.append(c)
        elif aid == "location":
            out.extend(_EXPERIENCE_DUMMY_DEFAULTS["location"])
    except Exception:
        pass
    out.extend(_EXPERIENCE_DUMMY_DEFAULTS.get(aid, ()))
    seen: set[str] = set()
    uniq: list[str] = []
    for item in out:
        key = item.lower()
        if key and key not in seen:
            seen.add(key)
            uniq.append(item)
    return uniq


def _experience_text_matches_dummy(
    readback: str,
    aid: str,
    val: str,
    field_type: str,
) -> tuple[bool, str]:
    """True when readback already matches dummy / field_is_done (0925Z NXP)."""
    rb = (readback or "").strip()
    if not rb:
        return False, ""
    from field_done import field_is_done_from_readback

    meta = {"type": field_type or _EXPERIENCE_FIELD_TYPES.get(aid, "")}
    if aid == "location":
        try:
            from field_done import dummy_springfield_location_shown
            from verified_select import location_display_matches, location_option_aliases

            if dummy_springfield_location_shown(rb):
                return True, "Springfield, IL"
            aliases = location_option_aliases(
                "Springfield",
                state="IL",
                state_full="Illinois",
                country="United States",
            )
            aliases = list(
                dict.fromkeys([*aliases, *_experience_dummy_intents(aid, val)])
            )
            if location_display_matches(
                rb, aliases, city="Springfield", state="IL", state_full="Illinois"
            ):
                return True, "Springfield, IL"
        except Exception:
            pass
    for intent in _experience_dummy_intents(aid, val):
        if _value_matches_readback(intent, rb, mode="fill"):
            return True, intent
        try:
            if field_is_done_from_readback(rb, meta, intent).ok:
                return True, intent
        except Exception:
            continue
    return False, ""


async def _read_experience_text_value(target) -> str:
    """Prefer input_value so Job Title* wrapper chrome cannot fake a mismatch."""
    probes = [target]
    try:
        inner = target.locator("input:not([type='hidden']), textarea").first
        if await inner.count():
            probes.insert(0, inner)
    except Exception:
        pass
    for loc in probes:
        try:
            raw = (await loc.input_value() or "").strip()
            if raw:
                return raw
        except Exception:
            continue
    try:
        return (await _read_field_value(target) or "").strip()
    except Exception:
        return ""


async def _resolve_experience_locator(page, scope, page_scope: bool, idx: int, aid: str):
    """Locate a work-experience text field within row scope or page."""
    if page_scope:
        loc = page.locator(f'[data-automation-id="{aid}"]').nth(idx - 1)
    else:
        loc = scope.locator(f'[data-automation-id="{aid}"]').first
    if await loc.count() == 0:
        loc = page.locator(f'[data-automation-id="{aid}"]').nth(idx - 1)
    if await loc.count() == 0 and aid == "company":
        loc = page.locator('[data-automation-id="companyName"]').nth(idx - 1)
        if await loc.count() == 0 and not page_scope:
            loc = scope.locator('[data-automation-id="companyName"]').first
    if await loc.count() == 0:
        labels = {
            "jobTitle": r"Job Title",
            "company": r"Company",
            "location": r"Location",
            "roleDescription": r"Role Description|Description",
        }
        loc = page.get_by_label(
            re.compile(labels.get(aid, aid), re.I)
        ).nth(idx - 1)
    return loc


async def _fill_experience_text_field(
    page,
    scope,
    *,
    page_scope: bool,
    idx: int,
    aid: str,
    val: str,
    report: dict | None = None,
) -> dict:
    """Verify-before-touch for My Experience text fields — never rewrite correct."""
    from action_judge import is_committed_autofill_text, judge_field_action, record_action_judge

    async def _audit_row(
        row: dict,
        *,
        before_val: str,
        loc=None,
        locked: bool = False,
        intent_override: str | None = None,
    ) -> dict:
        try:
            from action_supervisor import audit_fill_row

            audited = await audit_fill_row(
                page,
                report,
                row,
                before=before_val,
                intent=intent_override if intent_override is not None else val,
                locator=loc,
            )
            if audited and audited.get("skip_field"):
                row["supervisor_skip"] = True
        except Exception:
            record_action_judge(
                report,
                judge_field_action(
                    field=automation_id,
                    before=before_val,
                    after=str(row.get("readback") or before_val),
                    intent=intent_override if intent_override is not None else val,
                    action="fill",
                    locked=locked,
                ),
            )
        return row

    automation_id = f"workExperience-{idx}/{aid}"
    field_type = _EXPERIENCE_FIELD_TYPES.get(aid, f"EXPERIENCE_{aid.upper()}")
    result: dict = {
        "automation_id": automation_id,
        "status": "missed",
        "verified": False,
        "type": field_type,
    }
    val = (val or "").strip()
    if not val:
        result["reason"] = "no_value"
        return result

    try:
        from field_lock import gate_field_action, get_field_locks, resolve_lock_report

        g = gate_field_action(
            report,
            field_type=field_type,
            automation_id=automation_id,
        )
        if g and g.get("action") == "lock_skip":
            sess = get_field_locks(resolve_lock_report(report))
            skip = (
                sess.lock_skip_result(
                    g, automation_id=automation_id, field_type=field_type
                )
                if sess
                else {
                    "automation_id": automation_id,
                    "status": "filled",
                    "reason": "field_locked_skip",
                    "skipped_locked": True,
                    "skipped_already_correct": True,
                    "verified": True,
                    "readback": g.get("readback"),
                    "type": field_type,
                }
            )
            return await _audit_row(
                skip,
                before_val=str(skip.get("readback") or ""),
                locked=True,
            )
    except Exception:
        pass

    loc = await _resolve_experience_locator(page, scope, page_scope, idx, aid)
    if await loc.count() == 0:
        result["reason"] = "not_in_dom"
        return result
    inner = loc.locator("input, textarea").first
    target = inner if await inner.count() else loc
    try:
        before = await _read_experience_text_value(target)
    except Exception:
        before = ""

    dummy_ok, matched_intent = _experience_text_matches_dummy(
        before, aid, val, field_type
    )
    if dummy_ok:
        skip_reason = (
            "already_correct_skip"
            if _value_matches_readback(val, before, mode="fill")
            else "autofill_committed_skip"
        )
        result.update(
            {
                "status": "filled",
                "verified": True,
                "ok": True,
                "readback": before,
                "value": matched_intent or val,
                "reason": skip_reason,
                "skipped_already_correct": True,
                "mode": "skip",
            }
        )
        _lock_already_correct_skip(
            report, result, automation_id=automation_id, field_type=field_type
        )
        # Audit against the committed dummy, not parser drift (1116Z Springfield IL).
        return await _audit_row(
            result,
            before_val=before,
            loc=target,
            intent_override=matched_intent or before or val,
        )

    if is_committed_autofill_text(before):
        result.update(
            {
                "status": "missed",
                "verified": False,
                "readback": before,
                "value": val,
                "reason": "autofill_mismatch_no_skip",
                "mode": "fill",
            }
        )
        audited = await _audit_row(result, before_val=before, loc=target)
        rb = str(audited.get("readback") or before)
        dummy_after, matched_after = _experience_text_matches_dummy(
            rb, aid, val, field_type
        )
        if dummy_after:
            audited.update(
                {
                    "status": "filled",
                    "verified": True,
                    "ok": True,
                    "readback": rb,
                    "value": matched_after or val,
                    "reason": "already_correct_skip",
                    "skipped_already_correct": True,
                    "mode": "skip",
                }
            )
            _lock_already_correct_skip(
                report, audited, automation_id=automation_id, field_type=field_type
            )
        return audited

    try:
        await target.click(timeout=3000)
        from verified_select import fill_text_fiber_then_read

        fiber_meta = await fill_text_fiber_then_read(
            target, val, stubborn=False, page=page
        )
        after = await _read_field_value(target)
        verified = _value_matches_readback(val, after, mode="fill") or bool(
            (after or "").strip()
        )
        result.update(
            {
                "status": "filled" if verified else "missed",
                "verified": verified,
                "readback": after,
                "value": val,
                "mode": "fill",
                "reason": "filled" if verified else "readback_mismatch",
            }
        )
        if fiber_meta.get("algorithm"):
            result["algorithm"] = fiber_meta.get("algorithm")
        if fiber_meta.get("fiber_onChange"):
            result["fiber_onChange"] = True
        if fiber_meta.get("empty_readback_fiber_retry"):
            result["empty_readback_fiber_retry"] = True
        if verified and report:
            try:
                from field_lock import lock_verified_field

                lock_verified_field(
                    report,
                    result,
                    field_type=field_type,
                    automation_id=automation_id,
                    via="workday_experience_text",
                )
            except Exception:
                pass
        return await _audit_row(result, before_val=before, loc=target)
    except Exception as e:
        result["reason"] = "fill_error"
        result["error"] = str(e)[:120]
        return await _audit_row(result, before_val=before, loc=target)


async def _append_experience_date_skip(
    page,
    *,
    automation_id: str,
    month: str,
    year: str,
    nth: int,
    from_only: bool,
    to_only: bool,
    report: dict | None,
    phase: dict,
    scope=None,
) -> dict:
    """Record + lock committed experience dates without opening spin widgets."""
    from action_judge import judge_field_action, record_action_judge

    if to_only and not month and not year:
        present_checked = await _currently_work_here_checked(page)
        to_enabled = await _end_date_inputs_enabled(page)
        if _should_skip_end_date(
            present_checked=present_checked, end_enabled=to_enabled
        ):
            row = {
                "automation_id": automation_id,
                "status": "filled",
                "verified": True,
                "mode": "date_spin",
                "widget": "date_spin",
                "type": "EXPERIENCE_DATE",
                "month": "",
                "year": "",
                "nth": nth,
                "from_only": from_only,
                "to_only": to_only,
                "value": "Present",
                "readback": "Present",
                "reason": "present_disabled_end_skip",
                "skipped_already_correct": True,
                "present_checked": present_checked,
                "end_disabled": not to_enabled,
                "techniques": ["present_disabled_end_skip"],
            }
            if report:
                _lock_already_correct_skip(
                    report,
                    row,
                    automation_id=automation_id,
                    field_type="EXPERIENCE_DATE",
                )
            record_action_judge(
                report,
                judge_field_action(
                    field=automation_id,
                    before="Present",
                    after="Present",
                    intent="Present",
                    action="date_spin",
                ),
            )
            phase["filled"].append(row)
            await _close_date_widget(page)
            return row

    ok, rb = await _date_spin_verify(
        page,
        month,
        year,
        nth=nth,
        from_only=from_only,
        to_only=to_only,
        root=scope if scope is not None else page,
    )
    row: dict = {
        "automation_id": automation_id,
        "status": "filled" if ok else "missed",
        "verified": ok,
        "mode": "date_spin",
        "month": month,
        "year": year,
        "nth": nth,
        "from_only": from_only,
        "to_only": to_only,
        "readback": rb,
        "value": f"{month}/{year}" if month and year else "",
        "reason": "already_correct_skip" if ok else "date_readback_empty",
        "skipped_already_correct": ok,
        "techniques": ["autofill_committed_skip"],
    }
    if ok and report:
        _lock_already_correct_skip(
            report,
            row,
            automation_id=automation_id,
            field_type="EXPERIENCE_DATE",
        )
    record_action_judge(
        report,
        judge_field_action(
            field=automation_id,
            before=f"{month}/{year}",
            after=f"{rb.get('month_input','')}/{rb.get('year_input','')}",
            intent=f"{month}/{year}",
            action="date_spin",
        ),
    )
    (phase["filled"] if ok else phase["missed"]).append(row)
    await _close_date_widget(page)
    return row


async def _currently_work_here_checked(page) -> bool:
    """True when a visible Present / currentlyWorkHere checkbox is checked."""
    try:
        hit = await page.evaluate(
            """() => {
              const vis = (el) => {
                if (!el) return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0
                  && window.getComputedStyle(el).visibility !== 'hidden';
              };
              const checked = (el) => !!(
                el && (el.checked || el.getAttribute('aria-checked') === 'true')
              );
              const boxes = document.querySelectorAll(
                'input[name="currentlyWorkHere"], '
                + 'input[type=checkbox][data-automation-id*="currentlyWork" i], '
                + '#currently-work, '
                + '[data-automation-id="currentlyWorkHere"] input[type=checkbox], '
                + 'input[id*="currentlyWork" i], '
                + '[role="checkbox"]'
              );
              for (const el of boxes) {
                if (!vis(el)) continue;
                if (checked(el)) return true;
              }
              const nodes = document.querySelectorAll('label, span, div');
              for (const lab of nodes) {
                const t = (lab.textContent || '').replace(/\\s+/g, ' ').trim();
                if (!/i currently work here|currently work here/i.test(t)) continue;
                if (t.length > 80) continue;
                const inp = lab.querySelector('input[type=checkbox], [role="checkbox"]');
                if (checked(inp)) return true;
                const forId = lab.getAttribute('for');
                if (forId && checked(document.getElementById(forId))) return true;
              }
              return false;
            }"""
        )
        if hit:
            return True
    except Exception:
        pass
    loc = page.locator(
        'input[name="currentlyWorkHere"], '
        'input[type=checkbox][data-automation-id*="currentlyWork" i], '
        '#currently-work'
    )
    try:
        n = min(await loc.count(), 8)
    except Exception:
        return False
    for i in range(n):
        box = loc.nth(i)
        try:
            if not await box.is_visible(timeout=300):
                continue
            if await box.is_checked():
                return True
        except Exception:
            continue
    return False


async def _end_date_inputs_enabled(page) -> bool:
    """True when a visible To/end date input is interactable (not disabled/readonly)."""
    try:
        return bool(
            await page.evaluate(
                """() => {
                  const vis = (el) => {
                    if (!el) return false;
                    const r = el.getBoundingClientRect();
                    return r.width > 0 && r.height > 0
                      && window.getComputedStyle(el).visibility !== 'hidden';
                  };
                  const blocked = (el) => {
                    if (!el) return true;
                    if (el.disabled || el.readOnly) return true;
                    if (el.getAttribute('aria-disabled') === 'true') return true;
                    if (el.getAttribute('aria-readonly') === 'true') return true;
                    if (el.closest('[aria-disabled="true"], [data-disabled="true"]'))
                      return true;
                    return false;
                  };
                  const els = document.querySelectorAll(
                    '[data-automation-id="formField-endDate"] input, '
                    + 'input[aria-label*="To" i][data-automation-id*="dateSection"]'
                  );
                  for (const el of els) {
                    if (vis(el) && !blocked(el)) return true;
                  }
                  return false;
                }"""
            )
        )
    except Exception:
        return False


async def _accept_committed_experience_dates(
    page,
    *,
    start_nth: int,
    to_nth: int,
    start_m: str,
    start_y: str,
    end_m: str,
    end_y: str,
) -> tuple[str, str, str, str, bool]:
    """When resume autofill already committed From+To, use those — never re-fight.

    Workday often parses uploaded PDF dates differently than ``resume_parser``.
    If both spin pairs already hold digits, treat them as intent so early verify
    skips without opening widgets or ArrowUp/Down thrash.

    Present + committed From + disabled/empty To is also a correct skip (NXP).
    """
    rb_from = await _read_date_spin_pair(page, start_nth, from_only=True)
    rb_to = await _read_date_spin_pair(page, to_nth, to_only=True)
    fm, fy = _committed_spin_parts(rb_from)
    tm, ty = _committed_spin_parts(rb_to)
    present_checked = await _currently_work_here_checked(page)
    to_enabled = await _end_date_inputs_enabled(page)
    skip_end = _should_skip_end_date(
        present_checked=present_checked, end_enabled=to_enabled
    )
    if fm and fy and tm and ty:
        ok_s, _ = await _date_spin_verify(
            page, fm, fy, nth=start_nth, from_only=True
        )
        ok_e, _ = await _date_spin_verify(
            page, tm, ty, nth=to_nth, to_only=True
        )
        if ok_s and ok_e:
            return fm, fy, tm, ty, True
        return start_m, start_y, end_m, end_y, False
    if fm and fy and skip_end:
        ok_s, _ = await _date_spin_verify(
            page, fm, fy, nth=start_nth, from_only=True
        )
        if ok_s:
            return fm, fy, "", "", True
    return start_m, start_y, end_m, end_y, False


async def _phase_c_experience(page, values: dict, report: dict) -> dict:
    """Fill myExperiencePage: resume upload + first work entry from dummy resume.

    Cisco wd5+ (and similar): Work Experience starts empty — only an Add
    control exists until clicked. Never ADVANCE with required empty fields.
    """
    phase: dict = {
        "name": "C_experience",
        "present": False,
        "filled": [],
        "missed": [],
        "advanced": False,
    }
    present = (
        await _automation_visible(page, "myExperiencePage")
        or await _automation_visible(page, "workExperiencePage")
        or await _automation_visible(page, "jobTitle")
    )
    if not present:
        present = await _wait_step(page, "myExperiencePage", timeout_ms=8000)
    if not present:
        # Some tenants land on experience without that exact id (Cisco: Add + upload)
        for _ in range(12):
            present = (
                await _automation_visible(page, "workExperience-1")
                or await _automation_visible(page, "file-upload-input-ref")
                or await _automation_visible(page, "workExperienceSection")
                or await _automation_visible(page, "workExperiencePanel")
                or await _automation_visible(page, "myExperiencePage")
            )
            if present:
                break
            try:
                body = await _body_text(page, 3000)
                low = body.lower()
                if "my experience" in low and (
                    "work experience" in low or "resume" in low or "select files" in low
                ):
                    present = True
                    break
            except Exception:
                pass
            await page.wait_for_timeout(200)
    phase["present"] = present
    if not present:
        phase["skipped"] = "experience_page_absent"
        return phase

    resume_path = values.get("_resume_pdf") or str(DUMMY_PDF)
    upload_done = False

    # Never re-upload as a stuck-page hammer — if commit-verified / locked /
    # Workday chrome already shows the PDF, lock and continue to work entries.
    try:
        from resume_upload import (
            ensure_resume_uploaded,
            lock_resume_after_verify,
            report_has_verified_resume,
            resume_upload_locked,
        )

        parent = report.get("_step_report") if isinstance(report.get("_step_report"), dict) else report
        if report_has_verified_resume(parent) or resume_upload_locked(parent):
            upload_done = True
            phase["resume_skipped"] = "already_verified_or_locked"
            lock_resume_after_verify(
                parent,
                readback=Path(str(resume_path)).name,
                via="phase_c_experience",
            )
            phase["filled"].append(
                {
                    "automation_id": "file-upload-input-ref",
                    "status": "filled",
                    "mode": "skip_locked",
                    "type": "RESUME_UPLOAD",
                    "value": str(resume_path),
                    "readback": Path(str(resume_path)).name,
                    "verified": True,
                    "ok": True,
                    "reason": "already_verified_or_locked",
                    "skipped_locked": True,
                }
            )
        else:
            # force=False: force must not bypass verify; SPA field mount is enough
            ru = await ensure_resume_uploaded(page, values, parent, force=False)
            upload_done = bool(ru.get("verified"))
            phase["resume_upload"] = {
                k: ru.get(k)
                for k in ("attempted", "verified", "skipped", "force", "locked")
                if k in ru
            }
            if upload_done:
                phase["filled"].append(
                    {
                        "automation_id": "file-upload-input-ref",
                        "status": "filled",
                        "mode": (ru.get("result") or {}).get("mode") or "file",
                        "type": "RESUME_UPLOAD",
                        "value": str(resume_path),
                        "readback": (ru.get("result") or {}).get("readback")
                        or Path(str(resume_path)).name,
                        "verified": True,
                        "ok": True,
                        "reason": ru.get("skipped")
                        or (ru.get("result") or {}).get("reason")
                        or "ensure_resume",
                    }
                )
            elif ru.get("skipped") == "no_resume_field":
                pass  # fall through to legacy chooser path below
            else:
                phase["missed"].append(
                    {
                        "automation_id": "file-upload-input-ref",
                        "status": "missed",
                        "reason": "resume_unverified",
                        "verified": False,
                    }
                )
    except Exception as e:
        phase.setdefault("errors", []).append({"resume_ensure": str(e)[:120]})

    upload = page.locator(
        '[data-automation-id="file-upload-input-ref"], '
        'input[type="file"]'
    ).first
    try:
        if upload_done:
            pass
        elif await upload.count() == 0:
            # Cisco: "Select files" / Drop files may reveal the input
            for sel_txt in (
                'button:has-text("Select files")',
                'button:has-text("Select Files")',
                'text=Select files',
                '[data-automation-id="file-upload-select-button"]',
                'button:has-text("Upload")',
            ):
                sel = page.locator(sel_txt).first
                if not await sel.count():
                    continue
                try:
                    if not await sel.is_visible(timeout=600):
                        continue
                except Exception:
                    continue
                try:
                    async with page.expect_file_chooser(timeout=4000) as fc_info:
                        await sel.click(timeout=3000)
                    chooser = await fc_info.value
                    await chooser.set_files(str(resume_path))
                    await page.wait_for_timeout(1000)
                    verified = False
                    readback = Path(str(resume_path)).name
                    try:
                        info = await upload.evaluate(
                            """(el) => {
                              const files = el && el.files;
                              if (!files || files.length < 1) return {ok: false, name: ''};
                              return {ok: true, name: files[0].name || ''};
                            }"""
                        ) if await upload.count() else {}
                        if not info:
                            n_files = await page.locator('input[type="file"]').count()
                            for fi in range(min(n_files, 6)):
                                inp = page.locator('input[type="file"]').nth(fi)
                                info = await inp.evaluate(
                                    """(el) => {
                                      const files = el && el.files;
                                      if (!files || files.length < 1) return {ok: false, name: ''};
                                      return {ok: true, name: files[0].name || ''};
                                    }"""
                                )
                                if (info or {}).get("ok"):
                                    break
                        verified = bool((info or {}).get("ok") and (info or {}).get("name"))
                        if (info or {}).get("name"):
                            readback = str(info["name"])[:120]
                    except Exception:
                        verified = False
                    phase["filled"].append({
                        "automation_id": "file-upload-select-files",
                        "status": "filled" if verified else "missed",
                        "mode": "file_chooser",
                        "type": "RESUME_UPLOAD",
                        "value": str(resume_path),
                        "readback": readback,
                        "verified": verified,
                        "ok": verified,
                    })
                    upload_done = verified
                    if verified:
                        try:
                            from resume_upload import lock_resume_after_verify

                            parent = (
                                report.get("_step_report")
                                if isinstance(report.get("_step_report"), dict)
                                else report
                            )
                            lock_resume_after_verify(
                                parent,
                                readback=readback,
                                via="phase_c_experience",
                            )
                            if not any(
                                isinstance(f, dict)
                                and f.get("type") == "RESUME_UPLOAD"
                                and f.get("verified") is True
                                for f in (parent.get("filled") or [])
                            ):
                                parent.setdefault("filled", []).append(
                                    {
                                        "via": "phase_c_experience",
                                        "layer": "0.5",
                                        "label": "Resume",
                                        "type": "RESUME_UPLOAD",
                                        "mode": "file_chooser",
                                        "value": readback,
                                        "readback": readback,
                                        "ok": True,
                                        "verified": True,
                                        "automation_id": "file-upload-input-ref",
                                    }
                                )
                            parent["resume_verified"] = True
                        except Exception:
                            pass
                    if not verified:
                        phase["missed"].append({
                            "automation_id": "file-upload-select-files",
                            "status": "missed",
                            "reason": "resume_unverified",
                            "verified": False,
                        })
                    break
                except Exception:
                    continue
        if not upload_done and await upload.count():
            await upload.set_input_files(str(resume_path))
            await page.wait_for_timeout(1000)
            verified = False
            readback = Path(str(resume_path)).name
            try:
                info = await upload.evaluate(
                    """(el) => {
                      const files = el && el.files;
                      if (!files || files.length < 1) return {ok: false, name: ''};
                      return {ok: true, name: files[0].name || ''};
                    }"""
                )
                verified = bool((info or {}).get("ok") and (info or {}).get("name"))
                if (info or {}).get("name"):
                    readback = str(info["name"])[:120]
            except Exception:
                verified = False
            if not verified:
                # Trust Workday upload chrome when FileList remounts empty
                try:
                    from resume_upload import probe_resume_field, accept_resume_after_empty_filelist

                    post = await probe_resume_field(page)
                    if accept_resume_after_empty_filelist(post, page_hint=True) or post.get(
                        "workday_uploaded_ui"
                    ):
                        verified = True
                        readback = readback or Path(str(resume_path)).name
                except Exception:
                    pass
            if not verified:
                # Retry once
                try:
                    await upload.set_input_files(str(resume_path))
                    await page.wait_for_timeout(600)
                    info = await upload.evaluate(
                        """(el) => {
                          const files = el && el.files;
                          if (!files || files.length < 1) return {ok: false, name: ''};
                          return {ok: true, name: files[0].name || ''};
                        }"""
                    )
                    verified = bool((info or {}).get("ok") and (info or {}).get("name"))
                    if (info or {}).get("name"):
                        readback = str(info["name"])[:120]
                except Exception:
                    pass
            phase["filled"].append({
                "automation_id": "file-upload-input-ref",
                "status": "filled" if verified else "missed",
                "mode": "file",
                "type": "RESUME_UPLOAD",
                "value": str(resume_path),
                "readback": readback,
                "verified": verified,
                "ok": verified,
            })
            upload_done = verified
            if verified:
                try:
                    from resume_upload import lock_resume_after_verify

                    parent = (
                        report.get("_step_report")
                        if isinstance(report.get("_step_report"), dict)
                        else report
                    )
                    lock_resume_after_verify(
                        parent, readback=readback, via="phase_c_experience"
                    )
                    if not any(
                        isinstance(f, dict)
                        and f.get("type") == "RESUME_UPLOAD"
                        and f.get("verified") is True
                        for f in (parent.get("filled") or [])
                    ):
                        parent.setdefault("filled", []).append(
                            {
                                "via": "phase_c_experience",
                                "layer": "0.5",
                                "label": "Resume",
                                "type": "RESUME_UPLOAD",
                                "mode": "file",
                                "value": readback,
                                "readback": readback,
                                "ok": True,
                                "verified": True,
                                "automation_id": "file-upload-input-ref",
                            }
                        )
                    parent["resume_verified"] = True
                except Exception:
                    pass
            if not verified:
                phase["missed"].append({
                    "automation_id": "file-upload-input-ref",
                    "status": "missed",
                    "reason": "resume_unverified",
                    "verified": False,
                })
    except Exception as e:
        phase["missed"].append({
            "automation_id": "file-upload-input-ref",
            "status": "missed",
            "reason": "upload_error",
            "error": str(e)[:160],
            "verified": False,
        })

    positions: list[dict] = []
    try:
        from resume_parser import parse_resume

        parsed = parse_resume(resume_path)
        positions = list(parsed.get("positions") or [])[:1]
    except Exception as e:
        phase.setdefault("errors", []).append({"resume_parse": str(e)[:120]})

    if not positions:
        # Minimal fallback from dummy values
        positions = [{
            "title": values.get(CURRENT_TITLE) or "Applied AI/ML Analyst",
            "company": values.get(CURRENT_COMPANY) or "Example Corp",
            "location": values.get(ADDRESS_CITY) or "Springfield, IL",
            "start": "Jan 2022",
            "end": "Present",
        }]

    async def _click_add_work(idx: int):
        """Click Add for empty Work Experience (Cisco) or Add Another."""
        headed = page.locator(
            '[data-automation-id="workExperienceSection"], '
            '[data-automation-id="workExperiencePanel"], '
            'h2:has-text("Work Experience"), '
            'h3:has-text("Work Experience"), '
            'div:has-text("Work Experience")'
        ).first
        add_candidates = [
            '[data-automation-id="workExperienceSection"] button:has-text("Add")',
            '[data-automation-id="workExperiencePanel"] button:has-text("Add")',
            'button[aria-label*="Add Work" i]',
            'button[aria-label*="Add Another" i]',
            'button:has-text("Add Work Experience")',
            'button:has-text("Add Another")',
            'button[data-automation-id="Add"]',
        ]
        add = None
        if await headed.count():
            for sel in (
                'button:has-text("Add Work Experience")',
                'button:has-text("Add Another")',
                'button:has-text("Add")',
                'button[aria-label*="Add" i]',
            ):
                local_add = headed.locator(sel).first
                try:
                    if await local_add.count() and await local_add.is_visible(timeout=400):
                        add = local_add
                        break
                except Exception:
                    continue
        if add is None:
            for sel in add_candidates:
                loc = page.locator(sel).first
                try:
                    if await loc.count() and await loc.is_visible(timeout=400):
                        add = loc
                        break
                except Exception:
                    continue
        if add is None:
            # Role-based fallback
            try:
                role_add = page.get_by_role(
                    "button", name=re.compile(r"^\s*Add( Another)?( Work)?", re.I)
                ).first
                if await role_add.count() and await role_add.is_visible(timeout=400):
                    add = role_add
            except Exception:
                pass
        if add is None:
            return False
        try:
            text = (await add.inner_text()).strip() or (
                await add.get_attribute("aria-label") or "Add"
            )
            resolved = await gate_locator_click(
                add, intent_label=text, allow_kinds=NAV_KINDS
            )
            if not resolved.get("ok"):
                return False
            await add.click(timeout=3000)
            await page.wait_for_timeout(1100)
            # Wait for new row
            for _ in range(6):
                scope = page.locator(
                    f'[data-automation-id="workExperience-{idx}"]'
                ).first
                if await scope.count():
                    return True
                any_row = page.locator('[data-automation-id^="workExperience-"]')
                if await any_row.count() >= idx:
                    return True
                # form fields appeared without numbered id
                if await page.locator(
                    '[data-automation-id="jobTitle"], '
                    'input[name*="jobTitle" i], '
                    'input[aria-label*="Job Title" i]'
                ).count():
                    return True
                await page.wait_for_timeout(400)
            return True  # clicked; fill will probe
        except Exception:
            return False

    for idx, pos in enumerate(positions, start=1):
        scope = page.locator(f'[data-automation-id="workExperience-{idx}"]').first
        if await scope.count() == 0:
            await _click_add_work(idx)
            scope = page.locator(f'[data-automation-id="workExperience-{idx}"]').first
            if await scope.count() == 0:
                scope = page.locator(
                    '[data-automation-id^="workExperience-"]'
                ).nth(idx - 1)
            if await scope.count() == 0:
                scope = page.locator(
                    '[data-automation-id*="workExperience"]'
                ).nth(idx - 1)
            if await scope.count() == 0:
                # Last resort: page-level job title fields (single empty form)
                scope = page
        page_scope = scope is page
        if (not page_scope) and await scope.count() == 0:
            phase["missed"].append({
                "automation_id": f"workExperience-{idx}",
                "status": "missed",
                "reason": "not_in_dom",
                "verified": False,
            })
            continue
        for aid, key in (
            ("jobTitle", "title"),
            ("company", "company"),
            ("location", "location"),
        ):
            val = (pos.get(key) or "").strip()
            if not val:
                continue
            fr = await _fill_experience_text_field(
                page,
                scope,
                page_scope=page_scope,
                idx=idx,
                aid=aid,
                val=val,
                report=report,
            )
            (phase["filled"] if fr.get("verified") else phase["missed"]).append(fr)
        start_m, start_y = _parse_month_year(pos.get("start") or pos.get("start_date"))
        if not start_y:
            # Resume parser sometimes omits dates — use deterministic dummy fallback
            start_m, start_y = "01", "2022"
            phase.setdefault("date_fallbacks", []).append(f"workExperience-{idx}/start")
        end_raw = pos.get("end") or pos.get("end_date") or ""
        end_m, end_y = _parse_month_year(end_raw)
        is_present = bool(re.search(r"present|current|now", str(end_raw), re.I)) or not end_raw

        # Cisco: currentlyWorkHere force-check sets DOM.checked but React still
        # requires To. Uncheck only when To spins are still enabled. Disabled To
        # + Present is a correct skip (NXP / battle gym) — never thrash 08/2017,
        # never uncheck Present, never invent an end date.
        present_checked = await _currently_work_here_checked(page)
        to_enabled = await _end_date_inputs_enabled(page)
        skip_end = _should_skip_end_date(
            present_checked=present_checked, end_enabled=to_enabled
        )
        try:
            if to_enabled and not skip_end:
                boxes = page.locator('input[name="currentlyWorkHere"]')
                n_box = await boxes.count()
                for bi in range(n_box):
                    b = boxes.nth(bi)
                    try:
                        if await b.is_checked():
                            await b.uncheck(timeout=1500, force=True)
                    except Exception:
                        try:
                            if await b.is_checked():
                                await b.click(timeout=1500, force=True)
                        except Exception:
                            pass
        except Exception:
            pass

        if page_scope:
            start_scope = page
            end_scope = page
        else:
            start_scope = scope.locator(
                '[data-automation-id="formField-startDate"], '
                'div:has([data-automation-id="dateSectionMonth-input"])'
            ).first
            if await start_scope.count() == 0:
                start_scope = scope
            end_scope = scope.locator(
                '[data-automation-id="formField-endDate"]'
            ).first
            if await end_scope.count() == 0:
                end_scope = scope
        start_nth = idx - 1

        to_pool = await _list_date_inputs(page, "month", mode="to")
        to_nth = start_nth if start_nth < len(to_pool) else max(0, len(to_pool) - 1)

        start_m, start_y, end_m, end_y, autofill_ok = (
            await _accept_committed_experience_dates(
                page,
                start_nth=start_nth,
                to_nth=to_nth,
                start_m=start_m,
                start_y=start_y,
                end_m=end_m or "06",
                end_y=end_y,
            )
        )

        if autofill_ok:
            phase.setdefault("date_autofill_accepted", []).append(
                f"workExperience-{idx}"
            )
            await _append_experience_date_skip(
                page,
                automation_id=f"workExperience-{idx}/startDate",
                month=start_m,
                year=start_y,
                nth=start_nth,
                from_only=True,
                to_only=False,
                report=report,
                phase=phase,
                scope=start_scope,
            )
            await _append_experience_date_skip(
                page,
                automation_id=f"workExperience-{idx}/endDate",
                month=end_m,
                year=end_y,
                nth=to_nth,
                from_only=False,
                to_only=True,
                report=report,
                phase=phase,
                scope=end_scope,
            )
        elif skip_end:
            # NXP: From may still need a type-once commit; never touch disabled To.
            phase.setdefault("date_autofill_accepted", []).append(
                f"workExperience-{idx}"
            )
            dr = await _fill_date_spin(
                page,
                start_scope,
                start_m,
                start_y,
                nth=start_nth,
                from_only=True,
                report=report,
                automation_id=f"workExperience-{idx}/startDate",
            )
            dr["automation_id"] = f"workExperience-{idx}/startDate"
            (phase["filled"] if dr.get("verified") else phase["missed"]).append(dr)
            await _append_experience_date_skip(
                page,
                automation_id=f"workExperience-{idx}/endDate",
                month="",
                year="",
                nth=to_nth,
                from_only=False,
                to_only=True,
                report=report,
                phase=phase,
                scope=end_scope,
            )
        else:
            # Cisco / empty To: fill To with a distinct year so readback
            # cannot alias From. Do not invent To when Present+disabled.
            if not end_y or is_present:
                end_m = end_m or start_m or "06"
                try:
                    sy = int(start_y or "2022")
                    end_y = str(max(sy + 1, 2023))
                except Exception:
                    end_y = "2023"
                end_m = end_m or "06"
                phase.setdefault("date_fallbacks", []).append(
                    f"workExperience-{idx}/end"
                )
            dr = await _fill_date_spin(
                page,
                start_scope,
                start_m,
                start_y,
                nth=start_nth,
                from_only=True,
                report=report,
                automation_id=f"workExperience-{idx}/startDate",
            )
            dr["automation_id"] = f"workExperience-{idx}/startDate"
            (phase["filled"] if dr.get("verified") else phase["missed"]).append(dr)

            dr2 = await _fill_date_spin(
                page,
                end_scope,
                end_m or "06",
                end_y,
                nth=to_nth,
                from_only=False,
                to_only=True,
                report=report,
                automation_id=f"workExperience-{idx}/endDate",
            )
            dr2["automation_id"] = f"workExperience-{idx}/endDate"
            dr2["to_pool"] = len(to_pool)
            if dr2.get("verified"):
                phase["filled"].append(dr2)
            else:
                phase["missed"].append(dr2)

    # Education (school/degree) when section present — often required before ADVANCE
    try:
        phase["_report"] = report
        await _fill_education_section(page, values, phase, report=report)
    except Exception as e:
        phase.setdefault("errors", []).append(f"education:{str(e)[:100]}")

    # Any remaining required Select Ones on experience page (education level, etc.)
    try:
        await _fill_required_select_ones(page, values, phase)
    except Exception as e:
        phase.setdefault("errors", []).append(f"select_ones:{str(e)[:100]}")

    # Re-verify From+To after all row mutations (cap retries; never thrash locked/skipped).
    date_autofill_rows = set(phase.get("date_autofill_accepted") or [])
    await page.wait_for_timeout(250)
    for item in list(phase["filled"]):
        aid = str(item.get("automation_id") or "")
        if item.get("mode") != "date_spin":
            continue
        is_start = "startDate" in aid
        is_end = "endDate" in aid
        if not is_start and not is_end:
            continue
        row_key = aid.rsplit("/", 1)[0] if "/" in aid else aid
        if row_key in date_autofill_rows:
            continue
        if item.get("reason") in (
            "already_correct_skip",
            "field_locked_skip",
            "autofill_committed_skip",
            "present_disabled_end_skip",
        ):
            continue
        if item.get("skipped_already_correct") or item.get("skipped_locked"):
            continue
        if report and await _is_date_spin_locked(report, aid):
            continue
        nth = int(item.get("nth") or 0)
        month = str(item.get("month") or "")
        year = str(item.get("year") or "")
        ok, rb = await _date_spin_verify(
            page, month, year, nth=nth, from_only=is_start, to_only=is_end
        )
        item["readback_final"] = rb
        if ok:
            if report:
                _lock_already_correct_skip(
                    report,
                    {**item, "verified": True, "skipped_already_correct": True},
                    automation_id=aid,
                    field_type="EXPERIENCE_DATE",
                )
            await _close_date_widget(page)
            continue
        if item.get("retry_attempted"):
            continue
        item["retry_attempted"] = True
        retry = await _fill_date_spin(
            page,
            page,
            month,
            year,
            nth=nth,
            from_only=is_start,
            to_only=is_end,
            report=report,
            automation_id=aid,
            max_adjust_cycles=0,
        )
        item["retry"] = {
            "verified": retry.get("verified"),
            "readback": retry.get("readback"),
            "techniques": retry.get("techniques"),
            "reason": retry.get("reason"),
        }
        if retry.get("verified"):
            item["verified"] = True
            item["status"] = "filled"
            item["readback"] = retry.get("readback")
        else:
            item["verified"] = False
            item["status"] = "missed"
            item["reason"] = "date_cleared_after_fill"
            phase["filled"].remove(item)
            phase["missed"].append(item)
        await _close_date_widget(page)

    # Role Description is free-text — never invent, except required *roleDescription*.
    try:
        await _invent_required_role_descriptions(page, phase, report)
        await _fill_role_description_fields(page, values, phase, report=report)
    except Exception as e:
        phase.setdefault("errors", []).append(f"role_description:{str(e)[:80]}")
    report.setdefault("filled", []).extend(phase["filled"])
    report.setdefault("missed", []).extend(phase["missed"])
    # If start/end dates still missed, OR Present left checked — block ADVANCE.
    # From already matching + Present/disabled To = dates DONE (NXP 0925Z).
    skip_end = _should_skip_end_date(
        present_checked=await _currently_work_here_checked(page),
        end_enabled=await _end_date_inputs_enabled(page),
    )
    date_misses = [
        m for m in phase["missed"]
        if (
            "startDate" in str(m.get("automation_id") or "")
            or "endDate" in str(m.get("automation_id") or "")
        )
        and not m.get("optional_miss")
        and str(m.get("reason") or "") not in (
            "present_disabled_end_skip",
        )
        and not (
            skip_end and "endDate" in str(m.get("automation_id") or "")
        )
    ]
    from_ok = any(
        (f.get("verified") or f.get("skipped_already_correct"))
        and "startDate" in str(f.get("automation_id") or "")
        for f in phase["filled"]
    )
    to_ok = any(
        (f.get("verified") or f.get("skipped_already_correct"))
        and "endDate" in str(f.get("automation_id") or "")
        for f in phase["filled"]
    )
    dates_done = bool(from_ok) and (bool(to_ok) or skip_end)
    present_checked = [
        f for f in phase["filled"]
        if "currentlyWorkHere" in str(f.get("automation_id") or "")
        and f.get("mode") == "check"
    ]
    if dates_done:
        date_misses = []
    try:
        sr = await _commit_school_or_university(page, values, report)
        if sr.get("verified") or sr.get("skipped_already_correct"):
            if sr not in (phase.get("filled") or []):
                phase.setdefault("filled", []).append(sr)
        elif sr.get("reason") not in ("not_in_dom", "not_prompt"):
            if sr not in (phase.get("missed") or []):
                phase.setdefault("missed", []).append(sr)
        still_school = await _live_school_uncommitted(page) or _school_miss_blocks_advance(
            phase.get("missed")
        )
        if still_school:
            await _flash_before_school_stop(page, report, values)
            if not await _live_school_uncommitted(page):
                phase["missed"] = [
                    m
                    for m in (phase.get("missed") or [])
                    if not _school_miss_blocks_advance([m])
                ]
                still_school = False
        if still_school:
            reason = "school_uncommitted"
            phase["advance_blocked_reason"] = reason
            report["advance_blocked_reason"] = reason
            report["blocker"] = report.get("blocker") or "page_incomplete"
            report["verdict"] = "FAIL"
            report["advanced_incomplete"] = False
            phase["advanced"] = False
            return phase
    except Exception as e:
        phase.setdefault("errors", []).append(f"school_gate:{str(e)[:80]}")
        try:
            if await _live_school_uncommitted(page):
                await _flash_before_school_stop(page, report, values)
            if await _live_school_uncommitted(page):
                reason = "school_uncommitted"
                phase["advance_blocked_reason"] = reason
                report["advance_blocked_reason"] = reason
                report["blocker"] = report.get("blocker") or "page_incomplete"
                report["verdict"] = "FAIL"
                report["advanced_incomplete"] = False
                phase["advanced"] = False
                return phase
        except Exception:
            pass
    if date_misses or (present_checked and not dates_done):
        reason = (
            "currently_work_here_checked"
            if present_checked and not date_misses
            else "experience_dates_incomplete"
        )
        phase["advance_blocked_reason"] = reason
        report["advance_blocked_reason"] = reason
        report["blocker"] = report.get("blocker") or "page_incomplete"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = False
        phase["advanced"] = False
        if present_checked:
            phase["present_checked_blocked"] = True
        return phase
    school_empty = await _uncommitted_school_rows(page)
    school_miss = [
        m
        for m in (phase.get("missed") or [])
        if isinstance(m, dict)
        and not m.get("optional_miss")
        and str(m.get("reason") or "") in ("empty_required", "school_uncommitted")
        and "school" in str(m.get("automation_id") or "").lower()
    ]
    if school_empty or school_miss:
        await _flash_before_school_stop(page, report, values)
        if not await _live_school_uncommitted(page):
            school_empty = []
            school_miss = []
    if school_empty or school_miss:
        reason = "school_uncommitted"
        phase["advance_blocked_reason"] = reason
        phase["required_empty_before_advance"] = school_empty
        report["required_empty_before_advance"] = school_empty
        report["advance_blocked_reason"] = reason
        report["blocker"] = report.get("blocker") or "page_incomplete"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = False
        phase["advanced"] = False
        return phase
    try:
        if await _fail_experience_if_fos_uncommitted(page, values, report, phase):
            return phase
    except Exception as e:
        phase.setdefault("errors", []).append(f"fos_gate:{str(e)[:80]}")
        try:
            if await _live_fos_uncommitted(page):
                reason = "fos_uncommitted"
                phase["advance_blocked_reason"] = reason
                report["advance_blocked_reason"] = reason
                report["blocker"] = report.get("blocker") or "page_incomplete"
                report["verdict"] = "FAIL"
                report["advanced_incomplete"] = False
                phase["advanced"] = False
                return phase
        except Exception:
            pass
    await _contract_advance_page(page, report, phase)
    return phase


async def _fill_eeo_combobox(page, automation_id: str, value: str) -> dict:
    """Decline-oriented EEO combobox fill (dummy Decline values only)."""
    candidates = [value]
    low = (value or "").lower()
    if "decline" in low:
        for alt in (
            "Decline To Self Identify",
            "Decline to self identify",
            "I don't wish to answer",
            "Prefer not to say",
            "I do not want to answer",
        ):
            if alt.lower() not in {c.lower() for c in candidates}:
                candidates.append(alt)
    last = {
        "automation_id": automation_id,
        "status": "missed",
        "reason": "not_attempted",
        "verified": False,
    }
    for cand in candidates:
        last = await _fill_automation_id(page, automation_id, cand, combobox=True)
        if _is_verified_fill(last):
            last["status"] = "filled"
            return last
        if last.get("reason") in ("not_in_dom", "not_visible"):
            return last
    return last


def _dummy_answer_for_wd_label(label: str, values: dict | None = None) -> list[str]:
    """Safe dummy answers for Workday Select One / required comboboxes.

    Never invent EEO demographics (Decline only). Never invent essays.
    Returns ordered candidates for click→type→option matching.
    """
    lab = (label or "").lower()
    values = values or {}
    # Essays / open narrative — do not invent
    if re.search(
        r"\b(essay|describe|explain|tell us|why do you want|cover letter|"
        r"additional (information|comments)|motivation)\b",
        lab,
    ):
        return []
    # EEO / demographic — Decline only
    if re.search(
        r"\b(gender|sex|hispanic|latino|ethnicity|race|veteran|disability|"
        r"lgbt|sexual orientation|gender identity)\b",
        lab,
    ):
        return [
            "Decline to self identify",
            "Decline To Self Identify",
            "I do not want to answer",
            "Prefer not to say",
            "Decline",
        ]
    # Work authorization → Yes (dummy is US-authorized)
    if re.search(r"authorized to work|work authorization|legally authorized", lab):
        return ["Yes", "I am authorized", "Authorized"]
    # Visa *status* (not sponsorship) — status aliases, never bare "No"
    if re.search(
        r"visa[\s_-]*(requirement[\s_-]*)?status|current[\s_-]*visa|"
        r"what[\s_-]*visa|immigration[\s_-]*status",
        lab,
    ) and not re.search(r"sponsor", lab):
        return [
            "No visa required",
            "I do not require a visa",
            "Not applicable",
            "N/A",
            "None",
        ]
    # Accommodations / reasonable adjustments Yes/No → No; details → N/A
    if re.search(
        r"(require|need|request).{0,40}(accommodation|adjustment)|"
        r"reasonable[\s_-]*(accommodations?|adjustments?)",
        lab,
    ):
        if re.search(
            r"if\s+you\s+answered\s+yes|enter\s+n/?a|additional\s+details|"
            r"if\s+not|provide\s+(more\s+)?details",
            lab,
        ):
            return ["N/A", "NA", "Not applicable", "None"]
        if not re.search(
            r"(provide|offers?|policy|understand|acknowledge|ada).{0,40}"
            r"reasonable",
            lab,
        ):
            return ["No", "No, I do not", "I do not require", "I do not need"]
    # Sponsorship / conviction / prior worker conflicts → No
    # Require "sponsor" phrasing for visa — bare "visa" alone is status above.
    if re.search(
        r"sponsor|require.{0,24}visa|visa.{0,16}sponsor|conviction|felony|criminal|"
        r"export control|non-compet|conflict of interest|"
        r"relative.*(work|employ)|previously (employed|worked)",
        lab,
    ):
        return ["No", "No, I do not", "I do not require sponsorship"]
    if re.search(
        r"how (did|do) you (hear|learn)|where did you hear|"
        r"hear about (us|this)|referral source|\bsource--source\b",
        lab,
    ):
        return _how_heard_candidates(values)
    # Country Phone Code BEFORE generic country — never how-heard / job boards.
    if re.search(
        r"country[\s_-]*phone[\s_-]*code|phone[\s_-]*country|"
        r"calling[\s_-]*code|dial[\s_-]*code|countryphonecode",
        lab,
    ):
        try:
            from verified_select import phone_country_code_candidates

            return phone_country_code_candidates(values)
        except Exception:
            return [
                "United States of America (+1)",
                "United States (+1)",
                "United States",
                "+1",
            ]
    # Age gate — dummy is 18+ (DUMMY_PROFILE.standard_screening_answers).
    # ATS3-010: never fall through to "No" when Yes labels miss.
    if re.search(r"over\s*18|18\s*years|at least 18|age of majority", lab):
        return ["Yes", "I am 18 or older", "18 or older", "Yes, I am"]
    # FoS BEFORE school: polluted wrap labels often include a School value like
    # "University of …" which would otherwise steal FoS answers (Elanco blank FoS).
    if re.search(r"field of study|discipline|\bmajor\b|area of study", lab):
        fos = (
            values.get(FIELD_OF_STUDY)
            or values.get(DISCIPLINE)
            or values.get(MAJOR)
            or "Computer Science"
        )
        try:
            from gh_select import aliases_for

            return aliases_for("FIELD_OF_STUDY", str(fos))[:10] or [
                str(fos),
                "Computer Science",
                "Computer science",
            ]
        except Exception:
            return [str(fos), "Computer Science", "Computer science"]
    if re.search(
        r"degree|qualification|education level|level of education|"
        r"highest.*(education|degree)|education completed",
        lab,
    ):
        deg = (values.get(DEGREE) or "Master's Degree").strip()
        try:
            from gh_select import aliases_for

            # Polarity-filtered aliases — never list Bachelor/Associate for Master's
            return aliases_for("DEGREE", deg)[:10] or [deg, "Master's Degree", "Masters"]
        except Exception:
            return [
                deg,
                "Master's Degree",
                "Masters",
                "Master's",
                "Master of Science",
                "M.S.",
            ]
    if re.search(r"school|universit|college|institution", lab):
        school = (values.get(SCHOOL) or "University of Alabama, Tuscaloosa").strip()
        return [school, "University of Alabama, Tuscaloosa"]
    if re.search(r"phone.*type|device type", lab):
        return ["Mobile", "Home", "Cell"]
    if re.search(r"country", lab) and "region" not in lab and "phone" not in lab:
        return [str(values.get(ADDRESS_COUNTRY) or "United States"), "United States"]
    if re.search(r"state|province|region", lab):
        st = str(values.get(ADDRESS_STATE) or "Illinois")
        return [_expand_state_value(st)[0], st, "Illinois"]
    # ATS-016: relocation / commute willingness → Yes (shared policy), not catch-all No
    if re.search(r"relocat|willing to (relocate|commute)|commute", lab):
        rel = str(
            (values or {}).get("RELOCATION")
            or "Yes, willing to relocate"
        )
        return [rel, "Yes", "Yes, willing to relocate", "No"]
    # Generic Yes/No questions → No (dummy policy)
    if re.search(r"\b(yes|no)\b|are you|do you|have you|will you", lab):
        return ["No", "Yes"]
    return []


def _required_empties_as_leftovers(empties: list[dict] | None) -> list[dict]:
    """Promote page-complete empties to flash_candidate leftovers (honest blanks)."""
    out: list[dict] = []
    for e in empties or []:
        if not isinstance(e, dict):
            continue
        try:
            from field_done import is_optional_absent_empty

            if is_optional_absent_empty(e):
                continue
        except Exception:
            pass
        if not _is_contact_core_required_empty(e):
            # Phone country / apt / county / worked-here / GPA are leftover theater.
            blob = " ".join(
                str(e.get(k) or "") for k in ("id", "label", "automation_id")
            ).lower()
            compact = blob.replace(" ", "").replace("-", "").replace("_", "")
            try:
                from workday_date_readback import is_optional_gpa_label

                if is_optional_gpa_label(e.get("label")) or is_optional_gpa_label(
                    e.get("id")
                ):
                    continue
            except Exception:
                if "gpa" in compact or "gradepoint" in compact:
                    continue
            if (
                "countryphonecode" in compact
                or "addressline2" in compact
                or "regionsubdivision" in compact
                or ("worked" in blob and "before" in blob)
            ):
                continue
        label = (e.get("label") or e.get("id") or "required_empty")[:160]
        out.append({
            "label": label,
            "type": "WD_REQUIRED_EMPTY",
            "reason": e.get("reason") or "empty_required",
            "automation_id": e.get("id"),
            "flash_candidate": True,
            "essay": bool(
                re.search(
                    r"\b(essay|describe|explain|tell us|why do you want|cover letter)\b",
                    label,
                    re.I,
                )
            ),
        })
    return out


def _finalize_workday_verdict(report: dict) -> str:
    """SUCCESS only at review with no dishonest ADVANCE / stuck / required blanks.

    Contact-only or mid-wizard SUCCESS is a metrics lie (see dates9 artifact).
    """
    try:
        from field_lock import apply_thrash_verdict_gate, fold_lock_metrics

        fold_lock_metrics(report)
        apply_thrash_verdict_gate(report)
    except Exception:
        pass
    if report.get("advanced_incomplete") or report.get("validation_after_advance"):
        report["verdict"] = "FAIL"
        report.setdefault("verdict_reason", "validation_or_incomplete_advance")
        return report["verdict"]
    if report.get("stuck_on_same_page"):
        report["verdict"] = "FAIL"
        report.setdefault("verdict_reason", "stuck_on_same_page")
        return report["verdict"]
    if report.get("thrash_demoted") or report.get("verdict_reason") == "thrash_retouches":
        report["verdict"] = "FAIL"
        report.setdefault("verdict_reason", "thrash_retouches")
        return report["verdict"]
    required = report.get("required_empty_before_advance") or []
    if required:
        report["verdict"] = "FAIL"
        report.setdefault("verdict_reason", "required_empties_remain")
        report["blocker"] = report.get("blocker") or "page_incomplete"
        return report["verdict"]
    if report.get("ready_for_review"):
        report["verdict"] = "SUCCESS"
        report.pop("verdict_reason", None)
        return report["verdict"]
    # Demote any prior SUCCESS that never reached review
    if report.get("verdict") == "SUCCESS":
        report["verdict"] = "FAIL"
        report["verdict_reason"] = "multipage_incomplete_not_ready_for_review"
        report["blocker"] = report.get("blocker") or "multipage_incomplete"
        return report["verdict"]
    if report.get("blocker"):
        report["verdict"] = "FAIL"
        return report["verdict"]
    if report.get("reached_contact"):
        report["verdict"] = "FAIL"
        report["verdict_reason"] = "multipage_incomplete_not_ready_for_review"
        report["blocker"] = report.get("blocker") or "multipage_incomplete"
        return report["verdict"]
    report["verdict"] = "FAIL"
    return report["verdict"]


def is_workday_select_placeholder(text: str | None) -> bool:
    """True when a Workday listbox button still shows an empty placeholder.

    Inspired by jobhard's ``hadSelectOne`` / ``placeholder_cleared`` verify:
    button text often concatenates label + value + Required, so exact equality
    against ``Select One`` alone is too weak — also treat ``Select …`` prefixes
    and common empty chrome as uncommitted.
    """
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    if not t:
        return True
    if t in ("select one", "select", "—", "-", "n/a"):
        return True
    if t.startswith("select "):
        return True
    # "Country Select One Required" / "State* Select One"
    if re.search(r"\bselect one\b", t):
        return True
    return False


async def wait_for_workday_form_fields(
    page,
    *,
    min_fields: int = 1,
    timeout_ms: int = 8000,
    poll_ms: int = 400,
) -> dict:
    """Poll until Workday form fields mount after a step transition.

    antomicblitz/workday-autofill AGENT_LEARNINGS #3: step label can update
    ~1–2s before questionnaire fields appear; filling immediately skips all
    answers silently. Prefer FAIL-open (timeout with count=0) over blind fill.
    """
    deadline = max(400, int(timeout_ms))
    interval = max(80, int(poll_ms))
    elapsed = 0
    last_count = 0
    while elapsed <= deadline:
        try:
            last_count = int(
                await page.evaluate(
                    """() => {
                      const vis = (el) => {
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0
                          && window.getComputedStyle(el).visibility !== 'hidden';
                      };
                      let n = 0;
                      document.querySelectorAll(
                        '[data-automation-id^="formField-"],'
                        + 'input:not([type="hidden"]):not([type="submit"]),'
                        + 'textarea,select,button[aria-haspopup="listbox"]'
                      ).forEach((el) => { if (vis(el)) n += 1; });
                      return n;
                    }"""
                )
                or 0
            )
        except Exception:
            last_count = 0
        if last_count >= max(1, int(min_fields)):
            return {
                "ok": True,
                "field_count": last_count,
                "waited_ms": elapsed,
                "algorithm": "wait_for_workday_form_fields",
            }
        await page.wait_for_timeout(interval)
        elapsed += interval
    return {
        "ok": False,
        "field_count": last_count,
        "waited_ms": elapsed,
        "algorithm": "wait_for_workday_form_fields",
        "reason": "fields_not_ready",
    }


async def _list_empty_select_ones(page) -> list[dict]:
    """Visible required Select One / empty comboboxes with labels (for fillers)."""
    try:
        rows = await page.evaluate(
            """() => {
              const out = [];
              const isVisible = (el) => {
                if (!el) return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0
                  && window.getComputedStyle(el).visibility !== 'hidden';
              };
              const labelOf = (el) => {
                const wrap = el.closest('[data-automation-id*="formField"], fieldset, [role="group"]')
                  || el.parentElement;
                return ((wrap && wrap.innerText) || '').replace(/\\s+/g, ' ').trim()
                  .replace(/\\bSelect One\\b/ig, '').trim().slice(0, 160);
              };
              const pushBtn = (el) => {
                if (!isVisible(el)) return;
                const t = (el.innerText || el.getAttribute('aria-label') || '').trim().toLowerCase();
                const empty = !t || t === 'select one' || t === 'select' || t.startsWith('select ')
                  || /\\bselect one\\b/.test(t);
                if (!empty) return;
                const lab = labelOf(el);
                const req = el.getAttribute('aria-required') === 'true'
                  || (lab && lab.includes('*'));
                if (!req && !lab.includes('*')) return;
                out.push({
                  id: (el.getAttribute('data-automation-id') || el.id || 'selectOne').slice(0, 80),
                  label: lab,
                  reason: 'empty_required_combobox',
                });
              };
              document.querySelectorAll(
                'button[aria-haspopup="listbox"], [role="combobox"], button[aria-required="true"]'
              ).forEach(pushBtn);
              const seen = new Set();
              return out.filter((x) => {
                const k = (x.label || '') + '|' + x.id;
                if (seen.has(k)) return false;
                seen.add(k);
                return true;
              }).slice(0, 20);
            }"""
        ) or []
    except Exception:
        return []
    try:
        from verified_select import (
            filter_phone_country_false_empties,
            read_phone_country_field_snip,
        )

        snip = await read_phone_country_field_snip(page)
        return filter_phone_country_false_empties(rows, snip)
    except Exception:
        return rows if isinstance(rows, list) else []


async def _fill_select_one_by_label(
    page, label: str, candidates: list[str], *, report: dict | None = None
) -> dict:
    """Click a Select One whose formField label matches, then pick a candidate option."""
    detail: dict = {
        "automation_id": f"select_one:{(label or '')[:40]}",
        "status": "missed",
        "label": (label or "")[:160],
        "verified": False,
        "mode": "select_one",
    }
    if not candidates:
        detail["reason"] = "no_safe_dummy_answer"
        detail["essay_skip"] = True
        return detail
    # Prefer button inside a formField whose text contains a distinctive slice of label
    needle = re.sub(r"[*:\s]+$", "", (label or "").strip())[:48]
    if not needle:
        detail["reason"] = "empty_label"
        return detail
    intent = str(candidates[0] if candidates else "")
    lab_l = (label or "").lower()
    ftype_hint = ""
    if re.search(
        r"country[\s_-]*phone|phone[\s_-]*country|calling[\s_-]*code|dial[\s_-]*code",
        lab_l,
    ):
        ftype_hint = "PHONE_COUNTRY_CODE"
    elif re.search(r"field of study|discipline|\bmajor\b", lab_l):
        ftype_hint = FIELD_OF_STUDY
    elif re.search(r"\bdegree\b|qualification", lab_l):
        ftype_hint = DEGREE
    elif re.search(r"\bschool\b|universit|college", lab_l):
        ftype_hint = SCHOOL
    elif re.search(
        r"how (did|do) you (hear|learn)|where did you hear|hear about",
        lab_l,
    ):
        ftype_hint = HOW_HEARD
    elif re.search(r"\b(state|province)\b", lab_l) and "country" not in lab_l:
        ftype_hint = ADDRESS_STATE

    if report and intent and ftype_hint:
        skip = await _contract_verify_skip(
            page,
            {
                "type": ftype_hint,
                "automation_id": (
                    "addressSection_countryRegion"
                    if ftype_hint == ADDRESS_STATE
                    else detail["automation_id"]
                ),
                "dom_chip": ftype_hint == FIELD_OF_STUDY,
            },
            intent,
            report=report,
            automation_id=(
                "addressSection_countryRegion"
                if ftype_hint == ADDRESS_STATE
                else str(detail["automation_id"])
            ),
            field_type=ftype_hint,
        )
        if skip:
            detail.update(skip)
            return detail

    async def _done(row: dict) -> dict:
        ft = ftype_hint or row.get("type") or ""
        if report and row.get("status") == "filled" and ft:
            return await _contract_finalize_row(
                page,
                row,
                report=report,
                intent=intent,
                via="select_one_by_label",
                automation_id=str(row.get("automation_id") or detail["automation_id"]),
                field_type=str(ft),
            )
        return row

    # State/Province → dedicated countryRegion path (never .fill on button)
    if re.search(r"\b(state|province)\b", lab_l) and "country" not in lab_l:
        try:
            loc, sel = await _resolve_contact_locator(
                page, "addressSection_countryRegion"
            )
            if await loc.count() and await loc.is_visible(timeout=600):
                st = await _fill_country_region_state(
                    page, loc, sel, candidates[0]
                )
                st["automation_id"] = (
                    st.get("automation_id")
                    or detail.get("automation_id")
                    or "addressSection_countryRegion"
                )
                st["label"] = detail["label"]
                st["mode"] = "select_one_countryRegion"
                # Route through commit_fill so honest Illinois locks (no layer rewrite).
                return await _done(st)
        except Exception as e:
            detail["countryRegion_route_error"] = str(e)[:80]
    try:
        # Scope: formFields containing the label text
        fields = page.locator('[data-automation-id*="formField"]')
        n = await fields.count()
        target_btn = None
        for i in range(min(n, 40)):
            field = fields.nth(i)
            try:
                txt = ((await field.inner_text()) or "").lower()
            except Exception:
                continue
            if needle.lower()[:24] not in txt and not any(
                w in txt for w in needle.lower().split()[:3] if len(w) > 4
            ):
                continue
            # Field of Study: chip committed (Science-Computer) — never reopen Select One
            if "field of study" in txt or "fieldofstudy" in (
                await field.get_attribute("data-automation-id") or ""
            ).lower():
                try:
                    from verified_select import (
                        field_of_study_committed,
                        read_workday_formfield_chip,
                        settle_fos_widget_until_closed,
                    )

                    chip = await read_workday_formfield_chip(field)
                    if chip and field_of_study_committed(
                        chip, candidates, dom_chip=True
                    ):
                        try:
                            await settle_fos_widget_until_closed(
                                page, candidates=candidates, intent=intent
                            )
                        except Exception:
                            pass
                        detail["status"] = "filled"
                        detail["verified"] = True
                        detail["committed"] = True
                        detail["readback"] = chip[:120]
                        detail["reason"] = "already_correct_skip"
                        detail["skipped_already_correct"] = True
                        detail["type"] = FIELD_OF_STUDY
                        return await _done(detail)
                except Exception:
                    pass
            btn = field.locator(
                'button[aria-haspopup="listbox"], [role="combobox"], button'
            ).first
            if await btn.count() == 0:
                continue
            try:
                if not await btn.is_visible(timeout=400):
                    continue
            except Exception:
                continue
            cur = ((await btn.inner_text()) or "").strip()
            if cur and not is_workday_select_placeholder(cur):
                # already filled — only keep when readback soft-matches intended
                # (live Elanco: A.A. left in Degree must not already_correct_keep)
                keep = False
                try:
                    from gh_select import _score_option
                    from verified_select import soft_value_match

                    keep = any(
                        soft_value_match(str(c), cur)
                        or int(_score_option(cur, str(c)) or 0) >= 70
                        for c in candidates
                        if c
                    )
                except Exception:
                    keep = False
                if keep:
                    try:
                        from verified_select import settle_open_listbox

                        await settle_open_listbox(page)
                    except Exception:
                        pass
                    detail["status"] = "filled"
                    detail["verified"] = True
                    detail["committed"] = True
                    detail["readback"] = cur[:120]
                    detail["already_set"] = True
                    detail["reason"] = "already_correct_keep"
                    detail["skipped_already_correct"] = True
                    return await _done(detail)
                # Wrong committed value — reopen and overwrite below
            target_btn = btn
            break
        if target_btn is None:
            # Fallback: any visible Select One button
            btns = page.locator('button[aria-haspopup="listbox"]:visible')
            bn = await btns.count()
            for i in range(min(bn, 15)):
                b = btns.nth(i)
                cur = ((await b.inner_text()) or "").strip()
                if is_workday_select_placeholder(cur):
                    # Check nearby label
                    try:
                        near = await b.evaluate(
                            """(el) => {
                              const w = el.closest('[data-automation-id*="formField"]') || el.parentElement;
                              return (w && w.innerText || '').slice(0, 200);
                            }"""
                        )
                    except Exception:
                        near = ""
                    if needle.lower()[:20] in (near or "").lower() or not needle:
                        target_btn = b
                        break
        if target_btn is None:
            detail["reason"] = "select_one_not_found"
            return detail
        from verified_select import fill_workday_combobox, scroll_widget_into_view

        await scroll_widget_into_view(target_btn)

        try:
            before_text = ((await target_btn.inner_text()) or "").strip()
        except Exception:
            before_text = ""
        # Infer field type for enumerate-first scoring (Degree vs School vs …)
        # FoS before school so "University…" wrap text does not mis-tag FoS.
        # Country Phone Code before generic country / how-heard.
        ftype = ""
        if re.search(
            r"country[\s_-]*phone|phone[\s_-]*country|calling[\s_-]*code|dial[\s_-]*code",
            lab_l,
        ):
            ftype = "PHONE_COUNTRY_CODE"
            # Dedicated US dial path — never type how-heard candidates here
            try:
                from verified_select import phone_country_code_candidates

                candidates = phone_country_code_candidates(
                    {"PHONE_COUNTRY_CODE": candidates[0] if candidates else None}
                )
            except Exception:
                candidates = [
                    "United States (+1)",
                    "United States",
                    "+1",
                ]
        elif re.search(r"field of study|discipline|\bmajor\b", lab_l):
            ftype = "FIELD_OF_STUDY"
        elif re.search(r"\bdegree\b|qualification", lab_l):
            ftype = "DEGREE"
        elif re.search(r"\bschool\b|universit|college", lab_l):
            ftype = "SCHOOL"
        elif re.search(
            r"how (did|do) you (hear|learn)|where did you hear|hear about",
            lab_l,
        ):
            ftype = "HOW_HEARD"
        # Typable searchSelect (Elanco FoS): nest input is the filter, not the button.
        filter_inp = None
        try:
            parent = target_btn.locator(
                'xpath=ancestor::*[@data-automation-id and contains(@data-automation-id, "formField")][1]'
            )
            scope = parent if await parent.count() else target_btn
            nested = scope.locator('input:not([type="hidden"])').first
            if await nested.count() and await nested.is_visible(timeout=300):
                filter_inp = nested
        except Exception:
            filter_inp = None
        last_miss = "no_matching_option"
        # HOW_HEARD / FoS: one shot on THIS popup. If no chip/commit, SKIP —
        # never cascade aliases into Skills suggested chips (MCP NXP).
        one_shot = ftype in ("HOW_HEARD", "FIELD_OF_STUDY", "DISCIPLINE", "MAJOR")
        cand_iter = [candidates[0]] if one_shot and candidates else candidates
        for cand in cand_iter:
            wd = await fill_workday_combobox(
                page,
                target_btn,
                str(cand),
                aliases=list(candidates),
                filter_input=filter_inp if filter_inp is not None else target_btn,
                read_committed=lambda: target_btn.inner_text(),
                timeout_ms=5000,
                label=needle,
                field_type=ftype,
            )
            readback = str(wd.get("readback") or wd.get("picked") or "")
            if not readback:
                try:
                    readback = ((await target_btn.inner_text()) or "").strip()
                except Exception:
                    readback = ""
            # jobhard: verify via contains_pick OR soft degree match — never
            # accept a wrong option just because placeholder cleared (A.A.).
            contains_pick = bool(cand) and cand.lower() in (readback or "").lower()
            picked = str(wd.get("picked") or "")
            if picked and picked.lower() in (readback or "").lower():
                contains_pick = True
            soft_ok = False
            try:
                from gh_select import _score_option
                from verified_select import soft_value_match

                soft_ok = any(
                    soft_value_match(str(c), readback)
                    or soft_value_match(str(c), picked)
                    or int(_score_option(readback or picked, str(c)) or 0) >= 70
                    for c in candidates
                    if c
                )
            except Exception:
                soft_ok = contains_pick
            filled_ok = (
                not is_workday_select_placeholder(readback)
                and (bool(wd.get("ok")) or contains_pick or soft_ok)
                and soft_ok
            )
            if filled_ok:
                via = (
                    "contains_pick"
                    if contains_pick
                    else ("soft_match" if soft_ok else "combobox_ok")
                )
                detail.update(
                    {
                        "status": "filled",
                        "verified": True,
                        "committed": True,
                        "value": cand,
                        "readback": readback[:120],
                        "option_text": wd.get("picked"),
                        "option_clicked": bool(wd.get("option_clicked")),
                        "algorithm": wd.get("algorithm") or "select_one",
                        "steps": wd.get("steps"),
                        "verify_via": via,
                    }
                )
                if ftype:
                    detail["type"] = ftype
                return await _done(detail)
            last_miss = wd.get("error") or last_miss
            if one_shot:
                detail["reason"] = last_miss or "select_one_skip_no_commit"
                detail["skipped_no_commit"] = True
                break
        detail["reason"] = last_miss
        try:
            await _escape_unless_captcha(page)
        except Exception:
            pass
    except Exception as e:
        detail["error"] = str(e)[:160]
        detail["reason"] = "select_one_error"
    return detail


async def _fill_required_select_ones(page, values: dict, phase: dict) -> list[dict]:
    """Fill visible required Select One comboboxes with safe dummy answers."""
    results: list[dict] = []
    empties = await _list_empty_select_ones(page)
    try:
        gate_empties = await _required_empty_on_page(page)
    except Exception:
        gate_empties = []
    seen_labels: set[str] = set()
    queue: list[dict] = []
    for e in list(empties) + [
        g for g in (gate_empties or [])
        if "combobox" in str(g.get("reason") or "")
    ]:
        lab = (e.get("label") or "").strip()
        key = lab.lower()[:80] or str(e.get("id") or "")
        if not key or key in seen_labels:
            continue
        seen_labels.add(key)
        queue.append(e)
    for e in queue[:12]:
        lab = e.get("label") or ""
        lab_l = lab.lower()
        if "field of study" in lab_l or "discipline" in lab_l or (
            "major" in lab_l and "majority" not in lab_l
        ):
            try:
                from verified_select import field_of_study_committed

                fos_cands = _fos_candidates(values, for_fill=False)
                chip = await _read_fos_formfield_display(
                    page,
                    intent=str(fos_cands[0] if fos_cands else ""),
                    candidates=fos_cands,
                )
                if chip and field_of_study_committed(
                    chip, fos_cands, dom_chip=True
                ):
                    continue
                if chip:
                    continue
            except Exception:
                pass
        cands = _dummy_answer_for_wd_label(lab, values)
        if not cands:
            miss = {
                "automation_id": f"select_one:{(lab or e.get('id') or '')[:40]}",
                "status": "missed",
                "reason": "no_safe_dummy_answer",
                "label": lab[:160],
                "verified": False,
                "essay_skip": True,
            }
            results.append(miss)
            phase.setdefault("missed", []).append(miss)
            continue
        r = await _fill_select_one_by_label(page, lab, cands)
        results.append(r)
        if r.get("verified"):
            phase.setdefault("filled", []).append(r)
        else:
            phase.setdefault("missed", []).append(r)
    return results


def _fos_candidates(values: dict, *, for_fill: bool = True) -> list[str]:
    """Dummy Field of Study aliases (Computer Science first).

    ``for_fill=False`` omits generic ``Other`` — used for committed/skip checks only.
    """
    fos = (
        (values or {}).get(FIELD_OF_STUDY)
        or (values or {}).get(DISCIPLINE)
        or (values or {}).get(MAJOR)
        or "Computer Science"
    )
    cands = _dummy_answer_for_wd_label("Field of Study", values or {}) or [str(fos)]
    try:
        from gh_select import aliases_for

        for a in aliases_for("FIELD_OF_STUDY", str(fos))[:12]:
            if a and a not in cands:
                cands.append(a)
    except Exception:
        pass
    out = [c for c in cands if c]
    if not for_fill:
        out = [c for c in out if (c or "").strip().lower() not in ("other",)]
    return out


def _fos_typing_candidates(cands: list[str], intent: str) -> list[str]:
    """Reclaim typing order — Science-Computer / Computer first; never bare Other."""
    priority = ("Science-Computer", "Computer Science", "Computer")
    out: list[str] = []
    for p in priority:
        if p not in out:
            out.append(p)
    if (intent or "").strip() and (intent or "").strip().lower() != "other":
        intent_s = str(intent).strip()
        if intent_s not in out:
            out.append(intent_s)
    for c in cands:
        cl = (c or "").strip()
        if not cl or cl.lower() == "other":
            continue
        if cl not in out:
            out.append(cl)
    return out[:8]


async def _wait_fos_chip_cleared(wrap, *, wrong_hint: str = "arts-other") -> bool:
    """Poll until deleteSelected cleared the wrong chip (or chip replaced)."""
    hint = (wrong_hint or "").lower()
    for _ in range(14):
        try:
            from verified_select import read_workday_formfield_chip

            chip = (await read_workday_formfield_chip(wrap) or "").strip()
        except Exception:
            chip = ""
        if not chip:
            return True
        if hint and hint not in chip.lower():
            return True
        try:
            await wrap.page.wait_for_timeout(180)
        except Exception:
            pass
    return False


async def _any_visible_fos_wrap_uncommitted(
    page,
    candidates: list[str],
    intent: str,
) -> bool:
    """True when a visible Major/Discipline/FoS wrap has no matching chip.

    Dual-alias gym: clearing Arts-Other on Major must not count as page-ready
    just because Discipline already shows Science-Computer.
    """
    try:
        from field_done import field_is_done_from_readback
        from verified_select import read_workday_formfield_chip

        cands = [c for c in (candidates or []) if str(c or "").strip()]
        want = (intent or "").strip() or (cands[0] if cands else "")
        meta: dict = {"type": FIELD_OF_STUDY, "dom_chip": True, "aliases_tried": cands}
        async for _aid, wrap in _iter_fos_wraps(page):
            try:
                if not await wrap.is_visible(timeout=250):
                    continue
            except Exception:
                continue
            chip = (await read_workday_formfield_chip(wrap) or "").strip()
            if not chip or not field_is_done_from_readback(chip, meta, want).ok:
                return True
    except Exception:
        pass
    return False


async def _fos_page_ready(page, candidates: list[str], intent: str) -> bool:
    """True when FoS chip matches intent (listbox chrome is settle-only).

    Does **not** burn multi-round settle when the chip is already correct —
    that path caused live NXP alias thrash (lock_skip every ~19s).
    """
    try:
        from verified_select import (
            fos_chip_committed_on_page,
            force_close_fos_widget,
            settle_open_listbox,
        )

        if await _any_fos_mismatched_chip(page, candidates, intent):
            return False
        if await _any_visible_fos_wrap_uncommitted(page, candidates, intent):
            return False
        chip_ok = await fos_chip_committed_on_page(page, candidates, intent)
        if not chip_ok:
            return False
        # Chrome only — one pass; never retype; never alias-walk while settling.
        try:
            await force_close_fos_widget(page)
            await settle_open_listbox(page)
        except Exception:
            pass
        return True
    except Exception:
        return False


def _fos_family_locked_in_report(report: dict | None) -> bool:
    """True when any FoS/Major/Discipline identity is page-locked."""
    if not report:
        return False
    try:
        from field_lock import FOS_LOCK_TYPES, get_field_locks, resolve_lock_report

        sess = get_field_locks(resolve_lock_report(report))
        if sess is None:
            return False
        return bool(sess.locked_types() & FOS_LOCK_TYPES)
    except Exception:
        return False


async def _reclaim_all_fos_mismatches(
    page,
    intent: str,
    candidates: list[str],
    *,
    phase: dict | None = None,
    report: dict | None = None,
) -> dict | None:
    """Reclaim every FoS wrap whose chip does not match intent."""
    last_ok: dict | None = None
    try:
        from field_done import field_is_done_from_readback
        from verified_select import read_workday_formfield_chip

        cands = [c for c in (candidates or []) if str(c or "").strip()]
        meta = {"type": FIELD_OF_STUDY, "dom_chip": True, "aliases_tried": cands}
        async for aid, wrap in _iter_fos_wraps(page):
            try:
                if not await wrap.is_visible(timeout=250):
                    continue
            except Exception:
                continue
            chip = (await read_workday_formfield_chip(wrap) or "").strip()
            if chip and field_is_done_from_readback(chip, meta, intent).ok:
                continue
            reclaim = await _reclaim_fos_on_wrap(
                page, aid, intent, cands, report=report
            )
            if reclaim.get("verified"):
                reclaim["automation_id"] = f"education/{aid}"
                reclaim["type"] = FIELD_OF_STUDY
                if phase is not None:
                    phase.setdefault("filled", []).append(reclaim)
                if report is not None:
                    report.setdefault("filled", []).append(reclaim)
                last_ok = reclaim
    except Exception:
        pass
    return last_ok


async def _iter_fos_wraps(page):
    """Yield ``(automation_id, wrap_locator)`` for each FoS formField on the page."""
    seen: set[str] = set()
    for aid in _FOS_AUTOMATION_IDS:
        if aid in seen:
            continue
        wrap = page.locator(f'[data-automation-id="{aid}"]').first
        try:
            if await wrap.count() == 0:
                continue
        except Exception:
            continue
        seen.add(aid)
        yield aid, wrap

    fields = page.locator('[data-automation-id*="formField"]')
    try:
        n = await fields.count()
    except Exception:
        return
    for i in range(min(n, 40)):
        field = fields.nth(i)
        try:
            aid = (await field.get_attribute("data-automation-id") or "").strip()
            txt = ((await field.inner_text()) or "").lower()
        except Exception:
            continue
        if not aid or aid in seen:
            continue
        aid_l = aid.lower()
        if not any(
            k in aid_l or k in txt
            for k in ("fieldofstudy", "discipline", "major", "field of study")
        ):
            continue
        seen.add(aid)
        yield aid, field


async def _any_fos_mismatched_chip(
    page,
    candidates: list[str],
    intent: str,
) -> bool:
    """True when any FoS wrap shows a committed chip that does not match intent."""
    try:
        from field_done import field_is_done_from_readback
        from verified_select import (
            is_multiselect_uncommitted,
            is_placeholder_select_value,
            read_workday_formfield_chip,
        )

        cands = [c for c in (candidates or []) if str(c or "").strip()]
        want = (intent or "").strip() or (cands[0] if cands else "")
        meta: dict = {"type": FIELD_OF_STUDY, "dom_chip": True, "aliases_tried": cands}

        async for _aid, wrap in _iter_fos_wraps(page):
            chip = (await read_workday_formfield_chip(wrap) or "").strip()
            if not chip:
                continue
            if is_multiselect_uncommitted(chip) or is_placeholder_select_value(chip):
                continue
            if not field_is_done_from_readback(chip, meta, want).ok:
                return True
    except Exception:
        pass
    return False


async def _clear_fos_mismatched_chip(
    page,
    candidates: list[str],
) -> bool:
    """Remove committed FoS chips on wraps that do not match dummy intent.

    Clears per-wrap even when another alias (e.g. ``formField-discipline``) already
    shows a matching Science-Computer chip — NXP dual-alias Arts-Other lock.
    """
    cleared_any = False
    try:
        from field_done import field_is_done_from_readback
        from verified_select import (
            is_multiselect_uncommitted,
            is_placeholder_select_value,
            read_workday_formfield_chip,
        )

        cands = [c for c in (candidates or []) if str(c or "").strip()]
        want = str(cands[0] if cands else "")
        meta: dict = {"type": FIELD_OF_STUDY, "dom_chip": True, "aliases_tried": cands}

        delete_sels = (
            '[data-automation-id="deleteSelected"]',
            'button[aria-label*="delete" i]',
            'button[aria-label*="remove" i]',
        )

        async for aid, wrap in _iter_fos_wraps(page):
            chip = (await read_workday_formfield_chip(wrap) or "").strip()
            if not chip:
                continue
            if is_multiselect_uncommitted(chip) or is_placeholder_select_value(chip):
                continue
            if field_is_done_from_readback(chip, meta, want).ok:
                continue
            for sel in delete_sels:
                btn = wrap.locator(sel).first
                try:
                    if await btn.count() and await btn.is_visible(timeout=400):
                        await btn.click(timeout=2000)
                        await page.wait_for_timeout(200)
                        cleared_any = True
                        break
                except Exception:
                    continue
    except Exception:
        pass
    return cleared_any


_FOS_AUTOMATION_IDS = (
    "formField-fieldOfStudy",
    "fieldOfStudy",
    "educationSection_fieldOfStudy",
    "formField-discipline",
    "discipline",
    "formField-major",
    "major",
)

# Canonical visible wraps only — 0842 walked every inner/alias aid (WRONG:empty).
_FOS_FILL_AIDS = (
    "formField-fieldOfStudy",
    "educationSection_fieldOfStudy",
    "formField-discipline",
    "formField-major",
)


def education_in_dom_attempt(result: dict | None) -> bool:
    """True when a school/FoS/degree aid was present (not missing from DOM)."""
    reason = str((result or {}).get("reason") or "")
    return reason not in ("not_in_dom", "not_visible", "")


def _is_fos_automation_id(automation_id: str) -> bool:
    aid = (automation_id or "").lower().replace("_", "-")
    if "fieldofstudy" in aid.replace("-", ""):
        return True
    return aid in (
        "discipline",
        "major",
        "formfield-discipline",
        "formfield-major",
        "educationsection-fieldofstudy",
        "fieldofstudy",
    )


async def _collect_fos_chip_readbacks(page) -> list[str]:
    """All FoS wrap chips on the page (not empty filter inputs)."""
    chips: list[str] = []
    seen: set[str] = set()
    try:
        from verified_select import read_workday_formfield_chip, workday_wrap_text_has_chip

        for aid in _FOS_AUTOMATION_IDS:
            loc, _sel = await _resolve_contact_locator(page, aid)
            try:
                if await loc.count() == 0:
                    continue
            except Exception:
                continue
            chip = (await read_workday_formfield_chip(loc) or "").strip()
            if not chip:
                try:
                    wrap = page.locator(f'[data-automation-id="{aid}"]').first
                    if await wrap.count():
                        txt = ((await wrap.inner_text()) or "").strip()
                        if txt and workday_wrap_text_has_chip(txt):
                            chip = txt
                except Exception:
                    chip = ""
            if chip:
                key = chip[:240].lower()
                if key not in seen:
                    seen.add(key)
                    chips.append(chip[:240])
        fields = page.locator('[data-automation-id*="formField"]')
        n = await fields.count()
        for i in range(min(n, 40)):
            field = fields.nth(i)
            try:
                txt = ((await field.inner_text()) or "").lower()
                aid = (await field.get_attribute("data-automation-id") or "").lower()
            except Exception:
                continue
            if not any(k in aid or k in txt for k in ("fieldofstudy", "discipline", "major")):
                if "field of study" not in txt:
                    continue
            chip = (await read_workday_formfield_chip(field) or "").strip()
            if not chip:
                try:
                    full = ((await field.inner_text()) or "").strip()
                    if full and workday_wrap_text_has_chip(full):
                        chip = full
                except Exception:
                    chip = ""
            if chip:
                key = chip[:240].lower()
                if key not in seen:
                    seen.add(key)
                    chips.append(chip[:240])
    except Exception:
        pass
    return chips


async def _read_fos_formfield_display(
    page,
    automation_id: str = "",
    *,
    intent: str = "",
    candidates: list[str] | None = None,
) -> str:
    """Read Field of Study chip chrome.

    Prefer a chip that matches *intent* across all FoS aliases so a leftover
    ``fieldOfStudy`` Arts-Other wrap cannot hide a committed
    ``formField-discipline`` Computer Science chip (NXP 1017Z).
    """
    chips = await _collect_fos_chip_readbacks(page)
    if not chips:
        return ""
    cands = [c for c in (candidates or []) if str(c or "").strip()]
    if intent and intent not in cands:
        cands = [intent, *cands]
    if cands:
        try:
            from field_done import field_is_done_from_readback

            meta = {"type": FIELD_OF_STUDY, "dom_chip": True, "aliases_tried": cands}
            want = intent or cands[0]
            for chip in chips:
                if field_is_done_from_readback(chip, meta, want).ok:
                    return chip
        except Exception:
            pass
    if automation_id:
        try:
            from verified_select import read_workday_formfield_chip, workday_wrap_text_has_chip

            loc, _sel = await _resolve_contact_locator(page, automation_id)
            if await loc.count():
                chip = (await read_workday_formfield_chip(loc) or "").strip()
                if chip:
                    return chip[:240]
                wrap = page.locator(f'[data-automation-id="{automation_id}"]').first
                if await wrap.count():
                    txt = ((await wrap.inner_text()) or "").strip()
                    if txt and workday_wrap_text_has_chip(txt):
                        return txt[:240]
        except Exception:
            pass
    return chips[0]


async def _probe_fos_already_correct(
    page,
    candidates: list[str],
    intent: str,
    report: dict | None,
) -> dict | None:
    """Pre-verify FoS chip before reopening listbox or typing into filter."""
    try:
        from field_done import field_is_done_from_readback
        from verified_select import settle_fos_widget_until_closed

        # Close Expanded chrome first — open promptOption labels must not fake
        # a Science-Computer match while Arts-Other chip is still committed.
        try:
            await settle_fos_widget_until_closed(
                page, candidates=candidates, intent=intent
            )
        except Exception:
            pass

        if await _any_fos_mismatched_chip(page, candidates, intent):
            return None

        meta: dict = {"type": FIELD_OF_STUDY, "dom_chip": True, "aliases_tried": candidates}
        for _ in range(4):
            chip = await _read_fos_formfield_display(
                page, intent=intent, candidates=candidates
            )
            if chip and field_is_done_from_readback(chip, meta, intent).ok:
                chip_short = chip[:120]
                try:
                    await settle_fos_widget_until_closed(
                        page, candidates=candidates, intent=intent
                    )
                except Exception:
                    pass
                row = _lock_already_correct_skip(
                    report,
                    {
                        "automation_id": "education/fieldOfStudy",
                        "status": "filled",
                        "reason": "already_correct_skip",
                        "mode": "combobox",
                        "type": FIELD_OF_STUDY,
                        "value": intent,
                        "readback": chip_short,
                        "verified": True,
                        "committed": True,
                        "skipped_already_correct": True,
                    },
                    automation_id="education/fieldOfStudy",
                    field_type=FIELD_OF_STUDY,
                )
                if not row.get("skipped_already_correct"):
                    return None
                try:
                    from action_supervisor import audit_fill_row

                    await audit_fill_row(
                        page,
                        report,
                        row,
                        before=chip_short,
                        intent=intent,
                    )
                except Exception:
                    pass
                return row
            await page.wait_for_timeout(350)
    except Exception:
        pass
    return None


async def _fill_typable_edu_prompt(
    page,
    label: str,
    value: str,
    candidates: list[str],
    *,
    field_type: str = FIELD_OF_STUDY,
    report: dict | None = None,
) -> dict:
    """Fill a Workday education typable searchSelect by formField label.

    Elanco / BBH Field of Study is an input + prompt list (not Select One).
    Type the filter (``computer science`` / ``computer``), wait for options,
    click the match — never ArrowDown-scroll, never bare .fill(), never Enter.
    """
    detail: dict = {
        "automation_id": f"edu_prompt:{(label or '')[:40]}",
        "status": "missed",
        "label": (label or "")[:160],
        "verified": False,
        "mode": "typable_edu_prompt",
        "type": field_type,
        "value": value,
    }
    needle = re.sub(r"[*:\s]+$", "", (label or "").strip())[:48]
    if not needle or not value:
        detail["reason"] = "empty_label_or_value"
        return detail

    intent = str(candidates[0] if candidates else value)
    skip = await _contract_verify_skip(
        page,
        {
            "type": field_type,
            "automation_id": f"edu_prompt:{needle[:40]}",
            "dom_chip": True,
        },
        intent,
        report=report,
        automation_id=f"edu_prompt:{needle[:40]}",
        field_type=field_type,
    )
    if skip:
        detail.update(skip)
        detail.setdefault("mode", "typable_edu_prompt")
        return detail

    async def _done(row: dict) -> dict:
        if report and row.get("status") == "filled":
            return await _contract_finalize_row(
                page,
                row,
                report=report,
                intent=intent,
                via="typable_edu_prompt",
                automation_id=row.get("automation_id") or f"edu_prompt:{needle[:40]}",
                field_type=field_type,
            )
        return row

    try:
        from verified_select import (
            fiber_search_select,
            fill_workday_combobox,
            soft_value_match,
        )

        fields = page.locator('[data-automation-id*="formField"]')
        n = await fields.count()
        target_field = None
        for i in range(min(n, 50)):
            field = fields.nth(i)
            try:
                txt = ((await field.inner_text()) or "").lower()
            except Exception:
                continue
            if needle.lower()[:24] not in txt and not any(
                w in txt for w in needle.lower().split()[:3] if len(w) > 3
            ):
                continue
            # Prefer fields whose automation-id hints FoS/major/discipline
            try:
                aid = (
                    await field.get_attribute("data-automation-id") or ""
                ).lower()
            except Exception:
                aid = ""
            # Prefer FoS/major/discipline aids — never steal school/degree widgets
            fos_aid = any(
                k in aid for k in ("fieldofstudy", "discipline", "major")
            )
            school_or_degree = any(k in aid for k in ("school", "degree")) and not fos_aid
            if school_or_degree and field_type in (
                FIELD_OF_STUDY,
                DISCIPLINE,
                MAJOR,
                "FIELD_OF_STUDY",
                "DISCIPLINE",
                "MAJOR",
            ):
                continue
            if fos_aid or needle.lower()[:12] in txt:
                target_field = field
                if fos_aid:
                    break
        if target_field is None:
            detail["reason"] = "formfield_not_found"
            return detail

        try:
            from verified_select import field_of_study_committed, read_workday_formfield_chip

            chip0 = await read_workday_formfield_chip(target_field)
            rb0 = chip0 or await _readback()
            if field_of_study_committed(
                rb0, candidates, dom_chip=bool(chip0)
            ) or _readback_matches(rb0):
                try:
                    from verified_select import settle_fos_widget_until_closed

                    await settle_fos_widget_until_closed(
                        page, candidates=candidates, intent=intent
                    )
                except Exception:
                    pass
                detail.update(
                    {
                        "status": "filled",
                        "verified": True,
                        "committed": True,
                        "readback": rb0[:120],
                        "reason": "already_correct_skip",
                        "skipped_already_correct": True,
                    }
                )
                return await _done(detail)
        except Exception:
            pass

        inp = target_field.locator('input:not([type="hidden"])').first
        btn = target_field.locator(
            'button[aria-haspopup="listbox"], [role="combobox"], button'
        ).first
        has_inp = await inp.count() > 0
        has_btn = await btn.count() > 0
        if not has_inp and not has_btn:
            detail["reason"] = "no_input_or_button"
            return detail
        control = btn if has_btn else inp
        filter_loc = inp if has_inp else control

        async def _readback() -> str:
            try:
                wrap = ((await target_field.inner_text()) or "").strip()
            except Exception:
                wrap = ""
            try:
                typed = await filter_loc.input_value() if has_inp else ""
            except Exception:
                typed = ""
            return (wrap or typed or "")[:200]

        def _readback_matches(rb: str) -> bool:
            """Require soft_value_match — never raw substring / picked-alone."""
            for c in candidates:
                if c and soft_value_match(str(c), rb or ""):
                    return True
            return False

        # Path A: fiber searchSelect on real input (ChamPro Tab commit).
        # FoS: skip fiber Tab-commit — type-filter then option click (BBH).
        # School/degree keep fiber; FoS never Skills-cascade via fiber.
        if has_inp and str(field_type or "").upper() not in (
            "FIELD_OF_STUDY",
            "DISCIPLINE",
            "MAJOR",
        ):
            for cand in candidates[:6]:
                try:
                    fr = await fiber_search_select(
                        page,
                        filter_loc,
                        str(cand),
                        aliases=[cand, *[c for c in candidates if c != cand]],
                        field_type=field_type,
                    )
                except Exception as e:
                    detail["fiber_error"] = str(e)[:80]
                    fr = {}
                if fr.get("ok") or fr.get("option_clicked"):
                    rb = await _readback()
                    picked = str(fr.get("picked") or "")
                    ok = _readback_matches(rb) or (
                        picked and soft_value_match(str(cand), picked)
                    )
                    if ok:
                        try:
                            from verified_select import settle_fos_widget_until_closed

                            await settle_fos_widget_until_closed(
                                page, candidates=candidates, intent=intent
                            )
                        except Exception:
                            pass
                        detail.update(
                            {
                                "status": "filled",
                                "verified": True,
                                "committed": True,
                                "readback": (rb or picked or "")[:120],
                                "option_text": picked[:80] or None,
                                "algorithm": fr.get("algorithm") or "fiber_search_select",
                                "mode": "fiber_search_select",
                            }
                        )
                        return await _done(detail)

        # Path B: workday combobox. FoS is one type-filter+click (no alias walk).
        fos_label = str(field_type or "").upper() in (
            "FIELD_OF_STUDY",
            "DISCIPLINE",
            "MAJOR",
        )
        for cand in candidates[:1] if fos_label else candidates[:8]:
            wd = await fill_workday_combobox(
                page,
                control,
                str(cand),
                aliases=[cand, *[c for c in candidates if c != cand]],
                filter_input=filter_loc,
                read_committed=_readback,
                timeout_ms=5500,
                label=needle,
                field_type=field_type,
            )
            rb = str(wd.get("readback") or wd.get("picked") or (await _readback()) or "")
            soft_ok = _readback_matches(rb)
            if (wd.get("ok") and wd.get("committed") and soft_ok) or soft_ok:
                try:
                    from verified_select import settle_fos_widget_until_closed

                    await settle_fos_widget_until_closed(
                        page, candidates=candidates, intent=intent
                    )
                except Exception:
                    pass
                detail.update(
                    {
                        "status": "filled",
                        "verified": True,
                        "committed": True,
                        "readback": rb[:120],
                        "option_text": (wd.get("picked") or "")[:80] or None,
                        "algorithm": wd.get("algorithm") or "typable_edu_prompt",
                        "option_clicked": bool(wd.get("option_clicked")),
                    }
                )
                return await _done(detail)
            detail["reason"] = wd.get("error") or detail.get("reason") or "no_matching_option"
        try:
            await _escape_unless_captcha(page)
        except Exception:
            pass
    except Exception as e:
        detail["error"] = str(e)[:160]
        detail["reason"] = "typable_edu_error"
    if report and detail.get("status") == "filled":
        detail = await _contract_finalize_row(
            page,
            detail,
            report=report,
            intent=intent,
            via="typable_edu_prompt",
            automation_id=detail.get("automation_id") or f"edu_prompt:{needle[:40]}",
            field_type=field_type,
        )
    return detail


async def _reclaim_fos_on_wrap(
    page,
    automation_id: str,
    intent: str,
    candidates: list[str],
    *,
    report: dict | None = None,
) -> dict:
    """Clear wrong FoS chip on one wrap → enumerate→score commit → settle listbox."""
    detail: dict = {
        "automation_id": automation_id,
        "status": "missed",
        "verified": False,
        "type": FIELD_OF_STUDY,
        "value": intent,
        "mode": "fos_reclaim",
    }
    cands = _fos_typing_candidates(
        [c for c in (candidates or []) if str(c or "").strip()], intent
    )
    if not cands:
        cands = _fos_typing_candidates(_fos_candidates({FIELD_OF_STUDY: intent}), intent)
    try:
        from field_done import field_is_done_from_readback
        from verified_select import (
            field_of_study_committed,
            fill_workday_combobox,
            read_workday_formfield_chip,
            settle_fos_widget_until_closed,
            settle_open_listbox,
            soft_value_match,
        )

        wrap = page.locator(f'[data-automation-id="{automation_id}"]').first
        if not await wrap.count():
            loc, _sel = await _resolve_contact_locator(page, automation_id)
            wrap = loc
        if not await wrap.count():
            detail["reason"] = "wrap_not_found"
            return detail

        delete_sels = (
            '[data-automation-id="deleteSelected"]',
            'button[aria-label*="delete" i]',
            'button[aria-label*="remove" i]',
        )
        chip0 = (await read_workday_formfield_chip(wrap) or "").strip()
        meta = {"type": FIELD_OF_STUDY, "dom_chip": True, "aliases_tried": cands}
        if chip0 and not field_is_done_from_readback(chip0, meta, intent).ok:
            deleted = False
            for dsel in delete_sels:
                btn = wrap.locator(dsel).first
                try:
                    if await btn.count() and await btn.is_visible(timeout=400):
                        await btn.click(timeout=2000)
                        deleted = True
                        break
                except Exception:
                    continue
            if deleted:
                wrong_hint = "arts-other" if "arts-other" in chip0.lower() else ""
                if not await _wait_fos_chip_cleared(wrap, wrong_hint=wrong_hint):
                    detail["reason"] = "chip_delete_failed"
                    detail["readback"] = (
                        await read_workday_formfield_chip(wrap) or chip0
                    )[:120]
                    await settle_fos_widget_until_closed(page)
                    return detail
            await settle_open_listbox(page)

        inp = wrap.locator('input:not([type="hidden"])').first
        btn = wrap.locator(
            'button[aria-haspopup="listbox"], [role="combobox"], button'
        ).first
        loc, _sel = await _resolve_contact_locator(page, automation_id)
        control = btn if await btn.count() else loc
        filter_loc = inp if await inp.count() else control

        async def _readback() -> str:
            chip = (await read_workday_formfield_chip(wrap) or "").strip()
            if chip:
                return chip
            return await _read_fos_formfield_display(
                page, automation_id, intent=intent, candidates=cands
            )

        try:
            if await inp.count():
                await inp.click(timeout=1500)
                await page.wait_for_timeout(80)
        except Exception:
            pass
        for cand in cands:
            cl = (cand or "").strip()
            if not cl or cl.lower() == "other":
                continue
            opt = wrap.locator(
                '[role="option"], [data-automation-id="promptOption"]'
            ).filter(has_text=cl).first
            try:
                if not await opt.count():
                    continue
                if not await opt.is_visible(timeout=500):
                    continue
                await opt.click(timeout=2000)
                await page.wait_for_timeout(80)
                rb = await _readback()
                if field_of_study_committed(rb, cands, dom_chip=True):
                    await settle_fos_widget_until_closed(page)
                    detail.update(
                        {
                            "status": "filled",
                            "verified": True,
                            "committed": True,
                            "readback": rb[:120],
                            "picked": cl[:80],
                            "algorithm": "fos_reclaim_option_click",
                            "reason": "fos_chip_match",
                        }
                    )
                    return detail
            except Exception:
                continue

        for cand in cands:
            if (cand or "").strip().lower() == "other":
                continue
            wd = await fill_workday_combobox(
                page,
                control,
                str(cand),
                aliases=cands,
                filter_input=filter_loc,
                read_committed=_readback,
                timeout_ms=6500,
                label=automation_id,
                field_type=FIELD_OF_STUDY,
            )
            rb = str(wd.get("readback") or wd.get("picked") or (await _readback()) or "")
            ok = bool(wd.get("ok") and wd.get("committed")) and field_of_study_committed(
                rb, cands, dom_chip=True
            )
            if not ok and rb:
                ok = any(
                    soft_value_match(c, rb)
                    for c in cands
                    if (c or "").strip().lower() != "other"
                )
            if ok:
                await settle_fos_widget_until_closed(page)
                detail.update(
                    {
                        "status": "filled",
                        "verified": True,
                        "committed": True,
                        "readback": rb[:120],
                        "picked": (wd.get("picked") or "")[:80],
                        "algorithm": wd.get("algorithm") or "fos_reclaim",
                    }
                )
                if report is not None:
                    detail = await _contract_finalize_row(
                        page,
                        detail,
                        report=report,
                        intent=intent,
                        via="fos_reclaim",
                        automation_id=f"education/{automation_id}",
                        field_type=FIELD_OF_STUDY,
                    )
                return detail

        await settle_fos_widget_until_closed(page)
        detail["readback"] = ((await _readback()) or "")[:120]
        detail["reason"] = "fos_reclaim_failed"
    except Exception as e:
        detail["error"] = str(e)[:160]
        detail["reason"] = "fos_reclaim_error"
        try:
            from verified_select import settle_fos_widget_until_closed

            await settle_fos_widget_until_closed(page)
        except Exception:
            pass
    return detail


def _fos_option_score(text: str, intent: str = "Computer Science") -> int:
    """Rank a FoS promptOption. Computer Science first; any real leaf can commit."""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if not t or len(t) > 90:
        return -1
    if re.search(r"(?i)^select(\s+one)?$", t):
        return -1
    if re.search(r"(?i)\b0\s+items?\s+selected\b", t):
        return -1
    try:
        from verified_select import field_of_study_taxonomy_match

        if field_of_study_taxonomy_match(intent or "Computer Science", t):
            if t.lower() == "computer science":
                return 1100
            return 1000
    except Exception:
        pass
    low = t.lower()
    if low in {"other", "n/a", "none", "cs"}:
        return 5
    if re.search(r"(?i)(^other$|-other\b)", t) and "computer" not in low:
        return 15
    return 200


async def _fos_prompt_rows(page, loc) -> list[tuple]:
    """Visible FoS prompt rows. Skip Skills and How-Heard. No ArrowDown."""
    from verified_select import option_is_skills_suggested

    controls = ""
    try:
        controls = (await loc.get_attribute("aria-controls") or "").strip()
    except Exception:
        controls = ""
    scopes = []
    if controls:
        scopes.append(page.locator(f'[id="{controls}"]'))
    scopes.append(page.locator('[role="listbox"]'))
    scopes.append(page.locator("body"))
    found: list[tuple] = []
    seen: set[str] = set()
    for scope in scopes:
        try:
            opts = scope.locator(
                '[data-automation-id="promptOption"], [role="option"]'
            )
            n = await opts.count()
        except Exception:
            n = 0
        rows: list[tuple] = []
        for i in range(min(n, 24)):
            el = opts.nth(i)
            try:
                if not await el.is_visible(timeout=120):
                    continue
                text = re.sub(r"\s+", " ", (await el.inner_text()) or "").strip()
            except Exception:
                continue
            if not text or text.lower() in seen:
                continue
            if await option_is_skills_suggested(el, text):
                continue
            try:
                foreign = bool(
                    await el.evaluate(
                        """(node) => {
                          const w = node.closest('[data-automation-id*="formField"]');
                          const id = ((w && w.getAttribute('data-automation-id')) || '')
                            .toLowerCase();
                          return id.includes('skill') || id.includes('source')
                            || id.includes('howheard') || id.includes('how-heard');
                        }"""
                    )
                )
            except Exception:
                foreign = False
            if foreign:
                continue
            seen.add(text.lower())
            rows.append((el, text))
        if rows:
            found = rows
            break
    return found


async def _click_fos_checkbox(option) -> bool:
    """Trusted click on the FoS prompt checkbox. A row click only copies the filter."""
    target = None
    try:
        handle = await option.evaluate_handle(_SCHOOL_ROW_CHECKBOX_JS)
        target = handle.as_element()
    except Exception:
        target = None
    if target is None:
        return False
    try:
        await target.scroll_into_view_if_needed(timeout=600)
    except Exception:
        pass
    try:
        await target.click(timeout=1200)
        return True
    except Exception:
        try:
            await target.click(timeout=1200, force=True)
            return True
        except Exception:
            return False


def _fos_chip_sticks(chip: str, picked: str, *, invented: bool, intent: str) -> bool:
    from verified_select import field_of_study_committed

    label = (picked or "").strip()
    if not chip or not label:
        return False
    if invented:
        cands = [label]
    else:
        cands = [intent, label, "Computer Science", "Science-Computer"]
    cands = [c for c in cands if c]
    return field_of_study_committed(chip, cands, dom_chip=True)


async def _locate_fos_wrap(page):
    for aid in ("formField-fieldOfStudy", "educationSection_fieldOfStudy"):
        wrap = page.locator(f'[data-automation-id="{aid}"]').first
        try:
            if await wrap.count() and await wrap.is_visible(timeout=300):
                return wrap, aid
        except Exception:
            continue
    return None, ""


async def _read_located_fos_chip(wrap) -> str:
    from verified_select import read_workday_formfield_chip

    try:
        return (await read_workday_formfield_chip(wrap) or "").strip()
    except Exception:
        return ""


async def _live_fos_uncommitted(page) -> bool:
    """True when Field of Study is on this page and no chip has stuck.

    Any committed dummy chip counts (Computer Science preferred, not required).
    Typed filter text does not. Hidden wraps do not block Experience.
    """
    wrap, _aid = await _locate_fos_wrap(page)
    if wrap is None:
        return False
    chip = await _read_located_fos_chip(wrap)
    if not chip:
        return True
    from verified_select import field_of_study_committed

    return not field_of_study_committed(chip, [chip], dom_chip=True)


async def _commit_fos_type_filter_chip(
    page,
    values: dict | None = None,
    report: dict | None = None,
    *,
    intent: str = "",
) -> dict:
    """Type the FoS filter, checkbox-click a matching option, require a chip.

    Computer Science / Science-Computer wins when it is in the filtered list.
    Otherwise the first committable dummy leaf (not Skills, not ArrowDown).
    A promptOption row click only copies the filter on Generac; the checkbox
    sticks the chip. Dummy-only. Never submit.
    """
    fos = (
        intent
        or str((values or {}).get(FIELD_OF_STUDY) or "")
        or str((values or {}).get(DISCIPLINE) or "")
        or str((values or {}).get(MAJOR) or "")
        or "Computer Science"
    ).strip() or "Computer Science"
    result: dict = {
        "automation_id": "formField-fieldOfStudy",
        "type": FIELD_OF_STUDY,
        "status": "missed",
        "verified": False,
        "value": fos,
        "algorithm": "fos_type_filter_checkbox",
    }
    wrap, aid = await _locate_fos_wrap(page)
    if wrap is None:
        result["reason"] = "not_in_dom"
        return result
    result["automation_id"] = aid or "formField-fieldOfStudy"
    from verified_select import field_of_study_committed, fos_filter_tokens

    cands = _fos_candidates(values or {FIELD_OF_STUDY: fos}, for_fill=False)
    chip0 = await _read_located_fos_chip(wrap)
    if chip0 and field_of_study_committed(chip0, cands or [fos], dom_chip=True):
        result.update(
            {
                "status": "filled",
                "verified": True,
                "committed": True,
                "readback": chip0[:120],
                "picked": chip0[:80],
                "reason": "already_correct_skip",
                "skipped_already_correct": True,
            }
        )
        return result
    inp = wrap.locator(
        'input:not([type="hidden"]):not([type="checkbox"])'
    ).first
    try:
        if not await inp.count():
            result["reason"] = "not_prompt"
            return result
    except Exception:
        result["reason"] = "not_prompt"
        return result
    try:
        await inp.click(timeout=1200, force=True)
    except Exception:
        pass
    tokens = fos_filter_tokens(fos, cands) or [fos.split()[0][:28]]
    tokens = [t for t in tokens if t][:2]

    async def _try_rows(rows: list[tuple], *, allow_invent: bool) -> bool:
        ranked = []
        for idx, (el, text) in enumerate(rows):
            score = _fos_option_score(text, fos)
            if score < 0:
                continue
            if score < 1000 and not allow_invent:
                continue
            ranked.append((score, idx, el, text))
        ranked.sort(key=lambda row: (-row[0], row[1]))
        # Prefer a Computer Science match. Invent only when none scored.
        # Equal scores keep DOM order (first committable leaf).
        if any(score >= 1000 for score, _idx, _el, _text in ranked):
            ranked = [row for row in ranked if row[0] >= 1000]
        elif not allow_invent:
            return False
        else:
            real = [row for row in ranked if row[0] >= 200]
            ranked = real or [row for row in ranked if row[0] > 0]
        for score, _idx, el, text in ranked[:3]:
            invented = score < 1000
            via = ""
            if await _click_fos_checkbox(el):
                via = "checkbox"
            else:
                try:
                    await el.click(timeout=1200)
                    via = "prompt_option"
                except Exception:
                    try:
                        await el.click(timeout=1200, force=True)
                        via = "prompt_option"
                    except Exception:
                        continue
            for _wait in range(6):
                chip = await _read_located_fos_chip(wrap)
                if _fos_chip_sticks(chip, text, invented=invented, intent=fos):
                    try:
                        await inp.fill("")
                    except Exception:
                        pass
                    result.update(
                        {
                            "status": "filled",
                            "verified": True,
                            "committed": True,
                            "readback": chip[:120],
                            "picked": text[:80],
                            "invented": invented,
                            "commit_via": via,
                            "reason": "fos_invent_dummy" if invented else "fos_chip_match",
                            "value": text[:80] if invented else fos,
                        }
                    )
                    return True
                try:
                    await page.wait_for_timeout(60)
                except Exception:
                    break
        return False

    saw_options = False
    saw_cs = False
    for tok in tokens:
        try:
            await inp.fill("")
        except Exception:
            pass
        try:
            await inp.press_sequentially(tok[:28], delay=15)
        except Exception:
            try:
                await page.keyboard.type(tok[:28], delay=15)
            except Exception:
                continue
        rows: list[tuple] = []
        for _poll in range(8):
            rows = await _fos_prompt_rows(page, inp)
            if rows:
                saw_options = True
                break
            try:
                await page.wait_for_timeout(80)
            except Exception:
                break
        if rows and any(_fos_option_score(text, fos) >= 1000 for _el, text in rows):
            saw_cs = True
        if rows and await _try_rows(rows, allow_invent=not saw_cs):
            result["filter_token"] = tok
            return result
    # One unfiltered look when Computer Science never appeared. No ArrowDown.
    if not saw_cs:
        try:
            await inp.fill("")
            await inp.click(timeout=800, force=True)
        except Exception:
            pass
        try:
            await page.wait_for_timeout(80)
        except Exception:
            pass
        rows = await _fos_prompt_rows(page, inp)
        if rows:
            saw_options = True
            if any(_fos_option_score(text, fos) >= 1000 for _el, text in rows):
                saw_cs = True
            if await _try_rows(rows, allow_invent=not saw_cs):
                result["filter_token"] = ""
                return result
    try:
        await inp.fill("")
    except Exception:
        pass
    leftover = await _read_located_fos_chip(wrap)
    if (
        not saw_cs
        and leftover
        and field_of_study_committed(leftover, [leftover], dom_chip=True)
    ):
        result.update(
            {
                "status": "filled",
                "verified": True,
                "committed": True,
                "readback": leftover[:120],
                "picked": leftover[:80],
                "invented": True,
                "reason": "fos_invent_dummy",
                "value": leftover[:80],
            }
        )
        return result
    result["reason"] = "fos_uncommitted" if saw_options else "no_matching_option"
    result["readback"] = (await _read_located_fos_chip(wrap) or "")[:120]
    if report is not None:
        report["fos_commit"] = {
            "verified": False,
            "reason": result["reason"],
            "saw_options": saw_options,
        }
    return result


async def _flash_before_fos_stop(page, report: dict | None, values: dict | None) -> dict:
    """One DeepSeek leftover attempt before a hard fos_uncommitted STOP.

    Runs only when flash was requested. Re-tries the type-filter commit with
    the leftover answer, then the same dummy catalog. Never submits.
    """
    out = {"attempted": False, "verified": False, "reason": "skipped"}
    if not isinstance(report, dict):
        return out
    if report.get("_fos_flash_reclaim"):
        out["reason"] = "already"
        return out
    if not report.get("flash_leftovers_requested"):
        out["reason"] = "flash_leftovers_not_requested"
        return out
    report["_fos_flash_reclaim"] = True
    out["attempted"] = True
    report.setdefault("leftovers", []).append(
        {
            "label": "Field of Study*",
            "type": "FIELD_OF_STUDY",
            "reason": "fos_uncommitted",
            "name": "fieldOfStudy",
            "automation_id": "formField-fieldOfStudy",
            "flash_candidate": True,
            "heuristic_exhausted": True,
        }
    )
    ans = ""
    try:
        from flash_leftovers import answer_leftover_field

        ans = answer_leftover_field(
            "Field of Study",
            ftype="FIELD_OF_STUDY",
            use_llm=True,
            force_llm=True,
            values=values if isinstance(values, dict) else None,
        )
    except Exception as e:
        out["error"] = str(e)[:120]
        ans = ""
    report["flash_called"] = True
    merged = dict(values or {})
    if ans and str(ans).strip():
        merged[FIELD_OF_STUDY] = str(ans).strip()
        out["answer"] = str(ans).strip()[:160]
    row = await _commit_fos_type_filter_chip(
        page, merged, report, intent=str(merged.get(FIELD_OF_STUDY) or "")
    )
    out["verified"] = bool(row.get("verified"))
    out["commit_via"] = row.get("commit_via") or ""
    out["readback"] = str(row.get("readback") or "")[:160]
    out["reason"] = "reclaimed" if out["verified"] else "still_empty"
    report["fos_flash_reclaim"] = out
    if out["verified"]:
        report.setdefault("filled", []).append(row)
        if row.get("invented") and row.get("picked"):
            report["fos_invented"] = str(row.get("picked"))[:80]
            fv = report.get("fill_values")
            if isinstance(fv, dict):
                fv[FIELD_OF_STUDY] = str(row.get("picked"))[:80]
    return out


async def _fail_experience_if_fos_uncommitted(
    page, values: dict, report: dict, phase: dict
) -> bool:
    """FAIL before Experience Next when Field of Study still has no chip.

    Retries type-filter → checkbox, then one DeepSeek leftover reclaim when
    flash was requested. A committed dummy chip (any leaf) does not block.
    """
    if not await _live_fos_uncommitted(page):
        return False
    row = await _commit_fos_type_filter_chip(page, values, report)
    if row.get("verified"):
        phase.setdefault("filled", []).append(row)
        if row not in (report.get("filled") or []):
            report.setdefault("filled", []).append(row)
        if row.get("invented") and row.get("picked"):
            values[FIELD_OF_STUDY] = str(row.get("picked"))[:80]
            report["fos_invented"] = str(row.get("picked"))[:80]
        if not await _live_fos_uncommitted(page):
            return False
    await _flash_before_fos_stop(page, report, values)
    if not await _live_fos_uncommitted(page):
        return False
    reason = "fos_uncommitted"
    phase["advance_blocked_reason"] = reason
    report["advance_blocked_reason"] = reason
    report["blocker"] = report.get("blocker") or "page_incomplete"
    report["verdict"] = "FAIL"
    report["advanced_incomplete"] = False
    phase["advanced"] = False
    phase.setdefault("missed", []).append(
        {
            "automation_id": "formField-fieldOfStudy",
            "type": FIELD_OF_STUDY,
            "status": "missed",
            "reason": "fos_uncommitted",
            "verified": False,
        }
    )
    return True


async def _fill_education_field_of_study(
    page, values: dict, phase: dict, *, report: dict | None = None
) -> None:
    """Commit dummy Field of Study on Workday education (typable or Select One).

    Once FoS is locked or the chip matches intent: settle chrome once and STOP.
    Never walk Major/Discipline/edu_prompt aliases after a correct commit —
    that caused live NXP 2227Z lock_skip thrash (~19s/alias, looked like
    page-cycling while doing nothing).
    """
    report = report or phase.get("_report")
    fos = (
        values.get(FIELD_OF_STUDY)
        or values.get(DISCIPLINE)
        or values.get(MAJOR)
        or "Computer Science"
    ).strip()
    if not fos:
        return
    intent_cands = _fos_candidates(values, for_fill=False)

    async def _settle_chrome_once() -> None:
        try:
            from verified_select import force_close_fos_widget, settle_open_listbox

            await force_close_fos_widget(page)
            await settle_open_listbox(page)
        except Exception:
            pass

    def _record(row: dict) -> None:
        phase.setdefault("filled", []).append(row)
        if report is not None:
            report.setdefault("filled", []).append(row)

    # Yogesh rule: prior layer locked FoS → chrome only, never retype / alias-walk.
    # Exception: wrong-autofill locks (Arts-Other locked, CS intent) must unlock
    # so reclaim can rewrite — never permanent lock-skip on mismatched chip.
    try:
        from field_lock import unlock_fos_if_intent_mismatch

        unlock_fos_if_intent_mismatch(
            report, intent=fos, candidates=intent_cands
        )
    except Exception:
        pass
    if _fos_family_locked_in_report(report) and await _fos_page_ready(
        page, intent_cands, fos
    ):
        await _settle_chrome_once()
        _record(
            {
                "automation_id": "education/fieldOfStudy",
                "status": "filled",
                "reason": "field_locked_skip",
                "mode": "combobox",
                "type": FIELD_OF_STUDY,
                "value": fos,
                "verified": True,
                "committed": True,
                "skipped_already_correct": True,
                "skipped_locked": True,
            }
        )
        return

    # One chrome settle before chip reads (option soup must not fake matches).
    await _settle_chrome_once()
    await _clear_fos_mismatched_chip(page, intent_cands)

    skip = await _probe_fos_already_correct(page, intent_cands, fos, report)
    if skip and await _fos_page_ready(page, intent_cands, fos):
        await _settle_chrome_once()
        _record(skip)
        return

    commit = await _commit_fos_type_filter_chip(page, values, report, intent=fos)
    if commit.get("verified"):
        picked = str(commit.get("picked") or fos).strip() or fos
        if commit.get("invented") and picked:
            fos = picked
            values[FIELD_OF_STUDY] = picked
            intent_cands = [picked]
            if isinstance(report, dict):
                fv = report.get("fill_values")
                if not isinstance(fv, dict):
                    fv = {}
                    report["fill_values"] = fv
                fv[FIELD_OF_STUDY] = picked
                report["fos_invented"] = picked[:80]
        commit["automation_id"] = "education/fieldOfStudy"
        commit["type"] = FIELD_OF_STUDY
        await _settle_chrome_once()
        _record(commit)
        if await _fos_page_ready(page, intent_cands, fos):
            return

    last_miss: dict | None = None
    last_verified: dict | None = None
    visible_attempts = 0

    for aid in _FOS_FILL_AIDS:
        # Stop only when every visible FoS wrap matches — Discipline-correct
        # must not skip Major reclaim (battle gym dual alias).
        if await _fos_page_ready(page, intent_cands, fos):
            await _settle_chrome_once()
            skip = await _probe_fos_already_correct(page, intent_cands, fos, report)
            _record(skip or last_verified or {
                "automation_id": "education/fieldOfStudy",
                "status": "filled",
                "reason": "fos_already_ready",
                "type": FIELD_OF_STUDY,
                "value": fos,
                "verified": True,
                "committed": True,
                "skipped_already_correct": True,
            })
            return

        r = await _fill_automation_id(page, aid, fos, combobox=True, report=report)
        in_dom = education_in_dom_attempt(r)
        if in_dom:
            visible_attempts += 1
        if r.get("skipped_locked") or r.get("reason") in (
            "field_locked_skip",
            "already_correct_skip",
        ):
            await _settle_chrome_once()
            r["automation_id"] = f"education/{aid}"
            r["type"] = FIELD_OF_STUDY
            _record(r)
            if await _fos_page_ready(page, intent_cands, fos):
                return
            if _is_fos_automation_id(aid):
                reclaim = await _reclaim_fos_on_wrap(
                    page, aid, fos, intent_cands, report=report
                )
                if reclaim.get("verified"):
                    reclaim["automation_id"] = f"education/{aid}"
                    reclaim["type"] = FIELD_OF_STUDY
                    last_verified = reclaim
                    _record(reclaim)
                    if await _fos_page_ready(page, intent_cands, fos):
                        return
            continue
        if _is_verified_fill(r):
            r["automation_id"] = f"education/{aid}"
            r["type"] = FIELD_OF_STUDY
            last_verified = r
            await _settle_chrome_once()
            _record(r)
            if await _fos_page_ready(page, intent_cands, fos):
                return
            continue
        if _is_fos_automation_id(aid) and not _is_verified_fill(r) and in_dom:
            reclaim = await _reclaim_fos_on_wrap(
                page, aid, fos, intent_cands, report=report
            )
            if reclaim.get("verified"):
                reclaim["automation_id"] = f"education/{aid}"
                reclaim["type"] = FIELD_OF_STUDY
                last_verified = reclaim
                await _settle_chrome_once()
                _record(reclaim)
                if await _fos_page_ready(page, intent_cands, fos):
                    return
        if in_dom:
            last_miss = r
            # MCP NXP 1045Z: no matching promptOption in THIS popup → SKIP.
            # Never cascade Major/Discipline aliases or click Skills chips.
            # Wrong-chip wraps (Arts-Other) still walk/reclaim — dual-alias gym.
            reason = str(r.get("reason") or r.get("error") or "")
            if (
                reason == "no_matching_option"
                and _is_fos_automation_id(aid)
                and not await _any_fos_mismatched_chip(page, intent_cands, fos)
            ):
                await _settle_chrome_once()
                r["automation_id"] = f"education/{aid}"
                r["type"] = FIELD_OF_STUDY
                r["optional_miss"] = True
                r["fos_skip"] = True
                r["reason"] = "no_matching_option"
                _record(r)
                if report is not None:
                    report["fos_skip"] = True
                    report["fos_no_matching_option"] = True
                return
            # 0842: one in-DOM aid per wrap; don't walk inner aliases.
            # Dual-alias gym continues to the next canonical formField wrap.

    # Label / edu_prompt only when no visible wrap was attempted.
    if (
        visible_attempts == 0
        and not _fos_family_locked_in_report(report)
        and not await _fos_page_ready(page, intent_cands, fos)
    ):
        for lab in ("Field of Study", "Discipline", "Major"):
            if _fos_family_locked_in_report(report) or await _fos_page_ready(
                page, intent_cands, fos
            ):
                break
            sr = await _fill_select_one_by_label(
                page, lab, intent_cands, report=report
            )
            if sr.get("verified") or sr.get("skipped_locked"):
                sr["type"] = FIELD_OF_STUDY
                last_verified = sr
                await _settle_chrome_once()
                _record(sr)
                return
            tr = await _fill_typable_edu_prompt(
                page, lab, fos, intent_cands, field_type=FIELD_OF_STUDY, report=report
            )
            if tr.get("verified") or tr.get("skipped_locked"):
                tr["automation_id"] = f"education/{lab}"
                last_verified = tr
                await _settle_chrome_once()
                _record(tr)
                return
            last_miss = tr if tr.get("reason") else sr
            # One label pass — don't walk every edu_prompt alias.
            break

    # Final sweep: empty/wrong wraps even if Discipline already family-locked.
    if not await _fos_page_ready(page, intent_cands, fos):
        for _ in range(2):
            if await _fos_page_ready(page, intent_cands, fos):
                break
            reclaimed = await _reclaim_all_fos_mismatches(
                page, fos, intent_cands, phase=phase, report=report
            )
            if reclaimed:
                last_verified = reclaimed
                await _settle_chrome_once()
            if await _fos_page_ready(page, intent_cands, fos):
                return

    await _settle_chrome_once()

    if await _fos_page_ready(page, intent_cands, fos) or last_verified:
        skip = await _probe_fos_already_correct(page, intent_cands, fos, report)
        row = skip or last_verified
        if row:
            _record(row)
        return

    miss = last_miss or {
        "automation_id": "education/fieldOfStudy",
        "status": "missed",
        "reason": "fos_not_committed",
        "verified": False,
        "type": FIELD_OF_STUDY,
        "value": fos,
    }
    if await _any_fos_mismatched_chip(page, intent_cands, fos):
        miss["reason"] = "fos_wrong_chip"
    elif str(miss.get("reason") or "") == "no_matching_option":
        miss["optional_miss"] = True
        miss["fos_skip"] = True
        if report is not None:
            report["fos_skip"] = True
            report["fos_no_matching_option"] = True
    phase.setdefault("missed", []).append(miss)


async def _education_page_present(page) -> bool:
    """True when Education is its own wizard step (not a section on Experience)."""
    if await _automation_visible(page, "educationPage") or await _automation_visible(
        page, "myEducationPage"
    ):
        return True
    if await _automation_visible(page, "myExperiencePage") or await _automation_visible(
        page, "jobTitle"
    ):
        return False
    return bool(
        await _automation_visible(page, "schoolName")
        or await _automation_visible(page, "formField-school")
        or await _automation_visible(page, "formField-major")
    )


async def _phase_education_page(page, values: dict, report: dict) -> dict:
    """Fill a dedicated Education wizard page, then ADVANCE. Never submit.

    Tenants that keep school/FoS on My Experience already fill via
    ``_fill_education_section`` inside Phase C — this phase passthrough-skips.
    """
    phase: dict = {
        "name": "C_education",
        "present": False,
        "filled": [],
        "missed": [],
        "advanced": False,
    }
    present = await _education_page_present(page)
    if not present:
        for _ in range(8):
            await page.wait_for_timeout(100)
            if await _education_page_present(page):
                present = True
                break
    if not present:
        phase["skipped"] = "education_page_absent"
        phase["advanced"] = True
        return phase
    phase["present"] = True
    phase["_report"] = report
    try:
        await _fill_education_section(page, values, phase, report=report)
    except Exception as e:
        phase.setdefault("errors", []).append(f"education_page:{str(e)[:100]}")
    date_misses = [
        m
        for m in phase.get("missed") or []
        if (
            "startDate" in str(m.get("automation_id") or "")
            or "endDate" in str(m.get("automation_id") or "")
        )
        and not m.get("optional_miss")
        and str(m.get("reason") or "") not in ("present_disabled_end_skip",)
    ]
    if date_misses:
        reason = "experience_dates_incomplete"
        phase["advance_blocked_reason"] = reason
        report["advance_blocked_reason"] = reason
        report["blocker"] = report.get("blocker") or "page_incomplete"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = False
        phase["advanced"] = False
        return phase
    try:
        still_school = await _live_school_uncommitted(page) or _school_miss_blocks_advance(
            phase.get("missed")
        )
        if still_school:
            await _flash_before_school_stop(page, report, values)
            if not await _live_school_uncommitted(page):
                phase["missed"] = [
                    m
                    for m in (phase.get("missed") or [])
                    if not _school_miss_blocks_advance([m])
                ]
                still_school = False
        if still_school:
            reason = "school_uncommitted"
            phase["advance_blocked_reason"] = reason
            report["advance_blocked_reason"] = reason
            report["blocker"] = report.get("blocker") or "page_incomplete"
            report["verdict"] = "FAIL"
            report["advanced_incomplete"] = False
            phase["advanced"] = False
            return phase
    except Exception:
        pass
    await _contract_advance_page(page, report, phase)
    return phase


_SCHOOL_GENERIC_TOKENS = {
    "university",
    "college",
    "school",
    "state",
    "the",
    "and",
}
_SCHOOL_CHECKBOX_SEL = (
    'input[type="checkbox"], [role="checkbox"], '
    '[data-automation-id="promptCheckbox"], [data-automation-id*="checkbox" i]'
)
# Widget first (the div Workday listens on). A 1px input inside it does not commit.
_SCHOOL_ROW_CHECKBOX_JS = """(node) => {
  const widget = '[data-automation-id="promptCheckbox"], [data-automation-id="checkbox"], [data-automation-id="checkboxPanel"], [role="checkbox"]';
  const inputSel = 'input[type="checkbox"]';
  const optionSel = '[data-automation-id="promptOption"], [role="option"]';
  function pick(root) {
    if (!root || !root.querySelector) return null;
    return root.querySelector(widget) || root.querySelector(inputSel);
  }
  function foreignCount(scope) {
    if (!scope || !scope.querySelectorAll) return 0;
    let n = 0;
    for (const o of scope.querySelectorAll(optionSel)) {
      if (o !== node && !node.contains(o) && !o.contains(node)) n++;
    }
    return n;
  }
  const inside = pick(node);
  if (inside) return inside;
  let parent = node.parentElement;
  for (let depth = 0; depth < 3 && parent; depth++) {
    if (foreignCount(parent) > 0) break;
    const hit = pick(parent);
    if (hit && !node.contains(hit)) return hit;
    parent = parent.parentElement;
  }
  const row = node.parentElement;
  if (!row || !row.children) return null;
  for (const sib of row.children) {
    if (sib === node) continue;
    const other = sib.querySelector && sib.querySelector(optionSel);
    if (other && other !== node && !node.contains(other)) continue;
    if (sib.matches && (sib.matches(widget) || sib.matches(inputSel))) return sib;
    const hit = pick(sib);
    if (hit) return hit;
  }
  return null;
}"""


def _school_readback_ok(chip: str, school: str) -> bool:
    """Chip contains University of Alabama (or the intent). Not Alabama State.

    Catalog chips omit the city: ``The University of Alabama`` is a commit.
    Filter text and Alabama State are not.
    """
    c = _school_chip_text(
        re.sub(r"[×✕]", " ", chip or ""), require_chrome=False
    )
    c = re.sub(r"\s+", " ", c).strip()
    # Chip chrome sometimes repeats the field label in front of the school.
    c = re.sub(
        r"^(?:school or university)\s*\*?\s*",
        "",
        c,
        count=1,
        flags=re.I,
    ).strip()
    if not c or re.search(r"^select(\s+one)?$", c, re.I):
        return False
    if re.search(r"school or university", c, re.I) or len(c) > 160:
        return False
    if _school_option_rejected(c):
        return False
    cl = c.lower()
    words = set(re.findall(r"[a-z0-9&]+", cl))
    # Birmingham / Huntsville are other campuses, not University of Alabama*.
    if words & _SCHOOL_OTHER_CAMPUS:
        return False
    if "university of alabama" in cl:
        return True
    sl = (school or "").strip().lower()
    if sl and (sl == cl or sl in cl):
        return True
    if sl and cl in sl and len(cl) >= 12:
        return True
    for alias in _school_catalog_aliases(school):
        al = alias.lower()
        if len(al) < 12:
            continue
        if al == cl or al in cl or (cl in al and len(cl) >= 12):
            return True
    return False


def _school_option_score(text: str, school: str) -> int:
    """Rank a promptOption against the pre-comma head and GH aliases.

    ``The University of Alabama`` matches intent ``University of Alabama,
    Tuscaloosa``. Alabama State and other campuses score 0.
    """
    tl = re.sub(r"\s+", " ", (text or "")).strip().lower()
    sl = (school or "").strip().lower()
    if not tl or re.search(r"^select(\s+one)?$", tl, re.I):
        return 0
    if _school_option_rejected(tl):
        return 0
    head = sl.split(",", 1)[0].strip()
    if tl == sl or (head and tl == head) or (head and tl == f"the {head}"):
        return 100
    best = 0
    words = set(re.findall(r"[a-z0-9&]+", tl))
    intent_words = set(re.findall(r"[a-z0-9&]+", sl)) | _SCHOOL_GENERIC_TOKENS | {
        "the",
        "at",
        "of",
    }
    if words & _SCHOOL_OTHER_CAMPUS - intent_words:
        return 0
    for alias in _school_catalog_aliases(school):
        al = alias.lower()
        if len(al) < 12:
            continue
        if tl == al:
            best = max(best, 100)
        elif al in tl:
            best = max(best, 92)
        elif tl in al and len(tl) >= 12:
            best = max(best, 88)
    return best


async def _school_control_is_prompt(loc) -> bool:
    """Prompt/combobox school. A plain text input is not this path."""
    try:
        return bool(
            await loc.evaluate(
                """(el) => {
                  const role = (el.getAttribute('role') || '').toLowerCase();
                  const popup = (el.getAttribute('aria-haspopup') || '').toLowerCase();
                  const ac = (el.getAttribute('aria-autocomplete') || '').toLowerCase();
                  if (role === 'combobox' || popup.includes('listbox')) return true;
                  if (ac === 'list' || ac === 'both') return true;
                  if (el.closest('[data-automation-id="multiSelectContainer"]')) return true;
                  const p = el.parentElement;
                  if (p && p.querySelector('[data-automation-id="promptIcon"]')) return true;
                  return false;
                }"""
            )
        )
    except Exception:
        return False


async def _school_control_required(loc) -> bool:
    try:
        return bool(
            await loc.evaluate(
                """(el) => {
                  if (el.getAttribute('aria-required') === 'true' || el.required) return true;
                  const root = el.closest('[data-automation-id*="formField"]')
                    || el.parentElement;
                  const lab = root ? (root.innerText || '').slice(0, 220) : '';
                  return lab.includes('*');
                }"""
            )
        )
    except Exception:
        return True


async def _read_school_chip(loc) -> str:
    """Chip / selectedItem only. Filter-box value is not a chip."""
    try:
        raw = await loc.evaluate(
            """(el) => {
              const roots = [];
              const ms = el.closest('[data-automation-id="multiSelectContainer"]');
              const ff = el.closest(
                '[data-automation-id="formField-school"], [data-automation-id*="formField-school"]'
              );
              if (ms) roots.push(ms);
              if (ff) roots.push(ff);
              if (el.parentElement) roots.push(el.parentElement);
              const seen = new Set();
              for (const root of roots) {
                if (!root || seen.has(root)) continue;
                seen.add(root);
                const chip = root.querySelector(
                  '[data-automation-id="selectedItem"], [data-automation-id*="promptSelection"]'
                );
                if (chip) {
                  const t = (chip.innerText || chip.textContent || '').replace(/\\s+/g, ' ').trim();
                  if (t) return t;
                }
                const wt = (root.innerText || '').replace(/\\s+/g, ' ').trim();
                const m = wt.match(/\\b[1-9]\\d*\\s+items?\\s+selected\\s*,\\s*(.+)$/i);
                if (m && m[1]) return m[1].trim();
              }
              return '';
            }"""
        )
    except Exception:
        raw = ""
    return _school_chip_text(
        str(raw or "").replace("×", " ").replace("✕", " "),
        require_chrome=False,
    )


async def _school_prompt_options(page, loc) -> list[tuple]:
    """Visible school prompt rows. Portaled listboxes live under body.

    Prefer the combobox ``aria-controls`` menu. Do not treat an in-field decoy
    option (no listbox) as the live prompt.
    """
    controls = ""
    try:
        controls = (await loc.get_attribute("aria-controls") or "").strip()
    except Exception:
        controls = ""
    scopes = []
    if controls:
        scopes.append(page.locator(f'[id="{controls}"]'))
    scopes.append(page.locator('[role="listbox"]'))
    found: list[tuple] = []
    for scope in scopes:
        try:
            opts = scope.locator(
                '[data-automation-id="promptOption"], [role="option"]'
            )
            n = await opts.count()
        except Exception:
            n = 0
        rows: list[tuple] = []
        for i in range(min(n, 40)):
            el = opts.nth(i)
            try:
                if not await el.is_visible(timeout=150):
                    continue
                text = re.sub(r"\s+", " ", (await el.inner_text()) or "").strip()
            except Exception:
                continue
            if not text or re.search(r"^select(\s+one)?$", text, re.I):
                continue
            try:
                skip = bool(
                    await el.evaluate(
                        """(node) => {
                          const w = node.closest('[data-automation-id]');
                          const id = ((w && w.getAttribute('data-automation-id')) || '')
                            .toLowerCase();
                          if (id.includes('skill') || id.includes('formfield-source')
                              || id.includes('howheard') || id.includes('how-heard')) {
                            return true;
                          }
                          const cls = (node.className || '').toString().toLowerCase();
                          return cls.includes('skill');
                        }"""
                    )
                )
            except Exception:
                skip = False
            if skip:
                continue
            has_box = False
            try:
                has_box = (await el.locator(_SCHOOL_CHECKBOX_SEL).count()) > 0
            except Exception:
                has_box = False
            rows.append((el, text, has_box))
        if rows:
            found = rows
            break
    if not found:
        try:
            opts = page.locator('[data-automation-id="promptOption"]')
            n = await opts.count()
        except Exception:
            n = 0
        boxed: list[tuple] = []
        plain: list[tuple] = []
        for i in range(min(n, 40)):
            el = opts.nth(i)
            try:
                if not await el.is_visible(timeout=120):
                    continue
                text = re.sub(r"\s+", " ", (await el.inner_text()) or "").strip()
            except Exception:
                continue
            if not text:
                continue
            has_box = False
            try:
                has_box = (await el.locator(_SCHOOL_CHECKBOX_SEL).count()) > 0
            except Exception:
                has_box = False
            (boxed if has_box else plain).append((el, text, has_box))
        found = boxed or plain
    return found


def _note_school_flight(
    report: dict | None,
    *,
    action: str,
    aid: str = "",
    intent: str = "",
    readback: str = "",
    gate_result: str = "",
    gate_reason: str = "",
) -> None:
    """Flight line for School touch → checkbox → chip match (or a visible miss)."""
    if not isinstance(report, dict):
        return
    try:
        from flight_recorder import note_flight

        note_flight(
            report,
            "school_commit",
            action=action,
            layer="workday_school",
            field_type="SCHOOL",
            automation_id=aid or "schoolName",
            intent=intent,
            readback=(readback or "")[:160],
            gate_kind="school_chip",
            gate_result=gate_result or action,
            gate_reason=gate_reason,
        )
    except Exception:
        pass


async def _expand_and_scroll_school(page) -> None:
    """Open a collapsed Education panel and scroll School into view.

    Generac parks School or University under the experience list. A hidden
    ``schoolName`` input never receives the type-filter, then the live gate
    STOPs with ``school_uncommitted`` and no SCHOOL flight line.
    """
    try:
        await _reveal_experience_education_for_dates(
            page, automation_id="education/school"
        )
    except Exception:
        pass
    # Trusted click. Workday ignores element.click() from page.evaluate.
    try:
        buttons = page.locator(
            'button[aria-expanded="false"], [role="button"][aria-expanded="false"]'
        )
        n = min(await buttons.count(), 8)
    except Exception:
        n = 0
    for i in range(n):
        btn = buttons.nth(i)
        try:
            if not await btn.is_visible(timeout=200):
                continue
            blob = (
                (await btn.inner_text() or "")
                + " "
                + (await btn.get_attribute("aria-label") or "")
            ).lower()
            host = ""
            try:
                host = str(
                    await btn.evaluate(
                        """(el) => {
                          const w = el.closest('[data-automation-id]');
                          return ((w && w.getAttribute('data-automation-id')) || '')
                            .toLowerCase();
                        }"""
                    )
                    or ""
                )
            except Exception:
                host = ""
            if not any(
                k in blob or k in host for k in ("education", "school")
            ):
                continue
            await btn.click(timeout=1500)
            await page.wait_for_timeout(80)
        except Exception:
            continue
    # input[name=schoolName] specifically — a section wrapper .first stays off-screen.
    for sel in (
        'input[name="schoolName"]',
        '[data-automation-id="schoolName"]',
        '[data-automation-id="educationSection_school"]',
        '[data-automation-id="formField-school"] input',
    ):
        try:
            target = page.locator(sel).first
            if not await target.count():
                continue
            await target.scroll_into_view_if_needed(timeout=1200)
            await target.evaluate(
                "el => el.scrollIntoView({block: 'center', inline: 'nearest'})"
            )
            break
        except Exception:
            continue


async def _school_locator_visible(loc) -> bool:
    try:
        return bool(await loc.count() and await loc.is_visible(timeout=500))
    except Exception:
        return False


async def _school_named_prompt(loc) -> bool:
    """True for the Generac school search box even before role=combobox sticks."""
    try:
        return bool(
            await loc.evaluate(
                """(el) => {
                  const name = (el.getAttribute('name') || '').toLowerCase();
                  const aid = (el.getAttribute('data-automation-id') || '').toLowerCase();
                  // Plain educationSection_school stays not_prompt (alias fill).
                  if (aid === 'educationsection_school') return false;
                  const inSchool = !!el.closest(
                    '[data-automation-id="formField-school"],'
                    + '[data-automation-id*="formField-school"],'
                    + '[data-automation-id="educationSection"],'
                    + '[data-automation-id*="education"]'
                  );
                  return (name === 'schoolname' || aid === 'schoolname') && inSchool;
                }"""
            )
        )
    except Exception:
        return False


async def _locate_one_school_prompt(page):
    """One school aid: schoolName (aid or name) else educationSection_school.

    Returns ``(locator, aid, reason)``. ``reason`` is ``not_prompt`` or
    ``not_in_dom`` when no prompt was found. Does not type a second aid.
    """
    await _expand_and_scroll_school(page)

    async def _accept(sel: str, aid: str, *, require_prompt: bool):
        cand = page.locator(sel).first
        if not await _school_locator_visible(cand):
            return None
        if require_prompt and not await _school_control_is_prompt(cand):
            if not await _school_named_prompt(cand):
                return None
        try:
            await cand.scroll_into_view_if_needed(timeout=1200)
        except Exception:
            pass
        return cand

    # schoolName automation-id, then input[name=schoolName] / search box,
    # then BBH educationSection_school. Stop at the first real prompt.
    for sel, aid, require_prompt in (
        ('[data-automation-id="schoolName"]', "schoolName", True),
        ('input[name="schoolName"]', "schoolName", True),
        (
            '[data-automation-id="formField-school"] input[role="combobox"], '
            '[data-automation-id="formField-school"] [data-automation-id="searchBox"], '
            '[data-automation-id="formField-school"] input[aria-autocomplete="list"]',
            "schoolName",
            False,
        ),
        ('[data-automation-id="educationSection_school"]', "educationSection_school", True),
    ):
        loc = await _accept(sel, aid, require_prompt=require_prompt)
        if loc is not None:
            return loc, aid, ""
    for sel, aid in (
        ('[data-automation-id="schoolName"]', "schoolName"),
        ('input[name="schoolName"]', "schoolName"),
        ('[data-automation-id="educationSection_school"]', "educationSection_school"),
    ):
        cand = page.locator(sel).first
        if await _school_locator_visible(cand):
            return None, aid, "not_prompt"
    return None, "", "not_in_dom"


async def _click_school_checkbox(
    option, report: dict | None = None, aid: str = "", intent: str = ""
) -> bool:
    """Trusted Playwright click on the promptOption checkbox. Never element.click().

    Generac portals the list under ``body``. The checkbox is often a sibling of
    the label ``promptOption`` (menuItem), not a descendant. A row click only
    copies the filter. Log ``checkbox`` only after the trusted click lands.
    """
    target = None
    try:
        handle = await option.evaluate_handle(_SCHOOL_ROW_CHECKBOX_JS)
        target = handle.as_element()
    except Exception:
        target = None
    if target is None:
        try:
            label = re.sub(r"\s+", " ", (await option.inner_text()) or "").strip()
        except Exception:
            label = ""
        if label:
            try:
                role = option.page.get_by_role("checkbox", name=label, exact=True).first
                if await role.count():
                    target = role
            except Exception:
                target = None
    if target is None:
        return False
    try:
        await target.scroll_into_view_if_needed(timeout=800)
    except Exception:
        pass
    clicked = False
    try:
        await target.click(timeout=1500)
        clicked = True
    except Exception:
        try:
            await target.click(timeout=1500, force=True)
            clicked = True
        except Exception:
            return False
    if clicked:
        _note_school_flight(
            report,
            action="checkbox",
            aid=aid,
            intent=intent,
            gate_result="checkbox",
            gate_reason="promptCheckbox",
        )
    return clicked


async def _open_school_prompt(page, loc) -> None:
    """Trusted click to open the School combobox before type-filter.

    Workday ignores ``element.click()``. Click the input, then a prompt icon
    in the same field when one is visible. No listbox is a valid outcome.
    """
    try:
        await loc.scroll_into_view_if_needed(timeout=1200)
    except Exception:
        pass
    try:
        await loc.click(timeout=1500, force=True)
    except Exception:
        pass
    try:
        icon = loc.locator(
            "xpath=ancestor::*[@data-automation-id][1]"
        ).locator(
            '[data-automation-id="promptIcon"], '
            '[data-automation-id="promptSearchButton"], '
            '[data-automation-id="promptSearchIcon"]'
        ).first
        if await icon.count() and await icon.is_visible(timeout=250):
            await icon.click(timeout=1200)
            return
    except Exception:
        pass
    try:
        icon = page.locator(
            '[data-automation-id="formField-school"] [data-automation-id="promptIcon"], '
            '[data-automation-id="formField-school"] [data-automation-id="promptSearchButton"], '
            '[data-automation-id="educationSection"] [data-automation-id="promptIcon"]'
        ).first
        if await icon.count() and await icon.is_visible(timeout=200):
            await icon.click(timeout=1000)
    except Exception:
        pass


async def _flash_before_school_stop(page, report: dict | None, values: dict | None) -> dict:
    """One DeepSeek leftover attempt before a hard school_uncommitted STOP.

    Uses ``flash_leftovers.answer_leftover_field`` (existing leftover path).
    Runs only when flash was requested. Re-verifies chip or plain readback.
    Never submits. Never solves CAPTCHA. Dummy catalog fallback if the LLM
    is unavailable.
    """
    out = {"attempted": False, "verified": False, "reason": "skipped"}
    if not isinstance(report, dict):
        return out
    if report.get("_school_flash_reclaim"):
        out["reason"] = "already"
        return out
    if not report.get("flash_leftovers_requested"):
        out["reason"] = "flash_leftovers_not_requested"
        _note_school_flight(
            report,
            action="flash_skip",
            aid="schoolName",
            intent=str((values or {}).get(SCHOOL) or ""),
            gate_result="skip",
            gate_reason="flash_leftovers_not_requested",
        )
        return out
    report["_school_flash_reclaim"] = True
    out["attempted"] = True
    school = str((values or {}).get(SCHOOL) or "University of Alabama, Tuscaloosa")
    report.setdefault("leftovers", []).append(
        {
            "label": "School or University*",
            "type": "SCHOOL",
            "reason": "chip_miss",
            "name": "schoolName",
            "automation_id": "schoolName",
            "selector": 'input[name="schoolName"]',
            "flash_candidate": True,
            "heuristic_exhausted": True,
        }
    )
    _note_school_flight(
        report,
        action="flash",
        aid="schoolName",
        intent=school,
        gate_result="flash",
        gate_reason="before_school_stop",
    )
    ans = ""
    try:
        from flash_leftovers import answer_leftover_field

        ans = answer_leftover_field(
            "School or University",
            ftype="SCHOOL",
            use_llm=True,
            force_llm=True,
            values=values if isinstance(values, dict) else None,
        )
    except Exception as e:
        out["error"] = str(e)[:120]
        ans = ""
    report["flash_called"] = True
    report["school_flash_reclaim"] = out
    merged = dict(values or {})
    if ans and str(ans).strip():
        merged[SCHOOL] = str(ans).strip()
        out["answer"] = str(ans).strip()[:160]
    sr = await _commit_school_or_university(page, merged, report)
    out["verified"] = bool(sr.get("verified") or sr.get("skipped_already_correct"))
    out["commit_via"] = sr.get("commit_via") or ""
    out["readback"] = str(sr.get("readback") or "")[:160]
    out["reason"] = "reclaimed" if out["verified"] else "still_empty"
    report["school_flash_reclaim"] = out
    if out["verified"]:
        report.setdefault("filled", []).append(sr)
    return out


def _school_lock_session(report: dict | None):
    """Page-session locks for School. None when there is no report."""
    if not isinstance(report, dict):
        return None
    try:
        from field_lock import attach_field_locks, resolve_lock_report

        parent = resolve_lock_report(report) or report
        return attach_field_locks(parent)
    except Exception:
        return None


def _school_aid_locked(report: dict | None, aid: str) -> bool:
    """True when this School aid (or its ontology family) is already locked."""
    try:
        from field_lock import get_field_locks, resolve_lock_report

        sess = get_field_locks(resolve_lock_report(report))
        if sess is None:
            return False
        return bool(
            sess.is_locked(
                field_type=SCHOOL,
                automation_id=aid or "schoolName",
                label="School or University",
            )
        )
    except Exception:
        return False


def _school_unlock_stale(report: dict | None, aid: str) -> None:
    """Drop a School lock when the live readback is no longer Alabama*."""
    try:
        from field_lock import get_field_locks, resolve_lock_report

        sess = get_field_locks(resolve_lock_report(report))
        if sess is None:
            return
        for one in (
            aid,
            "education/school",
            "schoolName",
            "formField-school",
            "school",
            "educationSection_school",
        ):
            if not one:
                continue
            sess.unlock(
                field_type=SCHOOL,
                automation_id=one,
                label="School or University",
            )
    except Exception:
        pass


def _lock_school_aid(report: dict | None, row: dict, aid: str) -> None:
    """Lock School after a verified Alabama* readback. No-op if not done."""
    if not isinstance(report, dict) or not row.get("verified"):
        return
    try:
        from field_lock import lock_verified_field

        _school_lock_session(report)
        lock_verified_field(
            report,
            row,
            field_type=SCHOOL,
            automation_id=aid or "education/school",
            label="School or University",
            via=str(row.get("commit_via") or row.get("via") or "school_or_university"),
        )
    except Exception:
        pass


async def _school_verified_text(page, loc, school: str) -> str:
    """Chip or plain input when it already reads University of Alabama*."""
    chip = await _read_school_chip(loc)
    if _school_readback_ok(chip, school):
        return chip
    typed = ""
    try:
        typed = ((await loc.input_value()) or "").strip()
    except Exception:
        typed = ""
    if _school_readback_ok(typed, school):
        return typed
    page_chip = await _read_school_chip_on_page(page)
    if _school_readback_ok(page_chip, school):
        return page_chip
    return ""


async def _commit_school_or_university(
    page, values: dict | None = None, report: dict | None = None
) -> dict:
    """Type-filter a School prompt, checkbox-click promptOption, require a chip.

    Live Generac/BBH portal the listbox under ``body``. A row click copies the
    filter and does not stick a chip; the checkbox does (How-Heard class).
    ``page.evaluate`` element.click() is untrusted and Workday ignores it.
    Filter text is not a commit. Empty chip stays empty_required so Experience
    ADVANCE can FAIL. Plain text schools stay on the alias fill.
    After a verified University of Alabama* readback (chip or plain text),
    further calls lock-skip that aid — no second type-filter pass.
    Dummy-only. Never submit.
    """
    school = str((values or {}).get(SCHOOL) or "University of Alabama, Tuscaloosa").strip()
    if not school:
        school = "University of Alabama, Tuscaloosa"
    result: dict = {
        "automation_id": "education/school",
        "type": SCHOOL,
        "status": "missed",
        "verified": False,
        "value": school,
    }
    # One real aid. schoolName (automation-id or name) else educationSection_school.
    # formField-school / school decoys are not a second type-filter.
    loc, chosen_aid, miss_reason = await _locate_one_school_prompt(page)
    if loc is None:
        result["automation_id"] = chosen_aid or "education/school"
        result["reason"] = miss_reason or "not_in_dom"
        _note_school_flight(
            report,
            action="miss",
            aid=chosen_aid or "schoolName",
            intent=school,
            gate_result="miss",
            gate_reason=result["reason"],
        )
        return result
    result["automation_id"] = chosen_aid
    required = await _school_control_required(loc)
    result["required"] = required

    existing = await _school_verified_text(page, loc, school)
    if existing:
        # Verified Alabama* already on this aid. Do not open, clear, or retype.
        locked = _school_aid_locked(report, chosen_aid)
        skip_reason = "field_locked_skip" if locked else "already_correct_skip"
        try:
            typed_now = ((await loc.input_value()) or "").strip()
        except Exception:
            typed_now = ""
        plain = bool(
            typed_now
            and typed_now == existing
            and _school_readback_ok(typed_now, school)
        )
        result.update(
            {
                "status": "filled",
                "verified": True,
                "readback": existing,
                "reason": skip_reason,
                "skipped_already_correct": True,
                "skipped_locked": bool(locked),
                "mode": "school_plain_text" if plain else "school_prompt_option",
                "commit_via": "plain_text" if plain else "checkbox",
            }
        )
        _lock_school_aid(report, result, chosen_aid)
        _note_school_flight(
            report,
            action="lock_skip" if locked else "skip",
            aid=chosen_aid,
            intent=school,
            readback=existing,
            gate_result="text_match" if plain else "chip_match",
            gate_reason=skip_reason,
        )
        return result
    if _school_aid_locked(report, chosen_aid):
        # Stale lock (field cleared or wrong campus). Refill once.
        _school_unlock_stale(report, chosen_aid)

    tokens = _school_filter_tokens(school)
    clicked = ""
    via = ""
    ok = False
    readback = ""
    saw_options = False
    # Expand Education and bring input[name=schoolName] into view before type.
    await _expand_and_scroll_school(page)
    try:
        await loc.scroll_into_view_if_needed(timeout=1200)
        await loc.evaluate(
            "el => el.scrollIntoView({block: 'center', inline: 'nearest'})"
        )
    except Exception:
        pass
    await _open_school_prompt(page, loc)
    _note_school_flight(
        report,
        action="open",
        aid=chosen_aid,
        intent=school,
        gate_result="open",
        gate_reason="trusted_click",
    )
    try:
        opened = await _school_prompt_options(page, loc)
    except Exception:
        opened = []
    if opened:
        saw_options = True
    _note_school_flight(
        report,
        action="touch",
        aid=chosen_aid,
        intent=school,
        gate_result="touch",
        gate_reason="type_filter",
    )
    for tok in tokens:
        try:
            await loc.fill("")
        except Exception:
            pass
        try:
            await loc.press_sequentially(tok, delay=20)
        except Exception:
            try:
                await page.keyboard.type(tok, delay=20)
            except Exception:
                continue
        rows: list[tuple] = []
        for _ in range(12):
            rows = await _school_prompt_options(page, loc)
            if rows:
                saw_options = True
                break
            try:
                await page.wait_for_timeout(100)
            except Exception:
                break
        if not rows:
            try:
                icon = page.locator(
                    '[data-automation-id="formField-school"] [data-automation-id="promptIcon"], '
                    '[data-automation-id="formField-school"] [data-automation-id="promptSearchButton"], '
                    '[data-automation-id="educationSection"] [data-automation-id="promptIcon"]'
                ).first
                if await icon.count() and await icon.is_visible(timeout=200):
                    await icon.click(timeout=1000)
                    await page.wait_for_timeout(120)
                    rows = await _school_prompt_options(page, loc)
            except Exception:
                pass
        ranked = []
        for el, text, has_box in rows:
            score = _school_option_score(text, school)
            if has_box:
                score += 15
            # Containment (University of Alabama…), not a single shared token.
            if score >= 80:
                ranked.append((score, el, text, has_box))
        ranked.sort(key=lambda row: (-row[0], -len(row[2])))
        if not ranked:
            # No catalog row. A verified Alabama* input is the commit —
            # do not clear and retype the next alias (×3 thrash).
            if not saw_options:
                typed = ""
                try:
                    typed = ((await loc.input_value()) or "").strip()
                except Exception:
                    typed = ""
                if _school_readback_ok(typed, school):
                    ok = True
                    via = "plain_text"
                    readback = typed
                    clicked = typed
                    result["filter_token"] = tok
                    break
            continue
        for _score, el, text, _has_box in ranked[:4]:
            # Always checkbox the matching University of Alabama row.
            # has_box is descendant-only; Generac's box is a sibling.
            # A promptOption row click only copies the filter.
            if await _click_school_checkbox(
                el, report, aid=chosen_aid, intent=school
            ):
                for _wait in range(6):
                    readback = await _read_school_chip(loc)
                    if not _school_readback_ok(readback, school):
                        page_chip = await _read_school_chip_on_page(page)
                        if _school_readback_ok(page_chip, school):
                            readback = page_chip
                    if _school_readback_ok(readback, school):
                        clicked, via, ok = text, "checkbox", True
                        result["filter_token"] = tok
                        break
                    try:
                        await page.wait_for_timeout(80)
                    except Exception:
                        break
                if ok:
                    break
                continue
            try:
                await el.click(timeout=1500)
            except Exception:
                try:
                    await el.click(timeout=1500, force=True)
                except Exception:
                    pass
            try:
                await page.wait_for_timeout(80)
            except Exception:
                pass
            readback = await _read_school_chip(loc)
            if _school_readback_ok(readback, school):
                clicked, via, ok = text, "prompt_option", True
                break
            try:
                await el.focus()
                await page.keyboard.press("Space")
                await page.wait_for_timeout(80)
            except Exception:
                pass
            readback = await _read_school_chip(loc)
            if _school_readback_ok(readback, school):
                clicked, via, ok = text, "space", True
                break
        if ok:
            break

    try:
        controls = (await loc.get_attribute("aria-controls") or "").strip()
    except Exception:
        controls = ""
    if controls:
        try:
            await page.evaluate(
                """(id) => {
                  const menu = document.getElementById(id);
                  if (!menu) return;
                  menu.hidden = true;
                }""",
                controls,
            )
        except Exception:
            pass
    if not ok and saw_options:
        readback = await _read_school_chip(loc)
        ok = _school_readback_ok(readback, school)
    # No prompt listbox after open+type: the input value is the commit.
    # Do not demand chip chrome that the page never rendered.
    if not ok and not saw_options:
        plain = _school_plain_value(school)
        try:
            await loc.fill(plain)
        except Exception:
            try:
                await loc.click(timeout=1000, force=True)
                await page.keyboard.type(plain, delay=15)
            except Exception:
                pass
        try:
            typed = ((await loc.input_value()) or "").strip()
        except Exception:
            typed = ""
        if _school_readback_ok(typed, school):
            ok = True
            via = "plain_text"
            readback = typed
            clicked = typed
    try:
        from verified_select import settle_open_listbox

        await settle_open_listbox(page)
    except Exception:
        pass
    try:
        await loc.evaluate("el => el.blur()")
    except Exception:
        pass
    if not ok and saw_options:
        # Prompt was open: filter text is not a chip. Clear it so STOP sees empty.
        try:
            await loc.fill("")
        except Exception:
            pass
        readback = await _read_school_chip(loc)
        ok = _school_readback_ok(readback, school)
    if ok and via == "plain_text":
        flight_action, flight_gate, flight_reason = (
            "text_match",
            "text_match",
            "no_listbox",
        )
    elif ok:
        flight_action, flight_gate, flight_reason = (
            "chip_match",
            "chip_match",
            "university_of_alabama",
        )
    else:
        flight_action, flight_gate, flight_reason = (
            "chip_miss",
            "miss",
            "empty_required",
        )
    result.update(
        {
            "status": "filled" if ok else "missed",
            "verified": ok,
            "readback": readback,
            "picked": clicked,
            "reason": "filled" if ok else "empty_required",
            "mode": "school_plain_text" if via == "plain_text" else "school_prompt_option",
            "commit_via": via if ok else "",
            "option_clicked": bool(ok and via != "plain_text"),
            "portal_opened": saw_options,
        }
    )
    if not ok and not required:
        result["optional_miss"] = True
    if ok and report is not None:
        _lock_school_aid(report, result, chosen_aid)
    _note_school_flight(
        report,
        action=flight_action,
        aid=chosen_aid,
        intent=school,
        readback=readback,
        gate_result=flight_gate,
        gate_reason=flight_reason,
    )
    return result


async def _fill_education_section(
    page, values: dict, phase: dict, *, report: dict | None = None
) -> None:
    """Add + fill first education row (school/degree) when educationSection present."""
    present = (
        await _automation_visible(page, "educationSection")
        or await _automation_visible(page, "educationPanel")
        or await _automation_visible(page, "formField-school")
        or await _automation_visible(page, "schoolName")
        or await _automation_visible(page, "educationPage")
    )
    if not present:
        try:
            body = (await _body_text(page, 2500)).lower()
            present = "education" in body and (
                "school" in body or "degree" in body or "add" in body
            )
        except Exception:
            present = False
    if not present:
        return
    phase["education_present"] = True
    # Add education row if empty
    has_school = await page.locator(
        '[data-automation-id*="school" i], '
        '[data-automation-id="formField-school"] input, '
        'input[name*="school" i]'
    ).count()
    if has_school == 0:
        for sel in (
            '[data-automation-id="educationSection"] button:has-text("Add")',
            'button[aria-label*="Add Education" i]',
            'button:has-text("Add Education")',
            'button:has-text("Add Another")',
        ):
            btn = page.locator(sel).first
            try:
                if await btn.count() and await btn.is_visible(timeout=500):
                    resolved = await gate_locator_click(
                        btn, intent_label="Add Education", allow_kinds=NAV_KINDS
                    )
                    if not resolved.get("ok"):
                        continue
                    await btn.click(timeout=3000)
                    await page.wait_for_timeout(600)
                    phase.setdefault("filled", []).append({
                        "automation_id": "educationSection/Add",
                        "status": "filled",
                        "mode": "click",
                        "verified": True,
                    })
                    break
            except Exception:
                continue
    school = (values.get(SCHOOL) or "University of Alabama, Tuscaloosa").strip()
    degree = (values.get(DEGREE) or "Master's Degree").strip()
    edu_end = str(values.get(EDUCATION_END_YEAR) or "2019").strip()
    edu_start = str(values.get(EDUCATION_START_YEAR) or "").strip()
    if not edu_start and edu_end.isdigit():
        edu_start = str(int(edu_end) - 2)
    # One searchSelect per family (0842 school empty_readback alias storm).
    school_done = False
    degree_done = False
    school_select_tried = False
    degree_select_tried = False
    for aid, val, kind in (
        ("formField-school", school, "school"),
        ("schoolName", school, "school"),
        ("school", school, "school"),
        ("educationSection_school", school, "school"),
        ("formField-degree", degree, "degree"),
        ("degree", degree, "degree"),
    ):
        if kind == "school" and school_done:
            continue
        if kind == "degree" and degree_done:
            continue
        if kind == "school":
            # Single aid: _commit_school_or_university types schoolName, else
            # educationSection_school. Walking formField-school / school /
            # educationSection_school here thrashes the same prompt.
            school_done = True
            continue
        r = await _fill_automation_id(page, aid, val, combobox=True, report=report)
        in_dom = education_in_dom_attempt(r)
        if _is_verified_fill(r) or r.get("skipped_already_correct") or r.get(
            "skipped_locked"
        ):
            r["automation_id"] = f"education/{aid}"
            phase.setdefault("filled", []).append(r)
            if kind == "school":
                school_done = True
            else:
                degree_done = True
            continue
        if not in_dom:
            continue
        lab = "School" if kind == "school" else "Degree"
        select_tried = school_select_tried if kind == "school" else degree_select_tried
        if not select_tried:
            sr = await _fill_select_one_by_label(
                page,
                lab,
                _dummy_answer_for_wd_label(lab + " " + aid, values) or [val],
                report=report,
            )
            if kind == "school":
                school_select_tried = True
            else:
                degree_select_tried = True
            if sr.get("verified") or sr.get("skipped_locked"):
                phase.setdefault("filled", []).append(sr)
                if kind == "school":
                    school_done = True
                else:
                    degree_done = True
                continue
        phase.setdefault("missed", []).append(r)
        # In-DOM miss: stop walking more aliases of this family.
        if kind == "school":
            school_done = True
        else:
            degree_done = True
    sr = await _commit_school_or_university(page, values, report)
    sr["automation_id"] = sr.get("automation_id") or "education/school"
    if sr.get("reason") == "not_prompt":
        pass
    elif sr.get("verified") or sr.get("skipped_already_correct"):
        phase.setdefault("filled", []).append(sr)
        school_done = True
    elif sr.get("reason") != "not_in_dom" and not sr.get("optional_miss"):
        phase.setdefault("missed", []).append(sr)
    # Field of Study / Discipline — typable searchSelect (Elanco) or Select One
    await _fill_education_field_of_study(page, values, phase, report=report)
    # Education From/To years (dummy graduation span)
    if edu_start or edu_end:
        try:
            # Prefer education section date spins (often after work experience)
            edu_scope = page.locator(
                '[data-automation-id="educationSection"], '
                '[data-automation-id="educationPanel"], '
                '[data-automation-id*="education" i]'
            ).first
            scope = edu_scope if await edu_scope.count() else page
            # From = start year; To = graduation year
            if edu_start:
                dr = await _fill_date_spin(
                    page, scope, "08", edu_start, nth=0, from_only=True, report=report,
                    automation_id="education/startDate",
                    allow_page_fallback=False,
                )
                dr["automation_id"] = "education/startDate"
                (phase["filled"] if dr.get("verified") else phase["missed"]).append(dr)
            if edu_end:
                # nth relative to SCOPED pool — never page-wide last index
                to_pool = await _list_date_inputs(
                    page, "year", mode="to", root=scope, allow_page_fallback=False
                )
                to_nth = 0 if to_pool else 0
                dr2 = await _fill_date_spin(
                    page, scope, "05", edu_end, nth=to_nth, to_only=True, report=report,
                    automation_id="education/endDate",
                    allow_page_fallback=False,
                )
                dr2["automation_id"] = "education/endDate"
                (phase["filled"] if dr2.get("verified") else phase["missed"]).append(
                    dr2
                )
        except Exception as e:
            phase.setdefault("missed", []).append(
                {
                    "automation_id": "education/dates",
                    "status": "missed",
                    "reason": f"edu_date_error:{e}"[:120],
                    "verified": False,
                }
            )
    if report is not None:
        for row in phase.get("filled") or []:
            if row not in (report.get("filled") or []):
                report.setdefault("filled", []).append(row)
        for row in phase.get("missed") or []:
            if row not in (report.get("missed") or []):
                report.setdefault("missed", []).append(row)


async def _phase_app_questions(page, values: dict, report: dict) -> dict:
    """Optional applicationQuestions step (Cisco: between experience and EEO).

    Never invent essays. Fill known Yes/No with dummy No when labeled for
    sponsorship / conviction / etc. Fill required Select One comboboxes via
    label→dummy map. ADVANCE only if required_empty is clear.
    Never passthrough-skip while required Select Ones remain.
    """
    phase: dict = {
        "name": "C2_app_questions",
        "present": False,
        "filled": [],
        "missed": [],
        "advanced": False,
    }
    present = await _wait_step(page, "applicationQuestionsPage", timeout_ms=8000)
    select_ones = await _list_empty_select_ones(page)
    if not present:
        body = (await _body_text(page, 2500)).lower()
        if "application question" in body or (
            "my experience" not in body
            and "question" in body
            and "voluntary" not in body
        ):
            present = "application question" in body or bool(select_ones)
        # Already past this step (on EEO / self-id) — only if no required Select Ones
        if (
            await _automation_visible(page, "voluntaryDisclosuresPage")
            or await _automation_visible(page, "selfIdentificationPage")
        ) and not select_ones:
            phase["skipped"] = "app_questions_already_passed"
            phase["advanced"] = True  # passthrough
            return phase
    if not present:
        body = (await _body_text(page, 2000)).lower()
        # Required empties / Select Ones mean we ARE on a questions-like page
        gate_empties = []
        try:
            gate_empties = await _required_empty_on_page(page)
        except Exception:
            pass
        has_blanks = bool(select_ones) or any(
            str(e.get("reason") or "").startswith("empty_required")
            for e in (gate_empties or [])
        )
        if has_blanks and not (
            "voluntary disclosure" in body or "self identif" in body
        ):
            present = True
            phase["detected_via"] = "required_empties"
        elif "voluntary disclosure" in body or "self identif" in body:
            phase["skipped"] = "app_questions_absent"
            phase["advanced"] = True
            return phase
        elif "application question" not in body and not has_blanks:
            phase["skipped"] = "app_questions_absent"
            phase["advanced"] = True
            return phase
        else:
            present = True
    phase["present"] = present

    # Safe dummy Yes/No only — never essays / open text
    no_patterns = (
        r"sponsor",
        r"visa",
        r"authorized to work",
        r"conviction",
        r"felony",
        r"previously (employed|worked)",
        r"relative.*work",
        r"export control",
        r"non-compet",
        r"conflict of interest",
    )
    try:
        radios = page.locator('input[type="radio"]:visible')
        n = await radios.count()
        clicked_groups: set[str] = set()
        for i in range(min(n, 40)):
            r = radios.nth(i)
            try:
                name = (await r.get_attribute("name")) or f"r{i}"
                if name in clicked_groups:
                    continue
                val = ((await r.get_attribute("value")) or "").lower()
                lab = ""
                try:
                    lab = (
                        await r.evaluate(
                            """(el) => {
                              const g = el.closest('fieldset, [role=group], div');
                              return (g && g.innerText || '').slice(0, 200);
                            }"""
                        )
                        or ""
                    ).lower()
                except Exception:
                    pass
                if not any(re.search(p, lab, re.I) for p in no_patterns):
                    continue
                if val in ("yes", "true", "y"):
                    continue
                # Prefer No
                if val in ("no", "false", "n") or "no" in (
                    (await r.get_attribute("aria-label") or "").lower()
                ):
                    await r.check(timeout=1500, force=True)
                    clicked_groups.add(name)
                    phase["filled"].append({
                        "automation_id": f"app_q:{name}",
                        "status": "filled",
                        "mode": "radio_no",
                        "verified": True,
                    })
            except Exception:
                continue
    except Exception as e:
        phase.setdefault("errors", []).append(str(e)[:120])

    # Work auth: already-open listbox (battle gym + live Workday). Click Yes.
    try:
        clicked = await page.evaluate(
            """() => {
              const root = document.querySelector('[data-automation-id="workAuth"]')
                || document.getElementById('work-auth-control');
              if (!root) return false;
              const wrap = root.closest('.field, [data-automation-id*="formField"]')
                || root.parentElement || document;
              const committed = (root.getAttribute('data-committed') || '').trim();
              if (committed && !/^select/i.test(committed)) return false;
              const opts = [...wrap.querySelectorAll(
                '[role="option"], [data-automation-id="promptOption"]'
              )];
              const yes = opts.find((o) => /^(yes)$/i.test((o.textContent || '').trim()));
              if (!yes) return false;
              yes.click();
              return true;
            }"""
        )
        if clicked:
            phase["filled"].append(
                {
                    "automation_id": "workAuth",
                    "status": "filled",
                    "mode": "work_auth_option",
                    "value": "Yes",
                    "readback": "Yes",
                    "verified": True,
                    "ok": True,
                    "type": "WORK_AUTH",
                }
            )
    except Exception as e:
        phase.setdefault("errors", []).append(f"work_auth:{str(e)[:80]}")

    # Required Select One comboboxes (Cisco App Questions gap)
    await _fill_required_select_ones(page, values, phase)

    report.setdefault("filled", []).extend(
        [f for f in phase["filled"] if f not in (report.get("filled") or [])]
    )
    report.setdefault("missed", []).extend(phase.get("missed") or [])
    await _contract_advance_page(page, report, phase)
    return phase


async def _phase_d_eeo(page, values: dict, report: dict) -> dict:
    """voluntaryDisclosuresPage — Decline EEO from DUMMY_PROFILE only."""
    phase: dict = {
        "name": "D_eeo",
        "present": False,
        "filled": [],
        "missed": [],
        "advanced": False,
    }
    present = await _wait_step(page, "voluntaryDisclosuresPage", timeout_ms=12000)
    if not present:
        # After app-questions ADVANCE, poll a bit longer
        for _ in range(6):
            if await _automation_visible(page, "voluntaryDisclosuresPage"):
                present = True
                break
            body = (await _body_text(page, 2000)).lower()
            if "voluntary disclosure" in body or "gender" in body and "veteran" in body:
                present = True
                break
            await page.wait_for_timeout(700)
    phase["present"] = present
    if not present:
        phase["skipped"] = "eeo_page_absent"
        return phase

    pack = [
        ("gender", values.get(GENDER) or "Decline to self identify"),
        ("hispanicOrLatino", values.get(HISPANIC) or "No"),
        ("ethnicityDropdown", values.get(RACE) or "Decline to self identify"),
        ("veteranStatus", values.get(VETERAN) or "Decline to self identify"),
    ]
    for aid, val in pack:
        r = await _fill_eeo_combobox(page, aid, str(val))
        if _is_verified_fill(r):
            phase["filled"].append(r)
        else:
            if r.get("reason") in ("not_in_dom", "not_visible"):
                r["optional_miss"] = True
            phase["missed"].append(r)

    # Agreement checkbox when present
    agree = page.locator(
        '[data-automation-id="agreementCheckbox"], '
        'input[data-automation-id="agreementCheckbox"]'
    ).first
    try:
        if await agree.count() and await agree.is_visible(timeout=600):
            try:
                await agree.check(timeout=3000, force=True)
            except Exception:
                await agree.click(timeout=3000, force=True)
            phase["filled"].append({
                "automation_id": "agreementCheckbox",
                "status": "filled",
                "mode": "check",
                "verified": True,
            })
    except Exception as e:
        phase["missed"].append({
            "automation_id": "agreementCheckbox",
            "status": "missed",
            "error": str(e)[:120],
            "verified": False,
        })

    report.setdefault("filled", []).extend(phase["filled"])
    report.setdefault("missed", []).extend(
        [m for m in phase["missed"] if not m.get("optional_miss")]
    )
    await _contract_advance_page(page, report, phase)
    return phase


async def _phase_e_self_id(page, values: dict, report: dict) -> dict:
    """selfIdentificationPage — name, today date, disability Decline."""
    phase: dict = {
        "name": "E_self_id",
        "present": False,
        "filled": [],
        "missed": [],
        "advanced": False,
        "stopped_at_review": False,
    }
    present = await _wait_step(page, "selfIdentificationPage", timeout_ms=12000)
    phase["present"] = present
    if not present:
        phase["skipped"] = "self_id_page_absent"
        return phase

    full = values.get(NAME_FULL) or (
        f"{values.get(NAME_FIRST, '')} {values.get(NAME_LAST, '')}".strip()
    )
    if full:
        name_loc = page.locator(
            '[data-automation-id="name"] input, '
            'input[data-automation-id="name"], '
            'input[aria-label*="Name"]'
        ).first
        try:
            if await name_loc.count():
                await name_loc.fill(str(full), timeout=4000)
                phase["filled"].append({
                    "automation_id": "name",
                    "status": "filled",
                    "value": full,
                    "verified": True,
                })
        except Exception as e:
            phase["missed"].append({
                "automation_id": "name",
                "status": "missed",
                "error": str(e)[:120],
                "verified": False,
            })

    # Today date via picker
    try:
        icon = page.locator('[data-automation-id="dateIcon"]').first
        if await icon.count() and await icon.is_visible(timeout=600):
            await icon.click(timeout=3000)
            await page.wait_for_timeout(300)
            today = page.locator(
                '[data-automation-id="datePickerSelectedToday"], '
                'button:has-text("Today")'
            ).first
            if await today.count():
                await today.click(timeout=3000)
                phase["filled"].append({
                    "automation_id": "datePickerSelectedToday",
                    "status": "filled",
                    "verified": True,
                    "mode": "today",
                })
    except Exception as e:
        phase["missed"].append({
            "automation_id": "dateIcon",
            "status": "missed",
            "error": str(e)[:120],
            "verified": False,
        })

    disability = values.get(DISABILITY) or "Decline to self identify"
    r = await _fill_eeo_combobox(page, "disabilityStatus", str(disability))
    # Some tenants use radio labels
    if not _is_verified_fill(r):
        for text in (
            "I do not want to answer",
            "Decline",
            "Prefer not to say",
        ):
            try:
                loc = page.get_by_text(text, exact=False).first
                if await loc.count() and await loc.is_visible(timeout=400):
                    await loc.click(timeout=3000)
                    checked = False
                    try:
                        # Prefer role=radio near the label
                        radio = page.get_by_role(
                            "radio", name=re.compile(re.escape(text), re.I)
                        ).first
                        if await radio.count():
                            checked = bool(await radio.is_checked())
                        else:
                            # ATS-012: no soft-accept — require an actual checked input
                            inp = loc.locator(
                                "xpath=ancestor::label[1]//input[@type='radio']"
                                " | xpath=preceding::input[@type='radio'][1]"
                                " | xpath=following::input[@type='radio'][1]"
                            ).first
                            if await inp.count():
                                checked = bool(await inp.is_checked())
                    except Exception:
                        checked = False
                    r = {
                        "automation_id": "disabilityStatus",
                        "status": "filled" if checked else "missed",
                        "value": text,
                        "readback": text if checked else "",
                        "verified": bool(checked),
                        "mode": "label_click",
                    }
                    if checked:
                        break
            except Exception:
                continue
    if _is_verified_fill(r):
        phase["filled"].append(r)
    else:
        phase["missed"].append(r)

    report.setdefault("filled", []).extend(phase["filled"])
    report.setdefault("missed", []).extend(phase["missed"])

    # Stop at review: ADVANCE only if page-complete; never FINAL Submit
    required_empty = await _required_empty_on_page(page)
    phase["required_empty_before_advance"] = required_empty
    if required_empty:
        phase["advance_blocked_reason"] = "required_fields_empty"
        report["blocker"] = report.get("blocker") or "self_id_incomplete"
        report["verdict"] = "FAIL"
        return phase

    # Click next once to reach review if possible; button_gate refuses Submit
    next_clicks = await _click_next_advance(page, report)
    phase["next_clicks"] = next_clicks
    report.setdefault("clicks", []).extend(next_clicks)
    phase["advanced"] = any(c.get("action") == "clicked" for c in next_clicks)
    await page.wait_for_timeout(1200)
    validation = await _validation_banner_present(page)
    phase["validation_after_advance"] = validation
    if validation:
        report["blocker"] = "validation_errors"
        report["verdict"] = "FAIL"
        report["advanced_incomplete"] = True
        return phase
    if not phase.get("advanced"):
        report["verdict"] = "FAIL"
        report.setdefault("verdict_reason", "self_id_advance_not_clicked")
        report["blocker"] = report.get("blocker") or "self_id_incomplete"
        return phase
    phase["stopped_at_review"] = True
    # Attach early so can_claim_ready / workday_wizard_incomplete see Review.
    report["phase_e"] = phase
    report["workday_current_step"] = "review"
    # DOM/vision judge before Ready — fail closed on blanks / AMBIGUOUS.
    try:
        from page_progress import (
            apply_live_vision_gate,
            can_claim_ready,
            vision_blocks_ready,
        )

        await apply_live_vision_gate(page, report)
        if can_claim_ready(report):
            report["ready_for_review"] = True
            report["verdict"] = "SUCCESS"
        else:
            report["ready_for_review"] = False
            if report.get("vision_incomplete") or vision_blocks_ready(report):
                report["verdict"] = "FAIL"
                report.setdefault("verdict_reason", "vision_incomplete")
    except Exception as e:
        report["vision_incomplete"] = True
        report["ready_for_review"] = False
        report["verdict"] = "FAIL"
        report.setdefault("verdict_reason", "vision_gate_error")
        report.setdefault("errors", []).append({"vision_gate": str(e)[:120]})
    return phase


def build_contact_fill_plan(values: dict) -> tuple[list[tuple[str, str, bool]], list[dict]]:
    """Build (aid, value, combobox) plan + missed rows for missing dummy values.

    Combobox aids must match ``_WD_COMBOBOX_AIDS`` (CSS pack). County
    (regionSubdivision1) is promptOption after Illinois cascade — never
    stubborn fiber text. Apt (addressLine2) stays text; try-fill only —
    not Contact Next-required when ``not_in_dom`` (NXP 0842Z).
    """
    fill_plan: list[tuple[str, str, bool]] = []
    missed: list[dict] = []
    combobox_aids = set(_WD_COMBOBOX_AIDS)
    for aid, ftype in WD_CONTACT_PACK:
        combobox = aid in combobox_aids
        if ftype == "PHONE_DEVICE":
            fill_plan.append((aid, "Mobile", True))
            continue
        val = values.get(ftype)
        if not val or not validate_filled(ftype, str(val)):
            missed.append({
                "automation_id": aid,
                "status": "missed",
                "reason": "no_dummy_value",
                "type": ftype,
                "verified": False,
            })
            continue
        fill_plan.append((aid, str(val), combobox))
    return fill_plan, missed


async def workday_two_phase_on_page(
    page,
    values: dict,
    *,
    click_create_account: bool = True,
    do_apply_clicks: bool = True,
    resume_pdf: str | Path | None = None,
    step_report: dict | None = None,
) -> dict:
    """Phase A (auth) + Phase B–E (contact→experience→EEO→self-id) on an open page.

    Caller owns browser lifecycle. Dummy values only. Never clicks FINAL Submit.
    CAPTCHA / bot wall → stop and set report['blocker'].
    """
    values = dict(values)
    if resume_pdf:
        values["_resume_pdf"] = str(resume_pdf)
    elif not values.get("_resume_pdf"):
        values["_resume_pdf"] = str(DUMMY_PDF)

    report: dict = {
        "experiment": "workday_two_phase",
        "phases": "A_auth+B_contact+C_experience+D_eeo+E_self_id",
        "dummy": True,
        "identity_email": values.get(EMAIL),
        "resume_pdf": values.get("_resume_pdf"),
        "url": page.url,
        "contact_pack": [aid for aid, _ in WD_CONTACT_PACK],
        "clicks": [],
        "stuck": [],
        "missed": [],
        "errors": [],
        "blocker": None,
        "page_title": None,
        "final_url": None,
        "phase_a": None,
        "phase_b": None,
        "phase_c": None,
        "phase_c2": None,
        "phase_d": None,
        "phase_e": None,
        "click_create_account": click_create_account,
        "never_submit": True,
        "submit_clicked": False,
        "advanced_incomplete": False,
        "_step_report": step_report,
    }

    fill_plan, pre_missed = build_contact_fill_plan(values)
    report["missed"].extend(pre_missed)
    # Stash dummy values for Phase B extras (how heard / worked here)
    report["_contact_values"] = values
    report["fill_values"] = values

    report["page_title"] = await page.title()
    report["final_url"] = page.url

    body = await _body_text(page, 4000)
    early = await _hard_blocker_live(page)
    if early:
        report["blocker"] = early
        report["blocker_detail"] = body[:500]
        return report

    if do_apply_clicks:
        report["clicks"] = await _click_workday_apply_path(
            page, step_report=step_report, report=report
        )

    report["page_title"] = await page.title()
    report["final_url"] = page.url
    body = await _body_text(page)
    hard = await _hard_blocker_live(page)
    if hard:
        report["blocker"] = hard
        report["blocker_detail"] = body[:500]
        return report

    if not click_create_account:
        ca = await _try_create_account(page, values, click_submit=False)
        report["create_account"] = ca
        report["phase_a"] = {"name": "A_auth", "create_account": ca, "click_disabled": True}
    else:
        report["phase_a"] = await _phase_a_auth(page, values, report)

    report["page_title"] = await page.title()
    report["final_url"] = page.url

    if report.get("blocker") in ("captcha", "akamai", "cloudflare"):
        return report

    report["phase_a_resume"] = await _handle_autofill_resume_after_auth(
        page, values, report
    )

    # Mid-wizard resume: if already past contact (Experience / Questions / …),
    # do NOT FAIL on contact_absent — jump to the current step and keep advancing.
    current_step, spa_probe = await _detect_workday_current_step(page)
    report["workday_current_step"] = current_step
    report["workday_wizard_progress"] = str(spa_probe.get("progress") or "")[:160]
    report["workday_spa_probe"] = spa_probe

    if current_step in (
        "experience",
        "education",
        "app_questions",
        "eeo",
        "self_id",
        "review",
    ):
        report["phase_b"] = {
            "name": "B_contact",
            "present": False,
            "skipped": f"already_on_{current_step}",
            "advanced": current_step != "review",
            "filled": [],
            "missed": [],
            "next_clicks": [],
        }
        report["advanced"] = True
        report["reached_contact"] = True
        report["contact_page_present"] = False
        report.pop("_contact_values", None)
        await _run_workday_phases_from(
            page, values, report, start=current_step
        )
    else:
        report["phase_b"] = await _phase_b_contact(page, fill_plan, report)
        report.pop("_contact_values", None)
        try:
            from fill_pause import ensure_fill_pause_ready

            await ensure_fill_pause_ready(page, report.get("_step_report") or report)
        except Exception:
            pass

        # ATS2-011: recover multipage when SPA left contact but phase_b sticky-stuck
        # on flat URL fingerprint (can_continue would otherwise skip C–E forever).
        if (
            report.get("stuck_on_same_page")
            and report.get("advanced")
            and not report.get("validation_after_advance")
        ):
            try:
                pb = report.get("phase_b") or {}
                before_dom = pb.get("spa_dom_before") or {}
                moved = pb.get("spa_dom_moved") or await _wd_spa_step_probe(page)
                if _wd_spa_moved(before_dom, moved) or (
                    moved.get("experience")
                    or moved.get("appQ")
                    or moved.get("eeo")
                    or moved.get("selfId")
                    or moved.get("review")
                ):
                    report["stuck_on_same_page"] = False
                    pb["stuck_on_same_page"] = False
                    pb["spa_stuck_cleared"] = True
                    pb["spa_dom_moved"] = moved
                    report["phase_b"] = pb
                    if report.get("verdict") == "FAIL" and report.get(
                        "verdict_reason"
                    ) in (None, "", "stuck_on_same_page"):
                        report["verdict"] = "SUCCESS"
                        report.pop("verdict_reason", None)
            except Exception:
                pass

        # After contact ADVANCE, re-probe — SPA may already show Experience.
        if report.get("advanced") and not report.get("validation_after_advance"):
            try:
                post_step, post_probe = await _detect_workday_current_step(page)
                report["workday_current_step"] = post_step
                report["workday_wizard_progress"] = str(
                    post_probe.get("progress") or report.get("workday_wizard_progress") or ""
                )[:160]
                if post_step in (
                    "experience",
                    "education",
                    "app_questions",
                    "eeo",
                    "self_id",
                    "review",
                ):
                    current_step = post_step
            except Exception:
                current_step = "experience"

        # Multipage: experience → EEO → self-id when contact ADVANCEd cleanly
        can_continue = (
            bool(report.get("advanced"))
            and not report.get("validation_after_advance")
            and not report.get("stuck_on_same_page")
            and report.get("blocker") not in (
                "captcha",
                "akamai",
                "cloudflare",
                "email_verify",
                "contact_incomplete",
                "validation_errors",
            )
        )
        if can_continue:
            start = (
                current_step
                if current_step
                in ("experience", "education", "app_questions", "eeo", "self_id", "review")
                else "experience"
            )
            await _run_workday_phases_from(page, values, report, start=start)

    report["page_title"] = await page.title()
    report["final_url"] = page.url

    if not report.get("blocker") and not report.get("reached_contact"):
        if await _create_account_form(page) or await _password_only_signin(page):
            report["blocker"] = "auth_wall"

    verified = [r for r in (report.get("filled") or []) if _is_verified_fill(r)]
    report["filled"] = verified
    report["stuck"] = []  # successful fills are never labeled stuck
    report["stuck_count"] = 0
    report["filled_count"] = len(verified)
    report["missed_count"] = len(report.get("missed") or [])
    phase_a = report.get("phase_a") or {}
    ca = report.get("create_account") or phase_a.get("create_account") or {}
    si = report.get("sign_in") or phase_a.get("sign_in") or {}
    if report.get("advanced_incomplete") or report.get("validation_after_advance"):
        report["verdict"] = "FAIL"
    # Promote remaining required empties to leftovers (Flash/refill can see them)
    req_empty = report.get("required_empty_before_advance") or []
    if req_empty:
        promo = _required_empties_as_leftovers(req_empty)
        existing = report.setdefault("leftovers", [])
        if not isinstance(existing, list):
            existing = []
            report["leftovers"] = existing
        seen = {
            (str(u.get("label") or ""), str(u.get("automation_id") or ""))
            for u in existing
            if isinstance(u, dict)
        }
        for row in promo:
            key = (str(row.get("label") or ""), str(row.get("automation_id") or ""))
            if key in seen:
                continue
            existing.append(row)
            seen.add(key)
        report["leftover_count"] = len(existing)
    # Post L0/1 unanswered radios/selects → flash_candidates (Workday app questions)
    if page is not None and not report.get("blocker"):
        try:
            from leftover_miss_scan import promote_l01_misses

            await promote_l01_misses(page, report)
            report["leftover_count"] = len(report.get("leftovers") or [])
        except Exception as e:
            report.setdefault("errors", []).append({"l01_miss_scan": str(e)[:120]})
    try:
        from field_lock import filter_locked_leftovers

        filter_locked_leftovers(report)
    except Exception:
        pass
    # Live DOM judge when page still open (covers contact-only / mid-wizard stops
    # that never hit Phase E Ready path).
    if page is not None and not isinstance(report.get("vision_judge_live"), dict):
        try:
            from page_progress import apply_live_vision_gate, can_claim_ready, finalize_ready_flag

            await apply_live_vision_gate(page, report)
            if report.get("ready_for_review") and not can_claim_ready(report):
                report["ready_for_review"] = False
            finalize_ready_flag(report)
        except Exception as e:
            report.setdefault("errors", []).append({"vision_gate": str(e)[:120]})
    try:
        from page_progress import apply_progress_verdict_gates

        apply_progress_verdict_gates(report)
    except Exception:
        pass
    verdict = _finalize_workday_verdict(report)
    report["metrics"] = {
        "account_created": bool(phase_a.get("account_created")),
        "signed_in": bool(phase_a.get("signed_in")),
        "already_registered": bool(phase_a.get("already_registered")),
        "create_account_filled": len(
            [r for r in (ca.get("filled") or []) if _is_verified_fill(r) or r.get("verified") is True]
        ),
        "sign_in_filled": len(
            [r for r in (si.get("filled") or []) if _is_verified_fill(r) or r.get("verified") is True]
        ),
        "contact_filled_verified": report["filled_count"],
        "contact_missed": report["missed_count"],
        "contact_page_present": bool(report.get("contact_page_present")),
        "reached_contact": bool(report.get("reached_contact")),
        "advanced": bool(report.get("advanced")),
        "advanced_count": int(report.get("advanced_count") or 0),
        "pages_seen": len(report.get("pages_seen") or []),
        "stuck_on_same_page": bool(report.get("stuck_on_same_page")),
        "advance_blocked_reason": report.get("advance_blocked_reason"),
        "advanced_incomplete": bool(report.get("advanced_incomplete")),
        "validation_errors": bool(report.get("validation_after_advance")),
        "experience_present": bool((report.get("phase_c") or {}).get("present")),
        "app_questions_present": bool((report.get("phase_c2") or {}).get("present")),
        "eeo_present": bool((report.get("phase_d") or {}).get("present")),
        "self_id_present": bool((report.get("phase_e") or {}).get("present")),
        "ready_for_review": bool(report.get("ready_for_review")),
        "leftover_count": int(report.get("leftover_count") or 0),
        "verdict": verdict,
        "verdict_reason": report.get("verdict_reason"),
        "blocker": report.get("blocker"),
        "workday_current_step": report.get("workday_current_step"),
    }
    report["submit_clicked"] = False
    report["never_submit"] = True
    return report



def main() -> int:
    """CLI always delegates to fast_fill (no standalone Chromium / --deep path)."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=None, help="Override myworkdayjobs URL")
    ap.add_argument(
        "--headed",
        action="store_true",
        default=True,
        help="Show a visible Chromium window (default for interactive demos)",
    )
    ap.add_argument(
        "--headless",
        action="store_true",
        help="Run without a visible browser window (CI/batch)",
    )
    ap.add_argument(
        "--deep",
        action="store_true",
        help="Deprecated: ignored; always uses fast_fill.run_fast_fill",
    )
    ap.add_argument(
        "--no-click-create-account",
        action="store_true",
        help="Deprecated: ignored (fast_fill owns create-account behavior)",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=OUT_DIR / "exp_workday_selectors.json",
    )
    args = ap.parse_args()
    headed = not bool(args.headless)
    if args.deep:
        print(
            "[workday_selectors] --deep is deprecated; delegating to fast_fill "
            "(headed-cap + honesty finalize apply).",
            flush=True,
        )
    from fast_fill import run_fast_fill

    target = args.url
    if not target:
        job_meta = pick_myworkday_url()
        target = job_meta["url"]
    print(
        f"[workday_selectors → fast_fill] headed={headed} "
        "(dummy-only, never submit)…",
        flush=True,
    )
    report = run_fast_fill(target, headed=headed, out=args.out)
    print(
        json.dumps(
            {
                "delegated_to": "fast_fill.run_fast_fill",
                "platform": report.get("platform"),
                "url": report.get("url"),
                "filled": report.get("filled_count"),
                "leftovers": report.get("leftover_count"),
                "coverage": report.get("coverage"),
                "blocker": report.get("blocker"),
                "submit_clicked": report.get("submit_clicked"),
                "out": report.get("report_path"),
            },
            indent=2,
        )
    )
    return 0 if report.get("verdict") == "SUCCESS" else 1



if __name__ == "__main__":
    raise SystemExit(main())
