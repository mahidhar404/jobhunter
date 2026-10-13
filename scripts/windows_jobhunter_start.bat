@echo off
REM Compat wrapper only. JobHunterNativeStart /TR must be the sibling .vbs
REM (wscript has no console). A .bat action keeps cmd.exe visible for the
REM whole supervisor lifetime.
REM .venv-win\Scripts\python.exe + Python311.exe is ONE process tree — do not kill "the other" python.
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "REPO=C:\Users\yoges\job-hunter"
cd /d "%REPO%"
powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%REPO%\scripts\windows_jobhunter_start.ps1"
exit /b %ERRORLEVEL%
