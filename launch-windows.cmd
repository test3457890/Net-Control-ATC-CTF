@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 install\bootstrap.py
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m netcontrol.desktop
if errorlevel 1 pause
