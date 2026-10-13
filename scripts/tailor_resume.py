#!/usr/bin/env python3
"""Drive PartyRock's resume tailoring app directly - no agent/LLM involved.

Generating a tailored resume is pure "paste text, wait for a web app to
finish streaming, copy the result" - no judgment calls in it. Doing this
via the agent's browser tool means the LLM has to snapshot-and-decide its
way through a multi-minute wait, and every one of those snapshots is a full
accessibility-tree dump that gets re-processed by every later call in that
turn - real token cost for zero real decisions.

This connects to OpenClaw's managed Chrome-for-Testing over CDP
(``127.0.0.1:18800``, profile ``~/.openclaw/browser/openclaw/user-data``) —
the same session as ``./open_partyrock.sh`` / dashboard Start tailor. That is
**not** Cursor's IDE browser tool and not daily Google Chrome; if PartyRock
shows a sign-in wall, re-auth with ``./open_partyrock.sh`` then retry. Drives
the page with Playwright and polls the DOM in a plain loop.

Each run claims one PartyRock CDP tab (reuses an idle leftover page when
possible, otherwise ``/json/new``) so parallel jobs never share/overwrite one
PartyRock page. The dashboard lets the tab close as soon as the generated
resume is collected; ``--keep-open`` is reserved for an explicit manual/debug
hold.

Usage:
  python3 tailor_resume.py --jd-file PATH --title ROLE --company COMPANY \
      --location "City, ST" --out PATH
  python3 tailor_resume.py --jd-file PATH --title ROLE --company COMPANY \
      --location "City, ST" --out PATH \
      --job-id ID --keep-open

Exit code 0 + writes --out on success. Nonzero + prints an error on
failure/timeout - the caller should fall back to ``./open_partyrock.sh``
(manual paste) rather than guessing at a fix or using a generic browser tool.
"""
import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from partyrock_config import (
    build_partyrock_input,
    partyrock_mode_label,
    partyrock_url,
    test_mode_from_env,
)
from partyrock_tabs import (
    clear_tab_meta,
    close_job_partyrock_tab,
    close_tab,
    open_job_partyrock_tab,
    write_tab_meta,
)

JD_PLACEHOLDER = "Paste the complete job description here"
CDP_URL = "http://127.0.0.1:18800"
POLL_INTERVAL_S = 4
STABLE_POLLS_REQUIRED = 3
EARLY_CHECK_DELAY_S = 15
DESKTOP_VIEWPORT = {"width": 1280, "height": 900}
CDP_WAIT_S = 20.0
UI_READY_POLL_S = 0.1
UI_READY_TIMEOUT_S = 30.0
PASTE_PLAY_MARKER = "PASTE_PLAY_STARTED"
# PartyRock titlesec corruption (seen on real generations):
#   \MakeUppercase}(\vspace{1pt}\titlerule))   # double paren
#   \MakeUppercase}(\vspace{1pt}\titlerule)}   # paren + brace (Google 2026-09-09)
# should be the titlesec after-code:
#   \MakeUppercase}[\vspace{1pt}\titlerule]
TITLESEC_CORRUPT = r"\MakeUppercase}(\vspace{1pt}\titlerule))"
TITLESEC_CORRUPT_VARIANTS = (
    TITLESEC_CORRUPT,
    r"\MakeUppercase}(\vspace{1pt}\titlerule)}",
    r"\MakeUppercase}(\vspace{1pt}\titlerule)",
)
TITLESEC_CORRUPT_RE = re.compile(
    r"\\MakeUppercase\}\(\s*\\vspace\{1pt\}\\titlerule\)\s*[)\}]?"
)
TITLESEC_FIXED = r"\MakeUppercase}[\vspace{1pt}\titlerule]"


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def ensure_desktop_viewport(page) -> None:
    """PartyRock collapses the JD widget on narrow/mobile viewports."""
    try:
        vp = page.viewport_size
        width = int((vp or {}).get("width") or 0)
        if width < 900:
            page.set_viewport_size(DESKTOP_VIEWPORT)
            page.wait_for_timeout(400)
    except Exception:
        pass


def dismiss_partyrock_overlays(page) -> None:
    """Clear AWS cookie/error banners and Whiskers/Catbot so Play App is reachable.

    Observed live: Play App uses ``aria-label`` with empty visible text; a
    hidden ``Dismiss`` error-modal button is NOT the cookie control; Whiskers
    ("Hello. I'm Whiskers.") covers the app and makes Pause never appear.
    """
    try:
        page.evaluate(
            """() => {
              const clicked = [];
              for (const b of document.querySelectorAll('button')) {
                const id = b.getAttribute('data-id') || '';
                const aria = (b.getAttribute('aria-label') || '').trim();
                const text = (b.innerText || '').trim();
                if (
                  id === 'awsccc-cb-btn-accept'
                  || aria === 'Accept all cookies'
                  || text === 'Accept all'
                ) {
                  try { b.click(); clicked.push('cookie-accept'); } catch (e) {}
                }
                if (
                  id === 'awsccc-em-btn-dismiss'
                  || aria === 'Dismiss error message modal'
                ) {
                  try { b.click(); clicked.push('error-dismiss'); } catch (e) {}
                }
                if (/^Close (chat|Catbot|Whiskers)/i.test(aria)) {
                  try { b.click(); clicked.push(aria); } catch (e) {}
                }
              }
              return clicked;
            }"""
        )
    except Exception:
        pass
    try:
        if page.locator("text=Hello. I'm Whiskers").count() > 0:
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            close_chat = page.locator(
                "button[aria-label='Close chat'], "
                "button[aria-label='Close Catbot'], "
                "button[aria-label='Close Whiskers']"
            )
            if close_chat.count() > 0:
                close_chat.first.click(timeout=2000)
            page.wait_for_timeout(300)
    except Exception:
        pass


