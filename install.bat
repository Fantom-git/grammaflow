@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   GrammaFlow Installer for Windows 10 / 11
echo ==================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10+ was not found on your PATH.
    echo Download Python from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b 1
)

echo [1/4] Creating isolated virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    python -m venv ".venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo [2/4] Installing dependencies (requests, Pillow)...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r "requirements.txt" --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies. Check your internet connection.
    pause
    exit /b 1
)

echo [3/4] Generating app icon and Desktop / Start Menu shortcuts...
".venv\Scripts\python.exe" "make_icon.py"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$dir = '%~dp0'.TrimEnd('\'); " ^
  "$target = Join-Path $dir 'start_grammaflow.vbs'; " ^
  "$icon = Join-Path $dir 'grammaflow.ico'; " ^
  "foreach ($lnkPath in @((Join-Path ([Environment]::GetFolderPath('Desktop')) 'GrammaFlow.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'GrammaFlow.lnk'))) { " ^
  "  $s = $ws.CreateShortcut($lnkPath); " ^
  "  $s.TargetPath = $target; " ^
  "  $s.WorkingDirectory = $dir; " ^
  "  $s.Description = 'GrammaFlow Realtime AI Grammar Assistant'; " ^
  "  if (Test-Path $icon) { $s.IconLocation = $icon }; " ^
  "  $s.Save() " ^
  "}"

echo [4/4] Running quick self-test...
".venv\Scripts\python.exe" "app.py" --self-test
if errorlevel 1 (
    echo [WARNING] Self-test reported an error. Try launching manually via start_grammaflow.bat.
    pause
    exit /b 1
)

echo.
echo ==================================================
echo   GrammaFlow installed successfully!
echo   Shortcuts added to Desktop and Start Menu.
echo ==================================================
echo.
choice /C YN /M "Launch GrammaFlow now"
if errorlevel 2 exit /b 0
start "" wscript.exe "%~dp0start_grammaflow.vbs"
exit /b 0
