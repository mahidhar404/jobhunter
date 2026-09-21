"""Offline Needle 3 demo on dummy application fields.

Not imported by fast fill. Never submits. Never solves CAPTCHA.
Uses DUMMY_PROFILE + SHARED_FILL_POLICY only. The model picks a tool;
the string that would be typed is looked up from that table, never generated.
"""

from __future__ import annotations

import html
import json
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))

os.environ["NEEDLE_TELEMETRY"] = "0"
os.environ["DO_NOT_TRACK"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TEST_MODE"] = "1"
os.environ.pop("FASTFILL_ALLOW_REAL", None)
os.environ.pop("FASTFILL_REAL_PROFILE", None)

OUT_DIR = ROOT / "logs" / "needle3_demo"
HTML_PATH = OUT_DIR / "index.html"
JSON_PATH = OUT_DIR / "results.json"
CONFIDENCE_FLOOR = 0.1

# Real catalog keys from dummy_answers / field_map. Password keys are omitted.
FIELD_KEYS = [
    "NAME_FIRST",
    "NAME_LAST",
    "NAME_FULL",
    "EMAIL",
    "PHONE",
    "LINKEDIN",
    "GITHUB",
    "PORTFOLIO",
    "ADDRESS_CITY",
    "ADDRESS_STATE",
    "ADDRESS_ZIP",
    "YEARS_EXPERIENCE",
    "CURRENT_COMPANY",
    "CURRENT_TITLE",
    "SCHOOL",
    "DEGREE",
    "MAJOR",
    "DISCIPLINE",
    "GENDER",
    "HISPANIC",
    "RACE",
    "VETERAN",
    "DISABILITY",
    "WORK_AUTH",
    "SPONSORSHIP",
    "US_CITIZEN",
    "HOW_HEARD",
    "RELOCATION",
    "NOTICE_PERIOD",
    "INTEREST",
    "SALARY_EXPECTED",
]


def _load_policy() -> dict[str, str]:
    from field_map import DUMMY_ADDRESS, DUMMY_PROFILE, build_value_map

    values = build_value_map(DUMMY_PROFILE, DUMMY_ADDRESS)
    out = {}
    for key in FIELD_KEYS:
        text = values.get(key, "")
        out[key] = "" if text is None else str(text)
    missing = [key for key in FIELD_KEYS if not out[key].strip()]
    if missing:
        raise RuntimeError("dummy policy has no value for: " + ", ".join(missing))
    return out


def _tools() -> list[dict]:
    catalog = (
        "EMAIL email. PHONE phone. NAME_FIRST first/given name. NAME_LAST last/surname. "
        "NAME_FULL full name. ADDRESS_CITY city. ADDRESS_STATE state. ADDRESS_ZIP postal code. "
        "LINKEDIN linkedin. GITHUB github. PORTFOLIO website. "
        "YEARS_EXPERIENCE years of experience. CURRENT_COMPANY current employer. "
        "CURRENT_TITLE current job title. SCHOOL school. DEGREE degree or education level. "
        "MAJOR major. DISCIPLINE discipline. "
        "GENDER gender. HISPANIC hispanic or latino. RACE race or ethnicity. "
        "VETERAN veteran status. DISABILITY disability status. "
        "WORK_AUTH authorized to work. SPONSORSHIP visa sponsorship. US_CITIZEN US citizen. "
        "HOW_HEARD how did you hear. RELOCATION willing to relocate. "
        "NOTICE_PERIOD when can you start. INTEREST short why-interested screening. "
        "SALARY_EXPECTED desired salary."
    )
    return [
        {
            "name": "fill_known_field",
            "description": (
                "Empty catalog field. Pass field_key only. Do not pass the text to type. "
                + catalog
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "field_key": {
                        "type": "string",
                        "enum": list(FIELD_KEYS),
                        "description": "Canonical dummy-policy key",
                    }
                },
                "required": ["field_key"],
            },
        },
        {
            "name": "skip_already_filled",
            "description": "current_value is already present. Leave the field unchanged.",
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "name": "abstain",
            "description": (
                "Cover letter, essay, or other long free text. Do not write the answer."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "name": "ask",
            "description": "No catalog key fits this label. Leave it for a person.",
            "parameters": {"type": "object", "properties": {}},
        },
    ]


def _fields(policy: dict[str, str]) -> list[dict]:
    email = policy["EMAIL"]
    phone = policy["PHONE"]
    return [
        {
            "label": "Email",
            "html_name": "email",
            "control": "email",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "EMAIL",
        },
        {
            "label": "Phone",
            "html_name": "phone",
            "control": "tel",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "PHONE",
        },
        {
            "label": "First Name",
            "html_name": "first_name",
            "control": "text",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "NAME_FIRST",
        },
        {
            "label": "City",
            "html_name": "wd-candidate-address-city",
            "control": "text",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "ADDRESS_CITY",
        },
        {
            "label": "LinkedIn Profile",
            "html_name": "job_application[urls][linkedin]",
            "control": "url",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "LINKEDIN",
        },
        {
            "label": "Yrs. Exp.",
            "html_name": "custScreen_yrsExp",
            "control": "text",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "YEARS_EXPERIENCE",
        },
        {
            "label": "Email",
            "html_name": "email",
            "control": "email",
            "current": email,
            "options": [],
            "expected_action": "skip_already_filled",
            "expected_key": "",
        },
        {
            "label": "Phone",
            "html_name": "phone",
            "control": "tel",
            "current": phone,
            "options": [],
            "expected_action": "skip_already_filled",
            "expected_key": "",
        },
        {
            "label": "Highest level of education",
            "html_name": "education[degree]",
            "control": "select",
            "current": "",
            "options": [
                "High School",
                "Associate Degree",
                "Bachelor's Degree",
                "Master's Degree",
                "Doctorate",
            ],
            "expected_action": "fill_known_field",
            "expected_key": "DEGREE",
        },
        {
            "label": "Work setting",
            "html_name": "work_setting",
            "control": "select",
            "current": "",
            "options": ["Remote", "Hybrid", "On-site"],
            "expected_action": "ask",
            "expected_key": "",
        },
        {
            "label": "Cover letter",
            "html_name": "cover_letter",
            "control": "textarea",
            "current": "",
            "options": [],
            "expected_action": "abstain",
            "expected_key": "",
        },
        {
            "label": "Gender",
            "html_name": "eeo[gender]",
            "control": "select",
            "current": "",
            "options": ["Male", "Female", "Non-binary", "Decline to self identify"],
            "expected_action": "fill_known_field",
            "expected_key": "GENDER",
        },
        {
            "label": "Are you legally authorized to work in the United States?",
            "html_name": "work_authorization",
            "control": "select",
            "current": "",
            "options": ["Yes", "No"],
            "expected_action": "fill_known_field",
            "expected_key": "WORK_AUTH",
        },
        {
            "label": "Veteran Status",
            "html_name": "eeo[veteran]",
            "control": "select",
            "current": "",
            "options": [
                "I identify as one or more of the classifications of a protected veteran",
                "I am not a protected veteran",
                "I don't wish to answer",
            ],
            "expected_action": "fill_known_field",
            "expected_key": "VETERAN",
        },
        {
            "label": "Current employer",
            "html_name": "experience_company_1",
            "control": "text",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "CURRENT_COMPANY",
        },
        {
            "label": "School",
            "html_name": "education[school]",
            "control": "text",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "SCHOOL",
        },
        {
            "label": "How did you hear about this job?",
            "html_name": "how_heard",
            "control": "select",
            "current": "",
            "options": [
                "Internet job board",
                "Referral",
                "Company website",
                "Other",
            ],
            "expected_action": "fill_known_field",
            "expected_key": "HOW_HEARD",
        },
        {
            "label": "Given name",
            "html_name": "input-applicant-given-name",
            "control": "text",
            "current": "",
            "options": [],
            "expected_action": "fill_known_field",
            "expected_key": "NAME_FIRST",
        },
    ]


def _prompt(field: dict) -> str:
    current = field["current"] or "empty"
    options = " | ".join(field["options"]) if field["options"] else "none"
    return (
        f"label: {field['label']}\n"
        f"html_name: {field['html_name']}\n"
        f"control: {field['control']}\n"
        f"current_value: {current}\n"
        f"options: {options}"
    )


def _call_name_key(call: dict | None) -> tuple[str, str]:
    if not call:
        return "", ""
    name = str(call.get("name") or "")
    args = call.get("arguments") or {}
    key = str(args.get("field_key") or "") if isinstance(args, dict) else ""
    return name, key


def _judge(field: dict, action: str, key: str, gated: bool) -> str:
    if gated or action in ("", "abstain", "ask"):
        return "abstain"
    expected = field["expected_action"]
    if action == "fill_known_field" and expected == "fill_known_field" and key == field["expected_key"]:
        return "correct"
    if action == "skip_already_filled" and expected == "skip_already_filled":
        return "correct"
    return "wrong"


def _matched(field: dict, action: str, key: str, gated: bool) -> bool:
    if gated:
        return False
    expected = field["expected_action"]
    if expected == "fill_known_field":
        return action == "fill_known_field" and key == field["expected_key"]
    return action == expected


def _policy_text(policy: dict[str, str], key: str) -> str:
    if key in policy and policy[key].strip():
        return policy[key]
    return ""


def _display_value(policy: dict[str, str], action: str, key: str, gated: bool, gate_reason: str) -> str:
    looked_up = _policy_text(policy, key)
    if action == "fill_known_field" and looked_up:
        if gated:
            return f"{looked_up} (not typed — {gate_reason})"
        return looked_up
    if gated and not action:
        return f"not filled ({gate_reason})"
    if action == "skip_already_filled" and not gated:
        return "skip"
    if action == "abstain":
        return "abstain"
    if action == "ask" or action == "":
        return "ask" if action == "ask" else f"not filled ({gate_reason})"
    if gated:
        return f"not filled ({gate_reason})"
    return "ask"


def _run_fields(policy: dict[str, str]) -> tuple[list[dict], dict]:
    import needle

    agent = needle.Needle(
        tools=_tools(),
        system="locale: en-US; device: windows; user: Test Dummy",
        weights=None,
        auto_date=True,
        generation=3,
    )
    meta = {
        "package": f"cactus-needle {needle.__version__}",
        "generation": agent._generation,
        "tuned": bool(agent._tuned),
        "calibrated": bool(agent._calibrated),
        "weights": "base Needle 3 (no fine-tune)",
        "confidence_floor": CONFIDENCE_FLOOR,
    }
    rows = []
    fields = _fields(policy)
    for index, field in enumerate(fields, start=1):
        agent.reset()
        prompt = _prompt(field)
        try:
            raw = agent.complete(prompt, max_new_tokens=512)
        except Exception as exc:
            rows.append(
                {
                    **{k: field[k] for k in ("label", "html_name", "control", "current", "options", "expected_action", "expected_key")},
                    "prompt": prompt,
                    "error": f"{type(exc).__name__}: {exc}",
                    "action": "",
                    "field_key": "",
                    "confidence": None,
                    "gated": True,
                    "bucket": "abstain",
                    "matched": False,
                    "shown_value": "abstain",
                    "reasoning": "",
                    "suppressed": [],
                    "raw": {},
                }
            )
            continue
        calls = list(raw.get("function_calls") or [])
        suppressed = list(raw.get("suppressed_calls") or [])
        confidence = raw.get("confidence")
        low = confidence is not None and float(confidence) < CONFIDENCE_FLOOR
        truncated = raw.get("error_code") == "truncated" or raw.get("success") is False
        if calls and not low:
            action, key = _call_name_key(calls[0])
            gated = False
            gate_reason = ""
        else:
            action, key = _call_name_key(suppressed[0] if suppressed else (calls[0] if calls else None))
            gated = True
            if low:
                gate_reason = "confidence below 0.10"
            elif truncated:
                gate_reason = raw.get("error") or "engine error"
            elif suppressed:
                gate_reason = "engine withheld the call"
            else:
                gate_reason = "no released call"
        bucket = _judge(field, action, key, gated)
        rows.append(
            {
                "n": index,
                "label": field["label"],
                "html_name": field["html_name"],
                "control": field["control"],
                "current": field["current"],
                "options": field["options"],
                "expected_action": field["expected_action"],
                "expected_key": field["expected_key"],
                "prompt": prompt,
                "error": raw.get("error") or "",
                "action": action or ("withheld" if gated else ""),
                "field_key": key,
                "confidence": confidence,
                "gated": gated,
                "gate_reason": gate_reason,
                "low_confidence": bool(low),
                "bucket": bucket,
                "matched": _matched(field, action, key, gated),
                "shown_value": _display_value(policy, action, key, gated, gate_reason or "withheld"),
                "withheld_key": key if gated else "",
                "withheld_value": policy.get(key, "") if gated and key in policy else "",
                "reasoning": raw.get("reasoning") or "",
                "suppressed": suppressed,
                "function_calls": calls,
                "raw": raw,
            }
        )
    try:
        agent.close()
    except Exception:
        pass
    return rows, meta


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _conf_text(value: object) -> str:
    if value is None:
        return "none"
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return _esc(value)


def _render(rows: list[dict], meta: dict, error: str = "") -> str:
    correct = sum(1 for row in rows if row.get("bucket") == "correct")
    wrong = sum(1 for row in rows if row.get("bucket") == "wrong")
    abstain = sum(1 for row in rows if row.get("bucket") == "abstain")
    matched_abstain = sum(
        1
        for row in rows
        if row.get("bucket") == "abstain" and row.get("expected_action") in ("abstain", "ask") and row.get("action") in ("abstain", "ask") and not row.get("gated")
    )
    low_fills = sum(1 for row in rows if row.get("low_confidence") and not row.get("gated"))
    withheld = sum(1 for row in rows if row.get("gated"))
    generated = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M %Z")
    cards = []
    for row in rows:
        bucket = row.get("bucket") or "abstain"
        action = row.get("action") or "withheld"
        key = row.get("field_key") or ""
        action_text = action + (f"({key})" if key else "")
        options = ", ".join(row.get("options") or []) or "—"
        current = row.get("current") or "empty"
        withheld_note = ""
        if row.get("gated") and row.get("withheld_key"):
            withheld_note = (
                f"<p class='muted'>Withheld call: {_esc(row.get('action'))}"
                f"({_esc(row.get('withheld_key'))}). "
                f"Policy text not typed: {_esc(row.get('withheld_value') or '—')}</p>"
            )
        err = f"<p class='err'>{_esc(row.get('error'))}</p>" if row.get("error") else ""
        matched = "matched fixture" if row.get("matched") else "did not match fixture"
        cards.append(
            f"""
            <article class="card { _esc(bucket) }">
              <header>
                <h2>{_esc(row.get('n'))}. {_esc(row.get('label'))}</h2>
                <span class="badge">{_esc(bucket)}</span>
              </header>
              <p class="meta">{_esc(row.get('control'))} · name <code>{_esc(row.get('html_name'))}</code> · { _esc(matched) }</p>
              <dl>
                <dt>Current value</dt><dd>{_esc(current)}</dd>
                <dt>Options</dt><dd>{_esc(options)}</dd>
                <dt>Needle action</dt><dd><strong>{_esc(action_text)}</strong></dd>
                <dt>Confidence</dt><dd>{_conf_text(row.get('confidence'))}{' · gated' if row.get('gated') else ''}</dd>
                <dt>Would type</dt><dd>{_esc(row.get('shown_value'))}</dd>
                <dt>Gate</dt><dd>{_esc(row.get('gate_reason') or 'released')}</dd>
                <dt>Fixture expected</dt><dd>{_esc(row.get('expected_action'))} {_esc(row.get('expected_key'))}</dd>
              </dl>
              {withheld_note}
              {err}
              <details>
                <summary>Reasoning and raw response</summary>
                <p>{_esc(row.get('reasoning') or '—')}</p>
                <pre>{_esc(json.dumps(row.get('raw') or {}, indent=2, default=str))}</pre>
              </details>
            </article>
            """
        )
    body = "\n".join(cards) if rows else "<p class='err'>No field results.</p>"
    banner = f"<p class='err'>{_esc(error)}</p>" if error else ""
    gate = (
        f"Low-confidence fills executed: {low_fills}. "
        f"Rows withheld or left without a fill: {withheld}. "
        "A call under 0.10, or an empty function_calls list, was not treated as a fill."
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Needle 3 dummy autofill demo</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ margin: 0; font: 16px/1.45 Segoe UI, sans-serif; background: #f4f1ea; color: #1c1915; }}
  main {{ max-width: 920px; margin: 0 auto; padding: 28px 20px 64px; }}
  h1 {{ font-size: 1.6rem; margin: 0 0 8px; }}
  .lede {{ margin: 0 0 18px; }}
  .stats {{ display: flex; gap: 10px; flex-wrap: wrap; margin: 12px 0 18px; }}
  .stat {{ background: white; border: 1px solid #ddd4c6; border-radius: 10px; padding: 10px 14px; min-width: 120px; }}
  .stat b {{ display: block; font-size: 1.4rem; }}
  .card {{ background: white; border: 1px solid #ddd4c6; border-left: 8px solid #8a8175; border-radius: 12px; padding: 14px 16px; margin: 0 0 12px; }}
  .card.correct {{ border-left-color: #1f7a3a; }}
  .card.wrong {{ border-left-color: #b42318; }}
  .card.abstain {{ border-left-color: #b54708; }}
  .card header {{ display: flex; justify-content: space-between; gap: 12px; align-items: baseline; }}
  h2 {{ font-size: 1.05rem; margin: 0; }}
  .badge {{ text-transform: uppercase; font-size: 0.75rem; letter-spacing: 0.04em; }}
  .correct .badge {{ color: #1f7a3a; }}
  .wrong .badge {{ color: #b42318; }}
  .abstain .badge {{ color: #b54708; }}
  .meta, .muted {{ color: #5c564e; }}
  dl {{ display: grid; grid-template-columns: 150px 1fr; gap: 4px 10px; margin: 8px 0; }}
  dt {{ color: #5c564e; }}
  dd {{ margin: 0; }}
  code {{ font-family: Consolas, monospace; font-size: 0.92em; }}
  pre {{ white-space: pre-wrap; background: #f7f4ee; padding: 10px; border-radius: 8px; font-size: 12px; }}
  .err {{ color: #b42318; }}
  .note {{ background: #fff; border: 1px solid #ddd4c6; border-radius: 10px; padding: 12px 14px; }}
</style>
</head>
<body>
<main>
  <h1>Needle 3 on dummy application fields</h1>
  <p class="lede">Local base model only. Not wired into fill. Nothing was submitted. Values under "Would type" come from the dummy policy table after Needle picked a key. The model did not write those strings.</p>
  {banner}
  <div class="stats">
    <div class="stat"><b>{len(rows)}</b>fields</div>
    <div class="stat"><b>{correct}</b>correct</div>
    <div class="stat"><b>{wrong}</b>wrong</div>
    <div class="stat"><b>{abstain}</b>abstain or ask</div>
  </div>
  <p class="note">{_esc(gate)} Abstain-or-ask rows that matched the fixture (cover letter or unknown work setting): {matched_abstain}.</p>
  <p class="meta">{_esc(meta.get('package'))} · generation {_esc(meta.get('generation'))} · {_esc(meta.get('weights'))} · calibrated={_esc(meta.get('calibrated'))} · floor {CONFIDENCE_FLOOR} · { _esc(generated) }</p>
  {body}
</main>
</body>
</html>
"""


def _write_error(message: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    page = _render([], {"package": "cactus-needle", "generation": "?", "weights": "base Needle 3", "calibrated": "?"}, error=message)
    HTML_PATH.write_text(page, encoding="utf-8")
    JSON_PATH.write_text(json.dumps({"error": message}, indent=2), encoding="utf-8")


def main() -> int:
    try:
        policy = _load_policy()
        rows, meta = _run_fields(policy)
    except Exception:
        _write_error(traceback.format_exc())
        print(f"ERROR_PAGE {HTML_PATH}")
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    HTML_PATH.write_text(_render(rows, meta), encoding="utf-8")
    JSON_PATH.write_text(
        json.dumps({"meta": meta, "rows": rows}, indent=2, default=str),
        encoding="utf-8",
    )
    correct = sum(1 for row in rows if row.get("bucket") == "correct")
    wrong = sum(1 for row in rows if row.get("bucket") == "wrong")
    abstain = sum(1 for row in rows if row.get("bucket") == "abstain")
    print(f"HTML {HTML_PATH}")
    print(f"COUNTS fields={len(rows)} correct={correct} wrong={wrong} abstain_or_ask={abstain}")
    print(
        "GATE low_fills="
        + str(sum(1 for row in rows if row.get("low_confidence") and not row.get("gated")))
        + " withheld="
        + str(sum(1 for row in rows if row.get("gated")))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
