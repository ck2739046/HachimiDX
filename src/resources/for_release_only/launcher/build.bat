@echo off
cd /d "%~dp0"
set OUT_DIR=bin\Release\net472


rmdir /s /q obj 2>nul
rmdir /s /q bin 2>nul
dotnet build -c Release
if not exist "%OUT_DIR%\HachimiDX.exe" goto fail
copy /y "%OUT_DIR%\HachimiDX.exe" "." >nul


:: build success
exit /b 0

:fail
echo.
echo Build failed: %OUT_DIR% exe not found.
pause
exit /b 1
