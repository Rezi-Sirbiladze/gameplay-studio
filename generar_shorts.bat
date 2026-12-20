@echo off
REM Arrastra un vídeo o una carpeta encima de este archivo para generar los Shorts.
REM Los Shorts se guardan en la carpeta "shorts_salida" junto al vídeo/carpeta de entrada.
chcp 65001 >nul
setlocal

if "%~1"=="" (
    echo Arrastra un video o una carpeta encima de este archivo.
    pause
    exit /b 1
)

set "ENTRADA=%~1"
if exist "%ENTRADA%\" (
    set "SALIDA=%ENTRADA%\shorts_salida"
) else (
    set "SALIDA=%~dp1shorts_salida"
)

REM Windows suele instalar Python como "py" (lanzador); si no, se usa "python".
set "PYTHON=python"
where py >nul 2>nul && set "PYTHON=py"

cd /d "%~dp0src"
%PYTHON% -m shorts "%ENTRADA%" -o "%SALIDA%" %2 %3 %4 %5 %6 %7 %8 %9

echo.
pause
