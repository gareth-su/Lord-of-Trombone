@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "SCRIPT_DIR=%~dp0"
call "%~dp0tools\find_python.bat"
if errorlevel 1 exit /b 1
"%PY_EXE%" "%SCRIPT_DIR%trombone_autoplay.py" list --index "%SCRIPT_DIR%charts_index.json" --limit 0
set "RC=%errorlevel%"
if not defined SLIDEPILOT_NO_PAUSE pause
exit /b %RC%