# Live Ultron-Resume-v3: Play is often aria-label / role only (empty visible
# text). Visible-text has-text locators miss the real control.
_PLAY_NAME_RE = re.compile(r"play(\s*app)?", re.I)
_PLAY_ARIA_SEL = (
    "button[aria-label='Play App'], "
    "[role='button'][aria-label='Play App'], "
    "[aria-label='Play App'], "
    "button[aria-label*='Play' i], "
    "[role='button'][aria-label*='Play' i], "
    "button[title='Play App'], "
    "[role='button'][title='Play App'], "
    "button[title*='Play' i]"
)


def _locator_count(loc) -> int:
    try:
        return int(loc.count())
    except Exception:
        return 0


def _first_visible(loc):
    """Prefer a visible/enabled match; fall back to .first when count > 0."""
    try:
        n = int(loc.count())
    except Exception:
        return None
    if n <= 0:
        return None
    for i in range(min(n, 8)):
        item = loc.nth(i)
        try:
            if item.is_visible():
                return item
        except Exception:
            continue
    return loc.first


def _mark_play_in_dom(page) -> bool:
    """Last-resort scan: aria-label / role / title / text, skip Pause."""
    try:
        return bool(
            page.evaluate(
                """() => {
                  const isPlay = (el) => {
                    const aria = (el.getAttribute('aria-label') || '').trim();
                    const title = (el.getAttribute('title') || '').trim();
                    const text = (el.innerText || el.textContent || '').trim();
                    const name = aria || title || text;
                    if (!name || /pause/i.test(name)) return false;
                    return /play(\\s*app)?/i.test(name);
                  };
                  for (const el of document.querySelectorAll(
                    'button, [role="button"], a, [aria-label], [title]'
                  )) {
                    if (!isPlay(el)) continue;
                    el.setAttribute('data-jh-play-app', '1');
                    return true;
                  }
                  return false;
                }"""
            )
        )
    except Exception:
        return False


def play_app_control(page):
    """Play App control — live PartyRock uses aria-label / role, not visible text."""
    try:
        by_exact = page.get_by_role("button", name="Play App")
        found = _first_visible(by_exact)
        if found is not None:
            return found
    except Exception:
        pass
    try:
        by_role = page.get_by_role("button", name=_PLAY_NAME_RE)
        found = _first_visible(by_role)
        if found is not None:
            return found
    except Exception:
        pass
    try:
        by_aria = page.locator(_PLAY_ARIA_SEL)
        found = _first_visible(by_aria)
        if found is not None:
            return found
    except Exception:
        pass
    if _mark_play_in_dom(page):
        marked = page.locator("[data-jh-play-app='1']")
        found = _first_visible(marked)
        if found is not None:
            return found
    return page.locator("button[aria-label='Play App']").first


def play_control_present(page) -> bool:
    """True when a Play App control is in the DOM (overlays dismissed by caller)."""
    try:
        btn = play_app_control(page)
        return btn is not None and _locator_count(btn) > 0
    except Exception:
        return False


def reused_tab_missing_play(page, *, reused: bool) -> bool:
    """Stale reused PartyRock tab: JD may be present but Play is gone / is Pause."""
    if not reused:
        return False
    if play_control_present(page):
        return False
    return True


def pause_app_started(page) -> bool:
    """True when PartyRock has flipped Play → Pause (run in progress)."""
    if page.get_by_role("button", name="Pause").count() > 0:
        return True
    return page.locator("button[aria-label='Pause']").count() > 0


def find_jd_box(page):
    """Locate the JD textarea; expand collapsed mobile widget cards if needed."""
    box = page.get_by_placeholder(JD_PLACEHOLDER)
    if box.count() > 0:
        return box
    try:
        card = page.locator('[data-testid="widget-card"]').first
        if card.count() > 0:
            card.click(timeout=3000)
            page.wait_for_timeout(500)
    except Exception:
        pass
    return page.get_by_placeholder(JD_PLACEHOLDER)


def strip_line_numbers(text: str) -> str:
    """PartyRock's code viewer renders a line-number gutter as part of the
    element's own text content (e.g. "1\\documentclass..."), not as
    separate markup. A greedy "strip leading digits" regex is wrong here:
    when real content starts with a digit too (a phone number, a year),
    it gets eaten along with the line-number prefix (observed: line 26's
    "555-123-4567" became "-123-4567"). Line numbers are strictly
    sequential from 1, so strip exactly len(str(line_index)) leading
    characters instead - that consumes precisely the number gutter no
    matter what the actual content starts with."""
    lines = text.split("\n")
    cleaned = []
    for i, line in enumerate(lines, start=1):
        prefix_len = len(str(i))
        cleaned.append(line[prefix_len:] if line[:prefix_len] == str(i) else line)
    return "\n".join(cleaned)


STRUCTURAL_LINE_PREFIXES = ("\\begin{document}", "\\end{document}", "\\documentclass", "\\usepackage",
                             "\\title", "\\setlength", "\\pagenumbering", "\\setstretch", "\\titleformat",
                             "\\titlespacing", "\\needspace", "\\setlist")


def original_tex_path(tex_path: Path) -> Path:
    """``resume.tex`` → ``resume_original.tex`` (stem + ``_original`` + suffix)."""
    tex_path = Path(tex_path)
    return tex_path.with_name(f"{tex_path.stem}_original{tex_path.suffix}")


