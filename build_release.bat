@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "BUILD_ENV=.gfl2_build"
set "PY=%BUILD_ENV%\Scripts\python.exe"

if exist "%PY%" goto :check_env
set "CHECK=import sys,platform; assert sys.platform=='win32' and (3,11) <= sys.version_info[:2] < (3,14) and sys.maxsize > 2**32 and platform.machine().lower() in ('amd64','x86_64')"
set "BUILD_PY="
for %%V in (3.13 3.12 3.11) do (
    if not defined BUILD_PY (
        py -%%V -c "%CHECK%" >nul 2>&1
        if not errorlevel 1 set "BUILD_PY=py -%%V"
    )
)
if not defined BUILD_PY (
    python -c "%CHECK%" >nul 2>&1
    if not errorlevel 1 set "BUILD_PY=python"
)
if not defined BUILD_PY goto :unsupported_python
echo [GFL2 Tools] Creating isolated release build environment...
%BUILD_PY% -m venv "%BUILD_ENV%"
if errorlevel 1 goto :fail

:check_env
"%PY%" -c "import sys,platform; assert sys.platform=='win32' and (3,11) <= sys.version_info[:2] < (3,14) and sys.maxsize > 2**32 and platform.machine().lower() in ('amd64','x86_64')" >nul 2>&1
if errorlevel 1 goto :unsupported_python

echo [GFL2 Tools] Preparing build dependencies...
"%PY%" -m pip install --disable-pip-version-check -U pip >nul
if errorlevel 1 goto :fail
"%PY%" -m pip install --disable-pip-version-check -e ".[build,optimization]"
if errorlevel 1 goto :fail

echo.
echo [GFL2 Tools] Preparing bundled font...
"%PY%" tools\install_pretendard.py --ensure
if errorlevel 1 goto :fail

echo.
echo [GFL2 Tools] Checking release build environment...
"%PY%" tools\check_windows_release_env.py --runtime-smoke
if errorlevel 1 goto :fail

echo [GFL2 Tools] Building Windows executable release...
"%PY%" tools\build_executable.py --output release
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" goto :fail_code

echo.
"%PY%" tools\verify_release_artifacts.py --output release --build-summary
if errorlevel 1 goto :fail
echo [GFL2 Tools] Release build complete.
exit /b 0

:unsupported_python
echo [GFL2 Tools] Windows x64 Python 3.11-3.13 required. If the existing build environment is incompatible, rename .gfl2_build and retry.
set "RC=2"
goto :fail_code

:fail
set "RC=%ERRORLEVEL%"
:fail_code
echo.
echo [GFL2 Tools] Release build failed with code %RC%.
pause
exit /b %RC%
