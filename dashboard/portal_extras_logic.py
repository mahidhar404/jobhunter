"""Pure list math for portal user-centric features.

No database, no catalog download, no network. The browser copy in
``static/portal_extras.js`` follows the same constants and decisions.
Reasons are facts about the active filter versus the job. There is no
match percentage.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

HUGE_COUNT = 250
STALE_DAYS = 7
SIMILAR_CAP = 5
TIGHTEN_FLOOR = 8
TIGHTEN_MIN_CUT = 0.2

SHARE_KEYS = frozenset(
    {
        "region",
        "source",
        "mode",
        "yoe",
        "date",
        "salary",
        "postedAccuracy",
        "apply",
        "flags",
        "query",
        "hide_clearance",
        "hide_yoe6",
        "hide_citizenship",
        "hide_management",
        "hide_non_us",
        "hide_non_ft",
        "hide_applied_co",
    }
)
PII_KEYS = frozenset(
    {
        "email",
        "password",
        "name",
        "phone",
        "resume",
        "display_name",
        "token",
        "session",
    }
)

_YOE_LABEL = {
    "le3": "≤3 YOE",
    "lt5": "<5 YOE",
    "le5": "≤5 YOE",
    "le6": "≤6 YOE",
    "has": "YOE listed",
    "unknown": "YOE not listed",
}
_SALARY_LABEL = {
    "has": "pay listed",
    "unknown": "pay not listed",
    "ge100": "≥$100k",
    "ge150": "≥$150k",
    "ge200": "≥$200k",
    "le120": "≤$120k",
}
_REGION_LABEL = {"us": "US", "india": "India"}
_SKILL_FIELDS = frozenset({"tag", "skill", "skills"})
_STOP = frozenset({"and", "or", "not"})
_HEADING = re.compile(
    r"\b(requirements|responsibilities|qualifications|what you.?ll|"
    r"about the role|minimum qualifications|preferred qualifications|benefits)\b",
    re.I,
)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S")
_TAG_SPLIT = re.compile(r"[^a-z0-9+#.]+")
_REMINDER = re.compile(r"^\d{4}-\d{2}-\d{2}$")

CSV_COLUMNS = (
    "id",
    "title",
    "company",
    "location",
    "region",
    "source",
    "date_posted",
    "salary_min",
    "salary_max",
    "min_yoe",
    "work_mode",
    "apply_url",
)

DROP_LABEL = {
    "region": "region",
    "source": "source",
    "mode": "work mode",
    "yoe": "years of experience",
    "date": "posted window",
    "salary": "pay",
    "postedAccuracy": "posted-date accuracy",
    "apply": "apply URL",
    "flags": "flags",
    "query": "search",
    "hide_clearance": "clearance hide",
    "hide_yoe6": "YOE ≥ 6 hide",
    "hide_citizenship": "citizenship hide",
    "hide_management": "management hide",
    "hide_non_us": "non-US hide",
    "hide_non_ft": "part-time hide",
    "hide_applied_co": "applied-company hide",
}

TIGHTEN_LABEL = {
    "date": "posted in the last 7 days",
    "yoe": "≤5 years of experience",
    "salary": "pay at or above $100k",
    "mode": "remote",
    "query": "a search term",
}


def company_key(name: Any) -> str:
    return " ".join(str(name or "").strip().lower().split())


def hidden_by_filters(pool: int, shown: int) -> int:
    """Roles in the current queue and region that filters removed.

    ``pool`` is every role in the queue and region; ``shown`` is what the list
    kept. Result is never negative.
    """
    try:
        value = int(pool) - int(shown)
    except (TypeError, ValueError):
        return 0
    return value if value > 0 else 0


def is_stale(posted_ms: int | None, now_ms: int | None) -> bool:
    if posted_ms is None or now_ms is None:
        return False
    try:
        age_days = (int(now_ms) - int(posted_ms)) / 86400000
    except (TypeError, ValueError):
        return False
    return age_days > STALE_DAYS


def is_new(created_ms: int | None, since_ms: int | None) -> bool:
    """True when the row was created after the previous visit.

    A missing timestamp or a first visit (``since_ms`` None or <= 0) is not new.
    """
    if created_ms is None or since_ms is None:
        return False
    try:
        created = int(created_ms)
        since = int(since_ms)
    except (TypeError, ValueError):
        return False
    if since <= 0:
        return False
    return created > since


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _tags(job: dict[str, Any]) -> list[str]:
    raw = job.get("skill_tags")
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item or "").strip().lower()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def _tag_parts(tag: str) -> set[str]:
    return {part for part in _TAG_SPLIT.split(tag) if len(part) >= 2}


def query_skill_tokens(query: Any) -> list[str]:
    """Bare words and tag:/skill: values. Field searches are not skills.

    Tokens containing ``@`` are dropped so a pasted address is not echoed.
    """
    tokens: list[str] = []
    for raw in str(query or "").split():
        low = raw.lower()
        if low in _STOP:
            continue
        if ":" in raw:
            field, _, rest = raw.partition(":")
            if field.lower() not in _SKILL_FIELDS:
                continue
            raw = rest
        text = raw.strip("\"'").lower()
        if len(text) < 2 or "@" in text:
            continue
        tokens.append(text)
        if len(tokens) >= 12:
            break
    return tokens


def skill_overlap(job: dict[str, Any], query: Any) -> list[str]:
    tags = _tags(job)
    if not tags:
        return []
    parts: list[tuple[str, set[str]]] = [(tag, _tag_parts(tag) | {tag}) for tag in tags]
    found: list[str] = []
    seen: set[str] = set()
    for token in query_skill_tokens(query):
        for tag, bits in parts:
            if token == tag or token in bits:
                if tag not in seen:
                    seen.add(tag)
                    found.append(tag)
                break
    return found


def _pay_label(amount: float) -> str:
    thousands = int(round(amount / 1000.0))
    if thousands <= 0:
        return "$" + str(int(amount))
    return f"${thousands}k"


def match_reasons(job: dict[str, Any], filters: dict[str, Any] | None) -> list[str]:
    """Short facts for region, YOE, pay, and skill overlap. No score."""
    filters = filters or {}
    if not isinstance(job, dict):
        return []
    reasons: list[str] = []
    region = str(filters.get("region") or "").strip().lower()
    if region and region != "all":
        job_region = str(job.get("region") or "").strip().lower()
        if job_region == region:
            reasons.append(_REGION_LABEL.get(region, region))
        elif not job_region:
            reasons.append("Region not listed")
    yoe = str(filters.get("yoe") or "").strip().lower()
    if yoe in _YOE_LABEL:
        ymin = _num(job.get("min_yoe"))
        if ymin is None:
            reasons.append("YOE not listed")
        else:
            reasons.append(f"{int(ymin)} YOE · {_YOE_LABEL[yoe]}")
    salary = str(filters.get("salary") or "").strip().lower()
    if salary in _SALARY_LABEL:
        pay = _num(job.get("salary_min"))
        if pay is None:
            reasons.append("Pay not listed")
        else:
            reasons.append(f"{_pay_label(pay)} · {_SALARY_LABEL[salary]}")
    overlap = skill_overlap(job, filters.get("query") or "")
    if overlap:
        reasons.append(", ".join(overlap[:3]))
    return reasons[:4]


def source_names(job: dict[str, Any]) -> list[str]:
    """Names already stored on the row. Nothing is inferred from a URL."""
    names: list[str] = []
    seen: set[str] = set()

    def add(raw: Any) -> None:
        text = str(raw or "").strip()
        if not text:
            return
        key = text.lower()
        if key in seen:
            return
        seen.add(key)
        names.append(text)

    raw_names = job.get("source_names")
    if isinstance(raw_names, list):
        for item in raw_names:
            add(item)
    raw_sources = job.get("sources")
    if isinstance(raw_sources, list):
        for item in raw_sources:
            if isinstance(item, dict):
                add(item.get("name") or item.get("id") or item.get("source"))
            elif isinstance(item, str):
                add(item)
    add(job.get("source"))
    return names


def duplicate_label(job: dict[str, Any]) -> str:
    names = source_names(job if isinstance(job, dict) else {})
    if len(names) < 2:
        return ""
    rest = names[1:]
    if len(rest) == 1:
        return "Also on " + rest[0]
    return f"Also on {rest[0]} +{len(rest) - 1}"


def jd_quality(
    text: Any,
    *,
    has_description: Any = None,
    jd_incomplete: bool = False,
    has_note: bool = False,
) -> dict[str, Any]:
    """Lightweight structure check. Empty label when the text is not loaded.

    ``has_note`` is the signed-in user's note, not a model score.
    """
    labels: list[str] = []
    if has_note:
        labels.append("Has note")
    body = str(text or "")
    stripped = body.strip()
    quality = "unknown"
    if stripped:
        lines = body.split("\n")
        bullets = 0
        heads = 0
        for line in lines:
            if _BULLET.match(line):
                bullets += 1
            if len(line) < 80 and _HEADING.search(line):
                heads += 1
        newlines = body.count("\n")
        if heads >= 2 or bullets >= 4:
            quality = "structured"
            labels.append("Structured")
        elif len(stripped) > 700 and newlines < 3 and heads == 0 and bullets < 2:
            quality = "wall"
            labels.append("Wall of text")
        elif len(stripped) < 180:
            quality = "thin"
            labels.append("Thin JD")
        else:
            quality = "plain"
    elif has_description is False:
        quality = "none"
        labels.append("No JD")
    elif jd_incomplete:
        quality = "thin"
        labels.append("Incomplete JD")
    return {"quality": quality, "labels": labels}


def similar_jobs(
    job: dict[str, Any],
    catalog: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    cap: int = SIMILAR_CAP,
) -> list[dict[str, Any]]:
    """Same company or at least one shared skill tag. Capped. No score percent."""
    if not isinstance(job, dict):
        return []
    limit = cap if isinstance(cap, int) and cap > 0 else SIMILAR_CAP
    company = company_key(job.get("company"))
    tags = set(_tags(job))
    job_id = str(job.get("id") or "")
    ranked: list[tuple[int, int, str, dict[str, Any]]] = []
    for index, other in enumerate(catalog or []):
        if not isinstance(other, dict):
            continue
        other_id = str(other.get("id") or "")
        if not other_id or other_id == job_id:
            continue
        same = bool(company) and company_key(other.get("company")) == company
        overlap = tags.intersection(_tags(other)) if tags else set()
        if not same and not overlap:
            continue
        score = (100 if same else 0) + len(overlap)
        ranked.append((score, -index, other_id, other))
    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    out: list[dict[str, Any]] = []
    for score, _index, _oid, other in ranked[:limit]:
        same = bool(company) and company_key(other.get("company")) == company
        overlap = sorted(tags.intersection(_tags(other)))
        out.append(
            {
                "id": str(other.get("id") or ""),
                "title": str(other.get("title") or "Role"),
                "company": str(other.get("company") or ""),
                "same_company": same,
                "overlap": overlap[:3],
                "score": score,
            }
        )
    return out


def adjustment_plan(
    *,
    shown: int,
    pool: int,
    active: list[str] | tuple[str, ...],
    drops: dict[str, int] | None,
    tightens: dict[str, int] | None,
) -> dict[str, Any]:
    """Widen when nothing matches. Tighten when the list is huge.

    ``drops[key]`` is the list size if that one active filter is removed.
    ``tightens[key]`` is the list size if that unused constraint is added.
    """
    try:
        shown_n = int(shown)
        pool_n = int(pool)
    except (TypeError, ValueError):
        return {"mode": "none", "key": "", "would": 0}
    if shown_n < 0:
        shown_n = 0
    if pool_n < 0:
        pool_n = 0
    active_set = {str(key) for key in (active or []) if key}
    if shown_n == 0:
        best_key = ""
        best_n = 0
        for key, count in (drops or {}).items():
            if key not in active_set:
                continue
            try:
                count_n = int(count)
            except (TypeError, ValueError):
                continue
            if count_n > best_n:
                best_key = str(key)
                best_n = count_n
        if best_key and best_n > 0:
            return {"mode": "widen", "key": best_key, "would": best_n}
        if active_set:
            return {"mode": "clear", "key": "", "would": pool_n}
        return {"mode": "none", "key": "", "would": 0}
    if shown_n >= HUGE_COUNT:
        best: tuple[str, int] | None = None
        for key, count in (tightens or {}).items():
            try:
                count_n = int(count)
            except (TypeError, ValueError):
                continue
            if count_n >= shown_n or count_n < TIGHTEN_FLOOR:
                continue
            if (shown_n - count_n) / shown_n < TIGHTEN_MIN_CUT:
                continue
            if best is None or count_n < best[1]:
                best = (str(key), count_n)
        if best:
            return {"mode": "tighten", "key": best[0], "would": best[1]}
        return {"mode": "tighten-hint", "key": "query", "would": shown_n}
    return {"mode": "none", "key": "", "would": shown_n}


def follow_badge(company: Any, followed: bool, open_count: int) -> str:
    if not followed or not company_key(company):
        return ""
    try:
        count = int(open_count)
    except (TypeError, ValueError):
        return ""
    if count < 1:
        return ""
    if count == 1:
        return "1 open"
    return f"{count} open"


def sanitize_share_filters(raw: Any) -> dict[str, str]:
    """Keep list filters only. Drop identity fields and email-like search text."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("filters must be an object")
    out: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key in PII_KEYS or key not in SHARE_KEYS:
            continue
        if isinstance(value, bool):
            text = "1" if value else ""
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            text = str(int(value) if float(value).is_integer() else value)
        elif isinstance(value, str):
            text = value.strip()
        else:
            continue
        if key == "query":
            if "@" in text:
                continue
            text = text[:200]
        else:
            text = text[:40]
        if text and text.lower() != "all":
            out[key] = text
    return out


