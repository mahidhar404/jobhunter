"""Read-only Windows preflight. Prints no job-description text."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path


def main() -> None:
    try:
        print(subprocess.check_output(["nvidia-smi"], text=True, errors="replace"))
    except Exception as exc:  # noqa: BLE001
        print(f"nvidia-smi failed: {exc}")
    try:
        out = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name = 'python.exe'\" | Select-Object ProcessId, CommandLine | Format-List",
            ],
            text=True,
            errors="replace",
        )
    except Exception as exc:  # noqa: BLE001
        out = f"process query failed: {exc}"
    print(out)
    base = Path(r"C:\Users\yoges\jd-champion")
    for name in ("max_test_input.jsonl", "max_test_P4.jsonl", "max_test_P4_uncapped.jsonl"):
        path = base / name
        size = path.stat().st_size if path.exists() else 0
        print(f"file {name} exists={path.exists()} bytes={size}")
    src = base / "max_test_input.jsonl"
    if src.exists():
        rows = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]
        lens = [len(row.get("text") or "") for row in rows]
        print(
            "input_n",
            len(rows),
            "max_text",
            max(lens) if lens else 0,
            "gt3200",
            sum(n > 3200 for n in lens),
            "keys",
            sorted(rows[0].keys()) if rows else [],
        )
    adapter = base / "lora" / "adapter"
    print("adapter", adapter.exists())
    if adapter.exists():
        print("adapter_files", sorted(p.name for p in adapter.iterdir())[:20])
    hf = base / "hf"
    print("hf", hf.exists())


if __name__ == "__main__":
    main()
