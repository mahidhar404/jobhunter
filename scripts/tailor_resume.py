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

# Historical Ultron copy. Best Resume v1 (2026-11-19, Exelixis) changed the
# widget to "Paste the full job description here." Exact "complete" missed
# the box, so paste/Play/extraction never started.
JD_PLACEHOLDER = "Paste the complete job description here"
JD_PLACEHOLDER_NEEDLE = "job description here"
JD_PLACEHOLDER_RE = re.compile(
    r"paste\s+the\s+(?:complete|full)\s+job\s+description\s+here\.?",
    re.I,
)
CDP_URL = "http://127.0.0.1:18800"
POLL_INTERVAL_S = 4
STABLE_POLLS_REQUIRED = 3
EARLY_CHECK_DELAY_S = 15
# Best Resume v1 sometimes finishes Play with a FIT review in Press and no
# resume widget. Reload and re-Play this many times before calling it a
# product miss (the app returned only FIT for this JD).
FIT_PLAY_ATTEMPTS = 3
_FIT_REVIEW_RE = re.compile(
    r"\bFIT\s*:\s*(?:LOW|MEDIUM|HIGH|MID)\b|no\s+RESUME\s+section",
    re.I,
)
WIDGET_ERROR_RETRIES = 2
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
    """Clear visible AWS cookie/error banners and an open Whiskers chat.

    Hidden zero-size ``Dismiss error message modal`` / cookie buttons are
    always in the DOM and are not a blocker. Only elements with a real box
    get a click. An open Whiskers panel ("Hello. I'm Whiskers.") covers Play
    and Pause never appears.
    """
    try:
        page.evaluate(
            """() => {
              const visible = (el) => {
                const r = el.getBoundingClientRect();
                return r.width >= 8 && r.height >= 8;
              };
              const clicked = [];
              for (const b of document.querySelectorAll('button, [role="button"]')) {
                if (!visible(b)) continue;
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
        whiskers = page.locator("text=Hello. I'm Whiskers")
        open_chat = False
        if whiskers.count() > 0:
            try:
                open_chat = bool(whiskers.first.is_visible())
            except Exception:
                open_chat = False
        if open_chat:
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            close_chat = page.locator(
                "button[aria-label='Close chat'], "
                "button[aria-label='Close Catbot'], "
                "button[aria-label='Close Whiskers']"
            )
            if close_chat.count() > 0:
                try:
                    if close_chat.first.is_visible():
                        close_chat.first.click(timeout=2000)
                except Exception:
                    pass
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


_RUN_SNAPSHOT_JS = """() => {
  const boxOf = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {
      aria: (el.getAttribute('aria-label') || '').trim().slice(0, 40),
      text: (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 24),
      w: Math.round(r.width),
      h: Math.round(r.height),
    };
  };
  const visibleBox = (b) => !!(b && b.w >= 8 && b.h >= 8);
  const buttons = [...document.querySelectorAll('button, [role="button"]')];
  const named = buttons.map(boxOf);
  const play = named.find((b) => {
    const name = (b && (b.aria || b.text)) || '';
    return visibleBox(b) && /play(\\s*app)?/i.test(name) && !/pause/i.test(name);
  }) || null;
  const pause = named.some((b) => {
    const name = (b && (b.aria || b.text)) || '';
    return visibleBox(b) && /pause/i.test(name);
  });
  let overlay = null;
  for (const el of document.querySelectorAll('button, [role="button"]')) {
    const aria = el.getAttribute('aria-label') || '';
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) continue;
    if (/^Close (chat|Catbot|Whiskers)/i.test(aria)) { overlay = 'whiskers'; break; }
  }
  if (!overlay) {
    for (const el of document.querySelectorAll('div, section, aside, p')) {
      const t = (el.innerText || '').trim();
      if (!/^hello\\.\\s*i['’]m whiskers/i.test(t.slice(0, 48))) continue;
      const r = el.getBoundingClientRect();
      if (r.width >= 40 && r.height >= 40) { overlay = 'whiskers'; break; }
    }
  }
  if (!overlay) {
    for (const el of document.querySelectorAll('[role="dialog"], [role="alertdialog"]')) {
      const r = el.getBoundingClientRect();
      if (r.width < 40 || r.height < 40) continue;
      const t = (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 160);
      if (!t || /accept all cookies/i.test(t)) continue;
      overlay = t;
      break;
    }
  }
  if (!overlay) {
    for (const el of document.querySelectorAll('button')) {
      const aria = el.getAttribute('aria-label') || '';
      if (aria !== 'Accept all cookies') continue;
      const r = el.getBoundingClientRect();
      if (r.width >= 8 && r.height >= 8) { overlay = 'cookie'; break; }
    }
  }
  const cardTitle = (card) => {
    const el = card.querySelector('[data-testid="card-title"]')
      || card.querySelector('h1,h2,h3,h4,h5');
    return ((el && (el.innerText || el.textContent)) || '').trim();
  };
  let pressHead = '';
  let pressChars = 0;
  let pressNotReady = false;
  let pressHasDoc = false;
  let thinking = '';
  const widgets = [];
  const fitRe = /\\bFIT\\s*:\\s*(?:LOW|MEDIUM|HIGH|MID)\\b/i;
  for (const card of document.querySelectorAll('[data-testid="widget-card"], .mantine-Card-root')) {
    const title = cardTitle(card);
    const content = card.querySelector('[data-testid="widget-content"]');
    const md = card.querySelector('[data-testid="markdown"]');
    const text = ((md && md.innerText) || (content && content.innerText) || card.innerText || '').trim();
    let kind = 'other';
    if (/^template$/i.test(title) || /latex template/i.test(title)) kind = 'template';
    else if (fitRe.test(text) && !text.includes('\\\\begin{document}')) kind = 'fit';
    else if (text.includes('documentclass') && text.includes('\\\\end{document}')) kind = 'latex';
    if (title) widgets.push({title: title.slice(0, 32), kind, chars: text.length});
    if (/^press$/i.test(title)) {
      pressNotReady = !!(content && content.querySelector('[data-testid="widget-not-ready"]'));
      pressChars = text.length;
      pressHead = text.replace(/\\s+/g, ' ').slice(0, 220);
      pressHasDoc = text.includes('documentclass') && text.includes('\\\\end{document}')
        && text.includes('\\\\begin{document}');
    }
    if (/craftsman/i.test(title)) {
      const t = text.replace(/\\s+/g, ' ');
      if (/thinking/i.test(t)) thinking = /complete/i.test(t) ? 'complete' : 'running';
    }
  }
  const signin = /sign in to join the party/i.test(document.body.innerText || '');
  const widgetErrors = [];
  const pushErr = (title, text) => {
    const t = (text || '').trim().replace(/\\s+/g, ' ').slice(0, 160);
    if (!t || widgetErrors.length >= 4) return;
    if (widgetErrors.some((e) => e.text === t)) return;
    if (/accept all cookies/i.test(t)) return;
    widgetErrors.push({title: (title || 'widget').slice(0, 40), text: t});
  };
  const errRe = /something went wrong|couldn.?t (run|generate)|failed to (run|generate|load)|widget (error|failed)|an error occurred|try again/i;
  for (const card of document.querySelectorAll('[data-testid="widget-card"], .mantine-Card-root')) {
    const title = cardTitle(card);
    const flagged = (card.getAttribute('data-state') || '') + ' ' + (card.getAttribute('data-status') || '');
    if (/error|failed/i.test(flagged)) pushErr(title, flagged.trim());
    for (const el of card.querySelectorAll(
      '[data-testid*="error" i], [role="alert"], [class*="Alert"], [class*="error-chip"], [aria-label*="error" i], [aria-label*="failed" i]'
    )) {
      const r = el.getBoundingClientRect();
      if (r.width < 8 || r.height < 8) continue;
      const label = (el.getAttribute('aria-label') || '').trim();
      const text = (el.innerText || '').trim().replace(/\\s+/g, ' ');
      pushErr(title, text || label);
    }
    for (const el of card.querySelectorAll('p, span, div')) {
      const text = (el.innerText || '').trim().replace(/\\s+/g, ' ');
      if (text.length < 8 || text.length > 220 || !errRe.test(text)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 8 || r.height < 8) continue;
      pushErr(title, text);
      break;
    }
  }
  return {
    play, pause, overlay, pressHead, pressChars, pressNotReady, pressHasDoc,
    thinking, signin, widgetErrors, widgets,
  };
}"""


def snapshot_partyrock_run(page) -> dict:
    """Play/Pause, visible overlay, and a short Press preview. No JD body."""
    try:
        raw = page.evaluate(_RUN_SNAPSHOT_JS)
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def play_attempt_state(before: dict | None, after: dict | None) -> str:
    """Classify a post-click sample against the pre-click baseline.

    ``running`` — visible Pause, or Craftsman still thinking.
    ``widget_error`` — a visible widget banner/chip failed and Play is idle.
    A FIT note in Press is not a widget error.
    ``finished`` — Press text changed (run returned to Play). A fast Best
    Resume run can finish before a single 15s Pause sample.
    ``blocked`` — visible Whiskers / cookie / dialog.
    ``idle`` — Play never flipped and Press is unchanged (including a stale
    FIT rejection left from the previous attempt).
    """
    before = before or {}
    after = after or {}
    if after.get("signin"):
        return "signin"
    if after.get("pause") or after.get("thinking") == "running":
        return "running"
    if after.get("widgetErrors"):
        return "widget_error"
    if after.get("overlay"):
        return "blocked"
    before_head = str(before.get("pressHead") or "")
    after_head = str(after.get("pressHead") or "")
    after_chars = int(after.get("pressChars") or 0)
    changed = (
        bool(after_head)
        and after_head != before_head
        and after_chars >= 40
        and not after.get("pressNotReady")
    )
    if changed:
        return "finished"
    return "idle"


def output_is_fit_review(text: str | None) -> bool:
    """True for a Best-Resume FIT/match note, not a filled LaTeX resume.

    Press on Best-Resume-v1 can finish with ``FIT: LOW`` / "no RESUME section"
    while Template still holds the skeleton. That note is not the resume.
    A real resume that merely mentions FIT inside a section is left alone.
    """
    raw = text or ""
    if not _FIT_REVIEW_RE.search(raw):
        return False
    if (
        "\\documentclass" in raw
        and "\\begin{document}" in raw
        and "\\end{document}" in raw
        and "\\section" in raw
    ):
        return False
    return True


def is_latex_resume(text: str | None) -> bool:
    """True when text is a scored LaTeX resume, not a FIT review or template."""
    if not text or output_is_fit_review(text):
        return False
    return _score_latex_candidate(text) > 0


def press_output_is_resume(snap: dict | None) -> bool:
    """True when the Press card holds a LaTeX document, not a fit note."""
    snap = snap or {}
    head = str(snap.get("pressHead") or "")
    if output_is_fit_review(head):
        return False
    if snap.get("pressHasDoc"):
        return True
    return "documentclass" in head and "\\end{document}" in head


_WAITING_UPSTREAM_RE = re.compile(r"waiting on|thinking", re.I)


def press_waiting_upstream(snap: dict | None) -> bool:
    """True when Press is waiting on Reviewer/Craftsman, not a finished result.

    Best-Resume-v1 keeps the header control as aria-label Pause and puts
    "Waiting on Reviewer to generate first…" in Press while those widgets
    stream. That is a running generate (Exelixis 2026-11-20, ~7 min).
    """
    snap = snap or {}
    return bool(_WAITING_UPSTREAM_RE.search(str(snap.get("pressHead") or "")))


def poll_non_latex_is_terminal(snap: dict | None) -> bool:
    """True when Press finished with something other than a resume.

    Pause, ``thinking=running``, or a waiting-on-Reviewer head keep the poll
    open. A FIT note with Play idle is terminal and must not sit out the
    full timeout. Widget errors are a separate recovery path.
    """
    snap = snap or {}
    if snap.get("pause") or snap.get("thinking") == "running":
        return False
    if press_waiting_upstream(snap):
        return False
    if (
        snap.get("pressNotReady")
        or snap.get("overlay")
        or snap.get("signin")
        or snap.get("widgetErrors")
    ):
        return False
    if int(snap.get("pressChars") or 0) < 40:
        return False
    return not press_output_is_resume(snap)


def empty_latex_poll_label(snap: dict | None) -> str:
    """Log label when Press has no LaTeX yet. Running is not 'not started'."""
    snap = snap or {}
    if (
        snap.get("pause")
        or snap.get("thinking") == "running"
        or press_waiting_upstream(snap)
    ):
        return "Play running, LaTeX not in Press yet"
    return "no LaTeX in Press yet"


def format_widget_errors(snap: dict | None) -> str:
    """Short widget-error text for logs. Empty when none are visible."""
    snap = snap or {}
    parts: list[str] = []
    for row in snap.get("widgetErrors") or []:
        if isinstance(row, dict):
            title = str(row.get("title") or "widget")
            text = str(row.get("text") or "").replace("\n", " ")[:140]
            if text:
                parts.append(f"{title}: {text}")
        elif row:
            parts.append(str(row).replace("\n", " ")[:140])
        if len(parts) >= 3:
            break
    return " | ".join(parts)


def format_run_snap(snap: dict | None) -> str:
    """One log line. Press preview only — never the JD or Constants."""
    snap = snap or {}
    play = snap.get("play") or {}
    if not isinstance(play, dict):
        play = {}
    label = play.get("aria") or play.get("text") or "missing"
    head = str(snap.get("pressHead") or "").replace("\n", " ")[:180]
    errs = format_widget_errors(snap)
    err_bit = f" widget_error={errs!r}" if errs else ""
    widget_bits = []
    for row in snap.get("widgets") or []:
        if not isinstance(row, dict):
            continue
        widget_bits.append(f"{row.get('title')}:{row.get('kind')}")
        if len(widget_bits) >= 8:
            break
    widget_bit = f" widgets={','.join(widget_bits)}" if widget_bits else ""
    fit_bit = " fit=yes" if output_is_fit_review(head) else ""
    return (
        f"overlay={snap.get('overlay') or 'none'} "
        f"pause={bool(snap.get('pause'))} "
        f"play={label} {play.get('w')}x{play.get('h')} "
        f"thinking={snap.get('thinking') or '-'} "
        f"press_chars={snap.get('pressChars')} "
        f"press={head!r}{fit_bit}{widget_bit}{err_bit}"
    )


def click_play_app(page, button) -> bool:
    """Click the visible Play control. Fall back to a DOM click on the largest one."""
    dismiss_partyrock_overlays(page)
    try:
        if button is not None and _locator_count(button) > 0:
            try:
                button.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass
            button.click(timeout=5000)
            return True
    except Exception as e:
        log(f"warn: Play locator click failed ({type(e).__name__}); trying DOM click")
    try:
        return bool(
            page.evaluate(
                """() => {
                  let best = null;
                  let bestArea = 0;
                  for (const el of document.querySelectorAll('button, [role="button"]')) {
                    const aria = (el.getAttribute('aria-label') || '').trim();
                    const text = (el.innerText || '').trim();
                    const name = aria || text;
                    if (!name || /pause/i.test(name)) continue;
                    if (!/play(\\s*app)?/i.test(name)) continue;
                    const r = el.getBoundingClientRect();
                    if (r.width < 8 || r.height < 8) continue;
                    const area = r.width * r.height;
                    if (area > bestArea) { best = el; bestArea = area; }
                  }
                  if (!best) return false;
                  best.click();
                  return true;
                }"""
            )
        )
    except Exception:
        return False


def confirm_play_started(
    page,
    baseline: dict | None,
    *,
    retry_click,
    polls_per_attempt: int | None = None,
    poll_ms: int = 1000,
) -> dict:
    """Poll until Play is running or Press changed. One overlay-dismiss retry.

    A single sample at 15s misses a Best Resume run that already returned
    from Pause to Play (Press filled, Craftsman "Thinking complete").
    """
    polls = EARLY_CHECK_DELAY_S if polls_per_attempt is None else int(polls_per_attempt)
    last = baseline or {}
    for attempt in range(2):
        for _ in range(max(1, polls)):
            try:
                page.wait_for_timeout(poll_ms)
            except Exception:
                time.sleep(max(poll_ms, 0) / 1000.0)
            last = snapshot_partyrock_run(page)
            state = play_attempt_state(baseline, last)
            if state == "signin":
                return {"ok": False, "state": "signin", "snap": last}
            if state == "widget_error":
                return {"ok": False, "state": "widget_error", "snap": last}
            if state == "blocked":
                dismiss_partyrock_overlays(page)
                continue
            if state in ("running", "finished"):
                return {"ok": True, "state": state, "snap": last}
        if attempt == 0:
            log(
                "Play stayed idle — dismissing overlays and retrying click once…"
            )
            dismiss_partyrock_overlays(page)
            ensure_desktop_viewport(page)
            try:
                clicked = bool(retry_click())
            except Exception:
                clicked = False
            if not clicked:
                break
    return {"ok": False, "state": "idle", "snap": last}


def _failure_screenshot(page, path: Path) -> None:
    """Best-effort shot. Do not spend 30s on font loading after the run failed."""
    try:
        page.screenshot(path=str(path), timeout=8000)
    except Exception as e:
        log(f"warn: failure screenshot skipped: {type(e).__name__}")


def jd_placeholder_matches(text: str) -> bool:
    """True for current and previous PartyRock JD-box copy."""
    return bool(JD_PLACEHOLDER_RE.search(text or ""))


def _mark_jd_input_field(page) -> bool:
    """Tag the JD Input widget's editable control when placeholder copy drifts.

    get_by_placeholder("job description here") covers "complete" and "full".
    This marks a textarea / textbox inside the card titled JD Input so a
    later wording change still reaches paste and LaTeX extraction.
    """
    try:
        return bool(
            page.evaluate(
                """() => {
                  const re = /job\\s+description/i;
                  const titleOf = (card) => {
                    const el = card.querySelector('[data-testid="card-title"]')
                      || card.querySelector('h1,h2,h3,h4,h5');
                    return ((el && (el.innerText || el.textContent)) || '').trim();
                  };
                  const mark = (el) => {
                    if (!el) return false;
                    el.setAttribute('data-jh-jd-box', '1');
                    return true;
                  };
                  const fields = document.querySelectorAll(
                    'textarea, input, [contenteditable="true"], [contenteditable=""], [role="textbox"]'
                  );
                  for (const el of fields) {
                    const ph = el.getAttribute('placeholder')
                      || el.getAttribute('aria-placeholder')
                      || el.getAttribute('data-placeholder')
                      || '';
                    const aria = el.getAttribute('aria-label') || '';
                    if (re.test(ph) || re.test(aria)) return mark(el);
                  }
                  for (const card of document.querySelectorAll('[data-testid="widget-card"], .mantine-Card-root')) {
                    if (!/^JD Input\\b/i.test(titleOf(card))) continue;
                    const field = card.querySelector(
                      'textarea, input:not([type="hidden"]), [contenteditable="true"], [contenteditable=""], [role="textbox"]'
                    );
                    if (field) return mark(field);
                  }
                  return false;
                }"""
            )
        )
    except Exception:
        return False


def _placeholder_hints(page) -> str:
    """UI placeholder strings only — for the missing-box error, not JD text."""
    try:
        vals = page.evaluate(
            """() => {
              const out = [];
              for (const el of document.querySelectorAll('textarea, input, [role="textbox"]')) {
                const p = el.getAttribute('placeholder') || el.getAttribute('aria-placeholder') || '';
                if (p) out.push(p.slice(0, 80));
              }
              return out.slice(0, 6);
            }"""
        )
    except Exception:
        return ""
    if not isinstance(vals, list):
        return ""
    return "; ".join(str(v) for v in vals if v)


def find_jd_box(page):
    """Locate the JD field across placeholder copy changes.

    2026-11-19 Best Resume v1 shows "Paste the full job description here."
    Older Ultron used "Paste the complete job description here". Either
    must paste. If the phrase drifts again, use the JD Input card's
    textbox so generate does not exit before extraction.
    """
    box = page.get_by_placeholder(JD_PLACEHOLDER_NEEDLE)
    if _locator_count(box) > 0:
        return box
    if _mark_jd_input_field(page):
        marked = page.locator("[data-jh-jd-box='1']")
        if _locator_count(marked) > 0:
            return marked
    return page.get_by_placeholder(JD_PLACEHOLDER_NEEDLE)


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
    # PartyRock emits \[ -10pt] (one backslash) or \\[-10pt] after the
    # company line. One backslash is the \[ display-math command, so
    # tectonic halts with "Missing $ inserted" (Exelixis 2026-11-19).
    # Drop either form. A plain \\ on the role/date line is kept below.
    trail_break_re = re.compile(r"\\{1,2}(?:\[[^\]]*\])?\s*$")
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
        and not jd_placeholder_matches(lowered)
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
    # Clear first so a repeat Generate of the same JD still dirties Press.
    try:
        jd_box.fill("")
    except Exception:
        pass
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
            hints = _placeholder_hints(page)
            extra = f" (placeholders seen: {hints})" if hints else ""
            log(
                "error: could not find the job description textbox on the page"
                + extra
            )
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
    raw = text or ""
    # Check the raw blob first. Normalize drops a leading "FIT: LOW" line
    # and would otherwise score the quoted skeleton as a resume.
    if output_is_fit_review(raw):
        return -1
    text = _normalize_scraped_latex(raw)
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
              const isFitNote = (t) =>
                /\\bFIT\\s*:\\s*(?:LOW|MEDIUM|HIGH|MID)\\b/i.test(t || '')
                && !String(t || '').includes('\\\\begin{document}');
              const isFinalCard = (card) => {
                const title = cardTitle(card);
                if (!title) return false;
                if (
                  title === 'template'
                  || title.includes('latex template')
                  || title === 'constants'
                  || title === 'reviewer'
                  || title === 'craftsman'
                  || title.includes('ats score')
                ) return false;
                if (title === 'press' || title.includes('final latex')) return true;
                return title.includes('resume') && !title.includes('review');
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
                !isFitNote(t) &&
                t.includes('documentclass') &&
                t.includes('\\\\begin{document}') &&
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
            # Also drop a FIT/match note that landed in Press or Reviewer.
            candidates = [t for t in press_texts if not output_is_fit_review(t)]
        else:
            candidates.extend(t for t in legacy if not output_is_fit_review(t))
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
                widget_budget = WIDGET_ERROR_RETRIES
                fit_budget = FIT_PLAY_ATTEMPTS - 1
                latex_text = None

                def _retry_play_click() -> bool:
                    btn = play_app_control(page)
                    if btn is None or _locator_count(btn) == 0:
                        return False
                    return click_play_app(page, btn)

                def _recover_widget_error(snap: dict) -> bool:
                    """Dismiss, reload or open a fresh tab, re-paste, leave Play ready."""
                    nonlocal page, target_id, play_button, widget_budget
                    detail = format_widget_errors(snap) or format_run_snap(snap)
                    if widget_budget <= 0:
                        log(f"error: PartyRock widget error after retries. {detail}")
                        _failure_screenshot(
                            page, out_path.with_suffix(".widget_error.png")
                        )
                        return False
                    widget_budget -= 1
                    fresh_tab = widget_budget == 0
                    log(
                        "widget error — "
                        + (
                            "opening a fresh PartyRock tab"
                            if fresh_tab
                            else "reloading PartyRock app"
                        )
                        + f", re-pasting JD, re-clicking Play. {detail}"
                    )
                    dismiss_partyrock_overlays(page)
                    if fresh_tab:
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
                                "error: could not attach to fresh CDP target "
                                f"{(fresh or {}).get('id')}"
                            )
                            return False
                        target_id = str(fresh["id"])
                    else:
                        _load_partyrock_page(page, url, needs_navigate=True)
                    _jd, play_button = _paste_or_exit(
                        page, partyrock_input, out_path
                    )
                    return True

                def _retry_fit_review(snap: dict) -> bool:
                    """Reload and re-Play when Press finished as a FIT note.

                    Returns False when the app has only returned FIT and the
                    retry budget is spent (caller exits). Returns True after
                    a reload so the outer loop clicks Play again.
                    """
                    nonlocal play_button, fit_budget
                    head = str((snap or {}).get("pressHead") or "")
                    if not output_is_fit_review(head):
                        return False
                    if fit_budget <= 0:
                        log(
                            "error: PartyRock app returned only a FIT review for "
                            f"this JD, not a LaTeX resume, after {FIT_PLAY_ATTEMPTS} "
                            f"plays. {format_run_snap(snap)}"
                        )
                        _failure_screenshot(
                            page, out_path.with_suffix(".fit_review.png")
                        )
                        return False
                    fit_budget -= 1
                    log(
                        "Press returned a FIT review, not resume LaTeX — "
                        "reloading Best-Resume-v1 and re-playing. "
                        f"{format_run_snap(snap)}"
                    )
                    dismiss_partyrock_overlays(page)
                    _load_partyrock_page(page, url, needs_navigate=True)
                    _jd, play_button = _paste_or_exit(
                        page, partyrock_input, out_path
                    )
                    return True

                while True:
                    if play_button is None or _locator_count(play_button) == 0:
                        log("error: could not find the 'Play App' button")
                        sys.exit(1)
                    dismiss_partyrock_overlays(page)
                    baseline = snapshot_partyrock_run(page)
                    if baseline.get("widgetErrors"):
                        if not _recover_widget_error(baseline):
                            sys.exit(1)
                        continue

                    if not click_play_app(page, play_button):
                        log("error: could not click the Play control")
                        _failure_screenshot(
                            page, out_path.with_suffix(".not_started.png")
                        )
                        sys.exit(1)
                    log(
                        f"{PASTE_PLAY_MARKER} pasted JD and clicked Play App "
                        f"(click_to_play={time.monotonic() - run_start:.2f}s)"
                    )
                    log(
                        "submitted JD — Play running, waiting "
                        "for PartyRock to generate the resume..."
                    )
                    poll_start = time.monotonic()

                    # Sample every second. A Best Resume run can finish and
                    # flip back to Play before a single 15s Pause check.
                    # Stale Press text does not count. Visible Whiskers/cookie
                    # dialogs are dismissed once. A widget error banner is not
                    # the same as "no Pause" — reload and re-click, bounded.
                    outcome = confirm_play_started(
                        page, baseline, retry_click=_retry_play_click
                    )
                    snap = outcome.get("snap") or {}
                    if outcome.get("state") == "widget_error" or (
                        snap.get("widgetErrors") and not outcome.get("ok")
                    ):
                        if not _recover_widget_error(snap):
                            sys.exit(1)
                        continue
                    if outcome.get("state") == "signin" or snap.get("signin"):
                        log(
                            "error: PartyRock showed a sign-in wall — OpenClaw CfT "
                            "session expired/logged out. Re-auth with "
                            "./open_partyrock.sh (Chrome-for-Testing + "
                            "~/.openclaw/browser/openclaw/user-data :18800), then retry. "
                            "Do not use a generic IDE/browser tool — cookies won't match."
                        )
                        _failure_screenshot(
                            page, out_path.with_suffix(".signin_wall.png")
                        )
                        sys.exit(1)
                    if not outcome.get("ok"):
                        log(
                            "error: clicked Play but it never entered running and "
                            "Press did not change. "
                            f"{format_run_snap(snap)}"
                        )
                        _failure_screenshot(
                            page, out_path.with_suffix(".not_started.png")
                        )
                        sys.exit(1)
                    if outcome.get("state") == "finished" and not press_output_is_resume(snap):
                        if output_is_fit_review(str(snap.get("pressHead") or "")):
                            if not _retry_fit_review(snap):
                                sys.exit(1)
                            continue
                        log(
                            "error: PartyRock finished but Press is not a LaTeX resume. "
                            f"{format_run_snap(snap)}"
                        )
                        _failure_screenshot(
                            page, out_path.with_suffix(".not_started.png")
                        )
                        sys.exit(1)

                    deadline = time.time() + args.timeout
                    prev_len = -1
                    stable_count = 0
                    non_latex_stable = 0
                    latex_text = None
                    poll_num = 0
                    saw_widget = None
                    saw_fit = None
                    while time.time() < deadline:
                        time.sleep(POLL_INTERVAL_S)
                        poll_num += 1
                        snap = snapshot_partyrock_run(page)
                        if (
                            snap.get("widgetErrors")
                            and not snap.get("pause")
                            and snap.get("thinking") != "running"
                        ):
                            saw_widget = snap
                            break
                        # Fit note in Press with Play idle is terminal. A widget
                        # error is handled above and is not this path.
                        # Waiting-on-Reviewer / Pause stay in the long poll.
                        if poll_non_latex_is_terminal(snap):
                            non_latex_stable += 1
                        else:
                            non_latex_stable = 0
                        if non_latex_stable >= 2:
                            if output_is_fit_review(str(snap.get("pressHead") or "")):
                                saw_fit = snap
                                break
                            log(
                                "error: PartyRock finished but Press is not a LaTeX resume. "
                                f"{format_run_snap(snap)}"
                            )
                            _failure_screenshot(
                                page, out_path.with_suffix(".not_started.png")
                            )
                            sys.exit(1)
                        latex_text = find_latex_code(page)
                        length = len(latex_text) if latex_text else 0
                        if length and length == prev_len:
                            stable_count += 1
                        else:
                            stable_count = 0
                        prev_len = length
                        if poll_num % 3 == 0 or stable_count:
                            if length:
                                state = f"{length} chars, stable_count={stable_count}"
                            else:
                                state = empty_latex_poll_label(snap)
                            log(
                                f"poll {poll_num} "
                                f"({time.monotonic() - poll_start:.0f}s elapsed): {state}"
                            )
                        if (
                            stable_count >= STABLE_POLLS_REQUIRED
                            and latex_text
                            and "\\end{document}" in latex_text
                        ):
                            break
                    else:
                        log(
                            f"error: timed out after {args.timeout}s "
                            "waiting for PartyRock to finish"
                        )
                        _failure_screenshot(
                            page, out_path.with_suffix(".timeout.png")
                        )
                        sys.exit(1)
                    if saw_widget:
                        if not _recover_widget_error(saw_widget):
                            sys.exit(1)
                        continue
                    if saw_fit:
                        if not _retry_fit_review(saw_fit):
                            sys.exit(1)
                        continue
                    break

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
