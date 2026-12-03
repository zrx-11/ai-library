@echo off
chcp 65001 >nul
rem 开放局域网.bat — 双击后弹 UAC，点「是」即放行 5077 端口
set "PS=%~dp0allow-lan.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p='%PS%'; Start-Process powershell -Verb RunAs -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File', ('\"'+$p+'\"'))"
if errorlevel 1 (
  echo.
  echo 提权被取消或没跑起来。可以手动：右键「allow-lan.ps1」用管理员 PowerShell 运行。
  pause
)
</content>
</invoke>
