@echo off
chcp 65001 >nul
call "%~dp0scripts\course.cmd" -S -B -X utf8 study.py
if errorlevel 1 pause
