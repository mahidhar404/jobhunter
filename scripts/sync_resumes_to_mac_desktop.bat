@echo off
REM Periodic / on-demand sync of resumes to Mac Desktop
REM Naming: Company (Title YYYY-MM-DD).pdf + latex/<same-stem>.tex
REM under ~/Desktop/Resumes (not Windows resumes/by_company).
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
set "PY=%~dp0..\.venv-win\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
set "LOG=logs\mac_desktop_resume_sync.log"
echo ===== %DATE% %TIME% =====>> "%LOG%"
"%PY%" "%~dp0sync_resumes_to_mac_desktop.py" %* >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
echo exit=%RC%>> "%LOG%"
exit /b %RC%
