@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\pythonw.exe" (
  echo Missing local Python environment. Please restore .venv first.
  pause
  exit /b 1
)
if /i "%~1"=="--smoke" goto smoke
start "" ".venv\Scripts\pythonw.exe" -B "tools\preview_station.py"

exit /b %errorlevel%
:smoke
".venv\Scripts\python.exe" -B "tools\preview_station.py" --smoke
exit /b %errorlevel%
