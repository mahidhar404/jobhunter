#!/usr/bin/env python3
"""Build/maintain a LSUIElement Chrome-for-Testing .app for the dashboard UI.

TransformProcessType(kProcessTransformToUIElementApplication) returns procNotFound
(-600) for Playwright CfT once the browser registers with Launch Services, so the
dashboard UI must launch from a bundle whose Info.plist sets LSUIElement=true.

The copy lives under dashboard/.ui_browser/ (gitignored). Rebuilt when the source
CfT revision changes.

WARNING: Setting LSUIElement on the copied bundle breaks ICU resource loading on
macOS (Chrome exits SIGTRAP / icudtl.dat not found). launch_dashboard.sh uses
hide_dock_icon.py on the unpatched Playwright CfT by default; this copy is
opt-in via JOB_HUNTER_UI_BROWSER_LSUI=1 only.
"""
from __future__ import annotations

import argparse
import json
import os
import plistlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from chrome_for_testing import (  # noqa: E402
    playwright_chromium_revision,
    resolve_chrome_for_testing,
)

UI_BROWSER_DIR = ROOT / "dashboard" / ".ui_browser"
UI_APP_NAME = "Google Chrome for Testing.app"
STAMP_PATH = UI_BROWSER_DIR / ".source_stamp.json"


def _source_fingerprint(source_bin: Path) -> dict:
    app = source_bin.parent.parent.parent
    rev = playwright_chromium_revision(source_bin)
    try:
        mtime = int(source_bin.stat().st_mtime)
    except OSError:
        mtime = 0
    return {
        "source_app": str(app.resolve()),
        "source_bin": str(source_bin.resolve()),
        "revision": rev,
        "mtime": mtime,
    }


def _stamp_matches(source_bin: Path) -> bool:
    if not STAMP_PATH.is_file():
        return False
    try:
        saved = json.loads(STAMP_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return saved == _source_fingerprint(source_bin)


def _set_lsui_element(app_dir: Path) -> None:
    plist_path = app_dir / "Contents" / "Info.plist"
    if not plist_path.is_file():
        raise FileNotFoundError(f"missing Info.plist: {plist_path}")
    with plist_path.open("rb") as fh:
        data = plistlib.load(fh)
    data["LSUIElement"] = True
    with plist_path.open("wb") as fh:
        plistlib.dump(data, fh)


def ensure_ui_browser_app(source_bin: Path | None = None) -> Path:
    """Return MacOS binary path for the LSUIElement CfT dashboard UI bundle."""
    if sys.platform != "darwin":
        src = source_bin or resolve_chrome_for_testing()
        if src is None:
            raise RuntimeError("no Chrome-for-Testing binary on non-Darwin")
        return src

    src = Path(source_bin) if source_bin else resolve_chrome_for_testing()
    if src is None or not src.is_file():
        raise RuntimeError("no Chrome-for-Testing binary found")
    src = src.resolve()
    src_app = src.parent.parent.parent
    if src_app.suffix != ".app":
        raise RuntimeError(f"source is not an .app bundle: {src_app}")

    dest_app = UI_BROWSER_DIR / UI_APP_NAME
    dest_bin = dest_app / "Contents" / "MacOS" / "Google Chrome for Testing"

    if dest_bin.is_file() and _stamp_matches(src):
        return dest_bin

    UI_BROWSER_DIR.mkdir(parents=True, exist_ok=True)
    if dest_app.exists():
        shutil.rmtree(dest_app)
    shutil.copytree(src_app, dest_app, symlinks=True)
    _set_lsui_element(dest_app)
    STAMP_PATH.write_text(
        json.dumps(_source_fingerprint(src), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if not dest_bin.is_file() or not os.access(dest_bin, os.X_OK):
        raise RuntimeError(f"patched UI browser missing executable: {dest_bin}")
    return dest_bin


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        help="Explicit CfT MacOS binary (default: resolve_chrome_for_testing)",
    )
    args = parser.parse_args(argv)
    try:
        path = ensure_ui_browser_app(args.source)
    except RuntimeError as exc:
        print(f"ensure_ui_browser_app: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
