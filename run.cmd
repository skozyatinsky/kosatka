@echo off
rem ======================================================================
rem run.cmd — Канонический запуск iskinosfera-orca для Windows CMD
rem «Правило одного клика»: без параметров, единый перехват Ctrl+C [y/N]
rem ======================================================================
setlocal

cd /d "%~dp0"

if not "%~1"=="" (
    echo Использование: run.cmd 1>&2
    exit /b 2
)

set "RUNNER="
if exist "docs\dev\standard\tools\interactive_runner.py" (
    set "RUNNER=docs\dev\standard\tools\interactive_runner.py"
) else if exist "tools\interactive_runner.py" (
    set "RUNNER=tools\interactive_runner.py"
)

set "PYTHON_BIN=python"
if exist ".venv\Scripts\python.exe" set "PYTHON_BIN=.venv\Scripts\python.exe"

where "%PYTHON_BIN%" >nul 2>&1
if %ERRORLEVEL% equ 0 (
    if not "%RUNNER%"=="" (
        "%PYTHON_BIN%" "%RUNNER%" --name "iskinosfera-orca" -- pnpm run dev
        exit /b %errorlevel%
    )
)

pnpm run dev
exit /b %errorlevel%
