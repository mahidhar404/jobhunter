"""Yes/No, radio, and native-select questions for ATS families without a widget module.

Used for SmartRecruiters, Workable, BambooHR, Rippling, Recruitee, iCIMS,
Taleo, SuccessFactors, Dayforce, UKG, Oracle, JazzHR, Breezy, JobScore, Gem,
Dover, Personio, Jobvite, Phenom, and unknown career pages.

Greenhouse, Lever, Ashby, and Workday keep their own widget modules.
Dummy shared-policy values only (whatever ``values`` already contains).
Never clicks Submit. A miss gets one alternate click, then the loop continues.
"""
from __future__ import annotations

import re
from typing import Any

from field_map import TERMS_CONSENT, classify_field
from gh_select import aliases_for

_FINAL_RE = re.compile(
    r"\b(submit(\s+application)?|send application|apply now|finish application)\b",
    re.I,
)
_PLACEHOLDER_RE = re.compile(r"^(select|choose|please select|[-—–]+|\s*)$", re.I)

# Every `label` binding is declared inside its block so a page.evaluate
# cannot throw `label is not defined` the way the Lever scan once did.
_SCAN_JS = r"""() => {
  const out = [];
  const questionLabel = (el) => {
    let label = '';
    try {
      const id = el && el.id ? el.id : '';
      if (id) {
        const lab = document.querySelector('label[for="' + CSS.escape(id) + '"]');
        if (lab) label = (lab.innerText || lab.textContent || '').trim();
      }
      if (!label && el) {
        const wrap = el.closest('fieldset, .field, [class*="question"], li, .form-group, div');
        if (wrap) {
          const lab = wrap.querySelector('legend, .label, h3, h4');
          const raw = (lab && (lab.innerText || lab.textContent)) || '';
          label = String(raw || '').trim();
          if (!label) {
            const lines = String(wrap.innerText || '').split('\n').map(s => s.trim()).filter(Boolean);
            label = lines.length ? lines[0] : '';
          }
        }
      }
    } catch (err) {
      label = '';
    }
    return String(label || '').split('\n')[0].trim().slice(0, 180);
  };
  const names = new Set();
  document.querySelectorAll('input[type=radio][name]').forEach((inp) => {
    names.add(inp.getAttribute('name') || '');
  });
  names.forEach((name) => {
    if (!name) return;
    let label = '';
    const radios = Array.from(document.querySelectorAll(
      'input[type=radio][name="' + CSS.escape(name) + '"]'
    ));
    if (!radios.length) return;
    label = questionLabel(radios[0]);
    const options = radios.map((r) => {
      let olab = '';
      if (r.id) {
        const l = document.querySelector('label[for="' + CSS.escape(r.id) + '"]');
        if (l) olab = (l.innerText || l.textContent || '').trim();
      }
      if (!olab) {
        const wrap = r.closest('label');
        if (wrap) olab = (wrap.innerText || wrap.textContent || '').trim();
      }
      if (!olab) olab = r.value || '';
      return { value: r.value || '', label: olab.slice(0, 120), checked: !!r.checked };
    });
    out.push({
      kind: 'radio',
      name,
      label,
      options,
      anyChecked: options.some((o) => o.checked),
    });
  });
  document.querySelectorAll('select').forEach((sel) => {
    let label = questionLabel(sel);
    const options = Array.from(sel.options || []).map((o) => ({
      value: o.value || '',
      label: (o.textContent || '').trim().slice(0, 120),
      selected: !!o.selected,
    }));
    const shown = (sel.selectedIndex >= 0 && sel.options[sel.selectedIndex])
      ? (sel.options[sel.selectedIndex].textContent || '').trim()
      : '';
    out.push({
      kind: 'select',
      name: sel.getAttribute('name') || '',
      id: sel.id || '',
      label,
      options,
      shown: shown.slice(0, 80),
      placeholderish: !shown || /^select|^choose|^please/i.test(shown),
    });
  });
  document.querySelectorAll('input[type=checkbox][name]').forEach((box) => {
    let label = questionLabel(box);
    if (!label && box.id) {
      const l = document.querySelector('label[for="' + CSS.escape(box.id) + '"]');
      label = l ? (l.innerText || l.textContent || '').trim().slice(0, 180) : '';
    }
    out.push({
      kind: 'checkbox',
      name: box.getAttribute('name') || '',
      id: box.id || '',
      label,
      checked: !!box.checked,
    });
  });
  return out;
}"""


def is_final_control(text: str) -> bool:
    """True when a control is an application submit, which we never click."""
    return bool(_FINAL_RE.search(text or ""))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").casefold())


