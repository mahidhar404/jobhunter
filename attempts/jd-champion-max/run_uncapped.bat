@echo off
set HF_HOME=C:\Users\yoges\jd-champion\hf
set HF_HUB_OFFLINE=1
set TRANSFORMERS_OFFLINE=1
C:\Users\yoges\jd-ft-venv\Scripts\python.exe -u C:\Users\yoges\jd-champion\infer_lora_uncapped.py C:\Users\yoges\jd-champion\lora\adapter C:\Users\yoges\jd-champion\max_test_input.jsonl C:\Users\yoges\jd-champion\max_test_P4_uncapped.jsonl Qwen/Qwen2.5-1.5B-Instruct > C:\Users\yoges\jd-champion\uncapped_infer.log 2>&1
