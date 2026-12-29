@echo off
rem Called inside the caller's setlocal. Do not change the working directory.
set "PY_EXE="
set "PY_CHECK=import sys,struct;print(sys.executable) if sys.version_info[:2]>=(3,11) and struct.calcsize('P')==8 else sys.exit(1)"
if defined SLIDEPILOT_PYTHON (
    set "PY_EXE=%SLIDEPILOT_PYTHON%"
    goto validate
)
if exist "%~dp0..\.venv\Scripts\python.exe" set "PY_EXE=%~dp0..\.venv\Scripts\python.exe"
if not defined PY_EXE if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" set "PY_EXE=%VIRTUAL_ENV%\Scripts\python.exe"
if defined PY_EXE goto validate
for /f "delims=" %%P in ('py -3 -c "%PY_CHECK%" 2^>nul') do set "PY_EXE=%%P"
if defined PY_EXE goto validate
for /f "delims=" %%P in ('where python.exe 2^>nul ^| findstr /i /v /l "\WindowsApps\"') do if not defined PY_EXE (
    "%%P" -c "%PY_CHECK%" >nul 2>nul && set "PY_EXE=%%P"
)
if defined PY_EXE goto validate
for /f "delims=" %%P in ('uv python find --offline --system ">=3.11" 2^>nul') do set "PY_EXE=%%P"
:validate
if not defined PY_EXE goto missing
"%PY_EXE%" -c "%PY_CHECK%" >nul 2>nul || goto missing
exit /b 0
:missing
echo Lord of Trombone requires 64-bit Python 3.11+. See README.md.
echo Install Python or set SLIDEPILOT_PYTHON to the full path of python.exe.
if not defined SLIDEPILOT_NO_PAUSE pause
exit /b 1
