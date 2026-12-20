@echo off
REM Abre la app de escritorio del generador de Shorts (sin ventana de consola).
REM La primera vez: py -m pip install -r src\requirements-app.txt
cd /d "%~dp0src"
where pyw >nul 2>nul && (start "" pyw -m shorts_app & exit /b 0)
start "" pythonw -m shorts_app
