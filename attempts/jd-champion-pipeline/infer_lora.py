#!/usr/bin/env python3
"""Run the saved LoRA on every corpus row. Windows GPU."""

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


def main() -> None:
    faulthandler.enable()
    adapter = Path(sys.argv[1])
    src = Path(sys.argv[2])
    dest = Path(sys.argv[3])
    base = sys.argv[4] if len(sys.argv) > 4 else "Qwen/Qwen2.5-1.5B-Instruct"
    prepass = sys.argv[5] if len(sys.argv) > 5 else "text"
    pipeline = "P4" if prepass == "text" else "P4pre"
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
    dest.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if dest.exists():
        for line in dest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if item.get("md"):
                done[item["id"]] = item
    with dest.open("w", encoding="utf-8") as handle:
        for index, row in enumerate(rows, 1):
            if row["id"] in done:
                handle.write(json.dumps(done[row["id"]], ensure_ascii=False) + "\n")
                continue
            user = row.get(prepass) or row["text"]
            messages = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": (user or "")[:3200]},
            ]
            prompt = tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
            started = time.perf_counter()
            try:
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
                err = ""
            except Exception as exc:  # noqa: BLE001
                wall = time.perf_counter() - started
                text = ""
                err = f"{type(exc).__name__}: {exc}"[:300]
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            item = {
                "id": row["id"],
                "pipeline": pipeline,
                "model": base + "+lora",
                "latency_s": round(wall, 3),
                "error": err,
                "md": text,
            }
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
            handle.flush()
            if index % 10 == 0 or index == len(rows):
                print(f"{pipeline} {index}/{len(rows)} {wall:.2f}s", flush=True)


if __name__ == "__main__":
    main()
