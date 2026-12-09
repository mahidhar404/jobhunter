"""Workday date-spin readback helpers (no exp_workday_selectors import).

Extracted to break circular import: field_done → exp_workday_selectors.
Dummy-only; never submit.
"""
from __future__ import annotations

import re


_YEAR_MIN = 1950
_YEAR_MAX = 2036


def _normalize_workday_date_text(text: str | None) -> str:
    """Normalize Workday date labels, including common UTF-8 mojibake dashes."""
    raw = str(text or "")
    # Seen in live reports: "Year â€” To (Actual or Expected)".
    raw = raw.replace("â€”", "—").replace("â€“", "–").replace("âˆ’", "-")
    return re.sub(r"\s+", " ", raw).strip()


def is_plausible_year_digits(digits: str) -> bool:
    """True for a real 4-digit year — never 22, 202, or garbled 2202."""
    if len(digits) != 4 or not digits.isdigit():
        return False
    n = int(digits)
    return _YEAR_MIN <= n <= _YEAR_MAX


def date_spin_matches(got: str, want: str, *, kind: str) -> bool:
    """True when readback is a real committed value (not MM/YYYY placeholder)."""
    raw = (got or "").strip()
    upper = raw.upper()
    if not raw or upper in {
        "MM", "M", "YYYY", "YY", "DD", "D", "MONTH", "YEAR",
    }:
        return False
    digits = re.sub(r"\D", "", raw)
    want_d = re.sub(r"\D", "", str(want or ""))
    if not digits or not want_d:
        return False
    if kind == "month":
        try:
            n = int(digits)
            return 1 <= n <= 12 and n == int(want_d)
        except ValueError:
            return False
    # Years: 4-digit equality only. ``want in digits`` treated 22 as 2022
    # and 2202 as a committed Elanco garbled spin.
    if not is_plausible_year_digits(digits):
        return False
    if len(want_d) != 4:
        return False
    return digits == want_d


def committed_spin_parts(rb: dict) -> tuple[str, str]:
    """Extract (MM, YYYY) from a date-spin readback dict when committed.

    Input digits win. Display digits are a fallback when the input is still
    MM/YYYY (Workday Fiber often paints the span first).
    """
    m_raw = re.sub(r"\D", "", str(rb.get("month_input") or ""))
    y_raw = re.sub(r"\D", "", str(rb.get("year_input") or ""))
    if not m_raw or len(y_raw) < 4:
        m_disp = re.sub(r"\D", "", str(rb.get("month_display") or ""))
        y_disp = re.sub(r"\D", "", str(rb.get("year_display") or ""))
        if not m_raw and m_disp:
            m_raw = m_disp
        if len(y_raw) < 4 and len(y_disp) >= 4:
            y_raw = y_disp
    if not m_raw or not y_raw or len(y_raw) < 4:
        return "", ""
    year = y_raw[:4]
    if not is_plausible_year_digits(year):
        return "", ""
    try:
        month_n = int(m_raw)
    except ValueError:
        return "", ""
    if not 1 <= month_n <= 12:
        return "", ""
    return f"{month_n:02d}", year


def spin_part_matches(
    got_input: str, got_display: str, want: str, *, kind: str
) -> bool:
    """True when input or (placeholder input + committed display) matches want."""
    # Committed INPUT digits win — Fiber often lags the *-display span (NXP thrash).
    if date_spin_matches(got_input, want, kind=kind):
        return True
    if not date_spin_matches(got_input, got_input, kind=kind) and date_spin_matches(
        got_display, want, kind=kind
    ):
        return True
    return False


def should_skip_end_date(*, present_checked: bool, end_enabled: bool) -> bool:
    """Never fight a disabled/readonly To spin.

    NXP / battle gym: Present + disabled empty To is correct.
    Cisco: Present + enabled To still requires a date — do not skip.
    A disabled To is unfillable even if Present was not detected.
    ``present_checked`` is part of the public contract for callers.
    """
    if not end_enabled:
        return True
    return bool(present_checked) and not end_enabled


def spin_intent_parts(intent: str | None) -> tuple[str, str]:
    """Parse MM/YYYY or MM-YYYY intent into (month, year) digit strings."""
    s = str(intent or "").strip()
    if not s:
        return "", ""
    for sep in ("/", "-", " "):
        if sep in s:
            parts = s.split(sep, 1)
            if len(parts) == 2:
                return re.sub(r"\D", "", parts[0]), re.sub(r"\D", "", parts[1])
    digits = re.sub(r"\D", "", s)
    return "", digits


