@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 个人书库 · 首次安装

rem 找 python：优先 PATH 里的 python，其次 py 启动器
set "PYCMD="
python --version >nul 2>nul
if not errorlevel 1 set "PYCMD=python"
if defined PYCMD goto :have_py
py -3 --version >nul 2>nul
if not errorlevel 1 set "PYCMD=py -3"
if defined PYCMD goto :have_py

echo [错误] 没有找到 python。
echo 请先安装 Python 3.10 或更高版本，安装时勾选 Add python.exe to PATH。
echo 下载地址：https://www.python.org/downloads/
echo.
pause
exit /b 1

:have_py
echo 使用 %PYCMD% 创建环境

echo --------------------------------------------
echo  1/3 准备虚拟环境
echo --------------------------------------------
if exist "venv\Scripts\python.exe" (
    echo venv 已存在，跳过创建。
) else (
    %PYCMD% -m venv venv
    if errorlevel 1 (
        echo 创建虚拟环境失败。
        pause
        exit /b 1
    )
    echo 已创建 venv。
)

echo --------------------------------------------
echo  2/3 安装核心依赖（约 100MB）
echo --------------------------------------------
"venv\Scripts\python.exe" -m pip install --upgrade pip
"venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo 依赖安装失败，请检查网络后重试。
    pause
    exit /b 1
)

echo --------------------------------------------
echo  3/3 环境自检
echo --------------------------------------------
"venv\Scripts\python.exe" selfcheck.py

echo.
set /p OCR=安装题目 OCR（pix2tex 加 torch，约 2GB，比较慢）？输入 y 安装，回车跳过： 
if /i "%OCR%"=="y" "venv\Scripts\python.exe" -m pip install "pix2tex[gui]"

set /p VEC=安装本地向量检索（chromadb 加 fastembed，约 500MB）？输入 y 安装，回车跳过： 
if /i "%VEC%"=="y" "venv\Scripts\python.exe" -m pip install chromadb fastembed

echo.
echo 安装结束。双击 start.bat 启动。
pause
