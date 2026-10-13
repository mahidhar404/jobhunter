' Hidden NativeStart entry. wscript.exe is a GUI host (no console).
' Wait=True so JobHunterNativeStart stays Running for the supervisor lifetime.
' Do not use the sibling .bat as the scheduled-task action — cmd.exe stays visible.
Option Explicit
Dim sh, rc, ps1
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "C:\Users\yoges\job-hunter"
ps1 = "C:\Users\yoges\job-hunter\scripts\windows_jobhunter_start.ps1"
rc = sh.Run("powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & ps1 & """", 0, True)
WScript.Quit rc
