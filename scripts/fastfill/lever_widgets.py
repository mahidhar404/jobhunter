"""Lever-specific screening radios + EEO selects (prefill, not Flash).

Lever contact fields use stable ``name=`` attrs (see LEVER_SELECTOR_PACK).
Custom cards (WORK_AUTH / SPONSORSHIP / EEO) vary by company and are often
missed when CAPTCHA blocks ``extract_form_fields`` — Utility Global left
work-auth/sponsorship unchecked and EEO on Select… (W03 pixel FAIL_BLANK).

This module fills those via label text + radio/select DOM, dummy-only:
  WORK_AUTH → Yes
  SPONSORSHIP → No
  GENDER → Male (Decline fallback)
  VETERAN → not a veteran (Decline fallback)
  DISABILITY → no disability (Decline fallback)
  HISPANIC → No / Not Hispanic (Decline fallback)
  RACE → Decline aliases
Never submit. Never invent EEO free-text beyond DUMMY_PROFILE.
"""

from __future__ import annotations

import re
from typing import Any

from field_map import (
    ADDRESS_CITY,
    DISABILITY,
    GENDER,
    HISPANIC,
    HOW_HEARD,
    LGBTQIA,
    PORTFOLIO,
    PRONOUNS,
    RACE,
    SPONSORSHIP,
    VETERAN,
    WORK_AUTH,
    WORKED_HERE_BEFORE,
    classify_field,
    value_ok_for_field_shape,
)
from gh_select import aliases_for

# Label → canonical type for Lever application-question cards.
_LEVER_QUESTION_TYPES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"authorized\s+to\s+work|legally\s+authorized|work\s+authorization|"
            r"without\s+(the\s+)?need\s+for\s+(visa\s+)?sponsorship",
            re.I,
        ),
        WORK_AUTH,
    ),
    (
        re.compile(
            r"require\s+sponsorship|visa\s+sponsor|sponsorship\s+for\s+employment|"
            r"need\s+sponsorship|immigration\s+sponsorship",
            re.I,
        ),
        SPONSORSHIP,
    ),
    (re.compile(r"\bgender\b|sex\b", re.I), GENDER),
    (
        re.compile(
            r"lgbtq|lgbtqia|lgbtq\+|sexual[\s_-]*orientation|"
            r"identify[\s_-]*as[\s_-]*part[\s_-]*of[\s_-]*the[\s_-]*lgbt",
            re.I,
        ),
        LGBTQIA,
    ),
    (re.compile(r"\bpronouns?\b", re.I), PRONOUNS),
    (re.compile(r"hispanic|latino|latina", re.I), HISPANIC),
    (re.compile(r"\brace\b|ethnicity|racial", re.I), RACE),
    (re.compile(r"veteran", re.I), VETERAN),
    (re.compile(r"disabilit", re.I), DISABILITY),
    (
        re.compile(
            r"how[\s_-]*did[\s_-]*you[\s_-]*(?:first[\s_-]*)?hear|"
            r"how[\s_-]*you[\s_-]*heard|source[\s_-]*of[\s_-]*application",
            re.I,
        ),
        HOW_HEARD,
    ),
    (
        re.compile(
            r"worked[\s_-]*with|ever[\s_-]*worked|worked[\s_-]*for[\s_-]*this|"
            r"previously[\s_-]*employed|subsidiaries",
            re.I,
        ),
        WORKED_HERE_BEFORE,
    ),
    (re.compile(r"home[\s_-]*city|current[\s_-]*city", re.I), ADDRESS_CITY),
]

_EEO_TYPES = frozenset({GENDER, HISPANIC, RACE, VETERAN, DISABILITY, LGBTQIA, PRONOUNS})

