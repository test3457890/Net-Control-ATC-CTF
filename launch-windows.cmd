@echo off
setlocal
cd /d "%~dp0"
if exist "..\runtime\git\cmd\git.exe" set "PATH=%~dp0..\runtime\git\cmd;%PATH%"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import flask, yaml, tomlkit, netcontrol.desktop" >nul 2>&1
  if not errorlevel 1 goto launch
)
if exist "..\runtime\python\python.exe" goto use_private_python
where py >nul 2>&1
if errorlevel 1 goto use_python
py -3 -c "import sys; raise SystemExit(sys.version_info[:2] < (3, 11))" >nul 2>&1
if errorlevel 1 goto use_python
py -3 install\bootstrap.py
if errorlevel 1 goto failed
goto launch
:use_private_python
"..\runtime\python\python.exe" install\bootstrap.py
if errorlevel 1 goto failed
goto launch
:use_python
where python >nul 2>&1
if errorlevel 1 (
  echo Install Python 3.11 or newer with Tk support and add Python to PATH.
  goto failed
)
python install\bootstrap.py
if errorlevel 1 goto failed
:launch
".venv\Scripts\python.exe" -m netcontrol.desktop %*
if errorlevel 1 goto failed
exit /b 0
:failed
if /i not "%~1"=="--check-install" pause
exit /b 1