def pick_option(options: list[dict], candidates: list[str]) -> dict | None:
    """First option whose label or value matches a candidate.

    Exact text wins. Otherwise every candidate word must equal an option word
    (so Male does not match Female, and a hyphenated Decline alias still hits).
    """
    cleaned = [c.strip() for c in candidates if c and c.strip()]
    if not cleaned or not options:
        return None

    def _blob(opt: dict) -> str:
        return f"{opt.get('label') or ''} {opt.get('value') or ''}"

    for opt in options:
        blob = _blob(opt).strip().casefold()
        label = (opt.get("label") or "").strip().casefold()
        value = (opt.get("value") or "").strip().casefold()
        for cand in cleaned:
            low = cand.casefold()
            if low and low in {blob, label, value}:
                return opt
    for opt in options:
        opt_words = set(_words(_blob(opt)))
        if not opt_words:
            continue
        for cand in cleaned:
            words = _words(cand)
            if not words:
                continue
            strong = [w for w in words if len(w) >= 4]
            needed = strong or words
            if all(w in opt_words for w in needed):
                return opt
    return None


def classify_question(label: str, *, name: str = "", kind: str = "radio") -> str | None:
    """Map a question to a catalog type. Unclassified questions are left alone."""
    fake = {
        "label": label or "",
        "name": name or "",
        "id": name or "",
        "type": "checkbox" if kind == "checkbox" else "radio",
        "placeholder": "",
        "aria_label": label or "",
        "autocomplete": "",
    }
    ftype, _layer = classify_field(fake)
    return ftype


def desired_checked(field_type: str, value: str) -> bool | None:
    """Whether a checkbox should end checked. None = do not touch."""
    if field_type != TERMS_CONSENT:
        low = (value or "").strip().casefold()
        if low in {"yes", "true", "1", "i agree", "agree"}:
            return True
        if low in {"no", "false", "0", "decline", "i do not agree"}:
            return False
        return None
    low = (value or "").strip().casefold()
    if low in {"no", "false", "0", "decline"}:
        return False
    return True


def _candidates(field_type: str, value: str) -> list[str]:
    try:
        return [c for c in aliases_for(field_type, value) if c]
    except Exception:
        return [value] if value else []


async def _radio_checked(page, name: str, option: dict) -> bool:
    value = option.get("value") or ""
    label = option.get("label") or ""
    sel = f"input[type=radio][name={_css_quote(name)}]"
    try:
        loc = page.locator(sel)
        count = await loc.count()
    except Exception:
        return False
    for i in range(count):
        item = loc.nth(i)
        try:
            val = await item.get_attribute("value") or ""
            checked = await item.is_checked()
        except Exception:
            continue
        if checked and (val == value or (label and label.casefold() in val.casefold())):
            return True
        if checked and value and value.casefold() == val.casefold():
            return True
    return False


def _css_quote(name: str) -> str:
    escaped = (name or "").replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


async def _click_option(page, name: str, option: dict) -> str:
    """Click the radio/select option. Returns which strategy ran."""
    value = option.get("value") or ""
    label = (option.get("label") or "").strip()
    radio = page.locator(
        f"input[type=radio][name={_css_quote(name)}][value={_css_quote(value)}]"
    )
    try:
        if await radio.count():
            await radio.first.scroll_into_view_if_needed(timeout=1500)
            await radio.first.check(timeout=1500)
            return "check"
    except Exception:
        pass
    if label and not is_final_control(label):
        alt = await _click_label(page, label)
        if alt == "label":
            return "label"
    return "miss"


async def _click_label(page, label: str) -> str:
    text = (label or "").strip()
    if not text or is_final_control(text):
        return "miss"
    try:
        lab = page.locator("label").filter(has_text=text).first
        await lab.click(timeout=1500)
        return "label"
    except Exception:
        return "miss"


