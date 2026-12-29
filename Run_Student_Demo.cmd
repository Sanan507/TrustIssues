@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
set "OPENBLAS_NUM_THREADS=1"
echo Trust Issues - Standalone imitation network - random layout
choice /c 46 /n /m "Choose stage 4 or 6: "
if errorlevel 3 exit /b 1
set "STAGE=4"
if errorlevel 2 set "STAGE=6"
"%CD%\.venv\game\Scripts\python.exe" -m trust_issues --student --no-save --level %STAGE%
if errorlevel 1 pause
