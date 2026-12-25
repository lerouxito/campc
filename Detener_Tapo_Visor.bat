@echo off
echo Deteniendo Tapo Visor PC...
powershell -NoProfile -Command "Get-Process -Name 'go2rtc_windows_amd64' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process | Where-Object { ($_.Name -like 'python*') -and ($_.CommandLine -like '*server.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
echo Listo.
timeout /t 2 >nul
