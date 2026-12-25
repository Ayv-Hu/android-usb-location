@echo off
setlocal
cd /d "%~dp0"
where pythonw.exe >nul 2>nul
if errorlevel 1 (
  echo Python 3 was not found. Install Python 3.10 or newer first.
  pause
  exit /b 1
)
start "" pythonw.exe "%~dp0gui.py"
endlocal