# Discover Lever question blocks + radios/selects (page-evaluate, no Playwright refs).
# Each section declares ``label`` locally and catches errors so one bad node
# cannot abort the whole scan (ReferenceError: label is not defined).
_LEVER_SCAN_JS = r"""() => {
  const skipOpt = /^(yes|no|female|male|non-binary|select\.\.\.)$/i;
  const optionOnlyLine = /^(yes|no|female|male|non-binary|nonbinary|select\.\.\.)$/i;
  const out = [];
  // First line of a radio <label> is often the option ("Yes") plus a longer
  // note. Never treat that option token as the question (eval leftover label
  // "Yes" / unanswered_radio_group).
  const substantiveQuestionLine = (text) => {
    const lines = String(text || '').split('\n').map((l) => l.trim()).filter(Boolean);
    for (const line of lines) {
      if (line.length <= 12) continue;
      if (skipOpt.test(line) || optionOnlyLine.test(line)) continue;
      return line.slice(0, 200);
    }
    return '';
  };
  const questionLabelFor = (el) => {
    let label = '';
    try {
      let block = el && el.closest
        ? el.closest('.application-question, fieldset, li, .section, div')
        : null;
      for (let i = 0; i < 8 && block; i++) {
        const picked = substantiveQuestionLine(block.innerText || block.textContent || '');
        if (picked) {
          label = picked;
          break;
        }
        block = block.parentElement;
      }
    } catch (err) {
      label = '';
    }
    return String(label || '');
  };
  try {
    const radioNames = new Set();
    document.querySelectorAll('input[type=radio][name]').forEach((inp) => {
      radioNames.add(inp.getAttribute('name') || '');
    });
    radioNames.forEach((name) => {
      if (!name) return;
      let label = '';
      try {
        const esc = CSS.escape(name);
        const radios = Array.from(
          document.querySelectorAll('input[type=radio][name="' + esc + '"]')
        );
        if (!radios.length) return;
        const first = radios[0];
        const qRoot = first.closest('.application-question, fieldset');
        if (qRoot) {
          const appLab = qRoot.querySelector('.application-label, legend');
          label = substantiveQuestionLine(
            (appLab && (appLab.innerText || appLab.textContent)) || ''
          );
        }
        if (!label || label.length < 12 || skipOpt.test(label) || optionOnlyLine.test(label)) {
          label = questionLabelFor(first);
        }
        if (!label || label.length < 12 || skipOpt.test(label) || optionOnlyLine.test(label)) {
          const block = first.closest(
            '.application-question, fieldset, [class*="question"]'
          );
          if (block) {
            const picked = substantiveQuestionLine(block.innerText || block.textContent || '');
            if (picked) label = picked;
          }
        }
        if (skipOpt.test(label) || optionOnlyLine.test(label)) label = '';
        const options = radios.map((r) => {
          let olab = '';
          try {
            const id = r.id;
            if (id) {
              const l = document.querySelector(
                'label[for="' + CSS.escape(id) + '"]'
              );
              if (l) olab = (l.innerText || l.textContent || '').trim();
            }
            if (!olab) {
              const wrap = r.closest('label');
              if (wrap) olab = (wrap.innerText || wrap.textContent || '').trim();
            }
            if (!olab) olab = r.value || '';
          } catch (e) {
            olab = r.value || '';
          }
          return {
            value: r.value || '',
            label: String(olab || '').slice(0, 120),
            checked: !!r.checked,
          };
        });
        out.push({
          kind: 'radio',
          name,
          label: String(label || '').slice(0, 200),
          options,
          anyChecked: options.some((o) => o.checked),
        });
      } catch (err) {
        /* skip bad radio group */
      }
    });
  } catch (err) {
    /* radio section */
  }
  try {
    document.querySelectorAll('select').forEach((sel) => {
      let label = '';
      try {
        const name = sel.getAttribute('name') || sel.id || '';
        if (sel.id) {
          const l = document.querySelector(
            'label[for="' + CSS.escape(sel.id) + '"]'
          );
          if (l) label = (l.innerText || l.textContent || '').trim();
        }
        if (!label) {
          const block = sel.closest(
            '.application-question, fieldset, li, [class*="question"], div'
          );
          if (block) {
            const lab = block.querySelector('label, legend, .application-label');
            label = ((lab && (lab.innerText || lab.textContent)) || '').trim();
          }
        }
        if (!label) label = name;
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
          name,
          id: sel.id || '',
          label: String(label || '').slice(0, 200),
          options,
          shown: shown.slice(0, 80),
          placeholderish: !shown || /^select/i.test(shown) || shown === '—' || shown === '-',
        });
      } catch (err) {
        /* skip bad select */
      }
    });
  } catch (err) {
    /* select section */
  }
  try {
    document.querySelectorAll('.select__container').forEach((container) => {
      let label = '';
      try {
        let lab = container.querySelector('label.select__label');
        if (!lab) {
          const parent = container.parentElement;
          if (parent) lab = parent.querySelector('label.select__label');
        }
        if (!lab) {
          const prev = container.previousElementSibling;
          if (prev && prev.tagName === 'LABEL') lab = prev;
        }
        label = lab ? String(lab.innerText || lab.textContent || '').trim() : '';
        const chips = Array.from(
          container.querySelectorAll('.select__multi-value__label')
        ).map((n) => String(n.textContent || '').trim()).filter(Boolean);
        const single = container.querySelector('.select__single-value');
        const shown = chips.length
          ? chips.join(', ')
          : (single ? String(single.textContent || '').trim() : '');
        const placeholderish = !shown || /^select/i.test(shown);
        out.push({
          kind: 'gh_select',
          name: '',
          id: '',
          label: label.slice(0, 200),
          shown: shown.slice(0, 120),
          placeholderish,
          multi: chips.length > 0,
        });
      } catch (err) {
        /* skip bad gh_select */
      }
    });
  } catch (err) {
    /* gh_select section */
  }
  try {
    document.querySelectorAll(
      'input[type=url], input[type=text][name*="url" i], ' +
      'input[type=text][name*="website" i], input[type=text][placeholder*="http" i]'
    ).forEach((inp) => {
      let label = '';
      try {
        const name = inp.getAttribute('name') || inp.id || '';
        if (/email|phone|org|linkedin|github|twitter|portfolio|full.?name|^name$/i.test(name))
          return;
        if (inp.id) {
          const l = document.querySelector(
            'label[for="' + CSS.escape(inp.id) + '"]'
          );
          if (l) label = (l.innerText || l.textContent || '').trim();
        }
        if (!label) {
          const block = inp.closest('.application-question, fieldset, li, div');
          if (block) {
            const lab = block.querySelector('label, legend');
            label = ((lab && (lab.innerText || lab.textContent)) || '').trim();
          }
        }
        const val = (inp.value || '').trim();
        out.push({
          kind: 'url',
          name,
          id: inp.id || '',
          label: String(label || '').slice(0, 200),
          value: val.slice(0, 200),
          empty: !val,
        });
      } catch (err) {
        /* skip bad url field */
      }
    });
  } catch (err) {
    /* url section */
  }
  try {
    document.querySelectorAll(
      'textarea[name*="cards"], input.card-field-input[type=text][name*="cards"], ' +
      'input[type=text][name*="cards"][required]'
    ).forEach((inp) => {
      let label = '';
      try {
        const name = inp.getAttribute('name') || '';
        if (/eeo|pronoun|resume|cover|baseTemplate/i.test(name)) return;
        const directField = inp.closest('.application-field');
        if (directField) {
          const prev = directField.previousElementSibling;
          if (prev && /application-label|question-label/i.test(prev.className || '')) {
            label = (prev.innerText || prev.textContent || '').trim();
          }
        }
        if (!label) label = questionLabelFor(inp);
        const val = (inp.value || '').trim();
        const esc = CSS.escape(name);
        out.push({
          kind: inp.tagName === 'TEXTAREA' ? 'textarea' : 'text',
          name,
          id: inp.id || '',
          label: String(label || '').slice(0, 200),
          value: val.slice(0, 200),
          empty: !val,
          selector: inp.tagName === 'TEXTAREA'
            ? 'textarea[name="' + esc + '"]:visible'
            : 'input[name="' + esc + '"]:visible',
        });
      } catch (err) {
        /* skip bad card text */
      }
    });
  } catch (err) {
    /* card text section */
  }
  return out;
}"""


