@echo off
setlocal
cd /d "%~dp0"
if not exist ".build-venv\Scripts\python.exe" (
  py -3.13 -m venv .build-venv
  if errorlevel 1 goto failed
)
set "PY=.build-venv\Scripts\python.exe"
"%PY%" -c "import sys, tkinter; assert sys.platform == 'win32' and sys.maxsize > 2**32 and sys.version_info[:2] == (3,13)"
if errorlevel 1 goto failed
"%PY%" -m pip install -r requirements-desktop.txt "pyinstaller>=6.12,<7"
if errorlevel 1 goto failed
"%PY%" -m unittest test_v4 test_desktop
if errorlevel 1 goto failed
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name LegacyDisplay --icon legacy.ico --add-data "viewer.html:." --add-data "iphone.html:." --hidden-import pystray._win32 --hidden-import mss.windows desktop.pyw
if errorlevel 1 goto failed
copy /Y "dist\LegacyDisplay.exe" "LegacyDisplay.exe" >nul
if errorlevel 1 goto failed
echo.
echo Build complete: %CD%\LegacyDisplay.exe
echo Stop other Legacy Display instances before opening the EXE.
pause
exit /b 0
:failed
echo Build failed. Install Python 3.13 x64 with Tkinter and py launcher. Close any running LegacyDisplay.exe and check errors above.
pause
exit /b 1