def normalize_spin_readback(readback: object) -> str:
    """Convert date-spin dict readback to ``MM/YYYY`` for supervisor/contract."""
    if isinstance(readback, dict):
        mm, yy = committed_spin_parts(readback)
        if mm and yy:
            return f"{mm}/{yy}"
        mi = str(readback.get("month_input") or "").strip()
        yi = str(readback.get("year_input") or "").strip()
        if mi and yi and date_spin_matches(mi, mi, kind="month") and date_spin_matches(
            yi, yi, kind="year"
        ):
            try:
                m_digits = re.sub(r"\D", "", mi)
                y_digits = re.sub(r"\D", "", yi)[:4]
                return f"{int(m_digits):02d}/{y_digits}"
            except ValueError:
                return f"{mi}/{yi}"
        return ""
    return str(readback or "").strip()


def date_spin_field_meta(field_type: str = "", intent: str | None = None) -> dict:
    """``field_is_done`` meta for Workday month/year spins."""
    month, year = spin_intent_parts(intent)
    meta: dict = {"widget": "date_spin", "mode": "date_spin"}
    ft = (field_type or "").strip()
    if ft:
        meta["type"] = ft
    if month:
        try:
            meta["month"] = f"{int(month):02d}"
        except ValueError:
            meta["month"] = month
    if year:
        meta["year"] = year[:4]
    return meta


_REQUIRED_DATE_AID_RE = re.compile(
    r"(workexperience|education).{0,16}(start|end)date|formfield-(start|end)date",
    re.I,
)

WORKDAY_DATE_EMPTY_REASONS = frozenset(
    {
        "empty_required_date_spin",
        "empty_required_date_display",
        "empty_required_date_field",
        "offscreen_skip",
    }
)


def is_workday_date_empty_reason(reason: str | None) -> bool:
    """True for live page-complete reasons that mean a real From/To is still empty."""
    return str(reason or "").strip() in WORKDAY_DATE_EMPTY_REASONS


def is_required_experience_date_leftover(row: dict | None) -> bool:
    """True for real Workday From/To leftovers — not Month/Year spin chrome.

    Live Generac: workExperience-1/startDate + education/endDate with
    ``offscreen_skip`` are required dates, not invented theater.
    """
    if not isinstance(row, dict):
        return False
    aid = _normalize_workday_date_text(str(row.get("automation_id") or ""))
    selector = _normalize_workday_date_text(str(row.get("selector") or ""))
    label = _normalize_workday_date_text(str(row.get("label") or ""))
    blob = _normalize_workday_date_text(" ".join(
        str(row.get(k) or "")
        for k in ("automation_id", "id", "name", "label", "selector", "type")
    ))
    if _REQUIRED_DATE_AID_RE.search(aid) or _REQUIRED_DATE_AID_RE.search(blob):
        return True
    selector_compact = re.sub(r"[^a-z0-9]+", "", selector.lower())
    label_compact = re.sub(r"[^a-z0-9]+", "", label.lower())
    is_date_spin_selector = (
        "datesectionyearinput" in selector_compact
        or "datesectionmonthinput" in selector_compact
    )
    # Qnity live: "Year — To (Actual or Expected)" came through untyped.
    # Treat this as a real Workday date leftover so deterministic reclaim runs.
    if is_date_spin_selector and (
        re.search(r"\b(from|to)\b", label, re.I)
        or "actualorexpected" in label_compact
    ):
        return True
    t = str(row.get("type") or "").strip().upper()
    if t in ("EXPERIENCE_DATE", "EDUCATION_DATE"):
        return True
    return False


def date_field_scope(row_or_text: dict | str | None, extra: str = "") -> str:
    """Section key for a Workday From/To: ``we-1``, ``we-2``, ``edu``, or ````.

    Generac/KLA/NVIDIA: workExperience-1 dates must not cover education dates.
    Generic ``formField-startDate`` / From* (empty scope) still pairs with any.
    """
    if isinstance(row_or_text, dict):
        blob = " ".join(
            str(row_or_text.get(k) or "")
            for k in ("automation_id", "id", "name", "label", "selector", "type")
        )
        extra = f"{extra} {row_or_text.get('type') or ''}"
    else:
        blob = str(row_or_text or "")
    s = f"{blob} {extra}".lower()
    compact = re.sub(r"[^a-z0-9]+", "", s)
    # Qnity-style education To labels can arrive untyped as:
    # "Year — To (Actual or Expected)" + dateSectionYear-input selector.
    # Treat these as education-scoped so WE endDate fills never mask them.
    if "actualorexpected" in compact and (
        "yearto" in compact or "datesectionyear" in compact
    ):
        return "edu"
    m = re.search(r"workexperience[-_]?(\d+)", s)
    if m:
        return f"we-{m.group(1)}"
    m = re.search(r"education[-_]?(\d+)", s)
    if m:
        return f"edu-{m.group(1)}"
    if "education" in compact:
        return "edu"
    if "workexperience" in compact or "experiencedate" in compact:
        return "we"
    return ""


