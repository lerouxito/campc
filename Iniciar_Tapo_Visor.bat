@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0python\pythonw.exe" (
  start "" "%~dp0python\pythonw.exe" "%~dp0launch_app.pyw"
  exit /b 0
)

where pythonw.exe >nul 2>&1
if %errorlevel%==0 (
  start "" pythonw.exe "%~dp0launch_app.pyw"
  exit /b 0
)

start "" python.exe "%~dp0launch_app.pyw"
exit /b 0
