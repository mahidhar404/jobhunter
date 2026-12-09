#!/usr/bin/env python3
"""One-shot patch: Open employer mix hover popover on Open queue chip."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
INDEX = ROOT / "dashboard/static/index.html"
APP = ROOT / "dashboard/static/app.js"


OLD_PANEL_CSS = """  #open-employer-panel {
    display: none;
    flex-shrink: 0;
    padding: 6px 14px 8px;
    border-bottom: 1px solid var(--border);
    background: var(--panel);
    font-size: 11px;
  }
  #open-employer-panel.visible { display: block; }"""

NEW_PANEL_CSS = """  #mission-stats .mstat.open.open-employer-anchor {
    position: relative;
  }
  .open-employer-popover {
    display: none;
    position: absolute;
    top: calc(100% + 6px);
    left: 50%;
    transform: translateX(-50%);
    z-index: 80;
    width: max-content;
    max-width: min(320px, 92vw);
    padding: 8px 10px;
    border: 1px solid var(--border);
    background: var(--bg-elev);
    box-shadow: 0 12px 32px #000a;
    border-radius: var(--radius-md);
    font-size: 11px;
    text-align: left;
    pointer-events: auto;
  }
  .mstat.open.open-employer-anchor::after {
    content: "";
    display: none;
    position: absolute;
    left: 0;
    right: 0;
    top: 100%;
    height: 8px;
    z-index: 79;
  }
  .mstat.open.open-employer-anchor.open-employer-show::after,
  .mstat.open.open-employer-anchor:focus-within::after {
    display: block;
  }
  .mstat.open.open-employer-anchor.open-employer-show .open-employer-popover,
  .mstat.open.open-employer-anchor:focus-within .open-employer-popover {
    display: block;
  }
  .open-employer-head {
    color: var(--text-dim);
    margin-bottom: 4px;
    white-space: nowrap;
  }"""

OLD_GLOBAL_PANEL = """<div id="open-employer-panel" class="guest-hide" aria-label="Open queue employer concentration">
  <div id="open-employer-alert" class="open-employer-alert" role="alert" hidden></div>
  <details class="open-employer-details" id="open-employer-details">
    <summary>Open employer mix — <span id="open-employer-summary">loading…</span></summary>
    <ul class="open-employer-top" id="open-employer-top"></ul>
  </details>
</div>
"""

OLD_OPEN_MSTAT = (
    '<div class="mstat open" data-queue="open" title="Open / discovered">'
    '<span class="n" id="stat-open">—</span><span class="l">Open</span></div>'
)

NEW_OPEN_MSTAT = """<div class="mstat open open-employer-anchor" data-queue="open" title="Open / discovered" tabindex="0" aria-describedby="open-employer-popover">
        <span class="n" id="stat-open">—</span><span class="l">Open</span>
        <div id="open-employer-popover" class="open-employer-popover guest-hide" role="tooltip" aria-label="Open queue employer concentration">
          <div id="open-employer-alert" class="open-employer-alert" role="alert" hidden></div>
          <div class="open-employer-head">Open employer mix — <span id="open-employer-summary">loading…</span></div>
          <details class="open-employer-details" id="open-employer-details">
            <summary>Top employers</summary>
            <ul class="open-employer-top" id="open-employer-top"></ul>
          </details>
        </div>
      </div>"""

