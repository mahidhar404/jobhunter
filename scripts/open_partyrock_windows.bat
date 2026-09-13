@echo off
REM JobHunterPartyRockChrome /TR target. Path has no spaces so schtasks quoting is reliable.
REM Launches Google Chrome with ChromePartyRock + CDP :18800 on the interactive desktop.
REM NEVER wipe C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock (login cookies).
setlocal
set "CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe"
if defined JOB_HUNTER_PARTYROCK_BROWSER set "CHROME=%JOB_HUNTER_PARTYROCK_BROWSER%"
set "USERDATA=C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock"
if defined PARTYROCK_CHROME_USER_DATA_DIR set "USERDATA=%PARTYROCK_CHROME_USER_DATA_DIR%"
if defined JOB_HUNTER_PARTYROCK_USER_DATA if not defined PARTYROCK_CHROME_USER_DATA_DIR set "USERDATA=%JOB_HUNTER_PARTYROCK_USER_DATA%"
set "CDPPORT=18800"
if defined JOB_HUNTER_PARTYROCK_CDP_PORT set "CDPPORT=%JOB_HUNTER_PARTYROCK_CDP_PORT%"
set "URL=https://partyrock.aws/"
if not "%~1"=="" set "URL=%~1"
if not exist "%USERDATA%" mkdir "%USERDATA%"
REM start "" quotes chrome.exe so "Program Files" is not split (schtasks /TR of chrome.exe used to).
REM --disable-gpu / --disable-gpu-compositing: mandatory on spiderman (nvlddmkm TDR / 0x10E).
REM Also pin chrome.exe to AMD iGPU (GpuPreference=1) if GPU path is ever re-enabled.
REM Keep software rasterizer so the UI still paints. Profile path unchanged — NEVER wipe ChromePartyRock.
reg add "HKCU\Software\Microsoft\DirectX\UserGpuPreferences" /v "C:\Program Files\Google\Chrome\Application\chrome.exe" /t REG_SZ /d "GpuPreference=1;" /f >nul 2>&1
start "" "%CHROME%" --user-data-dir="%USERDATA%" --remote-debugging-port=%CDPPORT% --no-first-run --no-default-browser-check --disable-sync --disable-gpu --disable-gpu-compositing "%URL%"
exit /b 0
