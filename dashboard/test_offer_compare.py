"""Stated-component offer compare. Missing pieces are not zeros."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import offer_compare as oc  # noqa: E402


def _row(payload, label):
    out = oc.compare_offers([payload])
    row = out["offers"][0]
    assert row["label"] == label
    return row


def test_omitted_bonus_is_not_zero_and_sign_on_is_year1_only():
    row = _row(
        {
            "label": "Acme",
            "base_usd": 180_000,
            "sign_on_usd": 20_000,
            "equity_grant_usd": 80_000,
            "vest_years": 4,
        },
        "Acme",
    )
    assert row["components"]["base"] == 180_000
    assert row["components"]["sign_on"] == 20_000
    assert row["components"]["equity_annual"] == 20_000
    assert "bonus" not in row["components"]
    assert "bonus_percent" in row["omitted"]
    assert row["steady_annual_usd"] == 200_000
    assert row["year1_cash_usd"] == 200_000
    assert row["rank"] == 1


def test_ranking_uses_steady_annual_and_reports_delta():
    out = oc.compare_offers(
        [
            {"label": "Beta", "base_usd": "150k", "bonus_percent": 10},
            {"label": "Alpha", "base_usd": 160_000, "bonus_percent": 0},
        ]
    )
    assert out["ranked_labels"] == ["Beta", "Alpha"]
    beta, alpha = out["offers"]
    assert beta["steady_annual_usd"] == 165_000
    assert alpha["steady_annual_usd"] == 160_000
    assert alpha["delta_vs_best_usd"] == -5_000
    assert beta["components"]["bonus"] == 15_000


def test_equity_without_vest_years_is_not_invented():
    row = _row({"label": "Paper", "base_usd": 100_000, "equity_grant_usd": 400_000}, "Paper")
    assert "equity_annual" not in row["components"]
    assert "vest_years" in row["omitted"]
    assert "equity_not_annualized_without_vest_years" in row["flags"]
    assert row["steady_annual_usd"] == 100_000


def test_match_respects_cap():
    row = _row(
        {"label": "Match", "base_usd": 200_000, "match_percent": 6, "match_cap_usd": 5_000},
        "Match",
    )
    assert row["components"]["match"] == 5_000
    assert row["steady_annual_usd"] == 205_000


def test_rejects_non_usd_implausible_and_blank_label():
    out = oc.compare_offers(
        [
            {"label": "Euro", "base_usd": 100_000, "currency": "EUR"},
            {"label": "Wide", "base_usd": 9_000_000},
            {"label": " ", "base_usd": 100_000},
            {"label": "Words", "base_usd": "€120k"},
            {"label": "Ok", "base_usd": 120_000, "bonus_percent": 0.15},
        ]
    )
    errors = [row["error"] for row in out["offers"][:4]]
    assert errors == [
        "non_usd_not_converted",
        "implausible_base_usd",
        "label_required",
        "non_usd_not_converted",
    ]
    ok = out["offers"][4]
    assert ok["ok"] is True
    assert "bonus_percent_looks_fractional" in ok["flags"]
    assert out["ranked_labels"] == ["Ok"]


def test_module_is_local_arithmetic_only():
    tree = ast.parse((HERE / "offer_compare.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "re", "typing"}
    try:
        oc.compare_offers({"label": "nope"})  # type: ignore[arg-type]
    except TypeError:
        pass
    else:
        raise AssertionError("expected TypeError")
