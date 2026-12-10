@echo off
setlocal
cd /d "%~dp0"
title Legacy Display V1.0 AUTO MONITOR - Stable URL
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3 -m venv .venv
if errorlevel 1 goto failed
goto deps
:try_python
where python >nul 2>nul
if errorlevel 1 goto no_python
python -m venv .venv
if errorlevel 1 goto failed
:deps
".venv\Scripts\python.exe" -c "import mss; from PIL import Image" >nul 2>nul
if not errorlevel 1 goto run
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
:run
echo.
echo Auto monitor: iPad and iPhone each control their own VDD; idle 15s = OFF.
echo Physical monitors kept active; VDD UID256 and UID257 only.
echo Touch control allows iPad/iPhone to move/click your shared PC mouse.
if /I "%~1"=="--startup" goto autoquiet
choice /C NY /N /M "Enable touch control? [N/Y]: "
if errorlevel 2 goto touch
".venv\Scripts\python.exe" server.py --auto
goto end
:touch
".venv\Scripts\python.exe" server.py --auto --touch
goto end
:autoquiet
".venv\Scripts\python.exe" server.py --auto
goto startupend
:no_python
echo Install Python 3.10 or newer from https://www.python.org/downloads/windows/
echo Check Add Python to PATH during setup, then run START.bat again.
goto end
:failed
echo Setup failed. Check Python installation, internet connection and folder write permissions.
:end
if /I "%~1"=="--startup" goto startupend
pause
:startupend
