"""Build a self-contained live form from the saved Needle 3 demo JSON.

Not imported by fast fill. Reads logs/needle3_demo/results.json only.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "logs" / "needle3_demo" / "results.json"
OUT = ROOT / "logs" / "needle3_demo" / "live.html"


def classify(row: dict) -> dict:
    key = str(row.get("field_key") or "").strip()
    action = str(row.get("action") or "")
    named = action == "fill_known_field" and bool(key)
    if named and row.get("gated"):
        status = "withheld"
        value = str(row.get("withheld_value") or "")
    elif named:
        status = "released"
        value = str(row.get("shown_value") or "")
    else:
        status = "ask"
        value = ""
        key = ""
    if named and not value.strip():
        raise SystemExit(f"Needle named {key} on {row.get('label')!r} but the policy value is empty")
    return {
        "id": f"f{row['n']}",
        "n": row["n"],
        "label": row["label"],
        "name": row["html_name"],
        "control": row["control"],
        "options": list(row.get("options") or []),
        "status": status,
        "key": key,
        "value": value,
        "confidence": row.get("confidence"),
    }


def main() -> None:
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    fields = [classify(row) for row in data["rows"]]
    counts = {"released": 0, "withheld": 0, "ask": 0}
    for field in fields:
        counts[field["status"]] += 1
    payload = json.dumps(fields, ensure_ascii=False)
    page = PAGE.replace("/*__FIELDS__*/", payload)
    OUT.write_text(page, encoding="utf-8")
    print(f"HTML {OUT}")
    print(
        f"COUNTS released={counts['released']} withheld={counts['withheld']} ask={counts['ask']} fields={len(fields)}"
    )
    for field in fields:
        shown = field["value"] if field["status"] != "ask" else "—"
        print(f"{field['n']:2} {field['status']:9} {field['key'] or '-':16} {field['label'][:42]} = {shown[:60]}")


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Needle 3 live fill</title>
<style>
  :root { color-scheme: light; }
  body { margin: 0; font: 17px/1.4 Segoe UI, sans-serif; background: #efeae2; color: #1c1915; }
  main { max-width: 760px; margin: 0 auto; padding: 22px 18px 48px; }
  .banner { background: #1c1915; color: #f4f1ea; border-radius: 12px; padding: 12px 14px; margin: 0 0 14px; }
  .banner p { margin: 0; }
  button { font: inherit; background: #fff; border: 1px solid #1c1915; border-radius: 8px; padding: 8px 14px; cursor: pointer; }
  button:hover { background: #f4f1ea; }
  form { display: grid; gap: 12px; }
  .field { background: #fff; border: 1px solid #ddd4c6; border-radius: 12px; padding: 12px 14px; }
  .field header { display: flex; justify-content: space-between; gap: 10px; align-items: center; margin-bottom: 8px; }
  label { font-weight: 650; }
  .hint { color: #6b645c; font-size: 0.85rem; font-weight: 400; }
  .badge { font-size: 0.72rem; letter-spacing: 0.04em; font-weight: 700; border-radius: 999px; padding: 3px 8px; background: #eee; color: #5c564e; }
  .field.thinking { border-color: #1d4ed8; box-shadow: 0 0 0 3px rgba(29, 78, 216, 0.2); }
  .field.thinking .badge { background: #dbeafe; color: #1d4ed8; }
  .field.released { border-color: #1f7a3a; box-shadow: 0 0 0 3px rgba(31, 122, 58, 0.18); }
  .field.released .badge { background: #dcfce7; color: #166534; }
  .field.withheld { border-color: #b42318; box-shadow: 0 0 0 3px rgba(180, 35, 24, 0.2); }
  .field.withheld .badge { background: #fee2e2; color: #b42318; }
  .field.ask .badge { background: #ffedd5; color: #9a3412; }
  input, select, textarea { width: 100%; box-sizing: border-box; font: inherit; padding: 8px 10px; border: 1px solid #cfc6b8; border-radius: 8px; background: #fff; }
  textarea { min-height: 110px; resize: vertical; }
  .field.withheld input, .field.withheld select, .field.withheld textarea { border-color: #b42318; }
  .field.released input, .field.released select, .field.released textarea { border-color: #1f7a3a; }
</style>
</head>
<body>
<main>
  <div class="banner">
    <p id="banner">Released 0 · Withheld 0 · Ask 0 — dummy data, not the live filler</p>
  </div>
  <p><button type="button" id="replay">Replay</button></p>
  <form id="app" autocomplete="off"></form>
</main>
<script>
const FIELDS = /*__FIELDS__*/;
const THINK_MS = 900;
const CHAR_MS = 38;
let run = 0;
const counts = { released: 0, withheld: 0, ask: 0 };

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function banner() {
  document.getElementById("banner").textContent =
    "Released " + counts.released +
    " · Withheld " + counts.withheld +
    " · Ask " + counts.ask +
    " — dummy data, not the live filler";
}

function control(field) {
  if (field.control === "textarea") {
    const el = document.createElement("textarea");
    el.rows = 5;
    return el;
  }
  if (field.control === "select") {
    const el = document.createElement("select");
    const blank = document.createElement("option");
    blank.value = "";
    blank.textContent = "";
    el.appendChild(blank);
    for (const option of field.options) {
      const node = document.createElement("option");
      node.value = option;
      node.textContent = option;
      el.appendChild(node);
    }
    el.dataset.base = JSON.stringify(["", ...field.options]);
    return el;
  }
  const el = document.createElement("input");
  el.type = field.control === "tel" || field.control === "email" || field.control === "url" ? field.control : "text";
  return el;
}

function build() {
  const form = document.getElementById("app");
  form.replaceChildren();
  for (const field of FIELDS) {
    const wrap = document.createElement("div");
    wrap.className = "field";
    wrap.id = "row-" + field.id;
    const header = document.createElement("header");
    const label = document.createElement("label");
    label.htmlFor = field.id;
    label.textContent = field.n + ". " + field.label;
    const hint = document.createElement("div");
    hint.className = "hint";
    hint.textContent = field.name;
    label.appendChild(hint);
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.id = "badge-" + field.id;
    badge.textContent = "";
    header.appendChild(label);
    header.appendChild(badge);
    const input = control(field);
    input.id = field.id;
    input.name = field.name + "-" + field.n;
    wrap.appendChild(header);
    wrap.appendChild(input);
    form.appendChild(wrap);
  }
}

function resetCounts() {
  counts.released = 0;
  counts.withheld = 0;
  counts.ask = 0;
  banner();
}

function restoreSelect(el) {
  if (el.tagName !== "SELECT") return;
  const base = JSON.parse(el.dataset.base || "[]");
  el.replaceChildren();
  for (const option of base) {
    const node = document.createElement("option");
    node.value = option;
    node.textContent = option;
    el.appendChild(node);
  }
  el.value = "";
}

function clearForm() {
  for (const field of FIELDS) {
    const row = document.getElementById("row-" + field.id);
    row.classList.remove("thinking", "released", "withheld", "ask");
    document.getElementById("badge-" + field.id).textContent = "";
    const el = document.getElementById(field.id);
    if (el.tagName === "SELECT") restoreSelect(el);
    else el.value = "";
  }
  resetCounts();
}

function setPartialOption(el, text) {
  restoreSelect(el);
  const node = document.createElement("option");
  node.value = text;
  node.textContent = text;
  el.appendChild(node);
  el.value = text;
}

async function typeValue(field, token) {
  const el = document.getElementById(field.id);
  el.focus();
  const text = field.value;
  for (let i = 1; i <= text.length; i++) {
    if (token !== run) return;
    const partial = text.slice(0, i);
    if (el.tagName === "SELECT") setPartialOption(el, partial);
    else el.value = partial;
    await sleep(CHAR_MS);
  }
}

async function play() {
  const token = ++run;
  clearForm();
  for (const field of FIELDS) {
    if (token !== run) return;
    const row = document.getElementById("row-" + field.id);
    const badge = document.getElementById("badge-" + field.id);
    row.classList.add("thinking");
    badge.textContent = "THINKING";
    row.scrollIntoView({ block: "center", behavior: "smooth" });
    await sleep(THINK_MS);
    if (token !== run) return;
    row.classList.remove("thinking");
    if (field.status === "ask") {
      row.classList.add("ask");
      badge.textContent = "ASK";
      counts.ask += 1;
    } else {
      await typeValue(field, token);
      if (token !== run) return;
      if (field.status === "released") {
        row.classList.add("released");
        badge.textContent = "RELEASED";
        counts.released += 1;
      } else {
        row.classList.add("withheld");
        badge.textContent = "WITHHELD";
        counts.withheld += 1;
      }
    }
    banner();
    await sleep(280);
  }
}

build();
document.getElementById("replay").addEventListener("click", () => { play(); });
play();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
