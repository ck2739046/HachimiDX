@echo off
setlocal DisableDelayedExpansion
title HachimiDX Installer

rem 从 src 目录运行安装器，让 Python 同时导入 installer 和 shared。
pushd "%~dp0.." || exit /b 1

rem 屏蔽系统 Python 和用户级包，只使用便携环境。
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"

rem 传入绝对日志路径，后面追加可选的 install / reinstall 操作参数。
for %%I in ("..\data\logs\install_log.txt") do set "LOG_PATH=%%~fI"
"..\python\python.exe" -u -m installer "%LOG_PATH%" %*
set "RESULT=%errorlevel%"
popd

rem 已发出启动主程序请求：跳过 pause 并返回成功。
if "%RESULT%"=="273" exit /b 0
if not "%RESULT%"=="0" echo Installation failed ^(exit code %RESULT%^). Log path "%LOG_PATH%"
echo.
pause
exit /b %RESULT%
