#!/usr/bin/env python3
"""LoRA fine-tune of Qwen2.5-1.5B-Instruct for restructure-only JD cleanup.

Runs on the Windows GPU. Does not read profile or credentials.
Train only on held-in ids. Gold is deterministic, never a model draft.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    Trainer,
    TrainingArguments,
)


SYSTEM = (
    "You restructure existing job-description text into clean Markdown. "
    "Use headings, short paragraphs, and bullets only for text that is already present. "
    "Never invent duties, tools, salary, degrees, visas, benefits, or employers. "
    "Do not add an equal-opportunity line. Output only the markdown."
)


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def build_example(tokenizer, text: str, gold: str, max_len: int) -> dict | None:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": text[:2400]},
        {"role": "assistant", "content": gold[:2400]},
    ]
    prompt = tokenizer.apply_chat_template(
        messages[:-1], tokenize=False, add_generation_prompt=True
    )
    full = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)
    prompt_ids = tokenizer(prompt, add_special_tokens=False).input_ids
    full_ids = tokenizer(full, add_special_tokens=False).input_ids
    if not full.startswith(prompt) and full_ids[: len(prompt_ids)] != prompt_ids:
        # Template mismatch: still train, but mask by prompt length when the prefix matches.
        if full_ids[: len(prompt_ids)] != prompt_ids:
            return None
    if len(full_ids) > max_len or len(prompt_ids) >= len(full_ids):
        return None
    labels = [-100] * len(prompt_ids) + full_ids[len(prompt_ids) :]
    return {"input_ids": full_ids, "labels": labels, "attention_mask": [1] * len(full_ids)}


class ListDataset(torch.utils.data.Dataset):
    def __init__(self, rows: list[dict]):
        self.rows = rows

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, idx: int) -> dict:
        return self.rows[idx]


def collate(features: list[dict]) -> dict:
    width = max(len(row["input_ids"]) for row in features)
    pad = 0
    batch = {"input_ids": [], "labels": [], "attention_mask": []}
    for row in features:
        pad_n = width - len(row["input_ids"])
        batch["input_ids"].append(row["input_ids"] + [pad] * pad_n)
        batch["labels"].append(row["labels"] + [-100] * pad_n)
        batch["attention_mask"].append(row["attention_mask"] + [0] * pad_n)
    return {key: torch.tensor(value) for key, value in batch.items()}


def main() -> None:
    corpus = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    holdout_path = Path(sys.argv[3])
    model_name = sys.argv[4] if len(sys.argv) > 4 else "Qwen/Qwen2.5-1.5B-Instruct"
    max_len = int(sys.argv[5]) if len(sys.argv) > 5 else 1536
    holdout = set(json.loads(holdout_path.read_text(encoding="utf-8")))
    rows = []
    for path in sorted(corpus.glob("s*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row["id"] in holdout or row.get("synthetic"):
            continue
        if row.get("gold_provenance") not in {"html_sanitize_md", "formatJdHtml_md"}:
            continue
        if not row.get("gold") or not row.get("text"):
            continue
        rows.append(row)
    print(f"candidates {len(rows)} holdout {len(holdout)}", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    examples = []
    skipped = 0
    for row in rows:
        item = build_example(tokenizer, row["text"], row["gold"], max_len)
        if item is None:
            skipped += 1
            continue
        examples.append(item)
    print(f"trainable {len(examples)} skipped_len {skipped}", flush=True)
    if len(examples) < 20:
        raise SystemExit(f"too few train rows: {len(examples)}")
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        dtype=torch.float16,
        device_map="cuda",
        trust_remote_code=True,
        use_kernels=False,
    )
    model.config.use_cache = False
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    model = get_peft_model(
        model,
        LoraConfig(
            r=16,
            lora_alpha=32,
            lora_dropout=0.05,
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        ),
    )
    model.print_trainable_parameters()
    out_dir.mkdir(parents=True, exist_ok=True)
    args = TrainingArguments(
        output_dir=str(out_dir / "trainer"),
        num_train_epochs=1,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=4,
        learning_rate=2e-4,
        fp16=True,
        logging_steps=5,
        save_strategy="no",
        report_to=[],
        remove_unused_columns=False,
        optim="adamw_torch",
        warmup_steps=5,
        lr_scheduler_type="cosine",
        dataloader_pin_memory=False,
        gradient_checkpointing=True,
    )
    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=ListDataset(examples),
        data_collator=collate,
    )
    result = trainer.train()
    model.save_pretrained(out_dir / "adapter")
    tokenizer.save_pretrained(out_dir / "adapter")
    summary = {
        "model": model_name,
        "train_rows": len(examples),
        "skipped_len": skipped,
        "holdout": len(holdout),
        "max_len": max_len,
        "loss": float(result.training_loss),
        "method": "LoRA fp16 r=16 on q/k/v/o, 1 epoch, lr 2e-4",
    }
    (out_dir / "train_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