def date_scopes_compatible(left: str, right: str) -> bool:
    """True when two From/To widgets are the same experience/education section."""
    a = (left or "").strip()
    b = (right or "").strip()
    if not a or not b:
        return True
    if a == b:
        return True
    fam_a, _, idx_a = a.partition("-")
    fam_b, _, idx_b = b.partition("-")
    if fam_a != fam_b:
        return False
    return (not idx_a) or (not idx_b) or idx_a == idx_b


def date_leftover_already_committed(row: dict | None, report: dict | None) -> bool:
    """True when filled[] already has verified digits for this From/To leftover."""
    if not isinstance(row, dict) or not isinstance(report, dict):
        return False
    want = _normalize_workday_date_text(
        str(row.get("automation_id") or row.get("id") or row.get("label") or "")
    )
    want_l = want.lower()
    is_end = "enddate" in want_l or re.search(r"\bto\b", want_l)
    is_start = "startdate" in want_l or "from" in want_l
    want_scope = date_field_scope(row)
    # vizient_yearto_1793346178: intent 06/2023 finished month 06 / year YYYY.
    # Earlier verified spins (12/2001, 12/2014) must not satisfy that To year.
    want_m, want_y = _row_committed_month_year(row)
    for filled in report.get("filled") or []:
        if not isinstance(filled, dict):
            continue
        if not (
            filled.get("verified")
            or filled.get("ok")
            or filled.get("skipped_already_correct")
        ):
            continue
        if want_m and want_y:
            got_m, got_y = _row_committed_month_year(filled)
            if (got_m, got_y) != (want_m, want_y):
                continue
        aid = str(filled.get("automation_id") or "").lower()
        if want_l and want_l == aid:
            return True
        if not date_scopes_compatible(want_scope, date_field_scope(filled)):
            continue
        if is_start and "startdate" in aid:
            return True
        if is_end and "enddate" in aid:
            return True
    return False


def _row_committed_month_year(row: dict) -> tuple[str, str]:
    """(MM, YYYY) from a spin row, or ('', '') for placeholders and mismatches.

    ``year_display=YYYY`` with an empty year input is not a committed year.
    """
    rb = row.get("readback")
    if isinstance(rb, dict):
        return committed_spin_parts(rb)
    month = str(row.get("month") or "")
    year = str(row.get("year") or "")
    if not (month and year):
        text = rb if isinstance(rb, str) and rb.strip() else row.get("value")
        month, year = spin_intent_parts(str(text or ""))
    month_d = re.sub(r"\D", "", month)
    year_d = re.sub(r"\D", "", year)
    if len(year_d) != 4 or not is_plausible_year_digits(year_d):
        return "", ""
    try:
        month_n = int(month_d)
    except ValueError:
        return "", ""
    if not 1 <= month_n <= 12:
        return "", ""
    return f"{month_n:02d}", year_d


def is_date_spin_theater_label(text: str | None) -> bool:
    """True for unclassified Month / Month — From* spin chrome — not a real leftover.

    These are the visible spinbutton names Workday paints next to already-committed
    From/To digits. They must not inflate leftover_count or block ADVANCE.
    """
    raw = _normalize_workday_date_text(text)
    if not raw:
        return False
    compact = re.sub(r"[^a-z0-9]+", "", raw.lower())
    if compact in {
        "month",
        "monthfrom",
        "year",
        "yearfrom",
        "yearto",
        "datesectionmonthdisplay",
        "datesectionyeardisplay",
        "datesectionmonthinput",
        "datesectionyearinput",
        "datesectionmonth",
        "datesectionyear",
    }:
        return True
    if re.fullmatch(r"month[\s/|:—–-]*from\*?", raw, re.I):
        return True
    if re.fullmatch(r"year([\s/|:—–-]*(from|to).*)?\*?", raw, re.I):
        return True
    return False


def is_optional_gpa_label(text: str | None) -> bool:
    """Optional education GPA is never a required leftover."""
    t = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return bool(t) and "gpa" in t


def is_date_spin_context(
    *,
    field_type: str = "",
    action: str = "",
    widget: str = "",
    mode: str = "",
    readback: object = None,
) -> bool:
    """True when readback/action metadata indicates a Workday date spin."""
    ft = (field_type or "").upper()
    if ft in ("EXPERIENCE_DATE", "EDUCATION_DATE") or "DATE" in ft:
        return True
    if (widget or mode) == "date_spin" or action == "date_spin":
        return True
    return isinstance(readback, dict) and (
        "month_input" in readback or "year_input" in readback
    )


# Back-compat aliases used by exp_workday_selectors
_date_spin_matches = date_spin_matches
_committed_spin_parts = committed_spin_parts
