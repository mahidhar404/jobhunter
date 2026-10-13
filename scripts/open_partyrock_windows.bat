@echo off
REM Chrome launch helper. schtasks /TR is the sibling .vbs (hidden). This bat must not be the task action.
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
REM Route Chrome to AMD iGPU (GpuPreference=1 = power saving). Do NOT use --disable-gpu when
REM AMD is available — software GL was a stopgap during nvlddmkm TDR; AMD hardware path is preferred.
REM Profile path unchanged — NEVER wipe ChromePartyRock.
reg add "HKCU\Software\Microsoft\DirectX\UserGpuPreferences" /v "C:\Program Files\Google\Chrome\Application\chrome.exe" /t REG_SZ /d "GpuPreference=1;" /f >nul 2>&1
start "" "%CHROME%" --user-data-dir="%USERDATA%" --remote-debugging-port=%CDPPORT% --no-first-run --no-default-browser-check --disable-sync "%URL%"
exit /b 0
