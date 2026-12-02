@echo off
rem Arranque con doble clic en Windows. Opciones: iniciar.bat -MLflow   o   iniciar.bat -Detener
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar.ps1" %*
if errorlevel 1 pause
