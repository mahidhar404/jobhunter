#!/usr/bin/env python3
"""Run fastfill offline unit/safety harnesses (no headed Chrome required).

Most files are plain assert scripts, not unittest.TestCase. This runner:
- skips known pytest-only / gym lanes that need extra deps or live browsers
- executes ``if __name__ == "__main__"`` harnesses via runpy
- otherwise calls module-level ``test_*`` callables
"""
from __future__ import annotations

import importlib.util
import runpy
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FF_DIR = ROOT / "scripts" / "fastfill"

SKIP_PREFIXES = (
    # pytest-only at import time
    "test_fast_fill_characterization",
    "test_llm_config",
    # gym / long regression lanes (opt-in separately)
    "test_regression_lane",
    "test_field_lock_fixture",
)

# Headless Chromium / Playwright browser packs — run via skyvern gym, not thorough CI.
SKIP_PLAYWRIGHT = frozenset({
    "test_batch_fill",
    "test_capco_residuals",
    "test_completion_detection_matrix",
    "test_fiber_text_commit",
    "test_field_done",
    "test_fill_contract",
    "test_how_heard_hierarchy",
    "test_workday_how_heard_type_filter",
    "test_page_complete_gate",
    "test_phone_country_code",
    "test_reverify_residuals_20260811",
    "test_workday_address_state",
    "test_workday_autofill_skip",
    "test_workday_education_fos_chip",
    "test_workday_radio_completion",
    "test_workday_signin_gate",
    # Additional packs that open browsers / need network in practice:
    "test_address_resolver",
    "test_answer_memory",
    "test_ats3_open_fixes",
    "test_captcha_path_hardening",
    "test_captcha_resume_hold",
    "test_fill3_medium_plague",
    "test_observability",
    "test_semantic_match",
    "test_structured_llm",
})


def _should_skip(path: Path) -> bool:
    stem = path.stem
    if stem in SKIP_PLAYWRIGHT:
        return True
    return any(stem == s or stem.startswith(s) for s in SKIP_PREFIXES)


def _run_one(path: Path) -> tuple[bool, int]:
    """Return (ok, case_count)."""
    src = path.read_text(encoding="utf-8", errors="replace")
    if "if __name__" in src:
        try:
            runpy.run_path(str(path), run_name="__main__")
            # Best-effort case count from AST outside.
            return True, _count_test_fns(path)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
            return code == 0, _count_test_fns(path)
        except Exception:
            traceback.print_exc()
            return False, _count_test_fns(path)

    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        traceback.print_exc()
        return False, 0

    failed = 0
    ran = 0
    for name in sorted(dir(mod)):
        if not name.startswith("test_"):
            continue
        fn = getattr(mod, name)
        if not callable(fn):
            continue
        ran += 1
        try:
            fn()
            print(f"ok {name}")
        except Exception:
            failed += 1
            traceback.print_exc()
            print(f"FAIL {name}")
    print(f"fastfill funcs ran={ran} failed={failed}")
    return failed == 0, ran


def _count_test_fns(path: Path) -> int:
    import ast

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return 0
    return sum(
        1
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
    )


def main() -> int:
    sys.path.insert(0, str(FF_DIR))
    sys.path.insert(0, str(ROOT / "scripts"))
    paths = sorted(FF_DIR.glob("test_*.py"))
    fail = 0
    cases = 0
    packs = 0
    for path in paths:
        if _should_skip(path):
            print(f"(skip) {path.name}")
            continue
        print(f"\n--- fastfill {path.relative_to(ROOT)} ---")
        packs += 1
        ok, n = _run_one(path)
        cases += n
        if not ok:
            print(f"FAIL: {path}", file=sys.stderr)
            fail = 1
    print(f"\nfastfill offline: packs={packs} cases≈{cases} {'OK' if not fail else 'FAILED'}")
    return fail


if __name__ == "__main__":
    raise SystemExit(main())