def write_partyrock_latex(out_path: Path, cleaned: str) -> Path:
    """Persist PartyRock LaTeX as working file + untouched original (same bytes).

    Call only on a new PartyRock generation (after ``fix_known_latex_bugs``).
    Always refreshes ``*_original.tex`` when PartyRock is re-run. Fit/compile
    and editor recompile paths must rewrite only ``out_path``, never the original.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(cleaned, encoding="utf-8")
    original = original_tex_path(out_path)
    original.write_text(cleaned, encoding="utf-8")
    return original


def strip_spurious_company_line_breaks(text: str) -> str:
    """Remove trailing ``\\\\`` on company/location lines before bullets.

    PartyRock often emits the Ultron job shape with an extra linebreak::

        \\textbf{Title} \\hfill \\textit{dates}\\\\
        \\textbf{Company} \\hfill City, ST\\\\
        \\vspace{2pt}
        \\begin{itemize}

    The perfect template has **no** ``\\\\`` after the company line — only after
    the role/date line. The extra break creates an empty line that stacks with
    ``\\vspace{2pt}`` and itemize ``topsep=4pt``, which reads as a large white
    gap between the job header and the first bullet.

    Strip trailing ``\\\\`` only when the next non-empty line is ``\\vspace`` or
    ``\\begin{itemize}``. Never strip role/date lines (``\\hfill \\textit{...}``).
    """
    import re

    lines = (text or "").split("\n")
    out: list[str] = []
    role_date_re = re.compile(r"\\hfill\s*\\textit\{")
    trail_break_re = re.compile(r"\\\\\s*$")
    for i, line in enumerate(lines):
        next_nonempty = ""
        for j in range(i + 1, len(lines)):
            cand = lines[j].strip()
            if cand:
                next_nonempty = cand
                break
        stripped = line.rstrip()
        if (
            trail_break_re.search(stripped)
            and not role_date_re.search(stripped)
            and (
                next_nonempty.startswith(r"\vspace")
                or next_nonempty.startswith(r"\begin{itemize}")
            )
        ):
            out.append(trail_break_re.sub("", stripped))
        else:
            out.append(line)
    return "\n".join(out)


def fix_known_latex_bugs(text: str) -> str:
    """PartyRock's own LaTeX generation has a recurring bug (seen across
    multiple real runs, not an extraction artifact): it randomly emits one
    extra stray closing brace after an \\mbox{...} - sometimes bare
    (\\mbox{MySQL}}), sometimes nested (\\textbf{\\mbox{X}}}) - there's no
    single textual pattern that covers every case, so this scans each
    content line's brace depth and drops any '}' that would take it
    negative (an unmatched close), which is exactly what a stray extra
    brace looks like. Preamble/structural lines are left untouched since
    they're already correctly balanced and some legitimately reference
    braces in ways this per-line scan isn't meant for."""
    lines = text.split("\n")
    fixed = []
    depth = 0
    for line in lines:
        if not line.strip() or line.strip().startswith(STRUCTURAL_LINE_PREFIXES):
            for ch in line:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth = max(0, depth - 1)
            fixed.append(line)
            continue
        out_chars = []
        for ch in line:
            if ch == "{":
                depth += 1
                out_chars.append(ch)
            elif ch == "}":
                if depth == 0:
                    continue  # drop the stray unmatched closing brace
                depth -= 1
                out_chars.append(ch)
            else:
                out_chars.append(ch)
        fixed.append("".join(out_chars))
    result = "\n".join(fixed)
    # Latin Modern can't render raw Unicode em/en dashes (tectonic
    # "Missing character"). Delete em/en separators (do not hyphenate);
    # glued forms leave a space so words do not concatenate. Same rules
    # as fit_resume_pages.strip_latex_dashes (incl. LaTeX ---/--).
    # ASCII hyphen is never modified.
    from dash_cleanup import strip_dash_separators

    result, _ = strip_dash_separators(result, latex_ligatures=True)
    # PartyRock often writes skill headers like "Cloud & Infrastructure"
    # with a bare &. Tectonic treats & as an alignment tab and halts
    # ("Misplaced alignment tab character &"). Escape only bare &;
    # leave already-escaped \& alone.
    import re

    result = _escape_bare_ampersands_outside_align(result)
    result = strip_spurious_company_line_breaks(result)
    return sanitize_titlesec_corruption(result)


_ALIGN_BEGIN_RE = re.compile(
    r"\\begin\{(tabular\*?|align\*?|aligned|alignat\*?|array|matrix|bmatrix|pmatrix)\}"
)
_ALIGN_END_RE = re.compile(
    r"\\end\{(tabular\*?|align\*?|aligned|alignat\*?|array|matrix|bmatrix|pmatrix)\}"
)


def _escape_bare_ampersands_outside_align(text: str) -> str:
    """Escape skill-header ``&`` without breaking tabular/align column separators."""
    out: list[str] = []
    depth = 0
    for line in (text or "").split("\n"):
        depth += len(_ALIGN_BEGIN_RE.findall(line))
        if depth <= 0:
            line = re.sub(r"(?<!\\)&", r"\\&", line)
        depth -= len(_ALIGN_END_RE.findall(line))
        if depth < 0:
            depth = 0
        out.append(line)
    return "\n".join(out)


def sanitize_titlesec_corruption(text: str) -> str:
    """Fix known PartyRock titlesec after-code brace/paren corruption.

    PartyRock has emitted multiple near-miss endings for the after-code:
    ``))``, ``)}``, and bare ``)``. All must become titlesec ``[...]``.
    """
    raw = text or ""
    for bad in TITLESEC_CORRUPT_VARIANTS:
        if bad in raw:
            raw = raw.replace(bad, TITLESEC_FIXED)
    return TITLESEC_CORRUPT_RE.sub(lambda _m: TITLESEC_FIXED, raw)


def wait_for_cdp_http(cdp_http: str, timeout_s: float = CDP_WAIT_S) -> bool:
    """Poll CDP /json/version until Chrome answers. No fixed READY_WAIT sleep."""
    import urllib.error
    import urllib.request

    deadline = time.monotonic() + max(0.0, timeout_s)
    url = cdp_http.rstrip("/") + "/json/version"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.4) as resp:
                if 200 <= getattr(resp, "status", 200) < 300:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.1)
    return False


