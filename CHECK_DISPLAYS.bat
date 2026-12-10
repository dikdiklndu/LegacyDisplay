@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe -c "from server import dpi_setup; dpi_setup(); import auto_display as a; import ctypes; print(a.describe(a.active_displays())); print(a.ccd_targets(ctypes.WinDLL('user32'), all_paths=True))"
pause
