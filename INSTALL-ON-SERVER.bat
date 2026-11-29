@echo off
REM CapitalCAD - server installer. Double-click this file and answer the questions.
REM It asks for administrator permission, installs CapitalCAD to C:\CapitalCAD,
REM sets it to start automatically, and walks you through the settings.
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo Asking for administrator permission...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-server.ps1"
echo.
echo You can close this window.
pause