def partyrock_page_blocker(page) -> str | None:
    """Detect hard PartyRock page failures that never expose a JD textbox.

    Observed 2026-09-16 (e-source Databricks): Real+Testing Ultron URLs rendered
    ``Error 404, Flow not found`` while ChromePartyRock was logged out (home
    showed Join / Cognito). Without this check, tailor waits the full UI timeout
    and reports a misleading "could not find the job description textbox".
    """
    try:
        body = (page.locator("body").inner_text(timeout=1500) or "").strip()
    except Exception:
        body = ""
    lowered = body.lower()
    if "flow not found" in lowered or "error 404, flow not found" in lowered:
        return (
            "PartyRock Flow not found (404) for the configured Best Resume v1 URL — "
            "app unpublished/deleted or session cannot see private Flows. "
            "Sign in via scripts\\open_partyrock_windows.ps1 (ChromePartyRock), "
            "confirm Best-Resume-v1 exists under @yo68749, update "
            "partyrock.json if the URL changed, then Retry."
        )
    if "sign in to join the party" in lowered:
        return (
            "PartyRock showed a sign-in wall — ChromePartyRock session expired. "
            "Re-auth with scripts\\open_partyrock_windows.ps1 (never wipe profile), "
            "then Retry."
        )
    # Logged-out marketing home / Join CTA (no Flow UI).
    if (
        "join partyrock" in lowered
        and "paste the complete job description here" not in lowered
        and ("for educators" in lowered or "ai fluency" in lowered)
    ):
        return (
            "PartyRock looks logged out (Join / marketing home, no JD box). "
            "Sign in with scripts\\open_partyrock_windows.ps1, then Retry."
        )
    return None


def wait_for_partyrock_ui(page, timeout_s: float = UI_READY_TIMEOUT_S):
    """Return the JD box as soon as the PartyRock app can accept input.

    Polls overlays + placeholder — no long READY_WAIT / idle-tab sweep.
    Paste happens at earliest interactive; Play is resolved separately.
    Raises RuntimeError when the page is a hard blocker (404 / sign-in).
    """
    deadline = time.monotonic() + max(0.0, timeout_s)
    last_err = None
    while time.monotonic() < deadline:
        try:
            ensure_desktop_viewport(page)
            dismiss_partyrock_overlays(page)
            blocker = partyrock_page_blocker(page)
            if blocker:
                raise RuntimeError(blocker)
            jd_box = find_jd_box(page)
            if jd_box.count() > 0:
                return jd_box
        except RuntimeError:
            raise
        except Exception as e:
            last_err = e
        time.sleep(UI_READY_POLL_S)
    if last_err:
        log(f"warn: PartyRock UI poll ended with {last_err!r}")
    blocker = partyrock_page_blocker(page)
    if blocker:
        raise RuntimeError(blocker)
    return find_jd_box(page)


def paste_jd_and_resolve_play(page, partyrock_input: str):
    """Paste JD at earliest interactive, then resolve Play (after overlays)."""
    jd_box = wait_for_partyrock_ui(page)
    if _locator_count(jd_box) == 0:
        return jd_box, None
    jd_box.fill(partyrock_input)
    dismiss_partyrock_overlays(page)
    ensure_desktop_viewport(page)
    return jd_box, play_app_control(page)


def _load_partyrock_page(page, url: str, *, needs_navigate: bool) -> None:
    try:
        if needs_navigate:
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
        else:
            page.wait_for_load_state("domcontentloaded", timeout=8000)
    except Exception as e:
        log(f"warn: PartyRock load wait: {e} — polling for JD box")


def _paste_or_exit(page, partyrock_input: str, out_path: Path):
    """Paste JD + resolve Play, or exit(1) with a clear blocker / missing-box error."""
    try:
        jd_box, play_button = paste_jd_and_resolve_play(page, partyrock_input)
    except RuntimeError as e:
        log(f"error: {e}")
        try:
            page.screenshot(path=str(out_path.with_suffix(".ui_blocker.png")))
        except Exception:
            pass
        sys.exit(1)
    if _locator_count(jd_box) == 0:
        blocker = partyrock_page_blocker(page)
        if blocker:
            log(f"error: {blocker}")
        else:
            log("error: could not find the job description textbox on the page")
        try:
            page.screenshot(path=str(out_path.with_suffix(".no_jd_box.png")))
        except Exception:
            pass
        sys.exit(1)
    return jd_box, play_button


def open_fresh_partyrock_tab(
    *,
    job_id: str,
    job_dir: Path,
    url: str,
    cdp_http: str,
    browser,
    old_target_id: str | None,
):
    """Close a stale reused tab and open a brand-new PartyRock app tab."""
    log("stale reused tab — Play App missing; opening a fresh PartyRock app tab")
    try:
        if job_id:
            close_job_partyrock_tab(job_id, job_dir, cdp_http=cdp_http)
        elif old_target_id:
            close_tab(old_target_id, cdp_http=cdp_http)
    except Exception as e:
        log(f"warn: close stale PartyRock tab: {e}")
    if job_id:
        tab_info = open_job_partyrock_tab(
            job_dir,
            job_id,
            url,
            cdp_http=cdp_http,
            force_new=True,
        )
    else:
        from partyrock_tabs import create_tab

        tab_info = create_tab(url, cdp_http=cdp_http)
        tab_info["reused"] = False
        tab_info["needs_navigate"] = False
    target_id = str(tab_info["id"])
    page = _find_page_by_target_id(browser, target_id)
    if page is None:
        return None, tab_info
    _load_partyrock_page(page, url, needs_navigate=bool(tab_info.get("needs_navigate")))
    return page, tab_info


def _normalize_scraped_latex(text: str) -> str:
    """Trim prose wrappers so scoring/compile see a real document body."""
    if not text:
        return ""
    start = text.find("\\documentclass")
    if start < 0:
        return text.strip()
    end = text.rfind("\\end{document}")
    if end < 0:
        return text[start:].strip()
    return text[start : end + len("\\end{document}")].strip()


