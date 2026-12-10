@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import mss, PIL, pystray, tkinter" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements-desktop.txt
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import tkinter, pystray, mss, PIL" >nul 2>nul
if errorlevel 1 goto failed
start "" ".venv\Scripts\pythonw.exe" "%~dp0desktop.pyw"
exit /b 0
:failed
echo Desktop setup failed. Check Python, tkinter and pip. START.bat is still available.
pause
exit /b 1
