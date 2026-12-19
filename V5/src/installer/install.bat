@echo off
setlocal DisableDelayedExpansion

rem Run from src so Python can import installer and shared.
pushd "%~dp0.." || exit /b 1

rem Ignore system Python and user-site packages; use only the bundled runtime.
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"

rem Build the absolute log path; optional install / reinstall args follow %*.
for %%I in ("..\data\logs\install_log.txt") do set "LOG_PATH=%%~fI"

rem Explorer runs a double-clicked batch as: cmd.exe /c ""full path" ".
rem Only then let the temporary CMD exit at once. Existing terminals and
rem scripts keep waiting for the installer result.
set "LINE=%cmdcmdline:"=%"
if /i "%LINE%"=="%ComSpec% /c %~f0 " goto desktop

"..\python\python.exe" -u -m installer.launcher "%LOG_PATH%" %*
set "RESULT=%errorlevel%"
popd

rem The Python process owning the menu handles pausing; this window only
rem passes the exit code through.
if "%RESULT%"=="273" exit /b 0
if not "%RESULT%"=="0" echo Installation failed ^(exit code %RESULT%^). Log path "%LOG_PATH%"
exit /b %RESULT%

:desktop
start "" "..\python\pythonw.exe" -m installer.launcher "%LOG_PATH%"
exit /b %errorlevel%
