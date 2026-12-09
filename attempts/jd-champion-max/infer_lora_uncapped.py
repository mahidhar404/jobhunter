#!/usr/bin/env python3
"""LoRA inference with no 3200-character input cap.

Same adapter, system prompt, and max_new_tokens=640 as infer_lora.py.
Writes a new jsonl. Refuses to overwrite max_test_P4.jsonl.
On CUDA OOM, records the error and the longest character prefix that fits.
"""
from __future__ import annotations

import faulthandler
import json
import sys
import time
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

SYSTEM = (
    "You restructure existing job-description text into clean Markdown. "
    "Use headings, short paragraphs, and bullets only for text that is already present. "
    "Never invent duties, tools, salary, degrees, visas, benefits, or employers. "
    "Do not add an equal-opportunity line. Output only the markdown."
)


def is_oom(err: str) -> bool:
    low = err.lower()
    return "out of memory" in low or "outofmemory" in low


def load_done(path: Path) -> dict[str, dict]:
    done = {}
    if not path.exists():
        return done
    lines = path.read_text(encoding="utf-8").splitlines()
    keep = []
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        keep.append(line)
        if item.get("id"):
            done[item["id"]] = item
    path.write_text(("\n".join(keep) + "\n") if keep else "", encoding="utf-8")
    return done


def generate(model, tokenizer, user: str) -> tuple[str, str, float, int]:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user or ""},
    ]
    prompt = tokenizer.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )
    started = time.perf_counter()
    try:
        inputs = tokenizer(prompt, return_tensors="pt", truncation=False).to(model.device)
        ntok = int(inputs["input_ids"].shape[1])
        with torch.inference_mode():
            output = model.generate(
                **inputs,
                max_new_tokens=640,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        wall = time.perf_counter() - started
        new_tokens = output[0][inputs["input_ids"].shape[1] :]
        text = tokenizer.decode(new_tokens, skip_special_tokens=True)
        return text, "", wall, ntok
    except Exception as exc:  # noqa: BLE001
        wall = time.perf_counter() - started
        err = f"{type(exc).__name__}: {exc}"[:500]
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return "", err, wall, 0


def longest_fit(model, tokenizer, text: str) -> tuple[str, str, float, int, int]:
    """Binary-search the longest prefix that generates. text itself already OOMed."""
    lo = 0
    hi = len(text)
    best_md = ""
    best_err = ""
    best_wall = 0.0
    best_ntok = 0
    best_n = 0
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        md, err, wall, ntok = generate(model, tokenizer, text[:mid])
        print(f"fit mid={mid} ok={not err} wall={wall:.1f}s", flush=True)
        if err and not is_oom(err):
            return md, err, wall, ntok, mid
        if err:
            hi = mid
            continue
        best_md, best_err, best_wall, best_ntok, best_n = md, err, wall, ntok, mid
        lo = mid
    return best_md, best_err, best_wall, best_ntok, best_n


def main() -> None:
    faulthandler.enable()
    adapter = Path(sys.argv[1])
    src = Path(sys.argv[2])
    dest = Path(sys.argv[3])
    base = sys.argv[4] if len(sys.argv) > 4 else "Qwen/Qwen2.5-1.5B-Instruct"
    if dest.name.lower() == "max_test_p4.jsonl":
        raise SystemExit("refusing to overwrite max_test_P4.jsonl")
    tokenizer = AutoTokenizer.from_pretrained(adapter, trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        base,
        dtype=torch.float16,
        device_map="cuda",
        trust_remote_code=True,
        use_kernels=False,
    )
    model = PeftModel.from_pretrained(model, adapter)
    model.eval()
    rows = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows.sort(key=lambda row: len(row.get("text") or ""), reverse=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    done = load_done(dest)
    print(f"jobs {len(rows)} already {len(done)}", flush=True)
    known_ok = 0
    known_oom = None
    with dest.open("a", encoding="utf-8") as handle:
        pending = [row for row in rows if row["id"] not in done]
        for index, row in enumerate(pending, 1):
            text = row.get("text") or ""
            full_n = len(text)
            attempt = text
            skipped_full = False
            if known_oom is not None and full_n >= known_oom and known_ok:
                attempt = text[:known_ok]
                skipped_full = True
            md, err, wall, ntok = generate(model, tokenizer, attempt)
            oom_error = ""
            sent = len(attempt)
            if err and is_oom(err):
                oom_error = err
                if known_oom is None or sent < known_oom:
                    known_oom = sent
                print(f"OOM id={row['id']} chars={sent} err={err[:180]}", flush=True)
                md, err, wall, ntok, sent = longest_fit(model, tokenizer, text if not skipped_full else attempt)
                if sent > known_ok:
                    known_ok = sent
                if known_oom is None or sent < known_oom:
                    pass
            elif err:
                print(f"ERR id={row['id']} {err[:180]}", flush=True)
            else:
                if sent > known_ok:
                    known_ok = sent
            item = {
                "id": row["id"],
                "pipeline": "P4uncap",
                "model": base + "+lora",
                "latency_s": round(wall, 3),
                "error": err,
                "oom_error": oom_error,
                "input_chars": full_n,
                "sent_chars": sent,
                "clipped_to_prior_fit": skipped_full,
                "uncapped": sent == full_n and not oom_error and not err,
                "input_tokens": ntok,
                "md": md,
            }
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
            handle.flush()
            print(
                f"P4uncap {index}/{len(pending)} chars={sent}/{full_n} uncapped={item['uncapped']} {wall:.1f}s",
                flush=True,
            )
    print(f"done known_ok_chars={known_ok} known_oom_chars={known_oom}", flush=True)


if __name__ == "__main__":
    main()
