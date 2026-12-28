@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "%~dp0app.py" %*
) else (
    start "" pythonw.exe "%~dp0app.py" %*
)