OLD_RENDER = """function renderOpenEmployerPanel(data) {
  const panel = document.getElementById("open-employer-panel");
  const alertEl = document.getElementById("open-employer-alert");
  const summaryEl = document.getElementById("open-employer-summary");
  const listEl = document.getElementById("open-employer-top");
  if (!panel || !summaryEl || !listEl) return;
  if (!data || typeof data !== "object") {
    panel.classList.remove("visible");
    return;
  }
  panel.classList.add("visible");
  const n = Number(data.n_open) || 0;
  const label = data.label ? String(data.label) : "n/a";
  summaryEl.textContent = `${n} open · HHI ${data.hhi != null ? data.hhi : "—"} · ${label}`;
  if (alertEl) {
    if (data.alert) {
      const lead = data.top && data.top[0] ? `${data.top[0].name} (${pctEmployer(data.top[0].pct)})` : "";
      const reasons = Array.isArray(data.alert_reasons) ? data.alert_reasons.join(", ") : "";
      alertEl.hidden = false;
      alertEl.textContent =
        `Open queue is concentrated (${reasons}). Top employer: ${lead}. `
        + `Top-10 share ${pctEmployer(data.top10_pct)}; HHI ${data.hhi ?? "—"}. `
        + "Consider diversifying discovery sources.";
    } else {
      alertEl.hidden = true;
      alertEl.textContent = "";
    }
  }
  listEl.innerHTML = (Array.isArray(data.top) ? data.top.slice(0, 10) : [])
    .map((row) => `<li><b>${escapeHtml(row.name)}</b> ${row.count} (${pctEmployer(row.pct)})</li>`)
    .join("");
}

async function refreshOpenEmployerPanel(force) {
  const panel = document.getElementById("open-employer-panel");
  if (!panel || !_pollEverSucceeded) return;
  const now = Date.now();
  if (!force && now - _openEmployerLastFetch < OPEN_EMPLOYER_FETCH_MS) return;
  _openEmployerLastFetch = now;
  try {
    const res = await fetch("/api/open-employers", { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) return;
    renderOpenEmployerPanel(await res.json());
  } catch (_) { /* offline / guest */ }
}"""

