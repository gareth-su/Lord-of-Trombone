@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
call "%~dp0tools\find_python.bat"
if errorlevel 1 exit /b 1
if /i "%~1"=="--check" goto check
"%PY_EXE%" "%~dp0autoplay_app.py" --background
if not errorlevel 1 exit /b 0
if defined SLIDEPILOT_NO_PAUSE exit /b 1
if defined SLIDEPILOT_PYTHON goto failed
choice /C YN /N /M "是否联网安装桌面组件到本项目的 .venv 并启动？[Y/N] "
if errorlevel 2 exit /b 1
if not errorlevel 1 exit /b 1
set "SLIDEPILOT_NO_PAUSE=1"
call "%~dp0setup_app.bat"
if errorlevel 1 goto failed
"%~dp0.venv\Scripts\python.exe" "%~dp0autoplay_app.py" --background
if errorlevel 1 goto failed
exit /b 0
:check
"%PY_EXE%" "%~dp0autoplay_app.py" --check-ui
exit /b %errorlevel%
:failed
echo 无法启动桌面版，请检查 Python 环境和 requirements-ui.txt。
pause
exit /b 1
