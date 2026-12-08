@echo off
chcp 65001 >nul
setlocal EnableExtensions

cd /d "%~dp0"
set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"
set "LAUNCHER=%APP_DIR%\lanzador_sinba.py"

if not exist "%LAUNCHER%" (
    echo ERROR: No se encontro lanzador_sinba.py en "%APP_DIR%".
    pause
    exit /b 1
)

:: ------------------------------------------------------------
:: 1. Ejecutar silenciosamente con pythonw.exe (sin consola)
:: ------------------------------------------------------------
for /f "delims=" %%P in ('where pythonw.exe 2^>nul') do (
    echo "%%P" | find /i "WindowsApps" >nul
    if errorlevel 1 (
        start "" "%%P" "%LAUNCHER%"
        exit /b 0
    )
)

if exist "%LocalAppData%\Programs\Python\Python312\pythonw.exe" (
    start "" "%LocalAppData%\Programs\Python\Python312\pythonw.exe" "%LAUNCHER%"
    exit /b 0
)

for /f "delims=" %%P in ('where pyw.exe 2^>nul') do (
    start "" "%%P" -3 "%LAUNCHER%"
    exit /b 0
)

for /f "delims=" %%P in ('where python.exe 2^>nul') do (
    echo "%%P" | find /i "WindowsApps" >nul
    if errorlevel 1 (
        if exist "%%~dpPpythonw.exe" (
            start "" "%%~dpPpythonw.exe" "%LAUNCHER%"
            exit /b 0
        )
    )
)

:: ------------------------------------------------------------
:: 2. Respaldo con python.exe si pythonw no esta disponible
:: ------------------------------------------------------------
for /f "delims=" %%P in ('where python.exe 2^>nul') do (
    echo "%%P" | find /i "WindowsApps" >nul
    if errorlevel 1 (
        start "" /min "%%P" "%LAUNCHER%"
        exit /b 0
    )
)

for /f "delims=" %%P in ('where py.exe 2^>nul') do (
    start "" /min "%%P" -3 "%LAUNCHER%"
    exit /b 0
)

if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
    start "" /min "%LocalAppData%\Programs\Python\Python312\python.exe" "%LAUNCHER%"
    exit /b 0
)

echo ERROR: No se encontro Python instalado en este equipo.
echo Ejecuta primero Instalar_SINBA.bat para instalar Python y las dependencias.
pause
exit /b 1
