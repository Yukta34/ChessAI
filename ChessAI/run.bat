@echo off
rem Double-click this file to set up (first time only) and start ChessAI.
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating a private Python environment...
  %PY% -m venv .venv || goto error
)
".venv\Scripts\python.exe" -c "import flask" >nul 2>nul
if errorlevel 1 (
  echo Installing Flask, needs internet once...
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto error
)
".venv\Scripts\python.exe" -m chessai web
pause
exit /b 0
:error
echo.
echo Setup failed. Install Python 3.9 or newer from python.org, tick "Add python.exe to PATH", and try again.
pause
exit /b 1
