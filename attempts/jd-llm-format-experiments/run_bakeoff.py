#!/usr/bin/env python3
"""Temperature-0 JD reformat bakeoff against a local Ollama server.

Synthetic fixtures only. Does not touch the Pi portal, profile, or credentials.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"
RESULTS = ROOT / "results"
HOST = "http://127.0.0.1:11435"

SYSTEM = (
    "You restructure existing job-description text into clean Markdown. "
    "Use headings, short paragraphs, and bullets only for text that is already present. "
    "Never invent duties, tools, salary, degrees, visas, benefits, or employers. "
    "Do not add an equal-opportunity line. Drop tracking ids and HTML tags. "
    "Do not wrap the answer in a code fence. Output only the markdown."
)

MODELS = [
    "qwen2.5:1.5b",
    "qwen2.5:3b",
    "qwen2.5-coder:1.5b",
    "qwen3:0.6b",
    "qwen3:1.7b",
    "qwen3:4b",
    "gemma2:2b",
    "gemma3:1b",
    "llama3.2:1b",
    "llama3.2:3b",
    "smollm2:1.7b",
    "granite3.3:2b",
    "granite3-moe:1b",
    "phi4-mini",
    "hf.co/prism-ml/Ternary-Bonsai-2-2B-gguf:Q2_0",
]

SAMPLES = [
    "a-amazon-wall.txt",
    "b-markdown-ish.txt",
    "c-greenhouse.txt",
    "d-html-mess.txt",
]


def slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


def request(method: str, path: str, payload: dict | None = None, timeout: int = 180) -> tuple[int, bytes]:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        HOST + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def pull(model: str) -> str | None:
    req = urllib.request.Request(
        HOST + "/api/pull",
        data=json.dumps({"name": model, "stream": True}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=900) as resp:
            last = ""
            for line in resp:
                if not line.strip():
                    continue
                event = json.loads(line.decode())
                last = event.get("status") or last
                if event.get("error"):
                    return str(event["error"])
            print(f"  pull {model}: {last}", flush=True)
            return None
    except Exception as exc:  # noqa: BLE001 — record and skip
        return str(exc)


def tags() -> dict[str, int]:
    status, body = request("GET", "/api/tags", timeout=30)
    if status != 200:
        return {}
    out = {}
    for item in json.loads(body).get("models") or []:
        out[item.get("name", "")] = int(item.get("size") or 0)
        # Ollama reports "qwen2.5:1.5b" and sometimes family without latest alias.
        model = item.get("model") or ""
        if model:
            out[model] = int(item.get("size") or 0)
    return out


def chat(model: str, text: str) -> tuple[dict, str | None]:
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": "10m",
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": text},
        ],
        "options": {"temperature": 0, "seed": 1, "num_predict": 700, "num_ctx": 2048},
    }
    started = time.perf_counter()
    status, body = request("POST", "/api/chat", payload, timeout=180)
    wall = time.perf_counter() - started
    if status == 400 and b"think" in body.lower():
        payload.pop("think")
        started = time.perf_counter()
        status, body = request("POST", "/api/chat", payload, timeout=180)
        wall = time.perf_counter() - started
    if status != 200:
        return {"wall_s": round(wall, 3), "error": body.decode()[:500]}, body.decode()[:500]
    data = json.loads(body)
    message = data.get("message") or {}
    content = message.get("content") or ""
    return {
        "wall_s": round(wall, 3),
        "error": None,
        "total_duration_ns": data.get("total_duration"),
        "load_duration_ns": data.get("load_duration"),
        "prompt_eval_count": data.get("prompt_eval_count"),
        "prompt_eval_duration_ns": data.get("prompt_eval_duration"),
        "eval_count": data.get("eval_count"),
        "eval_duration_ns": data.get("eval_duration"),
        "chars": len(content),
        "done": data.get("done"),
        "done_reason": data.get("done_reason"),
    }, content


def unload(model: str) -> None:
    request(
        "POST",
        "/api/chat",
        {"model": model, "messages": [], "keep_alive": 0, "stream": False},
        timeout=60,
    )


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    summary = []
    sizes = tags()
    for model in MODELS:
        print(f"== {model}", flush=True)
        err = pull(model)
        sizes = tags()
        model_dir = RESULTS / slug(model)
        model_dir.mkdir(parents=True, exist_ok=True)
        if err:
            rec = {"model": model, "sample": None, "error": err, "skipped": True}
            (model_dir / "skip.json").write_text(json.dumps(rec, indent=2) + "\n")
            summary.append(rec)
            print(f"  SKIP {err}", flush=True)
            continue
        size = sizes.get(model) or sizes.get(model + ":latest") or 0
        for sample in SAMPLES:
            text = (FIXTURES / sample).read_text()
            meta, content = chat(model, text)
            meta["model"] = model
            meta["sample"] = sample
            meta["size_bytes"] = size
            stem = sample.replace(".txt", "")
            (model_dir / f"{stem}.md").write_text(content or "")
            (model_dir / f"{stem}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
            summary.append(meta)
            print(
                f"  {sample} wall={meta.get('wall_s')} chars={meta.get('chars')} err={meta.get('error')}",
                flush=True,
            )
        unload(model)
    (RESULTS / "bakeoff-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("done", flush=True)


if __name__ == "__main__":
    main()
