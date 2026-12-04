@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0background.ps1" -Action Remove
if errorlevel 1 pause
