@echo off
setlocal
cd /d "%~dp0"

echo === AutoSub-Learn ===
if not exist ".venv\Scripts\python.exe" (
    echo Creez mediul virtual Python...
    py -3 -m venv .venv
    if errorlevel 1 goto error
)
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto error
python -m pip install -r requirements.txt
if errorlevel 1 goto error

set AUTOSUB_HOST=127.0.0.1
set AUTOSUB_PORT=8765
start "AutoSub-Learn" http://127.0.0.1:8765
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
if errorlevel 1 goto error
goto end

:error
echo.
echo Pornirea a esuat. Verifica Python 3.10+ si conexiunea la internet pentru instalarea pachetelor.
pause
:end
endlocal
