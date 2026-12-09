#!/usr/bin/env python3
"""P2 or P3 against a local Ollama. Runs on the Windows GPU host."""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

SYSTEM_P2 = (
    "You restructure existing job-description text into clean Markdown. "
    "Use headings, short paragraphs, and bullets only for text that is already present. "
    "Never invent duties, tools, salary, degrees, visas, benefits, or employers. "
    "Do not add an equal-opportunity line. Drop tracking ids and HTML tags. "
    "Do not wrap the answer in a code fence. Output only the markdown."
)

SYSTEM_P3 = (
    "You edit job-description Markdown that already has structure. "
    "Fix only leftover formatting: glued sentences, missing breaks between list items, "
    "and heading levels that are too high or too low for a line that is already a title. "
    "Do not invent duties, tools, salary, degrees, visas, benefits, or employers. "
    "Do not delete facts. Do not add an equal-opportunity line. "
    "Prefer the smallest edit. If it is already clean, return it unchanged. "
    "Do not wrap the answer in a code fence. Output only the markdown."
)


def chat(host: str, model: str, system: str, text: str) -> tuple[str, float, str]:
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": "20m",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text[:6000]},
        ],
        "options": {
            "temperature": 0,
            "seed": 1,
            "num_predict": 700,
            "num_ctx": 4096,
        },
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        host.rstrip("/") + "/api/chat",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        wall = time.perf_counter() - started
        return "", wall, str(exc)[:300]
    wall = time.perf_counter() - started
    message = body.get("message") or {}
    content = message.get("content") or ""
    if body.get("error"):
        return "", wall, str(body.get("error"))[:300]
    return content, wall, ""


def main() -> None:
    pipeline = sys.argv[1]
    src = Path(sys.argv[2])
    dest = Path(sys.argv[3])
    host = sys.argv[4] if len(sys.argv) > 4 else "http://127.0.0.1:11434"
    if pipeline == "P2":
        model, system, field = "phi4-mini", SYSTEM_P2, "text"
    elif pipeline == "P3":
        model, system, field = "qwen2.5:1.5b", SYSTEM_P3, "p1"
    else:
        raise SystemExit("pipeline must be P2 or P3")
    rows = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]
    dest.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if dest.exists():
        for line in dest.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                done[item["id"]] = item
    with dest.open("w", encoding="utf-8") as handle:
        for index, row in enumerate(rows, 1):
            if row["id"] in done and done[row["id"]].get("md"):
                handle.write(json.dumps(done[row["id"]], ensure_ascii=False) + "\n")
                continue
            text, wall, err = chat(host, model, system, row.get(field) or row["text"])
            item = {
                "id": row["id"],
                "pipeline": pipeline,
                "model": model,
                "latency_s": round(wall, 3),
                "error": err,
                "md": text,
            }
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
            handle.flush()
            if index % 10 == 0 or index == len(rows):
                print(f"{pipeline} {index}/{len(rows)} {wall:.2f}s err={bool(err)}", flush=True)
    unload = json.dumps(
        {"model": model, "messages": [], "keep_alive": 0, "stream": False}
    ).encode("utf-8")
    try:
        urllib.request.urlopen(
            urllib.request.Request(
                host.rstrip("/") + "/api/chat",
                data=unload,
                headers={"Content-Type": "application/json"},
            ),
            timeout=60,
        )
    except Exception:
        pass


if __name__ == "__main__":
    main()
