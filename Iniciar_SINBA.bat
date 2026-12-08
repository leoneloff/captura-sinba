@echo off
chcp 65001 >nul
setlocal EnableExtensions

title Captura SINBA Urgencias (Localhost:8000)
cd /d "%~dp0"
set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"
set "SINBA_PORT=8000"
set "SINBA_URL=https://sinba.salud.gob.mx/SIS-SEUL/08_Chihuahua"
set "APP_URL=http://127.0.0.1:%SINBA_PORT%"

:: ------------------------------------------------------------
:: 1. Localizar Python
:: ------------------------------------------------------------
set "PYTHON_CMD="
python -c "import sys" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=python"
) else (
    py -3 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=py -3"
    ) else if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
        set "PYTHON_CMD=%LocalAppData%\Programs\Python\Python312\python.exe"
    )
)

if "%PYTHON_CMD%"=="" (
    echo ERROR: No se encontro Python instalado en este equipo.
    echo Ejecuta primero Instalar_SINBA.bat para instalar Python y las dependencias.
    pause
    exit /b 1
)

:: ------------------------------------------------------------
:: 2. Iniciar Microsoft Edge en modo depuracion (--remote-debugging-port=9222)
:: ------------------------------------------------------------
powershell -NoProfile -ExecutionPolicy Bypass -Command "$c = New-Object Net.Sockets.TcpClient; try { $ar = $c.BeginConnect('127.0.0.1', 9222, $null, $null); if ($ar.AsyncWaitHandle.WaitOne(350)) { $c.EndConnect($ar); exit 0 } else { exit 1 } } catch { exit 1 } finally { $c.Close() }"
if not errorlevel 1 (
    echo [Edge] Microsoft Edge ya esta activo en el puerto 9222.
) else (
    echo [Edge] Iniciando Microsoft Edge con --remote-debugging-port=9222...
    set "EDGE_EXE="
    if exist "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" set "EDGE_EXE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    if "%EDGE_EXE%"=="" if exist "C:\Program Files\Microsoft\Edge\Application\msedge.exe" set "EDGE_EXE=C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    if "%EDGE_EXE%"=="" if exist "%LocalAppData%\Microsoft\Edge\Application\msedge.exe" set "EDGE_EXE=%LocalAppData%\Microsoft\Edge\Application\msedge.exe"

    if not "%EDGE_EXE%"=="" (
        start "" "%EDGE_EXE%" --remote-debugging-port=9222 --user-data-dir="%APP_DIR%\edge_perfil_sinba" --no-first-run "%SINBA_URL%"
    ) else (
        start "" msedge --remote-debugging-port=9222 --user-data-dir="%APP_DIR%\edge_perfil_sinba" --no-first-run "%SINBA_URL%"
    )
)

:: ------------------------------------------------------------
:: 3. Esperar en segundo plano a que el puerto 8000 responda antes de abrir la web
:: ------------------------------------------------------------
echo [App] Esperando a que %APP_URL% este listo para abrir el navegador...
start "" /min powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command ^
  "$ready = $false; " ^
  "for ($i = 0; $i -lt 90; $i++) { " ^
  "  $c = New-Object Net.Sockets.TcpClient; " ^
  "  try { " ^
  "    $ar = $c.BeginConnect('127.0.0.1', %SINBA_PORT%, $null, $null); " ^
  "    if ($ar.AsyncWaitHandle.WaitOne(250)) { $c.EndConnect($ar); $ready = $true; break } " ^
  "  } catch {} finally { $c.Close() }; " ^
  "  Start-Sleep -Milliseconds 350; " ^
  "}; " ^
  "if ($ready) { Start-Sleep -Milliseconds 300; Start-Process '%APP_URL%' }"

:: ------------------------------------------------------------
:: 4. Ejecutar servidor FastAPI con soporte de reinicio automatico tras actualizar
:: ------------------------------------------------------------
set "SINBA_SUPERVISOR=1"

:RUN_SERVER
echo.
echo [App] Iniciando Captura SINBA en %APP_URL% ...
echo       (No cierres esta ventana mientras estes capturando en SINBA)
echo.
%PYTHON_CMD% "%APP_DIR%\app.py"
set "EXIT_CODE=%ERRORLEVEL%"

if "%EXIT_CODE%"=="42" (
    echo.
    echo [Update] Actualizacion instalada. Reiniciando servidor Captura SINBA...
    timeout /t 1 /nobreak >nul
    goto :RUN_SERVER
)

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [Error] El servidor se detuvo con codigo %EXIT_CODE%.
    pause
)

endlocal
