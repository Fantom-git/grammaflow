@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   GrammaFlow Uninstaller
echo ==================================================
echo.

echo [1/3] Removing Windows Startup entry (if enabled)...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "GrammaFlow" /f >nul 2>&1

echo [2/3] Removing Desktop and Start Menu shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "foreach ($p in @((Join-Path ([Environment]::GetFolderPath('Desktop')) 'GrammaFlow.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'GrammaFlow.lnk'))) { " ^
  "  if (Test-Path $p) { Remove-Item -Force $p; Write-Host 'Removed:' $p } " ^
  "}"

echo [3/3] Stopping any running GrammaFlow process...
if exist "%TEMP%\grammaflow.pid" (
    set /p GFPID=<"%TEMP%\grammaflow.pid"
    if defined GFPID taskkill /PID %GFPID% /F >nul 2>&1
    del /q "%TEMP%\grammaflow.pid" >nul 2>&1
)

echo.
echo Done! Shortcuts and startup entry removed.
echo Your saved settings remain at: %APPDATA%\GrammaFlow
echo (Delete that folder manually if you also want to erase saved API keys and config.)
echo.
pause
