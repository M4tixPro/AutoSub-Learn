@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
set "BUILD_OK=0"

REM ===================================================================
REM  AutoSub Learn - build exe (PyInstaller, one-folder) + instalator
REM ===================================================================
REM  Ruleaza:  installer\build_exe.bat        (din orice director)
REM  Optiuni (variabile de mediu, setate INAINTE de apel):
REM    AUTOSUB_VENV=1      foloseste venv-ul .venv din radacina, nu creeaza altul
REM    AUTOSUB_SKIP_PIP=1  nu reinstaleaza dependentele
REM    AUTOSUB_CONSOLE=1   exe-ul pastreaza fereastra de console (debug)
REM    AUTOSUB_INNO=0      nu incerca Inno Setup la final
REM ===================================================================

set "SPEC_DIR=%~dp0"
pushd "%SPEC_DIR%.."
set "ROOT=%CD%"
set "VENV_DIR=%SPEC_DIR%.venv-build"
set "DIST_DIR=%SPEC_DIR%dist"
set "WORK_DIR=%SPEC_DIR%build"
set "EXE_NAME=AutoSubLearn"
set "DIST_NAME=AutoSubLearn"
set "APP_DIR=%DIST_DIR%\%DIST_NAME%"

echo(
echo =========================================================
echo  AutoSub Learn - build PyInstaller (one-folder)
echo  radacina proiect: %ROOT%
echo =========================================================
echo(

REM ---------------------------------------------------------------
REM 1. Python 3, 64-bit
REM ---------------------------------------------------------------
set "PYTHON_CMD="
where py >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py -3"
if defined PYTHON_CMD goto :python_ok
where python >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=python"
if defined PYTHON_CMD goto :python_ok
echo [EROARE] Nu gasesc Python. Instaleaza Python 3.10-3.12 pe 64-bit din python.org.
goto :fail
:python_ok
echo [1/6] Python: !PYTHON_CMD!
!PYTHON_CMD! -c "import sys,struct;print('      versiune', sys.version.split()[0], struct.calcsize('P')*8, 'bit')"
if errorlevel 1 goto :python_bad
!PYTHON_CMD! -c "import struct,sys;sys.exit(0 if struct.calcsize('P')*8==64 else 1)"
if errorlevel 1 (
    echo [EROARE] Am nevoie de Python 64-bit, dar interpretul este 32-bit.
    goto :fail
)
goto :python_ready
:python_bad
echo [EROARE] Interpretul Python gasit nu ruleaza.
goto :fail
:python_ready

REM ---------------------------------------------------------------
REM 2. Virtual environment de build, izolat de restul sistemului
REM ---------------------------------------------------------------
if not defined AUTOSUB_VENV goto :venv_default
if not exist "%ROOT%\.venv\Scripts\python.exe" goto :venv_default
set "VENV_DIR=%ROOT%\.venv"
:venv_default
if exist "%VENV_DIR%\Scripts\python.exe" goto :venv_ready
echo [2/6] Creez venv-ul de build in %VENV_DIR% ...
!PYTHON_CMD! -m venv "%VENV_DIR%"
if errorlevel 1 (
    echo [EROARE] 'python -m venv' a esuat.
    goto :fail
)
goto :venv_ready
:venv_ready
echo [2/6] Venv de build: %VENV_DIR%
call "%VENV_DIR%\Scripts\activate.bat"
set "PY=%VENV_DIR%\Scripts\python.exe"

REM ---------------------------------------------------------------
REM 3. Dependente (runtime + build)
REM ---------------------------------------------------------------
if defined AUTOSUB_SKIP_PIP (
    echo [3/6] AUTOSUB_SKIP_PIP este activat - nu instalez dependintele.
    goto :deps_ready
)
echo [3/6] Instalez dependentele - dureaza, ctranslate2/onnxruntime sunt mari ...
"!PY!" -m pip install --upgrade pip setuptools wheel
if not exist "%ROOT%\requirements.txt" goto :deps_no_app
"!PY!" -m pip install -r "%ROOT%\requirements.txt"
if errorlevel 1 (
    echo [EROARE] 'pip install -r requirements.txt' a esuat.
    goto :fail
)
:deps_no_app
"!PY!" -m pip install -r "%SPEC_DIR%requirements-build.txt"
if errorlevel 1 (
    echo [EROARE] 'pip install -r installer\requirements-build.txt' a esuat.
    goto :fail
)
:deps_ready

REM ---------------------------------------------------------------
REM 4. Verificari de structura inainte de build
REM ---------------------------------------------------------------
echo [4/6] Verific structura proiectului ...
if not exist "%ROOT%\app\main.py" (
    echo [EROARE] Lipsa app\main.py - asteapta ca implementarea Core sa fie disponibila.
    goto :fail
)
if not exist "%ROOT%\app\static" (
    echo [EROARE] Lipsa app\static - PyInstaller trebuie sa impacheteze asset-urile UI.
    goto :fail
)
if not exist "%SPEC_DIR%launcher.py" (
    echo [EROARE] Lipsa installer\launcher.py.
    goto :fail
)
if not exist "%SPEC_DIR%autosub.spec" (
    echo [EROARE] Lipsa installer\autosub.spec.
    goto :fail
)
if not exist "%SPEC_DIR%assets\icon.ico" echo [AVERTISMENT] Lipsa installer\assets\icon.ico - folosesc iconita standard.
if exist "%APP_DIR%" rmdir /s /q "%APP_DIR%"
if exist "%WORK_DIR%\pyi" rmdir /s /q "%WORK_DIR%\pyi"

REM ---------------------------------------------------------------
REM 5. PyInstaller
REM ---------------------------------------------------------------
echo(
echo [5/6] Rulez PyInstaller ...
set "AUTOSUB_ROOT=%ROOT%"
set "AUTOSUB_EXE_NAME=%EXE_NAME%"
set "AUTOSUB_DIST_NAME=%DIST_NAME%"
"!PY!" -m PyInstaller --noconfirm --clean --distpath "%DIST_DIR%" --workpath "%WORK_DIR%\pyi" "%SPEC_DIR%autosub.spec"
if errorlevel 1 (
    echo [EROARE] PyInstaller a esuat - citeste logul de mai sus.
    goto :fail
)
if not exist "%APP_DIR%\%EXE_NAME%.exe" (
    echo [EROARE] Nu a rezultat %APP_DIR%\%EXE_NAME%.exe
    goto :fail
)
"!PY!" -c "import pathlib;p=pathlib.Path(r'%APP_DIR%');print('      bundle:', sum(f.stat().st_size for f in p.rglob('*') if f.is_file())//1048576, 'MB')"
if not defined AUTOSUB_CONSOLE goto :smoke_skip
"%APP_DIR%\%EXE_NAME%.exe" --version >nul 2>nul
if errorlevel 1 echo [AVERTISMENT] Exe-ul nu a raspuns la --version.
:smoke_skip

REM ---------------------------------------------------------------
REM 6. Instalator Inno Setup (optional)
REM ---------------------------------------------------------------
if defined AUTOSUB_INNO if "%AUTOSUB_INNO%"=="0" goto :inno_skip
set "ISCC_EXE="
where iscc >nul 2>nul
if not errorlevel 1 set "ISCC_EXE=iscc"
if defined ISCC_EXE goto :inno_run
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if defined ISCC_EXE goto :inno_run
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if defined ISCC_EXE goto :inno_run
echo(
echo [6/6] Nu gasesc ISCC.exe - sar peste instalator.
echo       Instaleaza Inno Setup 6 din https://jrsoftware.org/isdl.php apoi ruleaza din nou.
echo       Manual: iscc installer\installer.iss
goto :inno_skip
:inno_run
echo(
echo [6/6] Construiesc instalatorul cu "!ISCC_EXE!" ...
"!ISCC_EXE!" "%SPEC_DIR%installer.iss"
if errorlevel 1 (
    echo [EROARE] Inno Setup a esuat.
    goto :fail
)
:inno_skip

echo(
echo =========================================================
echo  BUILD REUSIT
echo  aplicatie  : %APP_DIR%
echo  instalator : %SPEC_DIR%output
echo =========================================================
echo(
echo  Test rapid: "%APP_DIR%\%EXE_NAME%.exe"
echo  La prima rulare faster-whisper descarca modelul Whisper din internet.
set "BUILD_OK=1"
start "" explorer "%APP_DIR%"
goto :end

:fail
echo(
echo =========================================================
echo  BUILD ESUAT - vezi mesajele de mai sus.
echo =========================================================

:end
popd
if "%BUILD_OK%"=="1" (
    endlocal
    exit /b 0
)
endlocal
exit /b 1
