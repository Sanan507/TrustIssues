@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
set "PYTHON=%CD%\.venv\game\Scripts\python.exe"
echo Trust Issues - Live RL policy
echo.
echo 1. Stage 4 - selected successful layout 12001437
echo 2. Stage 6 - selected successful layout 12001600
echo 3. Stage 4 - random layout with selected climb controller
echo 4. Stage 6 - random layout with selected climb controller
echo.
echo Selected examples are reproducible demonstrations, not accuracy tests.
choice /c 1234 /n /m "Choose 1-4: "
set "MODE=%ERRORLEVEL%"
if "%MODE%"=="1" "%PYTHON%" -m trust_issues --rl --rl-dir rl_runs/showcase --level 4 --seed 12001437
if "%MODE%"=="2" "%PYTHON%" -m trust_issues --rl --rl-dir rl_runs/showcase --level 6 --seed 12001600
if "%MODE%"=="3" "%PYTHON%" -m trust_issues --rl --rl-dir rl_runs/skills --level 4
if "%MODE%"=="4" "%PYTHON%" -m trust_issues --rl --rl-dir rl_runs/skills --level 6
if errorlevel 1 pause

