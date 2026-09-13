@echo off
REM Tiny task entry: UTF-8 env + singleton wrapper, then python -m jobhunter start.
REM .venv-win\Scripts\python.exe + Python311.exe is ONE process tree — do not kill "the other" python.
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "REPO=C:\Users\yoges\job-hunter"
cd /d "%REPO%"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%REPO%\scripts\windows_jobhunter_start.ps1"
exit /b %ERRORLEVEL%
