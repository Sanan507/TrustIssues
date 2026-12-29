@echo off
setlocal
cd /d "%~dp0"
"%CD%\.venv\game\Scripts\python.exe" -I -S -B src\trust_issues\imitation_status.py
pause