def classify_lever_question(label: str, *, name: str = "") -> str | None:
    """Map Lever question label/name to a catalog type (or None)."""
    blob = f"{label} {name}".strip()
    if not blob:
        return None
    # Prefer explicit patterns over generic classify_field (avoids NAME steal)
    for pat, ftype in _LEVER_QUESTION_TYPES:
        if pat.search(blob):
            return ftype
    # EEO name attrs: eeo[gender], cards[…]gender…
    low = blob.lower()
    if re.search(r"eeo|demographic|voluntary\s+self", low):
        if "gender" in low or "sex" in low:
            return GENDER
        if "hispanic" in low or "latino" in low:
            return HISPANIC
        if "race" in low or "ethnic" in low:
            return RACE
        if "veteran" in low:
            return VETERAN
        if "disabilit" in low:
            return DISABILITY
        if re.search(r"lgbtq|sexual[\s_-]*orientation", low):
            return LGBTQIA
    fake = {
        "label": label,
        "name": name,
        "id": "",
        "type": "text",
        "placeholder": "",
        "aria_label": label,
        "autocomplete": "",
    }
    ftype, _ = classify_field(fake)
    if ftype in (
        WORK_AUTH,
        SPONSORSHIP,
        HOW_HEARD,
        GENDER,
        HISPANIC,
        RACE,
        VETERAN,
        DISABILITY,
        LGBTQIA,
        PRONOUNS,
        PORTFOLIO,
        WORKED_HERE_BEFORE,
        ADDRESS_CITY,
    ):
        return ftype
    return None


def pick_radio_option(
    ftype: str,
    desired: str,
    options: list[dict],
) -> dict | None:
    """Pick best radio option for WORK_AUTH/SPONSORSHIP (Yes/No + aliases)."""
    cands = aliases_for(ftype, desired)
    best = None
    best_score = -1
    for opt in options or []:
        olab = str(opt.get("label") or opt.get("value") or "").strip()
        if not olab:
            continue
        o_low = olab.lower()
        score = 0
        for i, alias in enumerate(cands):
            a = (alias or "").strip().lower()
            if not a:
                continue
            if o_low == a:
                score = max(score, 100 - i)
            elif o_low.startswith(a + " ") or o_low.startswith(a + ","):
                score = max(score, 90 - i)
            elif a in ("yes", "no") and (o_low == a or o_low.startswith(a + ",")):
                score = max(score, 92 - i)
            elif a in o_low and len(a) > 3:
                score = max(score, 70 - i)
        # SPONSORSHIP=No must not pick "Yes, I require sponsorship"
        if ftype == SPONSORSHIP and str(desired).lower() in ("no", "false"):
            if re.search(r"\byes\b.*require|will\s+require|need\s+sponsor", o_low):
                score = 0
            if re.search(
                r"will\s+not\s+require|do\s+not\s+require|don'?t\s+require|"
                r"no\s+sponsorship|^no$|"
                r"^no,\s*(i\s+will\s+not|i\s+do\s+not|i\s+don'?t)",
                o_low,
            ):
                score = max(score, 96)
        if ftype == WORK_AUTH and str(desired).lower() in ("yes", "true"):
            if re.search(r"\bno\b.*not\s+authorized|unauthorized", o_low):
                score = 0
            if o_low == "yes" or o_low.startswith("yes"):
                score = max(score, 95)
        if score > best_score:
            best_score = score
            best = opt
    if best_score <= 0:
        return None
    return best


