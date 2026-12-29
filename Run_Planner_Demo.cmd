@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
echo Trust Issues - Motion planner on a random layout
choice /c 46 /n /m "Choose stage 4 or 6: "
if errorlevel 3 exit /b 1
set "STAGE=4"
if errorlevel 2 set "STAGE=6"
"%CD%\.venv\game\Scripts\python.exe" -m trust_issues --bot --no-save --level %STAGE%
if errorlevel 1 pause
