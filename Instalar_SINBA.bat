@echo off
chcp 65001 >nul
setlocal EnableExtensions

title Instalador - Captura SINBA Urgencias
cd /d "%~dp0"
set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"

echo ============================================================
echo   INSTALADOR DE CAPTURA SINBA URGENCIAS (PDF + Edge)
echo   Carpeta: %APP_DIR%
echo ============================================================
echo.

:: ------------------------------------------------------------
:: 1. Verificar si Python ya esta instalado (evitando alias de Store)
:: ------------------------------------------------------------
set "PYTHON_CMD="
python -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=python"
    goto :PYTHON_READY
)

py -3 -c "import sys; assert sys.version_info >= (3, 10)" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=py -3"
    goto :PYTHON_READY
)

if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
    set "PYTHON_CMD=%LocalAppData%\Programs\Python\Python312\python.exe"
    set "PATH=%LocalAppData%\Programs\Python\Python312;%LocalAppData%\Programs\Python\Python312\Scripts;%PATH%"
    goto :PYTHON_READY
)

echo [1/3] Python 3.10+ no detectado. Descargando Python 3.12.10 (64-bit)...
set "PY_URL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
set "PY_INSTALLER=%TEMP%\python-3.12.10-amd64.exe"

powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%PY_URL%' -OutFile '%PY_INSTALLER%' -UseBasicParsing"
if not exist "%PY_INSTALLER%" (
    echo.
    echo ERROR: No se pudo descargar el instalador de Python desde python.org.
    echo Verifica tu conexion a internet o instala Python 3.12 manualmente con "Add python.exe to PATH".
    pause
    exit /b 1
)

echo Instalando Python 3.12 silenciosamente (PrependPath=1)...
"%PY_INSTALLER%" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_pip=1
if errorlevel 1 (
    echo ERROR: La instalacion de Python devolvio un error (%ERRORLEVEL%).
    del /q "%PY_INSTALLER%" >nul 2>&1
    pause
    exit /b 1
)
del /q "%PY_INSTALLER%" >nul 2>&1

set "PATH=%LocalAppData%\Programs\Python\Python312;%LocalAppData%\Programs\Python\Python312\Scripts;%PATH%"
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
    set "PYTHON_CMD=%LocalAppData%\Programs\Python\Python312\python.exe"
) else (
    set "PYTHON_CMD=python"
)

:PYTHON_READY
echo [1/3] Python verificado:
%PYTHON_CMD% --version
if errorlevel 1 (
    echo ERROR: No se pudo ejecutar Python despues de la instalacion.
    pause
    exit /b 1
)
echo.

:: ------------------------------------------------------------
:: 2. Instalar dependencias de Python (requirements.txt)
:: ------------------------------------------------------------
echo [2/3] Instalando dependencias desde requirements.txt...
%PYTHON_CMD% -m pip install --upgrade pip
%PYTHON_CMD% -m pip install -r "%APP_DIR%\requirements.txt"
if errorlevel 1 (
    echo.
    echo ERROR: Fallo la instalacion de paquetes de requirements.txt.
    echo Revisa tu conexion a internet o el firewall de la red.
    pause
    exit /b 1
)
echo Dependencias instaladas correctamente.
echo.

:: ------------------------------------------------------------
:: 3. Crear acceso directo "Captura SINBA" en el Escritorio
:: ------------------------------------------------------------
echo [3/3] Creando acceso directo "Captura SINBA" en el Escritorio...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$desktop = [Environment]::GetFolderPath('Desktop'); " ^
  "$lnkPath = Join-Path $desktop 'Captura SINBA.lnk'; " ^
  "$target = Join-Path '%APP_DIR%' 'Iniciar_SINBA.bat'; " ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$sc = $ws.CreateShortcut($lnkPath); " ^
  "$sc.TargetPath = $target; " ^
  "$sc.WorkingDirectory = '%APP_DIR%'; " ^
  "$sc.WindowStyle = 7; " ^
  "$sc.Description = 'Captura SINBA Urgencias PDF (Inicio silencioso)'; " ^
  "$edgeIcon = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'; " ^
  "if (-not (Test-Path $edgeIcon)) { $edgeIcon = 'C:\Program Files\Microsoft\Edge\Application\msedge.exe' }; " ^
  "if (Test-Path $edgeIcon) { $sc.IconLocation = ($edgeIcon + ',0') } else { $sc.IconLocation = 'shell32.dll,13' }; " ^
  "$sc.Save(); " ^
  "Write-Output ('Acceso directo creado en: ' + $lnkPath)"

if errorlevel 1 (
    echo AVISO: No se pudo crear el acceso directo automaticamente. Puedes ejecutar Iniciar_SINBA.bat directamente.
)

echo.
echo ============================================================
echo   INSTALACION COMPLETADA CON EXITO
echo   Usa el icono "Captura SINBA" en tu Escritorio para iniciar.
echo ============================================================
echo.
pause
endlocal
