' Hidden Recover tick. wscript.exe is a GUI host (no console).
' Wait=True so IgnoreNew still covers the 90s health poll.
Option Explicit
Dim sh, rc, ps1
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "C:\Users\yoges\job-hunter"
ps1 = "C:\Users\yoges\job-hunter\scripts\windows_jobhunter_recover.ps1"
rc = sh.Run("powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & ps1 & """", 0, True)
WScript.Quit rc