def _score_latex_candidate(text: str) -> int:
    """Rank scraped PartyRock blobs; prefer a real resume over prompt/rules text.

    Ultron-Resume-v3 (2026-09 layout) embeds a full FIXED TEMPLATE with
    ``% FILL:`` markers in a **Latex template** card. That blob also has
    ``\\documentclass``…``\\end{document}`` and used to outrank an empty
    **final latex resume** card — Stripe AI Solutions Developer stuck with
    tectonic ``Missing \\begin{document}`` on the ``BEGIN FIXED TEMPLATE``
    prose line.
    """
    text = _normalize_scraped_latex(text or "")
    if not text or "documentclass" not in text or "\\end{document}" not in text:
        return -1
    if "\\begin{document}" not in text:
        return -1
    lowered = text.lower()
    # Prompt / rules widgets also mention \\documentclass (often with (( bypass).
    if "partyrock bypass" in lowered or "latex preamble" in lowered:
        return -1
    if "\\documentclass((" in text:
        return -1
    # FIXED TEMPLATE widget / instructions that embed the fillable skeleton.
    if (
        "% fill" in lowered
        or "fixed template" in lowered
        or "begin fixed template" in lowered
        or "end fixed template" in lowered
    ):
        return -1
    # Placeholder body from the unfilled template (even if FILL comments stripped).
    if "first last" in lowered and "company name | city" in lowered:
        return -1
    if "555-0100" in text and "name@example.com" in lowered:
        return -1
    score = 100
    stripped = text.lstrip()
    if stripped.startswith("\\documentclass"):
        score += 50
    if "\\documentclass[" in text or "\\documentclass{" in text:
        score += 20
    # Prefer filled resumes (itemize bullets) over short stubs.
    if "\\item" in text:
        score += 40
    # Prefer complete-looking resumes without swallowing the whole page.
    n = len(text)
    if 1500 <= n <= 40000:
        score += 30
    elif n > 40000:
        score -= 20
    return score


def _split_partyrock_js_hits(js_hits) -> tuple[bool, list[str], list[str]]:
    """Split evaluate() hits into (press_locked, press_texts, legacy_texts).

    Best Resume v1 returns ``{pressCard: true}`` when a Press / final-latex
    card is on the page, even if that card is still empty. Legacy string hits
    must be ignored in that case so the Template widget cannot win.
    """
    press_locked = False
    press_texts: list[str] = []
    legacy: list[str] = []
    if not isinstance(js_hits, list):
        return False, press_texts, legacy
    for item in js_hits:
        if isinstance(item, dict):
            if item.get("pressCard"):
                press_locked = True
            text = item.get("text")
            if text:
                press_texts.append(str(text))
        elif item:
            legacy.append(str(item))
    return press_locked, press_texts, legacy


