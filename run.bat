@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "OLD=%USERPROFILE%\Desktop\tg-parser\.venv\Scripts\python.exe"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto check
if exist "%OLD%" set "PY=%OLD%"
if not exist "%PY%" goto install
:check
"%PY%" -c "import fastapi,openpyxl,uvicorn,pydantic,telethon;from telethon.errors import FloodPremiumWaitError;from pydantic import field_validator" >nul 2>nul
if not errorlevel 1 goto run
:install
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto packages
python -m venv .venv
if errorlevel 1 goto bad
:packages
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto bad
:run
"%PY%" -X utf8 launch.py
if not errorlevel 1 exit /b 0
:bad
pause
exit /b 1