def radio_already_matches_desired(
    ftype: str,
    desired: str,
    options: list[dict],
) -> bool:
    """ATS-010: True only when a checked radio matches the intended Yes/No polarity."""
    checked = [o for o in (options or []) if o.get("checked")]
    if not checked:
        return False
    want = pick_radio_option(ftype, desired, list(options or []))
    if not want:
        return False
    want_lab = str(want.get("label") or want.get("value") or "").strip().lower()
    want_val = str(want.get("value") or "").strip().lower()
    for o in checked:
        ol = str(o.get("label") or "").strip().lower()
        ov = str(o.get("value") or "").strip().lower()
        if want_lab and ol == want_lab:
            return True
        if want_val and ov and ov == want_val:
            return True
    # Wrong polarity stays checked → pick among checked-only fails or differs
    scored = pick_radio_option(ftype, desired, checked)
    if scored is None:
        return False
    sc_lab = str(scored.get("label") or scored.get("value") or "").strip().lower()
    return bool(sc_lab and want_lab and sc_lab == want_lab)


def pick_eeo_select_option(
    ftype: str, options: list[dict], *, desired: str | None = None
) -> dict | None:
    """Pick preferred dummy EEO option; Decline aliases are fallback only."""
    from field_map import DUMMY_PROFILE, build_value_map
    from gh_select import _score_option

    prefer = (desired or "").strip()
    if not prefer:
        try:
            prefer = str(build_value_map(DUMMY_PROFILE).get(ftype) or "")
        except Exception:
            prefer = ""
    if not prefer:
        prefer = "Decline to self identify"
    cands = [a.lower() for a in aliases_for(ftype, prefer)]
    best = None
    best_score = -1
    for opt in options or []:
        olab = str(opt.get("label") or opt.get("value") or "").strip()
        if not olab:
            continue
        o_low = olab.lower()
        # Skip empty / Select… placeholders
        if re.match(r"^select|^choose|^—|^-$", o_low):
            continue
        score = 0
        for i, a in enumerate(cands):
            if not a:
                continue
            sc = _score_option(olab, a)
            if sc:
                score = max(score, sc - i)
        # Preferred concrete answers outrank Decline when both match weakly
        if ftype == "GENDER" and re.search(r"\bmale\b|\bman\b", o_low):
            score = max(score, 95)
        if ftype == "VETERAN" and re.search(
            r"not a (protected )?veteran|i am not a veteran|\bno\b", o_low
        ):
            if "decline" not in o_low and "wish" not in o_low:
                score = max(score, 95)
        if ftype == "DISABILITY" and re.search(
            r"do not have a disability|don'?t have a disability|no disability|not disabled",
            o_low,
        ):
            score = max(score, 95)
        if ftype == "HISPANIC" and re.search(
            r"\bno\b|not hispanic|not latino",
            o_low,
        ):
            if "decline" not in o_low and "wish" not in o_low:
                score = max(score, 95)
        if ftype in ("LGBTQIA", "AGE_RANGE") and re.search(
            r"prefer not|decline|wish not|choose not",
            o_low,
        ):
            score = max(score, 92)
        if "decline" in o_low or "prefer not" in o_low or "wish not" in o_low:
            score = max(score, 70)  # fallback, not preferred
        if "do not want to answer" in o_low or "don't want to answer" in o_low:
            score = max(score, 68)
        if score > best_score:
            best_score = score
            best = opt
    if best_score <= 0:
        return None
    return best


def pick_eeo_radio_option(
    ftype: str,
    desired: str,
    options: list[dict],
) -> dict | None:
    """Pick EEO radio option (Gender/LGBTQIA/etc.) via scored aliases."""
    from gh_select import _score_option

    cands = aliases_for(ftype, desired)
    best = None
    best_score = -1
    for opt in options or []:
        olab = str(opt.get("label") or opt.get("value") or "").strip()
        if not olab:
            continue
        score = 0
        for i, alias in enumerate(cands):
            sc = _score_option(olab, alias)
            if sc:
                score = max(score, sc - i)
        if score > best_score:
            best_score = score
            best = opt
    if best_score < 55:
        return None
    return best


async def _lever_radio_checked(page, name: str, opt_value: str) -> bool:
    if not name or not opt_value:
        return False
    try:
        sel = (
            f"input[type=radio][name={_css_attr(name)}]"
            f"[value={_css_attr(opt_value)}]"
        )
        return bool(await page.locator(sel).first.is_checked())
    except Exception:
        return False


async def _click_lever_radio_input(page, name: str, opt_value: str) -> bool:
    if not name or not opt_value:
        return False
    sel = (
        f"input[type=radio][name={_css_attr(name)}]"
        f"[value={_css_attr(opt_value)}]"
    )
    loc = page.locator(sel).first
    try:
        await loc.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        await loc.check(timeout=2500, force=True)
        return True
    except Exception:
        try:
            await loc.click(timeout=2500, force=True)
            return True
        except Exception:
            return False


async def _click_lever_radio_label(
    page, name: str, opt_value: str, opt_label: str
) -> bool:
    if not name or not opt_value:
        return False
    sel = (
        f"input[type=radio][name={_css_attr(name)}]"
        f"[value={_css_attr(opt_value)}]"
    )
    loc = page.locator(sel).first
    try:
        inp_id = await loc.get_attribute("id")
        if inp_id:
            lab = page.locator(f"label[for={_css_attr(inp_id)}]").first
            if await lab.count() > 0:
                await lab.click(timeout=2500, force=True)
                return True
    except Exception:
        pass
    try:
        wrap = loc.locator("xpath=ancestor::label[1]")
        if await wrap.count() > 0:
            await wrap.first.click(timeout=2500, force=True)
            return True
    except Exception:
        pass
    text = (opt_label or "").strip()
    if text and len(text) <= 48:
        try:
            lab = page.locator("label").filter(
                has_text=re.compile(re.escape(text[:40]), re.I)
            )
            if await lab.count() > 0:
                await lab.first.click(timeout=2500, force=True)
                return True
        except Exception:
            pass
    return False