def find_latex_code(page) -> str | None:
    """Pull completed LaTeX from the PartyRock output widget.

    Ultron historically wrapped output in ``<code>``. Live PartyRock (2026-09)
    often renders the same resume as consecutive ``<p>`` nodes inside a
    ``_content_*`` div with **zero** ``<code>`` / ``<pre>`` nodes — LawPro
    sat "Play running" for 6+ minutes with body text containing a full
    ``\\documentclass``…``\\end{document}`` while this scraper returned None.

    Ultron-Resume-v3: prefer the **final latex resume** card.

    Best Resume v1 (2026-10, ``…/RJGhan0kz/Best-Resume-v1``), after
    ``ensure_desktop_viewport``. No iframe, textarea, contenteditable, or
    shadow root. Cards are ``[data-testid="widget-card"]`` (not
    ``Card-root``). Order: JD Input, Press, Constants, Template, Craftsman,
    Reviewer.

    Final LaTeX is only the **Press** card (``data-variant="output"``):

    - title: ``[data-testid="card-title"]`` text ``Press`` (case-insensitive)
    - filled: ``[data-testid="widget-content"] [data-testid="markdown"]``
      (one ``<p>`` with ``<br>`` breaks; ``innerText`` is the LaTeX)
    - empty: ``[data-testid="widget-not-ready"]`` inside widget-content
    - mobile collapse: ``data-variant="output-mobile"`` and
      ``[data-testid="card-subtitle"][data-has-content="true"]``

    **Template** (``data-variant="static"``) is a full document without
    ``% FILL`` markers. Its optional-arg brackets are PartyRock-escaped
    (``\\documentclass<<LB>>11pt,letterpaper<<RB>>{article…}``), which still
    scores as a resume. A page-wide scan therefore saves Template while
    Press is empty. If a Press or final-latex card exists, return only that
    card's text, or None.
    """
    candidates: list[str] = []

    for sel in ("code", "pre"):
        try:
            els = page.locator(sel).all()
        except Exception:
            els = []
        for el in els:
            try:
                text = el.inner_text()
            except Exception:
                continue
            if text and "documentclass" in text:
                candidates.append(text)

    try:
        js_hits = page.evaluate(
            """() => {
              const out = [];
              const SKIP_TITLES = [
                'latex template',
                'template',
                'constants',
                'job description',
                'jd input',
                'jd deconstructor',
                'initial plain text',
                'ats score',
                'hiring manager',
                'craftsman',
                'reviewer',
              ];
              const cardTitle = (card) => {
                const el =
                  card.querySelector('[data-testid="card-title"]') ||
                  card.querySelector('h1,h2,h3,h4,h5');
                return ((el && (el.innerText || el.textContent)) || '').trim().toLowerCase();
              };
              const isFinalCard = (card) => {
                const title = cardTitle(card);
                return title === 'press' || title.includes('final latex');
              };
              const shouldSkipCard = (card) => {
                const title = cardTitle(card);
                if (!title) return false;
                if (isFinalCard(card)) return false;
                return SKIP_TITLES.some((s) => title === s || title.includes(s));
              };
              const cardContentText = (card) => {
                const title = cardTitle(card);
                let t = (card.innerText || '').trim();
                if (title && t.toLowerCase().startsWith(title)) {
                  t = t.slice(title.length).trim();
                }
                return t;
              };

              const looksLikeDoc = (t) =>
                !!t &&
                t.includes('documentclass') &&
                t.includes('\\\\end{document}');

              // Best Resume v1 cards have data-testid=widget-card and do not
              // use mantine Card-root. Ultron cards still match Card-root.
              const cards = [
                ...document.querySelectorAll(
                  '[data-testid="widget-card"], .mantine-Card-root, [class*="Card-root"]'
                ),
              ];
              const finalCards = cards.filter(isFinalCard);
              if (finalCards.length) {
                const hits = [];
                for (const card of finalCards) {
                  const chunks = [];
                  const md = card.querySelector('[data-testid="markdown"]');
                  if (md) chunks.push(md.innerText || '');
                  const content = card.querySelector('[data-testid="widget-content"]');
                  if (
                    content &&
                    !content.querySelector('[data-testid="widget-not-ready"]')
                  ) {
                    chunks.push(content.innerText || '');
                  }
                  const sub = card.querySelector(
                    '[data-testid="card-subtitle"][data-has-content="true"]'
                  );
                  if (sub) chunks.push(sub.innerText || '');
                  for (const el of card.querySelectorAll('pre, code')) {
                    chunks.push(el.innerText || '');
                  }
                  chunks.push(cardContentText(card));
                  const paras = [...card.querySelectorAll('p')].filter(
                    (p) => !p.closest('[data-testid="widget-not-ready"]')
                  );
                  let start = -1;
                  let end = -1;
                  for (let i = 0; i < paras.length; i++) {
                    const t = paras[i].innerText || '';
                    if (start < 0 && t.includes('\\\\documentclass')) start = i;
                    if (start >= 0 && t.includes('\\\\end{document}')) {
                      end = i;
                      break;
                    }
                  }
                  if (start >= 0 && end >= start) {
                    chunks.push(
                      paras
                        .slice(start, end + 1)
                        .map((p) => p.innerText || '')
                        .join('\\n')
                    );
                  }
                  for (const chunk of chunks) {
                    if (looksLikeDoc(chunk)) hits.push(chunk);
                  }
                }
                const payload = [{ pressCard: true }];
                for (const hit of hits) payload.push({ pressCard: true, text: hit });
                return payload;
              }
              for (const card of cards) {
                const title = cardTitle(card);
                if (!title.includes('final latex')) continue;
                const t = cardContentText(card);
                if (looksLikeDoc(t)) out.push(t);
              }

              const nodes = document.querySelectorAll(
                'div, article, section, pre, code, p, [class*="content"]'
              );
              for (const el of nodes) {
                const skipCard = el.closest
                  ? el.closest('.mantine-Card-root, [class*="Card-root"]')
                  : null;
                if (skipCard && shouldSkipCard(skipCard)) continue;
                const t = el.innerText || '';
                if (!t.includes('documentclass') || !t.includes('\\\\end{document}')) {
                  continue;
                }
                let childHas = false;
                for (const c of el.children) {
                  const ct = c.innerText || '';
                  if (
                    ct.includes('documentclass') &&
                    ct.includes('\\\\end{document}')
                  ) {
                    childHas = true;
                    break;
                  }
                }
                if (!childHas) out.push(t);
              }
              // Sibling <p> join inside the final-latex card first; else page-wide
              // but skip paragraphs that live under Latex template / constants.
              const joinParas = (paras) => {
                let start = -1;
                let end = -1;
                for (let i = 0; i < paras.length; i++) {
                  const t = paras[i].innerText || '';
                  if (start < 0 && t.includes('\\\\documentclass')) start = i;
                  if (start >= 0 && t.includes('\\\\end{document}')) {
                    end = i;
                    break;
                  }
                }
                if (start >= 0 && end >= start) {
                  out.push(
                    paras
                      .slice(start, end + 1)
                      .map((p) => p.innerText || '')
                      .join('\\n')
                  );
                }
              };
              for (const card of cards) {
                if (!cardTitle(card).includes('final latex')) continue;
                joinParas([...card.querySelectorAll('p')]);
              }
              const pageParas = [...document.querySelectorAll('p')].filter((p) => {
                const card = p.closest
                  ? p.closest('.mantine-Card-root, [class*="Card-root"]')
                  : null;
                return !(card && shouldSkipCard(card));
              });
              joinParas(pageParas);
              return out;
            }"""
        )
        press_locked, press_texts, legacy = _split_partyrock_js_hits(js_hits)
        if press_locked:
            # Drop page-wide <code>/<pre> hits. Those can be the Template.
            candidates = press_texts
        else:
            candidates.extend(legacy)
    except Exception:
        pass

    best: str | None = None
    best_score = -1
    for text in candidates:
        normalized = _normalize_scraped_latex(text)
        score = _score_latex_candidate(normalized)
        if score > best_score:
            best_score = score
            best = normalized
    return best if best_score >= 0 else None


def _page_target_id(page) -> str | None:
    try:
        sess = page.context.new_cdp_session(page)
        info = sess.send("Target.getTargetInfo")
        return (info.get("targetInfo") or {}).get("targetId")
    except Exception:
        return None


def _find_page_by_target_id(browser, target_id: str, timeout_s: float = 10.0):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        for ctx in browser.contexts:
            for page in ctx.pages:
                if _page_target_id(page) == target_id:
                    return page
        time.sleep(0.1)
    return None


