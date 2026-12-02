@echo off
rem 转发到 start-ailib.ps1，保留旧入口不失效
cd /d "%~dp0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-ailib.ps1" %*