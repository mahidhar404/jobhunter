"""Tiny CUDA check for the Windows jd-ft venv. Prints no secrets."""
import importlib.util
from pathlib import Path

import torch

print("torch", torch.__version__)
print("cuda", torch.cuda.is_available())
if torch.cuda.is_available():
    print("device", torch.cuda.get_device_name(0))
    print("sum", float(torch.zeros(2, device="cuda").sum()))
for name in ("transformers", "peft", "accelerate", "datasets"):
    print(name, bool(importlib.util.find_spec(name)))
hf = Path(r"C:\Users\yoges\jd-champion\hf")
print("hf_exists", hf.exists())
if hf.exists():
    print("hf_top", sorted(p.name for p in hf.iterdir())[:30])
