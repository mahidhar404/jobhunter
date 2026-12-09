"""Easy Apply keep-and-tag for public feed listings.

A listing that carries an Easy Apply flag stays in the result set and is
stamped ``easy_apply`` / ``apply_kind``. Relevance and location gates still
apply. This module never drops a row because it is Easy Apply.
"""
from __future__ import annotations

_TRUE = frozenset({"1", "true", "yes", "y"})


def _flag_on(flag: object) -> bool:
    if isinstance(flag, bool):
        return flag
    if isinstance(flag, (int, float)):
        return int(flag) == 1
    if isinstance(flag, str):
        return flag.strip().lower() in _TRUE
    return False


def stamp_easy_apply(row: dict, raw: dict | None) -> dict:
    """Tag Easy Apply in place. Returns the same row."""
    raw = raw or {}
    on = _flag_on(raw.get("easy_apply", raw.get("easyApply")))
    cats = raw.get("categories") or raw.get("category") or []
    if isinstance(cats, str):
        cats = [cats]
    if isinstance(cats, (list, tuple)) and any(
        str(cat).strip().lower() == "easy apply" for cat in cats
    ):
        on = True
    if on:
        row["easy_apply"] = True
        row["apply_kind"] = "easy_apply"
    return row
