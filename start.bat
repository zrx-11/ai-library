@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [错误] 没有找到 venv\Scripts\python.exe
    echo 请先双击 install.bat 完成首次安装。
    echo.
    pause
    exit /b 1
)

rem 端口占用检测：用 venv 里的 python 探测，不依赖 powershell
"venv\Scripts\python.exe" -c "import socket; s=socket.socket(); s.settimeout(0.5); raise SystemExit(1 if s.connect_ex(('127.0.0.1',5000))==0 else 0)"
if errorlevel 1 (
    echo [提示] 5000 端口已被占用，可能上一次没有正常关闭。
    echo         先结束残留的 python.exe 进程，再双击本文件。
    echo.
    pause
    exit /b 1
)

set AILIB_OPEN_BROWSER=1
title 个人书库（关闭本窗口即退出）

echo ============================================
echo  个人书库启动中，浏览器稍后自动打开
echo  http://127.0.0.1:5000
echo  关闭本窗口即退出服务
echo ============================================
echo.

"venv\Scripts\python.exe" app.py

echo.
echo 服务已停止。
pause
