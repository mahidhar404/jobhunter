@echo off
REM Chrome launch helper. schtasks /TR is the sibling .vbs (hidden). This bat must not be the task action.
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
REM Cold start only. If :CDPPORT already answers, do not add another tab.
curl.exe -s -o NUL --connect-timeout 1 --max-time 2 "http://127.0.0.1:%CDPPORT%/json/version"
if %ERRORLEVEL%==0 exit /b 0
start "" "%CHROME%" --user-data-dir="%USERDATA%" --remote-debugging-port=%CDPPORT% --no-first-run --no-default-browser-check https://www.linkedin.com/login
exit /b 0
