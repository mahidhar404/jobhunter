#!/usr/bin/env python3
"""Resolve PartyRock Chrome binary + persistent user-data dir.

**Windows / WSL (authoritative PartyRock host):** dedicated Google Chrome
profile at ``C:\\Users\\yoges\\AppData\\Local\\JobHunter\\ChromePartyRock``
(override ``PARTYROCK_CHROME_USER_DATA_DIR``). Binary defaults to Windows
``chrome.exe``. Login cookies live there forever — never wipe that dir.

**macOS (not PartyRock for the split architecture):** Chrome for Testing +
``~/.openclaw/browser/openclaw/user-data`` so daily Google Chrome.app is not
hijacked (CHR2-001). Mac is the fill client only; PartyRock stays on Windows.

Used by open_partyrock.sh, scripts/open_partyrock_windows.ps1, and
dashboard/server.py::_ensure_openclaw_managed_browser.
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

OPENCLAW_USER_DATA = Path.home() / ".openclaw" / "browser" / "openclaw" / "user-data"
OPENCLAW_CDP_PORT = 18800

# Windows PartyRock profile (Yogesh signed in 2026-09-02). Never delete.
WIN_PARTYROCK_USER_DATA = r"C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock"
WIN_PARTYROCK_CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
WSL_PARTYROCK_USER_DATA = Path(
    "/mnt/c/Users/yoges/AppData/Local/JobHunter/ChromePartyRock"
)
WSL_PARTYROCK_CHROME = Path(
    "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
)

# Resolve openclaw: explicit env override → PATH → macOS Homebrew default.
OPENCLAW_BIN_DEFAULT = (
    (os.environ.get("JOBHUNTER_OPENCLAW_BIN") or "").strip()
    or shutil.which("openclaw")
    or "/opt/homebrew/bin/openclaw"
)

_DAILY_CHROME_MARKERS = (
    "/Applications/Google Chrome.app/",
    "/Google Chrome.app/Contents/MacOS/Google Chrome",
)

# Keep macOS ReportCrash / Chrome restore bubbles quiet when we SIGTERM (or
# rarely SIGKILL) Chrome-for-Testing. Prefer graceful quit; these flags reduce
# the "Google Chrome for Testing quit unexpectedly" dialog when a hard kill
# is still required after wait.
CFT_QUIET_QUIT_ARGS: tuple[str, ...] = (
    "--disable-crash-reporter",
    "--disable-breakpad",
    "--disable-features=Crashpad",
    "--hide-crash-restore-bubble",
    "--disable-session-crashed-bubble",
)


def cft_quiet_quit_env() -> dict[str, str]:
    """Env overlay so Crashpad dumps land in a disposable temp dir."""
    dump = (os.environ.get("BREAKPAD_DUMP_LOCATION") or "").strip()
    if not dump:
        dump = str(Path(tempfile.gettempdir()) / "job-hunter-chrome-crashes")
    try:
        Path(dump).mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return {"BREAKPAD_DUMP_LOCATION": dump}


def is_wsl() -> bool:
    """True when running inside WSL (PartyRock Chrome is the Windows host binary)."""
    if Path("/proc/sys/fs/binfmt_misc/WSLInterop").exists():
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8").lower()
    except OSError:
        return False


def is_windows_partyrock_host() -> bool:
    """True on native Windows or WSL — where PartyRock automation runs."""
    return sys.platform == "win32" or is_wsl()


def windows_path_to_wsl(path: str | Path) -> Path:
    """Map ``C:\\Users\\...`` → ``/mnt/c/Users/...`` when on WSL."""
    text = str(path).strip().strip('"').strip("'")
    if len(text) >= 3 and text[1] == ":" and text[0].isalpha():
        drive = text[0].lower()
        rest = text[2:].lstrip("\\/").replace("\\", "/")
        return Path(f"/mnt/{drive}/{rest}")
    return Path(text).expanduser()


def path_for_chrome_argv(path: Path | str, *, browser: Path | str | None = None) -> str:
    """Return a ``--user-data-dir=`` value Chrome understands.

    Windows ``chrome.exe`` (launched from WSL or native) needs a Win32 path;
    Linux/mac CfT needs a POSIX path.
    """
    browser_s = str(browser or "")
    wants_win = (
        sys.platform == "win32"
        or browser_s.lower().endswith(".exe")
        or "\\Google\\Chrome\\" in browser_s
        or "/Google/Chrome/" in browser_s
    )
    raw = str(path)
    if wants_win:
        # /mnt/c/Users/... → C:\Users\...
        if (
            raw.startswith("/mnt/")
            and len(raw) > 6
            and raw[5].isalpha()
            and raw[6] == "/"
        ):
            drive = raw[5].upper()
            rest = raw[7:].replace("/", "\\")
            return f"{drive}:\\{rest}"
        if len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha():
            return raw.replace("/", "\\")
        # Env often stores the canonical Win32 path already.
        return raw
    # POSIX consumers
    if len(raw) >= 3 and raw[1] == ":" and raw[0].isalpha():
        return str(windows_path_to_wsl(raw))
    return str(Path(raw).expanduser())


def partyrock_user_data_dir() -> Path:
    """Persistent PartyRock Chrome profile (cookies / login). Never wipe.

    Env (first wins): ``PARTYROCK_CHROME_USER_DATA_DIR``,
    ``JOB_HUNTER_PARTYROCK_USER_DATA``.
    Windows/WSL default: ``ChromePartyRock`` under JobHunter AppData.
    macOS default: OpenClaw CfT user-data (legacy local tailor path).
    """
    for key in ("PARTYROCK_CHROME_USER_DATA_DIR", "JOB_HUNTER_PARTYROCK_USER_DATA"):
        raw = (os.environ.get(key) or "").strip()
        if not raw:
            continue
        if is_wsl() and len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha():
            return windows_path_to_wsl(raw)
        return Path(raw).expanduser()

    if is_windows_partyrock_host():
        if sys.platform == "win32":
            return Path(WIN_PARTYROCK_USER_DATA)
        return WSL_PARTYROCK_USER_DATA

    return OPENCLAW_USER_DATA


def partyrock_exclude_markers() -> tuple[str, ...]:
    """Argv / path fragments that identify the PartyRock browser (not fill)."""
    profile = partyrock_user_data_dir()
    markers = [
        f"--user-data-dir={profile}",
        f"--user-data-dir={path_for_chrome_argv(profile)}",
        "--remote-debugging-port=18800",
        "openclaw/user-data",
        "ChromePartyRock",
        "JobHunter\\ChromePartyRock",
        "JobHunter/ChromePartyRock",
    ]
    # Dedupe while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for m in markers:
        if m and m not in seen:
            seen.add(m)
            out.append(m)
    return tuple(out)


def is_daily_google_chrome(path: str | Path | None) -> bool:
    """macOS daily Chrome.app only — Windows chrome.exe with a dedicated
    user-data-dir is the intended PartyRock binary on spiderman.
    """
    if not path:
        return False
    text = str(path)
    if text.lower().endswith("chrome.exe") or "\\Google\\Chrome\\Application\\" in text:
        return False
    if "/mnt/c/Program Files/Google/Chrome/" in text:
        return False
    return any(m in text for m in _DAILY_CHROME_MARKERS) and "Chrome for Testing" not in text


def playwright_chromium_revision(path: Path | str | None) -> int:
    """Playwright cache dir revision (chromium-NNNN). Higher = newer Chromium.

    Prefer this over mtime: reinstalling an older revision touches its files and
    can outrank a newer build under mtime sort, then CfT SIGTRAPs when opening a
    profile written by the newer Chrome.
    """
    if not path:
        return 0
    for part in Path(path).parts:
        if part.startswith("chromium-"):
            suffix = part[len("chromium-") :]
            try:
                return int(suffix)
            except ValueError:
                return 0
    return 0


def resolve_partyrock_browser() -> Path | None:
    """Binary used for PartyRock CDP.

    Windows/WSL: dedicated ``chrome.exe`` (env or default path).
    macOS: Chrome for Testing / Chromium — never daily Google Chrome.app.
    """
    env = (os.environ.get("JOB_HUNTER_PARTYROCK_BROWSER") or "").strip()
    if env:
        p = windows_path_to_wsl(env) if is_wsl() else Path(env).expanduser()
        if p.is_file() and not is_daily_google_chrome(p):
            # Windows chrome.exe may not be +x from WSL's view of NTFS.
            if os.access(p, os.X_OK) or str(p).lower().endswith(".exe"):
                return p

    if is_windows_partyrock_host():
        for cand in (
            WSL_PARTYROCK_CHROME if is_wsl() else Path(WIN_PARTYROCK_CHROME),
            Path(WIN_PARTYROCK_CHROME),
            WSL_PARTYROCK_CHROME,
        ):
            if cand.is_file() and not is_daily_google_chrome(cand):
                return cand

    return resolve_chrome_for_testing()


def resolve_chrome_for_testing() -> Path | None:
    """Highest-revision Playwright CfT binary, or Chromium — never Google Chrome.app."""
    env = (os.environ.get("JOB_HUNTER_PARTYROCK_BROWSER") or "").strip()
    if env:
        p = windows_path_to_wsl(env) if is_wsl() else Path(env).expanduser()
        if p.is_file() and not is_daily_google_chrome(p):
            if os.access(p, os.X_OK) or str(p).lower().endswith(".exe"):
                return p

    roots: list[Path] = []
    pw = (os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "").strip()
    if pw:
        roots.append(Path(pw).expanduser())
    roots.extend(
        [
            Path.home() / "Library" / "Caches" / "ms-playwright",
            Path.home() / ".cache" / "ms-playwright",
        ]
    )
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for arch in ("arm64", "x64"):
            pattern = (
                f"chromium-*/chrome-mac-{arch}/"
                "Google Chrome for Testing.app/Contents/MacOS/"
                "Google Chrome for Testing"
            )
            found.extend(root.glob(pattern))
        # Linux Playwright cache (WSL CfT — only used if Windows chrome missing)
        found.extend(root.glob("chromium-*/chrome-linux*/chrome"))
    found = [
        p
        for p in found
        if p.is_file() and (os.access(p, os.X_OK) or str(p).lower().endswith(".exe"))
    ]
    if found:
        # Revision first; mtime only breaks ties.
        found.sort(
            key=lambda p: (playwright_chromium_revision(p), p.stat().st_mtime),
            reverse=True,
        )
        return found[0]

    for cand in (
        Path(
            "/Applications/Google Chrome for Testing.app/Contents/MacOS/"
            "Google Chrome for Testing"
        ),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
    ):
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def cdp_port_open(port: int = OPENCLAW_CDP_PORT, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def resolve_openclaw_bin() -> str | None:
    env = (os.environ.get("OPENCLAW_BIN") or "").strip()
    if env and Path(env).is_file() and os.access(env, os.X_OK):
        return env
    if Path(OPENCLAW_BIN_DEFAULT).is_file() and os.access(OPENCLAW_BIN_DEFAULT, os.X_OK):
        return OPENCLAW_BIN_DEFAULT
    which = subprocess.run(
        ["bash", "-lc", "command -v openclaw"],
        capture_output=True,
        text=True,
    )
    cand = (which.stdout or "").strip()
    if cand and Path(cand).is_file():
        return cand
    return None


def _openclaw_config_get(openclaw_bin: str, key: str) -> str | None:
    try:
        proc = subprocess.run(
            [openclaw_bin, "config", "get", key],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 or not out:
        return None
    # CLI may print warnings on stderr; stdout is the value (sometimes quoted).
    line = out.splitlines()[-1].strip().strip('"').strip("'")
    if line.lower() in ("null", "undefined", "(unset)", ""):
        return None
    if "config path not found" in out.lower():
        return None
    return line


def ensure_openclaw_executable_is_cft(
    *,
    openclaw_bin: str | None = None,
    cft: Path | None = None,
) -> Path | None:
    """Point OpenClaw ``browser.executablePath`` at CfT when unset or daily Chrome.

    Returns the CfT path on success, or None if CfT is unavailable.
    """
    cft = cft or resolve_chrome_for_testing()
    if cft is None:
        return None
    oc = openclaw_bin or resolve_openclaw_bin()
    if not oc:
        return cft
    current = _openclaw_config_get(oc, "browser.executablePath")
    if current and not is_daily_google_chrome(current) and Path(current).exists():
        # Already a non-daily binary (CfT / Chromium / Brave, etc.).
        if "Chrome for Testing" in current or "Chromium" in current:
            return Path(current) if Path(current).exists() else cft
        # Keep explicit non-Chrome overrides, but still prefer CfT for PartyRock
        # when the configured path is missing.
        if Path(current).is_file():
            return Path(current)
    try:
        subprocess.run(
            [oc, "config", "set", "browser.executablePath", str(cft)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"warn: could not set openclaw browser.executablePath: {e}", file=sys.stderr)
    return cft


def _clear_stale_singleton(profile: Path) -> None:
    if not profile.is_dir():
        return
    # Windows Chrome PIDs are invisible to WSL pgrep. Never unlink Singleton*
    # / lock files from Linux — that can corrupt a live Windows PartyRock
    # session. Operator must not wipe ChromePartyRock.
    if is_windows_partyrock_host():
        return
    # macOS: ``pgrep -f --user-data-dir=...`` treats the pattern as a flag;
    # always use ``pgrep -f -- <pattern>``.
    try:
        out = subprocess.check_output(
            ["/usr/bin/pgrep", "-f", "--", f"--user-data-dir={profile}"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        if out.strip():
            return
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        pass
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        try:
            (profile / name).unlink(missing_ok=True)
        except OSError:
            pass


PARTYROCK_SCHTASK_NAME = "JobHunterPartyRockChrome"


def open_partyrock_windows_ps1() -> Path:
    """Path to the Windows interactive PartyRock launcher."""
    here = Path(__file__).resolve().parent / "open_partyrock_windows.ps1"
    if here.is_file():
        return here
    return Path(r"C:\Users\yoges\job-hunter\scripts\open_partyrock_windows.ps1")


def _powershell_exe() -> str:
    if sys.platform == "win32":
        return "powershell.exe"
    # WSL / interop — PartyRock Chrome lives on the Windows host.
    return shutil.which("powershell.exe") or "powershell.exe"


def launch_partyrock_interactive_windows(
    *,
    url: str | None = None,
    wait_s: float = 45.0,
    wait_for_cdp: bool = True,
) -> dict:
    """Launch PartyRock Chrome on the interactive desktop via schtasks /IT.

    OmniDex worker/web often run in Session 0 (Recover S4U). Direct
    ``subprocess.Popen(chrome.exe)`` from Session 0 is invisible on AnyDesk
    even when CDP :18800 answers. ``open_partyrock_windows.ps1`` uses the
    LinkedIn pattern: space-free ``.bat`` as ``/TR`` + ``/IT``.

    When CDP is already up, return immediately (no schtasks bounce). When
    ``wait_for_cdp`` is False, kick the launcher and return without the
    stacked 8s PS1 sleep + 45s Python poll — tailor_resume pastes as soon
    as the page is interactive.
    """
    ps1 = open_partyrock_windows_ps1()
    result: dict = {
        "ok": False,
        "via": "schtasks_it",
        "ps1": str(ps1),
        "cdp_port": OPENCLAW_CDP_PORT,
        "started": False,
        "error": None,
    }
    session0_only = False
    caller_sid = 1
    try:
        from chrome_ondemand import (
            PARTYROCK,
            current_session_id,
            partyrock_is_session0_only,
            stop_role,
        )

        caller_sid = int(current_session_id())
        session0_only = bool(partyrock_is_session0_only())
    except Exception:
        PARTYROCK = "partyrock"  # type: ignore[assignment]
        stop_role = None  # type: ignore[assignment]
        caller_sid = 1
        session0_only = False
    result["caller_session"] = caller_sid
    result["session0_only"] = session0_only
    # CDP in Session 0 is a ghost window. Do not treat it as already running.
    if cdp_port_open(OPENCLAW_CDP_PORT) and not session0_only:
        result["ok"] = True
        result["started"] = True
        result["via"] = "already_running"
        return result
    if session0_only and stop_role is not None:
        try:
            stop_role(PARTYROCK)
        except Exception:
            pass
    if not ps1.is_file():
        result["error"] = f"missing open_partyrock_windows.ps1: {ps1}"
        return result
    # On WSL, PowerShell needs a Windows path for -File.
    ps1_arg = str(ps1)
    if is_wsl():
        try:
            ps1_arg = (
                subprocess.check_output(["wslpath", "-w", str(ps1)], text=True).strip()
                or ps1_arg
            )
        except (OSError, subprocess.CalledProcessError):
            ps1_arg = r"C:\Users\yoges\job-hunter\scripts\open_partyrock_windows.ps1"
    # Session 0 cannot Start-Process a visible Chrome. Omit -NoSchTask so
    # open_partyrock_windows.ps1 uses schtasks /IT (same as LinkedIn).
    no_schtask = caller_sid != 0
    cmd = [
        _powershell_exe(),
        "-NoProfile",
        "-WindowStyle",
        "Hidden",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        ps1_arg,
    ]
    if no_schtask:
        cmd.append("-NoSchTask")
    cmd.append("-NoWait")
    if url:
        cmd.extend(["-Url", url])
    result["no_schtask"] = no_schtask
    if not wait_for_cdp and no_schtask:
        try:
            extra = {"start_new_session": True}
            try:
                from jobhunter.platform.spawn import hidden_child_kwargs

                extra = hidden_child_kwargs()
            except Exception:
                pass
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **extra,
            )
        except OSError as e:
            result["error"] = f"open_partyrock_windows.ps1 kick failed: {e}"[:300]
            return result
        result["ok"] = True
        result["started"] = True
        result["via"] = "noschtask_nowait"
        return result
    try:
        extra = {}
        try:
            from jobhunter.platform.spawn import hidden_child_kwargs

            extra = hidden_child_kwargs()
        except Exception:
            pass
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(20.0, min(wait_s, 45.0) + 15.0),
            **extra,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        result["error"] = f"open_partyrock_windows.ps1 failed: {e}"[:300]
        return result
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    result["stdout_tail"] = out[-800:] if out else ""
    result["returncode"] = proc.returncode
    # Session 0 uses schtasks /IT + -NoWait. The PS1 exits 0 (CDP_LAUNCHED)
    # before Chrome binds :18800. wait_s=0 must not report that kick as
    # "did not come up" — tailor_resume polls CDP itself.
    if not wait_for_cdp:
        kicked = (
            proc.returncode == 0
            or "CDP_LAUNCHED" in out
            or "CDP_OK" in out
        )
        if kicked or cdp_port_open(OPENCLAW_CDP_PORT):
            result["ok"] = True
            result["started"] = True
            result["via"] = "schtasks_nowait"
            return result
        result["error"] = (
            f"PartyRock schtasks kick failed (rc={proc.returncode})"
        )
        return result
    # Poll tightly — do not stack the old PS1 Start-Sleep 8s + 45s wait.
    deadline = time.monotonic() + max(0.0, wait_s)
    while time.monotonic() < deadline:
        if cdp_port_open(OPENCLAW_CDP_PORT):
            result["started"] = True
            result["ok"] = proc.returncode == 0 or "CDP_OK" in out or "CDP_LAUNCHED" in out
            if not result["ok"] and cdp_port_open(OPENCLAW_CDP_PORT):
                # CDP up after Session 0 kill is success even if PS1 warned.
                result["ok"] = True
            return result
        time.sleep(0.1)
    if cdp_port_open(OPENCLAW_CDP_PORT):
        result["started"] = True
        result["ok"] = True
        return result
    result["error"] = (
        f"CDP :{OPENCLAW_CDP_PORT} did not come up after schtasks /IT launch "
        f"(rc={proc.returncode})"
    )
    return result


def launch_cft_with_openclaw_profile(
    cft: Path,
    *,
    user_data: Path | None = None,
    cdp_port: int = OPENCLAW_CDP_PORT,
    url: str | None = None,
) -> None:
    """Start PartyRock Chrome against the persistent user-data dir + CDP port.

    On Windows/WSL, prefer schtasks /IT (interactive Session 1) so Chrome is
    visible on the desktop — never spawn chrome.exe from Session 0.
    """
    if is_windows_partyrock_host():
        launched = launch_partyrock_interactive_windows(url=url)
        if launched.get("ok"):
            return
        # Never fall through to Session 0 Popen on Windows — invisible Chrome
        # with a live CDP is worse than a hard failure (Play App / no window).
        err = launched.get("error") or "interactive PartyRock launch failed"
        raise RuntimeError(err)

    profile = user_data if user_data is not None else partyrock_user_data_dir()
    try:
        profile.mkdir(parents=True, exist_ok=True)
    except OSError:
        # Windows profile on NTFS may already exist; argv still points at it.
        pass
    _clear_stale_singleton(profile)
    user_data_arg = path_for_chrome_argv(profile, browser=cft)
    cmd = [
        str(cft),
        f"--user-data-dir={user_data_arg}",
        f"--remote-debugging-port={cdp_port}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        *CFT_QUIET_QUIT_ARGS,
    ]
    if url:
        try:
            from window_geometry import chromium_window_args, work_window_plan

            outer = work_window_plan(role="fill")
            if outer is not None:
                cmd.extend(chromium_window_args(outer))
        except Exception:
            pass
        cmd.append(url)
    else:
        # Tailor/resume path: CDP up without raising CfT (PartyRock tabs via
        # Target.createTarget background=true in partyrock_tabs.py). Window
        # bounds are applied when the first tab is created/shown.
        cmd.append("--no-startup-window")
    env = os.environ.copy()
    env.update(cft_quiet_quit_env())
    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=env,
    )


def ensure_partyrock_browser_direct(
    *,
    url: str | None = None,
    wait_s: float = 25.0,
    wait_for_cdp: bool = True,
) -> dict:
    """PartyRock CDP: launch the configured Chrome against the persistent profile.

    Windows/WSL uses Google Chrome + ``ChromePartyRock`` user-data (login
    cookies persist forever) launched via schtasks ``/IT`` so the window is
    on the interactive desktop (Session 1), not Session 0. macOS uses
    Chrome-for-Testing + OpenClaw user-data. Never wipes the profile directory.

    Hot path: if CDP is already up, return ``already_running`` immediately
    (no schtasks / 45s poll / extra /json/new tab). ``wait_for_cdp=False``
    kicks a cold launch and returns so Generate can paste as soon as the
    PartyRock UI is interactive.
    """
    cft = resolve_partyrock_browser()
    profile = partyrock_user_data_dir()
    result: dict = {
        "ok": False,
        "cft": str(cft) if cft else None,
        "user_data": str(profile),
        "user_data_argv": path_for_chrome_argv(profile, browser=cft) if cft else None,
        "cdp_port": OPENCLAW_CDP_PORT,
        "started": False,
        "via": None,
        "error": None,
    }
    if cft is None:
        result["error"] = (
            "PartyRock Chrome not found. On Windows/WSL set "
            "JOB_HUNTER_PARTYROCK_BROWSER to chrome.exe, or on macOS install "
            "CfT: python3 -m playwright install chromium"
        )
        return result

    # Fast path for Generate / keep-warm: do not bounce schtasks when CDP
    # lives on the interactive desktop. Session 0-only CDP is a ghost.
    session0_only = False
    try:
        from chrome_ondemand import partyrock_is_session0_only

        session0_only = bool(partyrock_is_session0_only())
    except Exception:
        session0_only = False
    if cdp_port_open(OPENCLAW_CDP_PORT) and not session0_only:
        result["ok"] = True
        result["started"] = True
        result["via"] = "already_running"
        try:
            from chrome_ondemand import PARTYROCK, mark_used

            mark_used(PARTYROCK)
        except Exception:
            pass
        return result

    # Windows/WSL: /IT launcher so Chrome is on the interactive desktop.
    if is_windows_partyrock_host():
        launched = launch_partyrock_interactive_windows(
            url=url,
            wait_s=0.0 if not wait_for_cdp else max(float(wait_s or 0.0), 20.0),
            wait_for_cdp=wait_for_cdp,
        )
        result.update({k: v for k, v in launched.items() if k != "error" or v})
        if launched.get("ok") and (not wait_for_cdp or cdp_port_open(OPENCLAW_CDP_PORT)):
            result["ok"] = True
            result["started"] = True
            result["via"] = launched.get("via") or (
                "noschtask_nowait" if not wait_for_cdp else "noschtask"
            )
            return result
        if wait_for_cdp and not cdp_port_open(OPENCLAW_CDP_PORT):
            result["error"] = launched.get("error") or (
                f"CDP :{OPENCLAW_CDP_PORT} did not come up (interactive launch)"
            )
            result["ok"] = False
            return result
        if not wait_for_cdp:
            if launched.get("ok"):
                result["ok"] = True
                result["started"] = True
                result["via"] = launched.get("via") or "noschtask_nowait"
                try:
                    from chrome_ondemand import PARTYROCK, mark_used

                    mark_used(PARTYROCK)
                except Exception:
                    pass
                return result
            result["ok"] = False
            result["started"] = False
            result["error"] = launched.get("error") or (
                "PartyRock Chrome did not start"
            )
            return result
        # CDP up but PS1 returned non-zero (e.g. still Session 0) — fail loudly.
        result["error"] = launched.get("error") or (
            "PartyRock Chrome CDP is up but not on the interactive desktop. "
            "Run scripts\\open_partyrock_windows.ps1 while logged in via AnyDesk."
        )
        result["ok"] = False
        return result

    launch_cft_with_openclaw_profile(cft, user_data=profile, url=url)
    result["via"] = "cft_direct"
    if not wait_for_cdp:
        result["ok"] = True
        result["started"] = True
        return result
    deadline = time.monotonic() + wait_s
    started = False
    while time.monotonic() < deadline:
        if cdp_port_open(OPENCLAW_CDP_PORT):
            started = True
            break
        time.sleep(0.1)
    result["started"] = started

    if not cdp_port_open(OPENCLAW_CDP_PORT):
        result["error"] = f"CDP :{OPENCLAW_CDP_PORT} did not come up"
        return result

    result["ok"] = True
    try:
        from chrome_ondemand import PARTYROCK, mark_used

        mark_used(PARTYROCK)
    except Exception:
        pass
    return result


def kick_partyrock_browser(*, url: str | None = None) -> dict:
    """Start PartyRock Chrome if CDP is down. Never blocks on the old 45s wait."""
    return ensure_partyrock_browser_direct(url=url, wait_s=0.0, wait_for_cdp=False)


def ensure_openclaw_partyrock_browser(
    *,
    openclaw_bin: str | None = None,
    url: str | None = None,
    wait_s: float = 25.0,
) -> dict:
    """Ensure PartyRock CDP browser is up on CfT (not Google Chrome.app).

    1. Resolve CfT and pin ``browser.executablePath`` when needed.
    2. If CDP :18800 is already Google Chrome.app, stop it (Dock-hijack class).
    3. If CDP is down, prefer ``openclaw browser start`` (now CfT),
       else launch CfT directly with the OpenClaw profile.
    4. Optionally open *url* via ``openclaw browser open`` or CDP /json/new.
    """
    oc = openclaw_bin or resolve_openclaw_bin()
    cft = ensure_openclaw_executable_is_cft(openclaw_bin=oc)
    result: dict = {
        "ok": False,
        "cft": str(cft) if cft else None,
        "cdp_port": OPENCLAW_CDP_PORT,
        "started": False,
        "via": None,
        "error": None,
    }
    if cft is None:
        result["error"] = (
            "Chrome for Testing / Chromium not found. "
            "Install with: python3 -m playwright install chromium"
        )
        return result

    def _cdp_is_daily_chrome() -> str | None:
        try:
            out = subprocess.check_output(
                [
                    "/usr/bin/pgrep",
                    "-lf",
                    f"--remote-debugging-port={OPENCLAW_CDP_PORT}",
                ],
                text=True,
                stderr=subprocess.DEVNULL,
            )
        except (subprocess.CalledProcessError, FileNotFoundError, OSError):
            return None
        for line in out.splitlines():
            if is_daily_google_chrome(line) and "Chrome for Testing" not in line:
                return line[:300]
        return None

    # If a prior OpenClaw start left daily Chrome on :18800, tear it down and
    # relaunch on CfT (CHR2-001 regression of CHR-006).
    hijack = _cdp_is_daily_chrome()
    if hijack:
        result["replaced_daily_chrome"] = True
        if oc:
            try:
                subprocess.run(
                    [oc, "browser", "stop"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        # Kill any leftover mains still holding the OpenClaw profile / CDP port.
        _pr_ud = partyrock_user_data_dir()
        for pat in (
            f"--user-data-dir={_pr_ud}",
            f"--user-data-dir={path_for_chrome_argv(_pr_ud)}",
            f"--remote-debugging-port={OPENCLAW_CDP_PORT}",
        ):
            try:
                out = subprocess.check_output(
                    ["/usr/bin/pgrep", "-f", "--", pat],
                    text=True,
                    stderr=subprocess.DEVNULL,
                )
            except (subprocess.CalledProcessError, FileNotFoundError, OSError):
                continue
            for pid_s in out.split():
                try:
                    os.kill(int(pid_s), 15)
                except (OSError, ValueError):
                    pass
        time.sleep(0.8)

    if not cdp_port_open(OPENCLAW_CDP_PORT):
        started = False
        if oc:
            try:
                proc = subprocess.run(
                    [oc, "browser", "start"],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                # Give CDP a moment even on non-zero (CLI may warn but start).
                deadline = time.monotonic() + min(wait_s, 15.0)
                while time.monotonic() < deadline:
                    if cdp_port_open(OPENCLAW_CDP_PORT):
                        started = True
                        result["via"] = "openclaw"
                        break
                    time.sleep(0.25)
                if not started and proc.returncode != 0:
                    result["openclaw_start_rc"] = proc.returncode
            except (OSError, subprocess.TimeoutExpired) as e:
                result["openclaw_start_error"] = str(e)[:200]

        # If openclaw still brought up daily Chrome, or CDP still down → CfT direct.
        still_hijack = _cdp_is_daily_chrome()
        if still_hijack or not cdp_port_open(OPENCLAW_CDP_PORT):
            if still_hijack:
                _pr_ud = partyrock_user_data_dir()
                for pat in (
                    f"--user-data-dir={_pr_ud}",
                    f"--user-data-dir={path_for_chrome_argv(_pr_ud)}",
                    f"--remote-debugging-port={OPENCLAW_CDP_PORT}",
                ):
                    try:
                        out = subprocess.check_output(
                            ["/usr/bin/pgrep", "-f", pat],
                            text=True,
                            stderr=subprocess.DEVNULL,
                        )
                    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
                        continue
                    for pid_s in out.split():
                        try:
                            os.kill(int(pid_s), 15)
                        except (OSError, ValueError):
                            pass
                time.sleep(0.6)
            launch_cft_with_openclaw_profile(
                cft, user_data=partyrock_user_data_dir(), url=url
            )
            result["via"] = "cft_direct"
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline:
                if cdp_port_open(OPENCLAW_CDP_PORT) and not _cdp_is_daily_chrome():
                    started = True
                    break
                time.sleep(0.25)
        result["started"] = started
    else:
        result["via"] = "already_running"
        result["started"] = True

    if not cdp_port_open(OPENCLAW_CDP_PORT):
        result["error"] = f"CDP :{OPENCLAW_CDP_PORT} did not come up"
        return result

    # macOS only: refuse Dock-hijacking daily Chrome.app on :18800.
    # Windows PartyRock intentionally uses chrome.exe + ChromePartyRock.
    hijack = _cdp_is_daily_chrome()
    if hijack and not is_windows_partyrock_host():
        result["error"] = (
            "PartyRock CDP is still Google Chrome.app — refusing Dock hijack. "
            "Stop it and re-run so Chrome for Testing can take over."
        )
        result["hijack_line"] = hijack
        return result

    if url:
        opened = False
        if oc:
            try:
                proc = subprocess.run(
                    [oc, "browser", "open", url],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                opened = proc.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                opened = False
        if not opened:
            # CDP HTTP fallback (same as partyrock_tabs.create_tab) — PR2-004:
            # try PUT then GET for /json/new Chromium variance.
            try:
                import urllib.parse
                import urllib.request

                quoted = urllib.parse.quote(url, safe="")
                for method in ("PUT", "GET"):
                    try:
                        req = urllib.request.Request(
                            f"http://127.0.0.1:{OPENCLAW_CDP_PORT}/json/new?{quoted}",
                            method=method,
                        )
                        with urllib.request.urlopen(req, timeout=10) as resp:
                            if 200 <= resp.status < 300:
                                opened = True
                                break
                    except Exception as e:
                        result["open_error"] = str(e)[:200]
            except Exception as e:
                result["open_error"] = str(e)[:200]
        result["opened_url"] = opened

    result["ok"] = True
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chrome for Testing / OpenClaw PartyRock helpers")
    parser.add_argument("--resolve", action="store_true", help="Print CfT binary path")
    parser.add_argument(
        "--ensure-openclaw",
        action="store_true",
        help="Pin openclaw browser.executablePath to CfT and print path",
    )
    parser.add_argument(
        "--ensure-partyrock",
        action="store_true",
        help="Ensure PartyRock CDP is up (Windows chrome.exe or mac CfT)",
    )
    parser.add_argument("--open-url", default=None, help="URL to open after ensure-partyrock")
    parser.add_argument("--json", action="store_true", help="JSON result for --ensure-partyrock")
    parser.add_argument(
        "--print-profile",
        action="store_true",
        help="Print resolved PartyRock user-data-dir (no launch)",
    )
    args = parser.parse_args(argv)

    if args.print_profile:
        print(partyrock_user_data_dir())
        return 0

    if args.resolve:
        cft = resolve_partyrock_browser() or resolve_chrome_for_testing()
        if not cft:
            print("error: PartyRock Chrome / CfT not found", file=sys.stderr)
            return 1
        print(cft)
        return 0

    if args.ensure_openclaw:
        cft = ensure_openclaw_executable_is_cft()
        if not cft:
            print("error: Chrome for Testing not found", file=sys.stderr)
            return 1
        print(cft)
        return 0

    if args.ensure_partyrock:
        result = ensure_partyrock_browser_direct(url=args.open_url)
        if args.json:
            import json

            print(json.dumps(result))
        else:
            if result.get("ok"):
                print(
                    f"PartyRock CDP ok via={result.get('via')} "
                    f"browser={result.get('cft')} "
                    f"user_data={result.get('user_data')}"
                )
            else:
                print(f"error: {result.get('error')}", file=sys.stderr)
        return 0 if result.get("ok") else 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
