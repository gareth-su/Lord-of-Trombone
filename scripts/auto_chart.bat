@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
set "SCRIPT_DIR=%~dp0"
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1
set "AUDIO=%~1"
if "%AUDIO%"=="" (
  echo Drag an audio file onto this batch file, or run:
  echo auto_chart.bat "path\to\song.mp3" --duration 60 --auto-start-vocals
  if not defined SLIDEPILOT_NO_PAUSE pause
  exit /b 1
)
"%PY_EXE%" "%SCRIPT_DIR%..\tools\chart_drafts.py" generate --audio %*
set "RC=%errorlevel%"
if not defined SLIDEPILOT_NO_PAUSE pause
exit /b %RC%