def main() -> None:
    run_start = time.monotonic()
    parser = argparse.ArgumentParser()
    parser.add_argument("--jd-file", default=None)
    parser.add_argument(
        "--title",
        default="",
        help="Role title included with the description sent to PartyRock",
    )
    parser.add_argument(
        "--company",
        default="",
        help="Company name included with the description sent to PartyRock",
    )
    parser.add_argument(
        "--location",
        default="",
        help="Job location included with the description sent to PartyRock",
    )
    parser.add_argument("--out", default=None)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--cdp-url", default=CDP_URL)
    parser.add_argument(
        "--job-id",
        default=None,
        help="Job id for per-job PartyRock tab registry (resumes/<id>/partyrock_tab.json)",
    )
    parser.add_argument(
        "--keep-open",
        action="store_true",
        help="Leave the PartyRock tab open after success (dashboard closes on Mark as applied)",
    )
    parser.add_argument(
        "--test-mode",
        action="store_true",
        default=None,
        help="Use PartyRock test URL from partyrock.json (Best-Resume-v1)",
    )
    parser.add_argument(
        "--real",
        action="store_true",
        help="Use PartyRock Real app (Best-Resume-v1)",
    )
    parser.add_argument(
        "--print-url",
        action="store_true",
        help="Print resolved PartyRock URL and exit (no browser)",
    )
    args = parser.parse_args()

    if args.real and args.test_mode:
        log("error: pass only one of --test-mode / --real")
        sys.exit(2)
    if args.real:
        test_mode = False
    elif args.test_mode:
        test_mode = True
    else:
        test_mode = test_mode_from_env(default=False)

    url = partyrock_url(test_mode=test_mode)
    mode = partyrock_mode_label(test_mode=test_mode)
    if args.print_url:
        print(url)
        return

    if not args.jd_file or not args.out:
        log("error: --jd-file and --out are required (unless --print-url)")
        sys.exit(2)

    # Windows default locale is cp1252 ("charmap"); JD/latex often contain
    # UTF-8 smart quotes (byte 0x9d in U+201D sequences). Always use UTF-8.
    job_description = Path(args.jd_file).read_text(
        encoding="utf-8", errors="replace"
    )
    partyrock_input = build_partyrock_input(
        job_description,
        args.location,
        company=args.company,
        title=args.title,
    )
    job_id = (args.job_id or "").strip()
    keep_open = bool(args.keep_open)
    out_path = Path(args.out)
    job_dir = out_path.parent
    cdp_http = args.cdp_url.rstrip("/")

    log(f"PartyRock mode={mode} url={url} keep_open={keep_open} job_id={job_id or '-'}")

    target_id: str | None = None
    success = False
    from chrome_ondemand import PARTYROCK, role_begin, role_end

    role_begin(PARTYROCK)
    try:
        cdp_wait_start = time.monotonic()
        if not wait_for_cdp_http(cdp_http, timeout_s=CDP_WAIT_S):
            if sys.platform == "win32":
                from chrome_for_testing import ensure_partyrock_browser_direct

                ensure_partyrock_browser_direct(wait_for_cdp=True, wait_s=CDP_WAIT_S)
        if not wait_for_cdp_http(cdp_http, timeout_s=CDP_WAIT_S):
            log(
                f"error: CDP {cdp_http} did not come up within {CDP_WAIT_S:.0f}s "
                "(Chrome still launching?). Keep-warm should have started it."
            )
            sys.exit(1)
        log(f"CDP ready in {time.monotonic() - cdp_wait_start:.2f}s")
        # Always a fresh PartyRock app tab. Reuse under parallel Generate is
        # unsafe: leftover Pause can pass the "Play started" check while
        # find_latex_code never sees new output (LawPro 2026-09-15: 6+ min
        # "not started yet" while Autodesk/ClickUp fresh tabs succeeded).
        if job_id:
            tab_info = open_job_partyrock_tab(
                job_dir,
                job_id,
                url,
                cdp_http=cdp_http,
                force_new=True,
            )
        else:
            from partyrock_tabs import create_tab

            tab_info = create_tab(url, cdp_http=cdp_http)
        target_id = str(tab_info["id"])
        reused = bool(tab_info.get("reused"))
        log(
            f"{'reusing' if reused else 'opened'} PartyRock tab "
            f"target_id={target_id}"
        )

        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(args.cdp_url)
            page = _find_page_by_target_id(browser, target_id)
            if page is None:
                log(f"error: could not attach to CDP target {target_id}")
                sys.exit(1)
            try:
                ui_wait_start = time.monotonic()
                _load_partyrock_page(
                    page, url, needs_navigate=bool(tab_info.get("needs_navigate"))
                )
                jd_box, play_button = _paste_or_exit(
                    page, partyrock_input, out_path
                )
                log(f"PartyRock UI ready in {time.monotonic() - ui_wait_start:.2f}s")

                # Reused leftover tabs often have the JD box but a stale SPA
                # (Pause leftover / overlay / Play never hydrated). Reload once,
                # then open a brand-new app tab before failing Play lookup.
                if reused_tab_missing_play(page, reused=reused):
                    log(
                        "reused tab missing Play App — reloading PartyRock app URL"
                    )
                    _load_partyrock_page(page, url, needs_navigate=True)
                    jd_box, play_button = _paste_or_exit(
                        page, partyrock_input, out_path
                    )
                    log(
                        f"PartyRock UI ready after reload in "
                        f"{time.monotonic() - ui_wait_start:.2f}s"
                    )
                if reused_tab_missing_play(page, reused=reused):
                    page, fresh = open_fresh_partyrock_tab(
                        job_id=job_id,
                        job_dir=job_dir,
                        url=url,
                        cdp_http=cdp_http,
                        browser=browser,
                        old_target_id=target_id,
                    )
                    if page is None:
                        log(
                            f"error: could not attach to fresh CDP target "
                            f"{fresh.get('id')}"
                        )
                        sys.exit(1)
                    target_id = str(fresh["id"])
                    reused = False
                    jd_box, play_button = _paste_or_exit(
                        page, partyrock_input, out_path
                    )
                    log(
                        f"PartyRock UI ready on fresh tab in "
                        f"{time.monotonic() - ui_wait_start:.2f}s"
                    )
                if play_button is None or _locator_count(play_button) == 0:
                    log("error: could not find the 'Play App' button")
                    sys.exit(1)
                play_button.click(timeout=5000)
                log(
                    f"{PASTE_PLAY_MARKER} pasted JD and clicked Play App "
                    f"(click_to_play={time.monotonic() - run_start:.2f}s)"
                )
                log(
                    "submitted JD — Play running, waiting "
                    "for PartyRock to generate the resume..."
                )
                poll_start = time.monotonic()

                # Fail fast instead of silently polling the full timeout: a real
                # run flips the button to "Pause" and the JD box's placeholder
                # disappears within a few seconds. If neither happens shortly
                # after clicking, the click didn't actually start anything -
                # observed live: this state is indistinguishable from a normal
                # in-progress run by find_latex_code() alone, since both show
                # zero LaTeX output early on, so it has to be checked separately.
                # Retry once after clearing Whiskers/cookie overlays — Play App
                # often has empty visible text (aria-label only) and overlays
                # swallow the first click.
                started = False
                for attempt in range(2):
                    page.wait_for_timeout(EARLY_CHECK_DELAY_S * 1000)
                    signin_wall = (
                        page.locator("text=Sign in to join the party").count() > 0
                    )
                    if signin_wall:
                        log(
                            "error: PartyRock showed a sign-in wall — OpenClaw CfT "
                            "session expired/logged out. Re-auth with "
                            "./open_partyrock.sh (Chrome-for-Testing + "
                            "~/.openclaw/browser/openclaw/user-data :18800), then retry. "
                            "Do not use a generic IDE/browser tool — cookies won't match."
                        )
                        page.screenshot(
                            path=str(out_path.with_suffix(".signin_wall.png"))
                        )
                        sys.exit(1)
                    if pause_app_started(page):
                        started = True
                        break
                    if attempt == 0:
                        log(
                            "Play App did not start — dismissing overlays and "
                            "retrying click once…"
                        )
                        dismiss_partyrock_overlays(page)
                        ensure_desktop_viewport(page)
                        play_button = play_app_control(page)
                        if play_button is None or _locator_count(play_button) == 0:
                            break
                        play_button.click(timeout=5000)
                if not started:
                    log(
                        f"error: clicked 'Play App' but it never started running "
                        f"(no Pause control after {EARLY_CHECK_DELAY_S}s×2) - "
                        "not a normal wait, something rejected the run silently "
                        "(Whiskers overlay / cookie banner / UI change)"
                    )
                    page.screenshot(path=str(out_path.with_suffix(".not_started.png")))
                    sys.exit(1)

                deadline = time.time() + args.timeout
                prev_len = -1
                stable_count = 0
                latex_text = None
                poll_num = 0
                while time.time() < deadline:
                    time.sleep(POLL_INTERVAL_S)
                    poll_num += 1
                    latex_text = find_latex_code(page)
                    length = len(latex_text) if latex_text else 0
                    if length and length == prev_len:
                        stable_count += 1
                    else:
                        stable_count = 0
                    prev_len = length
                    if poll_num % 3 == 0 or stable_count:
                        state = "not started yet" if not length else f"{length} chars, stable_count={stable_count}"
                        log(f"poll {poll_num} ({time.monotonic() - poll_start:.0f}s elapsed): {state}")
                    if stable_count >= STABLE_POLLS_REQUIRED and latex_text and "\\end{document}" in latex_text:
                        break
                else:
                    log(f"error: timed out after {args.timeout}s waiting for PartyRock to finish")
                    page.screenshot(path=str(out_path.with_suffix(".timeout.png")))
                    sys.exit(1)

                if not latex_text or "\\end{document}" not in latex_text:
                    log("error: PartyRock finished but the output doesn't look like complete LaTeX")
                    sys.exit(1)

                cleaned = fix_known_latex_bugs(strip_line_numbers(latex_text))
                original = write_partyrock_latex(out_path, cleaned)
                log(
                    f"wrote tailored resume -> {args.out} "
                    f"(+ {original.name}; total {time.monotonic() - run_start:.0f}s)"
                )
                success = True

                if keep_open and target_id:
                    title = ""
                    try:
                        title = page.title() or ""
                    except Exception:
                        pass
                    meta_job = job_id or out_path.parent.name
                    write_tab_meta(
                        job_dir,
                        job_id=meta_job,
                        target_id=target_id,
                        url=url,
                        title=title,
                        in_use=False,
                    )
                    log(
                        f"keeping PartyRock tab open (target_id={target_id}); "
                        "dashboard closes it on Mark as applied"
                    )
            finally:
                # PR2-001: do NOT call browser.close() on a CDP-attached browser.
                # connect_over_cdp + close() clears contexts and can drop / blank
                # PartyRock tabs (including keep_open / other jobs' tabs). Leaving
                # the sync_playwright() context tears down the driver connection
                # without issuing Browser.close / context teardown on Chrome.
                pass
    finally:
        if target_id and not (success and keep_open):
            try:
                if job_id:
                    closed = close_job_partyrock_tab(job_id, job_dir, cdp_http=cdp_http)
                    log(
                        f"PartyRock tab cleanup target_id={target_id} "
                        f"reason={closed.get('reason')}"
                    )
                else:
                    close_tab(target_id, cdp_http=cdp_http)
                    log(f"closed PartyRock tab target_id={target_id} (run not kept open)")
            except Exception as e:
                log(f"warn: failed to close PartyRock tab {target_id}: {e}")
            if not job_id:
                clear_tab_meta(job_dir)
        role_end(PARTYROCK, close=not (success and keep_open))


if __name__ == "__main__":
    main()
