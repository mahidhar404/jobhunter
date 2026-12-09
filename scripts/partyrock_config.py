#!/usr/bin/env python3
"""Single source of truth for PartyRock tailor app URLs.

Dashboard Test Mode ON/OFF → same Best-Resume-v1 URL (partyrock.json test+real keys).
Test Mode only changes fill identity (dummy vs profile.json), not the PartyRock app link.

Used by tailor_resume.py, open_partyrock.sh, and dashboard/server.py.

Fixture index (UI + LaTeX template prompts): scripts/fixtures/README.md
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "partyrock.json"

# Canonical live PartyRock app (dashboard Test Mode ON/OFF, tailor, open_partyrock).
CANONICAL_PARTYROCK_URL = (
    "https://partyrock.aws/u/yo68749/RJGhan0kz/Best-Resume-v1"
)

# Fallbacks if partyrock.json is missing (keep in sync with that file).
_DEFAULTS = {
    "test": CANONICAL_PARTYROCK_URL,
    "real": CANONICAL_PARTYROCK_URL,
}


def load_partyrock_urls() -> dict[str, str]:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(_DEFAULTS)
    out = dict(_DEFAULTS)
    if isinstance(data.get("test"), str) and data["test"].strip():
        out["test"] = data["test"].strip()
    if isinstance(data.get("real"), str) and data["real"].strip():
        out["real"] = data["real"].strip()
    return out


def partyrock_url(*, test_mode: bool = False) -> str:
    """Resolve PartyRock app URL. Prod: test and real keys are identical (Best-Resume-v1)."""
    urls = load_partyrock_urls()
    if urls["test"] == urls["real"]:
        return urls["real"]
    return urls["test"] if test_mode else urls["real"]


def partyrock_mode_label(*, test_mode: bool) -> str:
    return "test" if test_mode else "real"


def build_partyrock_input(
    job_description: str,
    location: str,
    *,
    company: str = "",
    title: str = "",
) -> str:
    """Structured text pasted into PartyRock's single JD input widget."""
    clean_title = (title or "").strip() or "Unknown"
    clean_company = (company or "").strip() or "Unknown"
    clean_location = (location or "").strip() or "Unknown"
    return (
        f"Role Title: {clean_title}\n"
        f"Company: {clean_company}\n"
        f"Location: {clean_location}\n\n"
        "Job Description:\n"
        f"{(job_description or '').strip()}"
    )


def _parse_mode_flag(raw: str) -> bool | None:
    """Parse an explicit test/real flag. None = unset / unknown."""
    value = (raw or "").strip().lower()
    if not value:
        return None
    if value in ("0", "false", "no", "off", "real"):
        return False
    if value in ("1", "true", "yes", "on", "test"):
        return True
    return None


def test_mode_from_env(default: bool = False) -> bool:
    """Resolve PartyRock test/real from env, then *default*.

    Order: ``PARTYROCK_TEST_MODE`` (explicit override), then ``TEST_MODE``
    (dashboard / fill Test Mode). Explicit 0/false/off/no/real → real.
    Explicit 1/true/on/yes/test → test URL. Unset → production real URL
    (``default=False``). The test URL is never the implicit production default.
    """
    for key in ("PARTYROCK_TEST_MODE", "TEST_MODE"):
        parsed = _parse_mode_flag(os.environ.get(key) or "")
        if parsed is not None:
            return parsed
    return default


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print PartyRock URL for test/real mode")
    parser.add_argument(
        "--test-mode",
        action="store_true",
        default=None,
        help="Select partyrock.json test key (same Best-Resume-v1 URL as --real in prod)",
    )
    parser.add_argument(
        "--real",
        action="store_true",
        help="Use Real app URL",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print {mode,url,test,real} as JSON",
    )
    args = parser.parse_args(argv)

    if args.real and args.test_mode:
        print("error: pass only one of --test-mode / --real", file=sys.stderr)
        return 2
    if args.real:
        test_mode = False
    elif args.test_mode:
        test_mode = True
    else:
        test_mode = test_mode_from_env(default=False)

    urls = load_partyrock_urls()
    url = urls["test"] if test_mode else urls["real"]
    mode = partyrock_mode_label(test_mode=test_mode)
    if args.json:
        print(json.dumps({"mode": mode, "url": url, "test": urls["test"], "real": urls["real"]}))
    else:
        print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