NEW_RENDER = """let _openEmployerHideTimer = null;
let _openEmployerShowTimer = null;
const OPEN_EMPLOYER_POP_HIDE_MS = 180;
const OPEN_EMPLOYER_POP_SHOW_MS = 120;

function openEmployerAnchor() {
  return document.querySelector('#mission-stats .mstat[data-queue="open"]');
}

function setOpenEmployerPopoverShow(show) {
  const anchor = openEmployerAnchor();
  if (!anchor || isGuestRole()) return;
  anchor.classList.toggle("open-employer-show", !!show);
  if (show) {
    try { refreshOpenEmployerPanel(true); } catch (_) { /* hover */ }
  }
}

function clearOpenEmployerPopoverTimers() {
  if (_openEmployerShowTimer != null) {
    clearTimeout(_openEmployerShowTimer);
    _openEmployerShowTimer = null;
  }
  if (_openEmployerHideTimer != null) {
    clearTimeout(_openEmployerHideTimer);
    _openEmployerHideTimer = null;
  }
}

function scheduleOpenEmployerPopoverHide() {
  if (_openEmployerHideTimer != null) {
    clearTimeout(_openEmployerHideTimer);
  }
  _openEmployerHideTimer = setTimeout(() => {
    _openEmployerHideTimer = null;
    const anchor = openEmployerAnchor();
    const pop = document.getElementById("open-employer-popover");
    if (anchor?.matches(":hover") || pop?.matches(":hover") || anchor?.matches(":focus-within")) return;
    setOpenEmployerPopoverShow(false);
  }, OPEN_EMPLOYER_POP_HIDE_MS);
}

function bindOpenEmployerPopover() {
  const anchor = openEmployerAnchor();
  const pop = document.getElementById("open-employer-popover");
  if (!anchor || !pop) return;
  const onEnter = () => {
    if (isGuestRole()) return;
    if (_openEmployerHideTimer != null) {
      clearTimeout(_openEmployerHideTimer);
      _openEmployerHideTimer = null;
    }
    if (anchor.classList.contains("open-employer-show")) {
      try { refreshOpenEmployerPanel(false); } catch (_) { /* hover */ }
      return;
    }
    if (_openEmployerShowTimer != null) return;
    _openEmployerShowTimer = setTimeout(() => {
      _openEmployerShowTimer = null;
      setOpenEmployerPopoverShow(true);
    }, OPEN_EMPLOYER_POP_SHOW_MS);
  };
  const onLeave = () => {
    if (_openEmployerShowTimer != null) {
      clearTimeout(_openEmployerShowTimer);
      _openEmployerShowTimer = null;
    }
    scheduleOpenEmployerPopoverHide();
  };
  anchor.addEventListener("mouseenter", onEnter);
  anchor.addEventListener("mouseleave", onLeave);
  anchor.addEventListener("focusin", onEnter);
  anchor.addEventListener("focusout", (e) => {
    if (e.relatedTarget && anchor.contains(e.relatedTarget)) return;
    scheduleOpenEmployerPopoverHide();
  });
  pop.addEventListener("mouseenter", onEnter);
  pop.addEventListener("mouseleave", onLeave);
  pop.addEventListener("click", (e) => e.stopPropagation());
  pop.addEventListener("mousedown", (e) => e.stopPropagation());
}

function renderOpenEmployerPanel(data) {
  const alertEl = document.getElementById("open-employer-alert");
  const summaryEl = document.getElementById("open-employer-summary");
  const listEl = document.getElementById("open-employer-top");
  const detailsEl = document.getElementById("open-employer-details");
  if (!summaryEl || !listEl) return;
  if (!data || typeof data !== "object") {
    summaryEl.textContent = "—";
    listEl.innerHTML = "";
    if (detailsEl) detailsEl.hidden = true;
    if (alertEl) {
      alertEl.hidden = true;
      alertEl.textContent = "";
    }
    return;
  }
  const n = Number(data.n_open) || 0;
  const label = data.label ? String(data.label) : "n/a";
  summaryEl.textContent = `${n} open · HHI ${data.hhi != null ? data.hhi : "—"} · ${label}`;
  if (alertEl) {
    if (data.alert) {
      const lead = data.top && data.top[0] ? `${data.top[0].name} (${pctEmployer(data.top[0].pct)})` : "";
      const reasons = Array.isArray(data.alert_reasons) ? data.alert_reasons.join(", ") : "";
      alertEl.hidden = false;
      alertEl.textContent =
        `Open queue is concentrated (${reasons}). Top employer: ${lead}. `
        + `Top-10 share ${pctEmployer(data.top10_pct)}; HHI ${data.hhi ?? "—"}. `
        + "Consider diversifying discovery sources.";
    } else {
      alertEl.hidden = true;
      alertEl.textContent = "";
    }
  }
  const rows = Array.isArray(data.top) ? data.top.slice(0, 10) : [];
  listEl.innerHTML = rows
    .map((row) => `<li><b>${escapeHtml(row.name)}</b> ${row.count} (${pctEmployer(row.pct)})</li>`)
    .join("");
  if (detailsEl) detailsEl.hidden = rows.length === 0;
}

async function refreshOpenEmployerPanel(force) {
  if (!document.getElementById("open-employer-summary") || !_pollEverSucceeded) return;
  const now = Date.now();
  if (!force && now - _openEmployerLastFetch < OPEN_EMPLOYER_FETCH_MS) return;
  _openEmployerLastFetch = now;
  try {
    const res = await fetch("/api/open-employers", { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) return;
    renderOpenEmployerPanel(await res.json());
  } catch (_) { /* offline / guest */ }
}"""


