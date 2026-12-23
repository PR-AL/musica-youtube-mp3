@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creando el entorno virtual e instalando dependencias...
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)

".venv\Scripts\python.exe" app.py
goto :eof

:error
echo.
echo No se pudo preparar el entorno. Comprueba que Python este instalado y vuelve a intentarlo.
pause
