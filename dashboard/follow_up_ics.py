"""text/calendar export of follow-up checkpoints. LLM-free.

Renders the three business-day dates from ``follow_up_plan`` as all-day
events. Does not send mail, add attendees, read profile data, or write
the job store.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

import follow_up_plan as fp

_CRLF = "\r\n"
_BREAKS = re.compile(r"[\r\n]+")
_FILENAME_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _escape(text: str, *, limit: int = 80) -> str:
    cleaned = _BREAKS.sub(" ", text).strip()
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1].rstrip() + "…"
    return cleaned.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")


def _fold(line: str) -> str:
    """Fold at 75 octets (RFC 5545). Continuations start with a space."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    chunks: list[str] = []
    buf = ""
    limit = 75
    for ch in line:
        trial = buf + ch
        if len(trial.encode("utf-8")) > limit:
            chunks.append(buf)
            buf = " " + ch
            limit = 74
        else:
            buf = trial
    if buf:
        chunks.append(buf)
    return _CRLF.join(chunks)


def ics_filename(applied_on: str) -> str:
    day = (applied_on or "")[:10]
    if not _FILENAME_DATE.match(day):
        return "follow-ups.ics"
    return f"follow-ups-{day}.ics"


def render_ics(plan: dict[str, Any], *, company: str = "", title: str = "") -> str:
    """VCALENDAR body for ``plan`` checkpoints. ``plan`` is a ``plan_follow_ups`` dict."""
    if not isinstance(plan, dict):
        raise TypeError("plan must be an object")
    rows = plan.get("checkpoints")
    if not isinstance(rows, list) or not rows:
        raise ValueError("plan has no checkpoints")
    applied = str(plan.get("applied_on") or "unknown")[:10]
    as_of = str(plan.get("as_of") or "")[:10]
    try:
        date.fromisoformat(as_of)
        dtstamp = as_of.replace("-", "") + "T000000Z"
    except ValueError:
        dtstamp = "19700101T000000Z"

    bits = [bit for bit in (_escape(company), _escape(title)) if bit and bit != "…"]
    suffix = (" - " + " - ".join(bits)) if bits else ""

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//job-hunter//follow-up-plan//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for row in rows:
        if not isinstance(row, dict) or not row.get("on"):
            raise ValueError("checkpoint missing on")
        on = date.fromisoformat(str(row["on"])[:10])
        end = on + timedelta(days=1)
        n = int(row["business_days"])
        label = _escape(str(row.get("label") or f"Day {n} check-in"), limit=60)
        summary = label + suffix
        status = _escape(str(row.get("status") or ""), limit=20)
        description = _escape(f"Checkpoint {n} after {applied} ({status}). No email.", limit=72)
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:jh-followup-{applied}-{n}@job-hunter.local",
                f"DTSTAMP:{dtstamp}",
                f"DTSTART;VALUE=DATE:{on.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:{description}",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return _CRLF.join(_fold(line) for line in lines) + _CRLF


def ics_for_applied(
    applied_on: Any,
    *,
    now: Any | None = None,
    company: str = "",
    title: str = "",
    checkpoints: tuple[int, ...] | list[int] = (3, 7, 14),
) -> str:
    plan = fp.plan_follow_ups(applied_on, now=now, checkpoints=checkpoints)
    return render_ics(plan, company=company, title=title)