def patch_index(text: str) -> str:
    if "#open-employer-panel" in text and NEW_PANEL_CSS.split("\n")[0] not in text:
        if OLD_PANEL_CSS not in text:
            raise SystemExit("index.html: expected #open-employer-panel CSS block")
        text = text.replace(OLD_PANEL_CSS, NEW_PANEL_CSS, 1)
    elif NEW_PANEL_CSS.split("\n")[0] not in text:
        # Mac tree: insert CSS after status-meta block
        needle = "  #status-bar .status-meta { color: var(--text-dim); font-size: 10px; }\n\n  #toast-host {"
        if needle not in text:
            raise SystemExit("index.html: cannot find anchor for new CSS")
        insert = "  #status-bar .status-meta { color: var(--text-dim); font-size: 10px; }\n\n" + NEW_PANEL_CSS + """
  .open-employer-alert {
    padding: 7px 10px;
    margin-bottom: 6px;
    border-left: 3px solid var(--red);
    background: var(--red-dim, rgba(255, 80, 80, 0.12));
    border-radius: var(--radius-sm);
    color: var(--text);
  }
  .open-employer-alert[hidden] { display: none !important; }
  .open-employer-details summary {
    cursor: pointer;
    color: var(--text-dim);
    user-select: none;
  }
  .open-employer-details[open] summary { margin-bottom: 6px; }
  .open-employer-details[hidden] { display: none !important; }
  .open-employer-top {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 10px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .open-employer-top li {
    font-variant-numeric: tabular-nums;
    color: var(--text-dim);
  }
  .open-employer-top li b { color: var(--text); font-weight: 600; }

  #toast-host {"""
        text = text.replace(needle, insert, 1)

    if OLD_GLOBAL_PANEL in text:
        text = text.replace(OLD_GLOBAL_PANEL, "", 1)

    if 'id="open-employer-popover"' not in text:
        if OLD_OPEN_MSTAT not in text:
            # multiline variant
            pat = re.compile(
                r'<div class="mstat open" data-queue="open" title="Open / discovered">\s*'
                r'<span class="n" id="stat-open">[^<]*</span><span class="l">Open</span></div>'
            )
            if not pat.search(text):
                raise SystemExit("index.html: Open mstat chip not found")
            text = pat.sub(NEW_OPEN_MSTAT, text, count=1)
        else:
            text = text.replace(OLD_OPEN_MSTAT, NEW_OPEN_MSTAT, 1)
    return text


def patch_app(text: str) -> str:
    if "bindOpenEmployerPopover" in text and OLD_RENDER not in text:
        return text
    if OLD_RENDER in text:
        text = text.replace(OLD_RENDER, NEW_RENDER, 1)
    elif "function renderOpenEmployerPanel" not in text:
        # Mac: insert before countOpenPulledToday if we can find pctEmployer anchor
        marker = "function countOpenPulledToday(jobList, now) {"
        if marker not in text:
            raise SystemExit("app.js: cannot find insertion point for open employer block")
        block = (
            "/**\n * Open-queue jobs first-ingested today (ET). Same definition as\n"
            " * stats_aggregate.count_open_pulled_today / /api/stats open_pulled_today.\n */\n"
        )
        # Find if _openEmployerLastFetch exists
        if "_openEmployerLastFetch" not in text:
            insert_at = text.find(marker)
            prelude = """let _openEmployerLastFetch = 0;
const OPEN_EMPLOYER_FETCH_MS = 60_000;

function pctEmployer(n) {
  if (n == null || Number.isNaN(Number(n))) return "—";
  return `${Number(n).toFixed(1)}%`;
}

""" + NEW_RENDER + "\n\n"
            text = text[:insert_at] + prelude + text[insert_at:]
        else:
            text = text.replace(OLD_RENDER, NEW_RENDER, 1)

    if "bindOpenEmployerPopover();" not in text:
        needle = "  bindMobileChrome();\n"
        if needle not in text:
            raise SystemExit("app.js: bindMobileChrome anchor missing")
        text = text.replace(needle, needle + "\n  bindOpenEmployerPopover();\n", 1)
    note_needle = '  setSyncState("live");\n  if (first) {'
    note_patch = (
        '  setSyncState("live");\n'
        "  try { refreshOpenEmployerPanel(first); } catch (_) { /* boot */ }\n"
        "  if (first) {"
    )
    if "refreshOpenEmployerPanel(first)" not in text:
        if note_needle not in text:
            raise SystemExit("app.js: _notePollSuccess anchor missing")
        text = text.replace(note_needle, note_patch, 1)
    return text


def main() -> None:
    for path, patcher in ((INDEX, patch_index), (APP, patch_app)):
        if not path.is_file():
            print(f"skip missing {path}")
            continue
        raw = path.read_text(encoding="utf-8")
        out = patcher(raw)
        if out != raw:
            path.write_text(out, encoding="utf-8")
            print(f"patched {path}")
        else:
            print(f"unchanged {path}")


if __name__ == "__main__":
    main()