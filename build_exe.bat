@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   Build Standalone GrammaFlow.exe (PyInstaller)
echo ==================================================
echo.

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

echo [1/3] Ensuring dependencies and PyInstaller are installed...
"%PY%" -m pip install -r "requirements.txt" pyinstaller --quiet
if errorlevel 1 (
    echo [ERROR] Could not install PyInstaller. Make sure Python 3.10+ and internet access are available.
    pause
    exit /b 1
)

echo [2/3] Generating GrammaFlow icon...
"%PY%" "make_icon.py"

echo [3/3] Building single-file Windows executable (dist\GrammaFlow.exe)...
"%PY%" -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name "GrammaFlow" ^
  --icon "grammaflow.ico" ^
  --hidden-import "PIL.Image" ^
  --hidden-import "PIL.ImageDraw" ^
  --hidden-import "sqlite3" ^
  --collect-submodules "ui" ^
  "app.py"

if errorlevel 1 (
    echo [ERROR] Build failed.
    pause
    exit /b 1
)

echo.
echo ==================================================
echo   Build complete!
echo   Portable executable: %~dp0dist\GrammaFlow.exe
echo   Upload dist\GrammaFlow.exe to GitHub Releases so
echo   anyone on Windows can run it with zero Python setup.
echo ==================================================
pause
