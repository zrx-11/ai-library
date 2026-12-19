Option Explicit
Dim sh, base, logDir, fso
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = "D:\03-AI\codex\人工智能导论_大作业\ai-library"
sh.CurrentDirectory = base

logDir = base & "\logs"
If Not fso.FolderExists(logDir) Then fso.CreateFolder logDir

sh.Run "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & base & "\stop-ailib.ps1"" -Quiet", 0, True

sh.Run "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & base & "\start-ailib.ps1"" -Silent", 0, False