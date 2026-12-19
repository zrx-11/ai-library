Option Explicit
Dim sh, base, logDir, fso
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base

logDir = base & "\logs"
If Not fso.FolderExists(logDir) Then fso.CreateFolder logDir

sh.Run "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & base & "\stop-ailib.ps1"" -Quiet", 0, True

sh.Run "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & base & "\start-ailib.ps1"" -Silent", 0, False