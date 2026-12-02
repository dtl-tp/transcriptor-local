@echo off
setlocal enabledelayedexpansion
title Instalador Corporativo - Transcriptor Local

echo ===================================================================
echo   INSTALADOR CORPORATIVO (Transcriptor Local - 100%% Offline)
echo   Compatible con Politicas de Seguridad y Antivirus Corporativos
echo ===================================================================
echo.

:: 1. Detener procesos previos que pudieran tener archivos bloqueados en ejecucion
taskkill /F /IM pythonw.exe >nul 2>nul
taskkill /F /IM python.exe /FI "WINDOWTITLE eq Transcriptor*" >nul 2>nul

set "TARGET_DIR=%LOCALAPPDATA%\Transcriptor"
set "SOURCE_DIR=%~dp0"
if "%SOURCE_DIR:~-1%"=="\" set "SOURCE_DIR=%SOURCE_DIR:~0,-1%"

if /i "%SOURCE_DIR%"=="%TARGET_DIR%" (
    echo [*] Ya te encuentras en el directorio de instalacion: %TARGET_DIR%
    goto :create_shortcuts
)

echo [*] Instalando Transcriptor en tu espacio de usuario:
echo     Destino: %TARGET_DIR%
echo     (No requiere permisos de Administrador ni acceso a C:\Program Files)
echo.

if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"

echo [*] Copiando archivos y modelos pre-descargados (esto puede tardar unos segundos)...
robocopy "%SOURCE_DIR%" "%TARGET_DIR%" /E /XD ".git" "__pycache__" ".venv" /XF "*.log" "transcriptor.db*" /R:1 /W:1 >nul

if errorlevel 8 (
    echo [ERROR] Ocurrio un error al copiar los archivos.
    echo         Verifica que tengas espacio en disco o permisos en %%LOCALAPPDATA%%.
    pause
    exit /b 1
)

:create_shortcuts
echo [*] Creando accesos directos silenciosos en Escritorio y Menu Inicio...

set "EXE_PATH=%TARGET_DIR%\runtime\pythonw.exe"
if not exist "%EXE_PATH%" set "EXE_PATH=%TARGET_DIR%\.venv\Scripts\pythonw.exe"

:: Metodo 1: Creacion via PowerShell COM
powershell -NoProfile -Command ^
  "$desktop = [Environment]::GetFolderPath('Desktop');" ^
  "$startMenu = [Environment]::GetFolderPath('Programs');" ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$s1 = $ws.CreateShortcut(\"$desktop\Transcriptor Local.lnk\");" ^
  "$s1.TargetPath = '%EXE_PATH%';" ^
  "$s1.Arguments = 'main.py';" ^
  "$s1.WorkingDirectory = '%TARGET_DIR%';" ^
  "$s1.Description = 'Transcriptor de Reuniones e IA 100%% Local';" ^
  "$s1.Save();" ^
  "$s2 = $ws.CreateShortcut(\"$startMenu\Transcriptor Local.lnk\");" ^
  "$s2.TargetPath = '%EXE_PATH%';" ^
  "$s2.Arguments = 'main.py';" ^
  "$s2.WorkingDirectory = '%TARGET_DIR%';" ^
  "$s2.Description = 'Transcriptor de Reuniones e IA 100%% Local';" ^
  "$s2.Save();" ^
  "$s3 = $ws.CreateShortcut(\"$startMenu\Desinstalar Transcriptor.lnk\");" ^
  "$s3.TargetPath = '%TARGET_DIR%\desinstalar.bat';" ^
  "$s3.WorkingDirectory = '%TARGET_DIR%';" ^
  "$s3.Description = 'Desinstalar Transcriptor Local de este equipo';" ^
  "$s3.Save();" >nul 2>nul

:: Registrar en Aplicaciones de Windows (Permite desinstalar desde Configuracion -> Aplicaciones)
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /v "DisplayName" /d "Transcriptor Local" /f >nul 2>nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /v "DisplayVersion" /d "1.1.0" /f >nul 2>nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /v "Publisher" /d "Transcriptor" /f >nul 2>nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /v "UninstallString" /d "\"%TARGET_DIR%\desinstalar.bat\"" /f >nul 2>nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /v "InstallLocation" /d "\"%TARGET_DIR%\"" /f >nul 2>nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /v "NoModify" /t REG_DWORD /d 1 /f >nul 2>nul
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptorLocal" /v "NoRepair" /t REG_DWORD /d 1 /f >nul 2>nul

:: Metodo 2 (Fallback si PowerShell esta bloqueado por AppLocker/GPO): Copia directa de .lnk precompilado
if not exist "%USERPROFILE%\Desktop\Transcriptor Local.lnk" (
    if exist "%TARGET_DIR%\Transcriptor.lnk" (
        copy "%TARGET_DIR%\Transcriptor.lnk" "%USERPROFILE%\Desktop\Transcriptor Local.lnk" /Y >nul 2>nul
        copy "%TARGET_DIR%\Transcriptor.lnk" "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Transcriptor Local.lnk" /Y >nul 2>nul
    )
)

echo.
echo ===================================================================
echo   [OK] INSTALACION COMPLETADA EXITOSAMENTE
echo ===================================================================
echo.
echo 1. Se ha creado el icono 'Transcriptor Local' en tu Escritorio y Menu Inicio.
echo 2. Al abrirlo, arrancara de forma 100%% silenciosa (sin terminal ni PowerShell).
echo 3. Los modelos estan empaquetados localmente: no necesita conexion a internet.
echo 4. Para cerrar la aplicacion, presiona 'Detener y Salir' en la web.
echo 5. Para desinstalarla en el futuro, ejecuta 'desinstalar.bat' o usa 'Desinstalar Transcriptor' en el Menu Inicio.
echo.
pause