async def fill_mid_ats_questions(
    page,
    values: dict,
    *,
    platform: str = "",
    report: dict | None = None,
) -> list[dict]:
    """Fill classified radios, native selects, and terms checkboxes.

    Already-correct controls are skipped. A failed check gets one label click.
    Unclassified questions and Submit buttons are not touched.
    """
    rows: list[dict] = []
    try:
        found = await page.evaluate(_SCAN_JS)
    except Exception as exc:
        return [
            {
                "ok": False,
                "verified": False,
                "reason": f"mid_scan_failed:{type(exc).__name__}",
                "platform": platform,
                "via": "ats_mid_questions",
            }
        ]
    if not isinstance(found, list):
        return rows

    for item in found:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "")
        if is_final_control(label):
            continue
        kind = str(item.get("kind") or "")
        name = str(item.get("name") or "")
        ftype = classify_question(label, name=name, kind=kind)
        if not ftype:
            continue
        value = str((values or {}).get(ftype) or "").strip()
        if not value:
            continue
        if kind == "checkbox":
            want = desired_checked(ftype, value)
            if want is None:
                continue
            if bool(item.get("checked")) == want:
                rows.append(
                    {
                        "ok": True,
                        "verified": True,
                        "type": ftype,
                        "label": label[:120],
                        "reason": "already_correct_skip",
                        "via": "ats_mid_questions",
                        "platform": platform,
                    }
                )
                continue
            clicked = await _set_checkbox(page, name, item.get("id") or "", want)
            rows.append(
                {
                    "ok": clicked,
                    "verified": clicked,
                    "type": ftype,
                    "label": label[:120],
                    "reason": "checkbox_set" if clicked else "checkbox_unverified",
                    "via": "ats_mid_questions",
                    "platform": platform,
                    "flash_candidate": not clicked,
                }
            )
            continue
        if kind not in ("radio", "select"):
            continue
        options = item.get("options") or []
        chosen = pick_option(options, _candidates(ftype, value))
        if not chosen:
            rows.append(
                {
                    "ok": False,
                    "verified": False,
                    "type": ftype,
                    "label": label[:120],
                    "reason": "no_matching_option",
                    "via": "ats_mid_questions",
                    "platform": platform,
                    "flash_candidate": True,
                }
            )
            continue
        already = False
        if kind == "radio" and item.get("anyChecked"):
            already = any(
                o.get("checked")
                and (
                    (o.get("value") or "") == (chosen.get("value") or "")
                    or (o.get("label") or "").casefold()
                    == (chosen.get("label") or "").casefold()
                )
                for o in options
            )
        if kind == "select" and not item.get("placeholderish"):
            shown = str(item.get("shown") or "").casefold()
            already = shown and (
                shown == (chosen.get("label") or "").casefold()
                or shown == (chosen.get("value") or "").casefold()
            )
        if already:
            rows.append(
                {
                    "ok": True,
                    "verified": True,
                    "type": ftype,
                    "label": label[:120],
                    "reason": "already_correct_skip",
                    "via": "ats_mid_questions",
                    "platform": platform,
                }
            )
            continue
        if kind == "radio":
            strategy = await _click_option(page, name, chosen)
            verified = await _radio_checked(page, name, chosen)
            if not verified and (chosen.get("label") or "") and strategy != "label":
                strategy = await _click_label(page, str(chosen.get("label") or ""))
                verified = await _radio_checked(page, name, chosen)
        else:
            verified = await _select_option(page, name, str(item.get("id") or ""), chosen)
            strategy = "select" if verified else "miss"
        rows.append(
            {
                "ok": bool(verified),
                "verified": bool(verified),
                "type": ftype,
                "label": label[:120],
                "readback": chosen.get("label") or chosen.get("value") or "",
                "reason": strategy if verified else "unverified_after_retry",
                "via": "ats_mid_questions",
                "platform": platform,
                "flash_candidate": not verified,
            }
        )
    if report is not None:
        report["mid_ats_questions"] = {
            "platform": platform,
            "seen": len(found) if isinstance(found, list) else 0,
            "rows": len(rows),
        }
    return rows


async def _set_checkbox(page, name: str, elem_id: str, want: bool) -> bool:
    loc = None
    if elem_id:
        loc = page.locator(f"input[type=checkbox][id={_css_quote(elem_id)}]")
    elif name:
        loc = page.locator(f"input[type=checkbox][name={_css_quote(name)}]")
    if loc is None:
        return False
    try:
        if not await loc.count():
            return False
        box = loc.first
        await box.scroll_into_view_if_needed(timeout=1500)
        checked = await box.is_checked()
        if checked == want:
            return True
        await box.set_checked(want, timeout=1500)
        return await box.is_checked() == want
    except Exception:
        return False


async def _select_option(page, name: str, elem_id: str, option: dict) -> bool:
    loc = None
    if elem_id:
        loc = page.locator(f"select[id={_css_quote(elem_id)}]")
    elif name:
        loc = page.locator(f"select[name={_css_quote(name)}]")
    if loc is None:
        return False
    label = option.get("label") or ""
    value = option.get("value") or ""
    if is_final_control(label):
        return False
    try:
        if not await loc.count():
            return False
        sel = loc.first
        await sel.scroll_into_view_if_needed(timeout=1500)
        if value and not _PLACEHOLDER_RE.match(value):
            await sel.select_option(value=value, timeout=1500)
        elif label:
            await sel.select_option(label=label, timeout=1500)
        else:
            return False
        shown = await sel.evaluate(
            """(el) => {
              const o = el.options[el.selectedIndex];
              return o ? (o.textContent || '').trim() : '';
            }"""
        )
        shown_cf = str(shown or "").strip().casefold()
        want = (label or value).strip().casefold()
        if not shown_cf or not want:
            return False
        return want in shown_cf or shown_cf in want
    except Exception:
        return False
