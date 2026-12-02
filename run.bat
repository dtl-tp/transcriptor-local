@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
setlocal enabledelayedexpansion
title Transcriptor Local - Granola Stack

echo ===================================================================
echo   INICIANDO TRANSCRIPTOR LOCAL (Granola Stack 100%% Offline)
echo ===================================================================

cd /d "%~dp0"

:: Verificar si el entorno virtual ya esta listo
if exist ".venv\Scripts\python.exe" goto :run_app

:: Verificar instalacion de Python en el sistema si no existe el venv
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] No se encontro Python en el PATH del sistema.
    echo Por favor instala Python 3.10 o superior desde https://www.python.org/
    pause
    exit /b 1
)

echo [*] Configurando entorno virtual por primera vez (.venv)...
python -m venv .venv
if %errorlevel% neq 0 (
    echo [ERROR] No se pudo crear el entorno virtual.
    pause
    exit /b 1
)

echo [*] Instalando dependencias necesarias (esto se realiza una sola vez)...
"%~dp0.venv\Scripts\python.exe" -m pip install --upgrade pip
"%~dp0.venv\Scripts\pip.exe" install -r requirements.txt
if %errorlevel% neq 0 (
    echo [ERROR] Error instalando dependencias.
    pause
    exit /b 1
)

:run_app
echo.
echo [*] Entorno virtual activo.
echo [*] Iniciando servidor FastAPI en http://127.0.0.1:8765 ...
echo [*] Si tu navegador no se abre de forma automatica, ingresa a:
echo     http://127.0.0.1:8765
echo.

"%~dp0.venv\Scripts\python.exe" main.py

if %errorlevel% neq 0 (
    echo.
    echo [!] La aplicacion se cerro con errores.
    pause
)
