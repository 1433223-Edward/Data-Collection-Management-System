@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto error
)
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,ortools,openpyxl,multipart,httpx,qrcode,PIL,tzdata" 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto error
)
echo DCMS http://127.0.0.1:8000
".venv\Scripts\python.exe" -X utf8 scripts\start.py %*
if errorlevel 1 goto error
exit /b 0
:error
echo Check Python 3.12, dependencies and port.
pause
exit /b 1

