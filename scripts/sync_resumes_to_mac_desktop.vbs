' Hidden 5-min Mac Desktop resume sync. cmd.exe of the sibling .bat must not flash.
Option Explicit
Dim sh, rc, bat
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "C:\Users\yoges\job-hunter"
bat = "C:\Users\yoges\job-hunter\scripts\sync_resumes_to_mac_desktop.bat"
rc = sh.Run("cmd /c """ & bat & """", 0, True)
WScript.Quit rc
