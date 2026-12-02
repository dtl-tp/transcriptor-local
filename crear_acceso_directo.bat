@echo off
setlocal
cd /d "%~dp0"

echo ===================================================================
echo   CREANDO ACCESO DIRECTO SILENCIOSO (Transcriptor Local)
echo ===================================================================

set "PY_EXE=%~dp0runtime\pythonw.exe"
if not exist "%PY_EXE%" set "PY_EXE=%~dp0.venv\Scripts\pythonw.exe"

if not exist "%PY_EXE%" (
    echo [ERROR] No se encontro el ejecutable pythonw.exe en runtime ni en .venv
    pause
    exit /b 1
)

powershell -NoProfile -Command ^
  "$desktop = [Environment]::GetFolderPath('Desktop');" ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$s = $ws.CreateShortcut(\"$desktop\Transcriptor Local.lnk\");" ^
  "$s.TargetPath = '%PY_EXE%';" ^
  "$s.Arguments = 'main.py';" ^
  "$s.WorkingDirectory = '%~dp0';" ^
  "$s.Description = 'Transcriptor de Reuniones e IA 100%% Local (Offline)';" ^
  "$s.Save();"

if %errorlevel% equ 0 (
    echo.
    echo [OK] Acceso directo 'Transcriptor Local' creado en tu Escritorio.
    echo.
    echo [*] A partir de ahora podes iniciar la aplicacion haciendo doble clic
    echo     en ese icono de tu Escritorio.
    echo [*] No abrira ninguna ventana de terminal ni PowerShell.
    echo [*] Para cerrarla, solo dale clic al boton 'Detener y Salir' en la web.
    echo.
) else (
    echo.
    echo [!] Ocurrio un error al crear el acceso directo en el Escritorio.
    echo.
)

pause
