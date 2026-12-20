@echo off
chcp 65001 >nul
call "%~dp0scripts\course.cmd" -B -X utf8 run_local.py --demo
if errorlevel 1 pause