def valid_reminder(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if not _REMINDER.match(text):
        raise ValueError("Reminder date must be YYYY-MM-DD.")
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Reminder date must be a real calendar day.") from exc
    return text


def csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        text = "'" + text
    if any(ch in text for ch in (",", '"', "\n", "\r")):
        text = '"' + text.replace('"', '""') + '"'
    return text


def jobs_csv(jobs: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> str:
    """Filtered Open rows only. No account fields.

    Cells that start with a spreadsheet formula character are prefixed so a
    title like ``=cmd`` is stored as text.
    """
    lines = [",".join(CSV_COLUMNS)]
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        names = source_names(job)
        row = {
            "id": job.get("id") or "",
            "title": job.get("title") or "",
            "company": job.get("company") or "",
            "location": job.get("location") or "",
            "region": job.get("region") or "",
            "source": names[0] if names else "",
            "date_posted": job.get("date_posted") or "",
            "salary_min": "" if job.get("salary_min") is None else job.get("salary_min"),
            "salary_max": "" if job.get("salary_max") is None else job.get("salary_max"),
            "min_yoe": "" if job.get("min_yoe") is None else job.get("min_yoe"),
            "work_mode": job.get("work_mode") or "",
            "apply_url": job.get("apply_url") or job.get("job_url") or "",
        }
        lines.append(",".join(csv_cell(row[col]) for col in CSV_COLUMNS))
    return "\n".join(lines) + "\n"


def epoch_ms(value: Any) -> int | None:
    """ISO-8601 or unix seconds/ms to milliseconds. None when unknown."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if number != number:
            return None
        if number > 10_000_000_000:
            return int(number)
        if number > 1_000_000_000:
            return int(number * 1000)
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return epoch_ms(int(text))
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp() * 1000)
