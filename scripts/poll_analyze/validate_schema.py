#!/usr/bin/env python3
"""Validate poll_metrics.jsonl and poll_quota.jsonl schema."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import (  # noqa: E402
    METRICS_FILE,
    QUOTA_FILE,
    read_jsonl,
    validate_record,
)


def _validate_file(path: Path) -> list[str]:
    errors: list[str] = []
    rows = read_jsonl(path)
    if not path.is_file():
        return errors
    for i, row in enumerate(rows, 1):
        errors.extend(validate_record(row, i))
    return errors


def main() -> int:
    all_errors: list[str] = []
    for label, path in (("metrics", METRICS_FILE), ("quota", QUOTA_FILE)):
        if not path.is_file():
            print(f"skip {label}: {path} not found")
            continue
        file_errors = _validate_file(path)
        all_errors.extend(f"{label}: {e}" for e in file_errors)

    if all_errors:
        for e in all_errors:
            print(e, file=sys.stderr)
        print(f"FAIL: {len(all_errors)} schema error(s)", file=sys.stderr)
        return 1

    print("OK: schema valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
