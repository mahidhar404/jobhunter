@echo off
REM JobHunterLinkedInLogin /TR target. Path has no spaces so schtasks quoting is reliable.
REM Launches Google Chrome with ChromeLinkedInResolve + CDP :18801 on the interactive desktop.
setlocal
set "CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe"
if defined JOB_HUNTER_LINKEDIN_CHROME_BROWSER set "CHROME=%JOB_HUNTER_LINKEDIN_CHROME_BROWSER%"
set "USERDATA=C:\Users\yoges\AppData\Local\JobHunter\ChromeLinkedInResolve"
if defined JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR set "USERDATA=%JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR%"
if defined JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE if not defined JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR set "USERDATA=%JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE%"
set "CDPPORT=18801"
if defined JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT set "CDPPORT=%JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT%"
if not exist "%USERDATA%" mkdir "%USERDATA%"
start "" "%CHROME%" --user-data-dir="%USERDATA%" --remote-debugging-port=%CDPPORT% --no-first-run --no-default-browser-check https://www.linkedin.com/login
exit /b 0
