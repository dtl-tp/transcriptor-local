@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0runtime\pythonw.exe" (
    start "" "%~dp0runtime\pythonw.exe" main.py
    exit /b 0
)

if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" main.py
    exit /b 0
)

echo [ERROR] No se encontro el runtime de Python en runtime ni en .venv
pause
