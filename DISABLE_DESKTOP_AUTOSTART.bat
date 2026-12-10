@echo off
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v LegacyDisplayV42 /f
pause
