@echo off
setlocal
title DCMS - XData Pull
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 scripts\pull_xdata.py
set "result=%errorlevel%"
pause
exit /b %result%
