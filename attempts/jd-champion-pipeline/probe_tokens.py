"""Tokenize one corpus row and print lengths. No GPU weights."""

import json
import sys
from pathlib import Path

from transformers import AutoTokenizer

from train_lora import build_example

root = Path(r"C:\Users\yoges\jd-champion")
tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-1.5B-Instruct", trust_remote_code=True)
sample = next((root / "corpus").glob("s*.json"))
row = json.loads(sample.read_text(encoding="utf-8"))
item = build_example(tokenizer, row["text"], row["gold"], 1536)
print(sample.name, "ok" if item else "NONE", "prompt_check")
if item:
    print("len", len(item["input_ids"]), "label_tokens", sum(x != -100 for x in item["labels"]))
kept = 0
skipped = 0
for path in (root / "corpus").glob("s*.json"):
    row = json.loads(path.read_text(encoding="utf-8"))
    if row.get("synthetic"):
        continue
    item = build_example(tokenizer, row["text"][:2400], row["gold"][:2400], 1536)
    if item:
        kept += 1
    else:
        skipped += 1
print("kept", kept, "skipped", skipped)
