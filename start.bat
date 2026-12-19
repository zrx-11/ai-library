@echo off
rem forward to start-ailib.ps1 (legacy entry kept)
cd /d "%~dp0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-ailib.ps1" %*