async def _click_and_verify_lever_radio(
    page,
    name: str,
    opt_value: str,
    opt_label: str,
    *,
    label_first: bool = False,
) -> tuple[bool, str]:
    """Click radio input or label; verify checked. One strategy order per call."""
    order = ("label", "input") if label_first else ("input", "label")
    last = "miss"
    for mode in order:
        if mode == "input":
            await _click_lever_radio_input(page, name, opt_value)
        else:
            await _click_lever_radio_label(page, name, opt_value, opt_label)
        last = mode
        if await _lever_radio_checked(page, name, opt_value):
            return True, mode
    return False, last


async def fill_lever_widgets(
    page, values: dict[str, Any], *, report: dict | None = None
) -> list[dict]:
    """Fill Lever WORK_AUTH / SPONSORSHIP radios + EEO selects + extra URL.

    Safe to call when CAPTCHA is present at page bottom — only touches
    screening/EEO controls above the fold. Dummy values only.
    """
    results: list[dict] = []
    try:
        scanned = await page.evaluate(_LEVER_SCAN_JS)
    except Exception as e:
        return [
            {
                "ok": False,
                "reason": f"lever_scan_failed:{e}"[:120],
                "via": "lever_widgets",
                "flash_candidate": False,
            }
        ]
    if not isinstance(scanned, list):
        return []

    filled_types: set[str] = set()

    for row in scanned:
        if not isinstance(row, dict):
            continue
        kind = row.get("kind")
        label = str(row.get("label") or "")
        name = str(row.get("name") or "")
        ftype = classify_lever_question(label, name=name)
        if not ftype:
            # Unclassified unanswered radios → Flash leftover (do not silent-skip).
            # URL / card text still fall through: company links such as
            # urls[Other] ("Utility Global") do not classify, and the early
            # continue was leaving them blank (vision FAIL_BLANK).
            if kind == "radio" and not row.get("anyChecked"):
                results.append(
                    {
                        "ok": False,
                        "verified": False,
                        "type": None,
                        "label": label[:80],
                        "name": name[:80],
                        "via": "lever_widgets",
                        "reason": "unanswered_radio_group",
                        "flash_candidate": True,
                    }
                )
                continue
            if kind not in ("url", "text", "textarea"):
                continue
        if ftype in filled_types and ftype != PORTFOLIO:
            continue

        if kind == "gh_select" and ftype == HOW_HEARD:
            shown = str(row.get("shown") or "").strip()
            if not row.get("placeholderish") and shown:
                try:
                    from fill_verify import how_heard_candidates

                    for cand in how_heard_candidates(values):
                        if cand and cand.lower() in shown.lower():
                            filled_types.add(HOW_HEARD)
                            results.append(
                                {
                                    "ok": True,
                                    "verified": True,
                                    "type": HOW_HEARD,
                                    "label": label[:80],
                                    "via": "lever_widgets",
                                    "reason": "already_correct",
                                    "value": shown[:120],
                                    "readback": shown[:120],
                                    "mode": "gh_select",
                                }
                            )
                            break
                except Exception:
                    pass
                if HOW_HEARD in filled_types:
                    continue
            try:
                from fill_verify import how_heard_candidates
                from gh_select import fill_gh_select

                hh_val = str(values.get(HOW_HEARD) or "LinkedIn")
                cands = how_heard_candidates(values)
                res = await fill_gh_select(
                    page,
                    label,
                    hh_val,
                    field_type=HOW_HEARD,
                    aliases=cands,
                    report=report,
                )
            except Exception as e:
                results.append(
                    {
                        "ok": False,
                        "type": HOW_HEARD,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": f"how_heard_failed:{e}"[:100],
                        "flash_candidate": True,
                        "mode": "gh_select",
                    }
                )
                continue
            ok = bool(res.get("ok") and res.get("verified"))
            results.append(
                {
                    "ok": ok,
                    "verified": ok,
                    "type": HOW_HEARD,
                    "label": label[:80],
                    "via": "lever_widgets",
                    "value": str(res.get("value") or hh_val)[:120],
                    "readback": str(
                        res.get("readback") or res.get("shown") or res.get("picked") or ""
                    )[:120],
                    "picked": str(res.get("picked") or "")[:120],
                    "mode": "gh_select",
                    "reason": res.get("error") or ("committed" if ok else "multiselect_uncommitted"),
                    "flash_candidate": not ok,
                    "aliases_tried": res.get("aliases_tried"),
                }
            )
            if ok:
                filled_types.add(HOW_HEARD)
            continue

        if kind == "radio" and ftype in (WORK_AUTH, SPONSORSHIP):
            desired = str(values.get(ftype) or ("Yes" if ftype == WORK_AUTH else "No"))
            # ATS-010: already_checked only when checked radio matches desired polarity
            if row.get("anyChecked") and radio_already_matches_desired(
                ftype, desired, list(row.get("options") or [])
            ):
                filled_types.add(ftype)
                results.append(
                    {
                        "ok": True,
                        "verified": True,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": "already_checked",
                        "value": values.get(ftype),
                    }
                )
                continue
            pick = pick_radio_option(ftype, desired, list(row.get("options") or []))
            if not pick:
                results.append(
                    {
                        "ok": False,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": "no_matching_radio",
                        "flash_candidate": True,
                    }
                )
                continue
            opt_label = str(pick.get("label") or pick.get("value") or "")
            opt_value = str(pick.get("value") or "")
            verified, mode = await _click_and_verify_lever_radio(
                page, name, opt_value, opt_label, label_first=False
            )
            if not verified:
                verified, mode = await _click_and_verify_lever_radio(
                    page, name, opt_value, opt_label, label_first=True
                )
            results.append(
                {
                    "ok": verified,
                    "verified": verified,
                    "type": ftype,
                    "label": label[:80],
                    "via": "lever_widgets",
                    "value": desired,
                    "readback": opt_label[:80],
                    "picked": opt_label[:80],
                    "mode": "radio",
                    "click_mode": mode,
                    "flash_candidate": not verified,
                    "reason": "radio_verified" if verified else "radio_unchecked_left",
                }
            )
            if verified:
                filled_types.add(ftype)
            continue

        if kind == "radio" and ftype in _EEO_TYPES:
            if ftype == LGBTQIA and not str(values.get(LGBTQIA) or "").strip():
                results.append(
                    {
                        "ok": False,
                        "verified": False,
                        "type": LGBTQIA,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": "lgbtqia_no_value",
                        "flash_candidate": True,
                    }
                )
                continue
            desired_eeo = str(values.get(ftype) or "")
            if row.get("anyChecked"):
                want = pick_eeo_radio_option(
                    ftype, desired_eeo, list(row.get("options") or [])
                )
                checked = [o for o in (row.get("options") or []) if o.get("checked")]
                already_ok = False
                if want and checked:
                    want_lab = str(want.get("label") or want.get("value") or "").strip().lower()
                    want_val = str(want.get("value") or "").strip().lower()
                    for o in checked:
                        ol = str(o.get("label") or "").strip().lower()
                        ov = str(o.get("value") or "").strip().lower()
                        if (want_lab and ol == want_lab) or (want_val and ov == want_val):
                            already_ok = True
                            break
                if already_ok:
                    filled_types.add(ftype)
                    results.append(
                        {
                            "ok": True,
                            "verified": True,
                            "type": ftype,
                            "label": label[:80],
                            "via": "lever_widgets",
                            "reason": "already_checked",
                            "value": desired_eeo,
                        }
                    )
                    continue
            pick = pick_eeo_radio_option(
                ftype, desired_eeo, list(row.get("options") or [])
            )
            if not pick:
                results.append(
                    {
                        "ok": False,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": "no_eeo_radio_option",
                        "flash_candidate": True,
                    }
                )
                continue
            opt_label = str(pick.get("label") or pick.get("value") or "")
            opt_value = str(pick.get("value") or "")
            verified, mode = await _click_and_verify_lever_radio(
                page, name, opt_value, opt_label, label_first=False
            )
            if not verified:
                verified, mode = await _click_and_verify_lever_radio(
                    page, name, opt_value, opt_label, label_first=True
                )
            results.append(
                {
                    "ok": verified,
                    "verified": verified,
                    "type": ftype,
                    "label": label[:80],
                    "via": "lever_widgets",
                    "value": desired_eeo,
                    "readback": opt_label[:80],
                    "picked": opt_label[:80],
                    "mode": "radio",
                    "click_mode": mode,
                    "flash_candidate": not verified,
                    "reason": "eeo_radio_verified" if verified else "radio_unchecked_left",
                }
            )
            if verified:
                filled_types.add(ftype)
            continue

        if kind in ("text", "textarea"):
            # Classify from label; restrict ADDRESS_CITY to explicit home/current city
            ftype_text = classify_lever_question(label, name=name)
            if kind == "textarea" and not ftype_text:
                ftype_text, _ = classify_field(
                    {"label": label, "name": name, "type": "textarea"}
                )
            if ftype_text == ADDRESS_CITY and not re.search(
                r"home[\s_-]*city|current[\s_-]*city", label, re.I
            ):
                ftype_text = None
            if ftype_text in filled_types:
                continue
            if ftype_text not in (WORKED_HERE_BEFORE, ADDRESS_CITY):
                continue
            ftype = ftype_text
            if ftype == WORKED_HERE_BEFORE:
                desired = str(values.get(WORKED_HERE_BEFORE) or "No")
            else:
                desired = str(
                    values.get(ADDRESS_CITY)
                    or values.get("LOCATION")
                    or "Springfield"
                ).split(",")[0].strip()
            existing = str(row.get("value") or "").strip()
            if existing and (
                desired.lower() in existing.lower()
                or existing.lower() in desired.lower()
            ):
                if value_ok_for_field_shape(existing, label=label, ftype=ftype):
                    filled_types.add(ftype)
                    results.append(
                        {
                            "ok": True,
                            "verified": True,
                            "type": ftype,
                            "label": label[:80],
                            "via": "lever_widgets",
                            "reason": "already_correct",
                            "value": existing[:80],
                            "readback": existing[:80],
                        }
                    )
                    continue
            if not value_ok_for_field_shape(desired, label=label, ftype=ftype):
                results.append(
                    {
                        "ok": False,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": "crossfill_shape_rejected",
                        "flash_candidate": True,
                    }
                )
                continue
            sel_css = str(row.get("selector") or "")
            if not sel_css and name:
                tag = "textarea" if kind == "textarea" else "input"
                sel_css = f'{tag}[name={_css_attr(name)}]:visible'
            if not sel_css:
                continue
            try:
                loc = page.locator(sel_css).first
                if await loc.count() == 0:
                    results.append(
                        {
                            "ok": False,
                            "type": ftype,
                            "label": label[:80],
                            "via": "lever_widgets",
                            "reason": "text_selector_missing",
                            "flash_candidate": True,
                        }
                    )
                    continue
                await loc.fill(desired[:200], timeout=4000)
                readback = (await loc.input_value() or "").strip()
                ok = bool(readback) and (
                    desired.lower() in readback.lower()
                    or readback.lower() in desired.lower()
                )
                results.append(
                    {
                        "ok": ok,
                        "verified": ok,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "value": desired[:80],
                        "readback": readback[:80],
                        "selector": sel_css,
                        "mode": kind,
                        "flash_candidate": not ok,
                    }
                )
                if ok:
                    filled_types.add(ftype)
            except Exception as e:
                results.append(
                    {
                        "ok": False,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": f"text_fill_failed:{e}"[:100],
                        "flash_candidate": True,
                    }
                )
            continue

        # Other radio groups (unclassified or non-auth): promote if unanswered
        if kind == "radio" and not row.get("anyChecked"):
            results.append(
                {
                    "ok": False,
                    "verified": False,
                    "type": ftype,  # may be None for unclassified
                    "label": label[:80],
                    "name": name[:80],
                    "via": "lever_widgets",
                    "reason": "unanswered_radio_group",
                    "flash_candidate": True,
                }
            )
            continue

        if kind == "select" and ftype in _EEO_TYPES:
            desired_eeo = str(values.get(ftype) or "")
            if not row.get("placeholderish") and row.get("shown"):
                shown = str(row.get("shown") or "")
                # Skip only when already matches preferred dummy answer
                already_ok = False
                if desired_eeo:
                    for a in aliases_for(ftype, desired_eeo)[:6]:
                        if a and a.lower() in shown.lower():
                            already_ok = True
                            break
                if already_ok:
                    filled_types.add(ftype)
                    results.append(
                        {
                            "ok": True,
                            "verified": True,
                            "type": ftype,
                            "label": label[:80],
                            "via": "lever_widgets",
                            "reason": "already_correct",
                            "value": shown,
                            "readback": shown,
                        }
                    )
                    continue
            pick = pick_eeo_select_option(
                ftype, list(row.get("options") or []), desired=desired_eeo
            )
            if not pick:
                results.append(
                    {
                        "ok": False,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": "no_eeo_option",
                        "flash_candidate": True,
                    }
                )
                continue
            opt_label = str(pick.get("label") or "")
            opt_value = str(pick.get("value") or "")
            sel_css = ""
            if row.get("id"):
                sel_css = f"select#{row['id']}"
            elif name:
                sel_css = f"select[name={_css_attr(name)}]"
            else:
                results.append(
                    {
                        "ok": False,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": "select_no_selector",
                        "flash_candidate": True,
                    }
                )
                continue
            try:
                loc = page.locator(sel_css).first
                try:
                    await loc.select_option(label=opt_label)
                except Exception:
                    await loc.select_option(value=opt_value)
                readback = await loc.evaluate(
                    "el => (el.options[el.selectedIndex]||{}).text || el.value || ''"
                )
                verified = bool(
                    readback
                    and (
                        "decline" in str(readback).lower()
                        or "prefer not" in str(readback).lower()
                        or opt_label[:12].lower() in str(readback).lower()
                    )
                )
                results.append(
                    {
                        "ok": verified,
                        "verified": verified,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "value": opt_label[:120],
                        "readback": str(readback)[:120],
                        "mode": "select",
                        "selector": sel_css,
                        "flash_candidate": not verified,
                    }
                )
                if verified:
                    filled_types.add(ftype)
            except Exception as e:
                results.append(
                    {
                        "ok": False,
                        "type": ftype,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": f"select_failed:{e}"[:100],
                        "flash_candidate": True,
                    }
                )
            continue

        if kind == "url" and row.get("empty"):
            # Company-specific link (e.g. "Utility Global") — use portfolio URL
            url_val = str(values.get(PORTFOLIO) or values.get("PORTFOLIO") or "").strip()
            if not url_val:
                continue
            # Only if label looks like a link ask (not LinkedIn already packed)
            if re.search(r"linkedin|github|twitter|email|phone", label, re.I):
                continue
            if not (
                re.search(r"http|url|website|link|profile|utility", label, re.I)
                or re.search(r"url|website|link", name, re.I)
            ):
                continue
            sel_css = ""
            if row.get("id"):
                sel_css = f"#{row['id']}"
            elif name:
                sel_css = f"input[name={_css_attr(name)}]"
            else:
                continue
            try:
                loc = page.locator(sel_css).first
                try:
                    existing = (await loc.input_value() or "").strip()
                except Exception:
                    existing = ""
                if existing and url_val[:12] in existing:
                    results.append(
                        {
                            "ok": True,
                            "verified": True,
                            "type": PORTFOLIO,
                            "label": label[:80] or "custom_link",
                            "via": "lever_widgets",
                            "value": url_val[:120],
                            "readback": existing[:120],
                            "selector": sel_css,
                            "reason": "already_correct_skip",
                            "skipped_already_correct": True,
                        }
                    )
                    continue
                await loc.fill(url_val[:200])
                readback = await loc.input_value()
                ok = bool(readback and url_val[:12] in readback)
                results.append(
                    {
                        "ok": ok,
                        "verified": ok,
                        "type": PORTFOLIO,
                        "label": label[:80] or "custom_link",
                        "via": "lever_widgets",
                        "value": url_val[:120],
                        "readback": (readback or "")[:120],
                        "selector": sel_css,
                        "flash_candidate": not ok,
                    }
                )
            except Exception as e:
                results.append(
                    {
                        "ok": False,
                        "type": PORTFOLIO,
                        "label": label[:80],
                        "via": "lever_widgets",
                        "reason": f"url_fill_failed:{e}"[:100],
                        "flash_candidate": True,
                    }
                )

    try:
        from fill_contract import finalize_widget_rows

        results = await finalize_widget_rows(
            page, report, results, via="lever_widgets"
        )
    except Exception:
        pass
    return results


