@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "viewer=%USERPROFILE%\.codex\understand-anything\understand-anything-plugin\packages\viewer\bin\viewer.mjs"
if not exist "%viewer%" set "viewer=%USERPROFILE%\.understand-anything-plugin\packages\viewer\bin\viewer.mjs"
if not exist "%viewer%" (
  echo 需要安装 Understand Anything 并构建 viewer，请查看 docs\中文知识图谱.md。
  pause
  exit /b 1
)
set "runtime=node.exe"
if exist "..\tools\node-v24.18.0-win-x64\node.exe" set "runtime=..\tools\node-v24.18.0-win-x64\node.exe"
echo 正在启动中文知识图谱。关闭本窗口即可停止本次看板。
"%runtime%" "%viewer%" "." %*
if errorlevel 1 pause
popd
