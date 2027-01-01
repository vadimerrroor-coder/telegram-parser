@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto check
py -3 -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto python
py -3 -m venv .venv
if errorlevel 1 goto bad
goto packages
:python
python -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto missing
python -m venv .venv
if errorlevel 1 goto bad
goto packages
:check
"%PY%" -c "import fastapi,openpyxl,uvicorn,pydantic,telethon;from telethon.errors import FloodPremiumWaitError;from pydantic import field_validator" >nul 2>nul
if not errorlevel 1 goto run
:packages
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto bad
:run
"%PY%" -X utf8 launch.py
if not errorlevel 1 exit /b 0
goto bad
:missing
echo Atlas - Python 3.10+ required. See README.md.
:bad
pause
exit /b 1
