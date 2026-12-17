@echo off
setlocal
title DCMS - XData Staging
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run start.cmd once to install DCMS first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 scripts\check_xdata.py
set "result=%errorlevel%"
pause
exit /b %result%
