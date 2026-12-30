@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONUTF8=1"
call "%~dp0find_python.bat"
if errorlevel 1 exit /b 1
set "LOCAL_PY=%~dp0..\.venv\Scripts\python.exe"
if exist "%LOCAL_PY%" goto install
if exist "%~dp0..\.venv" (
    echo .venv 目录不完整，请检查项目中的 Python 环境。
    goto failed
)
echo 正在本项目中创建桌面环境...
"%PY_EXE%" -m venv "%~dp0..\.venv"
if errorlevel 1 goto failed
:install
"%LOCAL_PY%" -c "import sys;sys.exit(sys.prefix == sys.base_prefix)"
if errorlevel 1 goto failed
"%LOCAL_PY%" -m pip --version >nul 2>nul
if errorlevel 1 "%LOCAL_PY%" -m ensurepip
if errorlevel 1 goto failed
"%LOCAL_PY%" -m pip --disable-pip-version-check --require-virtualenv install --only-binary=:all: "pip>=25.1"
if errorlevel 1 goto failed
"%LOCAL_PY%" -m pip --disable-pip-version-check --require-virtualenv install --only-binary=:all: --group "%~dp0..\pyproject.toml:ui"
if errorlevel 1 goto failed
"%LOCAL_PY%" "%~dp0..\src\desktop.py" --check-ui
if errorlevel 1 goto failed
echo 桌面环境已准备好，请使用 launch_app.bat 打开。
if not defined SLIDEPILOT_NO_PAUSE pause
exit /b 0
:failed
echo 桌面环境安装失败，请检查网络和 Python 版本。命令行可独立使用。
if not defined SLIDEPILOT_NO_PAUSE pause
exit /b 1
