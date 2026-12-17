@echo off
setlocal DisableDelayedExpansion
title HachimiDX Installer
pushd "%~dp0.." || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
for %%I in ("..\data\logs\install_log.txt") do set "LOG_PATH=%%~fI"
"..\python\python.exe" -u -m installer "%LOG_PATH%" %*
set "RESULT=%errorlevel%"
popd
if "%RESULT%"=="273" exit /b 0
if not "%RESULT%"=="0" echo Installation failed ^(exit code %RESULT%^). Log path "%LOG_PATH%"
echo.
pause
exit /b %RESULT%