def _css_attr(value: str) -> str:
    """Quote a CSS attribute value safely."""
    s = str(value or "")
    if "'" not in s:
        return f"'{s}'"
    if '"' not in s:
        return f'"{s}"'
    return '"' + s.replace('"', '\\"') + '"'


def self_test() -> None:
    """Pure unit checks (no browser)."""
    assert classify_lever_question(
        "Are you legally authorized to work in the United States for any employer?"
    ) == WORK_AUTH
    assert classify_lever_question(
        "Will you now or in the future require sponsorship for employment visa status?"
    ) == SPONSORSHIP
    assert classify_lever_question("Gender", name="eeo[gender]") == GENDER
    assert classify_lever_question("Race / Ethnicity") == RACE
    assert classify_lever_question("Veteran Status") == VETERAN

    yes = pick_radio_option(
        WORK_AUTH,
        "Yes",
        [{"label": "Yes", "value": "Yes"}, {"label": "No", "value": "No"}],
    )
    assert yes and yes["label"] == "Yes"
    no = pick_radio_option(
        SPONSORSHIP,
        "No",
        [
            {"label": "Yes, I will require sponsorship", "value": "Yes"},
            {"label": "No", "value": "No"},
        ],
    )
    assert no and no["label"] == "No"
    # Must not pick the Yes-require option for SPONSORSHIP=No
    bad = pick_radio_option(
        SPONSORSHIP,
        "No",
        [{"label": "Yes, I will require sponsorship", "value": "Yes"}],
    )
    assert bad is None
    # Trap starts with "No," — must not win for SPONSORSHIP=No
    trap = pick_radio_option(
        SPONSORSHIP,
        "No",
        [{"label": "No, I will require visa sponsorship", "value": "No"}],
    )
    assert trap is None

    # ATS-010: already_checked polarity
    wrong = [
        {"label": "Yes, I will require sponsorship", "value": "Yes", "checked": True},
        {"label": "No", "value": "No", "checked": False},
    ]
    assert radio_already_matches_desired(SPONSORSHIP, "No", wrong) is False
    right = [
        {"label": "Yes, I will require sponsorship", "value": "Yes", "checked": False},
        {"label": "No", "value": "No", "checked": True},
    ]
    assert radio_already_matches_desired(SPONSORSHIP, "No", right) is True

    male = pick_eeo_select_option(
        GENDER,
        [
            {"label": "Select...", "value": ""},
            {"label": "Male", "value": "Male"},
            {"label": "Decline to self-identify", "value": "Decline"},
        ],
    )
    assert male and male["label"].lower() == "male"
    # FILL2-001: Male must not match Female via substring
    not_female = pick_eeo_select_option(
        GENDER,
        [
            {"label": "Female", "value": "Female"},
            {"label": "Male", "value": "Male"},
        ],
    )
    assert not_female and not_female["label"].lower() == "male"
    lgbtq = pick_eeo_radio_option(
        LGBTQIA,
        "Prefer not to disclose",
        [
            {"label": "Yes", "value": "Yes"},
            {"label": "No", "value": "No"},
            {"label": "Prefer not to disclose", "value": "Prefer not"},
        ],
    )
    assert lgbtq and "prefer not" in lgbtq["label"].lower()
    assert (
        classify_lever_question("Do you identify as part of the LGBTQIA+ community?")
        == LGBTQIA
    )
    assert (
        classify_lever_question("How did you hear about this position?") == HOW_HEARD
    )
    assert classify_lever_question("Pronouns", name="pronouns") == PRONOUNS
    pron = pick_eeo_radio_option(
        PRONOUNS,
        "Prefer not to say",
        [
            {"label": "He/him", "value": "He/him"},
            {"label": "She/her", "value": "She/her"},
            {"label": "Prefer not to say", "value": "Prefer not to say"},
        ],
    )
    assert pron and "prefer not" in pron["label"].lower()
    # Decline is fallback when preferred label absent
    dec = pick_eeo_select_option(
        GENDER,
        [
            {"label": "Select...", "value": ""},
            {"label": "Decline to self-identify", "value": "Decline"},
            {"label": "Female", "value": "Female"},
        ],
    )
    assert dec and "decline" in dec["label"].lower()
    print("lever_widgets.self_test: OK")


if __name__ == "__main__":
    self_test()
