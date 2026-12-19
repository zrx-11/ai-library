@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" -S -B -X utf8 study.py
) else (
  python -S -B -X utf8 study.py
)
if errorlevel 1 pause
