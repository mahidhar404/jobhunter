@echo off
REM Periodic / on-demand sync of resumes to Mac Desktop.
setlocal
cd /d "%~dp0.."
set "PY=%~dp0..\.venv-win\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0sync_resumes_to_mac_desktop.py" %*
exit /b %ERRORLEVEL%
