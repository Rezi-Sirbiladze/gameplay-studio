@echo off
REM Empaqueta la app en dist\GameplayStudio\GameplayStudio.exe (necesita ffmpeg en el PATH al usarla).
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHON=python"
where py >nul 2>nul && set "PYTHON=py"
%PYTHON% -m pip install -r src\requirements-app.txt pyinstaller || goto :error
%PYTHON% -m PyInstaller --noconfirm --clean GameplayStudio.spec || goto :error
echo.
echo Listo: dist\GameplayStudio\GameplayStudio.exe
pause
exit /b 0
:error
echo.
echo Algo fallo: revisa los mensajes de arriba.
pause
exit /b 1
