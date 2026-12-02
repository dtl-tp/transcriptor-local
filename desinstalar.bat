@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title Desinstalador - Transcriptor Local

echo ===================================================================
echo   DESINSTALADOR (Transcriptor Local - 100%% Offline)
echo ===================================================================
echo.

set "TARGET_DIR=%LOCALAPPDATA%\Transcriptor"
set "CURRENT_DIR=%~dp0"
if "%CURRENT_DIR:~-1%"=="\" set "CURRENT_DIR=%CURRENT_DIR:~0,-1%"

set "INSTALL_DIR="
if exist "%TARGET_DIR%\main.py" (
    set "INSTALL_DIR=%TARGET_DIR%"
) else if exist "%CURRENT_DIR%\main.py" (
    set "INSTALL_DIR=%CURRENT_DIR%"
)

echo Este asistente detendrá los procesos activos de Transcriptor y
echo eliminará los accesos directos y los archivos de la aplicación
echo de tu equipo.
echo.
set /p "CONFIRM=¿Estás seguro de que deseas desinstalar Transcriptor? (S/N): "
if /i not "!CONFIRM!"=="S" (
    echo.
    echo [*] Desinstalación cancelada por el usuario.
    ping 127.0.0.1 -n 3 >nul
    exit /b 0
)

echo.
echo [*] Cerrando procesos activos de Transcriptor...
taskkill /F /IM pythonw.exe >nul 2>nul
taskkill /F /IM python.exe /FI "WINDOWTITLE eq Transcriptor*" >nul 2>nul

set "BACKUP_DIR="
if defined INSTALL_DIR (
    if exist "!INSTALL_DIR!\data" (
        echo.
        echo -------------------------------------------------------------------
        echo   COPIA DE SEGURIDAD DE TUS REUNIONES
        echo -------------------------------------------------------------------
        echo Se han detectado actas, notas y transcripciones en tu equipo.
        set /p "DO_BACKUP=¿Deseas guardar una copia de tus actas y notas en el Escritorio? (S/N): "
        if /i "!DO_BACKUP!"=="S" (
            set "BACKUP_DIR=%USERPROFILE%\Desktop\Respaldo_Transcriptor"
            echo [*] Creando copia de seguridad en: !BACKUP_DIR! ...
            if not exist "!BACKUP_DIR!" mkdir "!BACKUP_DIR!"
            robocopy "!INSTALL_DIR!\data" "!BACKUP_DIR!" /E /XD "audio" /R:1 /W:1 >nul
            echo [OK] Tus actas y transcripciones han quedado respaldadas en tu Escritorio.
        )
    )
)

echo.
echo [*] Eliminando accesos directos en Escritorio y Menú Inicio...

powershell -NoProfile -Command ^
  "$desktop = [Environment]::GetFolderPath('Desktop');" ^
  "$startMenu = [Environment]::GetFolderPath('Programs');" ^
  "Remove-Item "$desktop\Transcriptor Local.lnk" -Force -ErrorAction SilentlyContinue;" ^
  "Remove-Item "$desktop\Transcriptor.lnk" -Force -ErrorAction SilentlyContinue;" ^
  "Remove-Item "$startMenu\Transcriptor Local.lnk" -Force -ErrorAction SilentlyContinue;" ^
  "Remove-Item "$startMenu\Transcriptor.lnk" -Force -ErrorAction SilentlyContinue;" ^
  "Remove-Item "$startMenu\Desinstalar Transcriptor.lnk" -Force -ErrorAction SilentlyContinue;" >nul 2>nul

del /f /q "%USERPROFILE%\Desktop\Transcriptor Local.lnk" >nul 2>nul
del /f /q "%USERPROFILE%\Desktop\Transcriptor.lnk" >nul 2>nul
del /f /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Transcriptor Local.lnk" >nul 2>nul
del /f /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Transcriptor.lnk" >nul 2>nul
del /f /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Desinstalar Transcriptor.lnk" >nul 2>nul

reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /f >nul 2>nul

if exist "%TARGET_DIR%" (
    if /i "%CURRENT_DIR%"=="%TARGET_DIR%" (
        echo [*] Eliminando archivos de instalación en %TARGET_DIR% ...
        set "CLEANER=%TEMP%\remove_transcriptor_%RANDOM%.bat"
        (
            echo @echo off
            echo ping 127.0.0.1 -n 3 ^>nul
            echo rmdir /s /q "%TARGET_DIR%" ^>nul 2^>nul
            echo del /f /q "%%~f0" ^>nul 2^>nul
        ) > "!CLEANER!"
        start "" /b cmd /c "!CLEANER!"
    ) else (
        echo [*] Eliminando carpeta de instalación en %TARGET_DIR% ...
        rmdir /s /q "%TARGET_DIR%" >nul 2>nul
    )
)

echo.
echo ===================================================================
echo   [OK] DESINSTALACIÓN COMPLETADA EXITOSAMENTE
echo ===================================================================
echo.
echo - Se detuvieron los procesos del transcriptor.
echo - Se eliminaron los accesos directos del Escritorio y Menú Inicio.
echo - Se eliminó la carpeta de la aplicación en tu usuario (%LOCALAPPDATA%\Transcriptor).
if defined BACKUP_DIR (
    echo - Tu copia de seguridad de actas y notas está guardada en:
    echo   !BACKUP_DIR!
)
if /i not "%CURRENT_DIR%"=="%TARGET_DIR%" (
    echo.
    echo Nota: Si ejecutaste este archivo desde una carpeta descargada o pendrive,
    echo la instalación del sistema ya fue eliminada. Ya puedes borrar
    echo manualmente esta carpeta descargada si lo deseas.
)
echo.
pause
