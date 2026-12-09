"""Compare stated offer components. LLM-free, USD only, no FX.

Each offer is whatever the caller typed. Missing bonus, equity, sign-on, or
401(k) match is omitted — never treated as zero. Equity is annualized only
when both the grant and the vest length are stated. Non-USD figures are
rejected rather than converted. Nothing is written to the job store.
"""

from __future__ import annotations

import re
from typing import Any

_MAX_BASE = 2_000_000
_MONEY_RE = re.compile(r"^\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kK])?$")
_CURRENCY_WORD = re.compile(
    r"(?:€|£|\b(?:eur|euros?|gbp|cad|inr|aud|jpy)\b)",
    re.I,
)


def _as_number(value: Any, *, field: str) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or isinstance(value, (list, dict)):
        raise ValueError(f"{field} is not a number")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if _CURRENCY_WORD.search(text):
            raise ValueError("non_usd")
        match = _MONEY_RE.match(text.replace(" ", ""))
        if not match:
            raise ValueError(f"{field} is not a number")
        number = float(match.group(1).replace(",", ""))
        if match.group(2):
            number *= 1000.0
    else:
        raise ValueError(f"{field} is not a number")
    if number != number or number in (float("inf"), float("-inf")):  # NaN
        raise ValueError(f"{field} is not a number")
    return number


def _dollars(value: float) -> int:
    return int(value + 0.5) if value >= 0 else int(value - 0.5)


def _one(raw: Any, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"ok": False, "index": index, "error": "offer_must_be_object"}
    label = str(raw.get("label") or "").strip()
    if not label:
        return {"ok": False, "index": index, "error": "label_required"}
    currency = str(raw.get("currency") or "USD").strip().upper()
    if currency != "USD":
        return {
            "ok": False,
            "index": index,
            "label": label,
            "error": "non_usd_not_converted",
            "currency": currency,
        }

    flags: list[str] = []
    omitted: list[str] = []
    try:
        base = _as_number(raw.get("base_usd"), field="base_usd")
        bonus_pct = _as_number(raw.get("bonus_percent"), field="bonus_percent")
        sign_on = _as_number(raw.get("sign_on_usd"), field="sign_on_usd")
        equity = _as_number(raw.get("equity_grant_usd"), field="equity_grant_usd")
        vest = _as_number(raw.get("vest_years"), field="vest_years")
        match_pct = _as_number(raw.get("match_percent"), field="match_percent")
        match_cap = _as_number(raw.get("match_cap_usd"), field="match_cap_usd")
    except ValueError as exc:
        code = str(exc)
        if code == "non_usd":
            code = "non_usd_not_converted"
        return {"ok": False, "index": index, "label": label, "error": code}

    def _nonneg(name: str, value: float | None, *, hi: float | None = None) -> str | None:
        if value is None:
            return None
        if value < 0 or (hi is not None and value > hi):
            return name
        return None

    bad = (
        _nonneg("base_usd", base, hi=_MAX_BASE)
        or _nonneg("bonus_percent", bonus_pct, hi=100)
        or _nonneg("sign_on_usd", sign_on)
        or _nonneg("equity_grant_usd", equity)
        or _nonneg("match_percent", match_pct, hi=100)
        or _nonneg("match_cap_usd", match_cap)
    )
    if vest is not None and (vest < 1 or vest > 8):
        bad = bad or "vest_years"
    if base == 0:
        bad = bad or "base_usd"
    if bad:
        return {"ok": False, "index": index, "label": label, "error": f"implausible_{bad}"}

    for name, value in (
        ("bonus_percent", bonus_pct),
        ("match_percent", match_pct),
    ):
        if value is not None and 0 < value < 1:
            flags.append(f"{name}_looks_fractional")

    components: dict[str, int] = {}
    if base is None:
        omitted.append("base_usd")
    else:
        components["base"] = _dollars(base)

    if bonus_pct is None:
        omitted.append("bonus_percent")
    elif base is None:
        omitted.append("bonus")
    else:
        components["bonus"] = _dollars(base * bonus_pct / 100.0)

    if sign_on is None:
        omitted.append("sign_on_usd")
    else:
        components["sign_on"] = _dollars(sign_on)

    if match_pct is None:
        omitted.append("match_percent")
    elif base is None:
        omitted.append("match")
    else:
        match_value = base * match_pct / 100.0
        if match_cap is not None:
            match_value = min(match_value, match_cap)
        components["match"] = _dollars(match_value)

    equity_annual: int | None = None
    if equity is None:
        omitted.append("equity_grant_usd")
    elif vest is None:
        omitted.append("vest_years")
        flags.append("equity_not_annualized_without_vest_years")
    else:
        equity_annual = _dollars(equity / vest)
        components["equity_annual"] = equity_annual

    recurring_keys = ("base", "bonus", "match", "equity_annual")
    recurring = [components[k] for k in recurring_keys if k in components]
    steady = sum(recurring) if "base" in components else None
    year1_parts = [components[k] for k in ("base", "bonus", "sign_on", "match") if k in components]
    year1 = sum(year1_parts) if "base" in components else None

    return {
        "ok": True,
        "index": index,
        "label": label,
        "currency": "USD",
        "components": components,
        "omitted": omitted,
        "flags": flags,
        "year1_cash_usd": year1,
        "steady_annual_usd": steady,
        "comparable": steady is not None,
    }


def compare_offers(offers: Any) -> dict[str, Any]:
    """Rank offers by stated steady-state annual USD (sign-on excluded)."""
    if not isinstance(offers, list):
        raise TypeError("offers must be a list")
    rows = [_one(raw, i) for i, raw in enumerate(offers)]
    ranked = sorted(
        (r for r in rows if r.get("comparable")),
        key=lambda r: (-int(r["steady_annual_usd"]), str(r["label"]), int(r["index"])),
    )
    for place, row in enumerate(ranked, start=1):
        row["rank"] = place
    for row in rows:
        row.setdefault("rank", None)
    best = ranked[0]["steady_annual_usd"] if ranked else None
    for row in ranked:
        row["delta_vs_best_usd"] = int(row["steady_annual_usd"]) - int(best)
    return {
        "ok": True,
        "llm_free": True,
        "offers": rows,
        "ranked_labels": [r["label"] for r in ranked],
        "note": (
            "USD only; no FX. Omitted components are not zeros. "
            "Steady annual excludes one-time sign-on. "
            "Equity counts only when vest years are stated. Not financial advice."
        ),
    }
