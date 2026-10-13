' Hidden schtasks /IT trampoline. Chrome itself stays visible (start "" chrome.exe).
Option Explicit
Dim sh, bat
Set sh = CreateObject("WScript.Shell")
bat = "C:\Users\yoges\job-hunter\scripts\open_linkedin_windows.bat"
sh.Run "cmd /c """ & bat & """", 0, False
