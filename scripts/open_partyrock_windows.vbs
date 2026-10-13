' Hidden schtasks /IT trampoline. Chrome itself stays visible (start "" chrome.exe).
' If LaunchPartyRockChrome.cmd exists (custom URL), run that; else the default bat.
Option Explicit
Dim sh, fso, bat, cmdPath
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
bat = "C:\Users\yoges\job-hunter\scripts\open_partyrock_windows.bat"
cmdPath = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%\JobHunter\LaunchPartyRockChrome.cmd")
If fso.FileExists(cmdPath) Then
  sh.Run "cmd /c """ & cmdPath & """", 0, False
Else
  sh.Run "cmd /c """ & bat & """", 0, False
End If
