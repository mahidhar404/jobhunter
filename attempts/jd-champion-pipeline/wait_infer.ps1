$ErrorActionPreference = "Stop"
$env:HF_HOME = "C:\Users\yoges\jd-champion\hf"
$env:PYTHONUNBUFFERED = "1"
while ($true) {
    $used = nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits
    if ([int]$used -lt 800) { break }
    Start-Sleep -Seconds 20
}
& "C:\Users\yoges\jd-ft-venv\Scripts\python.exe" "C:\Users\yoges\jd-champion\infer_lora.py" "C:\Users\yoges\jd-champion\lora\adapter" "C:\Users\yoges\jd-champion\llm_input.jsonl" "C:\Users\yoges\jd-champion\P4.jsonl" "Qwen/Qwen2.5-1.5B-Instruct" "text"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Prepass only on the 43-row holdout. Full-corpus prepass is too slow at ~30s each.
& "C:\Users\yoges\jd-ft-venv\Scripts\python.exe" "C:\Users\yoges\jd-champion\infer_lora.py" "C:\Users\yoges\jd-champion\lora\adapter" "C:\Users\yoges\jd-champion\my_holdout_input.jsonl" "C:\Users\yoges\jd-champion\P4pre.jsonl" "Qwen/Qwen2.5-1.5B-Instruct" "p1"
